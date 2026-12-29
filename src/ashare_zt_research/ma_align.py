"""MA convergence & breakout detector: 四线合一 (MA5/10/20/60) & 三线合一 (MA5/10/20).

Distinguishes two actionable states for both 4-line and 3-line moving-average convergence:
  1. 刚突破 (Fresh Breakout / 一阳穿四线 or 一阳穿三线):
     Tight convergence before/at breakout + today's limit-up/bullish candle cleanly breaks above all MAs.
  2. 紧密粘合 (Tight Convergence):
     Today's MA dispersion (max - min) / min <= 3.0%, indicating highly aligned multi-timeframe holding costs.
"""

from __future__ import annotations

import statistics
from typing import Any


def classify_four_tier_order_flow(
    super_net: float,
    large_net: float,
    mid_net: float,
    small_net: float,
    turnover_amount: float = 0.0,
) -> dict[str, Any]:
    """Classify Zhangle-style 4-tier order structure (超大单 / 大单 / 中单 / 小单散户)."""
    main_net = float(super_net or 0.0) + float(large_net or 0.0)
    amt = float(turnover_amount or 0.0)
    s_pct = round(super_net / amt * 100.0, 2) if amt > 0 else 0.0
    l_pct = round(large_net / amt * 100.0, 2) if amt > 0 else 0.0
    m_pct = round(mid_net / amt * 100.0, 2) if amt > 0 else 0.0
    sm_pct = round(small_net / amt * 100.0, 2) if amt > 0 else 0.0

    if main_net >= 1.5e7 and super_net >= main_net * 0.60 and small_net <= 0:
        tag = "🐋超大单主导扫货"
    elif super_net > 5e6 and large_net > 5e6 and main_net >= 1.5e7:
        tag = "🤝超/大单合力抢筹"
    elif main_net >= 1.0e7 and large_net > super_net:
        tag = "📈大单主买吸筹"
    elif main_net > 0 and super_net <= -1.0e7:
        tag = "⚠️大单护盘·超大单出"
    elif main_net <= -1.5e7 and small_net >= 1.2e7:
        tag = "🚨主力出·小单散户接"
    elif main_net <= -1.5e7:
        tag = "📉超/大单同步流出"
    else:
        tag = "⚖️四档多空均衡"

    return {
        "super_net_pct": max(-99.0, min(99.0, s_pct)),
        "large_net_pct": max(-99.0, min(99.0, l_pct)),
        "mid_net_pct": max(-99.0, min(99.0, m_pct)),
        "small_net_pct": max(-99.0, min(99.0, sm_pct)),
        "order_split_tag": tag,
    }


