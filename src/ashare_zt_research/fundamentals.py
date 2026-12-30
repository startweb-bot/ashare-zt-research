"""Full-report company fundamental data fetcher, valuation normalizer & 7-tier quality/risk grader.

Enriches EVERY visible stock across all 11 tabs of the daily research report (not just limit-up stocks)
with official disclosed financial statements (zero future leakage via `NOTICE_DATE <= trade_date`),
earnings forecasts (`业绩预告`), live/date-adjusted valuation (`PE-TTM`, `PE动态`, `PB`, `总市值`), and
2024–2026 A-share Financial Delisting `*ST` Redline screening (`主板年化营收<3亿+亏损` / `双创年化营收<1亿+亏损` / `净资产≤0`).

Seven Fundamental Grades (`fund_grade` -> `fund_badge`):
  1. `high_growth`   -> `🌟绩优高增` (tone=`up`):    规模化盈利 + 归母净利/营收高增或预增≥35%，且扣非为正
  2. `value_quality` -> `💎低估绩优` (tone=`blue`):  规模化盈利 + 低估值(PE-TTM≤22或低PB高ROE) + 业绩稳健
  3. `improving`     -> `📈盈利增长` (tone=`blue`):  盈利且净利同比正增长 / 扭亏为盈 / 环比显著改善
  4. `steady`        -> `⚖️盈利稳健` (tone=`gray`):  持续盈利、波动温和、无退市与扣非亏损隐患
  5. `weak`          -> `📉业绩承压` / `📉扣非亏损` (tone=`amber`): 表面微利但扣非实亏，或净利同比下滑≥25% / 预减
  6. `loss`          -> `⚠️业绩亏损` (tone=`amber`): 最新财报归母净利为负或预告亏损（偏题材/流动性博弈）
  7. `st_risk`       -> `🚨微收防ST` (tone=`down`):  亏损且年化营收触及退市新规红线(主板<3亿/双创<1亿)或每股净资产≤0
"""

from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

import requests

if TYPE_CHECKING:
    from .fetcher import AShareFetcher


def _safe_float(v: Any, default: float | None = None) -> float | None:
    try:
        if v is None or v == "" or v == "-":
            return default
        f = float(v)
        return default if (math.isnan(f) or math.isinf(f)) else f
    except Exception:
        return default


def _fmt_yuan_short(val: float | None) -> str:
    if val is None:
        return "—"
    v = abs(val)
    sign = "-" if val < 0 else ("+" if val > 0 else "")
    if v >= 1e8:
        return f"{sign}{v / 1e8:.2f}亿"
    if v >= 1e4:
        return f"{sign}{v / 1e4:.0f}万"
    return f"{sign}{v:.0f}元"


def _fmt_rev_short(val: float | None) -> str:
    if val is None or val <= 0:
        return "—"
    if val >= 1e8:
        return f"{val / 1e8:.2f}亿"
    if val >= 1e4:
        return f"{val / 1e4:.0f}万"
    return f"{val:.0f}元"


def _code_to_board(code: str) -> str:
    c = str(code).zfill(6)
    if c.startswith(("688", "689")):
        return "科创板"
    if c.startswith(("300", "301")):
        return "创业板"
    if c.startswith(("8", "4", "92")):
        return "北交所"
    return "主板"


def _short_period_label(datatype: str, qdate: str) -> str:
    dt = str(datatype or "").replace(" ", "").replace("年", "")
    if dt:
        return dt[-5:] if len(dt) > 5 else dt
    qd = str(qdate or "").strip()
    return qd or "最新期"


def _annualize_revenue(rev: float | None, qdate: str, datatype: str) -> float:
    if rev is None or rev <= 0:
        return 0.0
    tag = (str(qdate or "") + " " + str(datatype or "")).upper()
    if "Q1" in tag or "一季" in tag:
        return rev * 4.0
    if "Q2" in tag or "中报" in tag or "半年" in tag:
        return rev * 2.05
    if "Q3" in tag or "三季" in tag:
        return rev * 1.36
    return rev


