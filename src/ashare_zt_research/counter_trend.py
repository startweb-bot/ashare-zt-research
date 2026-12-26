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

if TYPE_CHECKING:
    from .fetcher import AShareFetcher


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
    parts = [f"{sec_nm}板块走弱({sec_pct:+.2f}%)"]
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
    """Scan weak A-share industries and pick stocks exhibiting '该弱不弱即为强' strength."""
    cache_path = fetcher._day_cache_dir(date_yyyymmdd) / "counter_trend.json"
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

    # Step 1: Fetch all 48 real Sina A-share industries
    all_sectors: list[dict[str, Any]] = []
    try:
        r = sess.get("http://vip.stock.finance.sina.com.cn/q/view/newSinaHy.php", timeout=10)
        r.raise_for_status()
        m = re.search(r"=\s*(\{.*\})", r.text, re.S)
        if not m:
            return empty
        raw = json.loads(m.group(1))
        for node, val in raw.items():
            if node == "new_stock":  # exclude 新股/次新股 distortion bucket
                continue
            parts = str(val).split(",")
            if len(parts) < 8:
                continue
            all_sectors.append(
                {
                    "node": node,
                    "name": parts[1].strip(),
                    "count": int(float(parts[2] or 0)),
                    "pct_chg": round(float(parts[5] or 0.0), 2),
                    "amount_yi": round(float(parts[7] or 0.0) / 1e8, 1),
                    "leader": parts[12].strip() if len(parts) > 12 else "",
                }
            )
    except Exception as exc:
        print(f"[warn] 拉取新浪行业板块列表失败: {exc}")
        return empty

    all_sectors.sort(key=lambda x: x["pct_chg"])
    weak_sectors = [s for s in all_sectors if s["pct_chg"] <= -1.0]
    if len(weak_sectors) < 6:
        # On strong bull days, still inspect the weakest underperforming/red-to-green sectors
        weak_sectors = [s for s in all_sectors if s["pct_chg"] <= -0.3]
    if not weak_sectors:
        return empty

    # Limit constituent scan to the 28 weakest sectors (covers the full weak market spectrum in ~1.5s)
    scan_sectors = weak_sectors[:28]

    def _fetch_sector_top(sec: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        try:
            time.sleep(0.04)
            r2 = sess.get(
                "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeData",
                params={
                    "page": "1",
                    "num": "30",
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
    with ThreadPoolExecutor(max_workers=6) as pool:
        for sec, rows in pool.map(_fetch_sector_top, scan_sectors):
            sec_pct = sec["pct_chg"]
            for row in rows:
                code = str(row.get("code") or "").zfill(6)
                name = str(row.get("name") or "").strip()
                if not code or not name:
                    continue
                if any(bad in name.upper() for bad in ("ST", "退")):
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
                if sec_pct <= -1.0 and pct >= 3.0 and excess >= 5.0:
                    tier = "逆势大涨·领涨突围"
                elif sec_pct <= -1.0 and 0.3 <= pct < 3.0 and excess >= 2.5:
                    tier = "逆势收红·抗跌走稳"
                elif sec_pct <= -1.6 and -0.8 <= pct < 0.3 and excess >= 1.6:
                    tier = "横盘抗跌·拒绝杀跌"
                elif sec_pct <= -0.3 and pct >= 3.0 and excess >= 4.0:
                    tier = "逆势大涨·领涨突围"

                if not tier:
                    continue

                prev = raw_candidates.get(code)
                # If a stock appears in multiple weak buckets, keep the one with largest excess
                if prev is None or excess > prev["excess_pct"]:
                    raw_candidates[code] = {
                        "code": code,
                        "name": name,
                        "board_type": board,
                        "weak_sector": sec["name"],
                        "sector_pct_chg": sec_pct,
                        "close_price": close_p,
                        "pct_chg": pct,
                        "excess_pct": excess,
                        "turnover_amount": round(amt, 2),
                        "turnover_rate": tr,
                        "circulating_mv": round(cmv, 2),
                        "tier": tier,
                        "trade_date": date_dash,
                    }

    if not raw_candidates:
        return empty

    # Pre-rank per tier and keep top 110 candidates for F10 + Sina MoneyFlow enrichment
    by_tier: dict[str, list[dict[str, Any]]] = {
        "逆势大涨·领涨突围": [],
        "逆势收红·抗跌走稳": [],
        "横盘抗跌·拒绝杀跌": [],
    }
    for it in raw_candidates.values():
        by_tier[it["tier"]].append(it)

    tier_counts = {k: len(v) for k, v in by_tier.items()}
    caps = {
        "逆势大涨·领涨突围": 45,
        "逆势收红·抗跌走稳": 35,
        "横盘抗跌·拒绝杀跌": 30,
    }
    selected: list[dict[str, Any]] = []
    for t_key, lim in caps.items():
        grp = sorted(
            by_tier[t_key],
            key=lambda x: (-x["excess_pct"], -x["turnover_amount"]),
        )
        selected.extend(grp[:lim])

    sel_codes = [x["code"] for x in selected]
    # Concurrent enrichment: Sina MoneyFlow + F10 industry/concepts (disk-cached!)
    flow_map = fetcher.fetch_batch_fund_flow(sel_codes, date_yyyymmdd)
    c_map, _ = fetcher.fetch_batch_details(
        [(c, 0.0) for c in sel_codes],
        date_yyyymmdd,
        fetch_intraday=False,
        fetch_concepts=True,
    )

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

        it["is_zt_today"] = c in zt_set
        it["ma_align_stage"] = ma_map.get(c, "")
        it["fuyao_hot_rank"] = int((hot_map.get(c) or {}).get("rank") or 0)

        sc, note = _score_resilience(it)
        it["resilience_score"] = sc
        it["resilience_note"] = note

    # Final sort: highest resilience score within each tier / globally
    selected.sort(key=lambda x: (-x["resilience_score"], -x["excess_pct"], -x["main_net_amount"]))

    # Keep summary of top 12 weakest sectors (with count of resisters found inside each)
    sec_hit_cnt: dict[str, int] = {}
    for it in selected:
        sec_hit_cnt[it["weak_sector"]] = sec_hit_cnt.get(it["weak_sector"], 0) + 1
    weak_summary = [
        {
            "name": s["name"],
            "pct_chg": s["pct_chg"],
            "count": s["count"],
            "amount_yi": s["amount_yi"],
            "resister_count": sec_hit_cnt.get(s["name"], 0),
        }
        for s in scan_sectors
        if sec_hit_cnt.get(s["name"], 0) > 0
    ][:14]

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
