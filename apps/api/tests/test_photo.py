import base64
import json
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from app.core.settings import Settings
from app.main import create_app

PATH = "/api/v1/conversations"
JPEG = base64.b64encode(b"\xff\xd8\xfftest\xff\xd9").decode()


def test_photo_opening_is_guide_only(monkeypatch):
    question = "照片里的自行车让您想起了什么？"

    async def vision(self, url, **kwargs):
        assert url == "https://vision.test/chat/completions"
        assert kwargs["headers"]["Authorization"] == "Bearer dummy"
        assert kwargs["json"]["messages"][1]["content"][1]["image_url"]["url"].endswith(JPEG)
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"choices": [{"message": {"content": question}}]})

    monkeypatch.setattr(httpx.AsyncClient, "post", vision)
    settings = Settings(vision_api_url="https://vision.test/chat/completions",
                        vision_model="test", vision_api_key="dummy")
    app = create_app(settings=settings)
    with TestClient(app) as client:
        assert client.get(PATH + "/photo-mode").json()["enabled"]
        response = client.post(PATH, json={"request_id": str(uuid4()), "photo_start": True,
                                           "photo_jpeg": JPEG})
        assert response.status_code == 201
        cid = response.json()["conversation_id"]
        saved = client.get(f"{PATH}/{cid}").json()
        assert saved["messages"][0]["text"] == question
        assert saved["messages"][0]["role"] == "guide"
        assert not saved.get("story_card")
        assert JPEG not in json.dumps(saved)


def test_photo_without_upload_and_invalid_data():
    with TestClient(create_app(settings=Settings(vision_api_key=""))) as client:
        body = {"request_id": str(uuid4()), "photo_start": True}
        assert not client.get(PATH + "/photo-mode").json()["enabled"]
        assert client.post(PATH, json=dict(body, photo_jpeg="!!!!")).status_code == 422
        assert client.post(PATH, json=dict(body, photo_jpeg=JPEG)).status_code == 503
        assert "照片" in client.post(PATH, json=body).json()["message"]
