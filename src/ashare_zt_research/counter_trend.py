"""Weak-sector counter-trend resilience scanner ('该弱不弱即为强').

Identifies liquid non-ST A-share stocks that break out higher or hold flat/steady
while their broader industry sector falls significantly on the trading day.
"""

from __future__ import annotations

import json
import re
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any

import requests

from .big_money import _bulk_fetch_board_tags_em
from .capital_inflow import is_bluechip_stock

if TYPE_CHECKING:
    from .fetcher import AShareFetcher

# Filter out non-thematic / market-mechanics Sina concept buckets so only real industry/theme tracks remain
_NOISE_CONCEPT_NAMES: tuple[str, ...] = (
    "昨日涨停",
    "昨日连板",
    "昨日触板",
    "百元股",
    "低价股",
    "破净股",
    "次新股",
    "新股",
    "ST板块",
    "B股",
    "AB股",
    "AH股",
    "HS300",
    "沪深300",
    "上证50",
    "上证180",
    "上证380",
    "中证500",
    "深证100",
    "创业板50",
    "央视50",
    "融资融券",
    "转融券",
    "沪股通",
    "深股通",
    "QFII重仓",
    "社保重仓",
    "基金重仓",
    "险资重仓",
    "券商重仓",
    "高送转",
    "送转预期",
    "股权转让",
    "举牌",
    "参股金融",
    "参股券商",
    "参股银行",
    "参股保险",
    "参股新三板",
    "债转股",
    "MSCI",
    "富时罗素",
    "标普道琼斯",
)


# Slow defensive utility / dividend sectors excluded from short-term momentum pullback scanning
_DEFENSIVE_SLOW_BOARDS: tuple[str, ...] = (
    "高速公路",
    "水力发电",
    "火力发电",
    "热力服务",
    "水务及水治理",
    "供水供气",
    "燃气",
    "燃气Ⅱ",
    "燃气Ⅲ",
    "水务",
    "铁路运输",
    "铁路公路",
    "银行",
    "国有大型银行",
    "股份制银行",
    "城商行",
    "农商行",
    "动力煤",
    "煤炭开采",
    "煤炭行业",
)


def _code_to_qq_sym(code: str) -> str:
    c = str(code).zfill(6)
    if c.startswith(("6", "9")):
        return f"sh{c}"
    if c.startswith(("4", "8", "92")):
        return f"bj{c}"
    return f"sz{c}"


def _is_valid_a_share(code: str, name: str) -> bool:
    c = str(code).zfill(6)
    nm = str(name or "").strip().upper()
    if not c or not nm:
        return False
    # Exclude B-shares (Shanghai 900xxx, Shenzhen 200xxx) and ST / delisting stocks
    if c.startswith(("900", "200")):
        return False
    if any(bad in nm for bad in ("ST", "退", "Ｂ")):
        return False
    if nm.endswith("B") and not nm.endswith(("PCB", "FOB")):
        return False
    return True


def _code_to_board(code: str) -> str:
    c = str(code).zfill(6)
    if c.startswith(("688", "689")):
        return "科创板"
    if c.startswith(("300", "301")):
        return "创业板"
    if c.startswith(("8", "4", "92")):
        return "北交所"
    return "主板"


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        if v is None or v == "":
            return default
        return float(v)
    except Exception:
        return default


