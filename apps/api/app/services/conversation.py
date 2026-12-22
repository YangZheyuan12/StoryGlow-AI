from __future__ import annotations

import json
import re
from asyncio import Lock
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from functools import wraps
from typing import Concatenate, cast
from uuid import UUID, uuid4

from app.agent.contracts import AnalyzeTurnData
from app.agent.errors import AgentGatewayError
from app.agent.gateway import AgentGateway
from app.schemas import (
    ActionType,
    AvailableAction,
    ConversationMessage,
    ConversationResponse,
    ErrorCode,
    MessageRole,
    Question,
    QuestionSlot,
    StoryCard,
    UIState,
    UserProfile,
)
from app.schemas.conversation import Draft, ReviewDraftRequest
from app.services.entities import Conversation, InteractionRecord
from app.services.errors import DomainError
from app.services.repositories import (
    ConcurrentUpdateError,
    ConversationRepository,
    DuplicateRequestResult,
)


AUTO_PROMPT_LIMIT = 8
ORGANIZE_HINTS = {
    3: "想先看看，可以点「整理故事」。",
    5: "不用每题都答。点「整理故事」就能先看故事卡，之后还能补充。",
}
# Only standalone requests or a final request clause. Quoted speech and
# negative instructions must not turn a narrated event into a command.
_ORGANIZE_REQUEST = re.compile(
    r"(?:^|[，。！？,!?；;\n])\s*(?:好[了的]?[，, ]*)?(?:请|麻烦)?(?:你|您)?"
    r"(?:现在|就)?(?:直接|先)?(?:帮我|给我|替我)?(?:先|直接)?"
    r"(?:整理(?:一下|下)?(?:成)?(?:这段|这个|我的)?(?:故事卡|故事|短文)?"
    r"|(?:生成|写)(?:一下|一篇|成)?(?:故事|短文)|不问了|别问了|别再问了|不用再问了"
    r"|(?:其他|别的)?没(?:有)?什么要补充的了|就讲到这里)"
    r"(?:了|吧|啦|就好)*[。！!\s]*$"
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
    def __init__(
        self, repository: ConversationRepository, agent: AgentGateway, *, separate_questions: bool = False
    ) -> None:
        self._separate_questions = separate_questions
        self._repository = repository
        self._agent = agent
        self._creation_requests: dict[str, str] = {}
        self._creation_lock = Lock()
        self._mutation_locks: dict[str, Lock] = {}

    async def create(
        self,
        request_id: UUID,
        profile: UserProfile | None = None,
        user_id: str | None = None,
        model_config_id: str | None = None,
    ) -> ConversationResponse:
        async with self._creation_lock:
            return await self._create_locked(request_id, profile, user_id, model_config_id)

    async def _create_locked(
        self,
        request_id: UUID,
        profile: UserProfile | None,
        user_id: str | None,
        model_config_id: str | None,
    ) -> ConversationResponse:
        request_key = str(request_id)
        existing_id = self._creation_requests.get(request_key)
        if existing_id is not None:
            existing = await self._repository.get(existing_id)
            if existing is not None:
                return self._to_response(existing)

        conversation_id = f"c_{uuid4().hex}"
        question = await self._agent_call(
            self._agent.opening_question(
                conversation_id=conversation_id,
                profile=profile,
            )
        )
        conversation = Conversation(
            conversation_id=conversation_id,
            creation_request_id=request_key,
            user_id=user_id,
            version=1,
            ui_state=UIState.QUESTION,
            message=question.text,
            current_question=question,
            profile=profile.model_copy(deep=True) if profile else None,
            model_config_id=model_config_id,
            messages=[ConversationMessage(role=MessageRole.GUIDE, text=question.text)],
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

    @property
    def repository(self) -> ConversationRepository:
        return self._repository

    async def owner_of(self, conversation_id: str) -> str | None:
        """Return the owning user id, raising CONVERSATION_NOT_FOUND for unknown ids."""
        return (await self._require_conversation(conversation_id)).user_id

    async def get(self, conversation_id: str) -> ConversationResponse:
        return self._to_response(await self._require_conversation(conversation_id))

    @serialized_mutation
    async def select_model(
        self,
        conversation_id: str,
        *,
        request_id: UUID,
        expected_version: int,
        model_config_id: str | None,
    ) -> ConversationResponse:
        conversation, cached = await self._prepare_mutation(
            conversation_id,
            request_id=request_id,
            expected_version=expected_version,
            allowed_states={UIState.QUESTION, UIState.REVIEW, UIState.DRAFT},
        )
        if cached is not None:
            return cached
        conversation.model_config_id = model_config_id
        return await self._commit(conversation, request_id, action="select_model")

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
            allowed_states={UIState.QUESTION, UIState.REVIEW, UIState.DRAFT},
        )
        if cached is not None:
            return cached

        normalized_answer = answer.strip()
        answered_slot = (
            conversation.current_question.slot
            if conversation.current_question
            else QuestionSlot.EVENT
        )
        if conversation.draft:
            conversation.messages.append(
                ConversationMessage(role=MessageRole.DRAFT, text=conversation.draft.content)
            )
        conversation.draft = None
        conversation.confirmed_story_card = None
        conversation.confirmed_version = None
        conversation.answers.append(normalized_answer)
        conversation.answer_slots.append(answered_slot)
        conversation.messages.append(
            ConversationMessage(role=MessageRole.USER, text=normalized_answer)
        )

        requested = bool(_ORGANIZE_REQUEST.search(normalized_answer))
        analysis = await self._analyze(conversation, intent="organize" if requested else "turn")
        await self._advance_from_analysis(conversation, analysis, requested=requested)

        return await self._commit(
            conversation,
            request_id,
            action="submit_turn",
            user_input=normalized_answer,
        )

    @serialized_mutation
    async def skip_question(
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

        skipped_slot = conversation.current_question.slot
        if skipped_slot not in conversation.skipped_slots:
            conversation.skipped_slots.append(skipped_slot)
        skip_message = "这题先跳过。"
        conversation.messages.append(ConversationMessage(role=MessageRole.USER, text=skip_message))
        analysis = await self._analyze(conversation)
        await self._advance_from_analysis(conversation, analysis)
        return await self._commit(
            conversation,
            request_id,
            action="skip_question",
            user_input=skip_message,
        )

    @serialized_mutation
    async def organize(
        self,
        conversation_id: str,
        *,
        request_id: UUID,
        expected_version: int,
        intent: str = "organize",
    ) -> ConversationResponse:
        origin = {
            "organize": UIState.QUESTION,
            "continue_chat": UIState.REVIEW,
            "back_to_card": UIState.DRAFT,
        }
        conversation, cached = await self._prepare_mutation(
            conversation_id,
            request_id=request_id,
            expected_version=expected_version,
            allowed_states={origin[intent]},
        )
        if cached is not None:
            return cached

        if intent == "continue_chat" and self._separate_questions:
            # Resume from the saved edits without extracting the same facts again.
            analysis = AnalyzeTurnData(
                facts=conversation.story_card, ready_to_generate=False, safety_flag="safe"
            )
            await self._advance_from_analysis(conversation, analysis, resume=True)
        elif intent == "continue_chat":
            analysis = await self._analyze(conversation, intent=intent)
            # Asking for a new prompt is not a new fact or a card edit.
            analysis = analysis.model_copy(
                update={
                    "facts": conversation.story_card,
                    "ready_to_generate": False,
                    "reply": analysis.reply if analysis.ready_to_generate is not True else None,
                }
            )
            await self._advance_from_analysis(conversation, analysis, resume=True)
        elif conversation.story_card is not None:
            if conversation.draft:
                conversation.messages.append(
                    ConversationMessage(role=MessageRole.DRAFT, text=conversation.draft.content)
                )
            conversation.draft = None
            conversation.confirmed_story_card = None
            conversation.confirmed_version = None
            conversation.current_question = None
            conversation.ui_state = UIState.REVIEW
            conversation.message = "可以修改故事卡，或继续聊聊。"
        else:
            analysis = await self._analyze(conversation, intent=intent)
            self._move_to_review(
                conversation, analysis=analysis, safety_review=analysis.safety_flag == "review"
            )
        return await self._commit(conversation, request_id, action=intent)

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
        conversation.messages.append(
            ConversationMessage(role=MessageRole.EDIT, text=story_card.model_dump_json())
        )
        conversation.confirmed_story_card = None
        conversation.confirmed_version = None
        conversation.message = "故事卡已更新，请确认无误后再写故事。"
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
        conversation.message = "故事卡已确认，可以写故事。"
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
            raise self._action_not_allowed(conversation, "请先确认故事卡，再写故事。")

        conversation.draft = await self._agent_call(
            self._agent.write_draft(
                conversation.confirmed_story_card,
                context=self._context(conversation),
                conversation_id=conversation.conversation_id,
            )
        )
        conversation.message = self._draft_message(conversation.draft)
        return await self._commit(conversation, request_id, action="generate_draft")

    @staticmethod
    def _draft_message(draft: Draft) -> str:
        if draft.approved:
            return "这版故事可以复制、保存或分享了。"
        return "有些细节可能和之前说的不太一样，您可以保留这版，也可以再改改。"

    @serialized_mutation
    async def review_draft(
        self, conversation_id: str, body: ReviewDraftRequest
    ) -> ConversationResponse:
        conversation, cached = await self._prepare_mutation(
            conversation_id,
            request_id=body.request_id,
            expected_version=body.expected_version,
            allowed_states={UIState.DRAFT},
        )
        if cached is not None:
            return cached
        draft = conversation.draft
        card = conversation.confirmed_story_card
        if not draft or not card:
            raise self._action_not_allowed(conversation, "请先写故事。")
        if body.intent == "confirm":
            if draft.approved:
                raise self._action_not_allowed(conversation, "这一版已经可以保存了。")
            draft.confirmed_at = datetime.now(UTC)
        else:
            assert body.content is not None
            conversation.draft = await self._agent_call(
                self._agent.verify_draft(
                    card, body.content.strip(), conversation_id=conversation_id,
                    context=self._context(conversation),
                )
            )
        conversation.message = self._draft_message(conversation.draft)
        return await self._commit(conversation, body.request_id, action=f"draft_{body.intent}")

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
            raise self._action_not_allowed(conversation, "请先写故事，再完成故事。")

        if not conversation.draft.approved:
            raise self._action_not_allowed(conversation, "请先核对故事内容。")
        conversation.ui_state = UIState.COMPLETE
        conversation.message = "故事已经完成。"
        response = await self._commit(conversation, request_id, action="complete")
        self._agent.story_completed(conversation_id)
        return response

    @staticmethod
    def _context(conversation: Conversation) -> dict[str, object]:
        history = [
            {
                "role": "assistant" if m.role == MessageRole.GUIDE else m.role.value,
                "content": m.text,
            }
            for m in conversation.messages
        ]
        context: dict[str, object] = {
            "conversation_history_json": json.dumps(history, ensure_ascii=False),
        }
        if conversation.user_id and conversation.model_config_id:
            # DifyAgentGateway consumes and removes these internal fields before calling Dify.
            context["__model_user_id"] = conversation.user_id
            context["__model_config_id"] = conversation.model_config_id
        if conversation.story_card:
            context["current_story_card_json"] = conversation.story_card.model_dump_json()
        return context

    async def _analyze(
        self, conversation: Conversation, *, intent: str = "turn"
    ) -> AnalyzeTurnData:
        return await self._agent_call(
            self._agent.analyze_turn(
                conversation.answers,
                context={**self._context(conversation), "intent": intent},
                answer_slots=[slot.value for slot in conversation.answer_slots],
                profile=conversation.profile,
                conversation_id=conversation.conversation_id,
            )
        )

    async def _advance_from_analysis(
        self, conversation: Conversation, analysis: AnalyzeTurnData, *,
        resume: bool = False, requested: bool = False,
    ) -> None:
        missing_slots = [
            slot for slot in analysis.missing_slots if slot not in conversation.skipped_slots
        ]
        effective_analysis = analysis.model_copy(update={"missing_slots": missing_slots})
        ready = analysis.ready_to_generate
        if ready is None:
            ready = not missing_slots and not analysis.reply
        # Count user turns (including skips), never guide messages, edits or retries.
        turns = sum(m.role == MessageRole.USER for m in conversation.messages)
        if not resume and (
            analysis.safety_flag == "review" or ready or requested or turns >= AUTO_PROMPT_LIMIT
        ):
            self._move_to_review(
                conversation, analysis=analysis, safety_review=analysis.safety_flag == "review",
                paused=not ready or requested,
            )
            return

        # V2.3 emits an explicit empty list for listening / pausing. Older
        # workflows may omit missing_slots entirely and still need a question.
        listen = (
            self._separate_questions and not resume
            and analysis.ready_to_generate is False
            and "missing_slots" in analysis.model_fields_set
            and not analysis.missing_slots
            and bool(analysis.reply)
        )
        # Some workflows acknowledge the opening topic without asking anything.
        # Only recover a plain acknowledgement, never a pause or referral.
        if (
            listen and turns == 1 and not conversation.skipped_slots
            and analysis.reply and analysis.reply.rstrip("。！. ").endswith(("我记下了", "我记住了"))
            and not any(mark in analysis.reply for mark in ("？", "?"))
            and not re.search(r"想想|别问|不想|先停|等一下|慢慢|记不清", conversation.answers[-1])
        ):
            listen = False
        if (listen or not self._separate_questions) and analysis.reply:
            question = Question(
                slot=next(iter(missing_slots), QuestionSlot.EVENT), text=analysis.reply
            )
        elif self._separate_questions or (missing_slots and not resume):
            extra = {}
            if self._separate_questions:
                extra["context"] = {
                    **self._context(conversation),
                    "intent": "continue_chat" if resume else "turn",
                    "skipped_slots": [slot.value for slot in conversation.skipped_slots],
                }
            question = await self._agent_call(
                self._agent.follow_up_question(
                    conversation.follow_up_count,
                    answers=conversation.answers,
                    answer_slots=[slot.value for slot in conversation.answer_slots],
                    analysis=effective_analysis,
                    **extra,
                    profile=conversation.profile,
                    conversation_id=conversation.conversation_id,
                )
            )
        else:
            question = Question(slot=QuestionSlot.EVENT, text="还有哪个细节是您想留下的？")
        hint = ORGANIZE_HINTS.get(turns)
        if hint and not resume and not listen and "整理故事" not in question.text:
            text = f"{question.text}\n{hint}"
            if len(text) <= 200:
                question = Question(slot=question.slot, text=text)
        conversation.ui_state = UIState.QUESTION
        if conversation.story_card:
            conversation.story_card = analysis.facts.model_copy(deep=True)
        if not listen:
            conversation.follow_up_count += 1
        conversation.current_question = question
        conversation.message = question.text
        conversation.messages.append(
            ConversationMessage(role=MessageRole.GUIDE, text=question.text)
        )

    @staticmethod
    def _move_to_review(
        conversation: Conversation,
        *,
        analysis: AnalyzeTurnData,
        safety_review: bool = False,
        paused: bool = False,
    ) -> None:
        conversation.story_card = analysis.facts.model_copy(deep=True)
        conversation.current_question = None
        conversation.ui_state = UIState.REVIEW
        if safety_review:
            conversation.message = "这段内容需要您特别核对，请确认故事卡中没有不适合公开的信息。"
        elif paused:
            conversation.message = "我先把您讲的内容整理到故事卡里了。您可以看看，想起什么再补充。"
        else:
            conversation.message = (
                (analysis.reply if analysis.ready_to_generate else None)
                or "故事卡已准备好。您可以打开看看，也可以继续补充。"
            )

        conversation.messages.append(
            ConversationMessage(role=MessageRole.GUIDE, text=conversation.message)
        )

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
            if exc.code == "payload_too_long":
                raise DomainError(
                    code=ErrorCode.DIFY_UNAVAILABLE,
                    message="这段故事超过了工作流的长度限制，请缩短输入或另开故事。原有记录仍在。",
                    status_code=413,
                    retryable=False,
                    details={"reason": exc.code},
                ) from exc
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
            model_config_id=conversation.model_config_id,
            version=conversation.version,
            ui_state=conversation.ui_state,
            message=conversation.message,
            question=conversation.current_question,
            story_card=conversation.story_card,
            draft=conversation.draft,
            messages=[message.model_copy(deep=True) for message in conversation.messages],
            actions=ConversationService._available_actions(conversation),
        )

    @staticmethod
    def _available_actions(conversation: Conversation) -> list[AvailableAction]:
        if conversation.ui_state is UIState.QUESTION:
            return [
                AvailableAction(type=ActionType.SUBMIT, label="提交"),
                AvailableAction(type=ActionType.SKIP, label="换个问题"),
                AvailableAction(type=ActionType.ORGANIZE, label="整理故事"),
            ]
        if conversation.ui_state is UIState.REVIEW:
            return [
                AvailableAction(type=ActionType.SUBMIT, label="继续聊天"),
                AvailableAction(type=ActionType.EDIT_STORY_CARD, label="修改故事卡"),
                AvailableAction(type=ActionType.CONFIRM_STORY_CARD, label="确认故事卡"),
            ]
        if conversation.ui_state is UIState.DRAFT and conversation.draft is None:
            return [
                AvailableAction(type=ActionType.SUBMIT, label="继续聊天"),
                AvailableAction(type=ActionType.GENERATE_DRAFT, label="写故事"),
            ]
        if conversation.ui_state is UIState.DRAFT:
            return [
                AvailableAction(type=ActionType.SUBMIT, label="继续聊天"),
                AvailableAction(type=ActionType.REGENERATE, label="换一种写法"),
            ] + (
                [AvailableAction(type=ActionType.FINISH, label="完成")]
                if conversation.draft and conversation.draft.approved else []
            )
        return [AvailableAction(type=ActionType.RESTART, label="讲述新故事")]
