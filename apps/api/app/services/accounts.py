from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
import time
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import uuid4

from app.schemas import ErrorCode, UserProfile
from app.schemas.account import (
    AccountExport,
    AuthResponse,
    CommunityListResponse,
    ConversationExport,
    ConversationListResponse,
    ConversationSummary,
    ProfileOverview,
    ProfileStats,
    PublishedStoryOut,
    StoryLikeResponse,
    UserOut,
)
from app.services.entities import Conversation, PublishedStory, User
from app.services.errors import DomainError
from app.services.model_runs import InMemoryModelRunRepository
from app.services.repositories import ConversationRepository

SESSION_LIFETIME = timedelta(days=30)
MAX_FAILED_LOGINS = 5
LOCKOUT_SECONDS = 15 * 60
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1


# --- password and token primitives ------------------------------------------------------


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_hex, digest_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        digest = hashlib.scrypt(
            password.encode(),
            salt=bytes.fromhex(salt_hex),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(digest_hex) // 2,
        )
    except ValueError:
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# Verified against when a username does not exist, so timing does not reveal valid names.
_DUMMY_HASH = hash_password("storyglow-dummy-password")


# --- repository -------------------------------------------------------------------------


class AccountRepository(Protocol):
    async def create_user(self, user: User) -> bool: ...

    async def get_user(self, user_id: str) -> User | None: ...

    async def get_user_by_username(self, username: str) -> User | None: ...

    async def update_user(self, user: User) -> None: ...

    async def delete_user(self, user_id: str) -> None: ...

    async def create_session(
        self, user_id: str, token_hash: str, expires_at: datetime
    ) -> None: ...

    async def get_user_by_token_hash(self, token_hash: str, now: datetime) -> User | None: ...

    async def delete_session(self, token_hash: str) -> None: ...

    async def upsert_story(self, story: PublishedStory) -> PublishedStory: ...

    async def delete_story(self, conversation_id: str, user_id: str) -> None: ...

    async def list_stories(self, limit: int, offset: int) -> list[PublishedStory]: ...

    async def list_stories_for_user(self, user_id: str) -> list[PublishedStory]: ...

    async def get_story(self, story_id: str) -> PublishedStory | None: ...

    async def set_story_like(self, story_id: str, user_id: str, liked: bool) -> bool: ...

    async def liked_story_ids(self, user_id: str) -> set[str]: ...

    async def story_like_counts(self, story_ids: list[str]) -> dict[str, int]: ...

    async def likes_received(self, user_id: str) -> int: ...

    async def material_favorite_ids(self, user_id: str) -> set[str]: ...

    async def set_material_favorite(
        self, user_id: str, material_id: str, favorite: bool
    ) -> None: ...


