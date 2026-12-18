# BitGif

[English](README.en.md)

复古像素风头像和吐槽表情包工坊。手机和电脑浏览器都能用，部署在自己的 Linux 服务器上。

- **模式 A · 像素头像**：照片在浏览器里像素化，可选原色、Game Boy、FC、赛博配色和 CRT 扫描线，导出锐利 PNG。照片不会上传。
- **模式 B · 表情包工坊**：预设像素底图或自己的图片，上下两行字，静止 / 闪烁 / 抖动 / 扫描线滚动，导出 PNG 或 GIF。
- 没填 API Key 也能用。本地会给一句短文案，并推荐内置底图。填了 Key 之后，只有点击「帮我想文案」或「帮我配图」时，服务器才用你的那句话去请求 Gemini 或 OpenAI 兼容接口。密钥只放在服务器环境变量里。

页面、GIF 编码和字体都不依赖外网 CDN。GIF 编码使用随仓库附带的 [omggif](https://github.com/deanm/omggif)（MIT）。

## 功能

### 模式 A：照片转像素头像

1. 点击或拖拽上传 JPG、PNG、WebP（头像、宠物、风景都可以）。
2. 滑块调节像素块大小，范围 2px 到 24px。
3. 四种配色：原色像素、Game Boy 经典绿（`#0f380f`、`#306230`、`#8bac0f`、`#9bbc0f`）、FC / 8-bit 怀旧色、赛博朋克霓虹。
4. 可开关 CRT 扫描线。
5. 下载 PNG。预览是 1:1 像素，下载图是同一网格的 2 倍，边缘保持锐利。

### 模式 B：一句话生成表情包

1. 输入想吐槽的那句话，例如「周一不想上班」「摸鱼中」。
2. 底图二选一：上传自己的图（可再套一层像素滤镜），或使用内置像素底图。
3. 「帮我想文案」「帮我配图」走服务器上的 AI。未配置密钥时改用本地文案和预设底图，页面不会报错崩溃。
4. 顶部标题和底部吐槽可分别编辑，支持描边、字号和颜色。
5. 动态效果：静止、文字闪烁、画面抖动、CRT 扫描线滚动。
6. 在浏览器里合成并下载静态 PNG 或动态 GIF。

## 用 Docker 启动

在项目根目录：

```bash
cp .env.example .env
docker compose up -d --build
```

浏览器打开 `http://服务器IP:8000`。查看日志：

```bash
docker compose logs -f
```

更新代码后重新构建：

```bash
docker compose up -d --build
```

停掉服务：

```bash
docker compose down
```

不创建 `.env` 也可以直接 `docker compose up -d --build`，这时一直走本地文案和底图。

## 不用 Docker，直接跑

需要 Python 3.11 或以上。在项目根目录：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
cp .env.example .env
uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

## 环境变量

见 `.env.example`。常用几项：

| 变量 | 作用 |
| --- | --- |
| `AI_PROVIDER` | `auto`、`gemini`、`openai` 或 `none`。`auto` 时优先 Gemini。 |
| `GEMINI_API_KEY` | Gemini 密钥。国内机器如果要走代理，改 `GEMINI_API_BASE`。 |
| `OPENAI_API_KEY` | OpenAI 或兼容网关的密钥。地址写在 `OPENAI_BASE_URL`，要包含 `/v1`。 |
| `AI_IMAGE` | `0` 表示只生成文案，不调用生图。 |
| `TRUST_PROXY` | 前面有 Nginx 反代时设为 `1`，限流才会看到真实 IP。 |

改完 `.env` 后执行 `docker compose up -d --force-recreate`。不要把 `.env` 提交进 git。

生图模型名字要和你的 Key 能调用的模型一致。Gemini 默认 `gemini-2.5-flash` 和 `gemini-2.5-flash-image`，OpenAI 默认 `gpt-4o-mini` 和 `gpt-image-1`。接口报错时页面会退回本地文案或底图，密钥不会出现在响应里。

## Nginx 反向代理

先让容器监听本机 `8000`，再把域名指到这台机器。示例配置在 `deploy/nginx.conf.example`。

```bash
sudo cp deploy/nginx.conf.example /etc/nginx/sites-available/bitgif
sudo ln -s /etc/nginx/sites-available/bitgif /etc/nginx/sites-enabled/bitgif
sudo nginx -t && sudo systemctl reload nginx
```

把配置里的 `meme.example.com` 换成自己的域名。需要 HTTPS 时：

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d meme.example.com
```

反代生效后，在 `.env` 里设置 `TRUST_PROXY=1`，再 `docker compose up -d --force-recreate`。

如果云厂商安全组或 `ufw` 拦了端口，放行 80/443（只用 IP 访问时放行 8000）。

## 目录

```
README.md                  双语入口
README.zh-CN.md            中文说明
README.en.md               English guide
backend/main.py            静态页和 AI 代理
backend/requirements.txt
frontend/index.html        界面、像素化和 GIF 导出
frontend/omggif.js         GIF 编码器（MIT）
Dockerfile
docker-compose.yml
.env.example
deploy/nginx.conf.example
```

改界面只需要编辑 `frontend/index.html`。Docker 部署要重新 build 一次。
