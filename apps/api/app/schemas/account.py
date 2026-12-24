from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from app.schemas.conversation import (
    ContractModel,
    ConversationMessage,
    Draft,
    StoryCard,
    UIState,
    UserProfile,
)

USERNAME_PATTERN = re.compile(r"^[a-z0-9_]{3,30}$")
PASSWORD_MIN_LENGTH = 8


def _normalize_username(value: str) -> str:
    username = value.strip().lower()
    if not USERNAME_PATTERN.fullmatch(username):
        raise ValueError("用户名需为 3-30 位字母、数字或下划线")
    return username


class RegisterRequest(ContractModel):
    username: str = Field(min_length=3, max_length=30)
    password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=128)
    display_name: str | None = Field(default=None, min_length=1, max_length=60)
    invite_code: str | None = Field(default=None, max_length=100)
    profile: UserProfile | None = None

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        return _normalize_username(value)

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if value.strip() == "" or value.isdigit() or value.isalpha():
            raise ValueError("密码需同时包含字母和数字或符号")
        return value


class LoginRequest(ContractModel):
    username: str = Field(min_length=1, max_length=30)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("username")
    @classmethod
    def normalize(cls, value: str) -> str:
        return value.strip().lower()


class UpdateMeRequest(ContractModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=60)
    profile: UserProfile | None = None


class DeleteAccountRequest(ContractModel):
    password: str = Field(min_length=1, max_length=128)


class UserOut(ContractModel):
    user_id: str
    username: str
    display_name: str
    is_admin: bool = False
    profile: UserProfile | None = None
    created_at: datetime


class AuthResponse(ContractModel):
    token: str
    expires_at: datetime
    user: UserOut


class QuotaStatus(ContractModel):
    limit: int
    used: int
    remaining: int
    unlimited: bool


class ConversationSummary(ContractModel):
    conversation_id: str
    ui_state: UIState
    title: str
    has_draft: bool
    published: bool
    updated_at: datetime | None = None


class ConversationListResponse(ContractModel):
    items: list[ConversationSummary]


class ProfileStats(ContractModel):
    stories_written: int = 0
    material_favorites: int = 0
    likes_received: int = 0


class ProfileOverview(ContractModel):
    stats: ProfileStats
    recent_stories: list[ConversationSummary]
    favorite_material_ids: list[str] = Field(default_factory=list)


class StoryCommentOut(ContractModel):
    comment_id: str
    story_id: str
    author_id: str
    author_name: str
    content: str
    parent_comment_id: str | None = None
    reply_to_name: str | None = None
    mine: bool = False
    created_at: datetime


class CreateCommentRequest(ContractModel):
    content: str = Field(min_length=1, max_length=500)
    parent_comment_id: str | None = Field(default=None, max_length=66)

    @field_validator("content")
    @classmethod
    def clean_content(cls, value: str) -> str:
        content = value.strip()
        if not content:
            raise ValueError("评论不能为空")
        return content


class PublishedStoryOut(ContractModel):
    story_id: str
    author_id: str
    title: str
    content: str
    author_name: str
    published_at: datetime
    mine: bool = False
    conversation_id: str | None = None
    likes: int = 0
    liked: bool = False
    visibility: Literal["public", "private"] = "public"
    comment_count: int = 0
    comments: list[StoryCommentOut] = Field(default_factory=list)
    image_urls: list[str] = Field(default_factory=list)


class StoryLikeResponse(ContractModel):
    story_id: str
    likes: int
    liked: bool


class CommunityListResponse(ContractModel):
    items: list[PublishedStoryOut]
    next_offset: int | None = None


class UpdateStoryVisibilityRequest(ContractModel):
    visibility: Literal["public", "private"]


class CommunityProfileOut(ContractModel):
    user_id: str
    display_name: str
    profile: UserProfile | None = None
    story_count: int = 0
    likes_received: int = 0
    stories: list[PublishedStoryOut] = Field(default_factory=list)


class SocialNotificationOut(ContractModel):
    notification_id: str
    kind: Literal["like", "comment", "reply"]
    actor_id: str
    actor_name: str
    story_id: str
    story_title: str
    preview: str = ""
    comment_id: str | None = None
    read: bool = False
    created_at: datetime


class NotificationListResponse(ContractModel):
    items: list[SocialNotificationOut]
    unread: int = 0


class ReportStoryRequest(ContractModel):
    reason: Literal["privacy", "abuse", "false_information", "other"]
    details: str = Field(default="", max_length=300)


class SocialActionResponse(ContractModel):
    ok: bool = True


class ConversationExport(ContractModel):
    conversation_id: str
    model_config_id: str | None = None
    ui_state: UIState
    profile: UserProfile | None = None
    messages: list[ConversationMessage] = Field(default_factory=list)
    story_card: StoryCard | None = None
    confirmed_story_card: StoryCard | None = None
    draft: Draft | None = None
    published: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None


class AccountExport(ContractModel):
    exported_at: datetime
    user: UserOut
    conversations: list[ConversationExport]
    published_stories: list[PublishedStoryOut]