def evaluate_td9_and_chip_peak(
    rows: list[list[Any]],
    today_turnover_rate: float = 0.0,
) -> dict[str, Any]:
    """Compute Zhangle-style 神奇九转 (TD Sequential 1~9) & CYQ 筹码峰分布 from daily OHLCV rows.

    Each row is [date, open, close, high, low, volume, ...].
    - `td9_count`: +1..+9 for 红1~红9 (rising sequence C_t > C_{t-4}), -1..-9 for 绿1~绿9 (C_t < C_{t-4}).
    - CYQ chip distribution uses triangular intraday price density with turnover-calibrated decay.
    """
    empty: dict[str, Any] = {
        "td9_count": 0,
        "td9_dir": "",
        "td9_label": "",
        "winner_pct": 0.0,
        "chip_avg_cost": 0.0,
        "chip_conc_90_pct": 0.0,
        "chip_peak_price": 0.0,
        "chip_peak_tag": "",
    }
    n = len(rows)
    if n < 6:
        return empty

    closes = [float(r[2]) for r in rows]
    highs = [float(r[3]) for r in rows]
    lows = [float(r[4]) for r in rows]
    vols = [float(r[5]) if len(r) > 5 and r[5] not in ("", None) else 0.0 for r in rows]

    # 1. 神奇九转 (TD Sequential Setup 1..9)
    up_cnt = 0
    dn_cnt = 0
    for i in range(4, n):
        if closes[i] > closes[i - 4]:
            up_cnt = 1 if up_cnt >= 9 else (up_cnt + 1)
            dn_cnt = 0
        elif closes[i] < closes[i - 4]:
            dn_cnt = 1 if dn_cnt >= 9 else (dn_cnt + 1)
            up_cnt = 0
        else:
            up_cnt = 0
            dn_cnt = 0

    td9_count = up_cnt if up_cnt > 0 else (-dn_cnt if dn_cnt > 0 else 0)
    td9_dir = "up" if up_cnt > 0 else ("down" if dn_cnt > 0 else "")
    td9_label = ""
    if up_cnt == 9:
        td9_label = "🔥红9·九转高点预警"
    elif up_cnt in (7, 8):
        td9_label = f"⚠️红{up_cnt}·临近九转"
    elif dn_cnt == 9:
        td9_label = "💎绿9·九转企稳抄底"
    elif dn_cnt in (7, 8):
        td9_label = f"🌱绿{dn_cnt}·下跌衰竭"
    elif up_cnt >= 5:
        td9_label = f"红{up_cnt}"
    elif dn_cnt >= 5:
        td9_label = f"绿{dn_cnt}"

    # 2. CYQ 筹码峰分布 (Triangular intraday price distribution + turnover decay)
    win_rows = min(n, 150)
    s_idx = n - win_rows
    w_closes = closes[s_idx:]
    w_highs = highs[s_idx:]
    w_lows = lows[s_idx:]
    w_vols = vols[s_idx:]
    cur_close = w_closes[-1]
    if cur_close <= 0:
        return {**empty, "td9_count": td9_count, "td9_dir": td9_dir, "td9_label": td9_label}

    p_min = min(x for x in w_lows if x > 0) * 0.995
    p_max = max(w_highs) * 1.005
    if p_max <= p_min + 1e-4:
        return {
            "td9_count": td9_count,
            "td9_dir": td9_dir,
            "td9_label": td9_label,
            "winner_pct": 100.0,
            "chip_avg_cost": round(cur_close, 2),
            "chip_conc_90_pct": 2.0,
            "chip_peak_price": round(cur_close, 2),
            "chip_peak_tag": "🔒筹码单峰锁仓",
        }

    # Calibrate daily turnover fraction (0.3% .. 65%)
    pos_vols = [v for v in w_vols if v > 0]
    if today_turnover_rate > 0.05 and w_vols[-1] > 0:
        vol_to_tr = (today_turnover_rate / 100.0) / w_vols[-1]
    elif pos_vols:
        med_v = statistics.median(pos_vols)
        vol_to_tr = 0.032 / max(1.0, med_v)
    else:
        vol_to_tr = 0.0

    bins = 72
    step = (p_max - p_min) / (bins - 1)
    grid = [p_min + k * step for k in range(bins)]
    hist = [0.0] * bins

    # Seed initial cost around first bar's typical price
    init_typ = (w_highs[0] + w_lows[0] + 2.0 * w_closes[0]) / 4.0
    init_k = max(0, min(bins - 1, int(round((init_typ - p_min) / step))))
    hist[init_k] = 1.0

    for t_i in range(len(w_closes)):
        hi_t = max(w_highs[t_i], w_closes[t_i])
        lo_t = min(w_lows[t_i], w_closes[t_i])
        cl_t = w_closes[t_i]
        tr_t = max(0.003, min(0.65, w_vols[t_i] * vol_to_tr)) if vol_to_tr > 0 else 0.03
        keep = 1.0 - tr_t
        for k in range(bins):
            hist[k] *= keep

        if hi_t - lo_t < step * 0.6:
            k_c = max(0, min(bins - 1, int(round((cl_t - p_min) / step))))
            hist[k_c] += tr_t
        else:
            typ = max(lo_t, min(hi_t, (hi_t + lo_t + 2.0 * cl_t) / 4.0))
            k0 = max(0, int((lo_t - p_min) / step))
            k1 = min(bins - 1, int(round((hi_t - p_min) / step)) + 1)
            weights: list[tuple[int, float]] = []
            w_sum = 0.0
            left_span = max(step * 0.5, typ - lo_t)
            right_span = max(step * 0.5, hi_t - typ)
            for k in range(k0, k1 + 1):
                pk = grid[k]
                if pk < lo_t - step * 0.5 or pk > hi_t + step * 0.5:
                    continue
                if pk <= typ:
                    w = max(0.05, 1.0 - (typ - pk) / left_span)
                else:
                    w = max(0.05, 1.0 - (pk - typ) / right_span)
                weights.append((k, w))
                w_sum += w
            if w_sum > 0:
                factor = tr_t / w_sum
                for k, w in weights:
                    hist[k] += w * factor
            else:
                k_c = max(0, min(bins - 1, int(round((cl_t - p_min) / step))))
                hist[k_c] += tr_t

    tot_mass = sum(hist)
    if tot_mass <= 0:
        return {**empty, "td9_count": td9_count, "td9_dir": td9_dir, "td9_label": td9_label}
    hist = [x / tot_mass for x in hist]

    winner_pct = round(min(100.0, max(0.0, sum(hist[k] for k in range(bins) if grid[k] <= cur_close * 1.001) * 100.0)), 1)
    avg_cost = sum(grid[k] * hist[k] for k in range(bins))

    # Percentiles P5 & P95 for 90% chip concentration: (P95 - P5) / (P95 + P5) * 100
    cum = 0.0
    p05 = grid[0]
    p95 = grid[-1]
    got05 = False
    for k in range(bins):
        cum += hist[k]
        if not got05 and cum >= 0.05:
            p05 = grid[k]
            got05 = True
        if cum >= 0.95:
            p95 = grid[k]
            break
    conc_90 = round((p95 - p05) / max(0.01, p95 + p05) * 100.0, 2)

    # Smoothed main chip peak price
    best_k = 0
    best_d = -1.0
    for k in range(bins):
        d_s = (
            (hist[k - 1] if k > 0 else hist[k])
            + 2.0 * hist[k]
            + (hist[k + 1] if k + 1 < bins else hist[k])
        )
        if d_s > best_d:
            best_d = d_s
            best_k = k
    peak_price = round(grid[best_k], 2)
    cost_gap_pct = (cur_close - avg_cost) / avg_cost * 100.0 if avg_cost > 0 else 0.0

    if conc_90 <= 13.5 and winner_pct >= 75.0 and -3.0 <= cost_gap_pct <= 20.0:
        peak_tag = "⛰️低位单峰突破"
    elif conc_90 <= 14.5 and winner_pct >= 85.0:
        peak_tag = "🔒筹码单峰锁仓"
    elif conc_90 <= 13.5 and winner_pct < 75.0:
        peak_tag = "🧲低位筹码密集"
    elif winner_pct >= 92.0 and cost_gap_pct > 20.0:
        peak_tag = "🚀获利盘高控盘"
    elif winner_pct <= 30.0:
        peak_tag = "🧱上方套牢峰压制"
    elif conc_90 >= 22.0:
        peak_tag = "📊筹码双峰发散"
    else:
        peak_tag = "⚖️筹码换手均衡"

    return {
        "td9_count": td9_count,
        "td9_dir": td9_dir,
        "td9_label": td9_label,
        "winner_pct": winner_pct,
        "chip_avg_cost": round(avg_cost, 2),
        "chip_conc_90_pct": conc_90,
        "chip_peak_price": peak_price,
        "chip_peak_tag": peak_tag,
    }


