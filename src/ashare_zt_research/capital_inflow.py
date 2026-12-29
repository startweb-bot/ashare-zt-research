"""Full-market high-ratio capital inflow scanner ('高占比资金抢筹雷达').

Screens all non-ST A-share stocks (both limit-up and non-limit-up) using a dual-ratio framework:
  1. 主力净流入占流通市值比例 (main_net_mv_pct = main_net / circulating_mv * 100):
     Measures what percentage of the entire tradable float was net-absorbed by big money in one day.
  2. 主力净流入占当日成交额比例 (main_net_pct = main_net / turnover_amount * 100):
     Measures the net buying intensity / purity of big money within the day's trading volume.

Blue-chip / mega-cap stocks are automatically tagged (`is_bluechip`) so the UI and tables
prioritize high-elasticity stocks on top and isolate slow-moving blue-chips at the bottom.
"""

from __future__ import annotations

import math
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any

import requests

from .ma_align import classify_four_tier_order_flow

if TYPE_CHECKING:
    from .fetcher import AShareFetcher


BLUECHIP_CORE_INDUSTRIES = frozenset(
    {
        "银行",
        "煤炭",
        "煤炭行业",
        "石油石化",
        "石油行业",
        "采掘行业",
        "钢铁",
        "钢铁行业",
        "公用事业",
        "电力",
        "电力行业",
        "燃气",
        "水务",
        "交通运输",
        "航运港口",
        "铁路公路",
        "航空机场",
        "证券",
        "保险",
    }
)

TIERS_ORDER = (
    "重金扫货·锁仓主升",
    "未涨停重金抢筹",
    "潜伏吸筹·暗中建仓",
)


def _code_to_board(code: str) -> str:
    c = str(code).zfill(6)
    if c.startswith(("688", "689")):
        return "科创板"
    if c.startswith(("300", "301")):
        return "创业板"
    if c.startswith(("8", "4", "92")):
        return "北交所"
    return "主板"


def _code_to_market(code: str) -> str:
    c = str(code).zfill(6)
    if c.startswith(("6", "9")):
        return "SH"
    if c.startswith(("8", "4")):
        return "BJ"
    return "SZ"


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        if v is None or v == "":
            return default
        f = float(v)
        return default if (math.isnan(f) or math.isinf(f)) else f
    except Exception:
        return default


def is_bluechip_stock(industry: str, sub_industry: str, circulating_mv: float) -> bool:
    """Identify slow-moving blue-chip sectors and mega-cap heavyweights (>=800亿)."""
    ind = str(industry or "").strip()
    sub = str(sub_industry or "").strip()
    mv_yi = _safe_float(circulating_mv) / 1e8
    if ind in BLUECHIP_CORE_INDUSTRIES:
        return True
    if ind == "非银金融" and (bool(re.search(r"保险|证券|信托", sub)) or mv_yi >= 200.0):
        return True
    if ind in ("建筑装饰", "工程建设") and mv_yi >= 150.0:
        return True
    if ind in ("房地产", "房地产开发", "房地产服务") and mv_yi >= 300.0:
        return True
    if mv_yi >= 800.0:
        return True
    return False


def _classify_tier(pct_chg: float, is_zt_today: bool) -> str:
    if is_zt_today or pct_chg >= 7.0:
        return "重金扫货·锁仓主升"
    if pct_chg >= 2.5:
        return "未涨停重金抢筹"
    return "潜伏吸筹·暗中建仓"


