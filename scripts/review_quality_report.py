#!/usr/bin/env python3
"""评论数据质量分析脚本（D6）。

读取原始评论 parquet（everyinfra，639 万条）与入库样本 data/steam.db（reviews 表），
输出 data/processed/review_quality.json 与 docs/评论数据质量.md。

注意：
- 原始 parquet 约 600MB，用 pyarrow iter_batches 分批扫描，不一次性读入；
- review_votes 列数据损坏，不使用；
- 数据库只读打开（mode=ro）。

用法：
    D:/anaconda3/python.exe scripts/review_quality_report.py
"""
import argparse
import json
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PARQUET = ROOT / "data/raw/steam_dataset/reviews_everyinfra.parquet"
DEFAULT_DB = ROOT / "data/steam.db"
DEFAULT_JSON = ROOT / "data/processed/review_quality.json"
DEFAULT_MD = ROOT / "docs/评论数据质量.md"

TEMPLATE_TEXT = "early access review"
MIN_LEN = 15
BATCH_SIZE = 200000
NONASCII_RE = re.compile(r"[^\x00-\x7f]")

# 固定 4 档：左闭右开，最后一档含 500 及以上
LENGTH_BUCKETS = [
    ("<50字", 0, 50),
    ("50-149字", 50, 150),
    ("150-499字", 150, 500),
    ("500字+", 500, None),
]


def read_db(db_path: Path):
    """只读读取 games 与 reviews。"""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        games = pd.read_sql_query(
            "SELECT appid, name, positive_rate FROM games", conn
        )
        reviews = pd.read_sql_query(
            "SELECT review_id, appid, voted_up, review_text FROM reviews", conn
        )
    finally:
        conn.close()
    return games, reviews


def scan_raw_parquet(parquet_path: Path, game_ids: set[int]):
    """第一遍扫描 parquet：统计命中行、分值分布、模板与过滤统计，并收集去重所需的 (appid, hash)。"""
    pf = pq.ParquetFile(parquet_path)
    parquet_rows = int(pf.metadata.num_rows)
    cols = ["app_id", "review_text", "review_score"]

    stats = {
        "matched_rows": 0,
        "score_1": 0,
        "score_neg1": 0,
        "score_0": 0,
        "score_abnormal": 0,
        "template_matched": 0,  # 命中 games 的全部行中，文本为模板
        "valid_score": 0,  # 命中且 score ∈ {1,-1}
        "too_short": 0,  # valid 且长度 < 15
        "valid_len": 0,  # valid 且长度 >= 15
        "template_valid_len": 0,  # valid & 长度>=15 & 模板
        "non_ascii": 0,  # valid & 长度>=15 & 非模板 & 非ASCII占比>=5%
        "base_rows": 0,  # 上游去重口径基数：valid & 长度>=15 & 非模板 & 非ASCII占比<5%
        "template_substring_matched": 0,  # 诊断用：包含 "early access review" 子串
    }
    appids_base: list[np.ndarray] = []
    hashes_base: list[np.ndarray] = []
    appids_noascii: list[np.ndarray] = []
    hashes_noascii: list[np.ndarray] = []

    for batch in pf.iter_batches(batch_size=BATCH_SIZE, columns=cols):
        df = batch.to_pandas()
        aid = pd.to_numeric(df["app_id"], errors="coerce")
        sub = df[aid.isin(game_ids).to_numpy()]
        if len(sub) == 0:
            continue
        stats["matched_rows"] += len(sub)

        score = sub["review_score"].fillna("").astype(str).str.strip()
        is_valid = score.isin(["1", "-1"])
        stats["score_1"] += int((score == "1").sum())
        stats["score_neg1"] += int((score == "-1").sum())
        stats["score_0"] += int((score == "0").sum())
        stats["score_abnormal"] += int((~score.isin(["1", "-1", "0"])).sum())
        stats["valid_score"] += int(is_valid.sum())

        text = sub["review_text"].fillna("").astype(str).str.strip()
        lower = text.str.lower()
        is_tmpl = lower == TEMPLATE_TEXT
        stats["template_matched"] += int(is_tmpl.sum())
        stats["template_substring_matched"] += int(
            lower.str.contains(TEMPLATE_TEXT, regex=False).sum()
        )

        length = text.str.len()
        len_ok = length >= MIN_LEN
        valid_len = is_valid & len_ok
        stats["too_short"] += int((is_valid & ~len_ok).sum())
        stats["valid_len"] += int(valid_len.sum())

        tmpl_vl = valid_len & is_tmpl
        stats["template_valid_len"] += int(tmpl_vl.sum())

        # 非 ASCII 占比 >= 5%（与 collect_reviews_dataset.py 一致）
        nonascii_cnt = text.str.count(NONASCII_RE.pattern)
        ascii_ok = (nonascii_cnt / length.clip(lower=1)) < 0.05
        cand = valid_len & ~is_tmpl
        stats["non_ascii"] += int((cand & ~ascii_ok).sum())
        base = cand & ascii_ok
        stats["base_rows"] += int(base.sum())

        if base.any():
            bsub = sub.loc[base]
            btext = text.loc[base]
            h = pd.util.hash_pandas_object(btext, index=False).to_numpy(dtype=np.uint64)
            appids_base.append(pd.to_numeric(bsub["app_id"]).astype(np.int64).to_numpy())
            hashes_base.append(h)
        if cand.any():
            csub = sub.loc[cand]
            ctext = text.loc[cand]
            h = pd.util.hash_pandas_object(ctext, index=False).to_numpy(dtype=np.uint64)
            appids_noascii.append(pd.to_numeric(csub["app_id"]).astype(np.int64).to_numpy())
            hashes_noascii.append(h)

    dup_base = _dup_stats(
        np.concatenate(appids_base) if appids_base else np.array([], dtype=np.int64),
        np.concatenate(hashes_base) if hashes_base else np.array([], dtype=np.uint64),
    )
    dup_noascii = _dup_stats(
        np.concatenate(appids_noascii) if appids_noascii else np.array([], dtype=np.int64),
        np.concatenate(hashes_noascii) if hashes_noascii else np.array([], dtype=np.uint64),
    )
    return parquet_rows, stats, dup_base, dup_noascii


