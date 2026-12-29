# Steam 游戏市场观测台 · Docker 本地启动

`deploy/` 两个镜像：**api**（FastAPI + 内置数据）和 **web**（Vue3 构建产物 + nginx 反代）。
启动后：前端 **http://127.0.0.1:8080**，后端直连 **http://127.0.0.1:8000/api/health**。

**数据入库**：`data/steam.db`、`data/processed/` 与 `data/game_media.json` 均随 Git 入库 → 镜像直接 `COPY`，**不用 volume**；数据更新 = 重建 api 镜像。

## 文件

| 文件 | 作用 |
|---|---|
| `../.dockerignore` | 位于仓库根（构建上下文根）：排除 `data/raw`、`frontend/node_modules`、`tests`、`docs` 等；不能排除 `data/`、`*.db`、`deploy/` |
| `Dockerfile.api` | `python:3.13-slim` → 装 `requirements.txt`、`libgomp1` → 拷 `src/`、`scripts/verify_env.py`、`data/steam.db`、`data/processed/`、`data/game_media.json` → `uvicorn src.api.main:app --host 0.0.0.0 --port 8000`；非 root；healthcheck 看 `data.status == "up"` |
| `Dockerfile.web` | 阶段 1 `node:22-alpine`：`npm ci && npm run build`；阶段 2 `nginx:1.27-alpine` 托管 `dist/` |
| `nginx.conf` | `/api/` → `http://api:8000`（路径原样透传，末尾不加斜杠）；`try_files ... /index.html` 支持 history 路由 |
| `docker-compose.yml` | `api` + `web`；`web` 等 `api` 的 `service_healthy` 再起；没有 volumes |
| `.env.example` | 可选构建参数（`PIP_INDEX_URL` / `NPM_REGISTRY`） |

## 一键启动

```bash
docker compose -f deploy/docker-compose.yml up -d --build
```

首次构建约 3–8 分钟（拉取 `python:3.13-slim` / `node:22-alpine` / `nginx:1.27-alpine` + pip 装 lightgbm/pyarrow + npm ci + vite build）。

## 自检清单

```bash
docker compose -f deploy/docker-compose.yml ps                      # api: healthy；web: Up
curl http://127.0.0.1:8000/api/health                               # data.status == "up"
docker exec steam-api python scripts/verify_env.py                  # 12 PASS / 0 warn / 0 fail
curl -s "http://127.0.0.1:8000/api/games?page=1&page_size=2"        # code=0, total=5000
curl -s "http://127.0.0.1:8000/api/games/730"                       # 含 header_image / screenshots
curl -s "http://127.0.0.1:8080/api/health"                          # 经 nginx 代理同样 code=0
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080/     # 200（SPA index）
```

浏览器打开 **http://127.0.0.1:8080**，走一遍五个页面与三条核心流程（市场总览 → 偏好推荐 → 游戏详情预测）。

**停止 / 重建 / 清空**：

```bash
docker compose -f deploy/docker-compose.yml down           # 停并删容器（保留镜像）
docker compose -f deploy/docker-compose.yml up -d --build  # 数据或代码更新后重建（data 在镜像里，必须重建）
docker compose -f deploy/docker-compose.yml down --rmi local --volumes   # 连本地镜像一起清
```

## 常见问题

**1. 拉基础镜像超时**
国内网络可在 Docker Desktop 的 `daemon.json` 配 registry mirror，或手动 `docker pull docker.m.daocloud.io/library/python:3.13-slim` 后 `docker tag`。

**2. pip / npm 安装慢或失败**
Dockerfile 默认走阿里云 PyPI、npmmirror；切回官方源（compose 已把 `PIP_INDEX_URL` / `NPM_REGISTRY` 透传为 build-arg）：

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
确认仓库根有 `.dockerignore` 且排除了 `data/raw/`、`frontend/node_modules/`。

**6. verify_env 报 `lightgbm(OSError)` 或 `libgomp.so.1: cannot open shared object file`**
`python:3.13-slim` 没有 OpenMP 运行时。`Dockerfile.api` 已安装 `libgomp1`（apt-get），改动后退回旧镜像需重新 `up -d --build api`。

## 与 e2e 的关系

`tests/e2e/` 的 Playwright 默认测 `http://127.0.0.1:5173`（`npm run dev`）；Docker 起的是 nginx 托管的构建产物。要让 e2e 测 Docker 版，临时把 `playwright.config.js` 的 `baseURL` 改成 `http://127.0.0.1:8080` 并去掉 `webServer` 的前端项即可。

## 浏览器通道（e2e）

`playwright.config.js` 的 `channel` 自动探测：本机有 Chrome 用 `chrome`，否则用 `msedge`；可用 `set PLAYWRIGHT_CHANNEL=msedge` 强制指定。