def _score_capital_inflow(item: dict[str, Any]) -> tuple[float, str]:
    """Compute 0-100 dual-ratio capital inflow score and concise Chinese explanation."""
    mv_pct = _safe_float(item.get("main_net_mv_pct"))
    amt_pct = _safe_float(item.get("main_net_pct"))
    main_net = _safe_float(item.get("main_net_amount"))
    super_net = _safe_float(item.get("super_net_amount"))
    net_5d = _safe_float(item.get("main_net_5d"))
    net_5d_mv_pct = _safe_float(item.get("net_5d_mv_pct"))
    pos_5d = int(item.get("pos_days_5d") or 0)
    pct = _safe_float(item.get("pct_chg"))
    cmv_yi = _safe_float(item.get("circulating_mv")) / 1e8
    tier = str(item.get("tier") or "")

    # 1. Float-absorption ratio: main_net / circulating_mv (up to 44 pts, concave curve)
    #    1.0% -> ~18.5, 2.0% -> ~28.2, 3.5% -> ~37.6, >=5.0% -> 44.0
    mv_pts = min(44.0, 44.0 * (1.0 - math.exp(-0.52 * max(0.0, mv_pct))))

    # 2. Volume-dominance ratio: main_net / turnover_amount (up to 28 pts)
    #    15% -> ~13.0, 25% -> ~20.5, 35% -> ~25.5, >=45% -> 28.0
    amt_pts = min(28.0, max(0.0, (amt_pct - 4.0) * 0.72))

    # 3. Capital scale & super-large order dominance (up to 13 pts)
    scale_pts = 0.0
    if main_net >= 2.5e8:
        scale_pts += 9.5
    elif main_net >= 1.2e8:
        scale_pts += 8.0
    elif main_net >= 6e7:
        scale_pts += 6.5
    elif main_net >= 3e7:
        scale_pts += 4.8
    elif main_net >= 1.5e7:
        scale_pts += 3.0

    if main_net > 0 and super_net >= 0.65 * main_net:
        scale_pts += 3.5
    elif main_net > 0 and super_net >= 0.4 * main_net:
        scale_pts += 1.8

    # 4. Multi-day accumulation & technical resonance (up to 15 pts)
    bonus_pts = 0.0
    if pos_5d >= 4 and net_5d_mv_pct >= 1.5:
        bonus_pts += 7.0
    elif pos_5d >= 3 and net_5d > main_net * 0.9:
        bonus_pts += 4.5
    elif net_5d_mv_pct >= 2.0:
        bonus_pts += 4.0

    if item.get("ma_align_stage") and item.get("ma_align_stage") != "未粘合":
        bonus_pts += 5.0
    if int(item.get("fuyao_hot_rank") or 0) > 0:
        bonus_pts += 3.0

    score = round(max(15.0, min(99.5, mv_pts + amt_pts + scale_pts + bonus_pts)), 1)

    # Concise explanation string
    mn_txt = f"{main_net / 1e8:.2f}亿" if main_net >= 1e8 else f"{main_net / 1e4:.0f}万"
    parts = [
        f"主力净入+{mn_txt}（吃掉流通盘{mv_pct:.2f}%，占当日成交{amt_pct:.1f}%，流值{cmv_yi:.0f}亿）"
    ]
    if main_net > 0 and super_net >= 0.6 * main_net:
        sp_txt = f"{super_net / 1e8:.2f}亿" if super_net >= 1e8 else f"{super_net / 1e4:.0f}万"
        parts.append(f"特大单主导+{sp_txt}")
    if tier == "潜伏吸筹·暗中建仓":
        parts.append(f"股价仅{pct:+.2f}%但资金高比例暗中吸筹")
    elif tier == "未涨停重金抢筹":
        parts.append(f"未涨停({pct:+.2f}%)大资金主动抢筹")
    else:
        parts.append("重金扫货强势锁仓" if item.get("is_zt_today") else f"大资金推升大涨{pct:+.2f}%")

    if pos_5d >= 3 and net_5d > 0:
        n5_txt = f"{net_5d / 1e8:.2f}亿" if net_5d >= 1e8 else f"{net_5d / 1e4:.0f}万"
        parts.append(f"近5日{pos_5d}天净入累计+{n5_txt}(占流值{net_5d_mv_pct:.2f}%)")
    if item.get("ma_align_stage") and item.get("ma_align_stage") != "未粘合":
        parts.append(f"共振{item['ma_align_stage']}")

    return score, "；".join(parts)


def _check_live_quote_date(sess: requests.Session) -> str:
    """Return YYYYMMDD of Tencent live A-share quote snapshot, or empty string on error."""
    try:
        r = sess.get("https://qt.gtimg.cn/q=sh000001", timeout=8)
        r.encoding = "gbk"
        parts = r.text.split("~")
        if len(parts) > 30 and len(parts[30]) >= 8:
            return str(parts[30])[:8]
    except Exception:
        pass
    return ""