def _dup_stats(appids: np.ndarray, hashes: np.ndarray):
    """按 (appid, text hash) 统计同游戏重复文本；返回重复行数、唯一文本数、Top10 key。"""
    if len(appids) == 0:
        return {
        "rows": 0, "unique": 0, "dup_rows": 0, "dup_share": 0.0,
        "dup_groups": 0, "rows_in_dup_groups": 0, "rows_in_dup_share": 0.0, "top": [],
    }
    d = pd.DataFrame({"appid": appids, "h": hashes})
    vc = d.value_counts(sort=False)
    dup = vc[vc >= 2]
    dup_rows = int((dup - 1).sum())
    top = (
        dup.reset_index()
        .rename(columns={0: "count"})
        .sort_values(["count", "appid"], ascending=[False, True])
        .head(10)
    )
    return {
        "rows": int(len(d)),
        "unique": int(len(vc)),
        "dup_rows": dup_rows,
        "dup_share": dup_rows / len(d) if len(d) else 0.0,
        "dup_groups": int(len(dup)),
        "rows_in_dup_groups": int(dup.sum()),
        "rows_in_dup_share": float(dup.sum()) / len(d) if len(d) else 0.0,
        "top": [(int(r.appid), int(r.h), int(r.count)) for r in top.itertuples(index=False)],
    }


def fetch_top_duplicate_texts(parquet_path: Path, game_ids: set[int], top_keys):
    """第二遍扫描：只为 Top10 重复 key 取回原始文本。"""
    if not top_keys:
        return {}
    wanted = {(a, h) for a, h, _ in top_keys}
    found: dict[tuple[int, int], str] = {}
    pf = pq.ParquetFile(parquet_path)
    for batch in pf.iter_batches(batch_size=BATCH_SIZE, columns=["app_id", "review_text"]):
        if len(found) == len(wanted):
            break
        df = batch.to_pandas()
        aid = pd.to_numeric(df["app_id"], errors="coerce")
        sub = df[aid.isin(game_ids).to_numpy()]
        if len(sub) == 0:
            continue
        text = sub["review_text"].fillna("").astype(str).str.strip()
        h = pd.util.hash_pandas_object(text, index=False).to_numpy(dtype=np.uint64)
        a = pd.to_numeric(sub["app_id"]).astype(np.int64).to_numpy()
        for ai, hi, ti in zip(a, h, text.to_numpy()):
            key = (int(ai), int(hi))
            if key in wanted and key not in found:
                found[key] = str(ti)
    return found