def _sma_series(closes: list[float], period: int) -> list[float | None]:
    n = len(closes)
    out: list[float | None] = [None] * n
    if n < period:
        return out
    running = sum(closes[:period])
    out[period - 1] = running / period
    for i in range(period, n):
        running += closes[i] - closes[i - period]
        out[i] = running / period
    return out


def _spread_pct(values: list[float]) -> float:
    lo = min(values)
    hi = max(values)
    if lo <= 0:
        return 999.0
    return (hi - lo) / lo * 100.0


def evaluate_ma_alignment(rows: list[list[Any]], today_turnover_rate: float = 0.0) -> dict[str, Any]:
    """Compute MA5/10/20/60 convergence & breakout + TD9/CYQ chip metrics from daily OHLCV rows.

    Each row is [date, open, close, high, low, volume, ...].
    """
    td_cyq = evaluate_td9_and_chip_peak(rows, today_turnover_rate=today_turnover_rate)
    empty: dict[str, Any] = {
        "ma5": 0.0,
        "ma10": 0.0,
        "ma20": 0.0,
        "ma60": 0.0,
        "ma3_spread_pct": 999.0,
        "ma4_spread_pct": 999.0,
        "ma3_pre_min_spread_pct": 999.0,
        "ma4_pre_min_spread_pct": 999.0,
        "ma3_tight_days_10d": 0,
        "ma4_tight_days_10d": 0,
        "vol_ratio_5d": 1.0,
        "vol_ratio_1d": 1.0,
        "volume_surge_tag": "",
        "pierce_3_lines": False,
        "pierce_4_lines": False,
        "ma_align_stage": "未粘合",
        "ma_align_note": "",
        **td_cyq,
    }
    n = len(rows)
    if n < 20:
        return empty

    opens = [float(r[1]) for r in rows]
    closes = [float(r[2]) for r in rows]
    lows = [float(r[4]) for r in rows]
    vols = [float(r[5]) if len(r) > 5 and r[5] not in ("", None) else 0.0 for r in rows]

    s5 = _sma_series(closes, 5)
    s10 = _sma_series(closes, 10)
    s20 = _sma_series(closes, 20)
    s60 = _sma_series(closes, 60)

    t = n - 1
    ma5 = s5[t] or 0.0
    ma10 = s10[t] or 0.0
    ma20 = s20[t] or 0.0
    ma60 = s60[t] or 0.0

    # 3-line spreads (MA5/10/20)
    sp3_list: list[float | None] = [None] * n
    for i in range(19, n):
        v5, v10, v20 = s5[i], s10[i], s20[i]
        if v5 and v10 and v20:
            sp3_list[i] = _spread_pct([v5, v10, v20])

    # 4-line spreads (MA5/10/20/60)
    sp4_list: list[float | None] = [None] * n
    if n >= 60:
        for i in range(59, n):
            v5, v10, v20, v60 = s5[i], s10[i], s20[i], s60[i]
            if v5 and v10 and v20 and v60:
                sp4_list[i] = _spread_pct([v5, v10, v20, v60])

    ma3_sp = round(sp3_list[t], 2) if sp3_list[t] is not None else 999.0
    ma4_sp = round(sp4_list[t], 2) if sp4_list[t] is not None else 999.0

    # Pre-breakout 5 trading days min spread [t-5 .. t-1]
    pre3_vals = [sp3_list[i] for i in range(max(19, t - 5), t) if sp3_list[i] is not None]
    pre4_vals = [sp4_list[i] for i in range(max(59, t - 5), t) if sp4_list[i] is not None] if n >= 60 else []
    pre3_min = round(min(pre3_vals), 2) if pre3_vals else ma3_sp
    pre4_min = round(min(pre4_vals), 2) if pre4_vals else ma4_sp

    # Recent 10 trading days tight-convergence day counts [t-9 .. t]
    tight3_10d = sum(1 for i in range(max(19, t - 9), n) if sp3_list[i] is not None and sp3_list[i] <= 3.0)
    tight4_10d = (
        sum(1 for i in range(max(59, t - 9), n) if sp4_list[i] is not None and sp4_list[i] <= 3.5)
        if n >= 60
        else 0
    )

    # Volume ratio vs prior 5-day average volume & vs yesterday
    vol_ratio = 1.0
    if n >= 6:
        prev5_vol = sum(vols[t - 5 : t]) / 5.0
        if prev5_vol > 0 and vols[t] > 0:
            vol_ratio = round(vols[t] / prev5_vol, 2)
    vol_ratio_1d = 1.0
    if n >= 2 and vols[t - 1] > 0 and vols[t] > 0:
        vol_ratio_1d = round(vols[t] / vols[t - 1], 2)

    if vol_ratio >= 3.0 or (vol_ratio_1d >= 3.5 and vol_ratio >= 2.0):
        volume_surge_tag = "巨量起爆"
    elif vol_ratio >= 2.0 or (vol_ratio_1d >= 2.0 and vol_ratio >= 1.5):
        volume_surge_tag = "倍量放量"
    elif vol_ratio >= 1.5 or (vol_ratio_1d >= 1.6 and vol_ratio >= 1.25):
        volume_surge_tag = "温和放量"
    else:
        volume_surge_tag = ""

    cur_open = opens[t]
    cur_close = closes[t]
    cur_low = lows[t]
    prev_close = closes[t - 1]
    low_anchor = min(cur_open, prev_close, cur_low)

    # 3-line breakout / pierce check
    max3 = max(ma5, ma10, ma20)
    min3 = min(ma5, ma10, ma20)
    pierce_3 = (cur_close > max3) and (low_anchor <= min3 * 1.006)
    prev_max3 = max(s5[t - 1] or 0.0, s10[t - 1] or 0.0, s20[t - 1] or 0.0)
    breakout_3 = (cur_close > max3) and (prev_close <= prev_max3 * 1.005 or pierce_3)
    best3 = min(ma3_sp, pre3_min)

    # 4-line breakout / pierce check
    pierce_4 = False
    breakout_4 = False
    best4 = 999.0
    if n >= 60 and ma60 > 0:
        max4 = max(ma5, ma10, ma20, ma60)
        min4 = min(ma5, ma10, ma20, ma60)
        pierce_4 = (cur_close > max4) and (low_anchor <= min4 * 1.006)
        prev_max4 = max(
            s5[t - 1] or 0.0,
            s10[t - 1] or 0.0,
            s20[t - 1] or 0.0,
            s60[t - 1] or 0.0,
        )
        breakout_4 = (cur_close > max4) and (prev_close <= prev_max4 * 1.005 or pierce_4)
        best4 = min(ma4_sp, pre4_min)

    # 5-tier classification (4-line takes strict priority over 3-line)
    stage = "未粘合"
    note = f"MA5/10/20 离散 {ma3_sp:.1f}%" + (f" / MA5/10/20/60 离散 {ma4_sp:.1f}%" if n >= 60 else "")

    if n >= 60 and cur_close > max(ma5, ma10, ma20, ma60) and (
        (breakout_4 and best4 <= 3.5) or (pierce_4 and best4 <= 3.8)
    ):
        stage = "四线合一·刚突破"
        action = "一阳穿四线" if pierce_4 else "向上突破四线"
        note = (
            f"MA5/10/20/60 突破前最紧离散 {pre4_min:.1f}%（近10日粘合{tight4_10d}天），"
            f"今日{action}（当前离散 {ma4_sp:.1f}%，量比 {vol_ratio:.1f}x），长中短期成本共振起爆。"
        )
    elif n >= 60 and ma4_sp <= 3.0:
        stage = "四线合一·紧密粘合"
        note = (
            f"MA5/10/20/60 当日紧密粘合（离散度 {ma4_sp:.1f}%≤3.0%，近10日粘合{tight4_10d}天，"
            f"量比 {vol_ratio:.1f}x），长中短期筹码成本高度一致。"
        )
    elif cur_close > max3 and ((breakout_3 and best3 <= 3.0) or (pierce_3 and best3 <= 3.5)):
        stage = "三线合一·刚突破"
        action = "一阳穿三线" if pierce_3 else "向上突破三线"
        note = (
            f"MA5/10/20 突破前最紧离散 {pre3_min:.1f}%（近10日粘合{tight3_10d}天），"
            f"今日{action}（当前离散 {ma3_sp:.1f}%，量比 {vol_ratio:.1f}x），短中期均线收敛后放量启动。"
        )
    elif ma3_sp <= 3.0:
        stage = "三线合一·紧密粘合"
        note = (
            f"MA5/10/20 当日紧密粘合（离散度 {ma3_sp:.1f}%≤3.0%，近10日粘合{tight3_10d}天，"
            f"量比 {vol_ratio:.1f}x），短中期持仓成本高度趋同。"
        )

    return {
        "ma5": round(ma5, 2),
        "ma10": round(ma10, 2),
        "ma20": round(ma20, 2),
        "ma60": round(ma60, 2),
        "ma3_spread_pct": ma3_sp,
        "ma4_spread_pct": ma4_sp,
        "ma3_pre_min_spread_pct": pre3_min,
        "ma4_pre_min_spread_pct": pre4_min,
        "ma3_tight_days_10d": tight3_10d,
        "ma4_tight_days_10d": tight4_10d,
        "vol_ratio_5d": vol_ratio,
        "vol_ratio_1d": vol_ratio_1d,
        "volume_surge_tag": volume_surge_tag,
        "pierce_3_lines": pierce_3,
        "pierce_4_lines": pierce_4,
        "ma_align_stage": stage,
        "ma_align_note": note,
        **td_cyq,
    }


