# Steam 项目 — 代码协作与合并规范

> 版本：v1.12 ｜ 日期：2026-12-28 ｜ 适用：A（数据/算法/接口）、B（页面/部署/测试）
> 配套文档：`Steam项目_总计划.md`、`docs/README.md`
> 原则：**统一仓库、各自分支、每晚 PR 合并、文件所有权分开；不互相传 zip 覆盖。**
> v1.12 说明（2026-12-28）：B 封面加载修复合入——PR #11（分支 `b/cover-fix`，提交 `30f84c4`，父 `ebfce81`）经 A 复验通过后以 GitHub merge commit `5f6f3a1` 合入 main 并推送；2 文件（`frontend/src/views/GamesView.vue` +29/−4 + `tests/e2e/specs/02-games.spec.js` +55），+84 / −4，仅 B 边界（未动 `src/`、`data/`、`scripts/`、`tests/*.py`、`docs/`）。内容：游戏库封面 `<img>`/占位 `:key` 绑 appid（翻页换新元素）、去掉 `loading="lazy"`、失败后 600ms / 1400ms 自动重试 2 次（`_retry` 参数）、翻页/筛选清空失败与重试标记；新增 2 条 e2e（分页封面正常显示、封面偶发失败自动重试）；e2e 97 → **99 passed**，pytest 仍 **343 passed**（详见 `docs/验收记录_B封面修复_2026-12-28.md`）。
> v1.11 说明（2026-12-26）：B 收尾打磨批次5 合入——PR #10（分支 `b/batch5-polish`，提交 `fb61e4f`，父 `fa04d92`）经 A 验收通过后以 merge commit `a65a162` 合入 main 并推送；7 文件（`frontend/src/` 6 + `tests/e2e/` 1），+114 / −35，仅 B 边界（未动 `src/`、`data/`、`scripts/`、`tests/*.py`、`docs/`）。内容：B5-1 `#category_*` 类别只显中文；B5-2 新增 `NumText.vue`（`.num` 只包数字、中文单位走 sans，文本不变）；B5-3 `.tag-chip` 英文 `--ink` 亮于中文、彩芯 `.zh` 同色降透明；B5-4 4 个译名校准；B5-5 `.zh` 2px 间距；附：详情页 `load()` 改为 `gameDetail` 先渲染、`similar`/`predict` 异步回填（`loadSeq` 保护）；新增 I8/I9；e2e 95 → **97 passed**，pytest 仍 **343 passed**；实机截图读屏 + 延迟注入（详见 `docs/验收记录_B批次5_2026-12-26.md`）。
> v1.10 说明（2026-12-26）：B 中英并排批次4 合入——PR #8（分支 `b/i18n-labels`，提交 `fdb24cf`，父 `84142a8`）经 A 验收通过后以 merge commit `81f85fe` 合入 main 并推送；13 文件（`frontend/src/` 9 + `tests/e2e/` 4），+976 / −106，仅 B 边界（未动 `src/`、`data/`、`scripts/`、`tests/*.py`、`docs/`）。内容：标签/品类/类别中英并排（新增 `zh-map.json` 462/27/65、`GenreList.vue`、`.zh` 浅色、图表 `rich` 双色；接口值不变）、口碑页 12 列网格重排、批次3 残余 6 条清理、新增 `10-i18n.spec.js` I1–I7 + L1；e2e 87 → **95 passed**，pytest 仍 **343 passed**；A 侧实机逐页截图读屏 + 库内全量对账（详见 `docs/验收记录_B批次4_2026-12-26.md`）。
> v1.9 说明（2026-12-26）：B 文案与排版批次3 合入——PR #7（分支 `b/batch3-copy`，提交 `1fae196`，父 `f81a811`）经 A 验收通过后以 merge commit `411ea59` 合入 main 并推送；22 文件（`frontend/index.html` 1 + `frontend/src/` 12 + `tests/e2e/` 9），+383 / −204，仅 B 边界（未动 `src/`、`data/`、`scripts/`、`tests/*.py`、`docs/`）。内容为批次3 修正单 P0 8 条 + P1 六组 + 新增 `09-copy.spec.js` C1–C7；e2e 80 → **87 passed**，pytest 仍 **343 passed**；A 侧实机逐页截图读屏验收（详见 `docs/验收记录_B批次3_2026-12-26.md`）。
> v1.8 说明（2026-12-26）：B 批次2 合入——PR #6（分支 `b/next-batch`，提交 `baa6d23`）经 A 验收通过后以 merge commit `84f53ff` 合入 main 并推送；17 文件（`frontend/src/` 11 文件 + `tests/e2e/` 6 文件），+992 / −181，仅 B 边界（未动 `src/`、`tests/*.py`、`docs/`、`data/`）。内容：交接单 §3.1–3.6 + UX PC 必改 U1/U2/U6/U7/U9/U10/U11/U12/U14 + 可选 U15–U18；新增 `frontend/src/components/CaliberNote.vue`（折叠口径说明）、`tests/e2e/specs/08-next-batch.spec.js`（18 条，N1–N18）。A 侧复验：`npm run build` ✓；Playwright e2e 62 → **80 passed**（约 1.6–3 分钟 = 35 条原有 + 27 条批次1验收 + 18 条批次2验收）；`pytest tests -q` **343 passed**（约 52s；含 A 侧同日 `5e6612f` U13 `/api/recommend/similar` 同名同封面去重 + U19 `/api/analytics/reviews/samples` 正文 `html.unescape` 新增 2 条）。前端显示口径（批次2 起）：接口 `label` 仍为「高口碑 / 一般」，前端显示名改为「特别好评档（好评率 ≥ 0.8）」/「未达特别好评档」，预测数字标「档位概率」并注明「档位概率 ≠ 预测好评率」，基准率 72.3%（3,614/5,000）；样本口径注脚已上总览/游戏库/发行年份卡。§2.2 / §4.4 的 pytest 与 e2e 现状数同步为 343 / 80。
> v1.7 说明（2026-12-25）：B 修复批次1 合入——`b/fix-batch1`（`a17b126`，父 `7d10940`）全在 B 边界（16 文件，+1050/−61：`frontend/src/` 8 文件 + `tests/e2e/` 8 文件，未碰 A 的 `src/ data/ scripts/ tests/*.py docs/`），修复验收清单 BUG-01~21；经 A 侧只读复验（独立 worktree：`npm run build` ✓ 8.35s；Playwright e2e 35 → **62 passed**（约 1.6 分钟 = 35 条原有 + 27 条新增验收用例 `tests/e2e/specs/07-acceptance.spec.js`，21 BUG 全覆盖）；pytest 仍 **341 passed**（43.63s，1 条原有 StarletteDeprecationWarning））后 ff 合并进本地 main，**A 未 push**（本地 main 领先 origin/main 1 个提交）；附带 v3.7 插图接入（游戏库列表封面、详情页轮播：封面 + 最多 3 截图、5 秒自动滚动、箭头/圆点、4 款缺封面占位与加载失败兜底、总览 Top10/榜单小封面）、顶栏页面缩放条 70–150%（`document.documentElement.style.zoom`，localStorage 记住）、`<keep-alive>` 后退保留筛选/结果、详情页口碑预测卡（调 `/api/predict`）；验收发现 7 条不阻塞问题排入下一批 B（详见 `docs/验收记录_B修复批次1_2026-12-25.md`）。v1.6 说明（2026-12-25）：v3.7 图片字段上线——5 条路由条目末尾新增 `header_image`、详情另加 `screenshots`（`data/game_media.json` 约 2.9 MB，不进 `steam.db`）；pytest 现状 331 → **341 passed**（约 48s，v3.7 新增 10 条）；`deploy/Dockerfile.api` 补 COPY `data/game_media.json`；API 文档 / 接口契约升至 **v3.7**。v1.5 说明（2026-12-25）：口径同步——后端 pytest 现状由 202 passed 更新为 **331 passed**（约 43s；12-24 为 202，A 侧 v3.6 四条口径 + 代码复核共新增 129 条；1 条无关第三方 StarletteDeprecationWarning）；接口文档 / 接口契约升至 **v3.6**（2026-12-25：`/api/analytics/tags` 的 `top` 上限 500、`/api/predict/{appid}` 新增 `decision_threshold: 0.5`、422 `message` 全中文、`achievements`/`required_age` 口径）；目录骨架 `src/web/` 改为仓库根 `frontend/`（已合入）、`deploy/` 已落地（B 机实跑验证，A 机无 Docker 守护进程未复测）。v1.4 说明（2026-12-24）：B 的 Docker 与样式两个 PR 合入 main——`deploy/`（Dockerfile.api / Dockerfile.web / nginx.conf / docker-compose.yml / README.md / .env.example）+ 根 `.dockerignore`（构建上下文 = 仓库根，只排 `data/raw`，不排 `data/`、`*.db`、`deploy/`）；`frontend/src` 字号整体放大一档、口碑页长度分布图例避让 y 轴名（无接口/逻辑变更）。v1.3 说明（2026-12-24）：B 的 Vue3 看板以 `frontend/` 合入 main（`src/web/` 为规划名，未使用），UI 自动化 Playwright 35 条在 `tests/e2e/specs/`；`deploy/` 仍待 B 的 Docker 提交。v1.2 说明（2026-12-24）：**数据入库**——`data/steam.db` 与 `data/processed/` 纳入 Git，双方 `git pull` 对齐，不再每次传数据包；`data/raw/` 原始数据仍不入库。v1.1 说明：按 v3 仓库现状核对目录骨架、脚本/测试清单、测试命令与数据包引用。

