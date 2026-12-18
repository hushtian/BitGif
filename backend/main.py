"""BitGif server: static files plus a small AI proxy for meme copy and images.

Images never come to this process. The browser pixelates photos and builds
GIFs locally. Only the short sentence from "AI 帮我…" is forwarded, and only
when an API key is configured. Missing keys fall back to local copy.
"""

from __future__ import annotations

import asyncio
import base64
import ipaddress
import json
import logging
import os
import re
import time
import urllib.parse
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

HERE = Path(__file__).resolve().parent
if (HERE / "static").is_dir():
    STATIC = HERE / "static"
elif (HERE.parent / "frontend").is_dir():
    STATIC = HERE.parent / "frontend"
else:
    STATIC = HERE / "static"

load_dotenv(HERE.parent / ".env")
load_dotenv(HERE / ".env")

log = logging.getLogger("bitgif")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

CAPTION_RULES: list[tuple[tuple[str, ...], tuple[str, str]]] = [
    (("周一", "星期一", "早八"), ("周一开战", "人在工位，魂在被窝")),
    (("周五", "周末", "放假"), ("周五解放", "快乐正在加载")),
    (("加班",), ("加班中", "月亮都下班了")),
    (("摸鱼", "划水"), ("摸鱼中", "屏幕亮着，人已离线")),
    (("老板",), ("雷达预警", "老板来了，假装很忙")),
    (("上班", "打工", "工作"), ("打工魂上线", "薪水不配这个班")),
    (("不想", "摆烂", "累"), ("电量不足", "除非发工资，否则勿扰")),
    (("猫", "喵"), ("猫猫附体", "今天也是一只猫")),
    (("狗", "汪"), ("狗狗模式", "谁叫我谁负责")),
    (("饿", "饭", "干饭"), ("干饭警报", "胃在疯狂输出")),
    (("睡", "失眠", "困"), ("睡眠欠费", "眼睛闭了，脑子没有")),
    (("哭", "难过", "崩"), ("情绪溢出", "今天先这样吧")),
    (("开心", "哈哈", "笑", "快乐"), ("快乐到账", "这波血赚")),
    (("生气", "怒", "烦"), ("火气值拉满", "别来烦我谢谢")),
    (("爱", "喜欢"), ("心动像素", "信号良好")),
]

GENERIC_BOTTOMS = [
    "说得对，但我不听",
    "已读，然后装死",
    "这很合理，也很崩溃",
    "像素化之后就没那么疼",
    "今日份无语已送达",
    "建议重启一下人生",
    "笑着笑着就沉默了",
    "把心情压成 8-bit",
]

PRESET_RULES: list[tuple[tuple[str, ...], str]] = [
    (("猫", "喵"), "cat"),
    (("狗", "汪", "犬"), "dog"),
    (("摸鱼", "划水", "鱼"), "fish"),
    (("周一", "星期一", "早八"), "monday"),
    (("周五", "周末", "放假"), "happy"),
    (("生气", "愤怒", "火大", "怒"), "angry"),
    (("开心", "高兴", "哈哈", "快乐"), "happy"),
    (("无语", "沉默", "尴尬", "汗"), "blank"),
    (("赛博", "霓虹"), "neon"),
    (("加班", "上班", "打工", "工作", "老板", "班"), "work"),
]

IMAGE_HOST_SUFFIXES = (
    ".blob.core.windows.net",
    ".openai.com",
    ".oaistatic.com",
    ".amazonaws.com",
    ".googleusercontent.com",
)

_BUCKETS: dict[str, list[float]] = {}
_SEM = asyncio.Semaphore(2)


def _clean(name: str) -> str:
    return os.getenv(name, "").strip()


def _secrets() -> list[str]:
    return [s for s in (_clean("GEMINI_API_KEY"), _clean("OPENAI_API_KEY")) if s]


def redact(text: str) -> str:
    for secret in _secrets():
        text = text.replace(secret, "***")
    return text


def active_provider() -> str:
    choice = (_clean("AI_PROVIDER") or "auto").lower()
    gemini = bool(_clean("GEMINI_API_KEY"))
    openai = bool(_clean("OPENAI_API_KEY"))
    if choice == "none":
        return "none"
    if choice == "gemini":
        return "gemini" if gemini else "none"
    if choice == "openai":
        return "openai" if openai else "none"
    if choice != "auto":
        return "none"
    if gemini:
        return "gemini"
    if openai:
        return "openai"
    return "none"


