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
    Draft,
    ErrorCode,
    MessageRole,
    Question,
    QuestionSlot,
    StoryCard,
    UIState,
    UserProfile,
)
from app.schemas.conversation import ReviewDraftRequest, StoryPreferences
from app.services.entities import Conversation, InteractionRecord
from app.services.errors import DomainError
from app.services.repositories import (
    ConcurrentUpdateError,
    ConversationRepository,
    DuplicateRequestResult,
)

TOPIC_CHOICES = ("topic_new", "topic_keep", "topic_merge")
DRAFT_MIN_CHARS = 500
DRAFT_MAX_CHARS = 800


def content_constraints(value: str | None) -> str | None:
    """Discard standalone preference labels leaked by older analyzers, not editing instructions."""
    if not value:
        return value
    label = r"(?:(?:100字以内|150字左右|200字以上|[358]00字左右)|朴实真诚|温暖回忆|轻松幽默|可润色|自动润色|不润色)"
    parts = re.split(r"([，,；;。\n])", value)
    for i in range(0, len(parts), 2):
        if re.fullmatch(label, "".join(parts[i].split())):
            parts[i] = ""
            if i + 1 < len(parts):
                parts[i + 1] = ""
    return "".join(parts).strip(" ，,；;。\n")


def count_draft_characters(content: str) -> int:
    """Count visible body-text characters consistently, excluding whitespace."""
    return sum(not character.isspace() for character in content)


