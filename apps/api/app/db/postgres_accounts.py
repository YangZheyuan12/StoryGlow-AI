from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import (
    MaterialFavoriteModel,
    PublishedStoryModel,
    SessionModel,
    StoryLikeModel,
    UserModel,
)
from app.schemas import UserProfile
from app.services.entities import PublishedStory, User


class PostgresAccountRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    # users ---------------------------------------------------------------------------

    async def create_user(self, user: User) -> bool:
        profile = user.profile
        statement = (
            insert(UserModel)
            .values(
                id=user.user_id,
                username=user.username,
                password_hash=user.password_hash,
                display_name=user.display_name,
                is_admin=user.is_admin,
                age_range=profile.age_range if profile else None,
                gender=profile.gender if profile else None,
                occupation=profile.occupation if profile else None,
                city=profile.city if profile else None,
                hobbies=list(profile.hobbies) if profile else [],
            )
            .on_conflict_do_nothing(index_elements=["username"])
            .returning(UserModel.id)
        )
        async with self._session_factory() as session, session.begin():
            return await session.scalar(statement) is not None

    async def get_user(self, user_id: str) -> User | None:
        async with self._session_factory() as session:
            model = await session.get(UserModel, user_id)
            return self._to_user(model) if model else None

    async def get_user_by_username(self, username: str) -> User | None:
        async with self._session_factory() as session:
            model = await session.scalar(select(UserModel).where(UserModel.username == username))
            return self._to_user(model) if model else None

    async def update_user(self, user: User) -> None:
        async with self._session_factory() as session, session.begin():
            model = await session.get(UserModel, user.user_id)
            if model is None:
                return
            model.display_name = user.display_name
            model.age_range = user.profile.age_range if user.profile else None
            model.gender = user.profile.gender if user.profile else None
            model.occupation = user.profile.occupation if user.profile else None
            model.city = user.profile.city if user.profile else None
            model.hobbies = list(user.profile.hobbies) if user.profile else []

    async def delete_user(self, user_id: str) -> None:
        # Sessions, conversations and published stories go away through ON DELETE CASCADE.
        async with self._session_factory() as session, session.begin():
            await session.execute(delete(UserModel).where(UserModel.id == user_id))

    # sessions ------------------------------------------------------------------------

    async def create_session(self, user_id: str, token_hash: str, expires_at: datetime) -> None:
        async with self._session_factory() as session, session.begin():
            session.add(SessionModel(user_id=user_id, token_hash=token_hash, expires_at=expires_at))

    async def get_user_by_token_hash(self, token_hash: str, now: datetime) -> User | None:
        async with self._session_factory() as session:
            model = await session.scalar(
                select(UserModel)
                .join(SessionModel, SessionModel.user_id == UserModel.id)
                .where(SessionModel.token_hash == token_hash, SessionModel.expires_at > now)
            )
            return self._to_user(model) if model else None

    async def delete_session(self, token_hash: str) -> None:
        async with self._session_factory() as session, session.begin():
            await session.execute(
                delete(SessionModel).where(SessionModel.token_hash == token_hash)
            )

    # published stories ---------------------------------------------------------------

    async def upsert_story(self, story: PublishedStory) -> PublishedStory:
        statement = (
            insert(PublishedStoryModel)
            .values(
                id=story.story_id,
                conversation_id=story.conversation_id,
                user_id=story.user_id,
                title=story.title,
                content=story.content,
            )
            .on_conflict_do_update(
                index_elements=["conversation_id"],
                set_={"title": story.title, "content": story.content},
            )
            .returning(PublishedStoryModel.id)
        )
        async with self._session_factory() as session, session.begin():
            story_id = await session.scalar(statement)
        stories = await self._query(PublishedStoryModel.id == story_id)
        return stories[0]

    async def delete_story(self, conversation_id: str, user_id: str) -> None:
        async with self._session_factory() as session, session.begin():
            await session.execute(
                delete(PublishedStoryModel).where(
                    PublishedStoryModel.conversation_id == conversation_id,
                    PublishedStoryModel.user_id == user_id,
                )
            )

    async def list_stories(self, limit: int, offset: int) -> list[PublishedStory]:
        return await self._query(limit=limit, offset=offset)

    async def list_stories_for_user(self, user_id: str) -> list[PublishedStory]:
        return await self._query(PublishedStoryModel.user_id == user_id)

    async def get_story(self, story_id: str) -> PublishedStory | None:
        stories = await self._query(PublishedStoryModel.id == story_id, limit=1)
        return stories[0] if stories else None

    async def set_story_like(self, story_id: str, user_id: str, liked: bool) -> bool:
        async with self._session_factory() as session, session.begin():
            exists = await session.scalar(
                select(PublishedStoryModel.id).where(PublishedStoryModel.id == story_id)
            )
            if exists is None:
                return False
            if liked:
                await session.execute(
                    insert(StoryLikeModel)
                    .values(story_id=story_id, user_id=user_id)
                    .on_conflict_do_nothing(index_elements=["story_id", "user_id"])
                )
            else:
                await session.execute(
                    delete(StoryLikeModel).where(
                        StoryLikeModel.story_id == story_id,
                        StoryLikeModel.user_id == user_id,
                    )
                )
            return True

    async def liked_story_ids(self, user_id: str) -> set[str]:
        async with self._session_factory() as session:
            result = await session.scalars(
                select(StoryLikeModel.story_id).where(StoryLikeModel.user_id == user_id)
            )
            return set(result.all())

    async def story_like_counts(self, story_ids: list[str]) -> dict[str, int]:
        if not story_ids:
            return {}
        statement = (
            select(StoryLikeModel.story_id, func.count())
            .where(StoryLikeModel.story_id.in_(story_ids))
            .group_by(StoryLikeModel.story_id)
        )
        async with self._session_factory() as session:
            rows = (await session.execute(statement)).all()
        counts = {story_id: count for story_id, count in rows}
        return {story_id: counts.get(story_id, 0) for story_id in story_ids}

    async def likes_received(self, user_id: str) -> int:
        statement = (
            select(func.count())
            .select_from(StoryLikeModel)
            .join(PublishedStoryModel, PublishedStoryModel.id == StoryLikeModel.story_id)
            .where(PublishedStoryModel.user_id == user_id)
        )
        async with self._session_factory() as session:
            return int(await session.scalar(statement) or 0)

    async def material_favorite_ids(self, user_id: str) -> set[str]:
        async with self._session_factory() as session:
            result = await session.scalars(
                select(MaterialFavoriteModel.material_id).where(
                    MaterialFavoriteModel.user_id == user_id
                )
            )
            return set(result.all())

    async def set_material_favorite(
        self, user_id: str, material_id: str, favorite: bool
    ) -> None:
        async with self._session_factory() as session, session.begin():
            if favorite:
                await session.execute(
                    insert(MaterialFavoriteModel)
                    .values(user_id=user_id, material_id=material_id)
                    .on_conflict_do_nothing(index_elements=["user_id", "material_id"])
                )
            else:
                await session.execute(
                    delete(MaterialFavoriteModel).where(
                        MaterialFavoriteModel.user_id == user_id,
                        MaterialFavoriteModel.material_id == material_id,
                    )
                )

    async def _query(
        self,
        condition: object | None = None,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[PublishedStory]:
        statement = (
            select(PublishedStoryModel, UserModel.display_name)
            .join(UserModel, UserModel.id == PublishedStoryModel.user_id)
            .order_by(PublishedStoryModel.published_at.desc(), PublishedStoryModel.id)
            .offset(offset)
        )
        if condition is not None:
            statement = statement.where(condition)
        if limit is not None:
            statement = statement.limit(limit)
        async with self._session_factory() as session:
            rows = (await session.execute(statement)).all()
        return [
            PublishedStory(
                story_id=model.id,
                conversation_id=model.conversation_id,
                user_id=model.user_id,
                author_name=author_name,
                title=model.title,
                content=model.content,
                published_at=model.published_at,
            )
            for model, author_name in rows
        ]

    @staticmethod
    def _to_user(model: UserModel) -> User:
        has_profile = model.age_range is not None and model.gender is not None
        return User(
            user_id=model.id,
            username=model.username,
            password_hash=model.password_hash,
            display_name=model.display_name,
            is_admin=model.is_admin,
            profile=(
                UserProfile(
                    ageRange=model.age_range,
                    gender=model.gender,
                    hobbies=list(model.hobbies or []),
                    occupation=model.occupation,
                    city=model.city,
                )
                if has_profile
                else None
            ),
            created_at=model.created_at,
        )
