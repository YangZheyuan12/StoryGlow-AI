from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import ConversationModel, InteractionModel
from app.schemas import ConversationResponse, Draft, Question, StoryCard, UIState
from app.services.entities import Conversation, InteractionRecord
from app.services.repositories import ConcurrentUpdateError, DuplicateRequestResult


class PostgresConversationRepository:
    """PostgreSQL repository with atomic state and interaction writes."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def add(
        self, conversation: Conversation, interaction: InteractionRecord
    ) -> Conversation:
        async with self._session_factory() as session, session.begin():
            statement = (
                insert(ConversationModel)
                .values(**self._conversation_values(conversation))
                .on_conflict_do_nothing(index_elements=["creation_request_id"])
                .returning(ConversationModel.id)
            )
            inserted_id = await session.scalar(statement)
            if inserted_id is not None:
                session.add(self._interaction_model(interaction))
                return conversation

            existing = await session.scalar(
                select(ConversationModel).where(
                    ConversationModel.creation_request_id == conversation.creation_request_id
                )
            )
            if existing is None:
                raise RuntimeError("conversation insert failed without an idempotent match")
            return self._to_entity(existing)

    async def get(self, conversation_id: str) -> Conversation | None:
        async with self._session_factory() as session:
            model = await session.get(ConversationModel, conversation_id)
            return self._to_entity(model) if model is not None else None

    async def save(self, conversation: Conversation, interaction: InteractionRecord) -> None:
        previous_version = conversation.version - 1
        async with self._session_factory() as session, session.begin():
            result = await session.execute(
                update(ConversationModel)
                .where(
                    ConversationModel.id == conversation.conversation_id,
                    ConversationModel.version == previous_version,
                )
                .values(**self._conversation_values(conversation, include_identity=False))
            )
            if result.rowcount != 1:
                current = await session.get(ConversationModel, conversation.conversation_id)
                if current is None:
                    raise ValueError("conversation does not exist")
                cached = (current.processed_requests or {}).get(interaction.request_id)
                if cached is not None:
                    raise DuplicateRequestResult(ConversationResponse.model_validate(cached))
                raise ConcurrentUpdateError(current.version)

            session.add(self._interaction_model(interaction))

    @staticmethod
    def _conversation_values(
        conversation: Conversation, *, include_identity: bool = True
    ) -> dict[str, object]:
        values: dict[str, object] = {
            "creation_request_id": conversation.creation_request_id,
            "version": conversation.version,
            "ui_state": conversation.ui_state.value,
            "message": conversation.message,
            "current_question": PostgresConversationRepository._dump(conversation.current_question),
            "follow_up_count": conversation.follow_up_count,
            "answers": list(conversation.answers),
            "story_card": PostgresConversationRepository._dump(conversation.story_card),
            "confirmed_story_card": PostgresConversationRepository._dump(
                conversation.confirmed_story_card
            ),
            "confirmed_version": conversation.confirmed_version,
            "draft": PostgresConversationRepository._dump(conversation.draft),
            "processed_requests": {
                key: response.model_dump(mode="json")
                for key, response in conversation.processed_requests.items()
            },
        }
        if include_identity:
            values["id"] = conversation.conversation_id
        return values

    @staticmethod
    def _dump(value: object) -> object:
        if value is None:
            return None
        return value.model_dump(mode="json")  # type: ignore[attr-defined]

    @staticmethod
    def _interaction_model(interaction: InteractionRecord) -> InteractionModel:
        return InteractionModel(
            conversation_id=interaction.conversation_id,
            sequence=interaction.sequence,
            request_id=interaction.request_id,
            action=interaction.action,
            user_input=interaction.user_input,
            response=interaction.response,
        )

    @staticmethod
    def _to_entity(model: ConversationModel) -> Conversation:
        return Conversation(
            conversation_id=model.id,
            creation_request_id=model.creation_request_id,
            version=model.version,
            ui_state=UIState(model.ui_state),
            message=model.message,
            current_question=(
                Question.model_validate(model.current_question)
                if model.current_question is not None
                else None
            ),
            follow_up_count=model.follow_up_count,
            answers=list(model.answers or []),
            story_card=(
                StoryCard.model_validate(model.story_card) if model.story_card is not None else None
            ),
            confirmed_story_card=(
                StoryCard.model_validate(model.confirmed_story_card)
                if model.confirmed_story_card is not None
                else None
            ),
            confirmed_version=model.confirmed_version,
            draft=Draft.model_validate(model.draft) if model.draft is not None else None,
            processed_requests={
                key: ConversationResponse.model_validate(response)
                for key, response in (model.processed_requests or {}).items()
            },
        )
