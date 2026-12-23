# Steam 游戏市场分析与智能推荐系统

基于 Steam 公开数据的游戏市场分析与智能推荐系统，包含数据采集、清洗入库、市场分析、相似推荐、偏好推荐、好评率预测和评论分析。

## 快速开始

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
pip install -r requirements.txt
```

后续启动命令待补充。

## 数据采集

主数据源为 **FronkonGames/steam-games-dataset**（官方维护，MIT，约 15.6 万款游戏，持续更新）。
SteamSpy 对脚本请求启用了 Cloudflare JS 挑战（requests / curl / curl_cffi 均 403），故不直接抓取；
该数据集正是其爬虫从 Steam API + SteamSpy 抓取的结果，`tags`、`owners`、`peak_ccu` 等字段齐全。

```bash
# 1. 下载 parquet（约 183 MB，首次自动下载，之后跳过）并生成 5k 样本到 data/raw/steamspy/
python scripts/collect_dataset.py --limit 5000
# 2. 清洗入库
python scripts/etl.py
# 3. 数据质量校验
python scripts/validate.py
```

数据快照时间（2026-12-20）与采集时间会写入 `data/raw/steamspy/manifest.json`。

评论数据（英文评论，用于口碑分析与差评主题）：

```bash
python scripts/collect_reviews.py
python scripts/etl.py
```

> 备注：`scripts/collect_steamspy.py` 与 `scripts/collect_tags.py` 为早期 A 方案（SteamSpy 直采）的脚本，保留仅作参考，
> 在本机网络下会被 Cloudflare 拦截，不作为数据来源。

## 目录结构

```
steam-analytics/
├─ data/          原始数据与处理结果（不入 Git）
├─ scripts/       采集、清洗、校验脚本
├─ src/
│  ├─ analysis/   市场指标、评论分析
│  ├─ recommend/  相似推荐、偏好推荐
│  ├─ model/      特征、训练、评测
│  ├─ api/        FastAPI 接口
│  └─ web/        看板页面
├─ tests/         接口、数据质量、UI 自动化测试
├─ docs/          文档
└─ deploy/        部署配置
```

## 协作

- 主分支 `main` 只放可运行版本，不直接 push。
- 分支命名：A 用 `a/xxx`，B 用 `b/xxx`。
- 数据文件、`steam.db`、`.env` 不入库。
- 详细规范见项目总计划与代码协作规范。
