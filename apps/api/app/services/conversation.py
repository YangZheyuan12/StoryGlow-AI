from __future__ import annotations

from asyncio import Lock
from collections.abc import Awaitable, Callable
from functools import wraps
from typing import Concatenate, cast
from uuid import UUID, uuid4

from app.agent.errors import AgentGatewayError
from app.agent.gateway import AgentGateway
from app.agent.policies import MAX_FOLLOW_UP_QUESTIONS
from app.schemas import (
    ActionType,
    AvailableAction,
    ConversationResponse,
    ErrorCode,
    StoryCard,
    UIState,
)
from app.services.entities import Conversation, InteractionRecord
from app.services.errors import DomainError
from app.services.repositories import (
    ConcurrentUpdateError,
    ConversationRepository,
    DuplicateRequestResult,
)


def serialized_mutation[**P, R](
    method: Callable[Concatenate[ConversationService, str, P], Awaitable[R]],
) -> Callable[Concatenate[ConversationService, str, P], Awaitable[R]]:
    """Serialize mutations per conversation so idempotency and version checks are atomic."""

    @wraps(method)
    async def wrapper(
        service: ConversationService,
        conversation_id: str,
        *args: P.args,
        **kwargs: P.kwargs,
    ) -> R:
        async with service._mutation_lock(conversation_id):
            return await method(service, conversation_id, *args, **kwargs)

    return cast(Callable[Concatenate["ConversationService", str, P], Awaitable[R]], wrapper)


