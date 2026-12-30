"""Key A-Share Calendar Windows & Live Main-Force Capital Tactics Radar (`calendar_radar.py`).

Evaluates where `trade_date` sits relative to high-impact A-share calendar nodes and cross-validates
live capital flows, intraday session volume shifts, ETF creation/redemption, limit-up promotion rates,
and fundamental quality preferences to diagnose **what main-force capital is actually doing** around:

  1. 期指 / 期权交割与指数调样窗口 (`交割结算`):
     - 股指期货 (`IF/IH/IC/IM`) & 股指期权 (`IO/MO/HO`) 交割日（每月第3个周五，节假日顺延）及前2日移仓换月窗口
     - 沪深 ETF 期权 (`50/300/500/科创50/创业板ETF期权`) 行权交割日（每月第4个周三，节假日顺延）
     - 沪深300/上证50/中证核心指数样本调整（6/12月第2个周五尾盘）及富时罗素季调（3/6/9/12月第3个周五尾盘）
  2. 法定节假日提现与跨节持仓窗口 (`重要节假日`):
     - 节前最后提现卖股日（`T-2` 提现抛压关口）、节前最后交易日（`T-1` 先手潜伏博弈日）、休市窗口、节后首日（`T+1` 兑现检验日）
  3. 国内外重磅政治经济会议与宏观数据窗口 (`重磅会议`):
     - 中央政治局会议、中央经济工作会议、跨年部委年度工作会议（财政/央行例会/发改/工信）、全国两会、地方两会、
       官方 PMI / 宏观经济数据 / LPR 报价日、美联储 FOMC 议息窗口，叠加当日实时部委会议新闻自动印证
  4. 机构结账与财报 `*ST` 排雷死线 (`结账排雷`):
     - 年末/季末公募排名与银行 MPA 结账窗口、1月31日年报业绩预告截止排雷期（微收亏损防 `*ST`）、4月年报一季报风暴期
"""

from __future__ import annotations

import calendar
import re
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any


# Exact A-share statutory weekday closures (A-shares never open on weekends, even on makeup workdays)
_HOLIDAY_RANGES: dict[int, list[tuple[str, str, str, int]]] = {
    # (holiday_name, start_ymd, end_ymd, total_off_days_estimate)
    2025: [
        ("元旦", "2025-01-01", "2025-01-01", 1),
        ("春节", "2025-01-28", "2025-02-04", 8),
        ("清明节", "2025-04-04", "2025-04-06", 3),
        ("劳动节", "2025-05-01", "2025-05-05", 5),
        ("端午节", "2025-05-31", "2025-06-02", 3),
        ("国庆中秋长假", "2025-10-01", "2025-10-08", 8),
    ],
    2026: [
        ("元旦", "2026-01-01", "2026-01-03", 3),
        ("春节长假", "2026-02-16", "2026-02-23", 8),
        ("清明节", "2026-04-04", "2026-04-06", 3),
        ("劳动节", "2026-05-01", "2026-05-05", 5),
        ("端午节", "2026-06-19", "2026-06-21", 3),
        ("中秋节", "2026-09-25", "2026-09-27", 3),
        ("国庆长假", "2026-10-01", "2026-10-07", 7),
    ],
    2027: [
        ("元旦", "2027-01-01", "2027-01-03", 3),
        ("春节长假", "2027-02-05", "2027-02-12", 8),
        ("清明节", "2027-04-03", "2027-04-05", 3),
        ("劳动节", "2027-05-01", "2027-05-05", 5),
        ("端午节", "2027-06-09", "2027-06-11", 3),
        ("中秋节", "2027-09-15", "2027-09-17", 3),
        ("国庆长假", "2027-10-01", "2027-10-07", 7),
    ],
}


def _holiday_blocks_for_year(yr: int) -> list[tuple[str, date, date, int]]:
    raw = _HOLIDAY_RANGES.get(yr)
    if not raw:
        raw = [
            ("元旦", f"{yr}-01-01", f"{yr}-01-02", 3),
            ("清明节", f"{yr}-04-04", f"{yr}-04-06", 3),
            ("劳动节", f"{yr}-05-01", f"{yr}-05-05", 5),
            ("国庆长假", f"{yr}-10-01", f"{yr}-10-07", 7),
        ]
    out: list[tuple[str, date, date, int]] = []
    for nm, s_str, e_str, days in raw:
        out.append((nm, date.fromisoformat(s_str), date.fromisoformat(e_str), days))
    return out


def _build_closed_set(years: list[int]) -> set[date]:
    closed: set[date] = set()
    for yr in years:
        for _, d_start, d_end, _ in _holiday_blocks_for_year(yr):
            cur = d_start
            while cur <= d_end:
                closed.add(cur)
                cur += timedelta(days=1)
    return closed


def _is_trading_day(d: date, closed: set[date]) -> bool:
    return d.weekday() < 5 and d not in closed


def _next_trading_day(d: date, closed: set[date], inclusive: bool = True) -> date:
    cur = d if inclusive else (d + timedelta(days=1))
    for _ in range(30):
        if _is_trading_day(cur, closed):
            return cur
        cur += timedelta(days=1)
    return cur


def _prev_trading_day(d: date, closed: set[date], inclusive: bool = False) -> date:
    cur = d if inclusive else (d - timedelta(days=1))
    for _ in range(30):
        if _is_trading_day(cur, closed):
            return cur
        cur -= timedelta(days=1)
    return cur


def _shift_trading_days(d: date, delta: int, closed: set[date]) -> date:
    cur = d
    step = 1 if delta >= 0 else -1
    rem = abs(delta)
    while rem > 0:
        cur += timedelta(days=step)
        if _is_trading_day(cur, closed):
            rem -= 1
    return cur


def _trading_day_offset(ref: date, target: date, closed: set[date]) -> int:
    """Signed number of trading days from `ref` to `target` (0 if same day or target falls in holiday right after ref)."""
    if target == ref:
        return 0
    if target > ref:
        cnt = 0
        cur = ref + timedelta(days=1)
        while cur <= target:
            if _is_trading_day(cur, closed):
                cnt += 1
            cur += timedelta(days=1)
        return cnt
    cnt = 0
    cur = ref - timedelta(days=1)
    while cur >= target:
        if _is_trading_day(cur, closed):
            cnt -= 1
        cur -= timedelta(days=1)
    return cnt


def _nth_weekday_of_month(yr: int, mo: int, weekday: int, nth: int) -> date:
    """Return the nth occurrence (1-based) of `weekday` (0=Mon..4=Fri) in (yr, mo)."""
    first = date(yr, mo, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + (nth - 1) * 7)


def _last_trading_day_of_month(yr: int, mo: int, closed: set[date]) -> date:
    last_dom = calendar.monthrange(yr, mo)[1]
    return _prev_trading_day(date(yr, mo, last_dom), closed, inclusive=True)


