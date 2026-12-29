"""Exchange-rule-accurate A-share 3-tier trading anomaly (异动) & anomaly-control (控异动) engine.

Implements official SSE / SZSE / BSE Trading Rules across all three regulatory tiers:

Tier 1 — 单日交易公开信息（单日龙虎榜异动，不发异动公告、不重置周期、不计入严重异动次数）:
  - 沪深主板: 日涨跌幅偏离值达 ±7%（前5）、日价格振幅达 15%（前5）、日换手率达 20%（前5）
  - 创业板 / 科创板: 有涨跌幅限制的日收盘涨跌幅达 ±15%（前5）、日振幅达 30%（前5）、日换手率达 30%（前5）
  - 北交所: 当日收盘涨跌幅达 ±20%（前5）、当日振幅达 30%（前5）、当日换手率达 20%（前5）

Tier 2 — 股票交易异常波动（3日普通异动，须发《股票交易异常波动公告》+ 披露3日龙虎榜，自公告日起重新起算）:
  - 累计偏离值公式:
      deviation(t-k -> t) = (P_t / P_{t-k} - 1) * 100 - (I_t / I_{t-k} - 1) * 100   (1 <= k <= 3)
  - 法定对应基准指数与阈值:
      * 沪市主板 (SH 主板): 上证A股指数 (sh000002) -> 连续3日偏离 ±20%（或连续3日日均换手≥前5日均值30倍且3日累换≥20%）
      * 深市主板 (SZ 主板): 深证A股指数 (sz399107) -> 连续3日偏离 ±20%（或连续3日日均换手≥前5日均值30倍且3日累换≥20%）
      * 创业板 (SZ 创业板): 创业板综指 (sz399102)  -> 连续3日偏离 ±30%
      * 科创板 (SH 科创板): 科创50指数 (sh000688)  -> 连续3日偏离 ±30%
      * 北交所 (BJ 北交所): 北证50指数 (bj899050)  -> 最近3个有成交交易日偏离 ±40%
  - 重置规则: 正向、负向或换手率触发异常波动公告后，下一交易日起均以触发日收盘价与指数点位重新起算。

Tier 3 — 股票交易严重异常波动（严重异动红线，触发10个交易日重点监控期、限制单分钟大额申报，存停牌核查风险）:
  - 适用板块: 沪深主板、创业板、科创板有涨跌幅限制股票（北交所现行规则暂未设 100%/200% 定量严重异动条款）
  - 三大触发红线（正向与负向独立判定）:
      1. 连续10个交易日内累计出现 4次（沪深主板）或 3次（创业板/科创板）同向（同正向或同负向）异常波动；
      2. 连续10个交易日内日收盘价格涨跌幅偏离值累计达到 +100%（正向）或 -50%（负向）；
      3. 连续30个交易日内日收盘价格涨跌幅偏离值累计达到 +200%（正向）或 -70%（负向）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BoardAnomalyRule:
    benchmark_symbol: str
    benchmark_name: str
    benchmark_code: str
    dev_3d_threshold: float  # % (20 / 30 / 40)
    count_10d_limit: int  # 4 (主板) / 3 (双创) / 0 (北交无定量次数严重异动)
    dev_10d_threshold: float  # +100%
    dev_10d_neg_threshold: float  # -50%
    dev_30d_threshold: float  # +200%
    dev_30d_neg_threshold: float  # -70%
    daily_limit_pct: float  # 10 / 20 / 30
    has_turnover_30x_rule: bool
    has_severe_quant_rule: bool


def get_board_anomaly_rule(market: str, board_type: str) -> BoardAnomalyRule:
    if board_type == "创业板":
        return BoardAnomalyRule(
            "sz399102", "创业板综", "399102", 30.0, 3, 100.0, -50.0, 200.0, -70.0, 20.0, False, True
        )
    if board_type == "科创板":
        return BoardAnomalyRule(
            "sh000688", "科创50", "000688", 30.0, 3, 100.0, -50.0, 200.0, -70.0, 20.0, False, True
        )
    if board_type == "北交所" or market == "BJ":
        return BoardAnomalyRule(
            "bj899050", "北证50", "899050", 40.0, 0, 999.0, -999.0, 999.0, -999.0, 30.0, False, False
        )
    if market == "SZ":
        return BoardAnomalyRule(
            "sz399107", "深证A指", "399107", 20.0, 4, 100.0, -50.0, 200.0, -70.0, 10.0, True, True
        )
    return BoardAnomalyRule(
        "sh000002", "上证A股", "000002", 20.0, 4, 100.0, -50.0, 200.0, -70.0, 10.0, True, True
    )


def _lookup_idx_close(date_str: str, idx_map: dict[str, float], sorted_idx_dates: list[str]) -> float | None:
    if date_str in idx_map:
        return idx_map[date_str]
    for d in reversed(sorted_idx_dates):
        if d <= date_str:
            return idx_map[d]
    return None


def _calc_dev(p_end: float, p_start: float, i_end: float | None, i_start: float | None) -> float:
    if p_start <= 0:
        return 0.0
    stock_ret = (p_end / p_start - 1.0) * 100.0
    idx_ret = (i_end / i_start - 1.0) * 100.0 if (i_end and i_start and i_start > 0) else 0.0
    return stock_ret - idx_ret


def _safe_cap_on_target_day(
    prices: list[float],
    idx_vals: list[float | None],
    target_idx: int,
    cur_i: float | None,
    pos_severe_reset: int,
    last_3d_reset: int,
    pos_trigger_indices: list[int],
    rule: BoardAnomalyRule,
) -> list[tuple[float, str]]:
    """Return [(max_safe_price, rule_name), ...] to avoid upside severe anomaly on `target_idx`."""
    if not rule.has_severe_quant_rule:
        return []
    caps: list[tuple[float, str]] = []

    # 1. 10-day +100% cap: window length 1..10 ending at target_idx -> base j in [max(pos_severe_reset, target_idx - 10), target_idx - 1]
    s10 = max(pos_severe_reset, target_idx - 10)
    min_p10 = float("inf")
    for j in range(s10, target_idx):
        if j < 0 or j >= len(prices):
            continue
        iv_j = idx_vals[j] if j < len(idx_vals) else cur_i
        idx_ratio = (cur_i / iv_j) if (cur_i and iv_j and iv_j > 0) else 1.0
        cp = prices[j] * (rule.dev_10d_threshold / 100.0 + idx_ratio)
        if cp < min_p10:
            min_p10 = cp
    if min_p10 < float("inf"):
        caps.append((min_p10, "10日涨幅偏离+100%"))

    # 2. 30-day +200% cap: window length 1..30 ending at target_idx -> base j in [max(pos_severe_reset, target_idx - 30), target_idx - 1]
    s30 = max(pos_severe_reset, target_idx - 30)
    min_p30 = float("inf")
    for j in range(s30, target_idx):
        if j < 0 or j >= len(prices):
            continue
        iv_j = idx_vals[j] if j < len(idx_vals) else cur_i
        idx_ratio = (cur_i / iv_j) if (cur_i and iv_j and iv_j > 0) else 1.0
        cp = prices[j] * (rule.dev_30d_threshold / 100.0 + idx_ratio)
        if cp < min_p30:
            min_p30 = cp
    if min_p30 < float("inf"):
        caps.append((min_p30, "30日涨幅偏离+200%"))

    # 3. 10-day N-times positive normal anomaly cap: 10-day window ending at target_idx is [target_idx - 9, target_idx]
    prior_pos_in_10d = sum(
        1
        for t in pos_trigger_indices
        if (target_idx - 9) <= t < target_idx and (pos_severe_reset == 0 or t > pos_severe_reset)
    )
    if rule.count_10d_limit > 0 and prior_pos_in_10d >= rule.count_10d_limit - 1:
        s3 = max(last_3d_reset, target_idx - 3)
        min_p3 = float("inf")
        for j in range(s3, target_idx):
            if j < 0 or j >= len(prices):
                continue
            iv_j = idx_vals[j] if j < len(idx_vals) else cur_i
            idx_ratio = (cur_i / iv_j) if (cur_i and iv_j and iv_j > 0) else 1.0
            cp = prices[j] * (rule.dev_3d_threshold / 100.0 + idx_ratio)
            if cp < min_p3:
                min_p3 = cp
        if min_p3 < float("inf"):
            caps.append((min_p3, f"10日{rule.count_10d_limit}次同正向异动"))

    caps.sort(key=lambda x: x[0])
    return caps


def evaluate_anomaly_control(
    market: str,
    board_type: str,
    recent_closes: list[tuple[str, float]],
    benchmark_series: dict[str, dict[str, float]],
    ann_tags: list[str] | None = None,
    ann_highlights: list[str] | None = None,
    recent_volumes: list[float] | None = None,
    today_turnover_rate: float = 0.0,
) -> dict[str, Any]:
    """Compute exact 3-tier SSE/SZSE/BSE anomaly status, triggered clauses & multi-board headroom."""
    rule = get_board_anomaly_rule(market, board_type)
    empty: dict[str, Any] = {
        "anomaly_benchmark": rule.benchmark_name,
        "dev_3d_pct": 0.0,
        "dev_3d_days": 1,
        "dev_10d_pct": 0.0,
        "dev_30d_pct": 0.0,
        "min_dev_10d_pct": 0.0,
        "normal_anomaly_10d_count": 0,
        "normal_anomaly_10d_limit": rule.count_10d_limit,
        "neg_anomaly_10d_count": 0,
        "triggered_3d_today": False,
        "trigger_3d_clause": "",
        "triggered_1d_lhb_today": False,
        "lhb_1d_clauses": [],
        "triggered_severe_today": False,
        "severe_direction": "",
        "next_zt_triggers_3d": False,
        "next_zt_dev_3d_pct": 0.0,
        "next_day_safe_3d_gain_pct": None,
        "next_day_safe_gain_pct": None,
        "severe_headroom_pct": None,
        "est_boards_to_severe": None,
        "tightest_severe_rule": "",
        "next_day_zt_triggers_severe": False,
        "recent_normal_triggers": [],
        "anomaly_control_stage": "安全区间",
        "anomaly_control_note": "日K样本不足，暂按安全区间处理",
        "anomaly_warning": False,
    }

    if len(recent_closes) < 4:
        return empty

    idx_map = benchmark_series.get(rule.benchmark_symbol) or {}
    if len(idx_map) < 5 and rule.benchmark_symbol == "bj899050":
        idx_map = benchmark_series.get("sz399107") or {}
    sorted_idx_dates = sorted(idx_map.keys())

    dates = [str(d)[:10] for d, _ in recent_closes]
    prices = [float(p) for _, p in recent_closes]
    idx_vals = [_lookup_idx_close(d, idx_map, sorted_idx_dates) for d in dates]
    n = len(prices)

    vols: list[float] = []
    if recent_volumes and len(recent_volumes) == n:
        vols = [max(0.0, float(v)) for v in recent_volumes]
    vol_today = vols[-1] if (vols and vols[-1] > 0) else 0.0

    # 1. Simulate all 3-day normal anomalies (positive ±thr, negative ±thr, and main-board 30x turnover)
    #    IMPORTANT: Under SSE/SZSE rules, ANY abnormal fluctuation announcement (up, down, or turnover)
    #    resets the 3-day base (`last_3d_reset = i`), while ONLY same-direction triggers count toward
    #    10-day 4-times / 3-times severe abnormal fluctuation!
    all_normal_triggers: list[dict[str, Any]] = []
    last_3d_reset = 0
    dev_3d_today = 0.0
    dev_3d_days = 1
    triggered_3d_today = False
    trigger_3d_clause = ""

    for i in range(1, n):
        best_pos = -999.0
        best_pos_k = 1
        best_pos_j = i - 1
        best_neg = 999.0
        best_neg_k = 1
        best_neg_j = i - 1

        for k in (1, 2, 3):
            j = i - k
            if j < last_3d_reset:
                continue
            d_val = _calc_dev(prices[i], prices[j], idx_vals[i], idx_vals[j])
            if d_val > best_pos:
                best_pos = d_val
                best_pos_k = k
                best_pos_j = j
            if d_val < best_neg:
                best_neg = d_val
                best_neg_k = k
                best_neg_j = j

        if i == n - 1:
            dev_3d_today = round(best_pos, 2) if best_pos > -900 else 0.0
            dev_3d_days = best_pos_k

        # Check main-board 30x turnover ratio + 20% 3-day cumulative turnover normal anomaly
        turn_hit = False
        turn_ratio = 0.0
        cum_tr3 = 0.0
        if rule.has_turnover_30x_rule and vols and vol_today > 0 and today_turnover_rate > 0 and i >= 7 and (i - 2) >= last_3d_reset:
            v3_avg = sum(vols[i - 2 : i + 1]) / 3.0
            v5_prev_avg = sum(vols[i - 7 : i - 2]) / 5.0
            if v5_prev_avg > 0:
                turn_ratio = v3_avg / v5_prev_avg
                cum_tr3 = sum(today_turnover_rate * (vols[m] / vol_today) for m in range(i - 2, i + 1))
                if turn_ratio >= 30.0 and cum_tr3 >= 20.0:
                    turn_hit = True

        if best_pos >= rule.dev_3d_threshold:
            span_txt = f"{dates[best_pos_j + 1][5:]}~{dates[i][5:]}" if best_pos_k > 1 else dates[i][5:]
            cl_txt = f"连续{best_pos_k}日涨幅偏离{best_pos:+.2f}%≥+{rule.dev_3d_threshold:.0f}%（{span_txt}，基准:{rule.benchmark_name}）"
            all_normal_triggers.append(
                {
                    "idx": i,
                    "date": dates[i],
                    "days": best_pos_k,
                    "dev_pct": round(best_pos, 2),
                    "direction": "up",
                    "clause": cl_txt,
                }
            )
            last_3d_reset = i
            if i == n - 1:
                triggered_3d_today = True
                trigger_3d_clause = cl_txt
        elif best_neg <= -rule.dev_3d_threshold:
            span_txt = f"{dates[best_neg_j + 1][5:]}~{dates[i][5:]}" if best_neg_k > 1 else dates[i][5:]
            cl_txt = f"连续{best_neg_k}日跌幅偏离{best_neg:+.2f}%≤-{rule.dev_3d_threshold:.0f}%（{span_txt}，基准:{rule.benchmark_name}）"
            all_normal_triggers.append(
                {
                    "idx": i,
                    "date": dates[i],
                    "days": best_neg_k,
                    "dev_pct": round(best_neg, 2),
                    "direction": "down",
                    "clause": cl_txt,
                }
            )
            last_3d_reset = i
        elif turn_hit:
            cl_txt = f"连续3日日均换手达前5日{turn_ratio:.1f}倍(≥30倍)且3日累换{cum_tr3:.1f}%(≥20%)"
            all_normal_triggers.append(
                {
                    "idx": i,
                    "date": dates[i],
                    "days": 3,
                    "dev_pct": round(best_pos if best_pos > -900 else 0.0, 2),
                    "direction": "up" if best_pos >= 0 else "down",
                    "clause": cl_txt,
                }
            )
            last_3d_reset = i
            if i == n - 1:
                triggered_3d_today = True
                trigger_3d_clause = cl_txt

    pos_trigger_indices = [t["idx"] for t in all_normal_triggers if t["direction"] == "up"]
    neg_trigger_indices = [t["idx"] for t in all_normal_triggers if t["direction"] == "down"]

    # 2. Simulate prior upside & downside severe anomalies separately
    pos_severe_reset = 0
    last_pos_severe_idx = -1
    last_pos_severe_clause = ""
    neg_severe_reset = 0
    last_neg_severe_idx = -1
    last_neg_severe_clause = ""

    if rule.has_severe_quant_rule:
        for i in range(1, n - 1):
            # Upside severe check on historical day i
            d10_up = max(
                (
                    _calc_dev(prices[i], prices[i - k], idx_vals[i], idx_vals[i - k])
                    for k in range(1, min(10, i - pos_severe_reset) + 1)
                ),
                default=0.0,
            )
            d30_up = max(
                (
                    _calc_dev(prices[i], prices[i - k], idx_vals[i], idx_vals[i - k])
                    for k in range(1, min(30, i - pos_severe_reset) + 1)
                ),
                default=0.0,
            )
            c10_up = sum(
                1
                for t in pos_trigger_indices
                if (i - 9) <= t <= i and (pos_severe_reset == 0 or t > pos_severe_reset)
            )
            if (
                d10_up >= rule.dev_10d_threshold
                or d30_up >= rule.dev_30d_threshold
                or (rule.count_10d_limit > 0 and c10_up >= rule.count_10d_limit)
            ):
                last_pos_severe_idx = i
                if d10_up >= rule.dev_10d_threshold:
                    last_pos_severe_clause = f"10日涨幅偏离+{d10_up:.1f}%≥+100%"
                elif d30_up >= rule.dev_30d_threshold:
                    last_pos_severe_clause = f"30日涨幅偏离+{d30_up:.1f}%≥+200%"
                else:
                    last_pos_severe_clause = f"10日内{c10_up}次同正向异动"
                pos_severe_reset = i

            # Downside severe check on historical day i (-50% in 10d, -70% in 30d, or N negative triggers in 10d)
            d10_dn = min(
                (
                    _calc_dev(prices[i], prices[i - k], idx_vals[i], idx_vals[i - k])
                    for k in range(1, min(10, i - neg_severe_reset) + 1)
                ),
                default=0.0,
            )
            d30_dn = min(
                (
                    _calc_dev(prices[i], prices[i - k], idx_vals[i], idx_vals[i - k])
                    for k in range(1, min(30, i - neg_severe_reset) + 1)
                ),
                default=0.0,
            )
            c10_dn = sum(
                1
                for t in neg_trigger_indices
                if (i - 9) <= t <= i and (neg_severe_reset == 0 or t > neg_severe_reset)
            )
            if (
                d10_dn <= rule.dev_10d_neg_threshold
                or d30_dn <= rule.dev_30d_neg_threshold
                or (rule.count_10d_limit > 0 and c10_dn >= rule.count_10d_limit)
            ):
                last_neg_severe_idx = i
                if d10_dn <= rule.dev_10d_neg_threshold:
                    last_neg_severe_clause = f"10日跌幅偏离{d10_dn:.1f}%≤-50%"
                elif d30_dn <= rule.dev_30d_neg_threshold:
                    last_neg_severe_clause = f"30日跌幅偏离{d30_dn:.1f}%≤-70%"
                else:
                    last_neg_severe_clause = f"10日内{c10_dn}次同负向异动"
                neg_severe_reset = i

    # Today's upside 10d/30d max deviations (since last upside severe reset) & raw rolling 10d min deviation
    dev_10d_today = round(
        max(
            (
                _calc_dev(prices[n - 1], prices[n - 1 - k], idx_vals[n - 1], idx_vals[n - 1 - k])
                for k in range(1, min(10, n - 1 - pos_severe_reset) + 1)
            ),
            default=0.0,
        ),
        2,
    )
    dev_30d_today = round(
        max(
            (
                _calc_dev(prices[n - 1], prices[n - 1 - k], idx_vals[n - 1], idx_vals[n - 1 - k])
                for k in range(1, min(30, n - 1 - pos_severe_reset) + 1)
            ),
            default=0.0,
        ),
        2,
    )
    min_dev_10d_rolling = round(
        min(
            (
                _calc_dev(prices[n - 1], prices[n - 1 - k], idx_vals[n - 1], idx_vals[n - 1 - k])
                for k in range(1, min(10, n - 1) + 1)
            ),
            default=0.0,
        ),
        2,
    )

    count_pos_10d = sum(
        1
        for t in pos_trigger_indices
        if (n - 10) <= t <= (n - 1) and (pos_severe_reset == 0 or t > pos_severe_reset)
    )
    count_neg_10d = sum(
        1
        for t in neg_trigger_indices
        if (n - 10) <= t <= (n - 1) and (neg_severe_reset == 0 or t > neg_severe_reset)
    )

    recent_normal_records = [
        {
            "date": tr["date"],
            "direction": tr["direction"],
            "dev_pct": tr["dev_pct"],
            "clause": tr["clause"],
        }
        for tr in all_normal_triggers
        if tr["idx"] >= (n - 10)
    ]

    # Check stock-only (exclude convertible bonds!) severe anomaly announcement
    stock_severe_anns = [
        a
        for a in (ann_highlights or [])
        if ("严重异常波动" in a or "停牌核查" in a) and not any(cb in a for cb in ("转债", "可转换公司债券"))
    ]
    has_severe_ann = bool(stock_severe_anns) or (
        "严重异动" in (ann_tags or []) and not any("转债" in a or "可转换" in a for a in (ann_highlights or []))
    )

    in_pos_severe_monitor = rule.has_severe_quant_rule and last_pos_severe_idx >= 0 and (n - 1 - last_pos_severe_idx) <= 10
    in_neg_severe_monitor = rule.has_severe_quant_rule and last_neg_severe_idx >= 0 and (n - 1 - last_neg_severe_idx) <= 10

    triggered_pos_severe_today = bool(
        rule.has_severe_quant_rule
        and (
            dev_10d_today >= rule.dev_10d_threshold
            or dev_30d_today >= rule.dev_30d_threshold
            or (rule.count_10d_limit > 0 and count_pos_10d >= rule.count_10d_limit)
        )
    )

    # Determine severe direction accurately
    severe_direction = ""
    if triggered_pos_severe_today or in_pos_severe_monitor:
        severe_direction = "up"
    elif in_neg_severe_monitor or (has_severe_ann and dev_10d_today < 45.0 and (min_dev_10d_rolling <= -35.0 or last_neg_severe_idx >= 0)):
        severe_direction = "down"
    elif has_severe_ann:
        severe_direction = "up" if dev_10d_today >= 45.0 else "down"

    eff_pos_severe_reset = (n - 1) if triggered_pos_severe_today else pos_severe_reset

    # 3. Forward Projection: Tomorrow (T+1) 3-day normal anomaly & T+1..T+6 multi-board severe headroom
    cur_p = prices[n - 1]
    cur_i = idx_vals[n - 1]
    step_mult = 1.0 + rule.daily_limit_pct / 100.0

    # 3A. Will tomorrow's limit-up trigger a 3-day positive normal anomaly?
    next_zt_triggers_3d = False
    next_zt_dev_3d_pct = 0.0
    next_day_safe_3d_gain_pct: float | None = None
    p_zt_next = cur_p * step_mult
    start_norm_next = max(last_3d_reset, n - 3)
    min_cap_p3_norm = float("inf")
    best_next_3d = -999.0
    for j in range(start_norm_next, n):
        d_next = _calc_dev(p_zt_next, prices[j], cur_i, idx_vals[j])
        if d_next > best_next_3d:
            best_next_3d = d_next
        idx_ratio = (cur_i / idx_vals[j]) if (cur_i and idx_vals[j] and idx_vals[j] > 0) else 1.0
        cp3 = prices[j] * (rule.dev_3d_threshold / 100.0 + idx_ratio)
        if cp3 < min_cap_p3_norm:
            min_cap_p3_norm = cp3
    if best_next_3d > -900:
        next_zt_dev_3d_pct = round(best_next_3d, 2)
    if next_zt_dev_3d_pct >= rule.dev_3d_threshold:
        next_zt_triggers_3d = True
        if min_cap_p3_norm < float("inf") and cur_p > 0:
            g3 = round((min_cap_p3_norm / cur_p - 1.0) * 100.0, 2)
            if g3 < rule.daily_limit_pct:
                next_day_safe_3d_gain_pct = g3

    # 3B. Tomorrow (T+1, index n) upside severe cap
    t1_caps = _safe_cap_on_target_day(
        prices=prices,
        idx_vals=idx_vals,
        target_idx=n,
        cur_i=cur_i,
        pos_severe_reset=eff_pos_severe_reset,
        last_3d_reset=last_3d_reset,
        pos_trigger_indices=pos_trigger_indices,
        rule=rule,
    )
    severe_headroom_pct: float | None = None
    tightest_rule = ""
    if t1_caps and cur_p > 0:
        min_cap_p, tightest_rule = t1_caps[0]
        severe_headroom_pct = round((min_cap_p / cur_p - 1.0) * 100.0, 2)

    next_day_zt_triggers_severe = bool(
        rule.has_severe_quant_rule
        and severe_headroom_pct is not None
        and severe_headroom_pct < (rule.daily_limit_pct - 0.15)
    )
    # Only expose `next_day_safe_gain_pct` when tomorrow's single-day gain can actually reach/breach the severe cap!
    next_day_safe_gain: float | None = (
        severe_headroom_pct if (next_day_zt_triggers_severe and severe_headroom_pct is not None) else None
    )

    # 3C. Multi-board forward simulation (m = 1..6 consecutive limit-ups) to compute exact remaining boards
    est_boards_to_severe: float | None = None
    if rule.has_severe_quant_rule and not triggered_pos_severe_today and cur_p > 0:
        sim_prices = list(prices)
        sim_idx = list(idx_vals)
        sim_pos_tr = list(pos_trigger_indices)
        sim_3d_rst = last_3d_reset
        for m in range(1, 7):
            target_idx = n - 1 + m
            p_prev = sim_prices[-1]
            p_m = p_prev * step_mult
            m_caps = _safe_cap_on_target_day(
                prices=sim_prices,
                idx_vals=sim_idx,
                target_idx=target_idx,
                cur_i=cur_i,
                pos_severe_reset=eff_pos_severe_reset,
                last_3d_reset=sim_3d_rst,
                pos_trigger_indices=sim_pos_tr,
                rule=rule,
            )
            if m_caps:
                cap_p_m, hit_rule_m = m_caps[0]
                gain_needed_m = (cap_p_m / p_prev - 1.0) * 100.0
                if gain_needed_m < (rule.daily_limit_pct - 0.15):
                    frac = max(0.05, min(0.99, max(0.0, gain_needed_m) / rule.daily_limit_pct))
                    est_boards_to_severe = round((m - 1) + frac, 1)
                    tightest_rule = hit_rule_m
                    break
            # Advance simulation day m as a sealed limit-up
            sim_prices.append(p_m)
            sim_idx.append(cur_i)
            best_sim_3d = max(
                (
                    _calc_dev(sim_prices[target_idx], sim_prices[j], cur_i, sim_idx[j])
                    for j in range(max(sim_3d_rst, target_idx - 3), target_idx)
                ),
                default=-999.0,
            )
            if best_sim_3d >= rule.dev_3d_threshold:
                sim_pos_tr.append(target_idx)
                sim_3d_rst = target_idx

    # 4. Classify 5-tier 控异动阶段 with clear, non-contradictory explanations
    pos_tr_dates_str = "、".join(
        f"{r['date'][5:]}({r['dev_pct']:+.1f}%)"
        for r in recent_normal_records
        if r["direction"] == "up"
    )

    if triggered_pos_severe_today or in_pos_severe_monitor or (has_severe_ann or in_neg_severe_monitor):
        stage = "已触严重异动"
        if severe_direction == "down":
            neg_why = last_neg_severe_clause or "前期连续大跌触发负向严重异常波动(10日跌幅≤-50%或同负向次数达标)"
            days_ago = (n - 1 - last_neg_severe_idx) if last_neg_severe_idx >= 0 else 1
            note = (
                f"【超跌负向严重异动·10日重点监控期】前期因{neg_why}（距今{days_ago}个交易日）触发严重异动公告，"
                f"当前处于重点监控期（限制单分钟大额/高频申报速率）；今日属超跌反抽首板（正向10日偏离仅{dev_10d_today:+.1f}%，非正向+100%压线）。"
            )
        else:
            reasons: list[str] = []
            if dev_10d_today >= rule.dev_10d_threshold:
                reasons.append(f"10日涨幅偏离{dev_10d_today:+.1f}%≥+100%")
            if dev_30d_today >= rule.dev_30d_threshold:
                reasons.append(f"30日涨幅偏离{dev_30d_today:+.1f}%≥+200%")
            if rule.count_10d_limit > 0 and count_pos_10d >= rule.count_10d_limit:
                reasons.append(f"10日内已达{count_pos_10d}/{rule.count_10d_limit}次同正向异动")
            if in_pos_severe_monitor and not reasons:
                reasons.append(
                    f"{dates[last_pos_severe_idx][5:]}已触{last_pos_severe_clause}(距今{n - 1 - last_pos_severe_idx}日，处10日重点监控期)"
                )
            if has_severe_ann and not reasons:
                reasons.append("近期已发布严重异常波动公告")
            note = f"已触正向严重异动红线（{'；'.join(reasons)}），进入10个交易日重点监控期，大额申报速率受限且存停牌核查风险。"
    elif next_day_zt_triggers_severe and next_day_safe_gain is not None:
        stage = "强控异动区"
        cap_txt = f"≤ {next_day_safe_gain:+.2f}%" if next_day_safe_gain > 0 else "需收绿压盘"
        note = (
            f"【明日压异动临界日】按{rule.benchmark_name}基准，明日收盘涨幅须控在 {cap_txt} 以内；"
            f"若明日继续涨停将直接触发【{tightest_rule}】（当前10日{dev_10d_today:+.1f}% / 30日{dev_30d_today:+.1f}% / "
            f"10日同正向{count_pos_10d}/{rule.count_10d_limit}次）。"
        )
    elif rule.has_severe_quant_rule and (
        (
            est_boards_to_severe is not None
            and est_boards_to_severe <= (2.15 if rule.daily_limit_pct >= 19.5 else 3.0)
        )
        or dev_10d_today >= 60.0
        or dev_30d_today >= 140.0
        or count_pos_10d >= 2
    ):
        stage = "控异动预警"
        bd_txt = f"预计再涨约 {est_boards_to_severe:.1f} 板触及【{tightest_rule}】" if est_boards_to_severe else f"逼近【{tightest_rule or '严重异动'}】"
        today_tr_prefix = f"今日已触发3日异动（{dev_3d_today:+.1f}%）且" if triggered_3d_today else ""
        hist_txt = f"［近10日正向异动日:{pos_tr_dates_str}］" if pos_tr_dates_str else ""
        note = (
            f"{today_tr_prefix}进入高位控异动预警区：{bd_txt}（明日若涨停尚不触严重异动；"
            f"当前10日偏离{dev_10d_today:+.1f}% / 30日{dev_30d_today:+.1f}% / 10日同正向{count_pos_10d}/{rule.count_10d_limit}次{hist_txt}）。"
        )
    elif triggered_3d_today or count_pos_10d >= 1:
        stage = "普通异动区"
        lim_str = f"{count_pos_10d}/{rule.count_10d_limit}次" if rule.count_10d_limit > 0 else f"{count_pos_10d}次"
        bd_tail = f"，距严重异动约剩 {est_boards_to_severe:.1f} 板空间" if est_boards_to_severe else "，距严重异动红线安全"
        if triggered_3d_today:
            note = (
                f"今日正式触发3日普通异常波动：{trigger_3d_clause}；须发异动公告并披露3日龙虎榜，"
                f"今日收盘后3日周期清零重算（近10日同正向累计{lim_str}，10日偏离{dev_10d_today:+.1f}%{bd_tail}）。"
            )
        else:
            nxt3_txt = (
                f"；明日若涨停预计3日偏离达{next_zt_dev_3d_pct:+.1f}%将触发新一轮3日异动"
                if next_zt_triggers_3d
                else ""
            )
            note = (
                f"近10日已触发过正向3日普通异动（{lim_str}：{pos_tr_dates_str}），当前新一轮{dev_3d_days}日偏离{dev_3d_today:+.1f}% / "
                f"10日{dev_10d_today:+.1f}%{nxt3_txt}{bd_tail}。"
            )
    else:
        stage = "安全区间"
        nxt3_txt = (
            f"（明日若继续涨停预计累计偏离{next_zt_dev_3d_pct:+.1f}%，将触发3日±{rule.dev_3d_threshold:.0f}%普通异动上榜）"
            if next_zt_triggers_3d
            else ""
        )
        note = (
            f"远离严重异动红线（基准{rule.benchmark_name}：当前{dev_3d_days}日偏离{dev_3d_today:+.1f}% / "
            f"10日{dev_10d_today:+.1f}% / 30日{dev_30d_today:+.1f}%）{nxt3_txt}。"
        )

    # Upside risk warning applies to true upside severe / next-day control (not post-crash rebound首板)
    anomaly_warn = stage == "强控异动区" or (stage == "已触严重异动" and severe_direction != "down")

    return {
        "anomaly_benchmark": rule.benchmark_name,
        "dev_3d_pct": dev_3d_today,
        "dev_3d_days": dev_3d_days,
        "dev_10d_pct": dev_10d_today,
        "dev_30d_pct": dev_30d_today,
        "min_dev_10d_pct": min_dev_10d_rolling,
        "normal_anomaly_10d_count": count_pos_10d,
        "normal_anomaly_10d_limit": rule.count_10d_limit,
        "neg_anomaly_10d_count": count_neg_10d,
        "triggered_3d_today": triggered_3d_today,
        "trigger_3d_clause": trigger_3d_clause,
        "triggered_1d_lhb_today": False,
        "lhb_1d_clauses": [],
        "triggered_severe_today": triggered_pos_severe_today,
        "severe_direction": severe_direction,
        "next_zt_triggers_3d": next_zt_triggers_3d,
        "next_zt_dev_3d_pct": next_zt_dev_3d_pct,
        "next_day_safe_3d_gain_pct": next_day_safe_3d_gain_pct,
        "next_day_safe_gain_pct": next_day_safe_gain,
        "severe_headroom_pct": severe_headroom_pct,
        "est_boards_to_severe": est_boards_to_severe,
        "tightest_severe_rule": tightest_rule,
        "next_day_zt_triggers_severe": next_day_zt_triggers_severe,
        "recent_normal_triggers": recent_normal_records,
        "anomaly_control_stage": stage,
        "anomaly_control_note": note,
        "anomaly_warning": anomaly_warn,
    }


def parse_lhb_anomaly_clauses(reasons: list[str] | None) -> tuple[bool, bool, list[str], list[str]]:
    """Classify official exchange LHB reasons into (hit_severe, hit_3d_normal, normal_3d_clauses, single_day_1d_clauses)."""
    hit_severe = False
    hit_3d = False
    clauses_3d: list[str] = []
    clauses_1d: list[str] = []

    for raw in reasons or []:
        r = str(raw or "").strip()
        if not r or "转债" in r:
            continue
        if any(k in r for k in ("10个交易日", "十个交易日", "30个交易日", "三十个交易日", "严重异常波动", "同向异常波动", "同正向", "同负向")):
            hit_severe = True
            clauses_3d.append(r)
            continue
        if any(k in r for k in ("连续三个交易日", "连续3个交易日", "最近3个有成交")):
            if "跌幅偏离" not in r and "价格跌幅" not in r:
                hit_3d = True
            short = (
                "3日涨幅偏离≥20%"
                if "20%" in r and "换手" not in r
                else (
                    "3日涨幅偏离≥30%"
                    if "30%" in r and "换手" not in r
                    else (
                        "3日涨跌偏离≥40%"
                        if "40%" in r
                        else ("3日换手均值30倍且累换≥20%" if "换手" in r else r)
                    )
                )
            )
            if short not in clauses_3d:
                clauses_3d.append(short)
            continue

        # Single-day LHB public disclosure clauses (Tier 1)
        if "偏离值" in r and "7%" in r:
            lbl = "单日涨幅偏离≥7%"
        elif ("涨幅" in r or "价格涨幅" in r) and "15%" in r:
            lbl = "双创单日涨幅≥15%"
        elif ("涨幅" in r or "价格涨幅" in r) and "20%" in r:
            lbl = "北交单日涨幅≥20%"
        elif "振幅" in r and "30%" in r:
            lbl = "单日振幅≥30%"
        elif "振幅" in r and "15%" in r:
            lbl = "单日振幅≥15%"
        elif "换手率" in r and "30%" in r:
            lbl = "单日换手≥30%"
        elif "换手率" in r and "20%" in r:
            lbl = "单日换手≥20%"
        elif "无价格涨跌幅限制" in r:
            lbl = "无涨跌幅限制新股/复牌"
        else:
            lbl = r
        if lbl not in clauses_1d:
            clauses_1d.append(lbl)

    return hit_severe, hit_3d, clauses_3d, clauses_1d


def finalize_zt_anomaly_triggers(zt_stocks: list[Any]) -> None:
    """Cross-verify mathematical anomaly evaluation with official LHB disclosure reasons & Fuyao monitor tags."""
    for s in zt_stocks or []:
        reasons = getattr(s, "lhb_reasons", None) or []
        hit_sev, hit_3d, c_3d, c_1d = parse_lhb_anomaly_clauses(reasons)

        if c_1d:
            s.triggered_1d_lhb_today = True
            s.lhb_1d_clauses = c_1d

        if hit_3d:
            if not getattr(s, "triggered_3d_today", False):
                s.triggered_3d_today = True
                if getattr(s, "normal_anomaly_10d_count", 0) == 0:
                    s.normal_anomaly_10d_count = 1
                if not getattr(s, "trigger_3d_clause", ""):
                    s.trigger_3d_clause = f"交易所龙虎榜确认：{ '、'.join(c_3d) }（3日偏离{s.dev_3d_pct:+.2f}%）"
                if s.anomaly_control_stage == "安全区间":
                    s.anomaly_control_stage = "普通异动区"
            elif c_3d and "龙虎榜已披露" not in getattr(s, "trigger_3d_clause", ""):
                s.trigger_3d_clause = f"{s.trigger_3d_clause}［✅龙虎榜已披露］"

        if hit_sev:
            s.triggered_severe_today = True
            s.anomaly_control_stage = "已触严重异动"
            if getattr(s, "dev_10d_pct", 0.0) >= 45.0:
                s.severe_direction = "up"
                s.anomaly_warning = True

        # Ensure downside post-crash monitor stocks never expose a misleading upside single-day cap
        if getattr(s, "anomaly_control_stage", "") == "已触严重异动" and getattr(s, "severe_direction", "") == "down":
            s.next_day_safe_gain_pct = None
            s.anomaly_warning = False