class ConversationService:
    def __init__(self, repository: ConversationRepository, agent: AgentGateway) -> None:
        self._repository = repository
        self._agent = agent
        self._creation_requests: dict[str, str] = {}
        self._creation_lock = Lock()
        self._mutation_locks: dict[str, Lock] = {}

    async def create(self, request_id: UUID) -> ConversationResponse:
        async with self._creation_lock:
            return await self._create_locked(request_id)

    async def _create_locked(self, request_id: UUID) -> ConversationResponse:
        request_key = str(request_id)
        existing_id = self._creation_requests.get(request_key)
        if existing_id is not None:
            existing = await self._repository.get(existing_id)
            if existing is not None:
                return self._to_response(existing)

        conversation_id = f"c_{uuid4().hex}"
        question = await self._agent_call(
            self._agent.opening_question(conversation_id=conversation_id)
        )
        conversation = Conversation(
            conversation_id=conversation_id,
            creation_request_id=request_key,
            version=1,
            ui_state=UIState.QUESTION,
            message=question.text,
            current_question=question,
        )
        response = self._to_response(conversation)
        interaction = self._interaction_record(
            conversation,
            request_id=request_id,
            action="create",
            response=response,
        )
        persisted = await self._repository.add(conversation, interaction)
        self._creation_requests[request_key] = persisted.conversation_id
        return self._to_response(persisted)

    async def get(self, conversation_id: str) -> ConversationResponse:
        return self._to_response(await self._require_conversation(conversation_id))

    @serialized_mutation
    async def submit_turn(
        self,
        conversation_id: str,
        *,
        request_id: UUID,
        expected_version: int,
        answer: str,
    ) -> ConversationResponse:
        conversation, cached = await self._prepare_mutation(
            conversation_id,
            request_id=request_id,
            expected_version=expected_version,
            allowed_states={UIState.QUESTION},
        )
        if cached is not None:
            return cached

        conversation.answers.append(answer.strip())
        if conversation.follow_up_count >= MAX_FOLLOW_UP_QUESTIONS:
            await self._move_to_review(conversation)
        else:
            question = await self._agent_call(
                self._agent.follow_up_question(
                    conversation.follow_up_count,
                    answers=conversation.answers,
                    conversation_id=conversation.conversation_id,
                )
            )
            conversation.follow_up_count += 1
            conversation.current_question = question
            conversation.message = question.text

        return await self._commit(
            conversation,
            request_id,
            action="submit_turn",
            user_input=answer.strip(),
        )

    @serialized_mutation
    async def organize(
        self, conversation_id: str, *, request_id: UUID, expected_version: int
    ) -> ConversationResponse:
        conversation, cached = await self._prepare_mutation(
            conversation_id,
            request_id=request_id,
            expected_version=expected_version,
            allowed_states={UIState.QUESTION},
        )
        if cached is not None:
            return cached

        await self._move_to_review(conversation)
        return await self._commit(conversation, request_id, action="organize")

    @serialized_mutation
    async def update_story_card(
        self,
        conversation_id: str,
        *,
        request_id: UUID,
        expected_version: int,
        story_card: StoryCard,
    ) -> ConversationResponse:
        conversation, cached = await self._prepare_mutation(
            conversation_id,
            request_id=request_id,
            expected_version=expected_version,
            allowed_states={UIState.REVIEW},
        )
        if cached is not None:
            return cached

        conversation.story_card = story_card.model_copy(deep=True)
        conversation.confirmed_story_card = None
        conversation.confirmed_version = None
        conversation.message = "故事卡已更新，请确认无误后再生成短文。"
        return await self._commit(conversation, request_id, action="update_story_card")

    @serialized_mutation
    async def confirm_story_card(
        self, conversation_id: str, *, request_id: UUID, expected_version: int
    ) -> ConversationResponse:
        conversation, cached = await self._prepare_mutation(
            conversation_id,
            request_id=request_id,
            expected_version=expected_version,
            allowed_states={UIState.REVIEW},
        )
        if cached is not None:
            return cached
        if conversation.story_card is None:
            raise self._action_not_allowed(conversation, "当前没有可确认的故事卡。")

        conversation.confirmed_story_card = conversation.story_card.model_copy(deep=True)
        conversation.confirmed_version = conversation.version + 1
        conversation.ui_state = UIState.DRAFT
        conversation.message = "故事卡已确认，可以生成短文。"
        return await self._commit(conversation, request_id, action="confirm_story_card")

    @serialized_mutation
    async def generate_draft(
        self, conversation_id: str, *, request_id: UUID, expected_version: int
    ) -> ConversationResponse:
        conversation, cached = await self._prepare_mutation(
            conversation_id,
            request_id=request_id,
            expected_version=expected_version,
            allowed_states={UIState.DRAFT},
        )
        if cached is not None:
            return cached
        if conversation.confirmed_story_card is None:
            raise self._action_not_allowed(conversation, "请先确认故事卡，再生成短文。")

        conversation.draft = await self._agent_call(
            self._agent.write_draft(
                conversation.confirmed_story_card,
                conversation_id=conversation.conversation_id,
            )
        )
        conversation.message = "短文已经生成，您可以重新生成或完成故事。"
        return await self._commit(conversation, request_id, action="generate_draft")

    @serialized_mutation
    async def complete(
        self, conversation_id: str, *, request_id: UUID, expected_version: int
    ) -> ConversationResponse:
        conversation, cached = await self._prepare_mutation(
            conversation_id,
            request_id=request_id,
            expected_version=expected_version,
            allowed_states={UIState.DRAFT},
        )
        if cached is not None:
            return cached
        if conversation.draft is None:
            raise self._action_not_allowed(conversation, "请先生成短文，再完成故事。")

        conversation.ui_state = UIState.COMPLETE
        conversation.message = "故事已经完成。"
        return await self._commit(conversation, request_id, action="complete")

    async def _move_to_review(self, conversation: Conversation) -> None:
        conversation.story_card = await self._agent_call(
            self._agent.organize_story(
                conversation.answers,
                conversation_id=conversation.conversation_id,
            )
        )
        conversation.current_question = None
        conversation.ui_state = UIState.REVIEW
        conversation.message = "请核对故事卡，确认无误后再生成短文。"

    async def _prepare_mutation(
        self,
        conversation_id: str,
        *,
        request_id: UUID,
        expected_version: int,
        allowed_states: set[UIState],
    ) -> tuple[Conversation, ConversationResponse | None]:
        conversation = await self._require_conversation(conversation_id)
        cached = conversation.processed_requests.get(str(request_id))
        if cached is not None:
            return conversation, cached.model_copy(deep=True)
        if conversation.version != expected_version:
            raise DomainError(
                code=ErrorCode.VERSION_CONFLICT,
                message="页面内容已更新，请刷新后重试。",
                status_code=409,
                details={
                    "expected_version": expected_version,
                    "current_version": conversation.version,
                },
            )
        if conversation.ui_state not in allowed_states:
            raise self._action_not_allowed(conversation, "当前步骤不允许执行此操作。")
        return conversation, None

    async def _commit(
        self,
        conversation: Conversation,
        request_id: UUID,
        *,
        action: str,
        user_input: str | None = None,
    ) -> ConversationResponse:
        conversation.version += 1
        response = self._to_response(conversation)
        conversation.processed_requests[str(request_id)] = response.model_copy(deep=True)
        interaction = self._interaction_record(
            conversation,
            request_id=request_id,
            action=action,
            response=response,
            user_input=user_input,
        )
        try:
            await self._repository.save(conversation, interaction)
        except DuplicateRequestResult as exc:
            return exc.response.model_copy(deep=True)
        except ConcurrentUpdateError as exc:
            raise DomainError(
                code=ErrorCode.VERSION_CONFLICT,
                message="页面内容已更新，请刷新后重试。",
                status_code=409,
                details={
                    "expected_version": conversation.version - 1,
                    "current_version": exc.current_version,
                },
            ) from exc
        return response

    async def _require_conversation(self, conversation_id: str) -> Conversation:
        conversation = await self._repository.get(conversation_id)
        if conversation is None:
            raise DomainError(
                code=ErrorCode.CONVERSATION_NOT_FOUND,
                message="未找到这个会话。",
                status_code=404,
                details={"conversation_id": conversation_id},
            )
        return conversation

    def _mutation_lock(self, conversation_id: str) -> Lock:
        return self._mutation_locks.setdefault(conversation_id, Lock())

    @staticmethod
    async def _agent_call[R](operation: Awaitable[R]) -> R:
        try:
            return await operation
        except AgentGatewayError as exc:
            raise DomainError(
                code=ErrorCode.DIFY_UNAVAILABLE,
                message="AI 服务暂时无法完成这一步，请稍后重试。",
                status_code=503,
                retryable=True,
                details={"reason": exc.code},
            ) from exc

    @staticmethod
    def _interaction_record(
        conversation: Conversation,
        *,
        request_id: UUID,
        action: str,
        response: ConversationResponse,
        user_input: str | None = None,
    ) -> InteractionRecord:
        return InteractionRecord(
            conversation_id=conversation.conversation_id,
            sequence=conversation.version,
            request_id=str(request_id),
            action=action,
            user_input=user_input,
            response=response.model_dump(mode="json"),
        )

    @staticmethod
    def _action_not_allowed(conversation: Conversation, message: str) -> DomainError:
        return DomainError(
            code=ErrorCode.ACTION_NOT_ALLOWED,
            message=message,
            status_code=409,
            details={"ui_state": conversation.ui_state.value},
        )

    @staticmethod
    def _to_response(conversation: Conversation) -> ConversationResponse:
        return ConversationResponse(
            conversation_id=conversation.conversation_id,
            version=conversation.version,
            ui_state=conversation.ui_state,
            message=conversation.message,
            question=conversation.current_question,
            story_card=conversation.story_card,
            draft=conversation.draft,
            actions=ConversationService._available_actions(conversation),
        )

    @staticmethod
    def _available_actions(conversation: Conversation) -> list[AvailableAction]:
        if conversation.ui_state is UIState.QUESTION:
            return [
                AvailableAction(type=ActionType.SUBMIT, label="提交"),
                AvailableAction(type=ActionType.ORGANIZE, label="整理故事"),
            ]
        if conversation.ui_state is UIState.REVIEW:
            return [
                AvailableAction(type=ActionType.EDIT_STORY_CARD, label="修改故事卡"),
                AvailableAction(type=ActionType.CONFIRM_STORY_CARD, label="确认故事卡"),
            ]
        if conversation.ui_state is UIState.DRAFT and conversation.draft is None:
            return [AvailableAction(type=ActionType.GENERATE_DRAFT, label="生成短文")]
        if conversation.ui_state is UIState.DRAFT:
            return [
                AvailableAction(type=ActionType.REGENERATE, label="重新生成"),
                AvailableAction(type=ActionType.FINISH, label="完成"),
            ]
        return [AvailableAction(type=ActionType.RESTART, label="讲述新故事")]