def _fetch_batch_em_financials(
    sess: requests.Session,
    codes: list[str],
    date_dash: str,
) -> dict[str, dict[str, Any]]:
    """Batch-fetch latest disclosed financial report per stock (`NOTICE_DATE <= date_dash`)."""
    uniq = list(dict.fromkeys(str(c).zfill(6) for c in codes if c and len(str(c).zfill(6)) == 6))
    if not uniq:
        return {}

    min_year = max(2023, int(date_dash[:4]) - 1)
    min_rep = f"{min_year}-06-30"
    url = "https://datacenter-web.eastmoney.com/api/data/v1/get"
    cols = (
        "SECURITY_CODE,SECURITY_NAME_ABBR,REPORTDATE,QDATE,DATATYPE,NOTICE_DATE,"
        "BASIC_EPS,DEDUCT_BASIC_EPS,TOTAL_OPERATE_INCOME,YSTZ,YSHZ,"
        "PARENT_NETPROFIT,SJLTZ,SJLHZ,WEIGHTAVG_ROE,XSMLL,MGJYXJJE,BPS"
    )
    batches = [uniq[i : i + 75] for i in range(0, len(uniq), 75)]

    def _pull_batch(batch: list[str]) -> list[dict[str, Any]]:
        in_clause = ",".join(f'"{c}"' for c in batch)
        flt = f"(SECURITY_CODE in ({in_clause}))(REPORTDATE>='{min_rep}')(NOTICE_DATE<='{date_dash}')"
        try:
            r = sess.get(
                url,
                params={
                    "reportName": "RPT_LICO_FN_CPD",
                    "columns": cols,
                    "filter": flt,
                    "pageNumber": "1",
                    "pageSize": "500",
                    "sortColumns": "REPORTDATE,NOTICE_DATE",
                    "sortTypes": "-1,-1",
                },
                timeout=10,
            )
            r.raise_for_status()
            return (r.json().get("result") or {}).get("data") or []
        except Exception:
            return []

    out: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for rows in pool.map(_pull_batch, batches):
            for row in rows:
                c = str(row.get("SECURITY_CODE") or "").zfill(6)
                if not c or len(c) != 6:
                    continue
                rep_d = str(row.get("REPORTDATE") or "")[:10]
                prev = out.get(c)
                if prev is not None and str(prev.get("report_date") or "") >= rep_d:
                    continue
                out[c] = {
                    "report_date": rep_d,
                    "qdate": str(row.get("QDATE") or ""),
                    "report_type": str(row.get("DATATYPE") or "").strip(),
                    "notice_date": str(row.get("NOTICE_DATE") or "")[:10],
                    "total_revenue": _safe_float(row.get("TOTAL_OPERATE_INCOME")),
                    "revenue_yoy_pct": _safe_float(row.get("YSTZ")),
                    "revenue_qoq_pct": _safe_float(row.get("YSHZ")),
                    "net_profit": _safe_float(row.get("PARENT_NETPROFIT")),
                    "profit_yoy_pct": _safe_float(row.get("SJLTZ")),
                    "profit_qoq_pct": _safe_float(row.get("SJLHZ")),
                    "basic_eps": _safe_float(row.get("BASIC_EPS")),
                    "deduct_eps": _safe_float(row.get("DEDUCT_BASIC_EPS")),
                    "roe_pct": _safe_float(row.get("WEIGHTAVG_ROE")),
                    "gross_margin_pct": _safe_float(row.get("XSMLL")),
                    "ocf_per_share": _safe_float(row.get("MGJYXJJE")),
                    "bps": _safe_float(row.get("BPS")),
                }
    return out


