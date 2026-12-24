import os
from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.settings import Settings
from app.main import create_app
from app.schemas import Draft, DraftVerification, StoryCard, UIState, VerificationStatus
from app.services.accounts import AccountService, InMemoryAccountRepository
from app.services.entities import Conversation, InteractionRecord, User
from app.services.repositories import InMemoryConversationRepository

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
PASSWORD = "correct-horse-9"
INVITE = "inside-only"
PROFILE = {"ageRange": "55-64", "gender": "女", "hobbies": ["跳舞"]}


@pytest.fixture(
    params=[
        "memory",
        pytest.param(
            "postgres",
            marks=pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL is not set"),
        ),
    ]
)
def client(request: pytest.FixtureRequest) -> Iterator[TestClient]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        auth_required=True,
        registration_invite_code=INVITE,
        storage_backend=request.param,
        agent_backend="mock",
        database_url=TEST_DATABASE_URL or Settings(_env_file=None).database_url,
    )
    with TestClient(create_app(settings=settings)) as test_client:
        yield test_client


def register(client: TestClient, **overrides: object) -> dict:
    body = {
        "username": f"user_{uuid4().hex[:10]}",
        "password": PASSWORD,
        "invite_code": INVITE,
        **overrides,
    }
    response = client.post("/api/v1/auth/register", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def auth(session: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {session['token']}"}


def mutation(version: int) -> dict[str, object]:
    return {"request_id": str(uuid4()), "expected_version": version}


def new_conversation(client: TestClient, session: dict) -> dict:
    response = client.post(
        "/api/v1/conversations", json={"request_id": str(uuid4())}, headers=auth(session)
    )
    assert response.status_code == 201, response.text
    return response.json()


def story_to_draft(client: TestClient, session: dict) -> str:
    conversation = new_conversation(client, session)
    cid = conversation["conversation_id"]
    steps = [
        ("turns", {"answer": "退休后，我第一次参加了社区舞蹈队。"}),
        ("organize", {}),
        ("story-card/confirm", {}),
        ("draft", {}),
    ]
    for path, extra in steps:
        response = client.post(
            f"/api/v1/conversations/{cid}/{path}",
            json={**mutation(conversation["version"]), **extra},
            headers=auth(session),
        )
        assert response.status_code == 200, (path, response.text)
        conversation = response.json()
    assert conversation["draft"] is not None
    return cid


def login(client: TestClient, username: str, password: str):
    return client.post("/api/v1/auth/login", json={"username": username, "password": password})


def test_register_login_me_and_logout(client: TestClient) -> None:
    session = register(client, display_name="小舞", profile=PROFILE)
    username = session["user"]["username"]
    assert session["user"]["display_name"] == "小舞"
    assert "password" not in str(session).lower()

    me = client.get("/api/v1/me", headers=auth(session))
    assert me.status_code == 200
    assert me.json()["profile"]["ageRange"] == "55-64"

    second = login(client, username.upper(), PASSWORD)
    assert second.status_code == 200
    second_session = second.json()

    assert client.post("/api/v1/auth/logout", headers=auth(second_session)).status_code == 204
    assert client.get("/api/v1/me", headers=auth(second_session)).status_code == 401
    assert client.get("/api/v1/me", headers=auth(session)).status_code == 200


def test_update_me(client: TestClient) -> None:
    session = register(client)
    response = client.patch(
        "/api/v1/me",
        json={"display_name": "新昵称", "profile": PROFILE},
        headers=auth(session),
    )
    assert response.status_code == 200
    assert response.json()["display_name"] == "新昵称"
    assert client.get("/api/v1/me", headers=auth(session)).json()["profile"]["hobbies"] == ["跳舞"]


def test_registration_rules(client: TestClient) -> None:
    username = register(client)["user"]["username"]
    base = {"password": PASSWORD, "invite_code": INVITE}

    taken = client.post("/api/v1/auth/register", json={**base, "username": username})
    assert taken.status_code == 409
    assert taken.json()["error"]["code"] == "USERNAME_TAKEN"

    wrong_invite = client.post(
        "/api/v1/auth/register",
        json={**base, "username": "someone_new", "invite_code": "nope"},
    )
    assert wrong_invite.status_code == 403
    assert wrong_invite.json()["error"]["code"] == "INVALID_INVITE_CODE"

    for bad in (
        {"username": "ab"},
        {"username": "has space"},
        {"password": "short1"},
        {"password": "onlyletters"},
    ):
        response = client.post(
            "/api/v1/auth/register", json={**base, "username": "valid_name", **bad}
        )
        assert response.status_code == 422, bad


def test_login_failures_are_uniform_and_locked_out(client: TestClient) -> None:
    username = register(client)["user"]["username"]

    wrong = login(client, username, "wrong-pass1")
    unknown = login(client, "nobody_here", "wrong-pass1")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]

    for _ in range(4):
        login(client, username, "wrong-pass1")
    locked = login(client, username, PASSWORD)
    assert locked.status_code == 429
    assert locked.json()["error"]["code"] == "TOO_MANY_ATTEMPTS"


def test_conversations_require_login_and_belong_to_their_owner(client: TestClient) -> None:
    anonymous = client.post("/api/v1/conversations", json={"request_id": str(uuid4())})
    assert anonymous.status_code == 401
    assert anonymous.json()["error"]["code"] == "UNAUTHORIZED"

    alice, bob = register(client), register(client)
    cid = new_conversation(client, alice)["conversation_id"]

    assert client.get(f"/api/v1/conversations/{cid}", headers=auth(alice)).status_code == 200
    stolen = client.get(f"/api/v1/conversations/{cid}", headers=auth(bob))
    missing = client.get("/api/v1/conversations/c_missing", headers=auth(bob))
    assert stolen.status_code == missing.status_code == 404
    assert stolen.json()["error"]["code"] == missing.json()["error"]["code"]

    attack = client.post(
        f"/api/v1/conversations/{cid}/turns",
        json={**mutation(1), "answer": "hijack"},
        headers=auth(bob),
    )
    assert attack.status_code == 404


def test_new_conversation_inherits_account_profile(client: TestClient) -> None:
    session = register(client, profile={"ageRange": "65+", "gender": "男", "hobbies": ["钓鱼"]})
    cid = new_conversation(client, session)["conversation_id"]
    export = client.get("/api/v1/me/export", headers=auth(session)).json()
    stored = next(c for c in export["conversations"] if c["conversation_id"] == cid)
    assert stored["profile"]["hobbies"] == ["钓鱼"]


def test_profile_overview_keeps_old_story_as_draft_when_starting_new_one(
    client: TestClient,
) -> None:
    session = register(client)
    first = new_conversation(client, session)

    empty = client.get("/api/v1/me/overview", headers=auth(session)).json()
    assert empty["stats"]["stories_written"] == 0

    response = client.post(
        f"/api/v1/conversations/{first['conversation_id']}/turns",
        json={**mutation(first["version"]), "answer": "我第一次参加社区舞蹈队，很紧张。"},
        headers=auth(session),
    )
    assert response.status_code == 200
    new_conversation(client, session)

    overview = client.get("/api/v1/me/overview", headers=auth(session)).json()
    assert overview["stats"]["stories_written"] == 1
    assert len(overview["recent_stories"]) == 1
    saved = overview["recent_stories"][0]
    assert saved["conversation_id"] == first["conversation_id"]
    assert saved["published"] is False
    assert saved["ui_state"] != "complete"


def test_material_favorites_are_persisted_in_profile_overview(client: TestClient) -> None:
    session = register(client)

    added = client.post("/api/v1/me/material-favorites/4", headers=auth(session))
    assert added.status_code == 200
    assert added.json()["stats"]["material_favorites"] == 1
    assert added.json()["favorite_material_ids"] == ["4"]

    # Repeating the same action is idempotent.
    repeated = client.post("/api/v1/me/material-favorites/4", headers=auth(session))
    assert repeated.json()["stats"]["material_favorites"] == 1

    removed = client.delete("/api/v1/me/material-favorites/4", headers=auth(session))
    assert removed.status_code == 200
    assert removed.json()["stats"]["material_favorites"] == 0
    assert removed.json()["favorite_material_ids"] == []


def test_publish_to_community_and_unpublish(client: TestClient) -> None:
    author, reader = register(client, display_name="作者甲"), register(client)
    cid = story_to_draft(client, author)

    assert (
        client.post("/api/v1/conversations/c_missing/publish", headers=auth(author)).status_code
        == 404
    )
    assert (
        client.post(f"/api/v1/conversations/{cid}/publish", headers=auth(reader)).status_code
        == 404
    )

    published = client.post(f"/api/v1/conversations/{cid}/publish", headers=auth(author))
    assert published.status_code == 201
    again = client.post(f"/api/v1/conversations/{cid}/publish", headers=auth(author))
    assert again.json()["story_id"] == published.json()["story_id"]

    seen = client.get("/api/v1/community/stories", headers=auth(reader)).json()
    story = next(s for s in seen["items"] if s["story_id"] == published.json()["story_id"])
    assert story["author_name"] == "作者甲"
    assert story["mine"] is False and story["conversation_id"] is None

    mine = client.get("/api/v1/me/conversations", headers=auth(author)).json()["items"]
    assert [item["published"] for item in mine if item["conversation_id"] == cid] == [True]
    assert client.get("/api/v1/community/stories").status_code == 401

    # Another user cannot withdraw someone else's story.
    client.delete(f"/api/v1/conversations/{cid}/publish", headers=auth(reader))
    still = client.get("/api/v1/community/stories", headers=auth(reader)).json()["items"]
    assert any(s["story_id"] == story["story_id"] for s in still)

    deleted = client.delete(f"/api/v1/conversations/{cid}/publish", headers=auth(author))
    assert deleted.status_code == 204
    gone = client.get("/api/v1/community/stories", headers=auth(reader)).json()["items"]
    assert all(s["story_id"] != story["story_id"] for s in gone)


def test_story_likes_are_persisted_and_counted_for_the_author(client: TestClient) -> None:
    author, reader = register(client), register(client)
    cid = story_to_draft(client, author)
    story = client.post(
        f"/api/v1/conversations/{cid}/publish", headers=auth(author)
    ).json()
    story_id = story["story_id"]

    own = client.post(f"/api/v1/community/stories/{story_id}/like", headers=auth(author))
    assert own.status_code == 409

    liked = client.post(f"/api/v1/community/stories/{story_id}/like", headers=auth(reader))
    assert liked.status_code == 200
    assert liked.json()["liked"] is True
    assert liked.json()["likes"] == 1

    repeated = client.post(f"/api/v1/community/stories/{story_id}/like", headers=auth(reader))
    assert repeated.json()["likes"] == 1
    feed_story = next(
        item
        for item in client.get("/api/v1/community/stories", headers=auth(reader)).json()["items"]
        if item["story_id"] == story_id
    )
    assert feed_story["liked"] is True
    assert feed_story["likes"] == 1
    assert client.get("/api/v1/me/overview", headers=auth(author)).json()["stats"][
        "likes_received"
    ] == 1

    unliked = client.delete(
        f"/api/v1/community/stories/{story_id}/like", headers=auth(reader)
    )
    assert unliked.json()["liked"] is False
    assert unliked.json()["likes"] == 0


def test_community_comments_replies_notifications_privacy_and_blocks(
    client: TestClient,
) -> None:
    author = register(client, display_name="故事作者")
    reader = register(client, display_name="热心读者")
    third = register(client, display_name="另一位读者")
    cid = story_to_draft(client, author)
    story = client.post(
        f"/api/v1/conversations/{cid}/publish", headers=auth(author)
    ).json()
    story_id = story["story_id"]

    comment = client.post(
        f"/api/v1/community/stories/{story_id}/comments",
        headers=auth(reader),
        json={"content": "这段经历很打动我。"},
    )
    assert comment.status_code == 201
    assert comment.json()["author_name"] == "热心读者"

    reply = client.post(
        f"/api/v1/community/stories/{story_id}/comments",
        headers=auth(author),
        json={
            "content": "谢谢您的鼓励！",
            "parent_comment_id": comment.json()["comment_id"],
        },
    )
    assert reply.status_code == 201
    assert reply.json()["reply_to_name"] == "热心读者"

    feed = client.get("/api/v1/community/stories", headers=auth(third)).json()["items"]
    post = next(item for item in feed if item["story_id"] == story_id)
    assert post["comment_count"] == 2
    assert [item["content"] for item in post["comments"]] == [
        "这段经历很打动我。",
        "谢谢您的鼓励！",
    ]

    author_messages = client.get("/api/v1/me/notifications", headers=auth(author)).json()
    assert author_messages["unread"] == 1
    assert author_messages["items"][0]["kind"] == "comment"
    reader_messages = client.get("/api/v1/me/notifications", headers=auth(reader)).json()
    assert reader_messages["items"][0]["kind"] == "reply"
    assert client.post("/api/v1/me/notifications/read", headers=auth(reader)).status_code == 200
    assert client.get("/api/v1/me/notifications", headers=auth(reader)).json()["unread"] == 0

    # Only the comment owner may delete it.
    assert client.delete(
        f"/api/v1/community/comments/{comment.json()['comment_id']}", headers=auth(third)
    ).status_code == 404
    assert client.delete(
        f"/api/v1/community/comments/{comment.json()['comment_id']}", headers=auth(reader)
    ).status_code == 204

    private = client.patch(
        f"/api/v1/community/stories/{story_id}/visibility",
        headers=auth(author),
        json={"visibility": "private"},
    )
    assert private.status_code == 200
    assert private.json()["visibility"] == "private"
    assert all(
        item["story_id"] != story_id
        for item in client.get("/api/v1/community/stories", headers=auth(reader)).json()["items"]
    )
    assert any(
        item["story_id"] == story_id
        for item in client.get("/api/v1/community/stories", headers=auth(author)).json()["items"]
    )

    client.patch(
        f"/api/v1/community/stories/{story_id}/visibility",
        headers=auth(author),
        json={"visibility": "public"},
    )
    profile = client.get(
        f"/api/v1/community/users/{story['author_id']}", headers=auth(reader)
    ).json()
    assert profile["display_name"] == "故事作者"
    assert profile["story_count"] == 1

    assert client.post(
        f"/api/v1/community/stories/{story_id}/report",
        headers=auth(reader),
        json={"reason": "privacy", "details": "可能包含住址。"},
    ).status_code == 200
    assert client.post(
        f"/api/v1/community/users/{story['author_id']}/block", headers=auth(reader)
    ).status_code == 200
    assert all(
        item["story_id"] != story_id
        for item in client.get("/api/v1/community/stories", headers=auth(reader)).json()["items"]
    )


def test_delete_single_story(client: TestClient) -> None:
    owner, reader = register(client), register(client)
    cid = story_to_draft(client, owner)
    url = f"/api/v1/conversations/{cid}"
    other = story_to_draft(client, owner)
    new_conversation(client, owner)  # Opening the app creates a blank session, not a story.
    post = client.post(url + "/publish", headers=auth(owner)).json()
    assert client.delete(url).status_code == 401
    assert client.delete(url, headers=auth(reader)).status_code == 404
    assert client.get(url, headers=auth(owner)).status_code == 200
    assert client.delete(url, headers=auth(owner)).status_code == 204
    assert client.get(url, headers=auth(owner)).status_code == 404
    assert client.delete(url, headers=auth(owner)).status_code == 404
    mine = client.get("/api/v1/me/conversations", headers=auth(owner)).json()["items"]
    assert {s["conversation_id"] for s in mine} == {other}
    posts = client.get("/api/v1/community/stories", headers=auth(reader)).json()["items"]
    assert all(s["story_id"] != post["story_id"] for s in posts)


def test_cannot_publish_before_a_draft_exists(client: TestClient) -> None:
    session = register(client)
    cid = new_conversation(client, session)["conversation_id"]
    response = client.post(f"/api/v1/conversations/{cid}/publish", headers=auth(session))
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ACTION_NOT_ALLOWED"


@pytest.mark.asyncio
async def test_publish_allows_draft_with_revision_issues() -> None:
    conversations = InMemoryConversationRepository()
    accounts = InMemoryAccountRepository()
    service = AccountService(accounts, conversations)
    user = User(
        user_id="u_revision",
        username="revision",
        password_hash="unused",
        display_name="作者",
    )
    card = StoryCard(title="短故事", event="一件值得记录的小事。")
    conversation = Conversation(
        conversation_id="c_revision",
        creation_request_id="r_revision",
        version=1,
        ui_state=UIState.COMPLETE,
        message="故事已经完成。",
        current_question=None,
        story_card=card,
        confirmed_story_card=card,
        draft=Draft(
            content="这是一篇很短、但用户决定发布的成稿。",
            verification=DraftVerification(
                status=VerificationStatus.NEEDS_REVISION,
                issues=["当前正文较短。"],
            ),
            confirmed_at=datetime.now(UTC),
        ),
        user_id=user.user_id,
    )
    await conversations.add(
        conversation,
        InteractionRecord(
            conversation_id=conversation.conversation_id,
            sequence=1,
            request_id=conversation.creation_request_id,
            action="create",
            response={},
        ),
    )

    published = await service.publish(user, conversation.conversation_id)

    assert published.content == conversation.draft.content
    assert published.title == card.title


def test_export_then_delete_account_removes_everything(client: TestClient) -> None:
    session = register(client, display_name="要注销的人")
    cid = story_to_draft(client, session)
    client.post(f"/api/v1/conversations/{cid}/publish", headers=auth(session))
    other = register(client)

    export = client.get("/api/v1/me/export", headers=auth(session))
    assert export.status_code == 200
    data = export.json()
    assert "attachment" in export.headers["content-disposition"]
    assert data["user"]["username"] == session["user"]["username"]
    assert data["conversations"][0]["draft"]["content"]
    assert len(data["published_stories"]) == 1
    assert "password" not in export.text.lower()

    wrong = client.post(
        "/api/v1/me/delete", json={"password": "not-the-password1"}, headers=auth(session)
    )
    assert wrong.status_code == 401
    assert client.get("/api/v1/me", headers=auth(session)).status_code == 200

    deleted = client.post("/api/v1/me/delete", json={"password": PASSWORD}, headers=auth(session))
    assert deleted.status_code == 204
    assert client.get("/api/v1/me", headers=auth(session)).status_code == 401
    assert login(client, session["user"]["username"], PASSWORD).status_code == 401
    remaining = client.get("/api/v1/community/stories", headers=auth(other)).json()["items"]
    assert all(s["author_name"] != "要注销的人" for s in remaining)