class InMemoryAccountRepository:
    def __init__(self) -> None:
        self._users: dict[str, User] = {}
        self._sessions: dict[str, tuple[str, datetime]] = {}
        self._stories: dict[str, PublishedStory] = {}  # keyed by conversation_id
        self._story_likes: dict[str, set[str]] = {}
        self._material_favorites: dict[str, set[str]] = {}
        self._lock = asyncio.Lock()

    async def create_user(self, user: User) -> bool:
        async with self._lock:
            if any(item.username == user.username for item in self._users.values()):
                return False
            self._users[user.user_id] = deepcopy(user)
            return True

    async def get_user(self, user_id: str) -> User | None:
        async with self._lock:
            return deepcopy(self._users.get(user_id))

    async def get_user_by_username(self, username: str) -> User | None:
        async with self._lock:
            for user in self._users.values():
                if user.username == username:
                    return deepcopy(user)
            return None

    async def update_user(self, user: User) -> None:
        async with self._lock:
            if user.user_id in self._users:
                self._users[user.user_id] = deepcopy(user)

    async def delete_user(self, user_id: str) -> None:
        async with self._lock:
            self._users.pop(user_id, None)
            self._sessions = {
                key: value for key, value in self._sessions.items() if value[0] != user_id
            }
            self._stories = {
                key: story for key, story in self._stories.items() if story.user_id != user_id
            }
            self._story_likes = {
                story_id: {liker for liker in likers if liker != user_id}
                for story_id, likers in self._story_likes.items()
                if any(story.story_id == story_id for story in self._stories.values())
            }
            self._material_favorites.pop(user_id, None)

    async def create_session(self, user_id: str, token_hash: str, expires_at: datetime) -> None:
        async with self._lock:
            self._sessions[token_hash] = (user_id, expires_at)

    async def get_user_by_token_hash(self, token_hash: str, now: datetime) -> User | None:
        async with self._lock:
            session = self._sessions.get(token_hash)
            if session is None or session[1] <= now:
                return None
            return deepcopy(self._users.get(session[0]))

    async def delete_session(self, token_hash: str) -> None:
        async with self._lock:
            self._sessions.pop(token_hash, None)

    async def upsert_story(self, story: PublishedStory) -> PublishedStory:
        async with self._lock:
            existing = self._stories.get(story.conversation_id)
            if existing is not None:
                story.story_id = existing.story_id
            self._stories[story.conversation_id] = deepcopy(story)
            return self._with_author(story)

    async def delete_story(self, conversation_id: str, user_id: str) -> None:
        async with self._lock:
            story = self._stories.get(conversation_id)
            if story is not None and story.user_id == user_id:
                self._story_likes.pop(story.story_id, None)
                del self._stories[conversation_id]

    async def list_stories(self, limit: int, offset: int) -> list[PublishedStory]:
        async with self._lock:
            ordered = sorted(self._stories.values(), key=lambda s: s.published_at, reverse=True)
            return [self._with_author(story) for story in ordered[offset : offset + limit]]

    async def list_stories_for_user(self, user_id: str) -> list[PublishedStory]:
        async with self._lock:
            mine = [story for story in self._stories.values() if story.user_id == user_id]
            mine.sort(key=lambda s: s.published_at, reverse=True)
            return [self._with_author(story) for story in mine]

    async def get_story(self, story_id: str) -> PublishedStory | None:
        async with self._lock:
            story = next(
                (item for item in self._stories.values() if item.story_id == story_id), None
            )
            return self._with_author(story) if story is not None else None

    async def set_story_like(self, story_id: str, user_id: str, liked: bool) -> bool:
        async with self._lock:
            if not any(story.story_id == story_id for story in self._stories.values()):
                return False
            likers = self._story_likes.setdefault(story_id, set())
            if liked:
                likers.add(user_id)
            else:
                likers.discard(user_id)
            return True

    async def liked_story_ids(self, user_id: str) -> set[str]:
        async with self._lock:
            return {
                story_id for story_id, likers in self._story_likes.items() if user_id in likers
            }

    async def story_like_counts(self, story_ids: list[str]) -> dict[str, int]:
        async with self._lock:
            return {story_id: len(self._story_likes.get(story_id, set())) for story_id in story_ids}

    async def likes_received(self, user_id: str) -> int:
        async with self._lock:
            story_ids = {
                story.story_id for story in self._stories.values() if story.user_id == user_id
            }
            return sum(len(self._story_likes.get(story_id, set())) for story_id in story_ids)

    async def material_favorite_ids(self, user_id: str) -> set[str]:
        async with self._lock:
            return set(self._material_favorites.get(user_id, set()))

    async def set_material_favorite(
        self, user_id: str, material_id: str, favorite: bool
    ) -> None:
        async with self._lock:
            favorites = self._material_favorites.setdefault(user_id, set())
            if favorite:
                favorites.add(material_id)
            else:
                favorites.discard(material_id)

    def _with_author(self, story: PublishedStory) -> PublishedStory:
        copy = deepcopy(story)
        author = self._users.get(story.user_id)
        if author is not None:
            copy.author_name = author.display_name
        return copy