def _fetch_recent_earnings_forecasts(
    sess: requests.Session,
    date_dash: str,
) -> dict[str, dict[str, Any]]:
    """Fetch latest earnings forecasts (`RPT_PUBLIC_OP_PREDICT`) disclosed within 150 days up to `date_dash`."""
    try:
        end_dt = datetime.strptime(date_dash, "%Y-%m-%d")
    except Exception:
        return {}
    start_dash = (end_dt - timedelta(days=150)).strftime("%Y-%m-%d")
    url = "https://datacenter-web.eastmoney.com/api/data/v1/get"
    cols = "SECURITY_CODE,NOTICE_DATE,REPORTDATE,FORECASTTYPE,INCREASEJZ,FORECASTJZ,FORECASTCONTENT"
    out: dict[str, dict[str, Any]] = {}
    try:
        r = sess.get(
            url,
            params={
                "reportName": "RPT_PUBLIC_OP_PREDICT",
                "columns": cols,
                "filter": f"(NOTICE_DATE>='{start_dash}')(NOTICE_DATE<='{date_dash}')",
                "pageNumber": "1",
                "pageSize": "500",
                "sortColumns": "REPORTDATE,NOTICE_DATE",
                "sortTypes": "-1,-1",
            },
            timeout=10,
        )
        r.raise_for_status()
        rows = (r.json().get("result") or {}).get("data") or []
        for row in rows:
            c = str(row.get("SECURITY_CODE") or "").zfill(6)
            if not c or c in out:
                continue
            out[c] = {
                "forecast_notice_date": str(row.get("NOTICE_DATE") or "")[:10],
                "forecast_report_date": str(row.get("REPORTDATE") or "")[:10],
                "forecast_type": str(row.get("FORECASTTYPE") or "").strip(),
                "forecast_chg_pct": _safe_float(row.get("INCREASEJZ")),
                "forecast_profit": _safe_float(row.get("FORECASTJZ")),
                "forecast_content": str(row.get("FORECASTCONTENT") or "").strip()[:120],
            }
    except Exception:
        pass
    return out


def _fetch_batch_tencent_valuations(
    sess: requests.Session,
    codes: list[str],
) -> dict[str, dict[str, Any]]:
    """Batch-fetch PE-TTM, PE-dynamic, PB, Total MV & Float MV via qt.gtimg.cn (80 codes/req)."""
    uniq = list(dict.fromkeys(str(c).zfill(6) for c in codes if c and len(str(c).zfill(6)) == 6))
    if not uniq:
        return {}
    batches = [uniq[i : i + 80] for i in range(0, len(uniq), 80)]

    def _pull(batch: list[str]) -> list[str]:
        syms = [
            f"{'sh' if c.startswith(('6', '9')) else ('bj' if c.startswith(('8', '4', '92')) else 'sz')}{c}"
            for c in batch
        ]
        try:
            r = sess.get("https://qt.gtimg.cn/q=" + ",".join(syms), timeout=9)
            r.encoding = "gbk"
            return r.text.strip().splitlines()
        except Exception:
            return []

    out: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for lines in pool.map(_pull, batches):
            for line in lines:
                if "~" not in line:
                    continue
                p = line.split("~")
                if len(p) < 54:
                    continue
                c = str(p[2]).zfill(6)
                out[c] = {
                    "qt_name": str(p[1]).strip(),
                    "live_close": _safe_float(p[3]),
                    "pe_dyn": _safe_float(p[39]),
                    "float_mv": (_safe_float(p[44]) or 0.0) * 1e8,
                    "total_mv": (_safe_float(p[45]) or 0.0) * 1e8,
                    "pb_live": _safe_float(p[46]),
                    "pe_ttm_live": _safe_float(p[52]),
                }
    return out