## 1. 第一次准备

### 1.1 建仓库并加协作者

1. A 在 GitHub 建仓库 `steam-analytics`。
2. Settings → Collaborators → 添加 B 的 GitHub 账号。
3. A 先把目录骨架推到 `main`，B 再 clone，避免两人各建一套目录。

```bash
git clone https://github.com/<你的账号>/steam-analytics.git
cd steam-analytics
git config user.name "A"
git config user.email "a@example.com"
```

### 1.2 目录骨架

```
steam-analytics/
├─ data/ raw/ processed/ steam.db
├─ scripts/ collect_dataset.py collect_reviews_dataset.py etl.py validate.py schema.sql
│           verify_env.py analyze_reviews_baseline.py review_topics.py merge_review_topics.py
│           review_quality_report.py compare_live_vs_snapshot.py analyze_market_v3.py
│           bench_market.py bench_api.py eval_recommend.py eval_recommend_quality.py
│           eval_model_calibration.py exp_model_improve.py exp_model_text_robust.py exp_recommend_mmr.py
│           eval_model_errors.py exp_model_threshold.py exp_model_regression.py
├─ src/
│  ├─ analysis/  market.py（市场指标）
│  ├─ recommend/ similar.py（相似推荐）、preference.py（偏好推荐）、diversity.py（MMR 多样性重排）
│  ├─ model/     features.py（特征）、train.py（训练）、predict.py（预测）
│  └─ api/       main.py（FastAPI 入口与全部 19 条路由）
├─ frontend/     看板页面（B 负责，2026-12-24 已合入；Vue3 + ECharts + Element Plus + Vite，4 页看板；规划名 src/web/ 未使用）
├─ tests/ test_api.py test_modules.py test_data_quality.py test_validate.py
│         test_recommend_diversity.py test_verify_env.py e2e/test_e2e.py
├─ docs/
├─ deploy/       Dockerfile.api / Dockerfile.web / nginx.conf / docker-compose.yml / README.md / .env.example
├─ requirements.txt README.md
```