def _score_resilience(item: dict[str, Any]) -> tuple[float, str]:
    """Compute 0-100 counter-trend resilience score and 1-line explanation."""
    pct = item["pct_chg"]
    sec_pct = item["sector_pct_chg"]
    excess = item["excess_pct"]
    main_net = item["main_net_amount"]
    main_pct = item["main_net_pct"]
    pos_5d = item["pos_days_5d"]
    amt = item["turnover_amount"]
    tier = item["tier"]

    score = 0.0
    # 1. Excess return vs weak sector (up to 36 pts)
    if tier == "横盘抗跌·拒绝杀跌":
        # For flat resisters, reward holding steady against a heavily bleeding sector
        score += min(32.0, max(0.0, excess) * 6.5 + (6.0 if pct >= 0 else 2.0))
    else:
        score += min(36.0, max(0.0, excess) * 3.0)

    # 2. Sector pre-pullback trend strength + today's shakeout depth (up to 16 pts)
    pre10 = float(item.get("sector_pre10_pct") or 0.0)
    pre5 = float(item.get("sector_pre5_pct") or 0.0)
    score += min(9.0, abs(min(0.0, sec_pct)) * 2.5)
    score += min(7.0, max(0.0, max(pre5, pre10 * 0.8)) * 0.8)

    # 3. Main-force capital flow confirmation (up to 26 pts; penalize heavy distribution)
    if item.get("flow_source") == "sina":
        if main_net >= 1.5e8:
            score += 18.0
        elif main_net >= 5e7:
            score += 14.0
        elif main_net >= 1.5e7:
            score += 10.0
        elif main_net > 0:
            score += 6.0
        elif main_net <= -5e7:
            score -= 8.0
        elif main_net < 0:
            score -= 3.0

        if main_pct >= 15.0:
            score += 6.0
        elif main_pct >= 5.0:
            score += 3.0
        if pos_5d >= 3:
            score += 2.0

    # 4. Liquidity & active institutional participation (up to 14 pts)
    if amt >= 10e8:
        score += 14.0
    elif amt >= 3e8:
        score += 11.0
    elif amt >= 1e8:
        score += 8.0
    elif amt >= 5e7:
        score += 5.0

    # 5. Cross-resonance bonuses (up to 10 pts)
    if item.get("is_zt_today"):
        score += 4.0
    if item.get("ma_align_stage") and item.get("ma_align_stage") != "未粘合":
        score += 4.0
    if item.get("fuyao_hot_rank", 0) > 0:
        score += 2.0

    score = round(max(10.0, min(99.0, score)), 1)

    # Build concise Chinese explanation
    sec_nm = item["weak_sector"]
    sec_kind = item.get("weak_sector_kind") or "板块"
    pre10 = float(item.get("sector_pre10_pct") or 0.0)
    pre5 = float(item.get("sector_pre5_pct") or 0.0)
    pre_tag = f"前5日{pre5:+.1f}%/前10日{pre10:+.1f}%" if (pre5 or pre10) else "近期强势"
    other_ws = [w for w in (item.get("other_weak_sectors") or []) if w != sec_nm][:2]
    also_txt = f"（亦属{'/'.join(other_ws)}）" if other_ws else ""
    parts = [f"近期强势赛道{sec_nm}[{sec_kind}]({pre_tag})今日单日回调({sec_pct:+.2f}%){also_txt}"]
    if tier == "逆势大涨·领涨突围":
        parts.append(f"该股逆势大涨{pct:+.2f}%(跑赢板块+{excess:.2f}%)")
    elif tier == "逆势收红·抗跌走稳":
        parts.append(f"该股逆势收红{pct:+.2f}%(跑赢板块+{excess:.2f}%)")
    else:
        parts.append(f"该股横盘抗跌{pct:+.2f}%拒绝跟跌(跑赢板块+{excess:.2f}%)")

    if item.get("flow_source") == "sina":
        if main_net >= 1e7:
            mn_txt = f"{main_net / 1e8:.2f}亿" if main_net >= 1e8 else f"{main_net / 1e4:.0f}万"
            parts.append(f"主力逆势净入+{mn_txt}({main_pct:+.1f}%)")
        elif main_net <= -2e7:
            mn_txt = f"{abs(main_net) / 1e8:.2f}亿" if abs(main_net) >= 1e8 else f"{abs(main_net) / 1e4:.0f}万"
            parts.append(f"需留意主力净流出-{mn_txt}")
        if pos_5d >= 4:
            parts.append(f"近5日{pos_5d}天主力净入")

    if item.get("ma_align_stage") and item.get("ma_align_stage") != "未粘合":
        parts.append(f"叠加{item['ma_align_stage']}")
    if item.get("is_zt_today"):
        parts.append("封板确立龙头地位")

    return score, "；".join(parts)