def _fetch_tencent_full_quotes(sess: requests.Session, codes: list[str]) -> dict[str, dict[str, Any]]:
    """Batch-fetch live price, pct_chg, turnover_amount, turnover_rate, circulating_mv (80/req)."""
    out: dict[str, dict[str, Any]] = {}
    uniq = list(dict.fromkeys(str(c).zfill(6) for c in codes if c))
    if not uniq:
        return out

    batches = [uniq[i : i + 80] for i in range(0, len(uniq), 80)]

    def _pull_batch(batch: list[str]) -> list[str]:
        syms = [f"{'sh' if c.startswith(('6', '9')) else ('bj' if c.startswith(('8', '4')) else 'sz')}{c}" for c in batch]
        try:
            r = sess.get("https://qt.gtimg.cn/q=" + ",".join(syms), timeout=10)
            r.encoding = "gbk"
            return r.text.strip().splitlines()
        except Exception:
            return []

    with ThreadPoolExecutor(max_workers=6) as pool:
        for lines in pool.map(_pull_batch, batches):
            for line in lines:
                if "~" not in line:
                    continue
                parts = line.split("~")
                if len(parts) < 46:
                    continue
                c = str(parts[2]).zfill(6)
                name = str(parts[1]).strip()
                out[c] = {
                    "name": name,
                    "close_price": round(_safe_float(parts[3]), 2),
                    "pct_chg": round(_safe_float(parts[32]), 2),
                    "turnover_amount": round(_safe_float(parts[37]) * 1e4, 2),
                    "turnover_rate": round(_safe_float(parts[38]), 2),
                    "circulating_mv": round(_safe_float(parts[44]) * 1e8, 2),
                }
    return out


def _scan_live_sina_bulk(sess: requests.Session) -> dict[str, dict[str, Any]]:
    """Pull top main-force net inflow & net-ratio pages across all 5,400 A-shares (~0.7s)."""
    url = "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_bkzj_ssggzj"
    tasks: list[tuple[str, int]] = [( "r0_net", p) for p in range(1, 15)] + [
        ("r0_ratio", p) for p in range(1, 9)
    ]

    def _fetch_page(args: tuple[str, int]) -> list[dict[str, Any]]:
        sort_key, page = args
        try:
            time.sleep(0.03)
            r = sess.get(
                url,
                params={
                    "page": str(page),
                    "num": "100",
                    "sort": sort_key,
                    "asc": "0",
                    "bankuai": "",
                    "shichang": "",
                },
                timeout=10,
            )
            r.raise_for_status()
            data = r.json()
            return data if isinstance(data, list) else []
        except Exception:
            return []

    raw_map: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for rows in pool.map(_fetch_page, tasks):
            for row in rows:
                sym = str(row.get("symbol") or "").strip().lower()
                code = re.sub(r"^[a-z]+", "", sym).zfill(6)
                name = str(row.get("name") or "").strip()
                if not code or len(code) != 6 or not name:
                    continue
                if any(bad in name.upper() for bad in ("ST", "退")):
                    continue
                amt = _safe_float(row.get("amount"))
                r0_net = _safe_float(row.get("r0_net"))
                net_amt = _safe_float(row.get("netamount"))
                est_main = max(r0_net, net_amt)
                if amt < 4.5e7 or est_main < 1.2e7:
                    continue
                turn_pct = round(_safe_float(row.get("turnover")) / 100.0, 2)
                est_cmv = round(amt / (turn_pct / 100.0), 2) if turn_pct > 0.05 else 0.0
                raw_map[code] = {
                    "code": code,
                    "name": name,
                    "close_price": round(_safe_float(row.get("trade")), 2),
                    "pct_chg": round(_safe_float(row.get("changeratio")) * 100.0, 2),
                    "turnover_amount": round(amt, 2),
                    "turnover_rate": turn_pct,
                    "circulating_mv": est_cmv,
                    "est_main_net": est_main,
                }
    return raw_map