def classify_stock_fundamentals(
    code: str,
    name: str = "",
    close_price: float | None = None,
    fin: dict[str, Any] | None = None,
    val: dict[str, Any] | None = None,
    fc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Synthesize financial statement, valuation, forecast & ST-redline into a unified profile."""
    c = str(code).zfill(6)
    board = _code_to_board(c)
    fin = fin or {}
    val = val or {}
    fc = fc or {}

    nm = str(name or val.get("qt_name") or "").strip()
    is_kc_u = board == "科创板" and "-U" in nm.upper()

    rep_date = str(fin.get("report_date") or "")
    qdate = str(fin.get("qdate") or "")
    rep_type = str(fin.get("report_type") or "")
    period_short = _short_period_label(rep_type, qdate)

    rev = _safe_float(fin.get("total_revenue"))
    rev_yoy = _safe_float(fin.get("revenue_yoy_pct"))
    net_p = _safe_float(fin.get("net_profit"))
    prof_yoy = _safe_float(fin.get("profit_yoy_pct"))
    prof_qoq = _safe_float(fin.get("profit_qoq_pct"))
    basic_eps = _safe_float(fin.get("basic_eps"))
    deduct_eps = _safe_float(fin.get("deduct_eps"))
    roe = _safe_float(fin.get("roe_pct"))
    gpm = _safe_float(fin.get("gross_margin_pct"))
    ocf_ps = _safe_float(fin.get("ocf_per_share"))
    bps = _safe_float(fin.get("bps"))

    # Historical-price-adjusted PE-TTM, PB, Total MV
    live_cl = _safe_float(val.get("live_close"))
    px = _safe_float(close_price) or live_cl
    ratio = (px / live_cl) if (px and live_cl and live_cl > 0 and px > 0) else 1.0

    raw_pe_ttm = _safe_float(val.get("pe_ttm_live"))
    if raw_pe_ttm is None:
        raw_pe_ttm = _safe_float(val.get("pe_dyn"))
    pe_ttm = round(raw_pe_ttm * ratio, 1) if raw_pe_ttm is not None else None

    raw_pb = _safe_float(val.get("pb_live"))
    if bps is not None and bps > 0 and px and px > 0:
        pb = round(px / bps, 2)
    elif raw_pb is not None:
        pb = round(raw_pb * ratio, 2)
    else:
        pb = None

    raw_tot_mv = _safe_float(val.get("total_mv"))
    total_mv = round(raw_tot_mv * ratio, 2) if (raw_tot_mv and raw_tot_mv > 0) else None

    # Only use earnings forecast if it is for a period NEWER than `rep_date`
    fc_rep = str(fc.get("forecast_report_date") or "")
    has_newer_fc = bool(fc_rep and (not rep_date or fc_rep > rep_date))
    fc_type = str(fc.get("forecast_type") or "") if has_newer_fc else ""
    fc_chg = _safe_float(fc.get("forecast_chg_pct")) if has_newer_fc else None
    fc_content = str(fc.get("forecast_content") or "") if has_newer_fc else ""

    has_fin_data = (net_p is not None) or (rev is not None) or (pe_ttm is not None)
    if not has_fin_data:
        return {
            "code": c,
            "report_period": "—",
            "fund_grade": "unknown",
            "fund_badge": "财报待查",
            "fund_tone": "gray",
            "fund_score": 50.0,
            "st_risk_flag": False,
            "st_risk_note": "",
            "is_loss": False,
            "deduct_loss": False,
            "total_revenue": None,
            "revenue_yoy_pct": None,
            "net_profit": None,
            "profit_yoy_pct": None,
            "roe_pct": None,
            "gross_margin_pct": None,
            "ocf_per_share": None,
            "pe_ttm": None,
            "pb": None,
            "total_mv": None,
            "forecast_tag": "",
            "fund_short": "暂无近期财报快照",
            "fund_summary": "暂无近期公开财报快照",
        }

    is_loss = bool((net_p is not None and net_p < 0) or (net_p is None and pe_ttm is not None and pe_ttm < 0))
    deduct_loss = bool(not is_loss and deduct_eps is not None and deduct_eps < 0)
    fc_loss = fc_type in ("首亏", "续亏")

    # 1. Check 2024–2026 Financial Delisting `*ST` Redlines
    ann_rev = _annualize_revenue(rev, qdate, rep_type)
    st_risk_flag = False
    st_risk_note = ""
    if bps is not None and bps <= 0:
        st_risk_flag = True
        st_risk_note = f"每股净资产为负({bps:.2f}元)，触及财务类*ST退市风险警示红线"
    elif (is_loss or deduct_loss or fc_loss) and ann_rev > 0 and not is_kc_u:
        if board == "主板" and ann_rev < 3.0e8:
            st_risk_flag = True
            st_risk_note = f"{period_short}营收仅{_fmt_rev_short(rev)}(年化<3亿)且业绩亏损，警惕年报退市新规*ST红线"
        elif board in ("创业板", "科创板") and ann_rev < 1.0e8:
            st_risk_flag = True
            st_risk_note = f"{period_short}营收仅{_fmt_rev_short(rev)}(年化<1亿)且业绩亏损，警惕年报退市新规*ST红线"

    # 2. Classify into 7 Fundamental Grades & compute 0..96 Fundamental Score
    py = prof_yoy if prof_yoy is not None else 0.0
    ry = rev_yoy if rev_yoy is not None else 0.0
    np_val = net_p if net_p is not None else 0.0

    if st_risk_flag:
        grade = "st_risk"
        badge = "🚨微收防ST"
        tone = "down"
        score = 14.0
    elif is_loss or fc_loss:
        grade = "loss"
        badge = "⚠️未盈利-U" if is_kc_u else "⚠️业绩亏损"
        tone = "amber"
        if py >= 30.0:
            score = 34.0
        elif py <= -60.0:
            score = 22.0
        else:
            score = 28.0
    elif deduct_loss:
        grade = "weak"
        badge = "📉扣非亏损"
        tone = "amber"
        score = 39.0
    elif fc_type in ("预减", "略减") and (fc_chg is not None and fc_chg <= -30.0):
        grade = "weak"
        badge = "📉预告下滑"
        tone = "amber"
        score = 41.0
    elif py <= -25.0:
        grade = "weak"
        badge = "📉业绩承压"
        tone = "amber"
        score = max(37.0, 48.0 + max(-22.0, (py + 25.0) * 0.2))
    elif (
        np_val >= 1.5e7
        and (
            (py >= 30.0 and ry >= 3.0)
            or (py >= 20.0 and ry >= 18.0)
            or (fc_type in ("预增", "略增") and (fc_chg or 0.0) >= 35.0)
        )
    ):
        grade = "high_growth"
        badge = "🌟绩优高增"
        tone = "up"
        val_bonus = 5.0 if (pe_ttm is not None and 0 < pe_ttm <= 35.0) else (0.0 if (pe_ttm and pe_ttm <= 85) else -3.0)
        roe_bonus = 3.0 if (roe is not None and roe >= 8.0) else 0.0
        score = min(96.0, 77.0 + min(12.0, py * 0.12) + val_bonus + roe_bonus)
    elif (
        np_val >= 3.0e7
        and py > -12.0
        and (
            (pe_ttm is not None and 0 < pe_ttm <= 22.0)
            or (pb is not None and 0 < pb <= 1.45 and (roe or 0.0) >= 6.5)
        )
    ):
        grade = "value_quality"
        badge = "💎低估绩优"
        tone = "blue"
        score = min(89.0, 74.0 + (5.0 if (roe or 0.0) >= 9.0 else 2.0) + max(0.0, min(8.0, py * 0.25)))
    elif py >= 8.0 or fc_type in ("扭亏", "预增") or (py > 0 and ry >= 10.0) or (prof_qoq is not None and prof_qoq >= 35.0 and np_val >= 1e7):
        grade = "improving"
        badge = "📈扭亏改善" if fc_type == "扭亏" or py >= 120.0 else "📈盈利增长"
        tone = "blue"
        score = min(75.0, 61.0 + min(11.0, max(0.0, py * 0.15)))
    else:
        grade = "steady"
        badge = "⚖️盈利稳健"
        tone = "gray"
        score = 55.0 + (3.0 if (roe or 0.0) >= 6.0 else 0.0)

    if ocf_ps is not None and ocf_ps > 0 and grade in ("high_growth", "value_quality", "improving"):
        score = min(97.0, score + 1.5)

    # 3. Build concise metric strings for UI cards, tables, tooltips & modals
    fc_tag = ""
    if fc_type:
        fc_chg_str = f"{fc_chg:+.0f}%" if fc_chg is not None else ""
        fc_tag = f"预告:{fc_type}{fc_chg_str}"

    short_bits: list[str] = []
    if net_p is not None:
        py_txt = f"({prof_yoy:+.0f}%)" if prof_yoy is not None else ""
        short_bits.append(f"净利{_fmt_yuan_short(net_p)}{py_txt}")
    if rev is not None and rev > 0:
        ry_txt = f"({rev_yoy:+.0f}%)" if rev_yoy is not None else ""
        short_bits.append(f"营收{_fmt_rev_short(rev)}{ry_txt}")
    if pe_ttm is not None:
        short_bits.append(f"PE {pe_ttm:.1f}x" if pe_ttm > 0 else "PE亏损")
    elif pb is not None and pb > 0:
        short_bits.append(f"PB {pb:.2f}x")
    if fc_tag:
        short_bits.append(fc_tag)
    fund_short = " · ".join(short_bits[:4])

    full_bits = [f"[{period_short}]"] + short_bits
    if roe is not None:
        full_bits.append(f"ROE {roe:.1f}%")
    if gpm is not None:
        full_bits.append(f"毛利率 {gpm:.1f}%")
    if pb is not None and pb > 0 and f"PB {pb:.2f}x" not in short_bits:
        full_bits.append(f"PB {pb:.2f}x")
    if deduct_loss:
        full_bits.append(f"⚠️扣非EPS {deduct_eps:.2f}元(实亏)")
    if st_risk_note:
        full_bits.append(f"🚨{st_risk_note}")
    elif fc_content:
        full_bits.append(fc_content)

    return {
        "code": c,
        "report_period": period_short,
        "fund_grade": grade,
        "fund_badge": badge,
        "fund_tone": tone,
        "fund_score": round(score, 1),
        "st_risk_flag": st_risk_flag,
        "st_risk_note": st_risk_note,
        "is_loss": is_loss,
        "deduct_loss": deduct_loss,
        "total_revenue": round(rev, 2) if rev is not None else None,
        "revenue_yoy_pct": round(rev_yoy, 2) if rev_yoy is not None else None,
        "net_profit": round(net_p, 2) if net_p is not None else None,
        "profit_yoy_pct": round(prof_yoy, 2) if prof_yoy is not None else None,
        "profit_qoq_pct": round(prof_qoq, 2) if prof_qoq is not None else None,
        "basic_eps": round(basic_eps, 3) if basic_eps is not None else None,
        "deduct_eps": round(deduct_eps, 3) if deduct_eps is not None else None,
        "roe_pct": round(roe, 2) if roe is not None else None,
        "gross_margin_pct": round(gpm, 2) if gpm is not None else None,
        "ocf_per_share": round(ocf_ps, 2) if ocf_ps is not None else None,
        "bps": round(bps, 2) if bps is not None else None,
        "pe_ttm": pe_ttm,
        "pb": pb,
        "total_mv": total_mv,
        "forecast_tag": fc_tag,
        "forecast_content": fc_content,
        "fund_short": fund_short,
        "fund_summary": " ｜ ".join(full_bits),
    }


def collect_visible_stocks_meta(
    *,
    zt_stocks: list[Any] | None = None,
    zb_stocks: list[Any] | None = None,
    dt_stocks: list[Any] | None = None,
    prev_zt_stocks: list[Any] | None = None,
    lhb_stocks: list[Any] | None = None,
    market_ma_stocks: list[Any] | None = None,
    market_ma_raw: dict[str, Any] | None = None,
    capital_inflow_radar: dict[str, Any] | None = None,
    counter_trend_resisters: dict[str, Any] | None = None,
    huatai_radar: dict[str, Any] | None = None,
    omni_verification: dict[str, Any] | None = None,
    big_money_radar: dict[str, Any] | None = None,
) -> tuple[list[str], dict[str, str], dict[str, float]]:
    """Collect all unique 6-digit A-share stock codes, names & close prices across all report tabs."""
    codes: list[str] = []
    names: dict[str, str] = {}
    prices: dict[str, float] = {}

    def _add(c_raw: Any, n_raw: Any = "", p_raw: Any = None) -> None:
        s = str(c_raw or "").strip()
        if not s:
            return
        c = s.zfill(6) if s.isdigit() and len(s) <= 6 else s
        if len(c) != 6 or not c.isdigit():
            return
        # Skip convertible bonds (11xxxx / 12xxxx) & ETFs (51xxxx / 56xxxx / 58xxxx / 159xxx)
        if c.startswith(("11", "12", "51", "56", "58", "159")):
            return
        if c not in names:
            codes.append(c)
            names[c] = ""
        nm = str(n_raw or "").strip()
        if nm and not names[c]:
            names[c] = nm
        px = _safe_float(p_raw)
        if px and px > 0 and c not in prices:
            prices[c] = px

    def _scan_list(seq: list[Any] | None) -> None:
        for it in seq or []:
            if isinstance(it, dict):
                _add(
                    it.get("code"),
                    it.get("name"),
                    it.get("close_price") or it.get("next_close"),
                )
            else:
                _add(
                    getattr(it, "code", ""),
                    getattr(it, "name", ""),
                    getattr(it, "close_price", None),
                )

    _scan_list(zt_stocks)
    _scan_list(zb_stocks)
    _scan_list(dt_stocks)
    _scan_list(prev_zt_stocks)
    _scan_list(lhb_stocks)
    _scan_list(market_ma_stocks)
    _scan_list((market_ma_raw or {}).get("items"))
    _scan_list((capital_inflow_radar or {}).get("items"))
    _scan_list((counter_trend_resisters or {}).get("items"))
    _scan_list((omni_verification or {}).get("items"))

    hr = huatai_radar or {}
    for k in ("focus_stocks", "chip_breakout_pool", "td9_green_dip_pool", "td9_red_warn_pool", "all_enriched_stocks"):
        _scan_list(hr.get(k))
    for bs in hr.get("bullish_sectors") or []:
        if isinstance(bs, dict):
            _scan_list(bs.get("matched_stocks"))
    for sm in hr.get("sector_matrix") or []:
        if isinstance(sm, dict) and sm.get("leader_code"):
            _add(sm.get("leader_code"), sm.get("leader_name"))
    for dk in hr.get("huatai_lhb_desks") or []:
        if isinstance(dk, dict):
            _scan_list(dk.get("stocks"))

    bm = big_money_radar or {}
    nt = bm.get("national_team") or {}
    _scan_list((nt.get("weight_guard") or {}).get("items"))
    for camp in nt.get("camps") or []:
        _scan_list(camp.get("items"))
    hw = bm.get("heavyweights") or {}
    _scan_list(hw.get("items"))
    ih = bm.get("institutional_holdings") or {}
    for grp in ih.get("groups") or []:
        _scan_list(grp.get("items"))

    return codes, names, prices


def build_report_fundamentals_map(
    fetcher: AShareFetcher | None,
    date_yyyymmdd: str,
    codes: list[str],
    names_map: dict[str, str] | None = None,
    prices_map: dict[str, float] | None = None,
) -> dict[str, dict[str, Any]]:
    """Fetch, cache & classify company fundamentals for all visible report stocks (~1.8s)."""
    uniq = list(dict.fromkeys(str(c).zfill(6) for c in codes if c and len(str(c).zfill(6)) == 6))
    if not uniq or not date_yyyymmdd or len(date_yyyymmdd) < 8:
        return {}

    date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
    cache_path = (
        fetcher._day_cache_dir(date_yyyymmdd) / "fundamentals_map.json"
        if fetcher is not None
        else None
    )
    cached: dict[str, dict[str, Any]] = {}
    if fetcher is not None and cache_path is not None:
        raw_c = fetcher._read_json_cache(cache_path)
        if isinstance(raw_c, dict):
            cached = {str(k).zfill(6): v for k, v in raw_c.items() if isinstance(v, dict) and v.get("fund_grade")}

    missing = [c for c in uniq if c not in cached]
    if missing:
        sess = requests.Session()
        sess.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
                ),
                "Referer": "https://data.eastmoney.com/",
            }
        )
        fin_map = _fetch_batch_em_financials(sess, missing, date_dash)
        fc_map = _fetch_recent_earnings_forecasts(sess, date_dash)
        val_map = _fetch_batch_tencent_valuations(sess, missing)
        sess.close()

        n_map = names_map or {}
        p_map = prices_map or {}
        for c in missing:
            cached[c] = classify_stock_fundamentals(
                code=c,
                name=n_map.get(c, ""),
                close_price=p_map.get(c),
                fin=fin_map.get(c),
                val=val_map.get(c),
                fc=fc_map.get(c),
            )
        if fetcher is not None and cache_path is not None and cached:
            fetcher._write_json_cache(cache_path, cached)

    return {c: cached[c] for c in uniq if c in cached}


def apply_fundamentals_to_zt_stocks(
    zt_stocks: list[Any],
    fundamentals_map: dict[str, dict[str, Any]],
) -> None:
    """Backfill missing F10 financial ratios & attach fundamental grade tags onto `StockZTDetail`."""
    for s in zt_stocks or []:
        f = fundamentals_map.get(str(getattr(s, "code", "")).zfill(6))
        if not f:
            continue
        if not getattr(s, "fin_report_type", "") and f.get("report_period") and f.get("report_period") != "—":
            s.fin_report_type = str(f["report_period"])
        if getattr(s, "revenue_yoy_pct", None) is None and f.get("revenue_yoy_pct") is not None:
            s.revenue_yoy_pct = f["revenue_yoy_pct"]
        if getattr(s, "profit_yoy_pct", None) is None and f.get("profit_yoy_pct") is not None:
            s.profit_yoy_pct = f["profit_yoy_pct"]
        if getattr(s, "net_profit", None) is None and f.get("net_profit") is not None:
            s.net_profit = f["net_profit"]
        if getattr(s, "pe_ttm", None) is None and f.get("pe_ttm") is not None:
            s.pe_ttm = f["pe_ttm"]
        if getattr(s, "pb", None) is None and f.get("pb") is not None:
            s.pb = f["pb"]
        if getattr(s, "roe_pct", None) is None and f.get("roe_pct") is not None:
            s.roe_pct = f["roe_pct"]
        if f.get("is_loss"):
            s.is_loss_making = True
        s.fund_grade = str(f.get("fund_grade") or "")
        s.fund_badge = str(f.get("fund_badge") or "")
        s.fund_tone = str(f.get("fund_tone") or "gray")
        s.fund_score = float(f.get("fund_score") or 50.0)
        s.st_risk_flag = bool(f.get("st_risk_flag"))
        s.st_risk_note = str(f.get("st_risk_note") or "")
        s.fund_short = str(f.get("fund_short") or "")
        s.fund_summary = str(f.get("fund_summary") or "")
