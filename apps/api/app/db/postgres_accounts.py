from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import (
    MaterialFavoriteModel,
    PublishedStoryModel,
    SessionModel,
    SocialNotificationModel,
    StoryCommentModel,
    StoryLikeModel,
    StoryReportModel,
    UserBlockModel,
    UserModel,
)
from app.schemas import UserProfile
from app.services.entities import PublishedStory, SocialNotification, StoryComment, User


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
                visibility=story.visibility,
            )
            .on_conflict_do_update(
                index_elements=["conversation_id"],
                set_={
                    "title": story.title,
                    "content": story.content,
                    "visibility": story.visibility,
                },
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

    async def set_story_visibility(
        self, story_id: str, user_id: str, visibility: str
    ) -> bool:
        async with self._session_factory() as session, session.begin():
            model = await session.scalar(
                select(PublishedStoryModel).where(
                    PublishedStoryModel.id == story_id,
                    PublishedStoryModel.user_id == user_id,
                )
            )
            if model is None:
                return False
            model.visibility = visibility
            return True

    async def create_comment(self, comment: StoryComment) -> StoryComment:
        async with self._session_factory() as session, session.begin():
            session.add(
                StoryCommentModel(
                    id=comment.comment_id,
                    story_id=comment.story_id,
                    user_id=comment.user_id,
                    parent_comment_id=comment.parent_comment_id,
                    content=comment.content,
                )
            )
        stored = await self.get_comment(comment.comment_id)
        assert stored is not None
        return stored

    async def get_comment(self, comment_id: str) -> StoryComment | None:
        comments = await self._query_comments(StoryCommentModel.id == comment_id)
        return comments[0] if comments else None

    async def list_comments(self, story_ids: list[str]) -> list[StoryComment]:
        if not story_ids:
            return []
        return await self._query_comments(StoryCommentModel.story_id.in_(story_ids))

    async def delete_comment(
        self, comment_id: str, user_id: str, is_admin: bool
    ) -> bool:
        conditions = [StoryCommentModel.id == comment_id]
        if not is_admin:
            conditions.append(StoryCommentModel.user_id == user_id)
        async with self._session_factory() as session, session.begin():
            result = await session.execute(delete(StoryCommentModel).where(*conditions))
            return bool(result.rowcount)

    async def create_notification(self, notification: SocialNotification) -> None:
        async with self._session_factory() as session, session.begin():
            session.add(
                SocialNotificationModel(
                    id=notification.notification_id,
                    user_id=notification.user_id,
                    actor_id=notification.actor_id,
                    kind=notification.kind,
                    story_id=notification.story_id,
                    story_title=notification.story_title,
                    preview=notification.preview,
                    comment_id=notification.comment_id,
                )
            )

    async def list_notifications(
        self, user_id: str, limit: int
    ) -> list[SocialNotification]:
        statement = (
            select(SocialNotificationModel, UserModel.display_name)
            .join(UserModel, UserModel.id == SocialNotificationModel.actor_id)
            .where(SocialNotificationModel.user_id == user_id)
            .order_by(SocialNotificationModel.created_at.desc())
            .limit(limit)
        )
        async with self._session_factory() as session:
            rows = (await session.execute(statement)).all()
        return [
            SocialNotification(
                notification_id=model.id,
                user_id=model.user_id,
                actor_id=model.actor_id,
                actor_name=actor_name,
                kind=model.kind,
                story_id=model.story_id,
                story_title=model.story_title,
                preview=model.preview,
                comment_id=model.comment_id,
                read_at=model.read_at,
                created_at=model.created_at,
            )
            for model, actor_name in rows
        ]

    async def mark_notifications_read(self, user_id: str) -> None:
        async with self._session_factory() as session, session.begin():
            items = await session.scalars(
                select(SocialNotificationModel).where(
                    SocialNotificationModel.user_id == user_id,
                    SocialNotificationModel.read_at.is_(None),
                )
            )
            now = datetime.now(UTC)
            for item in items:
                item.read_at = now

    async def set_user_block(
        self, user_id: str, blocked_user_id: str, blocked: bool
    ) -> None:
        async with self._session_factory() as session, session.begin():
            if blocked:
                await session.execute(
                    insert(UserBlockModel)
                    .values(user_id=user_id, blocked_user_id=blocked_user_id)
                    .on_conflict_do_nothing(index_elements=["user_id", "blocked_user_id"])
                )
            else:
                await session.execute(
                    delete(UserBlockModel).where(
                        UserBlockModel.user_id == user_id,
                        UserBlockModel.blocked_user_id == blocked_user_id,
                    )
                )

    async def blocked_user_ids(self, user_id: str) -> set[str]:
        async with self._session_factory() as session:
            rows = (
                await session.execute(
                    select(UserBlockModel.user_id, UserBlockModel.blocked_user_id).where(
                        (UserBlockModel.user_id == user_id)
                        | (UserBlockModel.blocked_user_id == user_id)
                    )
                )
            ).all()
            return {
                blocked if owner == user_id else owner for owner, blocked in rows
            }

    async def is_blocked_between(self, first_user_id: str, second_user_id: str) -> bool:
        async with self._session_factory() as session:
            pair = await session.scalar(
                select(UserBlockModel.user_id).where(
                    (
                        (UserBlockModel.user_id == first_user_id)
                        & (UserBlockModel.blocked_user_id == second_user_id)
                    )
                    | (
                        (UserBlockModel.user_id == second_user_id)
                        & (UserBlockModel.blocked_user_id == first_user_id)
                    )
                )
            )
            return pair is not None

    async def report_story(
        self,
        report_id: str,
        story_id: str,
        reporter_id: str,
        reason: str,
        details: str,
    ) -> None:
        async with self._session_factory() as session, session.begin():
            await session.execute(
                insert(StoryReportModel)
                .values(
                    id=report_id,
                    story_id=story_id,
                    reporter_id=reporter_id,
                    reason=reason,
                    details=details,
                )
                .on_conflict_do_update(
                    constraint="uq_story_reports_reporter",
                    set_={"reason": reason, "details": details},
                )
            )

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
                visibility=model.visibility,
                published_at=model.published_at,
            )
            for model, author_name in rows
        ]

    async def _query_comments(self, condition: object) -> list[StoryComment]:
        parent_user = UserModel.__table__.alias("parent_user")
        parent_comment = StoryCommentModel.__table__.alias("parent_comment")
        statement = (
            select(
                StoryCommentModel,
                UserModel.display_name,
                parent_user.c.display_name.label("reply_to_name"),
            )
            .join(UserModel, UserModel.id == StoryCommentModel.user_id)
            .outerjoin(parent_comment, parent_comment.c.id == StoryCommentModel.parent_comment_id)
            .outerjoin(parent_user, parent_user.c.id == parent_comment.c.user_id)
            .where(condition)
            .order_by(StoryCommentModel.created_at, StoryCommentModel.id)
        )
        async with self._session_factory() as session:
            rows = (await session.execute(statement)).all()
        return [
            StoryComment(
                comment_id=model.id,
                story_id=model.story_id,
                user_id=model.user_id,
                author_name=author_name,
                content=model.content,
                parent_comment_id=model.parent_comment_id,
                reply_to_name=reply_to_name,
                created_at=model.created_at,
            )
            for model, author_name, reply_to_name in rows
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