def _fmt_yuan(v: float) -> str:
    av = abs(v)
    sign = "+" if v > 0 else ("-" if v < 0 else "")
    if av >= 1e12:
        return f"{sign}{av / 1e12:.2f}万亿"
    if av >= 1e8:
        return f"{sign}{av / 1e8:.2f}亿"
    if av >= 1e4:
        return f"{sign}{av / 1e4:.0f}万"
    return f"{sign}{av:.0f}元"


def _offset_badge_label(td_off: int, cal_off: int, is_window_active: bool = False) -> tuple[str, str]:
    """Return `(status, offset_label)` where status in ('today', 'imminent', 'upcoming', 'recent_past')."""
    if is_window_active or td_off == 0 and cal_off == 0:
        return "today", "🔥 今日正处节点"
    if cal_off > 0 and td_off == 0:
        return "imminent", f"⚡ 休市即至 ({cal_off}天后)"
    if td_off == 1:
        return "imminent", "⚡ 明日 (T+1)"
    if td_off == 2:
        return "imminent", "⚡ 后天 (2个交易日后)"
    if td_off == 3:
        return "imminent", "⚡ 3个交易日后"
    if td_off > 3:
        return "upcoming", f"📅 {td_off}个交易日后"
    if td_off == -1:
        return "recent_past", "⏮️ 昨日刚过 (T-1复盘)"
    return "recent_past", f"⏮️ 刚过{abs(td_off)}个交易日"


def _pick_tactical_sample_stocks(
    *,
    zt_stocks: list[Any],
    capital_inflow_radar: dict[str, Any] | None,
    omni_picks: dict[str, Any] | None,
    fundamentals_map: dict[str, dict[str, Any]] | None,
    preferred_sectors: list[str] | None = None,
    prefer_stealth: bool = False,
    limit: int = 4,
) -> list[dict[str, Any]]:
    """Select clean, fundamentally sound tactical representative stocks for a calendar window."""
    f_map = fundamentals_map or {}
    pref_set = {s.strip() for s in (preferred_sectors or []) if s and s.strip()}
    candidates: list[tuple[float, dict[str, Any]]] = []
    seen: set[str] = set()

    def _consider(code: str, name: str, ind: str, concepts: list[str], pct: float, tag: str, base_pts: float) -> None:
        c = str(code or "").zfill(6)
        if not c or len(c) != 6 or c in seen:
            return
        f = f_map.get(c) or {}
        if f.get("st_risk_flag"):
            return
        seen.add(c)
        pts = base_pts
        grade = str(f.get("fund_grade") or "")
        if grade == "high_growth":
            pts += 16.0
        elif grade == "value_quality":
            pts += 14.0
        elif grade == "improving":
            pts += 8.0
        elif grade in ("loss", "st_risk"):
            pts -= 18.0
        if pref_set:
            hay = " ".join([ind, *concepts])
            if any(p in hay or hay in p for p in pref_set if p):
                pts += 14.0
        if prefer_stealth:
            pts += 10.0 if -1.5 <= pct <= 6.8 else (-6.0 if pct >= 9.6 else 0.0)
        candidates.append(
            (
                pts,
                {
                    "code": c,
                    "name": name,
                    "industry": ind,
                    "pct_chg": round(pct, 2),
                    "tag": tag,
                    "fund_badge": str(f.get("fund_badge") or ""),
                },
            )
        )

    for om_it in ((omni_picks or {}).get("items") or []):
        _consider(
            om_it.get("code", ""),
            om_it.get("name", ""),
            om_it.get("industry", ""),
            list(om_it.get("concepts") or []),
            float(om_it.get("pct_chg") or 0.0),
            f"严选{om_it.get('dim_count', '')}维",
            float(om_it.get("omni_score") or 70.0),
        )
    for ci_it in ((capital_inflow_radar or {}).get("items") or []):
        if ci_it.get("t1_verdict_code") == "high_dump_risk" or ci_it.get("is_bluechip"):
            continue
        _consider(
            ci_it.get("code", ""),
            ci_it.get("name", ""),
            ci_it.get("industry", ""),
            list(ci_it.get("concepts") or []),
            float(ci_it.get("pct_chg") or 0.0),
            f"占流{float(ci_it.get('main_net_mv_pct') or 0):.1f}%",
            float(ci_it.get("t1_potential_score") or ci_it.get("inflow_score") or 60.0),
        )
    for z in zt_stocks or []:
        if getattr(z, "st_risk_flag", False) or getattr(z, "anomaly_warning", False):
            continue
        _consider(
            getattr(z, "code", ""),
            getattr(z, "name", ""),
            getattr(z, "industry", ""),
            list(getattr(z, "concepts", None) or []),
            float(getattr(z, "pct_chg", 0.0) or 0.0),
            str(getattr(z, "zt_stats_label", "涨停")),
            float(getattr(z, "potential_score", 55.0) or 55.0),
        )

    candidates.sort(key=lambda x: -x[0])
    return [x[1] for x in candidates[:limit]]