### 1.3 `.gitignore`

数据文件、数据库、密钥、虚拟环境都不进 Git：

```gitignore
__pycache__/
*.pyc
.venv/
venv/
.env
data/raw/
data/processed/
*.db
*.sqlite
node_modules/
.pytest_cache/
.DS_Store
.tmp*/
docs/internal/
```

### 1.4 `.gitattributes`

避免 Windows 换行符导致整文件冲突：

```
* text=auto
*.py text eol=lf
```

### 1.5 约定

- `main` 只放能跑的版本，**任何人都不直接 push main**，一律走分支 + PR。
- 仓库是 public 时可在 Settings → Branches 给 `main` 加保护；private 就靠两人约定。
- 不提交 `.env`，需要配置时提供 `.env.example`。

## 2. 分支命名与文件所有权

### 2.1 分支命名

| 成员 | 分支示例 | 用途 |
|---|---|---|
| A | `a/collect`、`a/etl`、`a/recommend`、`a/model`、`a/api` | 数据、推荐、模型、接口 |
| B | `b/pages`、`b/reviews`、`b/deploy`、`b/tests` | 页面、评论分析、部署、测试 |

一个分支只做一件事，合并后删除分支。

### 2.2 文件所有权

| 目录/文件 | 负责人 | 说明 |
|---|---|---|
| `scripts/` | A | 采集、清洗、校验、市场/评论分析、模型/推荐评估脚本 |
| `src/api/` | A | 全部 FastAPI 路由、schema、入口（`main.py`） |
| `src/recommend/`、`src/model/` | A | 推荐与模型 |
| `src/analysis/`（市场指标） | A | 市场分析 SQL/函数（当前仅 `market.py`） |
| 评论分析脚本 | B 口径、A 落地 | v3 实际位于 `scripts/analyze_reviews_baseline.py`、`review_topics.py`、`merge_review_topics.py`、`review_quality_report.py`（`src/analysis/reviews.py` 为规划名，当前不存在） |
| `frontend/` | B | 4 页看板（Vue3 + ECharts）、API 封装（`src/api/index.js`）；规划名 `src/web/` 未使用，2026-12-24 已合入 main |
| `tests/` | B | 接口测试、UI 自动化、数据质量测试（现状：2026-12-26 重跑 pytest 全量 **343 passed**（约 52s；12-24 为 202，A 侧 v3.6 四条口径 + 代码复核 + v3.7 图片字段共新增 139 条 → 341，2026-12-26 A 侧 U13/U19 再新增 2 条 → 343）；Playwright UI 自动化 99 条（35 条原有 + 27 条批次1验收用例 `07-acceptance.spec.js` + 18 条批次2验收用例 `08-next-batch.spec.js` + 7 条批次3用例 `09-copy.spec.js` + 10 条批次4/5用例 `10-i18n.spec.js`（I1–I9、L1） + 2 条封面修复用例 `02-games.spec.js`（分页封面正常显示、封面偶发失败自动重试）；2026-12-25 B 修复批次1 合入 `a17b126` 后 62 条，2026-12-26 B 批次2 PR #6 合入 `84f53ff` 后 80 条，2026-12-26 B 批次3 PR #7 合入 `411ea59` 后 87 条，2026-12-26 B 批次4 PR #8 合入 `81f85fe` 后 95 条，2026-12-26 B 批次5 PR #10 合入 `a65a162` 后 97 条，2026-12-28 B 封面修复 PR #11 合入 `5f6f3a1` 后 99 条）在 `tests/e2e/specs/`，独立 npm 运行、不计入 pytest 数） |
| `deploy/` | B | docker-compose、README 部署部分（2026-12-24 已合入：Dockerfile.api / Dockerfile.web / nginx.conf / docker-compose.yml / README.md / .env.example；B 机实跑 api healthy / web Up / `/api/health` code=0，A 机无 Docker 守护进程未复测） |
| `docs/` | B 主，A 补技术章节 | 各自新建文件，不互相改 |
| `src/api/main.py` | A | 公共入口（请求体模型与校验也写在 `main.py`，当前无单独 `schemas.py`），B 需要改先提需求 |
| `requirements.txt`、`README.md` | B | B 统一合并依赖与说明，A 提新增依赖 |

