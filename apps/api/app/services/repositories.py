from __future__ import annotations

from asyncio import Lock
from copy import deepcopy
from datetime import UTC, datetime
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

    async def save(
        self, conversation: Conversation, interaction: InteractionRecord, *,
        fork: tuple[Conversation, InteractionRecord] | None = None,
    ) -> None: ...

    async def list_for_user(self, user_id: str) -> list[Conversation]: ...

    async def delete_owned(self, conversation_id: str, user_id: str) -> bool: ...

    async def delete_for_user(self, user_id: str) -> None: ...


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
            now = datetime.now(UTC)
            conversation.created_at = now
            conversation.updated_at = now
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

    async def save(
        self, conversation: Conversation, interaction: InteractionRecord, *,
        fork: tuple[Conversation, InteractionRecord] | None = None,
    ) -> None:
        async with self._lock:
            if conversation.conversation_id not in self._items:
                raise ValueError("conversation does not exist")
            current = self._items[conversation.conversation_id]
            cached = current.processed_requests.get(interaction.request_id)
            if cached is not None:
                raise DuplicateRequestResult(cached.model_copy(deep=True))
            if current.version != conversation.version - 1:
                raise ConcurrentUpdateError(current.version)
            if fork:
                child, first = fork
                if (child.conversation_id in self._items
                        or child.creation_request_id in self._creation_requests):
                    raise ValueError("duplicate story")
                child.created_at = child.updated_at = datetime.now(UTC)
                self._items[child.conversation_id] = deepcopy(child)
                self._creation_requests[child.creation_request_id] = child.conversation_id
                self._interactions[child.conversation_id] = [deepcopy(first)]
            conversation.updated_at = datetime.now(UTC)
            self._items[conversation.conversation_id] = deepcopy(conversation)
            self._interactions[conversation.conversation_id].append(deepcopy(interaction))

    async def list_for_user(self, user_id: str) -> list[Conversation]:
        async with self._lock:
            owned = [item for item in self._items.values() if item.user_id == user_id]
            owned.sort(key=lambda item: item.updated_at or datetime.min.replace(tzinfo=UTC))
            return [deepcopy(item) for item in reversed(owned)]

    async def delete_owned(self, conversation_id: str, user_id: str) -> bool:
        async with self._lock:
            item = self._items.get(conversation_id)
            if item is None or item.user_id != user_id:
                return False
            del self._items[conversation_id]
            self._creation_requests.pop(item.creation_request_id, None)
            self._interactions.pop(conversation_id, None)
            return True

    async def delete_for_user(self, user_id: str) -> None:
        async with self._lock:
            for conversation_id in [
                key for key, item in self._items.items() if item.user_id == user_id
            ]:
                item = self._items.pop(conversation_id)
                self._creation_requests.pop(item.creation_request_id, None)
                self._interactions.pop(conversation_id, None)
