"""API tests that do not call a real model."""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ["AI_PROVIDER"] = "none"
os.environ["GEMINI_API_KEY"] = ""
os.environ["OPENAI_API_KEY"] = ""
os.environ["AI_IMAGE"] = "auto"
os.environ["TRUST_PROXY"] = "0"

from fastapi.testclient import TestClient

from backend.main import app, guess_preset, local_caption, safe_image_url, too_many

FAILURES = 0


def check(name: str, fn) -> None:
    global FAILURES
    try:
        fn()
    except Exception:
        FAILURES += 1
        print(f"FAIL {name}")
        traceback.print_exc()
    else:
        print(f"ok   {name}")


def reset() -> None:
    os.environ["AI_PROVIDER"] = "none"
    os.environ["GEMINI_API_KEY"] = ""
    os.environ["OPENAI_API_KEY"] = ""
    os.environ["GEMINI_API_BASE"] = "https://generativelanguage.googleapis.com"
    os.environ["AI_IMAGE"] = "auto"


def test_health(client: TestClient) -> None:
    reset()
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_index_and_encoder(client: TestClient) -> None:
    page = client.get("/")
    assert page.status_code == 200
    assert "模式 A" in page.text and "模式 B" in page.text
    script = client.get("/assets/omggif.js")
    assert script.status_code == 200
    assert "function GifWriter" in script.text


def test_local_caption_rules() -> None:
    assert local_caption("周一不想上班") == ("周一开战", "人在工位，魂在被窝")
    assert local_caption("摸鱼中")[0] == "摸鱼中"
    top, bottom = local_caption("")
    assert top and bottom
    assert guess_preset("周一不想上班") == "monday"
    assert guess_preset("猫把杯子打翻了") == "cat"
    assert guess_preset("随便说说") == "blank"


def test_caption_without_key(client: TestClient) -> None:
    reset()
    response = client.post("/api/ai/caption", json={"text": "周一不想上班"})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["provider"] == "local"
    assert body["top"] == "周一开战"
    assert body["bottom"] == "人在工位，魂在被窝"
    empty = client.post("/api/ai/caption", json={})
    assert empty.status_code == 200
    assert empty.json()["ok"] is True


def test_image_without_key(client: TestClient) -> None:
    reset()
    response = client.post("/api/ai/image", json={"text": "一只猫在摸鱼"})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["image_data_url"] is None
    assert body["preset"] == "cat"
    assert body["provider"] == "local"


def test_config_has_no_secret(client: TestClient) -> None:
    os.environ["AI_PROVIDER"] = "gemini"
    os.environ["GEMINI_API_KEY"] = "super-secret-value"
    response = client.get("/api/config")
    assert "super-secret-value" not in response.text
    body = response.json()
    assert body["text"] is True
    assert body["image"] is True
    assert body["provider"] == "gemini"
    os.environ["AI_IMAGE"] = "0"
    image_off = client.get("/api/config")
    assert image_off.json()["image"] is False
    assert image_off.json()["text"] is True


def test_failed_upstream_hides_secret(client: TestClient) -> None:
    os.environ["AI_PROVIDER"] = "gemini"
    os.environ["GEMINI_API_KEY"] = "super-secret-value"
    os.environ["GEMINI_API_BASE"] = "http://127.0.0.1:9"
    os.environ["AI_IMAGE"] = "0"
    response = client.post("/api/ai/caption", json={"text": "加班"})
    assert response.status_code == 200
    assert "super-secret-value" not in response.text
    body = response.json()
    assert body["provider"] == "local"
    assert body["top"] == "加班中"
    assert body["warning"]


def test_validation(client: TestClient) -> None:
    reset()
    missing = client.post("/api/ai/caption")
    assert missing.status_code == 422
    huge = client.post("/api/ai/caption", json={"text": "啊" * 201})
    assert huge.status_code == 422


def test_url_guard() -> None:
    assert safe_image_url("https://oaidalleapiprodscus.blob.core.windows.net/a.png")
    assert not safe_image_url("http://oaidalleapiprodscus.blob.core.windows.net/a.png")
    assert not safe_image_url("https://127.0.0.1/a.png")
    assert not safe_image_url("https://169.254.169.254/latest/meta-data")
    assert not safe_image_url("https://evil.example/a.png")
    assert not safe_image_url("https://user:pass@blob.core.windows.net/a.png")


def test_rate_limit_counter() -> None:
    ip = "203.0.113.10"
    assert too_many(ip, limit=2, window=60) is False
    assert too_many(ip, limit=2, window=60) is False
    assert too_many(ip, limit=2, window=60) is True


def main() -> None:
    with TestClient(app) as client:
        check("health", lambda: test_health(client))
        check("index", lambda: test_index_and_encoder(client))
        check("rules", test_local_caption_rules)
        check("caption", lambda: test_caption_without_key(client))
        check("image", lambda: test_image_without_key(client))
        check("config", lambda: test_config_has_no_secret(client))
        check("upstream", lambda: test_failed_upstream_hides_secret(client))
        check("validation", lambda: test_validation(client))
        check("url", test_url_guard)
        check("rate", test_rate_limit_counter)
    if FAILURES:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