## 3. 每天开发流程

### 3.1 早上先同步

```bash
git checkout main
git pull origin main
```

### 3.2 开自己的分支

```bash
# A 示例
git checkout -b a/collect

# B 示例
git checkout -b b/pages
```

### 3.3 小步提交

每完成一个小功能就提交，不要攒一天：

```bash
git add scripts/collect_dataset.py
git commit -m "feat: 采集 5000 款游戏数据"
git push -u origin a/collect
```

提交信息前缀约定：

- `feat:` 新功能
- `fix:` 修 bug
- `docs:` 文档
- `test:` 测试
- `refactor:` 重构
- `merge:` 解决冲突

### 3.4 提交前自检

```bash
git status          # 确认没有 data/、steam.db、.env
git diff --cached   # 确认只改了自己的文件
```

## 4. 晚上 20:30 合并

### 4.1 开 PR

在 GitHub 上开 Pull Request：`a/collect → main`、`b/pages → main`。

PR 描述模板：

```
## 改了什么
- 采集脚本 + 字段解析

## 怎么验证
- D:/anaconda3/python.exe scripts/collect_dataset.py --limit 5000

## 影响谁
- 无，仅新增 scripts/
```

### 4.2 互相 review

对方看一遍 diff，至少确认：

- 只改了自己负责的目录
- 没有提交数据文件、密钥、缓存
- 本地能启动或测试通过
- 接口字段和契约一致

