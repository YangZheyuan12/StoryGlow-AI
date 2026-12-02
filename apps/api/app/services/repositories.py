from __future__ import annotations

from asyncio import Lock
from copy import deepcopy
from typing import Protocol

from app.schemas import ConversationResponse
from app.services.entities import Conversation, InteractionRecord


class ConcurrentUpdateError(Exception):
    def __init__(self, current_version: int) -> None:
        super().__init__(f"conversation was updated to version {current_version}")
        self.current_version = current_version


class DuplicateRequestResult(Exception):
    def __init__(self, response: ConversationResponse) -> None:
        super().__init__("request was already processed")
        self.response = response


class ConversationRepository(Protocol):
    async def add(
        self, conversation: Conversation, interaction: InteractionRecord
    ) -> Conversation: ...

    async def get(self, conversation_id: str) -> Conversation | None: ...

    async def save(self, conversation: Conversation, interaction: InteractionRecord) -> None: ...


class InMemoryConversationRepository:
    """Process-local repository used until PostgreSQL is introduced."""

    def __init__(self) -> None:
        self._items: dict[str, Conversation] = {}
        self._creation_requests: dict[str, str] = {}
        self._interactions: dict[str, list[InteractionRecord]] = {}
        self._lock = Lock()

    async def add(
        self, conversation: Conversation, interaction: InteractionRecord
    ) -> Conversation:
        async with self._lock:
            existing_id = self._creation_requests.get(conversation.creation_request_id)
            if existing_id is not None:
                return deepcopy(self._items[existing_id])
            if conversation.conversation_id in self._items:
                raise ValueError("conversation already exists")
            self._items[conversation.conversation_id] = deepcopy(conversation)
            self._creation_requests[conversation.creation_request_id] = (
                conversation.conversation_id
            )
            self._interactions[conversation.conversation_id] = [deepcopy(interaction)]
            return deepcopy(conversation)

    async def get(self, conversation_id: str) -> Conversation | None:
        async with self._lock:
            conversation = self._items.get(conversation_id)
            return deepcopy(conversation) if conversation is not None else None

    async def save(self, conversation: Conversation, interaction: InteractionRecord) -> None:
        async with self._lock:
            if conversation.conversation_id not in self._items:
                raise ValueError("conversation does not exist")
            current = self._items[conversation.conversation_id]
            cached = current.processed_requests.get(interaction.request_id)
            if cached is not None:
                raise DuplicateRequestResult(cached.model_copy(deep=True))
            if current.version != conversation.version - 1:
                raise ConcurrentUpdateError(current.version)
            self._items[conversation.conversation_id] = deepcopy(conversation)
            self._interactions[conversation.conversation_id].append(deepcopy(interaction))