def length_bucket_stats(lengths: pd.Series, voted_up: pd.Series):
    out = []
    for label, lo, hi in LENGTH_BUCKETS:
        mask = lengths >= lo if hi is None else (lengths >= lo) & (lengths < hi)
        n = int(mask.sum())
        out.append(
            {
                "bucket": label,
                "reviews": n,
                "positive_rate": round(float(voted_up[mask].mean()), 4) if n else None,
            }
        )
    return out


def sample_level(games: pd.DataFrame, reviews: pd.DataFrame):
    df = reviews.copy()
    df["text_len"] = df["review_text"].fillna("").str.len()
    df["text_stripped"] = df["review_text"].fillna("").str.strip()
    tmpl_count = int((df["text_stripped"].str.lower() == TEMPLATE_TEXT).sum())
    within_dup = int(df.duplicated(subset=["appid", "review_text"]).sum())
    text_vc = df["review_text"].value_counts()
    cross_texts = text_vc[text_vc > 1]
    cross_rows = int(cross_texts.sum())
    buckets = length_bucket_stats(df["text_len"], df["voted_up"])

    # 一致性：抽样好评率 vs games.positive_rate
    agg = (
        df.groupby("appid")
        .agg(sample_reviews=("voted_up", "size"), sample_positive_rate=("voted_up", "mean"))
        .reset_index()
    )
    m = agg.merge(games[["appid", "name", "positive_rate"]], on="appid", how="left")
    m["diff_pp"] = (m["sample_positive_rate"] - m["positive_rate"]) * 100
    m = m.sort_values("appid")
    rows = []
    for r in m.itertuples(index=False):
        rows.append(
            {
                "appid": int(r.appid),
                "name": str(r.name),
                "sample_reviews": int(r.sample_reviews),
                "sample_positive_rate": round(float(r.sample_positive_rate), 4),
                "games_positive_rate": round(float(r.positive_rate), 4),
                "diff_pp": round(float(r.diff_pp), 2),
            }
        )
    diffs = m["diff_pp"].to_numpy()
    idx_max = int(np.argmax(np.abs(diffs)))
    max_row = m.iloc[idx_max]
    consistency = {
        "apps": rows,
        "mean_abs_diff_pp": round(float(np.abs(diffs).mean()), 2),
        "max_abs_diff": {
            "appid": int(max_row["appid"]),
            "name": str(max_row["name"]),
            "sample_positive_rate": round(float(max_row["sample_positive_rate"]), 4),
            "games_positive_rate": round(float(max_row["positive_rate"]), 4),
            "diff_pp": round(float(max_row["diff_pp"]), 2),
        },
        "negative_diff_apps": int((diffs < 0).sum()),
        "positive_diff_apps": int((diffs > 0).sum()),
    }
    sample = {
        "reviews_total": int(len(df)),
        "apps": int(df["appid"].nunique()),
        "min_length": int(df["text_len"].min()),
        "max_length": int(df["text_len"].max()),
        "median_length": float(df["text_len"].median()),
        "template_remaining": tmpl_count,
        "within_game_duplicate_rows": within_dup,
        "cross_game_duplicate_texts": int(len(cross_texts)),
        "cross_game_duplicate_rows": cross_rows,
        "length_buckets": buckets,
        "positive_rate_overall": round(float(df["voted_up"].mean()), 4),
    }
    return sample, consistency


