# Steam 游戏市场分析与智能推荐系统

基于 Steam 公开数据的游戏市场分析与智能推荐系统，包含数据采集、清洗入库、市场分析、相似推荐、偏好推荐、好评率预测和评论分析。

## 技术栈

- 后端：Python + FastAPI + SQLite/DuckDB
- 前端：Vue3 + Vite + Vue Router + Element Plus + ECharts + axios（源码在 `src/web/`）
- 推荐与模型：scikit-learn + LightGBM
- 评论分析：VADER 情感 + TF-IDF 差评主题

## 快速开始

后端依赖：

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
pip install -r requirements.txt
```

前端（需 Node 18+）：

```bash
cd src/web
npm install
npm run dev
```

接口尚未就绪，后端启动命令待补充。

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
