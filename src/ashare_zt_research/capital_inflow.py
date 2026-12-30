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


def _fmt_short_yuan(val: float) -> str:
    v = abs(_safe_float(val))
    if v >= 1e8:
        return f"{v / 1e8:.2f}亿"
    if v >= 1e4:
        return f"{v / 1e4:.0f}万"
    return f"{v:.0f}元"


def _obj_get(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        v = obj.get(key, default)
    else:
        v = getattr(obj, key, default)
    return default if v is None else v


def _fetch_ci_k15_metrics(
    fetcher: AShareFetcher | None,
    codes: list[str],
    date_yyyymmdd: str,
) -> dict[str, dict[str, float]]:
    """Fetch & cache 15-day pre-cutoff daily OHLCV metrics (upper shadow, 5d/10d gain, 5d vol ratio)."""
    uniq = list(dict.fromkeys(str(c).zfill(6) for c in codes if c))
    if not uniq or not date_yyyymmdd or len(date_yyyymmdd) < 8:
        return {}

    date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
    cache_path = (
        fetcher._day_cache_dir(date_yyyymmdd) / "ci_k15_ohlc.json"
        if fetcher is not None
        else None
    )
    cached: dict[str, dict[str, float]] = {}
    if fetcher is not None and cache_path is not None:
        raw_cache = fetcher._read_json_cache(cache_path)
        if isinstance(raw_cache, dict):
            cached = {str(k).zfill(6): v for k, v in raw_cache.items() if isinstance(v, dict)}

    missing = [c for c in uniq if c not in cached]
    if not missing:
        return cached

    sess = requests.Session()
    sess.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
            ),
            "Referer": "https://gu.qq.com/",
        }
    )
    k_url = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"

    def _pull_one(c: str) -> tuple[str, dict[str, float]]:
        sym = f"{'sh' if c.startswith(('6', '9')) else ('bj' if c.startswith(('8', '4')) else 'sz')}{c}"
        try:
            rk = sess.get(k_url, params={"param": f"{sym},day,,,20,qfq"}, timeout=8)
            d_obj = (rk.json().get("data") or {}).get(sym) or {}
            raw = d_obj.get("qfqday") or d_obj.get("day") or []
            rows = [x for x in raw if len(x) >= 6 and str(x[0])[:10] <= date_dash]
            if len(rows) < 2:
                return c, {}
            op = _safe_float(rows[-1][1])
            cl = _safe_float(rows[-1][2])
            hi = _safe_float(rows[-1][3])
            lo = _safe_float(rows[-1][4])
            vol = _safe_float(rows[-1][5])
            pre = _safe_float(rows[-2][2])
            if pre <= 0 or cl <= 0:
                return c, {}
            open_pct = round((op - pre) / pre * 100.0, 2)
            high_pct = round((hi - pre) / pre * 100.0, 2)
            low_pct = round((lo - pre) / pre * 100.0, 2)
            upper_shadow_pct = round(max(0.0, (hi - cl) / pre * 100.0), 2)
            close_strength_pct = round(((cl - lo) / (hi - lo) * 100.0) if hi > lo else 100.0, 1)

            cl_3 = _safe_float(rows[-4][2]) if len(rows) >= 4 else pre
            cl_5 = _safe_float(rows[-6][2]) if len(rows) >= 6 else cl_3
            cl_10 = _safe_float(rows[-11][2]) if len(rows) >= 11 else cl_5
            gain_3d = round((cl / cl_3 - 1.0) * 100.0, 2) if cl_3 > 0 else 0.0
            gain_5d = round((cl / cl_5 - 1.0) * 100.0, 2) if cl_5 > 0 else gain_3d
            gain_10d = round((cl / cl_10 - 1.0) * 100.0, 2) if cl_10 > 0 else gain_5d

            prev_vols = [_safe_float(r[5]) for r in rows[-6:-1] if _safe_float(r[5]) > 0]
            avg_v5 = (sum(prev_vols) / len(prev_vols)) if prev_vols else 0.0
            vol_r5 = round(vol / avg_v5, 2) if avg_v5 > 0 else 1.0

            prev_pre = _safe_float(rows[-3][2]) if len(rows) >= 3 else 0.0
            prev_pct = round((pre - prev_pre) / prev_pre * 100.0, 2) if prev_pre > 0 else 0.0

            return c, {
                "open_pct": open_pct,
                "high_pct": high_pct,
                "low_pct": low_pct,
                "upper_shadow_pct": upper_shadow_pct,
                "close_strength_pct": close_strength_pct,
                "gain_3d_pct": gain_3d,
                "gain_5d_pct": gain_5d,
                "gain_10d_pct": gain_10d,
                "vol_ratio_5d": vol_r5,
                "prev_pct_chg": prev_pct,
            }
        except Exception:
            return c, {}

    with ThreadPoolExecutor(max_workers=8) as pool:
        for c, info in pool.map(_pull_one, missing):
            if info:
                cached[c] = info
    sess.close()

    if fetcher is not None and cache_path is not None and cached:
        fetcher._write_json_cache(cache_path, cached)
    return cached