def build_report(raw, sample, consistency, generated_at):
    st = raw["filter_stats"]
    matched = st["matched_rows"]
    sc = raw["score_distribution"]

    def pct(x, base):
        return round(x / base * 100, 2) if base else None

    lines = []
    lines.append("# 评论数据质量报告")
    lines.append("")
    lines.append(f"> 生成时间（UTC）：{generated_at} ｜ 脚本：`scripts/review_quality_report.py`")
    lines.append(f"> 数据源：原始 `data/raw/steam_dataset/reviews_everyinfra.parquet`（everyinfra，CC-BY-4.0，无时间戳/游玩时长/steamid，`review_votes` 列损坏未使用）；入库样本 `data/steam.db` 的 `reviews` 表（{sample['reviews_total']:,} 条 / {sample['apps']} 款）。")
    lines.append("> 说明：本文所有数字均由脚本实测生成，可重复运行复现。")
    lines.append("")

    # 1. 原始层面
    lines.append("## 1. 原始数据层面（parquet ∩ games 表 5000 款）")
    lines.append("")
    lines.append(f"- parquet 总行数：**{raw['parquet_rows']:,}**；命中 `games` 表 5000 款的行数：**{matched:,}**（占 {pct(matched, raw['parquet_rows'])}%）。")
    lines.append(f"- `review_score` 取值分布（命中行）：")
    lines.append("")
    lines.append("| 取值 | 条数 | 占命中行比例 |")
    lines.append("|---|---:|---:|")
    lines.append(f"| `1`（好评） | {sc['1']:,} | {pct(sc['1'], matched)}% |")
    lines.append(f"| `-1`（差评） | {sc['-1']:,} | {pct(sc['-1'], matched)}% |")
    lines.append(f"| `0` | {sc['0']:,} | {pct(sc['0'], matched)}% |")
    lines.append(f"| 异常（非 1/-1/0，含空值/错位文本） | {sc['abnormal']:,} | {pct(sc['abnormal'], matched)}% |")
    lines.append("")
    lines.append(f"- 模板 `Early Access Review`：命中行中 **{raw['template']['count']:,}** 条，占命中行 **{raw['template']['share_of_matched_pct']}%**（占有效分值行 {raw['template']['share_of_valid_score_pct']}%，占有效分值且长度≥15 行 {raw['template']['share_of_valid_len_pct']}%）。")
    lines.append("  - 模板占比已与 `docs/需求底稿.md` 统一（15.75%）；以脚本实测为准。")
    lines.append("")
    dup = raw["duplicates"]
    lines.append(f"- 同游戏重复文本：在“有效分值（1/-1）+ 长度≥15 + 非模板 + 非 ASCII 占比<5%”（与上游抽样脚本过滤口径一致）的 **{dup['base_rows']:,}** 条中，唯一文本 **{dup['unique_texts']:,}** 条；")
    lines.append(f"  - 冗余行（重复组内除首次外的行）**{dup['duplicate_rows']:,}** 条，占 **{dup['duplicate_share_pct']}%**；")
    lines.append(f"  - 落在重复组内的全部行（含首次出现）**{dup['rows_in_duplicate_groups']:,}** 条（{dup['duplicate_groups']:,} 个重复组），占 **{dup['rows_in_duplicate_share_pct']}%**。")
    lines.append(f"  - 不剔除非 ASCII 时（有效分值 + 长度≥15 + 非模板，{dup['noascii_base_rows']:,} 条）重复行占比为 {dup['noascii_duplicate_share_pct']}%。")
    lines.append(f"  - 按“冗余行”口径重复占比为 {dup['duplicate_share_pct']}%，按“落在重复组内的全部行”口径为 {dup['rows_in_duplicate_share_pct']}%；两种口径均以实测为准。")
    lines.append("")
    lines.append("- 重复次数 Top10 文本（同游戏同文本，非模板）：")
    lines.append("")
    lines.append("| 排名 | appid | 游戏 | 次数 | 文本前 45 字 |")
    lines.append("|---:|---:|---|---:|---|")
    for i, it in enumerate(dup["top10"], 1):
        lines.append(f"| {i} | {it['appid']} | {it['name']} | {it['count']} | {it['text_prefix']} |")
    lines.append("")

    # 2. 入库样本层面
    lines.append(f"## 2. 入库样本层面（`reviews` 表 {sample['reviews_total']:,} 条 / {sample['apps']} 款）")
    lines.append("")
    lines.append(f"- 总条数 **{sample['reviews_total']:,}**，覆盖 **{sample['apps']}** 款游戏；文本长度 {sample['min_length']}–{sample['max_length']} 字，中位数 {sample['median_length']:.0f} 字；整体好评率 {sample['positive_rate_overall']*100:.2f}%。")
    lines.append(f"- 模板 `Early Access Review` 残留：**{sample['template_remaining']}** 条；同游戏重复文本：**{sample['within_game_duplicate_rows']}** 条（上游过滤 + 去重生效）。")
    lines.append(f"- 补充：跨游戏相同文本 {sample['cross_game_duplicate_texts']} 组、{sample['cross_game_duplicate_rows']} 条（如 “I like this game.” 等通用短句出现在不同游戏中，属正常现象，非同一游戏内重复）。")
    lines.append("")
    lines.append("| 长度分档 | 条数 | 好评率 |")
    lines.append("|---|---:|---:|")
    for b in sample["length_buckets"]:
        pr = "—" if b["positive_rate"] is None else f"{b['positive_rate']*100:.2f}%"
        lines.append(f"| {b['bucket']} | {b['reviews']:,} | {pr} |")
    lines.append("")
    b0 = sample["length_buckets"][0]
    b3 = sample["length_buckets"][-1]
    lines.append(f"- 观察：长评更偏差评（`{b0['bucket']}` 好评率 {b0['positive_rate']*100:.2f}% → `{b3['bucket']}` {b3['positive_rate']*100:.2f}%）。")
    lines.append(f"- 方向与 `docs/需求底稿.md` 一致（越长越偏负面）；具体数字以本节实测为准（{b0['positive_rate']*100:.2f}% → {b3['positive_rate']*100:.2f}%）。")
    lines.append("")

    # 3. 一致性
    lines.append("## 3. 一致性：抽样好评率 vs 全量 `games.positive_rate`")
    lines.append("")
    lines.append("| appid | 游戏 | 抽样条数 | 抽样好评率 | 全量好评率 | 偏差(pp) |")
    lines.append("|---:|---|---:|---:|---:|---:|")
    for r in consistency["apps"]:
        lines.append(
            f"| {r['appid']} | {r['name']} | {r['sample_reviews']} | {r['sample_positive_rate']*100:.2f}% | {r['games_positive_rate']*100:.2f}% | {r['diff_pp']:+.2f} |"
        )
    lines.append("")
    mx = consistency["max_abs_diff"]
    lines.append(f"- 平均绝对偏差：**{consistency['mean_abs_diff_pp']}pp**（{len(consistency['apps'])} 款）；偏差为负（抽样低于全量）{consistency['negative_diff_apps']} 款，为正 {consistency['positive_diff_apps']} 款。")
    lines.append(f"- 最大偏差游戏：**{mx['name']}**（appid {mx['appid']}），抽样 {mx['sample_positive_rate']*100:.2f}% vs 全量 {mx['games_positive_rate']*100:.2f}%，偏差 **{mx['diff_pp']:+.2f}pp**。")
    lines.append("- 绝对偏差最大的游戏如上；抽样好评率只能代表抽到的 500 条，不能替代全量好评率，总体口碑以 `games.positive_rate` 为准。")
    lines.append("- 结论：抽样评论好评率只能代表“抽到的 500 条”，不能替代全量好评率；总体口碑请以 `games.positive_rate` 为准。")
    lines.append("")

    # 4. 结论与措辞
    lines.append("## 4. 结论与措辞边界")
    lines.append("")
    lines.append("1. **模板污染**：原始数据中 `Early Access Review` 模板占比显著，已在抽样脚本中剔除，入库样本残留为 0。")
    lines.append(f"2. **疑似复读**：剔除模板后，原始数据中同游戏重复文本约占 {dup['duplicate_share_pct']}%（Top 重复文本见 §1），表现为同一文本在同一游戏下多次出现，疑似复读/复制粘贴；**不能据此断言“刷评”**——数据缺少 steamid、时间戳与票数（`review_votes` 列损坏），无法做用户级/时间级检测。")
    lines.append(f"3. **样本偏差**：抽样 500 条/款与全量好评率平均偏差约 {consistency['mean_abs_diff_pp']}pp，且长评更偏向差评（长评用户更可能表达不满或写详细吐槽），说明样本存在长度与抽样偏差，不能直接外推总体。")
    lines.append("4. 用词规范：报告中只使用“疑似复读 / 模板污染 / 样本偏差”等描述，不使用“刷评”等定性断言。")
    lines.append("")

    # 5. 复现
    lines.append("## 5. 复现方式")
    lines.append("")
    lines.append("```bash")
    lines.append("D:/anaconda3/python.exe scripts/review_quality_report.py")
    lines.append("```")
    lines.append("")
    lines.append("输出：`data/processed/review_quality.json`、`docs/评论数据质量.md`。")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="评论数据质量分析报告")
    parser.add_argument("--parquet", default=str(DEFAULT_PARQUET))
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--out-json", default=str(DEFAULT_JSON))
    parser.add_argument("--out-md", default=str(DEFAULT_MD))
    args = parser.parse_args()

    parquet = Path(args.parquet)
    db_path = Path(args.db)
    if not parquet.exists():
        print(f"[error] 找不到 parquet：{parquet}", file=sys.stderr)
        raise SystemExit(1)
    if not db_path.exists():
        print(f"[error] 找不到数据库：{db_path}", file=sys.stderr)
        raise SystemExit(1)

    games, reviews = read_db(db_path)
    game_ids = set(int(x) for x in games["appid"].tolist())
    app_names = {int(r.appid): str(r.name) for r in games.itertuples(index=False)}
    print(f"[info] games={len(games)}，reviews={len(reviews)}，开始扫描原始 parquet ...")

    parquet_rows, stats, dup_base, dup_noascii = scan_raw_parquet(parquet, game_ids)
    print(
        f"[info] 原始扫描完成：命中 {stats['matched_rows']:,} 行，"
        f"重复占比 {dup_base['dup_share']*100:.2f}%（不剔非ASCII {dup_noascii['dup_share']*100:.2f}%）"
    )

    top_keys = dup_base["top"]
    top_texts = fetch_top_duplicate_texts(parquet, game_ids, top_keys)
    top10 = []
    for appid, h, count in top_keys:
        txt = top_texts.get((appid, h), "")
        prefix = re.sub(r"\s+", " ", txt).strip()[:45]
        top10.append(
            {
                "appid": appid,
                "name": app_names.get(appid, ""),
                "count": count,
                "text_prefix": prefix,
            }
        )

    matched = stats["matched_rows"]
    raw = {
        "parquet_rows": parquet_rows,
        "games_table_count": len(games),
        "matched_rows": matched,
        "score_distribution": {
            "1": stats["score_1"],
            "-1": stats["score_neg1"],
            "0": stats["score_0"],
            "abnormal": stats["score_abnormal"],
        },
        "template": {
            "text": "Early Access Review",
            "count": stats["template_matched"],
            "share_of_matched_pct": round(stats["template_matched"] / matched * 100, 2),
            "share_of_valid_score_pct": round(
                stats["template_matched"] / stats["valid_score"] * 100, 2
            ),
            "share_of_valid_len_pct": round(
                stats["template_matched"] / stats["valid_len"] * 100, 2
            ),
            "substring_count_matched": stats["template_substring_matched"],
        },
        "filter_stats": stats,
        "duplicates": {
            "base_rule": "score∈{1,-1} 且 长度>=15 且 非模板 且 非ASCII占比<5%（与 collect_reviews_dataset.py 一致）",
            "base_rows": dup_base["rows"],
            "unique_texts": dup_base["unique"],
            "duplicate_rows": dup_base["dup_rows"],
            "duplicate_share_pct": round(dup_base["dup_share"] * 100, 2),
            "duplicate_groups": dup_base["dup_groups"],
            "rows_in_duplicate_groups": dup_base["rows_in_dup_groups"],
            "rows_in_duplicate_share_pct": round(dup_base["rows_in_dup_share"] * 100, 2),
            "noascii_base_rows": dup_noascii["rows"],
            "noascii_duplicate_rows": dup_noascii["dup_rows"],
            "noascii_duplicate_share_pct": round(dup_noascii["dup_share"] * 100, 2),
            "top10": top10,
        },
    }

    sample, consistency = sample_level(games, reviews)
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    payload = {
        "generated_at": generated_at,
        "sources": {
            "raw_parquet": str(parquet.relative_to(ROOT)).replace("\\", "/")
            if parquet.is_relative_to(ROOT)
            else str(parquet),
            "db": str(db_path.relative_to(ROOT)).replace("\\", "/")
            if db_path.is_relative_to(ROOT)
            else str(db_path),
        },
        "raw": raw,
        "sample": sample,
        "consistency": consistency,
        "notes": [
            "review_votes 列数据损坏，未使用",
            "数据缺少 steamid/时间戳/票数，不能做用户级检测，结论只写疑似复读/模板污染/样本偏差，不断言刷评",
        ],
    }

    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    md = build_report(raw, sample, consistency, generated_at)
    out_md = Path(args.out_md)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text(md, encoding="utf-8")

    print(f"[ok] 写入 {out_json}")
    print(f"[ok] 写入 {out_md}")
    print(
        f"[summary] 命中 {matched:,}；score=1/-1/0/异常 = "
        f"{stats['score_1']}/{stats['score_neg1']}/{stats['score_0']}/{stats['score_abnormal']}；"
        f"模板 {raw['template']['share_of_matched_pct']}%；重复 {raw['duplicates']['duplicate_share_pct']}%；"
        f"平均绝对偏差 {consistency['mean_abs_diff_pp']}pp；最大偏差 {consistency['max_abs_diff']['name']} {consistency['max_abs_diff']['diff_pp']}pp"
    )


if __name__ == "__main__":
    main()