def image_enabled() -> bool:
    flag = (_clean("AI_IMAGE") or "auto").lower()
    if flag in {"0", "false", "off", "no", "none"}:
        return False
    return active_provider() != "none"


def sanitize(text: str) -> str:
    cleaned = "".join(ch for ch in text if ch >= " " or ch in "\n\t")
    return " ".join(cleaned.split())


def clip_text(text: str, limit: int) -> str:
    chars = list(sanitize(text))
    if len(chars) <= limit:
        return "".join(chars)
    return "".join(chars[: limit - 1]) + "…"


def stable_index(text: str, size: int) -> int:
    return sum(ord(ch) for ch in text) % size


def local_caption(text: str) -> tuple[str, str]:
    source = sanitize(text) or "随便吐槽一下"
    for keys, pair in CAPTION_RULES:
        if any(key in source for key in keys):
            return pair
    top = clip_text(source, 12) or "随便吐槽"
    bottom = GENERIC_BOTTOMS[stable_index(source, len(GENERIC_BOTTOMS))]
    return top, bottom


def guess_preset(text: str) -> str:
    source = sanitize(text)
    for keys, preset in PRESET_RULES:
        if any(key in source for key in keys):
            return preset
    return "blank"


def client_ip(request: Request) -> str:
    if _clean("TRUST_PROXY") == "1":
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip() or "unknown"
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def too_many(ip: str, limit: int = 20, window: float = 60.0) -> bool:
    now = time.monotonic()
    hits = [stamp for stamp in _BUCKETS.get(ip, []) if now - stamp < window]
    if len(hits) >= limit:
        _BUCKETS[ip] = hits
        return True
    hits.append(now)
    _BUCKETS[ip] = hits
    if len(_BUCKETS) > 4000:
        stale = [key for key, stamps in _BUCKETS.items() if not stamps or now - stamps[-1] > window]
        for key in stale:
            _BUCKETS.pop(key, None)
    return False


def parse_caption(raw: str) -> tuple[str, str]:
    match = re.search(r"\{[\s\S]*\}", raw)
    if not match:
        raise ValueError("model did not return json")
    data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise ValueError("caption json was not an object")
    top = clip_text(str(data.get("top", "")), 12)
    bottom = clip_text(str(data.get("bottom", "")), 18)
    if not top and not bottom:
        raise ValueError("caption was empty")
    return top or "神评加载", bottom or "就这？"


def sniff_image(blob: bytes) -> str | None:
    if blob.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if blob.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(blob) >= 12 and blob.startswith(b"RIFF") and blob[8:12] == b"WEBP":
        return "image/webp"
    return None


def as_data_url(blob: bytes) -> str:
    if len(blob) > 8_000_000:
        raise ValueError("image too large")
    mime = sniff_image(blob)
    if not mime:
        raise ValueError("response was not an image")
    encoded = base64.b64encode(blob).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def safe_image_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme != "https" or parsed.username or parsed.password or not host:
        return False
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local") or host.endswith(".internal"):
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    return any(host == suffix.lstrip(".") or host.endswith(suffix) for suffix in IMAGE_HOST_SUFFIXES)


def caption_prompt(text: str) -> str:
    return (
        "你是中文表情包文案写手。根据用户的一句话，写两行能直接印在表情包上的短句。"
        "只输出 JSON，不要 Markdown，不要解释，不要 emoji。"
        '格式：{"top":"不超过12个字","bottom":"不超过18个字"}。'
        "语气接地气，可以自嘲或吐槽。\n"
        f"用户的话：{text}"
    )


def image_prompt(text: str) -> str:
    return (
        "Retro pixel art, crisp pixels, limited palette, one cute centered character, "
        "flat dark background, no text, no letters, no watermark, no frame. "
        f"Mood and scene: {text}"
    )


class TextIn(BaseModel):
    text: str = Field(default="", max_length=200)


def _join_parts(parts: list) -> str:
    chunks: list[str] = []
    for part in parts:
        if isinstance(part, str):
            chunks.append(part)
        elif isinstance(part, dict):
            chunks.append(str(part.get("text") or ""))
    return "".join(chunks).strip()