def enrich_capital_inflow_dual_outlook(
    capital_inflow_radar: dict[str, Any] | None,
    *,
    fetcher: AShareFetcher | None = None,
    date_yyyymmdd: str = "",
    zt_stocks: list[Any] | None = None,
    zb_stocks: list[Any] | None = None,
    prev_zt_stocks: list[Any] | None = None,
    lhb_stocks: list[Any] | None = None,
    market_ma_stocks: list[Any] | None = None,
    counter_trend_resisters: dict[str, Any] | None = None,
    theme_clusters: list[Any] | None = None,
    policy_signals: list[Any] | None = None,
    fundamentals_map: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Evaluate every high-ratio capital inflow stock from TWO sides for T+1 trading:

    1. Upside Potential (`t1_potential_score`, `t1_potential_tags`, `t1_potential_summary`):
       Genuine multi-day institutional/super-large accumulation, MA4/MA3 or CYQ single-peak breakout,
       clean early limit-up lock or strong close near intraday high without overextension, theme/policy resonance.
    2. Next-Day T+1 Dump Risk (`t1_dump_risk_score`, `t1_dump_risk_tags`, `t1_dump_risk_summary`):
       Failed limit-up blow-outs (炸板套人), intraday spike-and-fade long upper shadows, one-day-tour (一日游)
       or high-frequency quant LHB seats, Lasa retail bag-holding, prior-4-day distribution + single-day bull trap,
       super-large order covert selling, multi-day parabolic overextension / TD9 Red 8-9 / severe anomaly redline,
       rotten late-session seals, or upcoming share unlocks / insider reductions.
    """
    if not capital_inflow_radar or not isinstance(capital_inflow_radar, dict):
        return capital_inflow_radar or {}
    items = capital_inflow_radar.get("items") or []
    if not items:
        return capital_inflow_radar

    zt_by_code = {str(_obj_get(s, "code", "")).zfill(6): s for s in (zt_stocks or []) if _obj_get(s, "code")}
    zb_by_code = {str(_obj_get(s, "code", "")).zfill(6): s for s in (zb_stocks or []) if _obj_get(s, "code")}
    pz_by_code = {str(_obj_get(s, "code", "")).zfill(6): s for s in (prev_zt_stocks or []) if _obj_get(s, "code")}
    lhb_by_code = {str(_obj_get(s, "code", "")).zfill(6): s for s in (lhb_stocks or []) if _obj_get(s, "code")}
    ma_by_code = {str(_obj_get(s, "code", "")).zfill(6): s for s in (market_ma_stocks or []) if _obj_get(s, "code")}
    ct_by_code = {
        str(_obj_get(x, "code", "")).zfill(6): x
        for x in ((counter_trend_resisters or {}).get("items") or [])
        if _obj_get(x, "code")
    }

    strong_theme_map: dict[str, Any] = {}
    for cl in theme_clusters or []:
        cnt = int(_obj_get(cl, "count", 0) or 0)
        verdict = str(_obj_get(cl, "ths_cross_verdict", "") or "")
        if cnt >= 2 or verdict in ("双源强共振", "同花顺领涨+净入", "双源资金共振"):
            cl_stocks = _obj_get(cl, "stocks", []) or []
            for st in cl_stocks:
                sc = str(_obj_get(st, "code", "")).zfill(6)
                if sc and sc not in strong_theme_map:
                    strong_theme_map[sc] = cl
            for sc in (_obj_get(cl, "codes", []) or []):
                sc6 = str(sc).zfill(6)
                if sc6 and sc6 not in strong_theme_map:
                    strong_theme_map[sc6] = cl

    policy_by_code: dict[str, list[str]] = {}
    policy_sectors: set[str] = set()
    for sig in policy_signals or []:
        sec_name = str(_obj_get(sig, "sector", "") or "").strip()
        if sec_name:
            policy_sectors.add(sec_name)
        for c in (_obj_get(sig, "matched_zt_codes", []) or []):
            c6 = str(c).zfill(6)
            if c6 and sec_name:
                policy_by_code.setdefault(c6, []).append(sec_name)

    codes = [str(it.get("code") or "").zfill(6) for it in items if it.get("code")]
    k15_map = _fetch_ci_k15_metrics(fetcher, codes, date_yyyymmdd)

    high_pot_cnt = 0
    caution_cnt = 0
    high_dump_cnt = 0

    f_map = fundamentals_map or {}

    for it in items:
        code = str(it.get("code") or "").zfill(6)
        f_prof = f_map.get(code) or {}
        if f_prof:
            it["fund_grade"] = f_prof.get("fund_grade", "")
            it["fund_badge"] = f_prof.get("fund_badge", "")
            it["fund_tone"] = f_prof.get("fund_tone", "gray")
            it["fund_score"] = f_prof.get("fund_score", 50.0)
            it["st_risk_flag"] = bool(f_prof.get("st_risk_flag"))
            it["fund_short"] = f_prof.get("fund_short", "")
        z = zt_by_code.get(code)
        zb = zb_by_code.get(code)
        pz = pz_by_code.get(code)
        lhb = lhb_by_code.get(code)
        ma = ma_by_code.get(code)
        ct = ct_by_code.get(code)
        k15 = k15_map.get(code) or {}

        is_bc = bool(it.get("is_bluechip"))
        is_zt = bool(it.get("is_zt_today") or z is not None)
        board_type = str(it.get("board_type") or "主板")
        industry = str(it.get("industry") or "")
        pct_chg = _safe_float(it.get("pct_chg"))
        mv_pct = _safe_float(it.get("main_net_mv_pct"))
        amt_pct = _safe_float(it.get("main_net_pct"))
        main_net = _safe_float(it.get("main_net_amount"))
        super_net = _safe_float(it.get("super_net_amount"))
        main_5d = _safe_float(it.get("main_net_5d"))
        net_5d_mv_pct = _safe_float(it.get("net_5d_mv_pct"))
        pos_5d = int(it.get("pos_days_5d") or 0)
        turnover_rate = _safe_float(it.get("turnover_rate"))

        high_pct = _safe_float(k15.get("high_pct"), pct_chg)
        upper_shadow_pct = _safe_float(k15.get("upper_shadow_pct"), 0.0)
        close_strength_pct = _safe_float(k15.get("close_strength_pct"), 80.0 if pct_chg >= 0 else 40.0)
        gain_5d_pct = _safe_float(k15.get("gain_5d_pct"), pct_chg)
        gain_10d_pct = _safe_float(k15.get("gain_10d_pct"), gain_5d_pct)
        vol_ratio_5d = _safe_float(
            k15.get("vol_ratio_5d"),
            _safe_float(_obj_get(ma, "vol_ratio_5d", _obj_get(z, "vol_ratio_5d", 1.0)), 1.0),
        )

        it["high_pct"] = round(high_pct, 2)
        it["upper_shadow_pct"] = round(upper_shadow_pct, 2)
        it["gain_5d_pct"] = round(gain_5d_pct, 2)
        it["gain_10d_pct"] = round(gain_10d_pct, 2)
        it["vol_ratio_5d"] = round(vol_ratio_5d, 2)

        order_split = str(it.get("order_split_tag") or _obj_get(z, "order_split_tag", "") or "")
        td9_cnt = int(it.get("td9_count") or _obj_get(z, "td9_count", 0) or 0)
        td9_lbl = str(it.get("td9_label") or _obj_get(z, "td9_label", "") or "")
        chip_tag = str(it.get("chip_peak_tag") or _obj_get(z, "chip_peak_tag", "") or "")
        conc_90 = _safe_float(it.get("chip_conc_90_pct") or _obj_get(z, "chip_conc_90_pct", 0.0))
        winner_pct = _safe_float(it.get("winner_pct") or _obj_get(z, "winner_pct", 0.0))
        ht_tag = str(it.get("huatai_tag") or _obj_get(z, "huatai_tag", "") or "")
        ma_stage = str(
            it.get("ma_align_stage")
            or _obj_get(ma, "ma_align_stage", "")
            or _obj_get(z, "ma_align_stage", "")
            or ""
        )
        if ma_stage == "未粘合":
            ma_stage = ""

        # ==================================================================
        # SIDE A: Next-Day Upside Potential (次日上涨潜力)
        # ==================================================================
        pot_score = min(28.0, 10.0 + mv_pct * 4.0 + max(0.0, amt_pct - 10.0) * 0.24)
        pot_tags: list[str] = []
        pot_reasons: list[str] = []

        # A1. Super-large order dominance & high float absorption purity
        if super_net > 0 and ("超大单主导" in order_split or (main_net > 0 and super_net >= 0.62 * main_net)) and amt_pct >= 18.0:
            pot_score += 13.0
            pot_tags.append("🐋超大单高纯度扫货")
            sp_ratio = min(100.0, super_net / max(1.0, main_net) * 100.0)
            pot_reasons.append(f"特大单主导净买+{_fmt_short_yuan(super_net)}(占主力{sp_ratio:.0f}%/净占成交{amt_pct:.1f}%)")
        elif mv_pct >= 2.0 and amt_pct >= 22.0:
            pot_score += 10.5
            pot_tags.append(f"💎高占流吃筹{mv_pct:.2f}%")
            pot_reasons.append(f"单日吃掉流通盘{mv_pct:.2f}%筹码(净占成交{amt_pct:.1f}%)")
        elif ("合力抢筹" in order_split or "大单主买" in order_split) and amt_pct >= 18.0:
            pot_score += 6.5
            pot_tags.append("🤝主力合力抢筹")
            pot_reasons.append(f"大小主力合力净买+{_fmt_short_yuan(main_net)}(净占{amt_pct:.1f}%)")

        # A2. Multi-day sustained accumulation (not a one-day pulse)
        if pos_5d >= 4 and net_5d_mv_pct >= 1.4 and main_5d >= main_net * 1.02:
            pot_score += 14.0
            pot_tags.append(f"📈5日{pos_5d}天持续建仓")
            pot_reasons.append(f"近5日{pos_5d}天连续净入+{_fmt_short_yuan(main_5d)}(占流{net_5d_mv_pct:.2f}%)，非一日游脉冲")
        elif pos_5d >= 3 and net_5d_mv_pct >= 0.85 and main_5d >= main_net * 0.85:
            pot_score += 9.5
            pot_tags.append(f"📈5日{pos_5d}天吸筹")
            pot_reasons.append(f"近5日{pos_5d}天持续净入累计+{_fmt_short_yuan(main_5d)}，波段底仓扎实")

        # A3. Intraday closing tape strength & non-overextended position
        if is_zt and z is not None:
            c_boards = int(_obj_get(z, "consecutive_boards", 1) or 1)
            b_cnt = int(_obj_get(z, "break_count", 0) or 0)
            s_mv = _safe_float(_obj_get(z, "seal_to_mv_pct", 0.0))
            s_trend = str(_obj_get(z, "seal_trend_tag", "") or "")
            s_pat = str(_obj_get(z, "seal_pattern", "") or "")
            f_time = str(_obj_get(z, "first_seal_time", "") or "")
            if c_boards <= 2 and b_cnt == 0 and f_time < "14:00:00" and (s_mv >= 0.55 or s_trend in ("🔥持续加单", "🔒稳固锁板")):
                pot_score += 15.0
                pot_tags.append(f"🔒{c_boards}板零炸强封")
                pot_reasons.append(f"{c_boards}板早/中盘零炸板强封({s_pat or '稳封'}，封单占流{s_mv:.2f}%)")
            elif c_boards == 3 and b_cnt <= 1 and s_mv >= 0.45 and "撤单" not in s_trend:
                pot_score += 10.5
                pot_tags.append("🔥3连板卡位锁筹")
                pot_reasons.append(f"3连板晋级封单占流{s_mv:.2f}%，身位卡位清晰")
            elif b_cnt == 0 and f_time < "14:25:00" and "撤单" not in s_trend:
                pot_score += 8.0
                pot_tags.append("🔒封板稳固")
                pot_reasons.append("日内封板未炸，盘口锁筹良好")
        elif not is_zt and zb is None:
            if 0.8 <= pct_chg <= 7.5 and upper_shadow_pct <= 1.2 and close_strength_pct >= 78.0 and gain_10d_pct <= 18.0:
                pot_score += 13.5
                pot_tags.append("🚀日高附近强收")
                pot_reasons.append(f"收盘贴近日内高点(上影仅{upper_shadow_pct:.1f}%)且10日仅{gain_10d_pct:+.1f}%未透支")
            elif -1.5 <= pct_chg < 3.0 and upper_shadow_pct <= 1.6 and gain_10d_pct <= 10.0 and mv_pct >= 0.70:
                pot_score += 11.5
                pot_tags.append("🧲低位暗吸安全垫厚")
                pot_reasons.append(f"涨幅温和({pct_chg:+.2f}%)、10日仅{gain_10d_pct:+.1f}%，主力低位暗中吃筹")

        # A4. Technical structure: MA4/MA3 convergence, CYQ single-peak, TD9 green dip
        if ma_stage in ("四线合一·刚突破", "三线合一·刚突破"):
            pot_score += 12.5
            pot_tags.append(f"🧲{ma_stage[:4]}突破")
            pot_reasons.append(f"日K形成{ma_stage}向上发散形态")
        elif ma_stage in ("四线合一·紧密粘合", "三线合一·紧密粘合"):
            pot_score += 8.5
            pot_tags.append(f"🧲{ma_stage[:4]}蓄势")
            pot_reasons.append(f"处于{ma_stage}变盘窗口获资金抢先布局")

        if chip_tag in ("⛰️低位单峰突破", "🔒筹码单峰锁仓") or (0 < conc_90 <= 13.5 and winner_pct >= 75.0 and gain_10d_pct <= 22.0):
            pot_score += 9.5
            pot_tags.append(f"⛰️筹码单峰({conc_90:.1f}%)")
            pot_reasons.append(f"90%筹码集中度{conc_90:.1f}%且获利盘{winner_pct:.0f}%，上方套牢阻力轻")

        if td9_cnt <= -6:
            pot_score += 7.5
            pot_tags.append(f"💎九转{td9_lbl}低吸")
            pot_reasons.append(f"神奇九转{td9_lbl}回调企稳节点获大资金承接")

        # A5. LHB Institutional / Top Pattern Hot-Money / Northbound Lock-up
        if lhb is not None:
            inst_net = _safe_float(_obj_get(lhb, "inst_net_amount", 0.0))
            north_net = _safe_float(_obj_get(lhb, "north_net_amount", 0.0))
            hps = _obj_get(lhb, "hot_money_profiles", []) or []
            top_hm = [
                str(_obj_get(h, "tag", ""))
                for h in hps
                if _obj_get(h, "style_type") in ("顶级格局游资", "龙头接力游资") and _obj_get(h, "tag")
            ]
            if inst_net >= 1.5e7:
                pot_score += 16.0
                pot_tags.append(f"🏛️机构净买+{_fmt_short_yuan(inst_net)}")
                pot_reasons.append(f"龙虎榜机构席位大额净买+{_fmt_short_yuan(inst_net)}锁仓")
            elif top_hm:
                pot_score += 11.5
                pot_tags.append(f"👑{top_hm[0]}主买")
                pot_reasons.append(f"获知名格局/接力游资({'·'.join(top_hm[:2])})进场主封")
            if north_net >= 1.5e7:
                pot_score += 7.0
                pot_tags.append(f"🌏北向+{_fmt_short_yuan(north_net)}")
                pot_reasons.append(f"北向资金同步净买+{_fmt_short_yuan(north_net)}")

        # A6. Core Theme / Official Policy / Huatai Research / Counter-Trend Survivor
        cl = strong_theme_map.get(code)
        ths_led = list(_obj_get(z, "ths_led_boards", []) or []) if z is not None else []
        if cl is not None or ths_led:
            pot_score += 8.0
            th_name = str(_obj_get(cl, "theme", "") or (ths_led[0] if ths_led else "核心主线"))
            pot_tags.append(f"🔥主线:{th_name[:6]}")
            pot_reasons.append(f"属当日强势主线「{th_name}」资金集群核心")

        pol_hits = list(policy_by_code.get(code) or [])
        if not pol_hits and industry and industry in policy_sectors:
            pol_hits = [industry]
        if pol_hits:
            pot_score += 5.5
            pot_tags.append(f"📜政策:{pol_hits[0][:6]}")
            pot_reasons.append(f"受益当期「{pol_hits[0]}」政策催化")

        if ht_tag:
            pot_score += 6.5
            pot_tags.append(ht_tag)
            pot_reasons.append(f"获{ht_tag.lstrip('🏛️🌟📑🔥')}投研逻辑共振")

        if ct is not None:
            ex_pct = _safe_float(_obj_get(ct, "excess_pct", 0.0))
            ws_name = str(_obj_get(ct, "weak_sector", "") or "")
            pot_score += 7.5
            pot_tags.append(f"🛡️分歧活口+{ex_pct:.1f}%")
            pot_reasons.append(f"在近期强势赛道「{ws_name}」单日回调中逆势走强")

        # A7. Company Fundamental Support (绩优高增 / 低估绩优 / 扭亏改善)
        f_grade = str(f_prof.get("fund_grade") or "")
        if f_grade in ("high_growth", "value_quality"):
            pot_score += 7.0
            pot_tags.append(str(f_prof.get("fund_badge") or "🌟绩优基本面"))
            pot_reasons.append(f"基本面扎实({f_prof.get('fund_short')})，具备中线资金锁仓安全垫")
        elif f_grade == "improving":
            pot_score += 3.5
            pot_tags.append(str(f_prof.get("fund_badge") or "📈盈利增长"))

        if not pot_reasons:
            pot_reasons.append(f"当日主力净入+{_fmt_short_yuan(main_net)}(占流{mv_pct:.2f}%/净占{amt_pct:.1f}%)主动建仓")

        pot_score = round(max(20.0, min(97.0, pot_score)), 1)

        # ==================================================================
        # SIDE B: Next-Day T+1 Dump / Bull-Trap Risk (次日砸盘风险)
        # ==================================================================
        risk_score = 8.0
        risk_tags: list[str] = []
        risk_reasons: list[str] = []

        # B1. Intraday failed limit-up blow-out (炸板未封) or long upper shadow trap (冲高回落套人)
        if zb is not None and not is_zt:
            zb_bc = int(_obj_get(zb, "break_count", 1) or 1)
            zb_ft = str(_obj_get(zb, "first_seal_time", "") or "")[:5]
            risk_score += 42.0
            risk_tags.append(f"💥触板炸板未封({zb_bc}次)")
            risk_reasons.append(f"盘中曾触涨停({zb_ft or '冲板'})但炸板回落收{pct_chg:+.2f}%，打板与追高买盘日内被套，次日竞价极易触发止损砸盘")
        elif not is_zt:
            if upper_shadow_pct >= 4.2:
                risk_score += 35.0
                risk_tags.append(f"🕯️冲高回落长上影{upper_shadow_pct:.1f}%")
                risk_reasons.append(f"盘中最高冲至{high_pct:+.1f}%后回落收{pct_chg:+.1f}%(上影{upper_shadow_pct:.1f}%)，日内追高资金全线浮亏，次日解套抛压重")
            elif upper_shadow_pct >= 2.5:
                risk_score += 23.0
                risk_tags.append(f"🕯️冲高受阻上影{upper_shadow_pct:.1f}%")
                risk_reasons.append(f"日内冲高{high_pct:+.1f}%受阻留{upper_shadow_pct:.1f}%上影线，上方兑现抛压显现")

            high_unsealed = (
                (board_type in ("创业板", "科创板") and pct_chg >= 11.5)
                or (board_type == "北交所" and pct_chg >= 15.0)
                or (board_type == "主板" and pct_chg >= 7.2)
            )
            if high_unsealed:
                risk_score += 17.0
                risk_tags.append(f"⚠️大涨{pct_chg:+.1f}%未封板")
                risk_reasons.append(f"大涨{pct_chg:+.1f}%消耗大量买盘却未封死涨停，次日缺乏封单溢价保护易冲高回吐")

        # B2. LHB One-Day-Tour (一日游) seats, High-Frequency Quant T+0/T+1 dump, Inst selling, Lasa retail
        if lhb is not None:
            inst_net = _safe_float(_obj_get(lhb, "inst_net_amount", 0.0))
            lasa_pct = _safe_float(_obj_get(lhb, "lasa_buy_ratio_pct", 0.0))
            verdict = str(_obj_get(lhb, "chip_verdict", "") or "")
            buy_seats = _obj_get(lhb, "buy_seats", []) or []

            one_day_tags: list[str] = []
            quant_buy = 0.0
            for st in buy_seats:
                st_style = str(_obj_get(st, "style_type", "") or "")
                st_role = str(_obj_get(st, "role", "") or "")
                st_net = _safe_float(_obj_get(st, "net_amount", 0.0))
                st_buy = _safe_float(_obj_get(st, "buy_amount", 0.0))
                st_tag = str(_obj_get(st, "tag", "") or _obj_get(st, "name", "") or "")
                if st_style == "一日游警惕" and st_net > 5e6:
                    if st_tag and st_tag not in one_day_tags:
                        one_day_tags.append(st_tag)
                if st_style == "量化通道" or st_role == "量化":
                    quant_buy += max(0.0, st_buy)

            if one_day_tags or "一日游" in verdict:
                od_lbl = "·".join(one_day_tags[:2]) if one_day_tags else ""
                risk_score += 34.0
                risk_tags.append(f"🔪一日游主买({od_lbl})" if od_lbl else "🔪一日游席位主买")
                risk_reasons.append(f"龙虎榜买席出现典型一日游席位({od_lbl or '短线快进快出席位'})，次日开盘或冲高砸盘兑现率极高")

            if ("量化" in verdict or quant_buy >= 2.5e7) and inst_net < 1.5e7:
                risk_score += 21.0
                risk_tags.append("🤖量化席位博弈(防做T)")
                risk_reasons.append("龙虎榜含高频量化通道席位主买且缺机构锁仓，次日易遭程序化冲高反手砸盘")

            if inst_net <= -1.8e7:
                risk_score += 24.0
                risk_tags.append(f"🏦机构逢高派发(-{_fmt_short_yuan(abs(inst_net))})")
                risk_reasons.append(f"短线资金抢筹同时机构席位净卖出{_fmt_short_yuan(abs(inst_net))}，大资金借活跃度兑现")

            if lasa_pct >= 22.0 or "散户接盘" in verdict:
                risk_score += 25.0
                risk_tags.append(f"👥拉萨散户扎堆({lasa_pct:.0f}%)")
                risk_reasons.append(f"东财拉萨散户席位买盘占比达{lasa_pct:.1f}%，散户跟风重、次日承接脆弱")

        # B3. Limit-up rotten seal / late sneak attack / thin or retreating seal orders
        if is_zt and z is not None:
            b_cnt = int(_obj_get(z, "break_count", 0) or 0)
            s_pat = str(_obj_get(z, "seal_pattern", "") or "")
            s_sess = str(_obj_get(z, "seal_session", "") or "")
            f_time = str(_obj_get(z, "first_seal_time", "") or "")
            s_mv = _safe_float(_obj_get(z, "seal_to_mv_pct", 0.0))
            s_trend = str(_obj_get(z, "seal_trend_tag", "") or "")

            if b_cnt >= 2 or "烂板" in s_pat:
                risk_score += 21.0
                risk_tags.append(f"🔓烂板分歧(炸{b_cnt}次)")
                risk_reasons.append(f"日内反复炸板{b_cnt}次分歧显著，场内短线获利浮筹次日竞价兑现压力大")
            if "尾盘" in s_sess or f_time >= "14:30:00":
                risk_score += 20.0
                risk_tags.append(f"🕒尾盘偷袭板({f_time[:5]})")
                risk_reasons.append(f"{f_time[:5]}尾盘抢筹偷袭封板，未经历全天抛压换手检验，次日易低开一日游")
            if 0.0 <= s_mv < 0.20:
                risk_score += 15.0
                risk_tags.append(f"⚠️收盘封单薄({s_mv:.2f}%)")
                risk_reasons.append(f"收盘封单仅占流通盘{s_mv:.2f}%，隔夜锁仓安全垫偏薄")
            elif "撤单" in s_trend and s_mv < 0.45:
                risk_score += 11.0
                risk_tags.append(f"⚠️封单回落(剩{s_mv:.2f}%)")
                risk_reasons.append(f"盘中封单有所回落，收盘封单占流{s_mv:.2f}%，次日需观察竞价承接")

        # B4. Short-term parabolic overextension / High-board anomaly redline / TD9 Red 8-9 / Streak break
        if z is not None:
            anom_stage = str(_obj_get(z, "anomaly_control_stage", "") or "")
            safe_cap = _obj_get(z, "next_day_safe_gain_pct", None)
            c_boards = int(_obj_get(z, "consecutive_boards", 1) or 1)
            if anom_stage in ("已触严重异动", "强控异动区"):
                risk_score += 27.0
                risk_tags.append(f"🚦{anom_stage}")
                cap_txt = f"(明日压异动上限{float(safe_cap):+.1f}%)" if safe_cap is not None else ""
                risk_reasons.append(f"已处{anom_stage}{cap_txt}，监管异动红线下活跃资金极易集中抢跑兑现")
            if c_boards >= 4:
                risk_score += 22.0
                risk_tags.append(f"🏔️{c_boards}连板高标博弈")
                risk_reasons.append(f"已连续{c_boards}板累积获利盘丰厚，高位一旦接力断层易出现巨震核按钮")

        if pz is not None and not bool(_obj_get(pz, "promoted_today", False)) and not is_zt:
            y_boards = int(_obj_get(pz, "yesterday_boards", 1) or 1)
            risk_score += 18.0
            risk_tags.append(f"⚠️昨{y_boards}板今日断板")
            risk_reasons.append(f"昨日{y_boards}连板今日断板换手({pct_chg:+.2f}%)，属高位分歧承接，需防次日反包失败补跌")

        pre_gain_9d = ((1.0 + gain_10d_pct / 100.0) / max(0.2, 1.0 + pct_chg / 100.0) - 1.0) * 100.0
        is_wide_limit = board_type in ("创业板", "科创板", "北交所")
        severe_10d_thr = 44.0 if is_wide_limit else 34.0
        mod_10d_thr = 30.0 if is_wide_limit else 24.0
        if pre_gain_9d >= 14.0 and (gain_10d_pct >= severe_10d_thr or gain_5d_pct >= (32.0 if is_wide_limit else 24.0)):
            risk_score += 25.0
            risk_tags.append(f"⛰️短期暴涨+{max(gain_10d_pct, gain_5d_pct):.0f}%")
            risk_reasons.append(f"近5日{gain_5d_pct:+.1f}%/近10日{gain_10d_pct:+.1f}%累积涨幅巨大，底部获利筹码随时集中兑现")
        elif pre_gain_9d >= 12.0 and (gain_10d_pct >= mod_10d_thr or gain_5d_pct >= (23.0 if is_wide_limit else 18.0)):
            risk_score += 15.0
            risk_tags.append(f"⛰️10日累涨+{max(gain_10d_pct, gain_5d_pct):.0f}%")
            risk_reasons.append(f"近5日{gain_5d_pct:+.1f}%/近10日{gain_10d_pct:+.1f}%位置偏高，追高盈亏比收敛")

        if td9_cnt >= 8:
            risk_score += 16.0
            risk_tags.append(f"🔥九转{td9_lbl}衰竭预警")
            risk_reasons.append(f"日K触发神奇九转{td9_lbl}短线买力衰竭信号，次日冲高分歧回吐概率上升")

        if chip_tag == "🏔️高位筹码松动" or (conc_90 >= 22.0 and gain_10d_pct >= 18.0):
            risk_score += 13.0
            risk_tags.append("🏔️底仓筹码发散")
            risk_reasons.append(f"90%筹码集中度发散至{conc_90:.1f}%，低位获利筹码有向高位派发迹象")

        # B5. Prior 4-day heavy outflow + single-day bull trap / Super-large covert selling / Extreme turnover
        prev_4d_net = main_5d - main_net
        if prev_4d_net < -max(2.5e7, main_net * 0.65) and pos_5d <= 1:
            risk_score += 22.0
            risk_tags.append("🪤前4日出货·单日脉冲")
            risk_reasons.append(f"前4日主力累计净流出{_fmt_short_yuan(abs(prev_4d_net))}，仅今日单天回流(5日仅{pos_5d}天净入)，谨防反抽诱多一日游")
        elif pos_5d <= 1 and main_5d < 0:
            risk_score += 14.0
            risk_tags.append("⚠️5日累计仍净流出")
            risk_reasons.append(f"近5日仅{pos_5d}天净入且5日累计仍净流出{_fmt_short_yuan(abs(main_5d))}，资金持续性存疑")

        if super_net < -5e6 or "超大单出" in order_split or "散户接" in order_split:
            risk_score += 23.0
            risk_tags.append("🐋超大单暗出·拆单护盘")
            risk_reasons.append(f"主力表面净入但特大单实际净流出{_fmt_short_yuan(abs(super_net))}，存在大资金借拉升拆单派发嫌疑")

        tr_high = 28.0 if board_type in ("创业板", "科创板", "北交所") else 20.0
        if turnover_rate >= tr_high:
            risk_score += 16.0
            risk_tags.append(f"🌪️高换手巨震({turnover_rate:.1f}%)")
            risk_reasons.append(f"当日换手率高达{turnover_rate:.1f}%，筹码剧烈换手后次日若量能不济易遭获利盘砸盘")
        if not is_zt and vol_ratio_5d >= 2.8 and pct_chg < 2.8:
            risk_score += 18.0
            risk_tags.append(f"📊放量滞涨({vol_ratio_5d:.1f}x)")
            risk_reasons.append(f"放量至5日均量{vol_ratio_5d:.1f}倍但仅涨{pct_chg:+.2f}%，上方潜伏抛压沉重")

        # B6. Hard F10 share unlock / insider reduction & financial delisting *ST redline landmines
        if z is not None and (bool(_obj_get(z, "unlock_warning", False)) or bool(_obj_get(z, "reduce_warning", False))):
            risk_score += 30.0
            risk_tags.append("💣解禁/减持排雷预警")
            risk_reasons.append("存在近期大额限售解禁或股东减持计划公告，严防大资金拉高掩护出货")

        if bool(f_prof.get("st_risk_flag")):
            risk_score += 22.0
            risk_tags.append("🚨微收亏损防年报ST")
            risk_reasons.append(str(f_prof.get("st_risk_note") or "营收低于退市新规红线且亏损，警惕年报业绩预告*ST风险"))
        elif f_grade == "loss" and _safe_float(f_prof.get("profit_yoy_pct"), 0.0) <= -70.0:
            risk_score += 8.0
            risk_tags.append("⚠️业绩大亏纯博弈")
            risk_reasons.append(f"财报亏损扩大({f_prof.get('fund_short')})，缺乏业绩支撑属纯资金情绪博弈")

        risk_score = round(max(8.0, min(97.0, risk_score)), 1)
        net_edge = round(pot_score - risk_score * 0.78, 1)

        # Dual verdict classification & actionable T+1 stance
        if is_bc:
            if risk_score >= 38.0:
                v_code = "high_dump_risk"
                v_label = "🚨警惕次日兑现"
                action_hint = "权重脉冲防回吐，不追高"
                high_dump_cnt += 1
            else:
                v_code = "steady_bluechip"
                v_label = "🏛️权重稳健慢涨"
                action_hint = "大盘蓝筹稳健配置，不宜追涨博连板"
        else:
            if risk_score >= 36.0 or (risk_score >= 31.0 and risk_score > pot_score):
                v_code = "high_dump_risk"
                v_label = "🚨警惕次日砸盘"
                action_hint = "严禁次日追高，持仓逢冲高优先兑现防核"
                high_dump_cnt += 1
            elif pot_score >= 56.0 and risk_score <= 21.0:
                v_code = "high_potential"
                v_label = "🚀次日高潜力"
                action_hint = "真建仓/强锁仓结构，关注次日分歧低吸或强势延续"
                high_pot_cnt += 1
            else:
                v_code = "potential_with_caution"
                v_label = "⚖️有潜力·防分歧"
                action_hint = "有资金逻辑但含分歧因子，只低吸承接不追高"
                caution_cnt += 1

        if not risk_reasons:
            if is_zt:
                risk_reasons.append("今日封板与资金结构健康，次日重点观察高开溢价时的换手承接力度，忌盲目顶一字")
            else:
                risk_reasons.append("日内无长上影/炸板/一日游异动，次日重点关注量能延续性与5日均线支撑")

        it["t1_potential_score"] = pot_score
        it["t1_dump_risk_score"] = risk_score
        it["t1_net_edge"] = net_edge
        it["t1_verdict_code"] = v_code
        it["t1_verdict_label"] = v_label
        it["t1_potential_tags"] = pot_tags[:4]
        it["t1_dump_risk_tags"] = risk_tags[:4]
        it["t1_potential_summary"] = "；".join(pot_reasons[:3])
        it["t1_dump_risk_summary"] = "；".join(risk_reasons[:3])
        it["t1_action_hint"] = action_hint

    capital_inflow_radar["dual_outlook_enabled"] = True
    capital_inflow_radar["high_potential_count"] = high_pot_cnt
    capital_inflow_radar["caution_count"] = caution_cnt
    capital_inflow_radar["high_dump_risk_count"] = high_dump_cnt
    return capital_inflow_radar