def evaluate_market_ma_candidate(
    rows: list[list[Any]],
    target_date_dash: str,
    today_turnover_rate: float = 0.0,
) -> dict[str, Any] | None:
    """Evaluate a single A-share stock for full-market 四线合一 / 三线合一 screening.

    Applies stricter non-ZT liquidity, bullish-breakout, and tight-coil quality filters
    so full-market output stays high-signal across 5,000+ stocks.
    Returns None if the stock does not pass full-market quality filters.
    """
    n = len(rows)
    if n < 21:
        return None
    last_date = str(rows[-1][0])[:10]
    if last_date != target_date_dash:
        return None  # Suspended or stale on target trading day

    cur_open = float(rows[-1][1])
    cur_close = float(rows[-1][2])
    prev_close = float(rows[-2][2])
    cur_vol = float(rows[-1][5]) if len(rows[-1]) > 5 and rows[-1][5] not in ("", None) else 0.0
    if cur_close <= 0 or prev_close <= 0:
        return None

    pct_chg = round((cur_close - prev_close) / prev_close * 100.0, 2)
    est_amount = round(cur_close * cur_vol * 100.0, 2)

    res = evaluate_ma_alignment(rows, today_turnover_rate=today_turnover_rate)
    stage = res["ma_align_stage"]
    if stage == "未粘合":
        return None

    vr = float(res["vol_ratio_5d"])
    is_4 = stage.startswith("四线")
    is_breakout = stage.endswith("刚突破")
    cur_sp = float(res["ma4_spread_pct"] if is_4 else res["ma3_spread_pct"])
    pre_sp = float(res["ma4_pre_min_spread_pct"] if is_4 else res["ma3_pre_min_spread_pct"])
    tdays = int(res["ma4_tight_days_10d"] if is_4 else res["ma3_tight_days_10d"])
    pierce = bool(res["pierce_4_lines"] if is_4 else res["pierce_3_lines"])

    # Quality gates across full market (filter out illiquid zombies & weak/bearish drift)
    if is_breakout:
        # Must be genuine bullish breakout: >= +2.0%, bullish body (or一字涨停), vol >= 1.2x, turnover >= 5000万
        if pct_chg < 2.0:
            return None
        if cur_close < cur_open and pct_chg < 9.5:
            return None
        if vr < 1.2 and pct_chg < 9.5:
            return None
        if est_amount < 5.0e7:
            return None
    else:
        # Tight convergence (潜伏蓄势): stricter dispersion & price holding inside/above MA knot
        if is_4:
            if cur_sp > 2.5 or est_amount < 8.0e7 or pct_chg < -1.5:
                return None
            ma_floor = min(res["ma5"], res["ma10"], res["ma20"], res["ma60"])
        else:
            if cur_sp > 1.8 or est_amount < 1.0e8 or pct_chg < -1.5:
                return None
            ma_floor = min(res["ma5"], res["ma10"], res["ma20"])
        if cur_close < ma_floor * 0.99:
            return None

    # Compute morphology quality score (0-100) for ranking
    base_map = {
        "四线合一·刚突破": 54.0,
        "四线合一·紧密粘合": 44.0,
        "三线合一·刚突破": 42.0,
        "三线合一·紧密粘合": 32.0,
    }
    q = base_map.get(stage, 30.0)
    best_sp = min(cur_sp, pre_sp)
    q += max(0.0, 18.0 - best_sp * 4.5)  # tighter -> higher score (up to +18)
    q += min(tdays, 10) * 1.2  # persistence (up to +12)
    if vr >= 2.5:
        q += 10.0
    elif vr >= 1.8:
        q += 7.0
    elif vr >= 1.3:
        q += 4.0
    if pierce:
        q += 5.0
    if pct_chg >= 9.5:
        q += 5.0
    elif pct_chg >= 5.0:
        q += 3.0
    elif pct_chg >= 2.0:
        q += 1.0

    return {
        "close_price": round(cur_close, 2),
        "pct_chg": pct_chg,
        "est_amount": est_amount,
        "ma_align_stage": stage,
        "ma5": res["ma5"],
        "ma10": res["ma10"],
        "ma20": res["ma20"],
        "ma60": res["ma60"],
        "ma3_spread_pct": res["ma3_spread_pct"],
        "ma4_spread_pct": res["ma4_spread_pct"],
        "pre_min_spread_pct": pre_sp,
        "tight_days_10d": tdays,
        "vol_ratio_5d": vr,
        "vol_ratio_1d": float(res.get("vol_ratio_1d") or 1.0),
        "volume_surge_tag": str(res.get("volume_surge_tag") or ""),
        "pierce_lines": pierce,
        "quality_score": round(min(100.0, q), 1),
        "ma_align_note": res["ma_align_note"],
    }