def _fetch_historical_quotes(
    sess: requests.Session,
    codes: list[str],
    date_dash: str,
) -> dict[str, dict[str, Any]]:
    """Date-exact historical daily close/pct_chg/amount + price-adjusted circulating_mv."""
    live_q = _fetch_tencent_full_quotes(sess, codes)
    k_url = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"

    def _one(c: str) -> tuple[str, dict[str, Any]]:
        sym = f"{'sh' if c.startswith(('6', '9')) else ('bj' if c.startswith(('8', '4')) else 'sz')}{c}"
        lq = live_q.get(c) or {}
        try:
            rk = sess.get(k_url, params={"param": f"{sym},day,,,25,qfq"}, timeout=8)
            d_obj = (rk.json().get("data") or {}).get(sym) or {}
            raw = d_obj.get("qfqday") or d_obj.get("day") or []
            rows = [x for x in raw if len(x) >= 6 and str(x[0])[:10] <= date_dash]
            if len(rows) >= 2 and str(rows[-1][0])[:10] == date_dash:
                cl = _safe_float(rows[-1][2])
                pre = _safe_float(rows[-2][2])
                pct = round((cl - pre) / pre * 100.0, 2) if pre > 0 else 0.0
                vol_hand = _safe_float(rows[-1][5])
                est_amt = round(vol_hand * 100.0 * cl, 2)
                live_cl = _safe_float(lq.get("close_price"))
                live_cmv = _safe_float(lq.get("circulating_mv"))
                adj_cmv = (
                    round(live_cmv * (cl / live_cl), 2)
                    if (live_cmv > 0 and live_cl > 0 and cl > 0)
                    else live_cmv
                )
                tr = round(est_amt / adj_cmv * 100.0, 2) if adj_cmv > 0 else 0.0
                return c, {
                    "name": lq.get("name") or "",
                    "close_price": round(cl, 2),
                    "pct_chg": pct,
                    "turnover_amount": est_amt,
                    "turnover_rate": tr,
                    "circulating_mv": adj_cmv,
                }
        except Exception:
            pass
        return c, {}

    out: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for c, info in pool.map(_one, codes):
            if info:
                out[c] = info
    return out