### 4.3 合并顺序

1. 先合小改动，再合大改动。
2. 先合后端接口，再合前端页面；前端如果先用 mock 数据，也要在合并后接真实接口。
3. 合并后两人都执行：

```bash
git checkout main
git pull origin main
```

### 4.4 合并后 smoke test

```bash
# 后端（仓库根目录执行）
D:/anaconda3/python.exe -m uvicorn src.api.main:app --port 8000
# 自动化测试（当前 343 passed≈52s，含真实 uvicorn e2e；2026-12-26 重跑，含 A 侧 U13/U19 新增 2 条；12-24 为 202，A 侧 v3.6 四条口径 + 代码复核 + v3.7 图片字段共新增 139 条 → 341）
D:/anaconda3/python.exe -m pytest tests -q
# 环境与产物自检（期望全 PASS，退出码 0）
D:/anaconda3/python.exe scripts/verify_env.py
# 数据质量校验（30 项，应输出 warnings=0）
D:/anaconda3/python.exe scripts/validate.py
# 看板（Vue3，B 负责；已合入 frontend/，先起 API；/api 代理 127.0.0.1:8000）
cd frontend && npm ci && npm run dev
# UI 自动化（Playwright 99 条 = 35 条原有 + 27 条批次1验收用例 07-acceptance.spec.js + 18 条批次2验收用例 08-next-batch.spec.js + 7 条批次3用例 09-copy.spec.js + 10 条批次4/5用例 10-i18n.spec.js（I1–I9、L1） + 2 条封面修复用例 02-games.spec.js（分页封面正常显示、封面偶发失败自动重试），约 3 分钟；自动拉起后端与前端；无 Chrome 自动回退 Edge）
cd tests/e2e && npm ci && npx playwright test
```

至少能打开首页、能查一条游戏、能出推荐，才算合并完成。

## 5. 冲突处理

谁后合并，谁解决。以 B 的分支落后为例：

```bash
git checkout b/pages
git merge main
# 打开冲突文件，解决后：
git add .
git commit -m "merge: 解决与 main 的冲突"
git push
```

VS Code 打开冲突文件，点 `Accept Current` / `Accept Incoming` / `Accept Both`，改完删掉 `<<<<<<<`、`=======`、`>>>>>>>` 标记，跑一遍再提交。