def estimate_draft_characters(story_card: StoryCard) -> int:
    """Compatibility estimate for older analyzers that do not return one yet."""
    facts = [
        story_card.event,
        story_card.action,
        story_card.result,
        story_card.feeling,
    ]
    supported_chars = sum(count_draft_characters(fact or "") for fact in facts)
    filled_fields = sum(bool(fact and fact.strip()) for fact in facts)
    return min(DRAFT_MAX_CHARS, 100 + supported_chars * 3 + filled_fields * 110)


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
        self,
        repository: ConversationRepository,
        agent: AgentGateway,
        *,
        separate_questions: bool = False,
        reuse_analysis_question_for_custom_models: bool = False,
        system_model_config_id: str | None = None,
        user_models_enabled: bool = True,
    ) -> None:
        self._separate_questions = separate_questions
        self._reuse_analysis_question_for_custom_models = (
            reuse_analysis_question_for_custom_models
        )
        self._repository = repository
        self._agent = agent
        self._system_model_config_id = system_model_config_id
        self._user_models_enabled = user_models_enabled
        self._creation_requests: dict[str, str] = {}
        self._creation_lock = Lock()
        self._mutation_locks: dict[str, Lock] = {}

    async def create(
        self,
        request_id: UUID,
        profile: UserProfile | None = None,
        user_id: str | None = None,
        model_config_id: str | None = None,
        opening: str | None = None,
    ) -> ConversationResponse:
        async with self._creation_lock:
            return await self._create_locked(request_id, profile, user_id, model_config_id, opening)

    async def _create_locked(
        self,
        request_id: UUID,
        profile: UserProfile | None,
        user_id: str | None,
        model_config_id: str | None,
        opening: str | None,
    ) -> ConversationResponse:
        request_key = str(request_id)
        existing_id = self._creation_requests.get(request_key)
        if existing_id is not None:
            existing = await self._repository.get(existing_id)
            if existing is not None:
                return self._to_response(existing)

        conversation_id = f"c_{uuid4().hex}"
        question = Question(slot=QuestionSlot.EVENT, text=opening) if opening else await self._agent_call(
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
        preferences: StoryPreferences | None = None,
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
        analysis = await self._analyze(conversation, preferences=preferences, intent="turn")
        independent = (
            analysis.topic_relation == "independent" if analysis.topic_relation is not None
            else analysis.next_action == "topic_switch"
        )
        if (independent and analysis.safety_flag == "safe" and analysis.next_action != "safety"
                and analysis.response_mode == "normal" and conversation.story_card
                and conversation.story_card.event.strip() not in ("", "待补充")):
            # Keep the new turn out of answers until the user selects its destination.
            conversation.answers.pop()
            conversation.answer_slots.pop()
            conversation.current_question = None
            conversation.ui_state = UIState.QUESTION
            conversation.message = (
                analysis.reply if analysis.next_action == "topic_switch" and analysis.reply else
                "您又提到了一段新的经历。您想怎么记录呢？"
            )
            conversation.messages.append(ConversationMessage(
                role=MessageRole.GUIDE, text=conversation.message, topic_pending=True,
            ))
        else:
            await self._advance_from_analysis(conversation, analysis, preferences=preferences)

        return await self._commit(
            conversation,
            request_id,
            action="submit_turn",
            user_input=normalized_answer,
        )

    async def _resolve_topic(
        self, conversation: Conversation, request_id: UUID, intent: str,
        preferences: StoryPreferences | None,
    ) -> ConversationResponse:
        card = conversation.story_card
        if not card or len(conversation.messages) < 2 or conversation.messages[-2].role != MessageRole.USER:
            raise self._action_not_allowed(conversation, "没有可处理的新经历。")
        # Work on the repository snapshot. A failed model call leaves the choice intact.
        conversation.messages.pop()
        seed = conversation.messages.pop()
        if intent == "topic_keep":
            analysis = AnalyzeTurnData(
                facts=card, safety_flag="safe", interview_version="3.4",
                next_action="ask", ready_to_generate=False,
            )
            await self._interview_turn(conversation, analysis, preferences, False, switching=True)
            return await self._commit(conversation, request_id, action=intent)

        target = conversation
        if intent == "topic_new":
            # Attribute pre-creation model runs to the existing conversation (DB foreign key).
            # Only the new turn and user settings enter the new story's model context.
            target = Conversation(
                conversation_id=conversation.conversation_id, creation_request_id=str(uuid4()),
                version=1, ui_state=UIState.QUESTION, message="", current_question=None,
                user_id=conversation.user_id, profile=conversation.profile,
                model_config_id=conversation.model_config_id,
            )
        else:
            target.messages.append(ConversationMessage(
                role=MessageRole.GUIDE, text="您选择把接下来这段经历和前面的故事放在一起写。"
            ))
        target.messages.append(seed)
        target.answers.append(seed.text)
        target.answer_slots.append(QuestionSlot.EVENT)
        analysis = await self._analyze(target, preferences=preferences, intent=intent)
        if analysis.safety_flag == "safe" and analysis.next_action in ("topic_switch", "ask", "review"):
            analysis = analysis.model_copy(update={"next_action": "ask", "ready_to_generate": False})
        await self._advance_from_analysis(target, analysis, preferences=preferences)
        if target is conversation:
            return await self._commit(conversation, request_id, action=intent)

        target.conversation_id = f"c_{uuid4().hex}"
        conversation.message = "刚才那段经历已另开故事。您可以在这里接着讲原来的故事。"
        conversation.messages.append(ConversationMessage(
            role=MessageRole.GUIDE, text=conversation.message, card_ready=False,
        ))
        return await self._commit(conversation, request_id, action=intent, child=target)

    @serialized_mutation
    async def skip_question(
        self, conversation_id: str, *, request_id: UUID, expected_version: int,
        preferences: StoryPreferences | None = None,
    ) -> ConversationResponse:
        conversation, cached = await self._prepare_mutation(
            conversation_id,
            request_id=request_id,
            expected_version=expected_version,
            allowed_states={UIState.QUESTION},
        )
        if cached is not None:
            return cached

        if conversation.current_question is None:
            raise self._action_not_allowed(conversation, "目前没有需要跳过的问题。")
        skipped_slot = conversation.current_question.slot
        if skipped_slot not in conversation.skipped_slots:
            conversation.skipped_slots.append(skipped_slot)
        previous = conversation.messages[-1]
        change = previous.card_ready is not None and conversation.story_card is not None
        skip_message = "请换个问题，换一个没问过的方向。" if change else "这题先跳过。"
        conversation.messages.append(ConversationMessage(role=MessageRole.USER, text=skip_message))
        if change:
            analysis = AnalyzeTurnData(
                facts=conversation.story_card, next_action="ask", safety_flag="safe",
                ready_to_generate=previous.card_ready, interview_version="3.4",
            )
            await self._interview_turn(conversation, analysis, preferences, False, switching=True)
        else:
            analysis = await self._analyze(conversation, preferences=preferences)
            await self._advance_from_analysis(conversation, analysis, preferences=preferences)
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
        preferences: StoryPreferences | None = None,
    ) -> ConversationResponse:
        origins = {
            **{choice: {UIState.QUESTION} for choice in TOPIC_CHOICES},
            "organize": {UIState.QUESTION},
            "continue_chat": {UIState.REVIEW},
            "back_to_card": {UIState.DRAFT},
            "continue_editing": {UIState.COMPLETE},
        }
        conversation, cached = await self._prepare_mutation(
            conversation_id,
            request_id=request_id,
            expected_version=expected_version,
            allowed_states=origins[intent],
            resolving_topic=intent in TOPIC_CHOICES,
        )
        if cached is not None:
            return cached

        if intent in TOPIC_CHOICES:
            return await self._resolve_topic(conversation, request_id, intent, preferences)

        if intent == "continue_editing":
            if conversation.draft:
                conversation.messages.append(
                    ConversationMessage(role=MessageRole.DRAFT, text=conversation.draft.content)
                )
            conversation.draft = None
            conversation.confirmed_story_card = None
            conversation.confirmed_version = None
            conversation.current_question = None
            conversation.ui_state = UIState.QUESTION
            conversation.message = "您想怎样修改这篇故事？可以直接告诉我需要删掉、补充或改写的内容。"
            conversation.messages.append(
                ConversationMessage(role=MessageRole.GUIDE, text=conversation.message)
            )
        elif intent == "continue_chat":
            analysis = await self._analyze(conversation, preferences=preferences, intent=intent)
            # Asking for a new prompt is not a new fact or a card edit.
            analysis = analysis.model_copy(
                update={
                    "facts": conversation.story_card,
                    "ready_to_generate": analysis.ready_to_generate if analysis.interview_version else False,
                    "reply": analysis.reply if analysis.interview_version or not analysis.ready_to_generate else None,
                }
            )
            await self._advance_from_analysis(conversation, analysis, preferences=preferences, resume=True)
        elif intent == "organize" and (
            conversation.story_card is None
            or (conversation.messages and conversation.messages[-1].card_ready is False)
        ):
            analysis = await self._analyze(conversation, preferences=preferences, intent=intent)
            if analysis.interview_version and analysis.next_action != "review":
                await self._advance_from_analysis(conversation, analysis, preferences=preferences)
            else:
                self._move_to_review(
                    conversation, analysis=analysis, safety_review=analysis.safety_flag == "review"
                )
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
        self, conversation_id: str, *, request_id: UUID, expected_version: int,
        preferences: StoryPreferences | None = None,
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

        conversation.draft = await self._write_draft(conversation, preferences)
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

    def _context(
        self,
        conversation: Conversation,
        preferences: StoryPreferences | None = None,
    ) -> dict[str, object]:
        # A V3.4 session needs older questions for semantic deduplication.
        upgraded = any(m.card_ready is not None for m in conversation.messages)
        recent_messages = conversation.messages if upgraded else conversation.messages[-4:]
        history = [
            {
                "role": "assistant" if m.role == MessageRole.GUIDE else m.role.value,
                "content": m.text,
            }
            for m in recent_messages
        ]
        context: dict[str, object] = {
            "conversation_history_json": json.dumps(history, ensure_ascii=False),
        }
        constraints = next((m.writing_constraints for m in reversed(conversation.messages)
                            if m.writing_constraints is not None), None)
        constraints = content_constraints(constraints)
        if constraints:
            context["writing_constraints"] = constraints
        if preferences:
            context["user_preferences_json"] = preferences.model_dump_json(exclude_none=True)
        model_config_id = self._system_model_config_id
        if self._user_models_enabled and not model_config_id:
            model_config_id = conversation.model_config_id
        if conversation.user_id and model_config_id:
            # DifyAgentGateway consumes and removes these internal fields before calling Dify.
            context["__model_user_id"] = conversation.user_id
            context["__model_config_id"] = model_config_id
        if conversation.story_card:
            context["current_story_card_json"] = conversation.story_card.model_dump_json()
        return context

    async def _analyze(
        self, conversation: Conversation, *, intent: str = "turn",
        preferences: StoryPreferences | None = None,
    ) -> AnalyzeTurnData:
        # Before a card exists, all answers are still needed to build cumulative facts.
        # Once it exists, the card plus the latest two answers are sufficient context.
        answer_start = -2 if conversation.story_card is not None else 0
        return await self._agent_call(
            self._agent.analyze_turn(
                conversation.answers[answer_start:],
                context={**self._context(conversation, preferences), "intent": intent},
                answer_slots=[
                    slot.value for slot in conversation.answer_slots[answer_start:]
                ],
                profile=conversation.profile,
                conversation_id=conversation.conversation_id,
            )
        )

    async def _write_draft(
        self, conversation: Conversation, preferences: StoryPreferences | None = None
    ) -> Draft:
        if conversation.confirmed_story_card is None:
            raise self._action_not_allowed(conversation, "请先确认故事卡，再生成短文。")

        return await self._agent_call(
            self._agent.write_draft(
                conversation.confirmed_story_card,
                context={
                    **self._context(conversation, preferences),
                    "__draft_target_min": DRAFT_MIN_CHARS,
                    "__draft_target_max": DRAFT_MAX_CHARS,
                },
                conversation_id=conversation.conversation_id,
            )
        )

    async def _interview_turn(
        self, conversation: Conversation, analysis: AnalyzeTurnData,
        preferences: StoryPreferences | None, resume: bool, *, switching: bool = False,
    ) -> None:
        # The model decides intent. Readiness is an independent, non-blocking UI hint.
        action = analysis.next_action
        if analysis.safety_flag == "review":
            action = "safety"
        feedback = "" if resume or switching or action in ("safety", "clarify") else analysis.correction_feedback.strip()
        # A model may replay several old confirmations as one new prefix.
        if feedback:
            previous = [m.text for m in conversation.messages if m.role == MessageRole.GUIDE][-6:]
            def sentences(value: str) -> list[str]:
                return re.findall(r"[^。！？!?]+[。！？!?]*", value)

            seen = {
                "".join(c for c in part if c.isalnum())
                for line in previous for part in sentences(line)
            }
            feedback = "".join(
                part for part in sentences(feedback)
                if "".join(c for c in part if c.isalnum()) not in seen
            ).strip()
        constraints = None if resume or switching else content_constraints(analysis.writing_constraints)
        if action not in ("safety", "review") and analysis.response_mode in ("stop", "pause", "listen"):
            # Readiness must not turn a request for quiet into a card or another prompt.
            conversation.story_card = analysis.facts.model_copy(deep=True)
            conversation.ui_state = UIState.QUESTION
            conversation.current_question = None
            conversation.message = feedback or analysis.reply or "好，我先不问了。"
            recent_replies = [m.text for m in conversation.messages if m.role == MessageRole.GUIDE][-3:]
            if not feedback and conversation.message in recent_replies:
                conversation.message = next(line for line in (
                    "嗯，我在听。", "好，您慢慢说。", "我听到了。", "嗯，咱们慢慢来。",
                ) if line not in recent_replies)
            conversation.messages.append(ConversationMessage(
                role=MessageRole.GUIDE, text=conversation.message, card_ready=False,
                writing_constraints=constraints,
            ))
            return
        if analysis.response_mode == "skip_detail" and action != "safety":
            analysis = analysis.model_copy(update={"ready_to_generate": False})
        # Remember that a card has been opened across reloads, without sending
        # UI metadata to the model. Resume starts a fresh reminder interval.
        last = next((m for m in reversed(conversation.messages)
                     if m.card_updates is not None or m.card_ready), None)
        if resume and action not in ("safety", "clarify"):
            action = "ask"
        first_ready = (
            analysis.ready_to_generate and action in ("ask", "respond")
            and not switching and last is None
        )
        if not resume and (action == "review" or first_ready):
            self._move_to_review(conversation, analysis=analysis, feedback=feedback)
            conversation.messages[-1].writing_constraints = constraints
            conversation.messages[-1].card_ready = True
            conversation.messages[-1].card_updates = 0
            return

        updates = None
        if resume:
            updates = 0
        elif last is not None:
            updates = (last.card_updates or 0) % 3
            if (not switching and action in ("ask", "respond") and analysis.ready_to_generate
                    and conversation.story_card is not None):
                def content(card: StoryCard) -> tuple[str, ...]:
                    return tuple(
                        "".join(c for c in (getattr(card, key) or "") if c.isalnum())
                        for key in ("time", "place", "people", "event", "action", "result", "feeling")
                    )

                if content(conversation.story_card) != content(analysis.facts):
                    updates += 1
        conversation.story_card = analysis.facts.model_copy(deep=True)
        conversation.ui_state = UIState.QUESTION
        conversation.current_question = None
        text = analysis.reply or "慢慢说，我在听。"
        if analysis.correction_feedback and action == "respond" and not feedback:
            text = text.removeprefix(analysis.correction_feedback).strip() or "好，我记下了。"
        if resume and action == "review":
            text = "好，接着聊。"
        recent = [m.text for m in conversation.messages if m.role == MessageRole.GUIDE][-4:]

        def normalized(value: str) -> str:
            return "".join(ch for ch in value if ch.isalnum())

        def repeated(value: str) -> bool:
            return any(normalized(value) == normalized(prev) for prev in recent)

        if action == "ask":
            context = {
                **self._context(conversation, preferences),
                "intent": "change_question" if switching else ("continue_chat" if resume else "turn"),
                "ready_to_generate_json": json.dumps(analysis.ready_to_generate),
                "skipped_slots": [s.value for s in conversation.skipped_slots],
            }
            if constraints is not None:
                context["writing_constraints"] = constraints
            if feedback:
                context["correction_feedback"] = feedback
            if analysis.response_mode == "skip_detail":
                context["response_mode"] = "skip_detail"
            if analysis.material_assessment:
                context["material_assessment_json"] = analysis.material_assessment.model_dump_json()
            try:
                result = await self._agent_call(self._agent.follow_up_question(
                    conversation.follow_up_count,
                    answers=conversation.answers[-2:],
                    answer_slots=[slot.value for slot in conversation.answer_slots[-2:]],
                    analysis=analysis, context=context, profile=conversation.profile,
                    conversation_id=conversation.conversation_id,
                ))
            except DomainError as exc:
                cause = exc.__cause__
                if not isinstance(cause, AgentGatewayError) or cause.code not in {
                    "workflow_failed", "output_invalid", "output_not_json", "output_not_object",
                    "timeout", "transport_error", "invalid_response", "http_502", "http_503", "http_504",
                }:
                    raise
                text = "刚才的内容已经记下了。暂时没能接着提问，可以直接补充或查看故事卡。"
            else:
                text = result.text
                if isinstance(result, Question) and not repeated(text):
                    conversation.current_question = result
                    conversation.follow_up_count += 1
        if action == "ask" and conversation.current_question is None and (switching or resume):
            options = [
                (QuestionSlot.ACTION, "这段经历里，还有哪个小细节想留下来？"),
                (QuestionSlot.PEOPLE, "说起这件事，最先想到的是谁？"),
                (QuestionSlot.EVENT, "如果只选一个片段，想从哪一幕聊起？"),
                (QuestionSlot.RESULT, "这件事之后，生活里有什么变化吗？"),
                (QuestionSlot.ACTION, "还有什么原话或动作，想写进故事里？"),
                (QuestionSlot.EVENT, "换个角度，想让读故事的人知道什么？"),
            ]
            slot, text = next((k, t) for k, t in options if not repeated(t))
            conversation.current_question = Question(slot=slot, text=text)
            conversation.follow_up_count += 1
        if action in ("ask", "respond") and repeated(text):
            text = next(line for line in (
                "慢慢来，想从哪儿接着讲都可以。",
                "我在听，想到什么就接着说。",
                "好，咱们按自己的节奏来。",
                "不着急，想好了再说也行。",
                "嗯，先停一停也好。",
            ) if not repeated(line))
        if feedback:
            if action == "ask" and conversation.current_question:
                if not text.startswith(feedback):
                    text = feedback + text
            else:
                text = feedback
        conversation.message = text
        conversation.messages.append(ConversationMessage(
            role=MessageRole.GUIDE, text=text, writing_constraints=constraints,
            card_updates=updates,
            card_ready=bool(analysis.ready_to_generate and action in ("ask", "respond") and not resume),
        ))

    async def _advance_from_analysis(
        self, conversation: Conversation, analysis: AnalyzeTurnData, *,
        resume: bool = False,
        preferences: StoryPreferences | None = None,
    ) -> None:
        if analysis.interview_version == "3.4":
            await self._interview_turn(conversation, analysis, preferences, resume)
            return
        missing_slots = [
            slot for slot in analysis.missing_slots if slot not in conversation.skipped_slots
        ]
        effective_analysis = analysis.model_copy(update={"missing_slots": missing_slots})
        estimated_chars = analysis.estimated_draft_chars
        if estimated_chars is None:
            estimated_chars = estimate_draft_characters(analysis.facts)
        estimated_chars = min(estimated_chars, DRAFT_MAX_CHARS)
        ready = analysis.ready_to_generate
        if ready is None:
            ready = not missing_slots and not analysis.reply
        ready = bool(ready and estimated_chars >= DRAFT_MIN_CHARS)
        action = analysis.next_action
        safety = analysis.safety_flag == "review" or action == "safety"
        if action in ("review", "safety"):
            self._move_to_review(conversation, analysis=analysis, safety_review=safety)
            return

        # Workflows predating V3.3.1 have no next_action. Keep their established
        # readiness behavior while letting the new workflow own all explicit decisions.
        if action is None and not resume and (
            safety or (ready and not self._separate_questions)
        ):
            # A complete (or sensitive) answer should never open the story card by
            # itself. Keep the composer active until the user explicitly chooses
            # the organize action.
            if conversation.story_card is not None:
                conversation.story_card = analysis.facts.model_copy(deep=True)
            message = (
                "这段内容可能包含不适合公开的信息。您可以继续补充或修改，准备好后再点击“整理故事卡”仔细核对。"
                if analysis.safety_flag == "review"
                else (
                    f"按目前素材预计可整理成约{estimated_chars}字的故事，"
                    "需要我先为您整理故事卡看看效果吗？您也可以继续补充。"
                )
            )
            conversation.ui_state = UIState.QUESTION
            conversation.current_question = None
            conversation.message = message
            conversation.messages.append(
                ConversationMessage(role=MessageRole.GUIDE, text=message)
            )
            return

        # V3.2 clears missing_slots for every non-question mode. Older
        # workflows may omit the field entirely and still expect composition.
        direct = action in ("respond", "clarify") or (
            action is None and (
                not self._separate_questions or (
                    not resume and "missing_slots" in analysis.model_fields_set
                    and not analysis.missing_slots
                )
            )
        )
        if (
            self._separate_questions
            and self._reuse_analysis_question_for_custom_models
            and self._user_models_enabled
            and conversation.model_config_id is not None
            and not resume
            and self._is_usable_follow_up(analysis.reply)
        ) or (direct and analysis.reply):
            question = Question(
                slot=next(iter(missing_slots), QuestionSlot.EVENT),
                text=analysis.reply.strip(),
            )
        elif self._separate_questions:
            if not missing_slots:
                detail_slots = (
                    QuestionSlot.SCENE,
                    QuestionSlot.ACTION,
                    QuestionSlot.RESULT,
                    QuestionSlot.FEELING,
                    QuestionSlot.EVENT,
                )
                effective_analysis = analysis.model_copy(
                    update={
                        "missing_slots": [
                            detail_slots[conversation.follow_up_count % len(detail_slots)]
                        ]
                    }
                )
            question = await self._agent_call(
                self._agent.follow_up_question(
                    conversation.follow_up_count,
                    answers=conversation.answers,
                    answer_slots=[slot.value for slot in conversation.answer_slots],
                    analysis=effective_analysis,
                    context={
                        **self._context(conversation, preferences),
                        "intent": "continue_chat" if resume else "turn",
                        "skipped_slots": [slot.value for slot in conversation.skipped_slots],
                    },
                    profile=conversation.profile,
                    conversation_id=conversation.conversation_id,
                )
            )
        # Legacy single-workflow integrations may still supply a usable question
        # in analyze_turn.reply. Bare acknowledgements remain invalid here.
        elif self._is_usable_follow_up(analysis.reply):
            question = Question(
                slot=next(iter(missing_slots), QuestionSlot.EVENT), text=analysis.reply.strip()
            )
        elif missing_slots and not resume:
            question = await self._agent_call(
                self._agent.follow_up_question(
                    conversation.follow_up_count,
                    answers=conversation.answers,
                    answer_slots=[slot.value for slot in conversation.answer_slots],
                    analysis=effective_analysis,
                    profile=conversation.profile,
                    conversation_id=conversation.conversation_id,
                )
            )
        else:
            question = Question(slot=QuestionSlot.EVENT, text="还有哪个细节是您想留下的？")
        conversation.ui_state = UIState.QUESTION
        if conversation.story_card:
            conversation.story_card = analysis.facts.model_copy(deep=True)
        if not (direct and analysis.reply and self._separate_questions):
            conversation.follow_up_count += 1
        conversation.current_question = question
        conversation.message = question.text
        conversation.messages.append(
            ConversationMessage(role=MessageRole.GUIDE, text=question.text)
        )

    @staticmethod
    def _is_usable_follow_up(reply: str | None) -> bool:
        if not reply:
            return False
        # Allow a closing quote/bracket after the final question mark while
        # rejecting acknowledgements and incomplete declarative fragments.
        candidate = reply.strip().rstrip('”’"\')】」』')
        return candidate.endswith(("？", "?"))

    @staticmethod
    def _move_to_review(
        conversation: Conversation,
        *,
        analysis: AnalyzeTurnData,
        safety_review: bool = False,
        feedback: str = "",
    ) -> None:
        conversation.story_card = analysis.facts.model_copy(deep=True)
        conversation.current_question = None
        conversation.ui_state = UIState.REVIEW
        if safety_review:
            conversation.message = "这段内容需要您特别核对，请确认故事卡中没有不适合公开的信息。"
        elif (analysis.interview_version == "3.4" and analysis.next_action == "review"
              and conversation.messages and conversation.messages[-1].role == MessageRole.USER):
            conversation.message = feedback + (
                "好的，您可以先看看故事卡，核对一下细节。确认后，我会按您说的要求来写。"
            )
        elif analysis.interview_version == "3.4":
            conversation.message = feedback + (
                "这些细节已经很充分了，可以写成一个完整的故事。您可以先看看故事卡，核对一下细节。"
                if analysis.ready_to_generate
                else "我把您讲的内容整理成了故事卡。您可以先看看，有没有想修改或补充的地方。"
            )
        else:
            conversation.message = (
                (analysis.reply if analysis.ready_to_generate or analysis.next_action == "review" else None)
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
        resolving_topic: bool = False,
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
        pending = bool(conversation.messages and conversation.messages[-1].topic_pending)
        if pending != resolving_topic:
            raise self._action_not_allowed(
                conversation, "请先选择这段经历怎么记录。" if pending else "当前没有待选择的话题。"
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
        child: Conversation | None = None,
    ) -> ConversationResponse:
        conversation.version += 1
        response = self._to_response(child or conversation)
        conversation.processed_requests[str(request_id)] = response.model_copy(deep=True)
        interaction = self._interaction_record(
            conversation,
            request_id=request_id,
            action=action,
            response=response,
            user_input=user_input,
        )
        try:
            if child:
                first = self._interaction_record(
                    child, request_id=UUID(child.creation_request_id), action="create",
                    response=response, user_input=child.answers[0],
                )
                await self._repository.save(conversation, interaction, fork=(child, first))
            else:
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
            if exc.code in ("proxy_disabled", "proxy_unused"):
                raise DomainError(
                    code=ErrorCode.MODEL_CONFIG_UNAVAILABLE,
                    message="自选模型未接通，请切换至系统模型，或检查服务器和 Dify 的代理配置。",
                    status_code=503, retryable=False, details={"reason": exc.code},
                ) from exc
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
        if conversation.messages and conversation.messages[-1].topic_pending:
            return [
                AvailableAction(type=ActionType.TOPIC_NEW, label="另开一个故事"),
                AvailableAction(type=ActionType.TOPIC_KEEP, label="继续讲原来的故事"),
                AvailableAction(type=ActionType.TOPIC_MERGE, label="放在一起写"),
            ]
        if conversation.ui_state is UIState.QUESTION:
            actions = [
                AvailableAction(type=ActionType.SUBMIT, label="提交"),
                AvailableAction(type=ActionType.ORGANIZE, label="整理故事"),
            ]
            if conversation.current_question is not None:
                actions.insert(1, AvailableAction(type=ActionType.SKIP, label="换个问题"))
            return actions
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
        return [
            AvailableAction(type=ActionType.CONTINUE_EDITING, label="继续修改"),
            AvailableAction(type=ActionType.RESTART, label="讲述新故事"),
        ]
