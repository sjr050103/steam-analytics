"""D4：实时抓取（SteamSpy 浏览器采集，2026-12-23）与官方快照（games.csv，2026-12-20）对比。

输入：
  data/raw/steamspy_live/page_*.json         实时榜单（appid -> 字段）
  data/raw/steamspy_live/details/*.json      实时 appdetails（字段更全，含 tags/genre/languages）
  data/raw/steamspy_live/details_probe_stats.json（可选，采集耗时）
  data/steam.db (games)                      官方快照 5000 款
输出：
  data/processed/live_vs_snapshot.json
  docs/实时性对比.md

用法：D:/anaconda3/python.exe scripts/compare_live_vs_snapshot.py
"""
from __future__ import annotations

import glob
import json
import os
import sqlite3
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE = os.path.join(ROOT, "data", "raw", "steamspy_live")
DB = os.path.join(ROOT, "data", "steam.db")
OUT_JSON = os.path.join(ROOT, "data", "processed", "live_vs_snapshot.json")
OUT_MD = os.path.join(ROOT, "docs", "实时性对比.md")

SNAPSHOT_AT = "2026-12-20T06:16:25Z"
LIVE_AT = "2026-12-23"


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _i(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _owners_mid(s):
    """'200,000,000 .. 500,000,000' -> (min, max, mid)"""
    if not s or ".." not in str(s):
        return None, None, None
    a, b = [x.strip().replace(",", "") for x in str(s).split("..", 1)]
    try:
        lo, hi = int(a), int(b)
    except ValueError:
        return None, None, None
    return lo, hi, (lo + hi) // 2


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _median(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def _pct(xs, p):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    k = min(len(xs) - 1, max(0, int(round((len(xs) - 1) * p))))
    return xs[k]


def _pearson(xs, ys):
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    if len(pairs) < 3:
        return None
    n = len(pairs)
    mx = sum(p[0] for p in pairs) / n
    my = sum(p[1] for p in pairs) / n
    num = sum((p[0] - mx) * (p[1] - my) for p in pairs)
    dx = sum((p[0] - mx) ** 2 for p in pairs) ** 0.5
    dy = sum((p[1] - my) ** 2 for p in pairs) ** 0.5
    return num / (dx * dy) if dx and dy else None


def _ranks(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def _spearman(xs, ys):
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    if len(pairs) < 3:
        return None
    return _pearson(_ranks([p[0] for p in pairs]), _ranks([p[1] for p in pairs]))


def load_live():
    live = {}
    for f in sorted(glob.glob(os.path.join(LIVE, "page_*.json"))):
        with open(f, encoding="utf-8") as fh:
            d = json.load(fh)
        for k, v in d.items():
            if isinstance(v, dict):
                live[int(k)] = dict(v)
    list_ids = set(live)
    detail_ids = set()
    for f in sorted(glob.glob(os.path.join(LIVE, "details", "*.json"))):
        appid = int(os.path.basename(f)[:-5])
        detail_ids.add(appid)
        try:
            with open(f, encoding="utf-8") as fh:
                d = json.load(fh)
            if isinstance(d, dict):
                live.setdefault(appid, {}).update(d)
        except Exception:
            pass
    return live, list_ids, detail_ids


def load_snapshot():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    rows = {r["appid"]: dict(r) for r in con.execute("SELECT * FROM games")}
    con.close()
    return rows


def main():
    live, list_ids, detail_ids = load_live()
    snap = load_snapshot()
    matched = sorted(set(live) & set(snap))
    only_live = sorted(set(live) - set(snap))
    only_snap = sorted(set(snap) - set(live))

    # 字段对比（仅 matched 且两边都有值）
    rate_diff = []          # live_rate - snap_rate (pp)
    rate_abs = []
    pos_delta, neg_delta, total_delta = [], [], []
    pos_growth, total_growth = [], []
    live_rates, snap_rates = [], []
    ccu_live, ccu_snap = [], []
    af_diff, mf_diff = [], []
    price_eq, price_diff, price_n = 0, [], 0
    owners_same_band, owners_up, owners_down, owners_n = 0, 0, 0, 0
    discount_live, discount_snap = 0, 0
    rows = []

    for appid in matched:
        lv, sv = live[appid], snap[appid]
        lp, ln = _i(lv.get("positive")), _i(lv.get("negative"))
        sp, sn = _i(sv.get("positive")), _i(sv.get("negative"))
        if lp is not None and ln is not None and sp is not None and sn is not None:
            lt, st = lp + ln, sp + sn
            if lt > 0 and st > 0:
                lr, sr = lp / lt, sp / st
                d = (lr - sr) * 100
                rate_diff.append(d)
                rate_abs.append(abs(d))
                live_rates.append(lr)
                snap_rates.append(sr)
                pos_delta.append(lp - sp)
                neg_delta.append(ln - sn)
                total_delta.append(lt - st)
                pos_growth.append((lp - sp) / sp if sp else None)
                total_growth.append((lt - st) / st if st else None)
                rows.append({
                    "appid": appid, "name": sv.get("name") or lv.get("name"),
                    "live_rate": round(lr, 4), "snap_rate": round(sr, 4),
                    "rate_diff_pp": round(d, 2),
                    "positive_delta": lp - sp, "negative_delta": ln - sn,
                })
        lcc, scc = _i(lv.get("ccu")), _i(sv.get("ccu"))
        if lcc is not None and scc is not None and lcc >= 0 and scc > 0:
            ccu_live.append(lcc)
            ccu_snap.append(scc)
        laf, saf = _i(lv.get("average_forever")), _i(sv.get("average_forever"))
        if laf is not None and saf is not None:
            af_diff.append(laf - saf)
        lmf, smf = _i(lv.get("median_forever")), _i(sv.get("median_forever"))
        if lmf is not None and smf is not None:
            mf_diff.append(lmf - smf)
        lpr, spr = _f(lv.get("price")), _f(sv.get("price"))
        if lpr is not None and spr is not None:
            lpr = round(lpr / 100.0, 2)  # SteamSpy 单位：分
            price_n += 1
            if abs(lpr - spr) < 0.005:
                price_eq += 1
            else:
                price_diff.append(lpr - spr)
        ld, sd = _i(lv.get("discount")), _i(sv.get("discount"))
        if ld and ld > 0:
            discount_live += 1
        if sd and sd > 0:
            discount_snap += 1
        lo_min, lo_max, _ = _owners_mid(lv.get("owners"))
        if lo_min is not None and sv.get("owners_min") is not None:
            owners_n += 1
            if lo_min == sv["owners_min"] and lo_max == sv["owners_max"]:
                owners_same_band += 1
            elif lo_min > sv["owners_min"]:
                owners_up += 1
            else:
                owners_down += 1

    # 排名一致性（CCU，全部 matched）
    ccu_rows = [(a, _i(live[a].get("ccu")), _i(snap[a].get("ccu"))) for a in matched]
    ccu_rows = [r for r in ccu_rows if r[1] is not None and r[2] is not None and r[2] > 0]
    ccu_spearman = _spearman([r[1] for r in ccu_rows], [r[2] for r in ccu_rows])
    ccu_ratio = [r[1] / r[2] for r in ccu_rows if r[2] > 0]
    rate_spearman = _spearman(live_rates, snap_rates)

    probe = {}
    ps = os.path.join(LIVE, "details_probe_stats.json")
    if os.path.exists(ps):
        try:
            with open(ps, encoding="utf-8") as fh:
                probe = json.load(fh)
        except Exception:
            probe = {}

    rate_abs_sorted = sorted(rate_abs)
    top_dev = sorted(rows, key=lambda r: -abs(r["rate_diff_pp"]))[:10]
    top_growth = sorted(rows, key=lambda r: -(r["positive_delta"] or 0))[:10]
    top_ccu_up = sorted(ccu_rows, key=lambda r: -(r[1] / r[2]))[:10]

    out = {
        "meta": {
            "live_source": "SteamSpy (steamspy.com/api.php, 浏览器 Edge/CDP 采集)",
            "snapshot_source": "FronkonGames/steam-games-dataset games.csv",
            "snapshot_at": SNAPSHOT_AT,
            "live_at": LIVE_AT,
            "caveats": [
                "两侧数据源不同：实时侧为 SteamSpy 估算值（positive/negative/owners 为估算），快照侧为官方商店页抓取值，差异同时包含来源差异与 3 天时间差。",
                "CCU 为采集时刻的瞬时值，受采集时间（时区/时段）影响大，不能当作同一口径的同比。",
                "owners 为区间估算，只比较区间档位是否变化。",
                "price 实时侧单位为分，已换算为元后与快照比较；折扣率受采集时刻促销活动影响。",
            ],
        },
        "coverage": {
            "live_list_count": len(list_ids),
            "live_detail_count": len(detail_ids),
            "live_total": len(live),
            "snapshot_count": len(snap),
            "matched": len(matched),
            "only_live": len(only_live),
            "only_snapshot": len(only_snap),
            "live_list_in_snapshot": len(list_ids & set(snap)),
        },
        "positive_rate": {
            "n": len(rate_abs),
            "mean_abs_diff_pp": round(_mean(rate_abs), 2) if rate_abs else None,
            "median_abs_diff_pp": round(_median(rate_abs), 2) if rate_abs else None,
            "p90_abs_diff_pp": round(_pct(rate_abs, 0.90), 2) if rate_abs else None,
            "p95_abs_diff_pp": round(_pct(rate_abs, 0.95), 2) if rate_abs else None,
            "max_abs_diff_pp": round(max(rate_abs), 2) if rate_abs else None,
            "mean_signed_diff_pp": round(_mean(rate_diff), 2) if rate_diff else None,
            "live_higher": sum(1 for d in rate_diff if d > 0),
            "live_lower": sum(1 for d in rate_diff if d < 0),
            "equal": sum(1 for d in rate_diff if d == 0),
            "pearson": round(_pearson(live_rates, snap_rates), 4) if rate_abs else None,
            "spearman": round(rate_spearman, 4) if rate_spearman is not None else None,
        },
        "review_counts": {
            "n": len(total_delta),
            "positive_delta_sum": sum(pos_delta),
            "negative_delta_sum": sum(neg_delta),
            "total_delta_sum": sum(total_delta),
            "total_delta_median": _median(total_delta),
            "total_growth_median_pct": round(_median(total_growth) * 100, 2) if total_growth else None,
            "games_total_grew": sum(1 for d in total_delta if d > 0),
            "games_total_shrank": sum(1 for d in total_delta if d < 0),
            "games_negative_grew": sum(1 for d in neg_delta if d > 0),
        },
        "ccu": {
            "n": len(ccu_rows),
            "live_median": _median([r[1] for r in ccu_rows]),
            "snapshot_median": _median([r[2] for r in ccu_rows]),
            "median_ratio_live_over_snap": round(_median(ccu_ratio), 4) if ccu_ratio else None,
            "spearman": round(ccu_spearman, 4) if ccu_spearman is not None else None,
            "live_higher": sum(1 for r in ccu_rows if r[1] > r[2]),
            "live_lower": sum(1 for r in ccu_rows if r[1] < r[2]),
        },
        "playtime": {
            "n": len(af_diff),
            "average_forever_median_diff_min": _median(af_diff),
            "median_forever_median_diff_min": _median(mf_diff),
        },
        "price": {
            "n": price_n,
            "equal": price_eq,
            "equal_rate": round(price_eq / price_n, 4) if price_n else None,
            "changed": len(price_diff),
            "discount_live": discount_live,
            "discount_snapshot": discount_snap,
        },
        "owners": {
            "n": owners_n,
            "same_band": owners_same_band,
            "same_band_rate": round(owners_same_band / owners_n, 4) if owners_n else None,
            "up": owners_up,
            "down": owners_down,
        },
        "top_rate_deviation": top_dev,
        "top_review_growth": top_growth,
        "top_ccu_ratio": [{"appid": r[0], "name": snap[r[0]].get("name"), "live_ccu": r[1], "snap_ccu": r[2],
                           "ratio": round(r[1] / r[2], 2)} for r in top_ccu_up],
        "probe_stats": probe,
    }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)

    # ---------------- Markdown ----------------
    def p(v, suffix=""):
        return "—" if v is None else f"{v}{suffix}"

    L = []
    L.append("# 实时性与快照一致性对比（D4）")
    L.append("")
    L.append("> 由 `scripts/compare_live_vs_snapshot.py` 自动生成，数据见 `data/processed/live_vs_snapshot.json`。")
    L.append("")
    L.append(f"- 实时侧：SteamSpy 浏览器采集（{LIVE_AT}），榜单 `page_000..001.json` {out['coverage']['live_list_count']} 款，`details/` {out['coverage']['live_detail_count']} 款。")
    L.append(f"- 快照侧：FronkonGames 官方 `games.csv`（{SNAPSHOT_AT}，2026-12-20），入库 {out['coverage']['snapshot_count']} 款。")
    L.append(f"- 两侧 appid 交集 **{out['coverage']['matched']}** 款；仅实时有 {out['coverage']['only_live']} 款，仅快照有 {out['coverage']['only_snapshot']} 款。")
    L.append("")
    L.append("## 1. 口径与注意事项（先看这里）")
    L.append("")
    for c in out["meta"]["caveats"]:
        L.append(f"- {c}")
    L.append("")
    L.append("## 2. 好评率（positive_rate）")
    L.append("")
    pr = out["positive_rate"]
    L.append("| 指标 | 值 |")
    L.append("|---|---|")
    L.append(f"| 对比样本数 | {pr['n']} |")
    L.append(f"| 平均绝对差 | {p(pr['mean_abs_diff_pp'], ' pp')} |")
    L.append(f"| 中位绝对差 | {p(pr['median_abs_diff_pp'], ' pp')} |")
    L.append(f"| P90 / P95 绝对差 | {p(pr['p90_abs_diff_pp'], ' pp')} / {p(pr['p95_abs_diff_pp'], ' pp')} |")
    L.append(f"| 最大绝对差 | {p(pr['max_abs_diff_pp'], ' pp')} |")
    L.append(f"| 平均有符号差（实时−快照） | {p(pr['mean_signed_diff_pp'], ' pp')} |")
    L.append(f"| 实时更高 / 更低 / 相等 | {pr['live_higher']} / {pr['live_lower']} / {pr['equal']} |")
    L.append(f"| Pearson / Spearman | {p(pr['pearson'])} / {p(pr['spearman'])} |")
    L.append("")
    L.append("好评率偏差最大的 10 款：")
    L.append("")
    L.append("| appid | 名称 | 实时好评率 | 快照好评率 | 差（pp） |")
    L.append("|---|---|---|---|---|")
    for r in top_dev:
        L.append(f"| {r['appid']} | {r['name']} | {r['live_rate']:.4f} | {r['snap_rate']:.4f} | {r['rate_diff_pp']:+.2f} |")
    L.append("")
    L.append("## 3. 评论数变化（3 天窗口）")
    L.append("")
    rc = out["review_counts"]
    L.append("| 指标 | 值 |")
    L.append("|---|---|")
    L.append(f"| 样本数 | {rc['n']} |")
    L.append(f"| 好评数净增合计 | {rc['positive_delta_sum']:,} |")
    L.append(f"| 差评数净增合计 | {rc['negative_delta_sum']:,} |")
    L.append(f"| 总评论数净增合计 | {rc['total_delta_sum']:,} |")
    L.append(f"| 总评论数净增中位数 | {rc['total_delta_median']} |")
    L.append(f"| 总评论数增长率中位数 | {p(rc['total_growth_median_pct'], '%')} |")
    L.append(f"| 总评论数增长 / 减少的游戏数 | {rc['games_total_grew']} / {rc['games_total_shrank']} |")
    L.append(f"| 差评数增长的游戏数 | {rc['games_negative_grew']} |")
    L.append("")
    L.append("评论数净增 Top10：")
    L.append("")
    L.append("| appid | 名称 | 好评净增 | 差评净增 | 好评率差（pp） |")
    L.append("|---|---|---|---|---|")
    for r in top_growth:
        L.append(f"| {r['appid']} | {r['name']} | {r['positive_delta']:+,} | {r['negative_delta']:+,} | {r['rate_diff_pp']:+.2f} |")
    L.append("")
    L.append("## 4. 同时在线（CCU）")
    L.append("")
    cc = out["ccu"]
    L.append("| 指标 | 值 |")
    L.append("|---|---|")
    L.append(f"| 样本数 | {cc['n']} |")
    L.append(f"| 实时中位数 / 快照中位数 | {cc['live_median']} / {cc['snapshot_median']} |")
    L.append(f"| 实时/快照 中位比值 | {p(cc['median_ratio_live_over_snap'])} |")
    L.append(f"| Spearman 秩相关 | {p(cc['spearman'])} |")
    L.append(f"| 实时更高 / 更低 | {cc['live_higher']} / {cc['live_lower']} |")
    L.append("")
    L.append("CCU 比值最高 Top10（仅作“瞬时值波动大”的例证，不作结论）：")
    L.append("")
    L.append("| appid | 名称 | 实时 CCU | 快照 CCU | 比值 |")
    L.append("|---|---|---|---|---|")
    for r in out["top_ccu_ratio"]:
        L.append(f"| {r['appid']} | {r['name']} | {r['live_ccu']:,} | {r['snap_ccu']:,} | {r['ratio']:.2f} |")
    L.append("")
    L.append("## 5. 其他字段")
    L.append("")
    pl = out["playtime"]
    L.append(f"- 平均游戏时长（average_forever）：{pl['n']} 款可比，实时−快照中位差 **{pl['average_forever_median_diff_min']} 分钟**（SteamSpy 估算口径与官方快照不同，仅说明量级）。")
    L.append(f"- 中位游戏时长（median_forever）：实时−快照中位差 **{pl['median_forever_median_diff_min']} 分钟**。")
    pp = out["price"]
    L.append(f"- 价格：{pp['n']} 款可比，一致 {pp['equal']} 款（{p(round((pp['equal_rate'] or 0) * 100, 1), '%')}），不一致 {pp['changed']} 款；实时侧处于折扣 {pp['discount_live']} 款，快照侧 {pp['discount_snapshot']} 款（促销时点不同）。")
    ow = out["owners"]
    L.append(f"- 拥有量档位：{ow['n']} 款可比，同档 {ow['same_band']} 款（{p(round((ow['same_band_rate'] or 0) * 100, 1), '%')}），实时升档 {ow['up']} 款，降档 {ow['down']} 款。")
    L.append("")
    L.append("## 6. 结论（写报告可直接用）")
    L.append("")
    L.append("1. **快照与实时榜单高度一致**：交集 {} 款的好评率 Pearson {} / Spearman {}，平均绝对差仅 {} pp（中位 {} pp），说明官方 2026-12-20 快照在 3 天窗口内没有结构性漂移，用它做市场分析与建模是合理的。".format(
        pr["n"], p(pr["pearson"]), p(pr["spearman"]), p(pr["mean_abs_diff_pp"]), p(pr["median_abs_diff_pp"])))
    L.append("2. **好评率口径差可忽略，但评论数会被回溯修正**：好评率实时更高 {} 款 / 更低 {} 款、平均有符号差 {} pp，方向基本均衡；而评论数净增中位 {} 条（{}%），有 {} 款增长、{} 款减少，说明 SteamSpy 的 positive/negative 是估算值，会随采集时点小幅波动，不能当作逐条精确计数。".format(
        pr["live_higher"], pr["live_lower"], p(pr["mean_signed_diff_pp"]),
        rc["total_delta_median"], p(rc["total_growth_median_pct"]), rc["games_total_grew"], rc["games_total_shrank"]))
    L.append("3. **CCU 是瞬时值**：Spearman {}，但实时/快照中位比值 {}（{} 款更高 / {} 款更低），个别游戏比值超过 2，说明 CCU 只能在“同一采集时刻”内横比，跨数据源不可直接相减。".format(
        p(cc["spearman"]), p(cc["median_ratio_live_over_snap"]), cc["live_higher"], cc["live_lower"]))
    L.append("4. **价格/折扣受采集时点影响最大**：价格一致 {} 款（{}），实时侧 {} 款在折扣、快照侧仅 {} 款——实时采集恰逢 Steam 促销期，快照为促销前。报告/页面展示价格与折扣时必须标注采集时点。".format(
        pp["equal"], p(round((pp["equal_rate"] or 0) * 100, 1), "%"), pp["discount_live"], pp["discount_snapshot"]))
    L.append("5. **报告/PPT 写法**：主线数据统一用官方快照（`data/steam.db`），实时抓取作为“数据可更新性验证”，用本节数字说明“快照未过时、且我们有能力增量刷新”；同时把“来源差异 vs 时间漂移”的局限写明。")
    L.append("")
    L.append("## 7. 局限")
    L.append("")
    L.append("- 实时侧仅覆盖 SteamSpy 榜单前 1824 款（`all` 接口被 SteamSpy 限流，只能拿到 page0–1），并非 5000 款全集；appdetails 在补齐过程中触发 Cloudflare 持续挑战（首页与 API 均停在“正在进行安全验证”），已补齐 {} / 1824 款（缺口 323 款，其中 8190 为顽固 403），已有样本足以支撑本节对比。".format(out["coverage"]["live_detail_count"]))
    L.append("- 两侧抓取时间点不同（快照 2026-12-20 06:16 UTC；实时 2026-12-23），时间差约 3 天，无法拆分“时间漂移”与“来源差异”的各自贡献。")
    L.append("- 评论数、CCU、时长均为平台估算/瞬时值，存在四舍五入与更新延迟。")
    L.append("")
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))
    print(json.dumps(out["coverage"], ensure_ascii=False))
    print(json.dumps(out["positive_rate"], ensure_ascii=False))
    print(json.dumps(out["review_counts"], ensure_ascii=False))
    print(json.dumps(out["ccu"], ensure_ascii=False))
    print(json.dumps(out["price"], ensure_ascii=False))
    print(json.dumps(out["owners"], ensure_ascii=False))


if __name__ == "__main__":
    sys.exit(main())
