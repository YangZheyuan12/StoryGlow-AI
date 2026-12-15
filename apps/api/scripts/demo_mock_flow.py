from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx

ROOT_DIR = Path(__file__).resolve().parents[3]
DEMO_STORY_PATH = ROOT_DIR / "content" / "examples" / "retirement-dance.json"


def request_payload(version: int) -> dict[str, object]:
    return {"request_id": str(uuid4()), "expected_version": version}


def show(step: str, response: httpx.Response) -> dict[str, Any]:
    response.raise_for_status()
    body = response.json()
    print(f"\n[{step}] {response.request.method} {response.request.url.path}")
    print(json.dumps(body, ensure_ascii=False, indent=2))
    return body


def require_state(conversation: dict[str, Any], expected: str, step: str) -> None:
    actual = conversation.get("ui_state")
    if actual != expected:
        raise RuntimeError(f"{step}: expected ui_state={expected}, received {actual}")


def run(base_url: str, *, complete_story: bool = False) -> None:
    demo = json.loads(DEMO_STORY_PATH.read_text(encoding="utf-8"))
    answers = demo["answers"]

    with httpx.Client(base_url=base_url, timeout=10) as client:
        health = client.get("/health")
        health.raise_for_status()
        # Conversation routes require a login unless the server runs with AUTH_REQUIRED=false.
        registered = client.post(
            "/api/v1/auth/register",
            json={
                "username": f"demo_{uuid4().hex[:10]}",
                "password": "demo-pass-123",
                "invite_code": os.getenv("REGISTRATION_INVITE_CODE", ""),
            },
        )
        registered.raise_for_status()
        client.headers["Authorization"] = f"Bearer {registered.json()['token']}"
        conversation = show(
            "创建会话",
            client.post("/api/v1/conversations", json={"request_id": str(uuid4())}),
        )
        require_state(conversation, "question", "创建会话")
        conversation_id = conversation["conversation_id"]

        for index, answer in enumerate(answers[:2], start=1):
            conversation = show(
                f"回答第 {index} 轮",
                client.post(
                    f"/api/v1/conversations/{conversation_id}/turns",
                    json={**request_payload(conversation["version"]), "answer": answer},
                ),
            )
            require_state(conversation, "question", f"回答第 {index} 轮")

        conversation = show(
            "提前整理",
            client.post(
                f"/api/v1/conversations/{conversation_id}/organize",
                json=request_payload(conversation["version"]),
            ),
        )
        require_state(conversation, "review", "提前整理")

        story_card = conversation["story_card"]
        story_card["result"] = answers[2]
        story_card["feeling"] = answers[3]
        story_card["title"] = demo["title"]
        conversation = show(
            "修改故事卡",
            client.patch(
                f"/api/v1/conversations/{conversation_id}/story-card",
                json={
                    **request_payload(conversation["version"]),
                    "story_card": story_card,
                },
            ),
        )
        require_state(conversation, "review", "修改故事卡")
        if conversation["story_card"]["title"] != demo["title"]:
            raise RuntimeError("修改故事卡：标题未按演示数据保存")

        conversation = show(
            "确认故事卡",
            client.post(
                f"/api/v1/conversations/{conversation_id}/story-card/confirm",
                json=request_payload(conversation["version"]),
            ),
        )
        require_state(conversation, "draft", "确认故事卡")
        conversation = show(
            "生成短文",
            client.post(
                f"/api/v1/conversations/{conversation_id}/draft",
                json=request_payload(conversation["version"]),
            ),
        )
        require_state(conversation, "draft", "生成短文")
        if conversation.get("draft", {}).get("verification", {}).get("status") != "passed":
            raise RuntimeError("生成短文：成稿检查未通过")

        if complete_story:
            conversation = show(
                "完成故事",
                client.post(
                    f"/api/v1/conversations/{conversation_id}/complete",
                    json=request_payload(conversation["version"]),
                ),
            )
            require_state(conversation, "complete", "完成故事")

    print(f"\n演示验收通过：conversation_id={conversation_id}")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Run the deterministic StoryGlow mock API demo.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument(
        "--complete",
        action="store_true",
        help="Also move the generated draft to the complete state.",
    )
    args = parser.parse_args()
    run(args.base_url.rstrip("/"), complete_story=args.complete)


if __name__ == "__main__":
    main()