**规则**：不要直接删对方代码；不确定先问一句；冲突解决后必须再跑一次启动检查。

## 6. 防止冲突的 5 条规则

1. **文件所有权**：按第 2.2 节执行，不跨目录改。
2. **公共文件指定人改**：`main.py`（含请求体模型，无单独 `schemas.py`）归 A；`requirements.txt`、`README.md` 归 B。
3. **不要让 AI 各自生成整套项目**：先从 `main` 拉同一骨架，AI 只生成自己负责的单个模块，粘贴到对应目录；不要让 AI 重建整个目录结构。
4. **数据入库（v1.2 起）**：`data/steam.db`（约 45MB）与 `data/processed/`（19 JSON + 2 模型，约 4MB）纳入 Git，A 更新后 commit/push，B `git pull` 即得，**不再每次传数据包**（GitHub 单文件上限 100MB，当前均在限内）；`data/raw/` 原始抓取数据（约 1.2GB）不入库，需要时用 `collect_dataset.py` / `collect_reviews_dataset.py` 重新生成；数据更新提交时不要同时改代码逻辑（分开 commit，方便回滚与定位）。历史数据包 `B数据包_steam数据与模型_v3.zip` 仅作离线备份。
5. **小步提交、先 pull 再 push**：每次提交只做一件事，不要攒到周日一次合并。

## 7. 数据与配置同步

| 内容 | 是否入 Git | 同步方式 |
|---|---|---|
| 代码、文档、测试 | 是 | Git + PR |
| `data/processed/` | **是**（v1.2 起） | 随 Git 分发，`git pull` 即得 |
| `data/steam.db` | **是**（v1.2 起，约 45MB） | 随 Git 分发，`git pull` 即得；更新后跑 `validate.py` + `pytest tests -q` 再提交 |
| `data/raw/` | 否（约 1.2GB） | 不入库；需要时跑 `collect_dataset.py` / `collect_reviews_dataset.py` 重新生成 |
| `.env`、API Key | 否 | 各自本地配置，提供 `.env.example` |
| `requirements.txt` | 是 | B 统一合并，A 提新增依赖 |

## 8. 合并检查清单

- [ ] 只改了自己负责的目录
- [ ] 没有提交 `data/`、`steam.db`、`.env`、`__pycache__`
- [ ] 合并前已经 pull 过 `main`
- [ ] 本地能启动或测试通过
- [ ] PR 写清改了什么、怎么验证
- [ ] 对方看过 diff 再合并
- [ ] 合并后 `main` 能跑 smoke test

## 9. 常见问题

**push 被拒（non-fast-forward）**
先同步再推：

```bash
git pull origin main
git push
```

**误提交了 `steam.db` 或 `.env`**

```bash
git rm --cached data/steam.db
# 确认 .gitignore 已包含该文件
git commit -m "chore: 移除误提交的数据文件"
git push
```

如果已经推到远程且含密钥，立刻删除仓库里的文件并更换密钥。

**合并错了想回退**
优先用 `git revert`，不要对 `main` 用 `git reset --hard`：

```bash
git revert <commit-id>
```

**GitHub 访问慢**
备选 Gitee 或 GitCode 私有仓库，流程一样；也可用 GitHub Desktop 图形界面，不必记命令。

**不要用微信传 zip 合并**
实在只能这样时，也只覆盖自己负责的目录，并且先 `git pull`，否则会覆盖对方代码。

## 10. 一天示例

| 时间 | 动作 |
|---|---|
| 10:00 | 站会 10 分钟；两人 `git checkout main && git pull` |
| 10:10 | A 开 `a/collect`，B 开 `b/pages` |
| 13:00 | 各自小步 commit + push |
| 20:00 | 完成当天功能，准备 PR |
| 20:30 | 开 PR、互相 review、合并；合并后 pull + smoke test |
| 21:00 | A 更新共享盘 `steam.db`；B 更新文档/看板 |
| 22:00 | 记录当天完成项和阻塞项 |

