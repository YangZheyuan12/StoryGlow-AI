from __future__ import annotations

import asyncio
import re
from typing import Protocol

from app.schemas import ErrorCode
from app.services.errors import DomainError

DEVICE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


class QuotaRepository(Protocol):
    async def reserve(
        self, *, device_id: str, user_id: str | None, conversation_id: str, limit: int
    ) -> bool | None:
        """Reserve one generation.

        Returns True when a new reservation was made, False when this conversation already
        holds one, and None when the free allowance is exhausted.
        """
        ...

    async def release(self, conversation_id: str) -> None: ...

    async def used(self, *, device_id: str | None, user_id: str | None) -> int: ...


class InMemoryQuotaRepository:
    def __init__(self) -> None:
        self._rows: dict[str, tuple[str, str | None]] = {}
        self._lock = asyncio.Lock()

    def _count(self, device_id: str | None, user_id: str | None) -> int:
        return sum(
            1
            for device, user in self._rows.values()
            if (device_id is not None and device == device_id)
            or (user_id is not None and user == user_id)
        )

    async def reserve(
        self, *, device_id: str, user_id: str | None, conversation_id: str, limit: int
    ) -> bool | None:
        async with self._lock:
            if conversation_id in self._rows:
                return False
            if self._count(device_id, user_id) >= limit:
                return None
            self._rows[conversation_id] = (device_id, user_id)
            return True

    async def release(self, conversation_id: str) -> None:
        async with self._lock:
            self._rows.pop(conversation_id, None)

    async def used(self, *, device_id: str | None, user_id: str | None) -> int:
        async with self._lock:
            return self._count(device_id, user_id)


class QuotaService:
    """Free draft generations per device and per account (0 disables the limit)."""

    def __init__(self, repository: QuotaRepository, limit: int) -> None:
        self._repository = repository
        self.limit = limit

    @property
    def enabled(self) -> bool:
        return self.limit > 0

    @staticmethod
    def validate_device_id(device_id: str | None) -> str:
        if device_id is None or not DEVICE_ID_PATTERN.fullmatch(device_id):
            raise DomainError(
                code=ErrorCode.INPUT_MISSING,
                message="缺少有效的设备标识，请刷新页面后重试。",
                status_code=422,
            )
        return device_id

    async def reserve(
        self, *, device_id: str, user_id: str | None, conversation_id: str
    ) -> bool:
        """Return True if a new reservation was made; raise QUOTA_EXCEEDED when exhausted."""
        created = await self._repository.reserve(
            device_id=device_id,
            user_id=user_id,
            conversation_id=conversation_id,
            limit=self.limit,
        )
        if created is None:
            raise DomainError(
                code=ErrorCode.QUOTA_EXCEEDED,
                message="这台设备的免费生成次数已用完，后续将开放更多额度。",
                status_code=403,
                details={"limit": self.limit},
            )
        return created

    async def release(self, conversation_id: str) -> None:
        await self._repository.release(conversation_id)

    async def status(self, *, device_id: str | None, user_id: str | None) -> dict[str, int | bool]:
        if not self.enabled:
            return {"limit": 0, "used": 0, "remaining": 0, "unlimited": True}
        used = await self._repository.used(device_id=device_id, user_id=user_id)
        return {
            "limit": self.limit,
            "used": used,
            "remaining": max(self.limit - used, 0),
            "unlimited": False,
        }
