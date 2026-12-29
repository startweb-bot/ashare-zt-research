"""Weak-sector counter-trend resilience scanner ('该弱不弱即为强').

Identifies liquid non-ST A-share stocks that break out higher or hold flat/steady
while their broader industry sector falls significantly on the trading day.
"""

from __future__ import annotations

import json
import re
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

    # 2. Sector weakness severity — holding strong in a worse sector carries higher signal (up to 14 pts)
    score += min(14.0, abs(min(0.0, sec_pct)) * 3.2)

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
    other_ws = [w for w in (item.get("other_weak_sectors") or []) if w != sec_nm][:2]
    also_txt = f"（同时抗跌{'/'.join(other_ws)}）" if other_ws else ""
    parts = [f"{sec_nm}[{sec_kind}]走弱({sec_pct:+.2f}%){also_txt}"]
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
    """Scan weak A-share industries, sub-industries & hot theme concepts and pick '该弱不弱即为强' stocks."""
    cache_path = fetcher._day_cache_dir(date_yyyymmdd) / "counter_trend_v2.json"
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

    # Step 1: Fetch all 3 Sina sector dimensions:
    #   (a) 48 A-share industries (newSinaHy.php)
    #   (b) 84 CSRC sub-industries (newFLJK.php?param=industry)
    #   (c) 172 active theme/concept boards (newFLJK.php?param=class)
    all_sectors: list[dict[str, Any]] = []
    seen_sec_names: set[str] = set()
    board_sources = (
        ("http://vip.stock.finance.sina.com.cn/q/view/newSinaHy.php", "行业", 6),
        ("http://vip.stock.finance.sina.com.cn/q/view/newFLJK.php?param=industry", "细分行业", 6),
        ("http://vip.stock.finance.sina.com.cn/q/view/newFLJK.php?param=class", "概念题材", 12),
    )
    for src_url, kind_lbl, min_cnt in board_sources:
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
                parts = str(val).split(",")
                if len(parts) < 8:
                    continue
                nm = parts[1].strip()
                cnt = int(float(parts[2] or 0))
                pct_s = round(float(parts[5] or 0.0), 2)
                amt_yi = round(float(parts[7] or 0.0) / 1e8, 1)
                if not nm or cnt < min_cnt or cnt > 450:
                    continue
                if kind_lbl == "概念题材" and any(bad in nm for bad in _NOISE_CONCEPT_NAMES):
                    continue
                # Deduplicate identical names across feeds
                if nm in seen_sec_names:
                    continue
                seen_sec_names.add(nm)
                all_sectors.append(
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
            print(f"[warn] 拉取新浪{kind_lbl}板块列表失败: {exc}")

    if not all_sectors:
        return empty

    all_sectors.sort(key=lambda x: x["pct_chg"])
    weak_sectors = [s for s in all_sectors if s["pct_chg"] <= -0.8]
    if len(weak_sectors) < 18:
        # On milder rotation / bull days, include sectors falling <= -0.30%
        weak_sectors = [s for s in all_sectors if s["pct_chg"] <= -0.30]
    if len(weak_sectors) < 10:
        weak_sectors = [s for s in all_sectors if s["pct_chg"] < 0.0]
    if not weak_sectors:
        return empty

    # Ensure balanced coverage across both Industry/Sub-Industry boards AND Concept Theme boards (up to 38 weak boards)
    ind_weak = [s for s in weak_sectors if s["kind"] in ("行业", "细分行业")][:20]
    con_weak = [s for s in weak_sectors if s["kind"] == "概念题材"][:20]
    merged_scan = sorted({s["node"]: s for s in (ind_weak + con_weak)}.values(), key=lambda x: x["pct_chg"])
    scan_sectors = merged_scan[:38]

    def _fetch_sector_top(sec: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        try:
            time.sleep(0.03)
            r2 = sess.get(
                "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeData",
                params={
                    "page": "1",
                    "num": "40",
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
                if (sec_pct <= -0.8 and pct >= 3.0 and excess >= 4.2) or (sec_pct <= -0.25 and pct >= 3.2 and excess >= 3.8):
                    tier = "逆势大涨·领涨突围"
                elif (sec_pct <= -0.8 and 0.35 <= pct < 3.0 and excess >= 1.5) or (
                    -0.8 < sec_pct <= -0.30 and 0.65 <= pct < 3.2 and excess >= 1.25
                ):
                    tier = "逆势收红·抗跌走稳"
                elif (sec_pct <= -1.2 and -0.7 <= pct < 0.35 and excess >= 1.05) or (
                    -1.2 < sec_pct <= -0.45 and -0.25 <= pct < 0.65 and excess >= 0.55 and amt >= 1.0e8
                ):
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
                    # Prefer keeping the weakest sector (largest excess) as primary weak_sector
                    if excess > prev["excess_pct"]:
                        old_ws = prev["weak_sector"]
                        if old_ws not in prev["other_weak_sectors"]:
                            prev["other_weak_sectors"].append(old_ws)
                        prev["weak_sector"] = sec["name"]
                        prev["weak_sector_kind"] = sec["kind"]
                        prev["sector_pct_chg"] = sec_pct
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
            if sec_quota.get(ws_nm, 0) < 8:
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
        "weak_sector_count": len(weak_sectors),
        "scanned_sector_count": len(scan_sectors),
        "weak_sectors": weak_summary,
        "tier_counts": tier_counts,
        "main_inflow_count": sum(1 for x in selected if x["main_net_amount"] > 0),
        "items": selected,
    }
    if payload["enabled"]:
        fetcher._write_json_cache(cache_path, payload)
    return payload