# --- service ----------------------------------------------------------------------------


def _unauthorized(message: str = "请先登录。") -> DomainError:
    return DomainError(code=ErrorCode.UNAUTHORIZED, message=message, status_code=401)


class AccountService:
    def __init__(
        self,
        accounts: AccountRepository,
        conversations: ConversationRepository,
        *,
        invite_code: str = "",
        memory_runs: InMemoryModelRunRepository | None = None,
    ) -> None:
        self._accounts = accounts
        self._conversations = conversations
        self._invite_code = invite_code
        self._memory_runs = memory_runs
        self._failures: dict[str, tuple[int, float]] = {}

    # authentication ------------------------------------------------------------------

    async def register(
        self,
        *,
        username: str,
        password: str,
        display_name: str | None,
        invite_code: str | None,
        profile: UserProfile | None,
    ) -> AuthResponse:
        if self._invite_code and not secrets.compare_digest(
            (invite_code or "").encode(), self._invite_code.encode()
        ):
            raise DomainError(
                code=ErrorCode.INVALID_INVITE_CODE,
                message="邀请码不正确。",
                status_code=403,
            )
        user = User(
            user_id=f"u_{uuid4().hex}",
            username=username,
            password_hash=await asyncio.to_thread(hash_password, password),
            display_name=display_name or username,
            profile=profile,
        )
        if not await self._accounts.create_user(user):
            raise DomainError(
                code=ErrorCode.USERNAME_TAKEN,
                message="该用户名已被使用。",
                status_code=409,
            )
        return await self._issue_session(user)

    async def login(self, *, username: str, password: str) -> AuthResponse:
        self._check_lockout(username)
        user = await self._accounts.get_user_by_username(username)
        stored = user.password_hash if user else _DUMMY_HASH
        valid = await asyncio.to_thread(verify_password, password, stored)
        if user is None or not valid:
            self._record_failure(username)
            raise DomainError(
                code=ErrorCode.INVALID_CREDENTIALS,
                message="用户名或密码不正确。",
                status_code=401,
            )
        self._failures.pop(username, None)
        return await self._issue_session(user)

    async def authenticate(self, token: str | None) -> User:
        if not token:
            raise _unauthorized()
        user = await self._accounts.get_user_by_token_hash(hash_token(token), datetime.now(UTC))
        if user is None:
            raise _unauthorized("登录已过期，请重新登录。")
        return user

    async def logout(self, token: str) -> None:
        await self._accounts.delete_session(hash_token(token))

    def _check_lockout(self, username: str) -> None:
        count, since = self._failures.get(username, (0, 0.0))
        if count >= MAX_FAILED_LOGINS:
            if time.monotonic() - since < LOCKOUT_SECONDS:
                raise DomainError(
                    code=ErrorCode.TOO_MANY_ATTEMPTS,
                    message="尝试次数过多，请 15 分钟后再试。",
                    status_code=429,
                    retryable=True,
                )
            self._failures.pop(username, None)

    def _record_failure(self, username: str) -> None:
        count, since = self._failures.get(username, (0, 0.0))
        self._failures[username] = (count + 1, time.monotonic() if count == 0 else since)

    async def _issue_session(self, user: User) -> AuthResponse:
        token = f"sg_{secrets.token_urlsafe(32)}"
        expires_at = datetime.now(UTC) + SESSION_LIFETIME
        await self._accounts.create_session(user.user_id, hash_token(token), expires_at)
        return AuthResponse(token=token, expires_at=expires_at, user=self.to_user_out(user))

    @staticmethod
    def to_user_out(user: User) -> UserOut:
        return UserOut(
            user_id=user.user_id,
            username=user.username,
            display_name=user.display_name,
            is_admin=user.is_admin,
            profile=user.profile,
            created_at=user.created_at,
        )

    # profile -------------------------------------------------------------------------

    async def update_me(
        self, user: User, *, display_name: str | None, profile: UserProfile | None
    ) -> UserOut:
        if display_name is not None:
            user.display_name = display_name
        if profile is not None:
            user.profile = profile
        await self._accounts.update_user(user)
        return self.to_user_out(user)

    # conversations -------------------------------------------------------------------

    async def list_conversations(self, user: User) -> ConversationListResponse:
        conversations = await self._conversations.list_for_user(user.user_id)
        stories = await self._accounts.list_stories_for_user(user.user_id)
        published = {story.conversation_id for story in stories}
        summaries = self._conversation_summaries(conversations, published)
        return ConversationListResponse(items=summaries)

    async def overview(self, user: User) -> ProfileOverview:
        conversations = await self._conversations.list_for_user(user.user_id)
        stories = await self._accounts.list_stories_for_user(user.user_id)
        published = {story.conversation_id for story in stories}
        summaries = self._conversation_summaries(conversations, published)
        favorite_ids = sorted(await self._accounts.material_favorite_ids(user.user_id))
        return ProfileOverview(
            stats=ProfileStats(
                stories_written=len(summaries),
                material_favorites=len(favorite_ids),
                likes_received=await self._accounts.likes_received(user.user_id),
            ),
            recent_stories=summaries[:3],
            favorite_material_ids=favorite_ids,
        )

    @classmethod
    def _conversation_summaries(
        cls, conversations: list[Conversation], published: set[str]
    ) -> list[ConversationSummary]:
        return [
            ConversationSummary(
                conversation_id=item.conversation_id,
                ui_state=item.ui_state,
                title=cls._title(item),
                has_draft=item.draft is not None,
                published=item.conversation_id in published,
                updated_at=item.updated_at,
            )
            for item in conversations
            if cls._is_meaningful(item)
        ]

    @staticmethod
    def _is_meaningful(conversation: Conversation) -> bool:
        return bool(
            conversation.story_card
            or conversation.confirmed_story_card
            or conversation.draft
            or conversation.answers
            or any(
                message.role.value == "user" and message.text.strip()
                for message in conversation.messages
            )
        )

    @staticmethod
    def _title(conversation: Conversation) -> str:
        card = conversation.confirmed_story_card or conversation.story_card
        if card is not None:
            return card.title
        for message in conversation.messages:
            if message.role.value == "user":
                return message.text[:30]
        return "未命名的故事"

    # community -----------------------------------------------------------------------

    async def publish(self, user: User, conversation_id: str) -> PublishedStoryOut:
        conversation = await self._conversations.get(conversation_id)
        if conversation is None or conversation.user_id != user.user_id:
            raise DomainError(
                code=ErrorCode.CONVERSATION_NOT_FOUND,
                message="没有找到这个故事会话。",
                status_code=404,
            )
        if conversation.draft is None:
            raise DomainError(
                code=ErrorCode.ACTION_NOT_ALLOWED,
                message="请先生成成稿，再发布到社区。",
                status_code=409,
            )
        if not conversation.draft.approved:
            raise DomainError(
                code=ErrorCode.ACTION_NOT_ALLOWED,
                message="成稿还有需要修改的地方，暂时不能发布。",
                status_code=409,
            )
        card = conversation.confirmed_story_card or conversation.story_card
        story = await self._accounts.upsert_story(
            PublishedStory(
                story_id=f"p_{uuid4().hex}",
                conversation_id=conversation_id,
                user_id=user.user_id,
                author_name=user.display_name,
                title=card.title if card is not None else self._title(conversation),
                content=conversation.draft.content,
            )
        )
        return self._story_out(story, viewer_id=user.user_id)

    async def delete_conversation(self, user: User, conversation_id: str) -> None:
        if not await self._conversations.delete_owned(conversation_id, user.user_id):
            raise DomainError(
                code=ErrorCode.CONVERSATION_NOT_FOUND,
                message="没有找到这篇故事。",
                status_code=404,
            )
        if self._memory_runs is not None:
            await self._memory_runs.delete_owned(conversation_id, user.user_id)
        # In-memory community posts are stored separately.
        await self._accounts.delete_story(conversation_id, user.user_id)

    async def unpublish(self, user: User, conversation_id: str) -> None:
        await self._accounts.delete_story(conversation_id, user.user_id)

    async def community(self, viewer: User, *, limit: int, offset: int) -> CommunityListResponse:
        stories = await self._accounts.list_stories(limit + 1, offset)
        visible = stories[:limit]
        story_ids = [story.story_id for story in visible]
        like_counts = await self._accounts.story_like_counts(story_ids)
        liked = await self._accounts.liked_story_ids(viewer.user_id)
        return CommunityListResponse(
            items=[
                self._story_out(
                    story,
                    viewer_id=viewer.user_id,
                    likes=like_counts.get(story.story_id, 0),
                    liked=story.story_id in liked,
                )
                for story in visible
            ],
            next_offset=offset + limit if len(stories) > limit else None,
        )

    async def set_story_like(
        self, viewer: User, story_id: str, *, liked: bool
    ) -> StoryLikeResponse:
        story = await self._accounts.get_story(story_id)
        if story is None:
            raise DomainError(
                code=ErrorCode.ACTION_NOT_ALLOWED,
                message="这篇故事已不存在或已撤回。",
                status_code=404,
            )
        if story.user_id == viewer.user_id:
            raise DomainError(
                code=ErrorCode.ACTION_NOT_ALLOWED,
                message="不能给自己的故事点赞。",
                status_code=409,
            )
        await self._accounts.set_story_like(story_id, viewer.user_id, liked)
        counts = await self._accounts.story_like_counts([story_id])
        return StoryLikeResponse(story_id=story_id, likes=counts.get(story_id, 0), liked=liked)

    async def set_material_favorite(
        self, user: User, material_id: str, *, favorite: bool
    ) -> ProfileOverview:
        await self._accounts.set_material_favorite(user.user_id, material_id, favorite)
        return await self.overview(user)

    @staticmethod
    def _story_out(
        story: PublishedStory, *, viewer_id: str, likes: int = 0, liked: bool = False
    ) -> PublishedStoryOut:
        mine = story.user_id == viewer_id
        return PublishedStoryOut(
            story_id=story.story_id,
            title=story.title,
            content=story.content,
            author_name=story.author_name,
            published_at=story.published_at,
            mine=mine,
            conversation_id=story.conversation_id if mine else None,
            likes=likes,
            liked=liked,
        )

    # export and deletion -------------------------------------------------------------

    async def export(self, user: User) -> AccountExport:
        conversations = await self._conversations.list_for_user(user.user_id)
        stories = await self._accounts.list_stories_for_user(user.user_id)
        published = {story.conversation_id for story in stories}
        return AccountExport(
            exported_at=datetime.now(UTC),
            user=self.to_user_out(user),
            conversations=[
                ConversationExport(
                    conversation_id=item.conversation_id,
                    model_config_id=item.model_config_id,
                    ui_state=item.ui_state,
                    profile=item.profile,
                    messages=item.messages,
                    story_card=item.story_card,
                    confirmed_story_card=item.confirmed_story_card,
                    draft=item.draft,
                    published=item.conversation_id in published,
                    created_at=item.created_at,
                    updated_at=item.updated_at,
                )
                for item in conversations
            ],
            published_stories=[
                self._story_out(story, viewer_id=user.user_id) for story in stories
            ],
        )

    async def delete_account(self, user: User, *, password: str) -> None:
        self._check_lockout(user.username)
        if not await asyncio.to_thread(verify_password, password, user.password_hash):
            self._record_failure(user.username)
            raise DomainError(
                code=ErrorCode.INVALID_CREDENTIALS,
                message="密码不正确，账号未注销。",
                status_code=401,
            )
        await self._conversations.delete_for_user(user.user_id)
        await self._accounts.delete_user(user.user_id)
