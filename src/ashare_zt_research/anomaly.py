"""Exchange-rule-accurate A-share trading anomaly (异动) & anomaly-control (控异动) engine.

Implements official SSE / SZSE / BSE deviation calculation rules:
  deviation(t, k) = (P_t / P_{t-k} - 1) * 100 - (I_t / I_{t-k} - 1) * 100

Benchmark indices by board:
  - 沪市主板 (SH 主板): 上证A股指数 (sh000002) -> 3日±20%, 10日4次, 10日+100%, 30日+200%
  - 深市主板 (SZ 主板): 深证A指 (sz399107)     -> 3日±20%, 10日4次, 10日+100%, 30日+200%
  - 创业板 (SZ 创业板): 创业板综指 (sz399102)  -> 3日±30%, 10日3次, 10日+100%, 30日+200%
  - 科创板 (SH 科创板): 科创50 (sh000688)      -> 3日±30%, 10日3次, 10日+100%, 30日+200%
  - 北交所 (BJ 北交所): 北证50 (bj899050)      -> 3日±40%, 10日3次, 10日+100%, 30日+200%
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BoardAnomalyRule:
    benchmark_symbol: str
    benchmark_name: str
    dev_3d_threshold: float  # % (20 / 30 / 40)
    count_10d_limit: int  # 4 (主板) / 3 (双创/北交)
    dev_10d_threshold: float  # 100%
    dev_30d_threshold: float  # 200%
    daily_limit_pct: float  # 10 / 20 / 30


def get_board_anomaly_rule(market: str, board_type: str) -> BoardAnomalyRule:
    if board_type == "创业板":
        return BoardAnomalyRule("sz399102", "创业板综", 30.0, 3, 100.0, 200.0, 20.0)
    if board_type == "科创板":
        return BoardAnomalyRule("sh000688", "科创50", 30.0, 3, 100.0, 200.0, 20.0)
    if board_type == "北交所" or market == "BJ":
        return BoardAnomalyRule("bj899050", "北证50", 40.0, 3, 100.0, 200.0, 30.0)
    if market == "SZ":
        return BoardAnomalyRule("sz399107", "深证A指", 20.0, 4, 100.0, 200.0, 10.0)
    return BoardAnomalyRule("sh000002", "上证A股", 20.0, 4, 100.0, 200.0, 10.0)


def _lookup_idx_close(date_str: str, idx_map: dict[str, float], sorted_idx_dates: list[str]) -> float | None:
    if date_str in idx_map:
        return idx_map[date_str]
    # Fallback to nearest prior trading date in index series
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


def evaluate_anomaly_control(
    market: str,
    board_type: str,
    recent_closes: list[tuple[str, float]],
    benchmark_series: dict[str, dict[str, float]],
    ann_tags: list[str] | None = None,
) -> dict[str, Any]:
    """Compute exact 3d/10d/30d benchmark-adjusted deviations, 10d trigger counts & next-day control stage."""
    rule = get_board_anomaly_rule(market, board_type)
    empty: dict[str, Any] = {
        "anomaly_benchmark": rule.benchmark_name,
        "dev_3d_pct": 0.0,
        "dev_10d_pct": 0.0,
        "dev_30d_pct": 0.0,
        "normal_anomaly_10d_count": 0,
        "normal_anomaly_10d_limit": rule.count_10d_limit,
        "next_day_safe_gain_pct": None,
        "next_day_zt_triggers_severe": False,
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

    dates = [d for d, _ in recent_closes]
    prices = [float(p) for _, p in recent_closes]
    idx_vals = [_lookup_idx_close(d, idx_map, sorted_idx_dates) for d in dates]
    n = len(prices)

    # 1. Simulate 3-day positive normal anomalies with exchange reset-on-trigger rule
    normal_triggers: list[int] = []
    last_reset = 0
    dev_3d_today = 0.0
    triggered_normal_today = False
    for i in range(1, n):
        best_dev = -999.0
        for k in (1, 2, 3):
            j = i - k
            if j < last_reset:
                continue
            d_val = _calc_dev(prices[i], prices[j], idx_vals[i], idx_vals[j])
            if d_val > best_dev:
                best_dev = d_val
        if i == n - 1:
            dev_3d_today = round(best_dev, 2) if best_dev > -900 else 0.0
        if best_dev >= rule.dev_3d_threshold:
            normal_triggers.append(i)
            last_reset = i
            if i == n - 1:
                triggered_normal_today = True

    # Count normal positive anomalies within last 10 trading days [n-10, n-1]
    count_10d = sum(1 for t in normal_triggers if t >= n - 10)
    # Count normal anomalies that will still be inside tomorrow's 10-day window [n-9, n-1]
    count_next_9d = sum(1 for t in normal_triggers if t >= n - 9)

    # 2. Simulate prior severe anomalies (to detect if currently inside 10-day monitoring window & reset base)
    severe_reset = 0
    last_severe_idx = -1
    for i in range(1, n - 1):
        # Check 10d>=100% or 30d>=200% from severe_reset
        d10 = max(
            (
                _calc_dev(prices[i], prices[i - k], idx_vals[i], idx_vals[i - k])
                for k in range(1, min(10, i - severe_reset) + 1)
            ),
            default=0.0,
        )
        d30 = max(
            (
                _calc_dev(prices[i], prices[i - k], idx_vals[i], idx_vals[i - k])
                for k in range(1, min(30, i - severe_reset) + 1)
            ),
            default=0.0,
        )
        c10 = sum(1 for t in normal_triggers if max(severe_reset, i - 9) <= t <= i)
        if d10 >= rule.dev_10d_threshold or d30 >= rule.dev_30d_threshold or c10 >= rule.count_10d_limit:
            last_severe_idx = i
            severe_reset = i

    # Today's max 10-day & 30-day deviation since severe_reset
    dev_10d_today = max(
        (
            _calc_dev(prices[n - 1], prices[n - 1 - k], idx_vals[n - 1], idx_vals[n - 1 - k])
            for k in range(1, min(10, n - 1 - severe_reset) + 1)
        ),
        default=0.0,
    )
    dev_30d_today = max(
        (
            _calc_dev(prices[n - 1], prices[n - 1 - k], idx_vals[n - 1], idx_vals[n - 1 - k])
            for k in range(1, min(30, n - 1 - severe_reset) + 1)
        ),
        default=0.0,
    )
    dev_10d_today = round(dev_10d_today, 2)
    dev_30d_today = round(dev_30d_today, 2)

    in_recent_severe_monitor = (last_severe_idx >= 0 and (n - 1 - last_severe_idx) <= 10)
    has_severe_ann = "严重异动" in (ann_tags or [])
    triggered_severe_today = (
        dev_10d_today >= rule.dev_10d_threshold
        or dev_30d_today >= rule.dev_30d_threshold
        or count_10d >= rule.count_10d_limit
        or has_severe_ann
    )

    # 3. Compute tomorrow (T+1) maximum safe closing gain (%) assuming benchmark flat (I_{T+1} == I_T)
    cur_p = prices[n - 1]
    cur_i = idx_vals[n - 1]
    safe_caps: list[tuple[float, str]] = []

    # Cap A: Avoid 10-day +100% tomorrow (base j in [max(severe_reset, n-10), n-1] -> 1..9 days back from T+1)
    start_10 = max(severe_reset, n - 10)
    min_p10 = float("inf")
    for j in range(start_10, n):
        idx_ratio = (cur_i / idx_vals[j]) if (cur_i and idx_vals[j] and idx_vals[j] > 0) else 1.0
        # (P_next / P_j - 1) - (idx_ratio - 1) < 1.00  =>  P_next < P_j * (1.00 + idx_ratio)
        cap_p = prices[j] * (1.00 + idx_ratio)
        if cap_p < min_p10:
            min_p10 = cap_p
    if min_p10 < float("inf") and cur_p > 0:
        safe_caps.append(((min_p10 / cur_p - 1.0) * 100.0, "10日+100%严重异动"))

    # Cap B: Avoid 30-day +200% tomorrow (base j in [max(severe_reset, n-30), n-1] -> 1..29 days back from T+1)
    start_30 = max(severe_reset, n - 30)
    min_p30 = float("inf")
    for j in range(start_30, n):
        idx_ratio = (cur_i / idx_vals[j]) if (cur_i and idx_vals[j] and idx_vals[j] > 0) else 1.0
        # (P_next / P_j - 1) - (idx_ratio - 1) < 2.00  =>  P_next < P_j * (2.00 + idx_ratio)
        cap_p = prices[j] * (2.00 + idx_ratio)
        if cap_p < min_p30:
            min_p30 = cap_p
    if min_p30 < float("inf") and cur_p > 0:
        safe_caps.append(((min_p30 / cur_p - 1.0) * 100.0, "30日+200%严重异动"))

    # Cap C: Avoid triggering final normal anomaly that completes 10-day N-times severe anomaly
    if count_next_9d >= rule.count_10d_limit - 1:
        # Tomorrow's 3-day window base j in [max(last_reset, n-2), n-1] (1..2 days back from T+1; wait k<=3 -> j >= n-3)
        start_3 = max(last_reset, n - 3)
        min_p3 = float("inf")
        for j in range(start_3, n):
            idx_ratio = (cur_i / idx_vals[j]) if (cur_i and idx_vals[j] and idx_vals[j] > 0) else 1.0
            cap_p = prices[j] * (rule.dev_3d_threshold / 100.0 + idx_ratio)
            if cap_p < min_p3:
                min_p3 = cap_p
        if min_p3 < float("inf") and cur_p > 0:
            safe_caps.append(
                ((min_p3 / cur_p - 1.0) * 100.0, f"10日{rule.count_10d_limit}次同向异动")
            )

    safe_caps.sort(key=lambda x: x[0])
    tightest_gain, tightest_rule = safe_caps[0] if safe_caps else (99.0, "")
    next_day_safe_gain = round(tightest_gain, 2)
    next_day_zt_triggers = next_day_safe_gain < (rule.daily_limit_pct - 0.15)

    # Check if tomorrow's limit-up triggers a normal 3-day anomaly
    start_norm = max(last_reset, n - 3)
    p_zt_next = cur_p * (1.0 + rule.daily_limit_pct / 100.0)
    next_zt_triggers_normal = any(
        _calc_dev(p_zt_next, prices[j], cur_i, idx_vals[j]) >= rule.dev_3d_threshold
        for j in range(start_norm, n)
    )

    # 4. Classify控异动阶段 (5 tiers)
    if triggered_severe_today or in_recent_severe_monitor:
        stage = "已触严重异动"
        reasons = []
        if dev_10d_today >= rule.dev_10d_threshold:
            reasons.append(f"10日偏离{dev_10d_today:+.1f}%≥100%")
        if dev_30d_today >= rule.dev_30d_threshold:
            reasons.append(f"30日偏离{dev_30d_today:+.1f}%≥200%")
        if count_10d >= rule.count_10d_limit:
            reasons.append(f"10日内已{count_10d}次同向异动")
        if has_severe_ann:
            reasons.append("已发严重异动公告")
        if in_recent_severe_monitor and not reasons:
            reasons.append(f"距上次严重异动仅{n - 1 - last_severe_idx}日(10日重点监控期内)")
        note = f"已进入严格监管监控期（{'；'.join(reasons)}），大额申报受限且存停牌核查风险。"
    elif next_day_zt_triggers:
        stage = "强控异动区"
        cap_txt = f"≤ {next_day_safe_gain:+.1f}%" if next_day_safe_gain > -rule.daily_limit_pct else "需回调压盘"
        note = (
            f"已到强控异动临界点！按{rule.benchmark_name}基准，明日涨幅需控在 {cap_txt}，"
            f"若再封涨停将触发【{tightest_rule}】（当前10日偏离{dev_10d_today:+.1f}% / 30日{dev_30d_today:+.1f}% / 10日{count_10d}次）。"
        )
    elif (
        dev_10d_today >= 68.0
        or dev_30d_today >= 155.0
        or count_10d >= rule.count_10d_limit - 1
        or next_day_safe_gain <= rule.daily_limit_pct * 1.65
    ):
        stage = "控异动预警"
        note = (
            f"逼近控异动区间（距【{tightest_rule}】余量约 {next_day_safe_gain:+.1f}%，"
            f"10日偏离{dev_10d_today:+.1f}% / 30日{dev_30d_today:+.1f}% / 10日{count_10d}/{rule.count_10d_limit}次），后续1-2板将面临压异动。"
        )
    elif triggered_normal_today or count_10d >= 1:
        stage = "普通异动区"
        if triggered_normal_today:
            note = (
                f"今日已触发3日普通异动（{rule.benchmark_name}偏离{dev_3d_today:+.1f}%≥{rule.dev_3d_threshold:.0f}%，"
                f"10日累计{count_10d}/{rule.count_10d_limit}次），距严重异动尚有空间。"
            )
        else:
            note = (
                f"近10日已累计{count_10d}/{rule.count_10d_limit}次普通异动（当前3日偏离{dev_3d_today:+.1f}% / "
                f"10日{dev_10d_today:+.1f}%），暂距严重异动红线安全。"
            )
    else:
        stage = "安全区间"
        note = (
            f"远离异动红线（基准{rule.benchmark_name}：3日偏离{dev_3d_today:+.1f}% / "
            f"10日{dev_10d_today:+.1f}% / 30日{dev_30d_today:+.1f}%），短线接力空间充裕。"
        )

    return {
        "anomaly_benchmark": rule.benchmark_name,
        "dev_3d_pct": dev_3d_today,
        "dev_10d_pct": dev_10d_today,
        "dev_30d_pct": dev_30d_today,
        "normal_anomaly_10d_count": count_10d,
        "normal_anomaly_10d_limit": rule.count_10d_limit,
        "next_day_safe_gain_pct": next_day_safe_gain if abs(next_day_safe_gain) < 95 else None,
        "next_day_zt_triggers_severe": next_day_zt_triggers,
        "anomaly_control_stage": stage,
        "anomaly_control_note": note,
        "anomaly_warning": stage in ("已触严重异动", "强控异动区"),
    }