async def gemini_text(client: httpx.AsyncClient, text: str) -> str:
    model = _clean("GEMINI_TEXT_MODEL") or "gemini-2.5-flash"
    base = (_clean("GEMINI_API_BASE") or "https://generativelanguage.googleapis.com").rstrip("/")
    url = f"{base}/v1beta/models/{model}:generateContent"
    response = await client.post(
        url,
        headers={"x-goog-api-key": _clean("GEMINI_API_KEY"), "Content-Type": "application/json"},
        json={
            "contents": [{"role": "user", "parts": [{"text": caption_prompt(text)}]}],
            "generationConfig": {"temperature": 0.9, "responseMimeType": "application/json"},
        },
    )
    response.raise_for_status()
    data = response.json()
    parts = data["candidates"][0]["content"]["parts"]
    return _join_parts(parts)


async def openai_text(client: httpx.AsyncClient, text: str) -> str:
    model = _clean("OPENAI_TEXT_MODEL") or "gpt-4o-mini"
    base = (_clean("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
    response = await client.post(
        f"{base}/chat/completions",
        headers={"Authorization": f"Bearer {_clean('OPENAI_API_KEY')}", "Content-Type": "application/json"},
        json={
            "model": model,
            "temperature": 0.9,
            "messages": [
                {"role": "system", "content": "你只输出 JSON。"},
                {"role": "user", "content": caption_prompt(text)},
            ],
        },
    )
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    if isinstance(content, list):
        return _join_parts(content)
    return str(content)


async def read_limited(response: httpx.Response, limit: int = 8_000_000) -> bytes:
    chunks: list[bytes] = []
    total = 0
    async for chunk in response.aiter_bytes():
        total += len(chunk)
        if total > limit:
            raise ValueError("image too large")
        chunks.append(chunk)
    return b"".join(chunks)


async def download_allowed(client: httpx.AsyncClient, url: str) -> bytes:
    current = url
    for _ in range(3):
        if not safe_image_url(current):
            raise ValueError("image host is not allowed")
        async with client.stream("GET", current, headers={"Accept": "image/*"}) as response:
            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("location", "")
                current = urllib.parse.urljoin(current, location)
                continue
            response.raise_for_status()
            return await read_limited(response)
    raise ValueError("too many redirects")


def image_from_json(data: dict) -> bytes | None:
    items = data.get("data")
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            encoded = item.get("b64_json") or item.get("b64")
            if isinstance(encoded, str) and encoded.strip():
                return base64.b64decode(encoded, validate=False)
    return None


def image_url_from_json(data: dict) -> str | None:
    items = data.get("data")
    if isinstance(items, list):
        for item in items:
            if isinstance(item, dict) and isinstance(item.get("url"), str):
                return item["url"]
    return None


def gemini_inline_image(data: dict) -> bytes | None:
    for candidate in data.get("candidates") or []:
        content = candidate.get("content") or {}
        for part in content.get("parts") or []:
            inline = part.get("inlineData") or part.get("inline_data")
            if isinstance(inline, dict) and inline.get("data"):
                return base64.b64decode(str(inline["data"]), validate=False)
    return None


async def gemini_image(client: httpx.AsyncClient, text: str) -> bytes:
    model = _clean("GEMINI_IMAGE_MODEL") or "gemini-2.5-flash-image"
    base = (_clean("GEMINI_API_BASE") or "https://generativelanguage.googleapis.com").rstrip("/")
    url = f"{base}/v1beta/models/{model}:generateContent"
    response = await client.post(
        url,
        headers={"x-goog-api-key": _clean("GEMINI_API_KEY"), "Content-Type": "application/json"},
        json={
            "contents": [{"role": "user", "parts": [{"text": image_prompt(text)}]}],
            "generationConfig": {"responseModalities": ["IMAGE"]},
        },
    )
    response.raise_for_status()
    blob = gemini_inline_image(response.json())
    if not blob:
        raise ValueError("model returned no image")
    return blob


async def openai_image(client: httpx.AsyncClient, text: str) -> bytes:
    model = _clean("OPENAI_IMAGE_MODEL") or "gpt-image-1"
    base = (_clean("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
    size = _clean("OPENAI_IMAGE_SIZE") or "1024x1024"
    payload: dict = {"model": model, "prompt": image_prompt(text), "size": size, "n": 1}
    if "dall-e" in model:
        payload["response_format"] = "b64_json"
    response = await client.post(
        f"{base}/images/generations",
        headers={"Authorization": f"Bearer {_clean('OPENAI_API_KEY')}", "Content-Type": "application/json"},
        json=payload,
    )
    response.raise_for_status()
    data = response.json()
    blob = image_from_json(data)
    if blob:
        return blob
    picture_url = image_url_from_json(data)
    if not picture_url:
        raise ValueError("model returned no image")
    return await download_allowed(client, picture_url)


async def generate_text(client: httpx.AsyncClient, provider: str, text: str) -> str:
    if provider == "gemini":
        return await gemini_text(client, text)
    if provider == "openai":
        return await openai_text(client, text)
    raise ValueError("no provider")


async def generate_image(client: httpx.AsyncClient, provider: str, text: str) -> bytes:
    if provider == "gemini":
        return await gemini_image(client, text)
    if provider == "openai":
        return await openai_image(client, text)
    raise ValueError("no provider")


@asynccontextmanager
async def lifespan(app: FastAPI):
    timeout = httpx.Timeout(90.0, connect=8.0)
    app.state.http = httpx.AsyncClient(timeout=timeout, follow_redirects=False)
    try:
        yield
    finally:
        await app.state.http.aclose()


app = FastAPI(title="BitGif", lifespan=lifespan)


@app.middleware("http")
async def safe_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    return response


@app.get("/api/health")
def health():
    return {"ok": True, "service": "bitgif"}


@app.get("/api/config")
def config():
    provider = active_provider()
    return {
        "ok": True,
        "provider": provider,
        "text": provider != "none",
        "image": image_enabled(),
        "text_model": (_clean("GEMINI_TEXT_MODEL") or "gemini-2.5-flash") if provider == "gemini" else (
            (_clean("OPENAI_TEXT_MODEL") or "gpt-4o-mini") if provider == "openai" else None
        ),
        "image_model": (_clean("GEMINI_IMAGE_MODEL") or "gemini-2.5-flash-image") if provider == "gemini" and image_enabled() else (
            (_clean("OPENAI_IMAGE_MODEL") or "gpt-image-1") if provider == "openai" and image_enabled() else None
        ),
    }


def local_caption_payload(text: str, warning: str | None = None) -> dict:
    top, bottom = local_caption(text)
    return {"ok": True, "top": top, "bottom": bottom, "provider": "local", "warning": warning}


def local_image_payload(text: str, warning: str | None) -> dict:
    return {
        "ok": True,
        "image_data_url": None,
        "preset": guess_preset(text),
        "provider": "local",
        "warning": warning,
    }


@app.post("/api/ai/caption")
async def caption(body: TextIn, request: Request):
    text = sanitize(body.text) or "随便吐槽一下"
    provider = active_provider()
    if provider == "none":
        return local_caption_payload(text, "还没配置 API Key，这条是本地神评。")
    if too_many(client_ip(request)):
        return local_caption_payload(text, "请求有点密，先用了本地神评。")
    acquired = False
    try:
        await asyncio.wait_for(_SEM.acquire(), timeout=2)
        acquired = True
        raw = await generate_text(request.app.state.http, provider, text)
        top, bottom = parse_caption(raw)
        return {"ok": True, "top": top, "bottom": bottom, "provider": provider, "warning": None}
    except Exception as exc:
        log.warning("caption fallback: %s", redact(str(exc))[:300])
        return local_caption_payload(text, "AI 暂时没连上，已改用本地神评。")
    finally:
        if acquired:
            _SEM.release()


@app.post("/api/ai/image")
async def image(body: TextIn, request: Request):
    text = sanitize(body.text) or "一只像素角色在发呆"
    if not image_enabled():
        return local_image_payload(text, "还没配置图像 API，已推荐一张本地像素底图。")
    if too_many(client_ip(request), limit=8):
        return local_image_payload(text, "配图请求有点密，先用了本地底图。")
    provider = active_provider()
    acquired = False
    try:
        await asyncio.wait_for(_SEM.acquire(), timeout=2)
        acquired = True
        blob = await generate_image(request.app.state.http, provider, text)
        return {
            "ok": True,
            "image_data_url": as_data_url(blob),
            "preset": guess_preset(text),
            "provider": provider,
            "warning": None,
        }
    except Exception as exc:
        log.warning("image fallback: %s", redact(str(exc))[:300])
        return local_image_payload(text, "配图没有生成出来，已改用本地像素底图。")
    finally:
        if acquired:
            _SEM.release()


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    icon = STATIC / "favicon.svg"
    if not icon.is_file():
        raise HTTPException(status_code=404)
    return FileResponse(icon, media_type="image/svg+xml")


app.mount("/assets", StaticFiles(directory=str(STATIC)), name="assets")