def fetch_counter_trend_resisters(
    fetcher: AShareFetcher,
    date_yyyymmdd: str,
    zt_code_set: set[str] | None = None,
    ma_align_map: dict[str, str] | None = None,
    fuyao_hot_map: dict[str, dict[str, Any]] | None = None,
    ths_industries: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Scan recently-strong A-share sectors experiencing a single-day pullback today, excluding chronically weak boards."""
    cache_path = fetcher._day_cache_dir(date_yyyymmdd) / "counter_trend_v3.json"
    cached = fetcher._read_json_cache(cache_path)
    if cached is not None and isinstance(cached, dict) and cached.get("enabled"):
        return cached

    date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
    empty: dict[str, Any] = {
        "enabled": False,
        "trade_date": date_dash,
        "weak_sector_count": 0,
        "weak_sectors": [],
        "tier_counts": {
            "逆势大涨·领涨突围": 0,
            "逆势收红·抗跌走稳": 0,
            "横盘抗跌·拒绝杀跌": 0,
        },
        "items": [],
    }

    # Date-safety guard: Sina live industry snapshot only matches latest closed trading day
    try:
        latest_closed = fetcher.resolve_trade_date(None, require_closed=True)
        if date_yyyymmdd != latest_closed:
            empty["skipped_historical"] = True
            return empty
    except Exception:
        pass

    sess = requests.Session()
    sess.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
            ),
            "Referer": "https://finance.sina.com.cn/",
        }
    )

    # Step 1: Fetch Shenwan L2/L3 modern industries (SwHy.php), active concept boards (newFLJK?param=class),
    #         and A-share industries (newSinaHy.php) that are pulling back today (pct_chg <= -0.15%).
    candidate_boards: list[dict[str, Any]] = []
    seen_sec_names: set[str] = set()
    board_sources = (
        ("http://vip.stock.finance.sina.com.cn/q/view/SwHy.php", "sw", 5, 8.0),
        ("http://vip.stock.finance.sina.com.cn/q/view/newFLJK.php?param=class", "概念题材", 10, 12.0),
        ("http://vip.stock.finance.sina.com.cn/q/view/newSinaHy.php", "行业", 8, 15.0),
    )
    for src_url, kind_mode, min_cnt, min_amt_yi in board_sources:
        try:
            r = sess.get(src_url, timeout=10)
            if r.status_code != 200:
                continue
            r.encoding = "gbk"
            m = re.search(r"=\s*(\{.*\})", r.text, re.S)
            if not m:
                continue
            raw = json.loads(m.group(1))
            for node, val in raw.items():
                if node == "new_stock":
                    continue
                if kind_mode == "sw":
                    if node.startswith("sw2_"):
                        kind_lbl = "申万二级"
                    elif node.startswith("sw3_"):
                        kind_lbl = "申万三级"
                    else:
                        continue
                else:
                    kind_lbl = kind_mode
                parts = str(val).split(",")
                if len(parts) < 8:
                    continue
                nm = parts[1].strip().rstrip("ⅡⅢ")
                cnt = int(float(parts[2] or 0))
                pct_s = round(float(parts[5] or 0.0), 2)
                amt_yi = round(float(parts[7] or 0.0) / 1e8, 1)
                if not nm or cnt < min_cnt or cnt > 360 or amt_yi < min_amt_yi:
                    continue
                # Must be pulling back / weak on the single day today
                if pct_s > -0.05:
                    continue
                if any(bad in nm for bad in _DEFENSIVE_SLOW_BOARDS):
                    continue
                if kind_lbl == "概念题材" and any(bad in nm for bad in _NOISE_CONCEPT_NAMES):
                    continue
                if nm in seen_sec_names:
                    continue
                seen_sec_names.add(nm)
                candidate_boards.append(
                    {
                        "node": node,
                        "name": nm,
                        "kind": kind_lbl,
                        "count": cnt,
                        "pct_chg": pct_s,
                        "amount_yi": amt_yi,
                        "leader": parts[12].strip() if len(parts) > 12 else "",
                    }
                )
        except Exception as exc:
            print(f"[warn] 拉取新浪{kind_mode}板块列表失败: {exc}")

    if not candidate_boards:
        return empty

    # Step 2: Benchmark against Shanghai Composite (sh000001) pre-today 5d/10d/20d return
    mkt_pre5, mkt_pre10, mkt_pre20 = 0.0, 0.0, 0.0
    k_url = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"
    try:
        r_idx = sess.get(k_url, params={"param": "sh000001,day,,,25,qfq"}, timeout=8)
        idx_rows = [
            row
            for row in (((r_idx.json().get("data") or {}).get("sh000001") or {}).get("day") or [])
            if len(row) >= 3 and str(row[0])[:10] <= date_dash
        ]
        if len(idx_rows) >= 12:
            c1 = float(idx_rows[-2][2])
            c5 = float(idx_rows[-6][2])
            c10 = float(idx_rows[-11][2])
            c20 = float(idx_rows[-21][2]) if len(idx_rows) >= 21 else c10
            mkt_pre5 = (c1 / c5 - 1.0) * 100.0
            mkt_pre10 = (c1 / c10 - 1.0) * 100.0
            mkt_pre20 = (c1 / c20 - 1.0) * 100.0
    except Exception:
        pass

    # Step 3: Fetch top active backbone stocks per today-pullback board & evaluate T-5/T-10/T-20 pre-pullback trend
    #         to strictly filter OUT chronically weak / multi-week downtrend sectors!
    candidate_boards.sort(key=lambda x: x["pct_chg"])
    eval_boards = candidate_boards[:160]

    def _fetch_backbone_codes(sec: dict[str, Any]) -> tuple[str, list[str]]:
        try:
            time.sleep(0.02)
            rb = sess.get(
                "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeData",
                params={"page": "1", "num": "12", "sort": "amount", "asc": "0", "node": sec["node"]},
                timeout=8,
            )
            arr = rb.json() if rb.status_code == 200 else []
            codes = [
                str(x.get("code") or "").zfill(6)
                for x in (arr if isinstance(arr, list) else [])
                if _is_valid_a_share(str(x.get("code") or ""), str(x.get("name") or ""))
            ]
            return sec["node"], codes[:8]
        except Exception:
            return sec["node"], []

    board_backbone: dict[str, list[str]] = {}
    backbone_set: set[str] = set()
    with ThreadPoolExecutor(max_workers=8) as pool:
        for nd, cs in pool.map(_fetch_backbone_codes, eval_boards):
            board_backbone[nd] = cs
            backbone_set.update(cs)

    k23_cache_path = fetcher._day_cache_dir(date_yyyymmdd) / "backbone_k23_trend.json"
    k23_map: dict[str, list[float]] = fetcher._read_json_cache(k23_cache_path) or {}
    missing_k23 = [c for c in backbone_set if c not in k23_map]

    if missing_k23:
        def _fetch_k23(c: str) -> tuple[str, list[float] | None]:
            sym = _code_to_qq_sym(c)
            try:
                time.sleep(0.015)
                rk = sess.get(k_url, params={"param": f"{sym},day,,,24,qfq"}, timeout=8)
                d_obj = (rk.json().get("data") or {}).get(sym) or {}
                raw_k = d_obj.get("qfqday") or d_obj.get("day") or []
                rows = [row for row in raw_k if len(row) >= 3 and str(row[0])[:10] <= date_dash]
                if len(rows) >= 12:
                    p1 = float(rows[-2][2])
                    p5 = float(rows[-6][2])
                    p10 = float(rows[-11][2])
                    p20 = float(rows[-21][2]) if len(rows) >= 21 else p10
                    if p5 > 0 and p10 > 0 and p20 > 0:
                        return c, [
                            round((p1 / p5 - 1.0) * 100.0, 2),
                            round((p1 / p10 - 1.0) * 100.0, 2),
                            round((p1 / p20 - 1.0) * 100.0, 2),
                        ]
            except Exception:
                pass
            return c, None

        with ThreadPoolExecutor(max_workers=10) as pool:
            for c, vals in pool.map(_fetch_k23, missing_k23):
                if vals is not None:
                    k23_map[c] = vals
        fetcher._write_json_cache(k23_cache_path, k23_map)

    strong_pullback_sectors: list[dict[str, Any]] = []
    eliminated_chronic_weak_count = 0
    for sec in eval_boards:
        vs = [k23_map[c] for c in board_backbone.get(sec["node"], []) if c in k23_map]
        if len(vs) < 3:
            continue
        pre5 = round(sum(v[0] for v in vs) / len(vs), 2)
        pre10 = round(sum(v[1] for v in vs) / len(vs), 2)
        pre20 = round(sum(v[2] for v in vs) / len(vs), 2)
        med5 = statistics.median(v[0] for v in vs)
        med10 = statistics.median(v[1] for v in vs)
        up10_ratio = sum(1 for v in vs if v[1] > 0) / len(vs)
        ex5 = round(pre5 - mkt_pre5, 2)
        ex10 = round(pre10 - mkt_pre10, 2)

        # Hard veto any sector in a sustained recent downtrend ('一直很弱的板块')
        if (pre5 < -1.0 and pre10 < 1.2) or pre10 < 0.3 or (pre5 <= 0.0 and pre10 <= 1.2):
            eliminated_chronic_weak_count += 1
            continue

        # Must demonstrate clear recent strength before today's single-day dip
        qualifies_strong = (
            (pre5 >= 1.2 and ex5 >= 1.8)
            or (pre10 >= 2.0 and ex10 >= 2.5 and pre5 >= -0.8)
            or (pre20 >= 5.0 and pre10 >= 1.5 and pre5 >= -0.5)
        ) and (med5 >= -0.6 or med10 >= 0.4) and up10_ratio >= 0.45

        if not qualifies_strong:
            eliminated_chronic_weak_count += 1
            continue

        trend_score = round(pre5 * 0.45 + pre10 * 0.35 + max(0.0, pre20) * 0.20, 2)
        trend_tag = "🔥近期强主线" if (pre10 >= 5.0 or pre5 >= 3.8) else "📈近期走强"
        strong_pullback_sectors.append(
            {
                **sec,
                "pre5_pct": pre5,
                "pre10_pct": pre10,
                "pre20_pct": pre20,
                "ex10_pct": ex10,
                "up10_ratio_pct": round(up10_ratio * 100),
                "trend_score": trend_score,
                "trend_tag": trend_tag,
            }
        )

    # Sort qualified boards by pre-pullback trend strength descending!
    strong_pullback_sectors.sort(key=lambda s: (-s["trend_score"], s["pct_chg"]))

    if not strong_pullback_sectors:
        return empty

    scan_sectors = strong_pullback_sectors[:28]

    def _fetch_sector_top(sec: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        try:
            time.sleep(0.03)
            r2 = sess.get(
                "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeData",
                params={
                    "page": "1",
                    "num": "45",
                    "sort": "changepercent",
                    "asc": "0",
                    "node": sec["node"],
                },
                timeout=10,
            )
            r2.raise_for_status()
            rows = r2.json()
            return sec, rows if isinstance(rows, list) else []
        except Exception:
            return sec, []

    raw_candidates: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for sec, rows in pool.map(_fetch_sector_top, scan_sectors):
            sec_pct = sec["pct_chg"]
            for row in rows:
                code = str(row.get("code") or "").zfill(6)
                name = str(row.get("name") or "").strip()
                if not _is_valid_a_share(code, name):
                    continue
                pct = round(_safe_float(row.get("changepercent")), 2)
                close_p = round(_safe_float(row.get("trade")), 2)
                amt = _safe_float(row.get("amount"))
                tr = round(_safe_float(row.get("turnoverratio")), 2)
                cmv = _safe_float(row.get("nmc")) * 1e4  # 万元 -> 元

                # Liquidity & IPO distortion guard
                if close_p <= 0 or amt < 5e7:  # >= 5000万成交额
                    continue
                board = _code_to_board(code)
                if board != "北交所" and pct > 21.0:
                    continue
                if board == "北交所" and pct > 31.0:
                    continue

                excess = round(pct - sec_pct, 2)
                tier = ""
                if pct >= 3.0 and excess >= 3.2:
                    tier = "逆势大涨·领涨突围"
                elif 0.35 <= pct < 3.0 and excess >= 0.75:
                    tier = "逆势收红·抗跌走稳"
                elif ((-0.60 <= pct < 0.35 and excess >= 0.40) or (sec_pct <= -2.0 and -1.20 <= pct < 0.35 and excess >= 1.5)) and amt >= 7e7:
                    tier = "横盘抗跌·拒绝杀跌"

                if not tier:
                    continue

                sec_tag_str = f"{sec['name']}({sec_pct:+.2f}%)"
                prev = raw_candidates.get(code)
                if prev is None:
                    raw_candidates[code] = {
                        "code": code,
                        "name": name,
                        "board_type": board,
                        "weak_sector": sec["name"],
                        "weak_sector_kind": sec["kind"],
                        "sector_pct_chg": sec_pct,
                        "sector_pre5_pct": sec["pre5_pct"],
                        "sector_pre10_pct": sec["pre10_pct"],
                        "sector_pre20_pct": sec["pre20_pct"],
                        "sector_trend_tag": sec["trend_tag"],
                        "other_weak_sectors": [],
                        "all_weak_sectors": [sec["name"]],
                        "close_price": close_p,
                        "pct_chg": pct,
                        "excess_pct": excess,
                        "turnover_amount": round(amt, 2),
                        "turnover_rate": tr,
                        "circulating_mv": round(cmv, 2),
                        "tier": tier,
                        "trade_date": date_dash,
                    }
                else:
                    if sec["name"] not in prev["all_weak_sectors"]:
                        prev["all_weak_sectors"].append(sec["name"])
                    # Prefer primary association with the strongest-trend or deepest-shakeout qualified board
                    cur_rank = sec["trend_score"] + excess
                    prev_rank = float(prev.get("sector_pre5_pct", 0)) * 0.45 + float(prev.get("sector_pre10_pct", 0)) * 0.35 + prev["excess_pct"]
                    if cur_rank > prev_rank:
                        old_ws = prev["weak_sector"]
                        if old_ws not in prev["other_weak_sectors"]:
                            prev["other_weak_sectors"].append(old_ws)
                        prev["weak_sector"] = sec["name"]
                        prev["weak_sector_kind"] = sec["kind"]
                        prev["sector_pct_chg"] = sec_pct
                        prev["sector_pre5_pct"] = sec["pre5_pct"]
                        prev["sector_pre10_pct"] = sec["pre10_pct"]
                        prev["sector_pre20_pct"] = sec["pre20_pct"]
                        prev["sector_trend_tag"] = sec["trend_tag"]
                        prev["excess_pct"] = excess
                        prev["tier"] = tier
                    elif sec["name"] != prev["weak_sector"] and sec["name"] not in prev["other_weak_sectors"]:
                        prev["other_weak_sectors"].append(sec_tag_str)

    if not raw_candidates:
        return empty

    # Pre-rank per tier and keep up to 165 candidates for MoneyFlow + batch industry/concept enrichment
    by_tier: dict[str, list[dict[str, Any]]] = {
        "逆势大涨·领涨突围": [],
        "逆势收红·抗跌走稳": [],
        "横盘抗跌·拒绝杀跌": [],
    }
    for it in raw_candidates.values():
        by_tier[it["tier"]].append(it)

    tier_counts = {k: len(v) for k, v in by_tier.items()}
    caps = {
        "逆势大涨·领涨突围": 65,
        "逆势收红·抗跌走稳": 55,
        "横盘抗跌·拒绝杀跌": 45,
    }
    selected: list[dict[str, Any]] = []
    for t_key, lim in caps.items():
        # Per-sector diversity guard so a single large sector doesn't monopolize all slots
        grp = sorted(
            by_tier[t_key],
            key=lambda x: (-x["excess_pct"], -x["turnover_amount"]),
        )
        sec_quota: dict[str, int] = {}
        picked_t: list[dict[str, Any]] = []
        overflow_t: list[dict[str, Any]] = []
        for x in grp:
            ws_nm = x["weak_sector"]
            if sec_quota.get(ws_nm, 0) < 12:
                sec_quota[ws_nm] = sec_quota.get(ws_nm, 0) + 1
                picked_t.append(x)
            else:
                overflow_t.append(x)
            if len(picked_t) >= lim:
                break
        if len(picked_t) < lim:
            picked_t.extend(overflow_t[: lim - len(picked_t)])
        selected.extend(picked_t)

    sel_codes = [x["code"] for x in selected]
    # Fast enrichment: Sina MoneyFlow + bulk Eastmoney board tags
    flow_map = fetcher.fetch_batch_fund_flow(sel_codes, date_yyyymmdd)
    c_map = _bulk_fetch_board_tags_em(sess, fetcher, sel_codes, date_yyyymmdd)
    sess.close()

    zt_set = zt_code_set or set()
    ma_map = ma_align_map or {}
    hot_map = fuyao_hot_map or {}

    for it in selected:
        c = it["code"]
        ff = flow_map.get(c) or {}
        ff_day = ff.get("day") or {}
        it["flow_source"] = str(ff.get("source") or "none")
        it["main_net_amount"] = round(_safe_float(ff_day.get("main_net")), 2)
        it["super_net_amount"] = round(_safe_float(ff_day.get("super_net")), 2)
        it["main_net_pct"] = round(_safe_float(ff_day.get("main_pct")), 2)
        it["main_net_5d"] = round(_safe_float(ff.get("main_net_5d")), 2)
        it["pos_days_5d"] = int(ff.get("pos_days_5d") or 0)

        ci = c_map.get(c) or {}
        it["industry"] = str(ci.get("industry") or it["weak_sector"]).strip()
        it["sub_industry"] = str(ci.get("sub_industry") or "").strip()
        it["concepts"] = [t for t in (ci.get("concepts") or []) if len(t) <= 12][:4]
        it["is_bluechip"] = is_bluechip_stock(it["industry"], it["sub_industry"], it["circulating_mv"])

        it["is_zt_today"] = c in zt_set
        it["ma_align_stage"] = ma_map.get(c, "")
        it["fuyao_hot_rank"] = int((hot_map.get(c) or {}).get("rank") or 0)

        sc, note = _score_resilience(it)
        it["resilience_score"] = sc
        it["resilience_note"] = note

    # Final sort: elastic stocks ahead of slow mega-cap bluechips, then highest resilience score
    selected.sort(
        key=lambda x: (
            1 if x.get("is_bluechip") else 0,
            -x["resilience_score"],
            -x["excess_pct"],
            -x["main_net_amount"],
        )
    )

    # Count hits across all weak sectors each stock resisted so every active weak sector shows up in the top strip
    sec_hit_cnt: dict[str, int] = {}
    for it in selected:
        for ws_nm in (it.get("all_weak_sectors") or [it["weak_sector"]]):
            sec_hit_cnt[ws_nm] = sec_hit_cnt.get(ws_nm, 0) + 1
    weak_summary = [
        {
            "name": s["name"],
            "kind": s["kind"],
            "pct_chg": s["pct_chg"],
            "pre5_pct": s["pre5_pct"],
            "pre10_pct": s["pre10_pct"],
            "pre20_pct": s["pre20_pct"],
            "ex10_pct": s["ex10_pct"],
            "trend_tag": s["trend_tag"],
            "count": s["count"],
            "amount_yi": s["amount_yi"],
            "resister_count": sec_hit_cnt.get(s["name"], 0),
        }
        for s in scan_sectors
        if sec_hit_cnt.get(s["name"], 0) > 0
    ][:28]

    payload = {
        "enabled": bool(selected),
        "trade_date": date_dash,
        "weak_sector_count": len(strong_pullback_sectors),
        "eliminated_chronic_weak_count": eliminated_chronic_weak_count,
        "scanned_sector_count": len(scan_sectors),
        "weak_sectors": weak_summary,
        "tier_counts": tier_counts,
        "main_inflow_count": sum(1 for x in selected if x["main_net_amount"] > 0),
        "items": selected,
    }
    if payload["enabled"]:
        fetcher._write_json_cache(cache_path, payload)
    return payload