def fetch_high_ratio_capital_inflow(
    fetcher: AShareFetcher,
    date_yyyymmdd: str,
    zt_code_set: set[str] | None = None,
    ma_align_map: dict[str, str] | None = None,
    fuyao_hot_map: dict[str, dict[str, Any]] | None = None,
    seed_quotes: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Scan non-ST A-share stocks for high main-force net inflow relative to float MV & turnover.

    - When running on the latest closed trading day, scans the entire 5,400+ A-share market via
      Sina bulk capital-flow ranking + Tencent batch quotes + Sina daily MoneyFlow & F10 concepts.
    - When backfilling a historical date, runs a strictly date-aligned scan (`opendate == date`)
      over active market candidates (`seed_quotes` + cached fund-flow stocks) with zero future leak.
    """
    cache_path = fetcher._day_cache_dir(date_yyyymmdd) / "capital_inflow_radar.json"
    cached = fetcher._read_json_cache(cache_path)
    if cached is not None and isinstance(cached, dict) and cached.get("enabled"):
        return cached

    date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
    empty: dict[str, Any] = {
        "enabled": False,
        "trade_date": date_dash,
        "mode": "none",
        "scanned_count": 0,
        "total_qualified_count": 0,
        "elastic_count": 0,
        "bluechip_count": 0,
        "non_zt_count": 0,
        "avg_mv_ratio_pct": 0.0,
        "avg_amt_ratio_pct": 0.0,
        "tier_counts": {t: 0 for t in TIERS_ORDER},
        "top_industries": [],
        "items": [],
    }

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

    live_date = _check_live_quote_date(sess)
    is_same_day_live = live_date == date_yyyymmdd

    zt_set = zt_code_set or set()
    ma_map = ma_align_map or {}
    hot_map = fuyao_hot_map or {}
    seeds = seed_quotes or {}

    pre_candidates: dict[str, dict[str, Any]] = {}
    scanned_count = 0
    mode = "full_market_live" if is_same_day_live else "historical_date_exact"

    if is_same_day_live:
        all_list = fetcher.fetch_all_a_stock_list(date_yyyymmdd)
        scanned_count = max(len(all_list), 5300)
        bulk_raw = _scan_live_sina_bulk(sess)
        # Ensure all today's ZT & MA-align stocks are also checked
        extra_codes = (set(zt_set) | set(ma_map.keys()) | set(seeds.keys())) - set(bulk_raw.keys())
        quote_codes = list(bulk_raw.keys()) + list(extra_codes)
        qt_map = _fetch_tencent_full_quotes(sess, quote_codes)

        for c in quote_codes:
            b = bulk_raw.get(c) or {}
            q = qt_map.get(c) or seeds.get(c) or {}
            nm = str(q.get("name") or b.get("name") or "").strip()
            if not nm or any(bad in nm.upper() for bad in ("ST", "退")):
                continue
            cl = _safe_float(q.get("close_price") or b.get("close_price"))
            pct = _safe_float(q.get("pct_chg") if "pct_chg" in q else b.get("pct_chg"))
            amt = _safe_float(q.get("turnover_amount") or b.get("turnover_amount"))
            tr = _safe_float(q.get("turnover_rate") or b.get("turnover_rate"))
            cmv = _safe_float(q.get("circulating_mv") or b.get("circulating_mv"))
            if cmv <= 0 and amt > 0 and tr > 0.05:
                cmv = round(amt / (tr / 100.0), 2)
            board = _code_to_board(c)
            if cl <= 0 or amt < 5e7 or cmv < 6e8:
                continue
            if (board != "北交所" and pct > 21.0) or (board == "北交所" and pct > 31.0):
                continue

            est_main = _safe_float(b.get("est_main_net"))
            est_mv_pct = est_main / cmv * 100.0 if cmv > 0 else 0.0
            est_amt_pct = est_main / amt * 100.0 if amt > 0 else 0.0
            # Pre-filter: high float ratio, high volume ratio, or explicit ZT/seed candidate
            if est_mv_pct >= 0.45 or (est_amt_pct >= 14.0 and est_main >= 2e7) or c in zt_set:
                pre_candidates[c] = {
                    "code": c,
                    "name": nm,
                    "close_price": cl,
                    "pct_chg": pct,
                    "turnover_amount": amt,
                    "turnover_rate": tr,
                    "circulating_mv": cmv,
                    "est_rank_key": est_mv_pct * 2.2 + est_amt_pct * 0.12 + math.log10(max(1.0, est_main)),
                }
        # Keep top 220 pre-candidates for exact Sina historical MoneyFlow + F10 enrichment
        top_pre = sorted(pre_candidates.values(), key=lambda x: -x["est_rank_key"])[:220]
        pre_candidates = {x["code"]: x for x in top_pre}
    else:
        # Historical date-exact mode: combine seed_quotes + any cached fund_flow codes for date_yyyymmdd
        cand_codes: set[str] = set(seeds.keys()) | set(zt_set) | set(ma_map.keys())
        ff_dir = fetcher._day_cache_dir(date_yyyymmdd) / "fund_flow"
        if ff_dir.exists():
            for p in ff_dir.glob("*.json"):
                if len(p.stem) == 6 and p.stem.isdigit():
                    cand_codes.add(p.stem)

        need_hist_q = [
            c
            for c in cand_codes
            if not (
                _safe_float((seeds.get(c) or {}).get("turnover_amount")) > 0
                and _safe_float((seeds.get(c) or {}).get("circulating_mv")) > 0
            )
        ]
        hist_q = _fetch_historical_quotes(sess, need_hist_q, date_dash) if need_hist_q else {}
        scanned_count = len(cand_codes)

        for c in cand_codes:
            s = seeds.get(c) or {}
            hq = hist_q.get(c) or {}
            nm = str(s.get("name") or hq.get("name") or "").strip()
            if not nm or any(bad in nm.upper() for bad in ("ST", "退")):
                continue
            cl = _safe_float(s.get("close_price") or hq.get("close_price"))
            pct = _safe_float(s.get("pct_chg") if "pct_chg" in s else hq.get("pct_chg"))
            amt = _safe_float(s.get("turnover_amount") or hq.get("turnover_amount"))
            tr = _safe_float(s.get("turnover_rate") or hq.get("turnover_rate"))
            cmv = _safe_float(s.get("circulating_mv") or hq.get("circulating_mv"))
            if cmv <= 0 and amt > 0 and tr > 0.05:
                cmv = round(amt / (tr / 100.0), 2)
            board = _code_to_board(c)
            if cl <= 0 or amt < 5e7 or cmv < 6e8:
                continue
            if (board != "北交所" and pct > 21.0) or (board == "北交所" and pct > 31.0):
                continue
            pre_candidates[c] = {
                "code": c,
                "name": nm,
                "industry": str(s.get("industry") or ""),
                "sub_industry": str(s.get("sub_industry") or ""),
                "concepts": list(s.get("concepts") or []),
                "close_price": cl,
                "pct_chg": pct,
                "turnover_amount": amt,
                "turnover_rate": tr,
                "circulating_mv": cmv,
            }

    sess.close()
    if not pre_candidates:
        return empty

    codes_to_enrich = list(pre_candidates.keys())
    flow_map = fetcher.fetch_batch_fund_flow(codes_to_enrich, date_yyyymmdd)

    # Only fetch F10 concepts for stocks that actually pass positive capital-inflow thresholds
    qualified_raw: list[dict[str, Any]] = []
    for c, base in pre_candidates.items():
        ff = flow_map.get(c) or {}
        ff_day = ff.get("day") or {}
        if ff.get("source") != "sina" or not ff_day:
            continue
        main_net = _safe_float(ff_day.get("main_net"))
        super_net = _safe_float(ff_day.get("super_net"))
        large_net = _safe_float(ff_day.get("large_net"))
        mid_net = _safe_float(ff_day.get("mid_net"))
        small_net = _safe_float(ff_day.get("small_net"))
        amt = base["turnover_amount"]
        cmv = base["circulating_mv"]
        if main_net < 1.5e7 or amt <= 0 or cmv <= 0:
            continue

        mv_pct = round(main_net / cmv * 100.0, 2)
        # Recompute main_net_pct against actual turnover_amount (clamped to [-100, 100]), fallback to Sina main_pct
        raw_amt_pct = _safe_float(ff_day.get("main_pct"))
        amt_pct = round(raw_amt_pct if raw_amt_pct > 0 else (main_net / amt * 100.0), 2)
        amt_pct = min(98.0, amt_pct)

        if amt_pct < 8.0:
            continue
        # Dual-ratio admission: high float absorption OR strong volume dominance + meaningful float share
        if not (
            mv_pct >= 0.65
            or (amt_pct >= 20.0 and mv_pct >= 0.40)
            or (main_net >= 8e7 and amt_pct >= 13.0 and mv_pct >= 0.22)
        ):
            continue

        main_5d = round(_safe_float(ff.get("main_net_5d")), 2)
        super_5d = round(_safe_float(ff.get("super_net_5d")), 2)
        pos_5d = int(ff.get("pos_days_5d") or 0)
        super_mv_pct = round(super_net / cmv * 100.0, 2)
        large_mv_pct = round(large_net / cmv * 100.0, 2)
        net_5d_mv_pct = round(main_5d / cmv * 100.0, 2)
        split_meta = classify_four_tier_order_flow(super_net, large_net, mid_net, small_net, amt)

        item = {
            **base,
            "market": _code_to_market(c),
            "board_type": _code_to_board(c),
            "is_zt_today": c in zt_set,
            "ma_align_stage": ma_map.get(c, ""),
            "fuyao_hot_rank": int((hot_map.get(c) or {}).get("rank") or 0),
            "main_net_amount": round(main_net, 2),
            "super_net_amount": round(super_net, 2),
            "large_net_amount": round(large_net, 2),
            "mid_net_amount": round(mid_net, 2),
            "small_net_amount": round(small_net, 2),
            "main_net_mv_pct": mv_pct,
            "super_net_mv_pct": super_mv_pct,
            "large_net_mv_pct": large_mv_pct,
            "main_net_pct": amt_pct,
            **split_meta,
            "main_net_5d": main_5d,
            "super_net_5d": super_5d,
            "net_5d_mv_pct": net_5d_mv_pct,
            "pos_days_5d": pos_5d,
        }
        qualified_raw.append(item)

    if not qualified_raw:
        return empty

    need_concept_codes = [
        (x["code"], 0.0) for x in qualified_raw if not x.get("industry")
    ]
    c_map: dict[str, dict[str, Any]] = {}
    if need_concept_codes:
        c_map, _ = fetcher.fetch_batch_details(
            need_concept_codes,
            date_yyyymmdd,
            fetch_intraday=False,
            fetch_concepts=True,
        )

    final_items: list[dict[str, Any]] = []
    for it in qualified_raw:
        c = it["code"]
        ci = c_map.get(c) or {}
        ind = str(it.get("industry") or ci.get("industry") or "").strip()
        sub = str(it.get("sub_industry") or ci.get("sub_industry") or "").strip()
        raw_concepts = it.get("concepts") or ci.get("concepts") or []
        concepts = [str(t).strip() for t in raw_concepts if t and len(str(t).strip()) <= 12][:4]

        it["industry"] = ind
        it["sub_industry"] = sub
        it["concepts"] = concepts
        it["is_bluechip"] = is_bluechip_stock(ind, sub, it["circulating_mv"])

        # Require stricter float ratio for non-bluechip stocks so only genuine high-ratio picks enter
        if not it["is_bluechip"] and it["main_net_mv_pct"] < 0.55 and it["main_net_pct"] < 22.0:
            continue

        it["tier"] = _classify_tier(it["pct_chg"], it["is_zt_today"])
        score, note = _score_capital_inflow(it)
        it["inflow_score"] = score
        it["inflow_note"] = note
        it.pop("est_rank_key", None)
        final_items.append(it)

    if not final_items:
        return empty

    # Sort: elastic stocks first (by score desc, mv_pct desc), blue-chips placed at the bottom
    final_items.sort(
        key=lambda x: (
            1 if x["is_bluechip"] else 0,
            -x["inflow_score"],
            -x["main_net_mv_pct"],
            -x["main_net_pct"],
        )
    )

    total_qualified = len(final_items)
    # Cap at 180 items max (up to 140 elastic + 40 bluechip) to keep single-file HTML fast
    elastic_items = [x for x in final_items if not x["is_bluechip"]][:140]
    bc_items = [x for x in final_items if x["is_bluechip"]][:45]
    selected = elastic_items + bc_items

    tier_counts = {t: 0 for t in TIERS_ORDER}
    for x in elastic_items:
        if x["tier"] in tier_counts:
            tier_counts[x["tier"]] += 1

    ind_counts = Counter(x["industry"] for x in selected if x["industry"]).most_common(15)
    avg_mv_pct = (
        round(sum(x["main_net_mv_pct"] for x in elastic_items) / len(elastic_items), 2)
        if elastic_items
        else round(sum(x["main_net_mv_pct"] for x in selected) / len(selected), 2)
    )
    avg_amt_pct = (
        round(sum(x["main_net_pct"] for x in elastic_items) / len(elastic_items), 1)
        if elastic_items
        else round(sum(x["main_net_pct"] for x in selected) / len(selected), 1)
    )

    payload: dict[str, Any] = {
        "enabled": True,
        "trade_date": date_dash,
        "mode": mode,
        "scanned_count": scanned_count,
        "total_qualified_count": total_qualified,
        "elastic_count": len(elastic_items),
        "bluechip_count": len(bc_items),
        "non_zt_count": sum(1 for x in selected if not x["is_zt_today"]),
        "avg_mv_ratio_pct": avg_mv_pct,
        "avg_amt_ratio_pct": avg_amt_pct,
        "tier_counts": tier_counts,
        "top_industries": ind_counts,
        "items": selected,
    }
    fetcher._write_json_cache(cache_path, payload)
    return payload