def build_key_calendar_tactics_radar(
    *,
    date_yyyymmdd: str,
    market_overview: Any = None,
    sentiment: Any = None,
    zt_stocks: list[Any] | None = None,
    dt_stocks: list[Any] | None = None,
    lhb_stocks: list[Any] | None = None,
    policy_items: list[Any] | None = None,
    policy_signals: list[Any] | None = None,
    capital_inflow_radar: dict[str, Any] | None = None,
    big_money_radar: dict[str, Any] | None = None,
    omni_picks: dict[str, Any] | None = None,
    fundamentals_map: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build key calendar node countdowns + live main-force capital behavior diagnosis."""
    s_raw = str(date_yyyymmdd or "").replace("-", "").strip()
    if len(s_raw) < 8 or not s_raw[:8].isdigit():
        return {"enabled": False}
    ref_date = datetime.strptime(s_raw[:8], "%Y%m%d").date()
    closed = _build_closed_set([ref_date.year - 1, ref_date.year, ref_date.year + 1])

    zt_list = zt_stocks or []
    dt_list = dt_stocks or []
    lhb_list = lhb_stocks or []
    pol_items = policy_items or []
    pol_sigs = policy_signals or []
    ci_obj = capital_inflow_radar or {}
    ci_items = ci_obj.get("items") or []
    bm_obj = big_money_radar or {}
    f_map = fundamentals_map or {}

    # ------------------------------------------------------------------
    # 1. Extract Live Main-Force Telemetry from Today's Market Data
    # ------------------------------------------------------------------
    def _g(obj: Any, key: str, default: Any = 0) -> Any:
        if obj is None:
            return default
        if isinstance(obj, dict):
            return obj.get(key, default)
        return getattr(obj, key, default)

    tot_amt = float(_g(market_overview, "total_market_amount", 0.0) or 0.0)
    amt_delta = float(_g(market_overview, "amount_delta", 0.0) or 0.0)
    amt_delta_pct = float(_g(market_overview, "amount_delta_pct", 0.0) or 0.0)
    intra = _g(market_overview, "intraday_trend", {}) or {}
    vol_ana = (intra.get("volume_analysis") or {}) if isinstance(intra, dict) else {}
    sess_map: dict[str, dict[str, Any]] = {
        str(ss.get("label") or ""): ss for ss in (vol_ana.get("sessions") or []) if isinstance(ss, dict)
    }
    open30_dyi = float((sess_map.get("早盘前30分") or {}).get("delta_yi") or 0.0)
    pm_dyi = float((sess_map.get("午后盘") or {}).get("delta_yi") or 0.0)
    tail30_dyi = float((sess_map.get("尾盘30分") or {}).get("delta_yi") or 0.0)
    turn_note = str(vol_ana.get("cum_turn_note") or "")

    zt_cnt = int(_g(sentiment, "zt_count", len(zt_list)) or 0)
    zb_cnt = int(_g(sentiment, "zb_count", 0) or 0)
    dt_cnt = int(_g(sentiment, "dt_count", len(dt_list)) or 0)
    seal_rate = float(_g(sentiment, "seal_rate_pct", 0.0) or 0.0)
    lb_promo = float(_g(sentiment, "lianban_promotion_rate_pct", 0.0) or 0.0)
    prev_avg_pct = float(_g(sentiment, "prev_zt_avg_pct", 0.0) or 0.0)
    lhb_inst_net = float(_g(sentiment, "lhb_inst_net_total", 0.0) or 0.0)

    # Capital Inflow structure: Stealth/Pre-limit positioning vs High-dump-risk distribution
    elastic_ci = [x for x in ci_items if not x.get("is_bluechip")]
    bluechip_ci = [x for x in ci_items if x.get("is_bluechip")]
    stealth_ci = [x for x in elastic_ci if x.get("tier") in ("未涨停重金抢筹", "潜伏吸筹·暗中建仓")]
    high_pot_cnt = int(ci_obj.get("high_potential_count") or sum(1 for x in elastic_ci if x.get("t1_verdict_code") == "high_potential"))
    dump_risk_cnt = int(ci_obj.get("high_dump_risk_count") or sum(1 for x in ci_items if x.get("t1_verdict_code") == "high_dump_risk"))
    stealth_ratio_pct = round(len(stealth_ci) / len(elastic_ci) * 100.0, 1) if elastic_ci else 0.0

    top_ci_inds = [str(ind) for ind, _ in (ci_obj.get("top_industries") or [])[:4] if ind]
    top_pol_secs = [
        str(_g(ps, "sector", ""))
        for ps in pol_sigs[:4]
        if _g(ps, "sector", "")
    ]

    # National team / ETF / Heavyweight flows
    ef_flows = bm_obj.get("etf_flows") or {}
    broad_etf_yi = float(ef_flows.get("broad_net_yi") or 0.0)
    sector_etf_yi = float(ef_flows.get("sector_net_yi") or 0.0)
    nt_obj = bm_obj.get("national_team") or {}
    wg_obj = nt_obj.get("weight_guard") or {}
    wg_avg_pct = float(wg_obj.get("avg_pct") or 0.0)
    wg_main_yi = float(wg_obj.get("main_net_yi") or 0.0)
    hw_obj = bm_obj.get("heavyweights") or {}
    hw_main_yi = float(hw_obj.get("total_main_net_yi") or 0.0)

    # Fundamental quality preference in today's active capital vs limit-down casualties
    ci_good_fund = sum(
        1
        for x in elastic_ci
        if (f_map.get(str(x.get("code") or "").zfill(6)) or {}).get("fund_grade") in ("high_growth", "value_quality", "improving")
    )
    ci_good_pct = round(ci_good_fund / len(elastic_ci) * 100.0, 1) if elastic_ci else 0.0
    dt_weak_loss_cnt = sum(
        1
        for d in dt_list
        if (f_map.get(str(_g(d, "code", "")).zfill(6)) or {}).get("fund_grade") in ("loss", "st_risk", "weak")
    )

    # ------------------------------------------------------------------
    # 2. Enumerate Key Calendar Events Around `ref_date` (-5 TD .. +25 TD)
    # ------------------------------------------------------------------
    events: list[dict[str, Any]] = []

    def _add_event(
        *,
        ev_date: date,
        end_date: date | None = None,
        category: str,
        title: str,
        impact_level: str,
        main_force_rule: str,
        live_action_note: str,
        focus_sectors: list[str] | None = None,
        prefer_stealth: bool = False,
        priority_boost: int = 0,
    ) -> None:
        d_end = end_date or ev_date
        is_active = ev_date <= ref_date <= d_end
        anchor = ref_date if is_active else (ev_date if ev_date >= ref_date else d_end)
        cal_off = (anchor - ref_date).days
        if cal_off < -8 or cal_off > 42:
            return
        td_off = 0 if is_active else _trading_day_offset(ref_date, anchor, closed)
        if td_off < -5 or td_off > 24:
            return
        status, off_lbl = _offset_badge_label(td_off, cal_off, is_window_active=is_active)
        date_str = ev_date.isoformat() if d_end == ev_date else f"{ev_date.isoformat()} ~ {d_end.strftime('%m-%d')}"
        samples = _pick_tactical_sample_stocks(
            zt_stocks=zt_list,
            capital_inflow_radar=ci_obj,
            omni_picks=omni_picks,
            fundamentals_map=f_map,
            preferred_sectors=focus_sectors or top_pol_secs or top_ci_inds,
            prefer_stealth=prefer_stealth,
            limit=3,
        )
        events.append(
            {
                "date": ev_date.isoformat(),
                "end_date": d_end.isoformat(),
                "date_display": date_str,
                "category": category,
                "status": status,
                "td_offset": td_off,
                "cal_offset": cal_off,
                "offset_label": off_lbl,
                "title": title,
                "impact_level": impact_level,
                "main_force_rule": main_force_rule,
                "live_action_note": live_action_note,
                "focus_sectors": (focus_sectors or [])[:4],
                "sample_stocks": samples,
                "_sort_key": (
                    0 if status == "today" else (1 if status == "imminent" else (2 if status == "upcoming" else 3)),
                    abs(td_off) - priority_boost * 0.1,
                    ev_date.isoformat(),
                ),
            }
        )

    # --- A. Derivatives Delivery & Index Rebalance Days (Current Month & Next Month) ---
    ym_pairs = [(ref_date.year, ref_date.month)]
    nxt_m = ref_date.month + 1 if ref_date.month < 12 else 1
    nxt_y = ref_date.year if ref_date.month < 12 else ref_date.year + 1
    ym_pairs.append((nxt_y, nxt_m))

    for yr, mo in ym_pairs:
        # 1) Stock Index Futures & Index Options Delivery (3rd Friday, postponed if closed)
        f3_raw = _nth_weekday_of_month(yr, mo, 4, 3)
        if_deliv = _next_trading_day(f3_raw, closed, inclusive=True)
        td_if = _trading_day_offset(ref_date, if_deliv, closed)
        if -4 <= td_if <= 22:
            is_roll_win = 1 <= td_if <= 2
            if td_if == 0:
                if_live = (
                    f"今日正值股指期货/股指期权交割日！沪深300权重主力净额 {hw_main_yi:+.2f}亿、宽基ETF净申赎 {broad_etf_yi:+.2f}亿；"
                    f"13:00-15:00 按最后2小时算术均价定交割价，尾盘30分成交增量 {tail30_dyi:+.0f}亿，谨防期现套利盘平仓引发指数脉冲。"
                )
            elif is_roll_win:
                if_live = (
                    f"已进入期指交割前移仓换月高峰（距交割仅剩 {td_if} 个交易日）：当前宽基ETF净申赎 {broad_etf_yi:+.2f}亿、"
                    f"权重护盘篮子均涨 {wg_avg_pct:+.2f}%，量化中性与对冲盘向次月移仓易放大 IH/IF 大盘权重与 IC/IM 中小微盘风格跷跷板。"
                )
            else:
                if_live = (
                    f"距离 {mo}月期指交割日{'还有 ' + str(td_if) + ' 个交易日' if td_if > 0 else '已过 ' + str(abs(td_if)) + ' 个交易日'}；"
                    f"交割周周三至周五需重点盯防 IC/IM 贴水收敛引发的微盘量化调仓波动。"
                )
            _add_event(
                ev_date=_shift_trading_days(if_deliv, -2, closed) if is_roll_win else if_deliv,
                end_date=if_deliv,
                category="交割结算",
                title=f"{mo}月股指期货(IF/IH/IC/IM)及股指期权交割日" + ("（当前处移仓换月窗口）" if is_roll_win else ""),
                impact_level="S级·核心节点" if abs(td_if) <= 3 else "A级·重点窗口",
                main_force_rule="每月第3个周五交割（最后2小时沪深300/上证50/中证500/中证1000现货算术均价结算）；周三/周四移仓高峰期量化对冲盘集中换月，常伴随大小盘跷跷板与午后对冲脉冲。",
                live_action_note=if_live,
                focus_sectors=["沪深300权重", "中证1000高弹性", *(top_ci_inds[:2])],
                priority_boost=2 if abs(td_if) <= 2 else 0,
            )

        # 2) SSE/SZSE ETF Options Expiration Day (4th Wednesday, postponed if closed)
        w4_raw = _nth_weekday_of_month(yr, mo, 2, 4)
        etf_opt_day = _next_trading_day(w4_raw, closed, inclusive=True)
        td_opt = _trading_day_offset(ref_date, etf_opt_day, closed)
        if -4 <= td_opt <= 22:
            opt_live = (
                f"今日为沪深ETF期权行权交割日，宽基ETF净申赎 {broad_etf_yi:+.2f}亿，做市商 Gamma 对冲易在整数行权价附近形成“钉住”或破位助推。"
                if td_opt == 0
                else f"距 {mo}月ETF期权到期日{'剩 ' + str(td_opt) + ' 个交易日' if td_opt > 0 else '刚过 ' + str(abs(td_opt)) + ' 个交易日'}；行权日前后虚值期权时间价值归零，双创ETF与300ETF日内波动率易放大。"
            )
            _add_event(
                ev_date=etf_opt_day,
                category="交割结算",
                title=f"{mo}月沪深ETF期权(50/300/500/科创50/创业板ETF)到期行权交割日",
                impact_level="A级·重点窗口" if abs(td_opt) <= 3 else "B级·常规日历",
                main_force_rule="每月第4个周三行权交割；临近行权日末日轮虚值合约归零，期权做市商在最大痛点行权价附近高频对冲现货 ETF，容易放大午后指数振幅。",
                live_action_note=opt_live,
                focus_sectors=["宽基ETF权重", "科创50/创业板权重", *(top_ci_inds[:2])],
            )

        # 3) Semi-annual CSI300/SSE50 index rebalance (June & Dec 2nd Friday close)
        if mo in (6, 12):
            f2_raw = _nth_weekday_of_month(yr, mo, 4, 2)
            csi_reb = _prev_trading_day(f2_raw + timedelta(days=1), closed, inclusive=True)
            td_reb = _trading_day_offset(ref_date, csi_reb, closed)
            if -3 <= td_reb <= 15:
                _add_event(
                    ev_date=csi_reb,
                    category="交割结算",
                    title=f"{mo}月沪深300/上证50/中证500样本定期调整被动基金调仓生效日",
                    impact_level="A级·重点窗口",
                    main_force_rule="每年6月、12月第2个周五收盘后正式生效，千亿级被动指数基金在生效日尾盘 14:55-15:00 集合竞价集中换仓，新调入标的常现尾盘脉冲抢筹。",
                    live_action_note=f"尾盘被动调仓脉冲属一次性指数跟踪配置行为，次日切忌盲目追高脉冲高开。",
                    focus_sectors=["新调入核心指数成分股", "大市值行业龙头"],
                )

    # --- B. Statutory Holidays (`T-2` Cash-Out Gate, `T-1` Pre-Holiday Positioning, Holiday Block, `T+1` Reopen) ---
    all_holidays = _holiday_blocks_for_year(ref_date.year) + _holiday_blocks_for_year(ref_date.year + 1)
    for h_name, h_start, h_end, off_days in all_holidays:
        cal_to_start = (h_start - ref_date).days
        cal_from_end = (ref_date - h_end).days
        if cal_to_start > 36 or cal_from_end > 7:
            continue

        t_minus_1 = _prev_trading_day(h_start, closed, inclusive=False)
        t_minus_2 = _prev_trading_day(t_minus_1, closed, inclusive=False)
        t_plus_1 = _next_trading_day(h_end, closed, inclusive=False)
        is_long = off_days >= 5

        # 1) T-2 Cash-out deadline (crucial A-share liquidity inflection!)
        td_t2 = _trading_day_offset(ref_date, t_minus_2, closed)
        if -2 <= td_t2 <= 10:
            if td_t2 == 1:
                t2_live = (
                    f"⚠️ 明日（{t_minus_2.isoformat()}）即为{h_name}节前最后卖股提现日（T-2）！今日两市成交 {_fmt_yuan(tot_amt).lstrip('+')}（{amt_delta_pct:+.1f}%），"
                    f"高占比抢筹榜中「未涨停暗吸/抢筹」已达 {len(stealth_ci)} 只（占弹性池 {stealth_ratio_pct:.0f}%），同时有 {dump_risk_cnt} 只呈冲高诱多砸盘隐患——"
                    f"说明先手主力已在提前去弱留强，明日早盘至午盘初需防节前取现盘集中兑现抛压，而明日 14:00 后缩量企稳则是跨节先手黄金买点！"
                )
            elif td_t2 == 0:
                t2_live = (
                    f"🔥 今日正是{h_name}节前最后提现卖股关口（T-2）！早盘前30分增量 {open30_dyi:+.0f}亿、午后盘增量 {pm_dyi:+.0f}亿、尾盘30分 {tail30_dyi:+.0f}亿；"
                    f"{'午后资金明显回流承接提现抛压，主力正在低吸拿跨节先手' if pm_dyi > 0 else '节前避险提现抛压仍在释放，宜尾盘择强低吸不追高'}。"
                )
            else:
                t2_live = (
                    f"{h_name}（休市{off_days}天）节前最后提现关口为 {t_minus_2.isoformat()}；A股 T+1 制度下避险取现与国债逆回购资金必在 T-2 集中卖出，往往形成节前情绪冰点低吸位。"
                )
            _add_event(
                ev_date=t_minus_2,
                category="重要节假日",
                title=f"{h_name}节前最后卖股提现日（T-2 提现抛压与逆回购计息关口）",
                impact_level="S级·核心节点",
                main_force_rule=f"A股资金 T+1 可取，节前需取现或操作跨节多天期国债逆回购的资金必须在 {t_minus_2.strftime('%m-%d')}(T-2) 卖出股票；历史统计 T-2 上午抛压最重，14:00 后抛压衰竭常现先手主力抄底回流。",
                live_action_note=t2_live,
                focus_sectors=top_pol_secs[:2] + top_ci_inds[:2],
                prefer_stealth=True,
                priority_boost=4,
            )

        # 2) T-1 Last trading day before holiday
        td_t1 = _trading_day_offset(ref_date, t_minus_1, closed)
        if -1 <= td_t1 <= 10:
            t1_live = (
                f"节前提现盘在 T-2({t_minus_2.strftime('%m-%d')}) 出清后，{t_minus_1.strftime('%m-%d')}(T-1) 主动卖压骤减；"
                f"{'长假期间海外不确定性较高，主力倾向半仓锁仓绩优核心+假期消费/科技催化先手' if is_long else '3天小长假外盘风险可控，主力常在 T-1 午后至尾盘回流抢筹政策主线博弈节后开门红'}。"
            )
            _add_event(
                ev_date=t_minus_1,
                category="重要节假日",
                title=f"{h_name}节前最后交易日（T-1 抛压出清 · 跨节先手抢筹日）",
                impact_level="S级·核心节点" if abs(td_t1) <= 3 else "A级·重点窗口",
                main_force_rule="该卖股取现的资金已在 T-2 离场，T-1 市场缩量但抛压极轻，指数红盘概率超 68%；游资与机构偏好在 14:00 后回流假期消息易发酵题材及跨节高辨识度活口。",
                live_action_note=t1_live,
                focus_sectors=top_pol_secs[:2] + ["大消费/文旅", *(top_ci_inds[:1])],
                prefer_stealth=True,
                priority_boost=3,
            )

        # 3) Holiday closure window itself & T+1 reopen
        td_hol = _trading_day_offset(ref_date, h_start, closed)
        if 0 <= cal_to_start <= 28:
            _add_event(
                ev_date=h_start,
                end_date=h_end,
                category="重要节假日",
                title=f"{h_name}法定休市窗口（休市 {off_days} 天 · 节后 {t_plus_1.strftime('%m-%d')} 开市）",
                impact_level="S级·核心节点" if is_long or td_hol <= 4 else "A级·重点窗口",
                main_force_rule="休市期紧盯港股恒生科技、美股中概/纳指、富时A50期指及假期部委政策/消费票房数据；节后首日早盘若大幅高开需防节前潜伏盘冲高兑现，换手回踩均线承接有力再加仓。",
                live_action_note=f"当前距{h_name}休市仅剩 {td_hol} 个交易日；今日封板率 {seal_rate:.1f}%（炸板 {zb_cnt} 只），建议严控高位纯情绪妖股仓位，聚焦有基本面与政策资金托底的跨节品种。",
                focus_sectors=top_pol_secs[:3] or top_ci_inds[:3],
                prefer_stealth=True,
            )
        elif -3 <= _trading_day_offset(ref_date, t_plus_1, closed) <= 0:
            _add_event(
                ev_date=t_plus_1,
                category="重要节假日",
                title=f"{h_name}节后开市窗口（节前潜伏盘兑现与增量主线切换检验）",
                impact_level="A级·重点窗口",
                main_force_rule="节后前2个交易日是增量回流与节前获利盘换手分水岭：高开缩量秒板或分歧放量承接板块有望贯穿全月，高开低走放巨量阴线板块则为节前潜伏资金集中出货。",
                live_action_note=f"今日两市成交 {_fmt_yuan(tot_amt).lstrip('+')}（{amt_delta_pct:+.1f}%），重点观察主线资金承接持续性。",
                focus_sectors=top_ci_inds[:3],
            )

    # --- C. Key Political/Macro Meetings & Economic Data Windows ---
    yr = ref_date.year
    meeting_templates: list[tuple[date, date, str, str, str, list[str]]] = [
        # Dec cross-year policy & ministry work conferences
        (
            date(yr, 12, 8),
            date(yr, 12, 15),
            "12月中央政治局会议 & 中央经济工作会议年度定调窗口",
            "S级·核心节点",
            "定调次年宏观政策总基调、赤字率与产业首要任务：会前1-2周主力博弈扩内需/地产/消费预期，会议通稿发布次日常现“预期内传统板块冲高兑现、通稿新提科技/新质生产力新词独立走强”。",
            ["扩内需/促消费", "新质生产力/AI", "央国企改革"],
        ),
        (
            date(yr, 12, 22),
            date(yr, 12, 31),
            "跨年部委年度工作会议密集期（全国财政工作会议 / 央行四季度货政例会 / 全国发改与工信工作会议）",
            "S级·核心节点",
            "每年12月下旬各核心部委密集召开年度工作会议，将中央经济工作会议定调转化为次年真金白银预算（超长期特别国债、“两新”补贴延续、专项债、适度宽松降准降息）：主力资金从年底妖股博弈转向提前建仓次年Q1财政补贴与产业基金直达赛道。",
            top_pol_secs[:3] or ["扩内需/两新补贴", "AI算力与硬科技", "高端装备制造"],
        ),
        # Monthly PMI (last day of current month)
        (
            date(yr, ref_date.month, calendar.monthrange(yr, ref_date.month)[1]),
            date(yr, ref_date.month, calendar.monthrange(yr, ref_date.month)[1]),
            f"{ref_date.month}月国家统计局官方制造业 / 非制造业 PMI 发布日",
            "A级·重点窗口",
            "每月底 09:30 公布官方 PMI 景气荣枯线（50%）：若超预期回升利好顺周期与机构核心资产；若读数偏弱则市场往往反向交易逆周期财政货币加码预期。",
            ["顺周期核心资产", "宏观财政发力受益"],
        ),
        # Next month LPR (20th) & NBS Macro Data (15th-18th)
        (
            date(nxt_y, nxt_m, 15),
            date(nxt_y, nxt_m, 18),
            f"{nxt_m}月国新办国民经济运行发布会（社零/固投/工业增加值/GDP重磅数据）",
            "A级·重点窗口",
            "上午 10:00 数据出炉瞬间量化宏观盘与北向/机构资金反应剧烈，消费、基建与高股息板块日内对数据预期差最敏感。",
            ["扩内需消费", "基建投资链", "红利高股息"],
        ),
        (
            date(nxt_y, nxt_m, 20),
            date(nxt_y, nxt_m, 20),
            f"{nxt_m}月央行 LPR（1年期/5年期贷款市场报价利率）公布日",
            "A级·重点窗口",
            "每月20日 09:00 公布：5年期LPR下调直接催化地产链、消费建材与高股息重估；维持不变时降息预期暂歇，成长科技题材重回主导。",
            ["金融地产链", "高股息红利", "科技成长"],
        ),
        # Local Two Sessions (Jan), National Two Sessions (Mar), Politburo (Apr / Jul / Oct), FOMC
        (
            date(nxt_y if ref_date.month == 12 else yr, 1, 12),
            date(nxt_y if ref_date.month == 12 else yr, 1, 28),
            "全国各省市「地方两会」密集召开窗口（各地GDP目标与年度重大项目清单出炉）",
            "A级·重点窗口",
            "每年1月中下旬各省市陆续披露政府工作报告，高频共性产业词（低空经济、商业航天、具身智能、智算中心、首发经济等）往往成为全国两会前主力第一波主题建仓线索。",
            ["新质生产力", "智算中心/AI", "区域重大基建"],
        ),
        (
            date(yr, 3, 3),
            date(yr, 3, 11),
            "全国两会（全国政协 / 全国人大开幕与《政府工作报告》定调窗口）",
            "S级·核心节点",
            "会前2周预热期题材赚钱效应强；3月5日《政府工作报告》公布当日传统预期板块易“买预期卖事实”，而报告首次写入的新兴产业词往往走出跨季主升浪。",
            ["两会新提未来产业", "国防军工", "扩内需消费"],
        ),
        (
            date(yr, 4, 24),
            date(yr, 4, 30),
            "4月中央政治局一季度经济形势分析会议窗口",
            "S级·核心节点",
            "一季报收官叠加政治局会议政策纠偏，主力在4月底完成业绩暴雷出清后，围绕会议定调开启5-6月主线行情。",
            ["绩优高增成长", "内需政策催化"],
        ),
        (
            date(yr, 7, 24),
            date(yr, 7, 31),
            "7月中央政治局年中经济工作会议窗口",
            "S级·核心节点",
            "下半年宏观政策转向或加码的关键拐点窗口，机构与北向资金对财政发力、地产与资本市场表态高度敏感。",
            ["顺周期复苏", "券商多元金融", "新质生产力"],
        ),
        (
            date(nxt_y if ref_date.month == 12 else yr, 1, 27),
            date(nxt_y if ref_date.month == 12 else yr, 1, 29),
            "美联储新年首场 FOMC 议息会议决议窗口",
            "A级·重点窗口",
            "决议前外资（QFII/北向）与港股科技偏谨慎，点阵图或鲍威尔表态偏鸽利好有色黄金与AI科技估值扩张，偏鹰则红利防御占优。",
            ["黄金有色金属", "AI算力硬件", "红利高股息"],
        ),
    ]

    # Match live official meeting items from `policy_items` for real-time evidence!
    meeting_pol_hits: list[str] = []
    for p in pol_items:
        ttl = str(_g(p, "title", "") or "")
        src = str(_g(p, "source", "") or "")
        if re.search(r"会议|例会|国常会|政治局|全会|座谈会|发布会|印发通知", ttl):
            if len(meeting_pol_hits) < 3:
                meeting_pol_hits.append(f"【{src}】《{ttl[:34]}{'…' if len(ttl) > 34 else ''}》")

    for m_start, m_end, m_title, m_lvl, m_rule, m_secs in meeting_templates:
        if (m_end - ref_date).days < -6 or (m_start - ref_date).days > 36:
            continue
        is_now = m_start <= ref_date <= m_end
        live_note = (
            f"当前正处该重磅会议/政策窗口！今日政策雷达捕获国家资金投入政策 {int(_g(sentiment, 'policy_funding_count', 0) or 0)} 条"
            + (f"（最新落地：{meeting_pol_hits[0]}）" if meeting_pol_hits else "")
            + f"，主力资金正围绕「{'、'.join((top_pol_secs or m_secs)[:3])}」展开预期差博弈。"
            if is_now
            else f"提前跟踪会议预期差方向：若会前相关板块已连续大涨则防落地兑现，若会前缩量潜伏则重点盯超预期增量资金措辞。"
        )
        _add_event(
            ev_date=m_start,
            end_date=m_end,
            category="重磅会议",
            title=m_title,
            impact_level=m_lvl,
            main_force_rule=m_rule,
            live_action_note=live_note,
            focus_sectors=m_secs,
            prefer_stealth=not is_now,
            priority_boost=3 if is_now else 0,
        )

    # --- D. Quarter/Year-End Institutional Settlement & Earnings `*ST` Redline Deadlines ---
    last_td_cur_mo = _last_trading_day_of_month(ref_date.year, ref_date.month, closed)
    if ref_date.month in (3, 6, 9, 12):
        q_start = date(ref_date.year, ref_date.month, 22)
        q_lbl = "年度收官暨公募/险资年末净值排名结账窗口" if ref_date.month == 12 else f"{ref_date.month}月末季末机构结账与MPA流动性考核窗口"
        st_risk_total = sum(1 for v in f_map.values() if v.get("st_risk_flag"))
        q_live = (
            f"距离{ref_date.year}年收官（{last_td_cur_mo.isoformat()}）仅剩 {_trading_day_offset(ref_date, last_td_cur_mo, closed)} 个交易日！"
            f"今日涨停晋级率 {lb_promo:.1f}%、昨日涨停溢价 {prev_avg_pct:+.2f}%、龙虎榜机构净买 {_fmt_yuan(lhb_inst_net)}，"
            f"高占比抢筹弹性池中绩优成长股占比达 {ci_good_pct:.0f}%——年末机构一方面锁净值稳重仓，另一方面明显在弃高就低、布局跨年绩优赛道。"
        )
        _add_event(
            ev_date=q_start,
            end_date=last_td_cur_mo,
            category="结账排雷",
            title=q_lbl,
            impact_level="S级·核心节点" if ref_date.month == 12 else "A级·重点窗口",
            main_force_rule="季末尤其是12月下旬年末收官期，机构锁定年度排名减少激进追高，国债逆回购利率冲高分流短线游资；高位连板接力易出现“缩容抱团+中位股淘汰”，低位未涨停暗吸与绩优主线胜率显著更高。",
            live_action_note=q_live,
            focus_sectors=top_ci_inds[:3],
            prefer_stealth=True,
            priority_boost=3,
        )

    # Jan 15 - Jan 31 Annual Earnings Forecast Mandatory Disclosure & `*ST` Delisting Redline Window
    jan_yr = ref_date.year + 1 if ref_date.month == 12 else ref_date.year
    ann_fc_start = date(jan_yr, 1, 15)
    ann_fc_end = date(jan_yr, 1, 31)
    if -4 <= (ann_fc_start - ref_date).days <= 35 or (ann_fc_start <= ref_date <= ann_fc_end):
        st_cnt = sum(1 for v in f_map.values() if v.get("st_risk_flag"))
        loss_cnt = sum(1 for v in f_map.values() if v.get("is_loss"))
        _add_event(
            ev_date=ann_fc_start,
            end_date=ann_fc_end,
            category="结账排雷",
            title=f"{jan_yr - 1}年报业绩预告法定强制披露截止期（1月31日死线 · 微收亏损防 *ST 排雷期）",
            impact_level="S级·核心节点",
            main_force_rule="沪深退市新规规定：预计年度亏损、扭亏、净利同向变动±50%以上，或亏损且主板营收<3亿（双创<1亿）触及财务退市风险警示(*ST)的公司须在1月31日前披露预告。主力在1月上中旬即提前撤离微收亏损票，资金集中抱团年报预增标的。",
            live_action_note=(
                f"本报告全站已自动筛出 {st_cnt} 只「🚨微收防ST」高危股与 {loss_cnt} 只「⚠️业绩亏损」股"
                + (f"（今日跌停池 {dt_cnt} 只中有 {dt_weak_loss_cnt} 只属亏损/承压基本面）" if dt_cnt > 0 else "")
                + "，越临近1月中旬越要坚决规避微收亏损纯炒小炒差标的，紧扣「🌟绩优高增」！"
            ),
            focus_sectors=["年报预增高景气", *(top_ci_inds[:2])],
            prefer_stealth=True,
            priority_boost=2,
        )

    events.sort(key=lambda e: e["_sort_key"])
    for e in events:
        e.pop("_sort_key", None)

    # ------------------------------------------------------------------
    # 3. Synthesize Top-Level Active Window Tags & 4-Card Live Main-Force Verdict
    # ------------------------------------------------------------------
    active_or_imminent = [e for e in events if e["status"] in ("today", "imminent")]
    active_tags = [
        f"{e['offset_label'].replace('个交易日后', '日后').replace('正处节点', '正处')} · {e['title'].split('（')[0]}"
        for e in active_or_imminent[:5]
    ]

    # Determine overall tactical regime
    has_imminent_holiday = any(e["category"] == "重要节假日" and e["status"] in ("today", "imminent") for e in events)
    has_imminent_deliv = any(e["category"] == "交割结算" and e["status"] in ("today", "imminent") for e in events)
    has_active_meeting = any(e["category"] == "重磅会议" and e["status"] in ("today", "imminent") for e in events)
    has_settlement = any(e["category"] == "结账排雷" and e["status"] in ("today", "imminent") for e in events)

    # Build 4 concrete, data-backed live main-force judgment pillars
    # Pillar 1: Intraday & Holiday / Year-End Liquidity Rhythm
    if pm_dyi >= 80 and open30_dyi < 0:
        intra_style = f"早盘缩量洗盘({open30_dyi:+.0f}亿) → 午后放量回流抢先手({pm_dyi:+.0f}亿)"
        intra_verdict = "先手主力趁早盘避险分歧暗中回流拿筹"
    elif open30_dyi >= 80 and pm_dyi < -50:
        intra_style = f"早盘放量脉冲({open30_dyi:+.0f}亿) → 午后缩量回落({pm_dyi:+.0f}亿)"
        intra_verdict = "主力借早盘冲高兑现避险，追高易站岗"
    elif amt_delta >= 150e8:
        intra_style = f"全天温和放量({_fmt_yuan(amt_delta)} / {amt_delta_pct:+.1f}%) · {turn_note or '承接稳健'}"
        intra_verdict = "节点前夕增量承接在线，资金并非单边撤退而是高低切换"
    else:
        intra_style = f"全天成交 {_fmt_yuan(tot_amt).lstrip('+')} ({amt_delta_pct:+.1f}%) · 尾盘30分 {tail30_dyi:+.0f}亿"
        intra_verdict = "存量博弈结构分化，主力聚焦局部高确定性赛道"

    # Pillar 2: National Team / ETF / Derivatives Hedge Posture
    if broad_etf_yi >= 15.0 or wg_main_yi >= 8.0:
        guard_verdict = f"宽基ETF净申购 {broad_etf_yi:+.2f}亿 + 护盘权重主力 {wg_main_yi:+.2f}亿（明显托底护指数，封杀大盘深跌空间）"
        guard_tone = "up"
    elif sector_etf_yi > broad_etf_yi and sector_etf_yi > 0:
        guard_verdict = f"宽基ETF {broad_etf_yi:+.2f}亿、行业主题ETF净申购 {sector_etf_yi:+.2f}亿（指数无系统性交割砸盘压力，大资金倾向结构性进攻行业赛道）"
        guard_tone = "blue"
    elif hw_main_yi <= -25.0:
        guard_verdict = f"沪深300权重主力净流出 {hw_main_yi:+.2f}亿、宽基ETF {broad_etf_yi:+.2f}亿（机构在权重端阶段性结账兑现，注意指数脉冲回落）"
        guard_tone = "amber"
    else:
        guard_verdict = f"宽基ETF申赎 {broad_etf_yi:+.2f}亿 · 14护盘权重均涨 {wg_avg_pct:+.2f}% · 沪深300权重主力 {hw_main_yi:+.2f}亿（大权重平稳搭台，期现端无异常砸盘信号）"
        guard_tone = "blue"

    # Pillar 3: Active Hot-Money & Institutional Positioning (Stealth Accumulation vs Bull-Trap Dump)
    if stealth_ratio_pct >= 52.0 and dump_risk_cnt >= high_pot_cnt:
        tactics_verdict = (
            f"主力显著呈现「弃高位明牌、做低位暗吸」：高占比抢筹弹性池中未涨停抢筹/潜伏吸筹高达 {len(stealth_ci)} 只（占 {stealth_ratio_pct:.0f}%），"
            f"而冲高诱多/一日游砸盘风险股达 {dump_risk_cnt} 只（高于高潜力 {high_pot_cnt} 只），显示主力正利用关键节点前的脉冲兑现高位获利盘、同时在水下/温和红盘区间暗建跨节/跨月先手仓！"
        )
        tactics_tone = "amber"
    elif high_pot_cnt > dump_risk_cnt and seal_rate >= 75.0:
        tactics_verdict = (
            f"主力做多锁仓意愿强：封板率高达 {seal_rate:.1f}%，高占比真建仓高潜力 {high_pot_cnt} 只压过砸盘风险股，龙虎榜机构净买 {_fmt_yuan(lhb_inst_net)}，主升龙头具备跨节点溢价。"
        )
        tactics_tone = "up"
    else:
        tactics_verdict = (
            f"主力高低切分明：封板率 {seal_rate:.1f}%（连板晋级率 {lb_promo:.1f}%），真建仓高潜力 {high_pot_cnt} 只 vs 警惕砸盘 {dump_risk_cnt} 只，"
            f"未涨停潜伏/抢筹 {len(stealth_ci)} 只（占 {stealth_ratio_pct:.0f}%），绩优成长股占抢筹池 {ci_good_pct:.0f}%。"
        )
        tactics_tone = "blue"

    # Pillar 4: Actionable Playbook for Next 1-3 Trading Days
    action_steps: list[str] = []
    if has_imminent_holiday:
        hol_ev = next((e for e in events if e["category"] == "重要节假日" and e["status"] in ("today", "imminent")), None)
        if hol_ev:
            action_steps.append(
                f"【节前提现/过节节奏】紧盯 {hol_ev['date_display']}（{hol_ev['title'].split('（')[0]}）：T-2 早盘至午盘初勿追高接提现抛压盘，重点在 T-2 下午 14:00 后或 T-1 分歧缩量时低吸「高占比暗吸 + 绩优基本面」先手票。"
            )
    if has_imminent_deliv:
        deliv_ev = next((e for e in events if e["category"] == "交割结算" and e["status"] in ("today", "imminent")), None)
        if deliv_ev:
            action_steps.append(
                f"【期指/期权交割应对】临近 {deliv_ev['title'].split('（')[0]}（{deliv_ev['date_display']}），13:30-15:00 若权重或微盘出现无基本面利空的期现对冲急跌/急拉，多为移仓定盘噪音，忌情绪化追涨杀跌。"
            )
    if has_active_meeting:
        action_steps.append(
            f"【会议与政策预期差】当前处于重磅政策落地窗口，优先锁定有国家真金白银投入（特别国债/财政补贴/专项债/央行工具）且今日获主力高占比抢筹的「{'、'.join((top_pol_secs[:2] + top_ci_inds[:2])[:3])}」方向，规避无资金细则的纯口号跟风股。"
        )
    if has_settlement or True:
        action_steps.append(
            f"【业绩排雷与选股铁律】年末结账与1月年报预告排雷前夕，坚决剔除「🚨微收防ST」及高位放量长上影诱多股，围绕下方跨节点先手代表股逢分歧布局。"
        )

    phase_parts: list[str] = []
    if has_imminent_holiday:
        phase_parts.append("节前调仓/提现窗口")
    if has_settlement:
        phase_parts.append("机构年末结账与年报排雷前哨")
    if has_active_meeting:
        phase_parts.append("重磅部委政策落地期")
    if has_imminent_deliv:
        phase_parts.append("衍生品交割移仓期")
    if not phase_parts:
        phase_parts.append("常规交易日历窗口")

    headline_verdict = (
        f"当前处于「{' × '.join(phase_parts)}」：{intra_verdict}；"
        f"建议弃高位诱多与微收亏损雷，沿「{'、'.join((top_ci_inds[:2] + top_pol_secs[:2])[:3] or ['绩优高增', '政策真金落地'])}」逢 T-2/分歧节点拿先手"
    )

    diagnosis_cards = [
        {
            "title": "🏮 节假日提现 / 结账流动性主力节奏",
            "badge": intra_style,
            "tone": "up" if pm_dyi > 0 else "amber",
            "detail": (
                f"两市成交 {_fmt_yuan(tot_amt).lstrip('+')}（较昨 {amt_delta_pct:+.1f}%）：早盘前30分 {open30_dyi:+.0f}亿、午后盘 {pm_dyi:+.0f}亿、尾盘30分 {tail30_dyi:+.0f}亿。"
                + (
                    "临近节前 T-2 提现关口与年末机构结账，早盘分歧后午后资金回流明显，体现先手资金正在提前承接避险筹码。"
                    if has_imminent_holiday and pm_dyi > 0
                    else "临近关键日历节点，资金拒绝全面普涨追高，呈现明显的结构性换防与分时择时特征。"
                )
            ),
        },
        {
            "title": "📉 期指 / 期权交割与国家队权重动向",
            "badge": f"宽基ETF {broad_etf_yi:+.1f}亿 · 300权重主力 {hw_main_yi:+.1f}亿",
            "tone": guard_tone,
            "detail": guard_verdict,
        },
        {
            "title": "🎯 游资与机构仓位行为（潜伏先手 vs 冲高兑现）",
            "badge": f"未板暗吸/抢筹 {len(stealth_ci)}只({stealth_ratio_pct:.0f}%) · 高潜{high_pot_cnt}/防砸{dump_risk_cnt}",
            "tone": tactics_tone,
            "detail": tactics_verdict,
        },
        {
            "title": "🧭 未来 1~5 个交易日节点攻防策略",
            "badge": f"主攻：{' / '.join((top_ci_inds[:2] + top_pol_secs[:1])[:3] or ['绩优政策主线'])}",
            "tone": "blue",
            "detail": " ".join(action_steps[:3]),
        },
    ]

    cat_counts = Counter(e["category"] for e in events)
    tactical_picks = _pick_tactical_sample_stocks(
        zt_stocks=zt_list,
        capital_inflow_radar=ci_obj,
        omni_picks=omni_picks,
        fundamentals_map=f_map,
        preferred_sectors=top_pol_secs[:3] + top_ci_inds[:3],
        prefer_stealth=has_imminent_holiday or has_settlement,
        limit=6,
    )

    return {
        "enabled": True,
        "trade_date": ref_date.isoformat(),
        "active_phase_tags": active_tags,
        "headline_verdict": headline_verdict,
        "diagnosis_cards": diagnosis_cards,
        "tactical_picks": tactical_picks,
        "category_counts": dict(cat_counts),
        "events": events,
    }
