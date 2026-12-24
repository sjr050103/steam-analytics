"""运行环境与数据包自检脚本（交付/部署前跑一遍）。

用途：B 解压数据包、或演示前，确认「依赖、数据库、模型与产物、API 路由」四类都就绪。
只读，不修改任何文件；不联网；不启动服务。

用法：
    python scripts/verify_env.py
    python scripts/verify_env.py --db data/steam.db --processed data/processed
    python scripts/verify_env.py --skip-api
    python scripts/verify_env.py --strict      # WARN 也视为失败（退出码 1）

退出码：0 = 无 FAIL；1 = 存在 FAIL（--strict 时存在 WARN 也为 1）。
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_DB = ROOT / "data" / "steam.db"
DEFAULT_PROCESSED = ROOT / "data" / "processed"

# 数据包固定的数据规模
EXPECTED_COUNTS = {
    "games": 5000,
    "game_tags": 95130,
    "reviews": 50000,
    "review_summary": 100,
}

# games 表必须存在的扩展列（v2 8 列 + v3 5 列）
REQUIRED_GAME_COLUMNS = [
    "metacritic",
    "achievements",
    "windows",
    "mac",
    "linux",
    "categories",
    "languages_count",
    "required_age",
    "about_the_game",
    "website",
    "dlc_count",
    "uses_ai",
    "ai_disclosure",
]

EXPECTED_JSON_ARTIFACTS = [
    "live_vs_snapshot.json",
    "market_extra.json",
    "market_v3.json",
    "model_calibration.json",
    "model_metrics.json",
    "recommend_eval.json",
    "recommend_eval_v3.json",
    "review_analysis_summary.json",
    "review_quality.json",
    "review_topics.json",
    "vader_validation.json",
]

# 模型文件 -> 期望特征维度
EXPECTED_MODELS = {
    "model_positive_rate.joblib": 76,
    "model_pre_release.joblib": 90,
}

REQUIRED_MODULES = [
    "fastapi",
    "uvicorn",
    "pandas",
    "numpy",
    "sklearn",
    "lightgbm",
    "joblib",
    "pyarrow",
    "vaderSentiment",
    "requests",
    "pytest",
    "httpx",
]

EXPECTED_API_ROUTES = 19

RESULTS: list[tuple[str, str, str]] = []


def add(status: str, name: str, detail: str = "") -> None:
    """status: PASS / WARN / FAIL"""
    RESULTS.append((status, name, detail))


def check_python() -> None:
    v = sys.version_info
    ver = f"{v.major}.{v.minor}.{v.micro}"
    if (v.major, v.minor) >= (3, 10):
        add("PASS", "python", f"版本 {ver}")
    else:
        add("FAIL", "python", f"版本 {ver}，需要 3.10+")


def check_dependencies() -> None:
    import importlib

    missing: list[str] = []
    for mod in REQUIRED_MODULES:
        try:
            importlib.import_module(mod)
        except Exception as exc:  # noqa: BLE001 - 汇总所有导入失败
            missing.append(f"{mod}({type(exc).__name__})")
    if missing:
        add("FAIL", "dependencies", "缺少依赖：" + ", ".join(missing))
    else:
        add("PASS", "dependencies", f"{len(REQUIRED_MODULES)} 个依赖均可导入")


def check_database(db_path: Path) -> None:
    if not db_path.exists():
        add("FAIL", "database", f"数据库不存在：{db_path}")
        return
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        add("FAIL", "database", f"无法打开数据库：{exc}")
        return
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table, expected in EXPECTED_COUNTS.items():
            if table not in tables:
                add("FAIL", f"db.{table}", "表不存在")
                continue
            actual = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            if actual == expected:
                add("PASS", f"db.{table}", f"行数 {actual}")
            else:
                add("FAIL", f"db.{table}", f"行数 {actual}，期望 {expected}")

        cols = {r[1] for r in conn.execute("PRAGMA table_info(games)")}
        missing = [c for c in REQUIRED_GAME_COLUMNS if c not in cols]
        if missing:
            add("FAIL", "db.games.columns", "缺少列：" + ", ".join(missing))
        else:
            add("PASS", "db.games.columns", f"共 {len(cols)} 列，v2/v3 扩展列齐全")

        # v3 关键内容抽查：AI 披露 109 款、简介非空 4973
        try:
            ai_n = conn.execute("SELECT COUNT(*) FROM games WHERE uses_ai = 1").fetchone()[0]
            about_n = conn.execute(
                "SELECT COUNT(*) FROM games WHERE about_the_game IS NOT NULL AND about_the_game != ''"
            ).fetchone()[0]
            if ai_n == 109 and about_n == 4973:
                add("PASS", "db.games.v3_values", f"uses_ai=1 共 {ai_n}，简介非空 {about_n}")
            else:
                add("WARN", "db.games.v3_values", f"uses_ai=1 共 {ai_n}（期望 109），简介非空 {about_n}（期望 4973）")
        except sqlite3.Error as exc:
            add("WARN", "db.games.v3_values", f"抽查失败：{exc}")
    finally:
        conn.close()


def check_artifacts(processed_dir: Path) -> None:
    if not processed_dir.exists():
        add("FAIL", "artifacts", f"目录不存在：{processed_dir}")
        return

    missing_json = [f for f in EXPECTED_JSON_ARTIFACTS if not (processed_dir / f).exists()]
    if missing_json:
        add("FAIL", "artifacts.json", "缺少：" + ", ".join(missing_json))
    else:
        bad: list[str] = []
        for name in EXPECTED_JSON_ARTIFACTS:
            try:
                with open(processed_dir / name, encoding="utf-8") as fh:
                    json.load(fh)
            except Exception as exc:  # noqa: BLE001
                bad.append(f"{name}({type(exc).__name__})")
        if bad:
            add("FAIL", "artifacts.json", "解析失败：" + ", ".join(bad))
        else:
            add("PASS", "artifacts.json", f"{len(EXPECTED_JSON_ARTIFACTS)} 个 JSON 均可解析")

    try:
        import joblib
    except Exception as exc:  # noqa: BLE001
        add("FAIL", "artifacts.models", f"无法导入 joblib：{exc}")
        return

    for name, expected_dim in EXPECTED_MODELS.items():
        path = processed_dir / name
        if not path.exists():
            add("FAIL", f"model.{name}", "文件不存在")
            continue
        try:
            bundle = joblib.load(path)
        except Exception as exc:  # noqa: BLE001
            add("FAIL", f"model.{name}", f"加载失败：{type(exc).__name__}: {exc}")
            continue
        if not isinstance(bundle, dict) or "model" not in bundle:
            add("FAIL", f"model.{name}", "结构异常：应为含 model/feature_names 的字典")
            continue
        dim = len(bundle.get("feature_names") or [])
        if dim != expected_dim:
            add("FAIL", f"model.{name}", f"特征维度 {dim}，期望 {expected_dim}")
        else:
            add("PASS", f"model.{name}", f"可加载，特征 {dim} 维")


def check_api() -> None:
    try:
        from src.api.main import app
    except Exception as exc:  # noqa: BLE001
        add("FAIL", "api.import", f"导入 src.api.main 失败：{type(exc).__name__}: {exc}")
        return
    paths = sorted({getattr(r, "path", "") for r in app.routes if getattr(r, "path", "").startswith("/api")})
    if len(paths) == EXPECTED_API_ROUTES:
        add("PASS", "api.routes", f"/api 路由 {len(paths)} 条（routes={len(paths)}）")
    else:
        add("FAIL", "api.routes", f"/api 路由 {len(paths)} 条（routes={len(paths)}），期望 {EXPECTED_API_ROUTES}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Steam 项目运行环境与数据包自检")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="steam.db 路径（默认 data/steam.db）")
    parser.add_argument("--processed", default=str(DEFAULT_PROCESSED), help="processed 目录（默认 data/processed）")
    parser.add_argument("--skip-api", action="store_true", help="跳过导入 FastAPI 应用与路由数检查")
    parser.add_argument("--strict", action="store_true", help="WARN 也返回退出码 1")
    args = parser.parse_args()

    check_python()
    check_dependencies()
    check_database(Path(args.db))
    check_artifacts(Path(args.processed))
    if not args.skip_api:
        check_api()

    for status, name, detail in RESULTS:
        print(f"[{status}] {name}: {detail}")
    n_pass = sum(1 for s, _, _ in RESULTS if s == "PASS")
    n_warn = sum(1 for s, _, _ in RESULTS if s == "WARN")
    n_fail = sum(1 for s, _, _ in RESULTS if s == "FAIL")
    print(f"[done] pass={n_pass} warn={n_warn} fail={n_fail}")

    if n_fail > 0:
        return 1
    if args.strict and n_warn > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