## 11. 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.12 | 2026-12-28 | **B 封面修复合入**：PR #11（`b/cover-fix`，`30f84c4`，父 `ebfce81`）经 A 复验通过后以 GitHub merge commit `5f6f3a1` 合入 main 并推送；2 文件（`frontend/src/views/GamesView.vue` +29/−4 + `tests/e2e/specs/02-games.spec.js` +55），+84 / −4，仅 B 边界；内容：游戏库封面换 key + 去掉 lazy + 失败自动重试 2 次（`_retry`）；新增 2 条 e2e；e2e 97 → **99 passed**，pytest 343 passed（`docs/验收记录_B封面修复_2026-12-28.md`） |
| v1.11 | 2026-12-26 | **B 批次5 合入**：PR #10（`b/batch5-polish`，`fb61e4f`，父 `fa04d92`）经 A 验收通过后以 merge commit `a65a162` 合入 main 并推送；7 文件（`frontend/src/` 6 + `tests/e2e/` 1），+114 / −35，仅 B 边界；内容：B5-1 `#category_*` 只显中文、B5-2 `NumText.vue`（`.num` 无中文单位）、B5-3 芯片中英层级 + 彩芯 `.zh`、B5-4 4 译名、B5-5 `.zh` 2px；附详情页 `similar`/`predict` 异步化；新增 I8/I9；e2e 95 → **97 passed**，pytest 343 passed；实机截图读屏 + 延迟注入（`docs/验收记录_B批次5_2026-12-26.md`） |
| v1.10 | 2026-12-26 | **B 批次4 合入**：PR #8（`b/i18n-labels`，`fdb24cf`，父 `84142a8`）经 A 验收通过后以 merge commit `81f85fe` 合入 main 并推送；13 文件（`frontend/src/` 9 + `tests/e2e/` 4），+976 / −106，仅 B 边界；内容：标签/品类/类别中英并排（`zh-map.json` 462/27/65 对库全覆盖、`GenreList.vue`、`.zh` 浅色、图表 `rich` 双色）、口碑页 12 列网格、批次3 残余 6 条；新增 `10-i18n.spec.js` I1–I7 + L1；e2e 87 → **95 passed**，pytest 343 passed；实机逐页截图读屏（`docs/验收记录_B批次4_2026-12-26.md`） |
| v1.9 | 2026-12-26 | **B 批次3 合入**：PR #7（`b/batch3-copy`，`1fae196`，父 `f81a811`）经 A 验收通过后以 merge commit `411ea59` 合入 main 并推送；22 文件（`frontend/index.html` 1 + `frontend/src/` 12 + `tests/e2e/` 9），+383 / −204，仅 B 边界（未动 `src/`、`data/`、`scripts/`、`tests/*.py`、`docs/`）；内容为批次3 修正单 P0 8 条 + P1 六组 + 新增 C1–C7；e2e 80 → **87 passed**，pytest 343 passed；实机逐页截图读屏验收（`docs/验收记录_B批次3_2026-12-26.md`） |
| v1.8 | 2026-12-26 | **B 批次2 合入**：PR #6（`b/next-batch`，`baa6d23`）经 A 验收通过后以 merge commit `84f53ff` 合入 main 并推送；17 文件（`frontend/src/` 11 文件 + `tests/e2e/` 6 文件），+992 / −181，仅 B 边界（未动 `src/`、`tests/*.py`、`docs/`、`data/`）；内容为交接单 §3.1–3.6 + UX PC 必改 U1/U2/U6/U7/U9/U10/U11/U12/U14 + 可选 U15–U18，新增 `frontend/src/components/CaliberNote.vue`（折叠口径说明）与 `tests/e2e/specs/08-next-batch.spec.js`（18 条，N1–N18）；A 侧复验：`npm run build` ✓ / Playwright e2e **80 passed**（约 1.6–3 分钟 = 35 原有 + 27 批次1验收 + 18 批次2验收）/ `pytest tests -q` **343 passed**（约 52s；含 A 侧同日 `5e6612f` U13 `/api/recommend/similar` 同名同封面去重 + U19 `/api/analytics/reviews/samples` 正文 `html.unescape` 新增 2 条）；前端显示口径：接口 `label` 仍为「高口碑 / 一般」，前端显示名改为「特别好评档（好评率 ≥ 0.8）」/「未达特别好评档」、预测数字标「档位概率」（≠ 预测好评率，基准率 72.3% = 3,614/5,000），样本口径注脚已上总览/游戏库/发行年份卡；§2.2 / §4.4 现状数同步为 343 / 80 |
| v1.7 | 2026-12-25 | **B 修复批次1 合入**：`b/fix-batch1`（`a17b126`，父 `7d10940`）仅 B 边界 16 文件（+1050/−61：`frontend/src/` 8 文件 + `tests/e2e/` 8 文件，未碰 A 的 `src/ data/ scripts/ tests/*.py docs/`），修复 BUG-01~21（21 条），附带 v3.7 插图接入（列表封面 / 详情轮播 / 缺封面占位 / 总览小封面）、页面缩放条 70–150%、`<keep-alive>` 后退保留筛选、详情页口碑预测卡；A 侧只读复验：`npm run build` ✓（8.35s）、Playwright e2e 35 → **62 passed**（约 1.6 分钟 = 35 原有 + 27 新增验收用例 `07-acceptance.spec.js`）、pytest 仍 **341 passed**（43.63s）；ff 合并进本地 main，**未 push**（领先 origin/main 1 个提交）；§2.2 / §4.4 的 e2e 条数同步 62；新增 `docs/验收记录_B修复批次1_2026-12-25.md`、`docs/口径_发行年份_样本与全市场_2026-12-25.md` |
| v1.6 | 2026-12-25 | v3.7 图片字段：pytest 现状 331 → **341 passed**（约 48s，新增 10 条）；API 文档 / 接口契约 v3.6 → **v3.7**（5 条路由 `header_image`、详情 `screenshots`、新增 `data/game_media.json`）；`deploy/Dockerfile.api` 补 COPY `data/game_media.json`（A 机无 Docker 未重建复测） |
| v1.5 | 2026-12-25 | 口径同步：pytest 现状 202 → **331 passed**（约 43s；A 侧 v3.6 四条口径 + 代码复核共新增 129 条，含 1 条无关第三方 StarletteDeprecationWarning）；目录骨架 `src/web/` 改为仓库根 `frontend/`（已合入）、`deploy/` 现状说明；§4.4 smoke test 测试数同步；接口文档/接口契约引用升至 v3.6（2026-12-25） |
| v1.0 | 2026-12-23 | 初版：分支、PR、冲突处理、文件所有权、数据不入库 |
| v1.3 | 2026-12-24 | **前端合入**：B 的 `b/frontend` 经 A review（仅 `frontend/` 18 文件 + `tests/e2e/` 10 文件，未动后端）+ A 复验（202 passed / 35 passed / npm build 通过）后 ff 合并 `8998d7c`；所有权表 `src/web/` 改 `frontend/`，`tests/` 补 UI 自动化说明 |
| v1.2 | 2026-12-24 | **数据入库**：`data/steam.db` 与 `data/processed/` 纳入 Git，`.gitignore` 仅保留 `data/raw/`、`*.db`（`!data/steam.db`）；同步 README/docs/README/B 文档；`.gitignore` 补齐；测试口径当前 **202 passed** |
| v1.1 | 2026-12-24 | 按 v3 仓库现状核对：目录骨架与脚本/测试清单、`pytest tests -q`（172 passed，当时值）与 `validate.py`（30 项）命令、数据包 `B数据包_steam数据与模型_v3.zip`、`src/web/` 与 `frontend/` 当前不存在、`.gitignore` 补齐 |
