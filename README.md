# BitGif

[中文说明](README.zh-CN.md) · [English](README.en.md)

复古像素风头像与吐槽表情包工坊，跑在自己的 Linux 服务器上。  
A retro pixel-avatar and roast-meme studio for your own Linux server.

照片转像素头像在浏览器里完成，不会上传。表情包可以用内置底图和本地文案，也可以选配 Gemini 或 OpenAI 兼容接口。密钥只留在服务器环境变量里。

Pixel avatars are built in the browser and are not uploaded. Memes work with built-in art and local captions, or with an optional Gemini or OpenAI-compatible key that never reaches the page.

## 快速开始 / Quick start

```bash
cp .env.example .env
docker compose up -d --build
```

打开 `http://服务器IP:8000`。不创建 `.env` 也能启动，此时使用本地文案和内置底图。

Open `http://YOUR_SERVER_IP:8000`. Skipping `.env` is fine: captions and backgrounds stay local.

完整部署、环境变量和 Nginx 示例：

- 中文：[README.zh-CN.md](README.zh-CN.md)
- English: [README.en.md](README.en.md)

## 两种模式 / Two modes

| | 中文 | English |
| --- | --- | --- |
| 模式 A | 像素颗粒、四种配色、CRT 扫描线、锐利 PNG | Block size, four palettes, CRT scanlines, sharp PNG |
| 模式 B | 上下两行字，静止 / 闪烁 / 抖动 / 扫描线滚动，PNG 与 GIF | Top and bottom lines, still / blink / shake / scrolling scanlines, PNG and GIF |
