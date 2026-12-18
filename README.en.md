# BitGif

[中文](README.zh-CN.md)

A retro pixel-avatar and roast-meme studio for phones and desktop browsers. It runs on your own Linux server.

- **Mode A · Pixel avatar**: photos are pixelated in the browser, with original color, Game Boy, NES, and cyber palettes, plus optional CRT scanlines. Export a sharp PNG. The photo never leaves the device.
- **Mode B · Meme workshop**: built-in pixel backgrounds or your own picture, a top line and a bottom line, then still / blink / shake / scrolling scanlines. Export PNG or GIF.
- The app works with no API key. It writes a short local caption and picks a built-in background. After you add a key, the server calls Gemini or an OpenAI-compatible API only when you click 「帮我想文案」 or 「帮我配图」, and only with the sentence you typed. The key stays in server environment variables. The interface itself is in Chinese.

The page, the GIF encoder, and the fonts do not depend on a public CDN. GIF encoding uses the vendored [omggif](https://github.com/deanm/omggif) library (MIT).

## Features

### Mode A: photo to pixel avatar

1. Click or drag in a JPG, PNG, or WebP (portraits, pets, or scenery).
2. A slider sets the pixel block size from 2px to 24px.
3. Four palettes: original color, classic Game Boy green (`#0f380f`, `#306230`, `#8bac0f`, `#9bbc0f`), NES / 8-bit, and cyberpunk neon.
4. Optional CRT scanlines.
5. Download a PNG. The on-screen preview is 1:1 pixels; the file is the same grid at 2×, with hard edges.

### Mode B: one sentence, one meme

1. Type the line you want to say, for example “I don’t want to work on Monday” or “slacking off”.
2. Pick a background: upload your own image (optionally pixel-filtered) or use a built-in pixel scene.
3. 「帮我想文案」 and 「帮我配图」 call the AI on your server. With no key configured, the app uses local captions and preset art and keeps running.
4. Edit the top title and the bottom punchline separately. Stroke, size, and color are adjustable.
5. Motion: still, blinking text, camera shake, or scrolling CRT scanlines.
6. The browser composites the frames and downloads a static PNG or an animated GIF.

## Start with Docker

From the project root:

```bash
cp .env.example .env
docker compose up -d --build
```

Open `http://YOUR_SERVER_IP:8000`. Follow the logs:

```bash
docker compose logs -f
```

After you pull new code:

```bash
docker compose up -d --build
```

Stop the service:

```bash
docker compose down
```

You can skip creating `.env` and run `docker compose up -d --build` directly. Captions and pictures then stay on the local presets.

## Run without Docker

Python 3.11 or newer. From the project root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
cp .env.example .env
uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

## Environment variables

See `.env.example`. The ones you will touch:

| Variable | Role |
| --- | --- |
| `AI_PROVIDER` | `auto`, `gemini`, `openai`, or `none`. `auto` prefers Gemini. |
| `GEMINI_API_KEY` | Gemini key. Point `GEMINI_API_BASE` at a proxy if the host cannot reach Google. |
| `OPENAI_API_KEY` | OpenAI or a compatible gateway. `OPENAI_BASE_URL` must include `/v1`. |
| `AI_IMAGE` | `0` keeps caption generation and skips image generation. |
| `TRUST_PROXY` | Set to `1` behind Nginx so rate limits see the visitor IP. |

After editing `.env`, run `docker compose up -d --force-recreate`. Do not commit `.env`.

Image model names must be models your key can call. Gemini defaults are `gemini-2.5-flash` and `gemini-2.5-flash-image`. OpenAI defaults are `gpt-4o-mini` and `gpt-image-1`. If the upstream call fails, the page falls back to a local caption or background, and the key is not included in the response.

## Nginx reverse proxy

Bind the container to localhost port `8000`, then point a domain at the machine. The sample config is `deploy/nginx.conf.example`.

```bash
sudo cp deploy/nginx.conf.example /etc/nginx/sites-available/bitgif
sudo ln -s /etc/nginx/sites-available/bitgif /etc/nginx/sites-enabled/bitgif
sudo nginx -t && sudo systemctl reload nginx
```

Replace `meme.example.com` in that file with your domain. For HTTPS:

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d meme.example.com
```

Once the proxy is in front, set `TRUST_PROXY=1` in `.env` and run `docker compose up -d --force-recreate`.

If a cloud security group or `ufw` blocks the port, allow 80/443 (or 8000 when you open the app by IP only).

## Layout

```
README.md                  bilingual entry
README.zh-CN.md            Chinese guide
README.en.md               this file
backend/main.py            static files and the AI proxy
backend/requirements.txt
frontend/index.html        UI, pixelation, and GIF export
frontend/omggif.js         GIF encoder (MIT)
Dockerfile
docker-compose.yml
.env.example
deploy/nginx.conf.example
```

UI changes live in `frontend/index.html`. A Docker deploy needs one rebuild.
