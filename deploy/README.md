# Steam 市场观测台 · Docker 本地启动（B4，按 A《第7轮_Docker部署要点》修订版）

`deploy/` 两个镜像：**api**（FastAPI + 内置 data）和 **web**（Vue3 构建产物 + nginx 反代）。
起后：前端 **http://127.0.0.1:8080**，后端直连 **http://127.0.0.1:8000/api/health**。

**数据入库口径**：`data/steam.db` 与 `data/processed/` 已随 Git 入库 → 镜像直接 `COPY`，**不用 volume**；数据更新 = 重建 api 镜像。

**v3.7 图片数据（`data/game_media.json`）**：`Dockerfile.api` 当前**尚未** COPY 该文件（约 2.9 MB）→ 容器内 `header_image` 一律 `null`、`screenshots` 为 `[]`（接口正常降级、不报错，页面封面/截图为占位）。要在 Docker 里启用封面/截图：在 `deploy/Dockerfile.api` 的 `COPY data/processed/ ./data/processed/` 之后补一行 `COPY data/game_media.json ./data/game_media.json`，再 `docker compose -f deploy/docker-compose.yml up -d --build api`（根 `.dockerignore` 不排除该文件，无需改动）。

## 文件

| 文件 | 作用 |
|---|---|
| `../.dockerignore` | **在仓库根**（构建上下文根）：排除 `data/raw`（约 1.2GB）、`frontend/node_modules`、`tests`、`docs` 等；不能排除 `data/`、`*.db`、`deploy/` |
| `Dockerfile.api` | `python:3.13-slim` → 装 `requirements.txt` → 拷 `src/`、`scripts/verify_env.py`、`data/steam.db`、`data/processed/` → `uvicorn src.api.main:app --host 0.0.0.0 --port 8000`；非 root（uid 10001）；healthcheck 看 `data.status == "up"`（**v3.7：未拷 `data/game_media.json`，图片字段在容器内降级为 `null` / `[]`，见上方说明**） |
| `Dockerfile.web` | 阶段 1 `node:22-alpine`：`npm ci && npm run build`；阶段 2 `nginx:1.27-alpine` 托管 `dist/` |
| `nginx.conf` | `/api/` → `http://api:8000`（路径原样透传，末尾不加斜杠）；`try_files ... /index.html` 支持 history 路由 |
| `docker-compose.yml` | `api` + `web`；`web` 等 `api` 的 `service_healthy` 再起；**没有 volumes** |
| `.env.example` | 可选构建参数说明（PIP_INDEX_URL / NPM_REGISTRY） |

## 一键启动

在仓库根（或任意目录用 `-f`）：

```bash
docker compose -f deploy/docker-compose.yml up -d --build
```

首次构建约 3–8 分钟（拉 `python:3.13-slim` / `node:22-alpine` / `nginx:1.27-alpine` + pip 装 lightgbm/pyarrow + npm ci + vite build）。

## 自检清单（B 验收用）

```bash
docker compose -f deploy/docker-compose.yml ps                      # api: healthy；web: Up
curl http://127.0.0.1:8000/api/health                               # data.status == "up"
docker exec steam-api python scripts/verify_env.py                  # 12 PASS / 0 warn / 0 fail
curl -s "http://127.0.0.1:8000/api/games?page=1&page_size=2"        # code=0, total=5000
curl -s "http://127.0.0.1:8000/api/games/730"                        # v3.7：data 末尾有 header_image / screenshots（当前镜像内为 null / []，补 COPY 后为真实 URL）
curl -s "http://127.0.0.1:8080/api/health"                          # 经 nginx 代理同样 code=0
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080/     # 200（SPA index）
```

浏览器打开 **http://127.0.0.1:8080** 走一遍四页 + 三条核心流程（`docs/B任务书_需求与接口.md` §2）。

**停止 / 重建 / 清空**：

```bash
docker compose -f deploy/docker-compose.yml down           # 停并删容器（保留镜像）
docker compose -f deploy/docker-compose.yml up -d --build  # 数据或代码更新后重建（data 在镜像里，必须重建）
docker compose -f deploy/docker-compose.yml down --rmi local --volumes   # 连本地镜像一起清
```

## 常见问题

**1. 拉基础镜像超时**
国内网络可在 `daemon.json` 配 registry mirror（如 `docker.m.daocloud.io`），或手动 `docker pull docker.m.daocloud.io/library/python:3.13-slim` 后 `docker tag`。

**2. pip / npm 安装慢或失败**
Dockerfile 默认走阿里云 PyPI、npmmirror；切回官方源（compose 已把 `PIP_INDEX_URL` / `NPM_REGISTRY` 透传为 build-arg，两种方式等价）：

```bash
# 方式一：deploy/.env 写入 PIP_INDEX_URL=https://pypi.org/simple/ 后重建（见 .env.example）
docker compose -f deploy/docker-compose.yml build

# 方式二：命令行临时覆盖（bash / Git Bash；只影响本次 build）
PIP_INDEX_URL=https://pypi.org/simple/ NPM_REGISTRY=https://registry.npmjs.org/ \
  docker compose -f deploy/docker-compose.yml build
```

**3. 8080 / 8000 被占**
改 `deploy/docker-compose.yml` 的 `ports`（如 `"18080:80"`），再 `up -d`。

**4. 前端打开但接口 502**
`docker compose -f deploy/docker-compose.yml ps` 看 api 是否 healthy；`docker compose -f deploy/docker-compose.yml logs api --tail 50`。
多半是构建上下文里没有 `data/steam.db`（检查是否在仓库根构建、`.dockerignore` 有没有误排 `data` 或 `*.db`）。

**5. 构建上下文异常大 / 构建慢**
`data/raw/` 没被 `.dockerignore` 排除（它在仓库根，不在 `deploy/`）；确认根目录有 `.dockerignore`。

**6. pydantic / starlette 版本冲突**
Dockerfile 里没有钉版本（跟 `requirements.txt` 一致；本机 `.venv` 已验证 `pytest` 全绿（2026-12-24 为 202 passed，2026-12-25 为 331 passed，同日 v3.7 图片字段后为 341 passed））。若 CI 里 `pip install` 解析出问题，在容器里复现并把 `pip freeze` 贴给 A 看。

**7. verify_env 报 `lightgbm(OSError)` 或 `libgomp.so.1: cannot open shared object file`**
`python:3.13-slim` 没有 OpenMP 运行时。`Dockerfile.api` 已装 `libgomp1`（apt-get），若改动后退回旧镜像，重新 `up -d --build api` 即可。这是 lightgbm 的 wheel 依赖，不是 requirements 或数据的问题。

## 与 e2e 的关系

`tests/e2e/` 的 Playwright 默认打 `http://127.0.0.1:5173`（`npm run dev`），测的是 dev server；Docker 起的是 nginx 托管的构建产物。要让 e2e 打 Docker 版，临时把 `playwright.config.js` 的 `baseURL` 改成 `http://127.0.0.1:8080` 并去掉 `webServer` 的前端项即可（不建议长期改）。

## 浏览器通道（e2e）

`playwright.config.js` 的 `channel` 自动探测：本机有 Chrome 用 `chrome`，否则用 `msedge`；可用 `set PLAYWRIGHT_CHANNEL=msedge` 强制指定（A 机只有 Edge）。
