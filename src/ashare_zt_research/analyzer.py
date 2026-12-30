"""Analytical engine: market sentiment, intraday limit-up process reconstruction, and theme clustering."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from typing import Any

import pandas as pd

from .anomaly import evaluate_anomaly_control, finalize_zt_anomaly_triggers
from .calendar_radar import build_key_calendar_tactics_radar
from .capital_inflow import enrich_capital_inflow_dual_outlook
from .fetcher import code_to_board_type, code_to_market, format_hhmmss, now_cst
from .fundamentals import (
    apply_fundamentals_to_zt_stocks,
    build_report_fundamentals_map,
    collect_visible_stocks_meta,
)
from .huatai import build_huatai_zhangle_radar
from .ma_align import classify_four_tier_order_flow
from .synthesis import build_omni_resonance_picks
from .lhb import (
    analyze_lhb_chip_structure,
    build_today_hot_money_radar,
    extract_stock_hot_money_profiles,
    get_hot_money_catalog,
    parse_lhb_seats,
)
from .models import (
    DailyResearchReport,
    DieTingStock,
    IndexQuote,
    IntradayBar,
    LHBStock,
    MarketMAAlignStock,
    MarketOverview,
    MarketSentiment,
    PreviousZTStock,
    StockZTDetail,
    ThemeCluster,
    TopHolder,
    ZhaBanStock,
)
from .policy import build_policy_radar
from .scoring import score_potential_stocks
from .seal_monitor import apply_seal_order_analysis
from .ths import apply_ths_cross_validation

# Tags that are structural/index/regional noise rather than actionable themes
EXCLUDE_CONCEPT_TAGS = {
    "融资融券",
    "深股通",
    "沪股通",
    "陆股通",
    "富时罗素",
    "标普概念",
    "MSCI中国",
    "中证500",
    "沪深300",
    "上证380",
    "深成500",
    "证金持股",
    "汇金持股",
    "养老金",
    "社保重仓",
    "QFII重仓",
    "转债标的",
    "破净股",
    "高股息",
    "微盘股",
    "小盘股",
    "百元股",
    "次新股",
    "注册制次新股",
    "专精特新",
    "独角兽",
    "参股新三板",
    "股权激励",
    "员工持股",
    "机构重仓",
    "HS300_",
    "SZ50_",
    "ZZ500",
}

# Broad umbrella concepts that should yield to sharper sub-themes when both have >=2 ZT stocks
BROAD_UMBRELLA_TAGS = {
    "国企改革",
    "央国企改革",
    "央企改革",
    "一带一路",
    "西部大开发",
    "成渝特区",
    "长三角一体化",
    "粤港澳",
    "京津冀",
    "新疆振兴",
    "东北振兴",
    "海峡西岸",
    "军工",
    "军民融合",
    "人工智能",
    "大数据",
    "云计算",
    "物联网",
    "5G概念",
    "区块链",
    "工业互联",
    "工业互联网",
    "数字经济",
    "通信技术",
    "信创",
    "国产软件",
    "电子商务",
    "网红经济",
    "跨境电商",
    "创投",
    "股权转让",
    "壳资源",
    "新能源车",
    "新能源汽车",
    "新能源",
    "机器人概念",
    "芯片概念",
    "国产芯片",
    "半导体概念",
    "华为概念",
    "汽车电子",
    "消费电子",
}


def format_zt_stats_label(zt_stats: str, consecutive_boards: int) -> str:
    """Convert '5/4' -> '5天4板', '1/1' -> '首板'."""
    raw = str(zt_stats or "").strip()
    if "/" in raw:
        parts = raw.split("/")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            days, boards = int(parts[0]), int(parts[1])
            if days == 1 and boards == 1:
                return "首板"
            if days == boards:
                return f"{boards}连板"
            return f"{days}天{boards}板"
    return "首板" if consecutive_boards <= 1 else f"{consecutive_boards}连板"


def format_yuan(val: float) -> str:
    """Human-readable CNY amount."""
    if abs(val) >= 1e8:
        return f"{val / 1e8:.2f}亿"
    if abs(val) >= 1e4:
        return f"{val / 1e4:.0f}万"
    return f"{val:.0f}元"


def classify_seal_session(first_seal_time: str) -> str:
    """Bucket first seal time into trading sessions."""
    t = first_seal_time or "--:--:--"
    if t <= "09:26:00":
        return "集合竞价(09:25)"
    if t <= "10:00:00":
        return "早盘前30分(09:30-10:00)"
    if t <= "11:30:05":
        return "上午盘(10:00-11:30)"
    if t < "14:30:00":
        return "午后盘(13:00-14:30)"
    return "尾盘(14:30-15:00)"


def classify_seal_pattern(
    first_seal_time: str,
    break_count: int,
    open_pct: float,
    intraday_low_pct: float,
    close_pct: float,
) -> str:
    """Classify intraday limit-up pattern into standard A-share categories."""
    is_auction_limit = first_seal_time <= "09:26:00"
    if is_auction_limit:
        if break_count == 0 and intraday_low_pct >= close_pct - 0.45:
            return "一字板"
        return "T字板"

    if break_count >= 2:
        return "烂板回封"
    if break_count == 1:
        return "分歧回封"

    # Zero breaks after continuous trading started
    if first_seal_time <= "09:35:00":
        return "早盘秒板"
    if first_seal_time <= "10:00:00":
        if open_pct <= 0.0 and intraday_low_pct <= -1.0:
            return "深水反核板"
        return "早盘强势板"
    if first_seal_time <= "11:30:05":
        return "上午震荡板"
    if first_seal_time >= "14:30:00":
        return "尾盘偷袭板"
    return "午后拉升板"


def _describe_open(open_pct: float, close_pct: float) -> str:
    if open_pct >= close_pct - 0.35:
        return f"竞价涨停一字开(+{open_pct:.2f}%)"
    if open_pct >= 5.0:
        return f"竞价大幅高开(+{open_pct:.2f}%)"
    if open_pct >= 1.5:
        return f"竞价高开(+{open_pct:.2f}%)"
    if open_pct > -1.0:
        sign = "+" if open_pct >= 0 else ""
        return f"平开附近({sign}{open_pct:.2f}%)"
    if open_pct > -4.0:
        return f"低开({open_pct:.2f}%)"
    return f"大幅低开({open_pct:.2f}%)"


def build_process_summary(stock: StockZTDetail) -> str:
    """Generate a concise natural-language summary of how the stock hit limit-up."""
    parts: list[str] = []

    if stock.intraday_bars:
        parts.append(_describe_open(stock.open_pct, stock.pct_chg))
        if stock.seal_pattern == "一字板":
            parts.append("全天一字封死未开板")
        elif stock.seal_pattern == "T字板":
            parts.append(
                f"盘中炸板{max(1, stock.break_count)}次，最低回落至{stock.intraday_low_pct:+.2f}%，"
                f"{stock.last_seal_time[:5]}回封至收盘"
            )
        else:
            if stock.intraday_low_pct < -1.5:
                parts.append(f"盘中下探至{stock.intraday_low_pct:+.2f}%后反抽拉升")
            elif stock.intraday_low_pct < stock.open_pct - 1.5:
                parts.append(f"盘中震荡最低回踩{stock.intraday_low_pct:+.2f}%")

            if stock.break_count == 0:
                parts.append(f"{stock.first_seal_time[:5]}首次封板并稳固至收盘")
            else:
                parts.append(
                    f"{stock.first_seal_time[:5]}首封，盘中炸板{stock.break_count}次，"
                    f"{stock.last_seal_time[:5]}最终回封"
                )
    else:
        if stock.first_seal_time <= "09:26:00" and stock.break_count == 0:
            parts.append("竞价09:25一字封板，全天未开板")
        elif stock.break_count == 0:
            parts.append(f"{stock.first_seal_time[:5]}封板，全天未开板")
        else:
            parts.append(
                f"{stock.first_seal_time[:5]}首封，盘中炸板{stock.break_count}次，"
                f"{stock.last_seal_time[:5]}回封至收盘"
            )

    parts.append(
        f"收盘封单{format_yuan(stock.seal_amount)}（占流通市值{stock.seal_to_mv_pct:.2f}%），"
        f"换手{stock.turnover_rate:.1f}%"
    )
    return "；".join(parts) + "。"


def _filter_concepts(raw_concepts: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for c in raw_concepts:
        name = str(c).strip()
        if not name or name in EXCLUDE_CONCEPT_TAGS or name in seen:
            continue
        if any(k in name for k in ("昨日", "近期", "百日", "热股", "板块", "亏损", "减持", "预增", "预亏")):
            continue
        seen.add(name)
        cleaned.append(name)
    return cleaned


def assign_primary_themes(stocks: list[StockZTDetail]) -> list[ThemeCluster]:
    """Cluster limit-up stocks into high-signal daily themes using specificity-weighted co-occurrence."""
    if not stocks:
        return []

    # Step 1: Collect candidate concept memberships
    concept_members: dict[str, list[StockZTDetail]] = defaultdict(list)
    for st in stocks:
        for c in st.concepts:
            concept_members[c].append(st)

    # Step 2: Score each concept with >= 2 limit-up stocks
    # Prioritize: sharper concepts (not broad umbrella), more members, higher consecutive boards, earlier seal
    def score_concept(tag: str, members: list[StockZTDetail]) -> float:
        n = len(members)
        if n < 2:
            return -1.0
        board_bonus = sum(max(1, m.consecutive_boards) ** 1.3 for m in members) * 0.9
        auction_bonus = sum(1.5 for m in members if m.first_seal_time <= "09:26:00")
        early_bonus = sum(0.6 for m in members if "09:26:00" < m.first_seal_time <= "10:00:00")
        umbrella_penalty = 0.28 if tag in BROAD_UMBRELLA_TAGS else 1.0
        # Slight penalty for mega-common tags that appear on > 40% of all ZT stocks
        overbroad_penalty = 0.65 if (len(stocks) >= 15 and n > len(stocks) * 0.40) else 1.0
        return (n * 2.4 + board_bonus + auction_bonus + early_bonus) * umbrella_penalty * overbroad_penalty

    # Iteratively pick the strongest remaining theme among unassigned stocks
    assigned_codes: set[str] = set()
    clusters_map: dict[str, list[StockZTDetail]] = defaultdict(list)

    while True:
        best_tag = None
        best_score = -1.0
        best_members: list[StockZTDetail] = []

        for tag, members in concept_members.items():
            rem = [m for m in members if m.code not in assigned_codes]
            if len(rem) < 2:
                continue
            sc = score_concept(tag, rem)
            if sc > best_score:
                best_score = sc
                best_tag = tag
                best_members = rem

        if not best_tag:
            break

        for m in best_members:
            m.primary_theme = best_tag
            assigned_codes.add(m.code)
            clusters_map[best_tag].append(m)

    # Step 3: For remaining unassigned stocks, check if they belong to an already formed active theme
    # (already covered above since we took all `rem` of best_tag, so remaining have no >=2 shared concept).
    # Group remaining by industry if >= 2 share the same industry, otherwise "独立/公告题材".
    unassigned = [s for s in stocks if s.code not in assigned_codes]
    ind_groups: dict[str, list[StockZTDetail]] = defaultdict(list)
    for st in unassigned:
        ind_groups[st.industry or "其他"].append(st)

    for ind, members in ind_groups.items():
        if len(members) >= 2:
            theme_name = f"{ind}（行业联动）"
            for m in members:
                m.primary_theme = theme_name
                clusters_map[theme_name].append(m)
        else:
            for m in members:
                m.primary_theme = "独立/公告题材"
                clusters_map["独立/公告题材"].append(m)

    # Step 4: Build sorted ThemeCluster objects
    clusters: list[ThemeCluster] = []
    for theme, members in clusters_map.items():
        members_sorted = sorted(
            members,
            key=lambda x: (-x.consecutive_boards, x.first_seal_time, -x.seal_amount),
        )
        clusters.append(
            ThemeCluster(
                theme=theme,
                count=len(members_sorted),
                max_boards=max(m.consecutive_boards for m in members_sorted),
                total_seal_amount=sum(m.seal_amount for m in members_sorted),
                total_turnover_amount=sum(m.turnover_amount for m in members_sorted),
                earliest_seal_time=min(m.first_seal_time for m in members_sorted),
                stocks=members_sorted,
            )
        )

    # Keep "独立/公告题材" at the bottom; sort others by count desc, max_boards desc, seal desc
    clusters.sort(
        key=lambda c: (
            1 if c.theme == "独立/公告题材" else 0,
            -c.count,
            -c.max_boards,
            -c.total_seal_amount,
        )
    )
    return clusters


def build_ladder(stocks: list[StockZTDetail]) -> dict[str, list[StockZTDetail]]:
    """Group stocks into consecutive-board ladder buckets (e.g., 3连板, 2连板, 高频反包, 首板)."""
    buckets: dict[str, list[StockZTDetail]] = {}
    by_boards: dict[int, list[StockZTDetail]] = defaultdict(list)
    fanbao: list[StockZTDetail] = []
    pure_shouban: list[StockZTDetail] = []

    for st in stocks:
        if st.consecutive_boards >= 2:
            by_boards[st.consecutive_boards].append(st)
        else:
            # Check if it's a multi-board-in-N-days rebound ("反包", e.g., 11/6, 6/4)
            is_fanbao = False
            if "/" in st.zt_stats:
                p = st.zt_stats.split("/")
                if len(p) == 2 and p[1].isdigit() and int(p[1]) >= 2:
                    is_fanbao = True
            if is_fanbao:
                fanbao.append(st)
            else:
                pure_shouban.append(st)

    for b in sorted(by_boards.keys(), reverse=True):
        buckets[f"{b}连板"] = sorted(by_boards[b], key=lambda x: (x.first_seal_time, -x.seal_amount))

    if fanbao:
        buckets["高频反包（非连续多板）"] = sorted(
            fanbao, key=lambda x: (x.first_seal_time, -x.seal_amount)
        )
    if pure_shouban:
        buckets["首板"] = sorted(pure_shouban, key=lambda x: (x.first_seal_time, -x.seal_amount))

    return buckets


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        if pd.isna(val):
            return default
        return float(val)
    except Exception:
        return default


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        if pd.isna(val):
            return default
        return int(float(val))
    except Exception:
        return default


def build_daily_report(
    date_yyyymmdd: str,
    zt_df: pd.DataFrame,
    zb_df: pd.DataFrame,
    dt_df: pd.DataFrame,
    prev_zt_df: pd.DataFrame,
    concepts_map: dict[str, dict[str, Any]],
    intraday_map: dict[str, dict[str, Any]],
    lhb_df: pd.DataFrame | None = None,
    lhb_seats_map: dict[str, dict[str, Any]] | None = None,
    cctv_date: str = "",
    cctv_rows: list[dict[str, Any]] | None = None,
    gov_rows: list[dict[str, Any]] | None = None,
    flash_rows: list[dict[str, Any]] | None = None,
    fund_flow_map: dict[str, dict[str, Any]] | None = None,
    shareholders_map: dict[str, dict[str, Any]] | None = None,
    market_overview_raw: dict[str, Any] | None = None,
    kline_map: dict[str, dict[str, Any]] | None = None,
    margin_map: dict[str, dict[str, Any]] | None = None,
    finance_ann_map: dict[str, dict[str, Any]] | None = None,
    benchmark_series: dict[str, dict[str, float]] | None = None,
    ths_sector_raw: dict[str, Any] | None = None,
    fuyao_raw: dict[str, Any] | None = None,
    market_ma_scan_raw: dict[str, Any] | None = None,
    big_money_radar_raw: dict[str, Any] | None = None,
    counter_trend_raw: dict[str, Any] | None = None,
    capital_inflow_raw: dict[str, Any] | None = None,
    omni_verification_raw: dict[str, Any] | None = None,
    seal_events_raw: dict[str, dict[str, Any]] | None = None,
    fetcher: Any = None,
) -> DailyResearchReport:
    """Assemble the complete analyzed DailyResearchReport."""
    date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"

    # 1. Parse ZT stocks
    zt_stocks: list[StockZTDetail] = []
    for _, row in zt_df.iterrows():
        code = str(row.get("代码", "")).zfill(6)
        name = str(row.get("名称", "")).strip()
        pct_chg = round(_safe_float(row.get("涨跌幅")), 2)
        close_price = _safe_float(row.get("最新价"))
        turnover_amount = _safe_float(row.get("成交额"))
        circ_mv = _safe_float(row.get("流通市值"))
        total_mv = _safe_float(row.get("总市值"))
        turnover_rate = round(_safe_float(row.get("换手率")), 2)
        seal_amount = _safe_float(row.get("封板资金"))
        first_seal = format_hhmmss(row.get("首次封板时间"))
        last_seal = format_hhmmss(row.get("最后封板时间"))
        break_count = _safe_int(row.get("炸板次数"))
        zt_stats = str(row.get("涨停统计", "1/1")).strip()
        boards = max(1, _safe_int(row.get("连板数"), 1))
        industry = str(row.get("所属行业", "其他")).strip() or "其他"

        # Pre-close estimation & intraday override
        est_pre_close = round(close_price / (1.0 + pct_chg / 100.0), 4) if (100 + pct_chg) != 0 else close_price
        intra_raw = intraday_map.get(code) or {}
        raw_bars = intra_raw.get("bars") or []
        pre_close = _safe_float(intra_raw.get("pre_close"), est_pre_close) or est_pre_close
        intra_source = str(intra_raw.get("source") or "none")

        bars: list[IntradayBar] = []
        for b in raw_bars:
            bars.append(
                IntradayBar(
                    time=str(b["time"]),
                    open=float(b["open"]),
                    close=float(b["close"]),
                    high=float(b["high"]),
                    low=float(b["low"]),
                    volume=float(b["volume"]),
                    amount=float(b["amount"]),
                    avg_price=float(b.get("avg_price", b["close"])),
                    pct_chg=float(b.get("pct_chg", 0.0)),
                )
            )

        # Keep continuous trading bars (>= 09:25) for open/low computation
        open_price = close_price
        intraday_low_price = close_price
        if bars:
            bar_0925 = next((b for b in bars if b.time == "09:25" and b.close > 0), None)
            cont_bars = [b for b in bars if b.time >= "09:30" and b.close > 0]
            if bar_0925:
                open_price = bar_0925.close
            elif cont_bars:
                open_price = cont_bars[0].open
            else:
                open_price = bars[0].open

            low_candidates = [b.low for b in cont_bars if b.low > 0] or [b.low for b in bars if b.low > 0]
            if open_price > 0:
                low_candidates.append(open_price)
            intraday_low_price = min(low_candidates) if low_candidates else close_price

        open_pct = round((open_price - pre_close) / pre_close * 100.0, 2) if pre_close > 0 else pct_chg
        intraday_low_pct = (
            round((intraday_low_price - pre_close) / pre_close * 100.0, 2) if pre_close > 0 else pct_chg
        )

        # Clean concepts & main business
        c_info = concepts_map.get(code) or {}
        concepts = _filter_concepts(c_info.get("concepts") or [])
        main_biz = str(c_info.get("main_business") or "").strip()

        # Capital flow fields (Sina MoneyFlow: 4-tier breakdown)
        ff_info = (fund_flow_map or {}).get(code) or {}
        ff_day = ff_info.get("day") or {}
        ff_source = str(ff_info.get("source") or "none")
        main_net_amt = _safe_float(ff_day.get("main_net"))
        super_net_amt = _safe_float(ff_day.get("super_net"))
        large_net_amt = _safe_float(ff_day.get("large_net"))
        mid_net_amt = _safe_float(ff_day.get("mid_net"))
        small_net_amt = _safe_float(ff_day.get("small_net"))
        main_net_pct = round(_safe_float(ff_day.get("main_pct")), 2)
        super_net_pct = round(_safe_float(ff_day.get("super_pct")), 2)
        split_info = (
            classify_four_tier_order_flow(super_net_amt, large_net_amt, mid_net_amt, small_net_amt, turnover_amount)
            if ff_source == "sina"
            else {"large_net_pct": 0.0, "mid_net_pct": 0.0, "small_net_pct": 0.0, "order_split_tag": ""}
        )
        main_net_5d = _safe_float(ff_info.get("main_net_5d"))
        pos_days_5d = _safe_int(ff_info.get("pos_days_5d"))

        # Shareholder structure, real free MV & upcoming unlock check
        sh_info = (shareholders_map or {}).get(code) or {}
        top10_free_ratio = round(_safe_float(sh_info.get("top10_free_ratio_pct")), 2)
        major5_free_ratio = round(_safe_float(sh_info.get("major5_free_ratio_pct")), 2)
        real_free_mv = (
            round(circ_mv * max(0.05, 1.0 - major5_free_ratio / 100.0), 2) if circ_mv > 0 else 0.0
        )
        seal_to_real_mv = round(seal_amount / real_free_mv * 100.0, 2) if real_free_mv > 0 else 0.0
        top_holders = [
            TopHolder(
                rank=int(h.get("rank", idx + 1)),
                name=str(h.get("name", "")),
                holder_type=str(h.get("holder_type", "")),
                hold_ratio_pct=round(_safe_float(h.get("hold_ratio_pct")), 2),
                change_label=str(h.get("change_label", "")),
            )
            for idx, h in enumerate(sh_info.get("top_holders") or [])
        ]

        # Find nearest upcoming restricted share unlock (>= trade_date, within 90 days)
        trade_dt = datetime.strptime(date_dash, "%Y-%m-%d")
        unlock_date = ""
        unlock_days = -1
        unlock_ratio = 0.0
        unlock_type = ""
        unlock_warn = False
        upcoming: list[tuple[int, str, float, str]] = []
        for u in sh_info.get("unlocks") or []:
            ld = str(u.get("lift_date") or "")[:10]
            try:
                udt = datetime.strptime(ld, "%Y-%m-%d")
                diff = (udt - trade_dt).days
                if 0 <= diff <= 90:
                    upcoming.append((diff, ld, _safe_float(u.get("ratio_pct")), str(u.get("lift_type") or "")))
            except Exception:
                continue
        if upcoming:
            upcoming.sort(key=lambda x: x[0])
            unlock_days, unlock_date, unlock_ratio, unlock_type = upcoming[0]
            if (unlock_days <= 45 and unlock_ratio >= 5.0) or (unlock_days <= 15 and unlock_ratio >= 2.0):
                unlock_warn = True

        # Technical trend, breakout & exchange-rule anomaly control (260d qfq K-line)
        k_info = (kline_map or {}).get(code) or {}
        ma_status = str(k_info.get("ma_status") or "")
        breakout_60d = bool(k_info.get("breakout_60d"))
        breakout_250d = bool(k_info.get("breakout_250d"))
        dd_250 = round(_safe_float(k_info.get("drawdown_250d_pct")), 2)
        gain_10d = round(_safe_float(k_info.get("gain_10d_pct")), 2)
        gain_30d = round(_safe_float(k_info.get("gain_30d_pct")), 2)
        board_t = code_to_board_type(code)
        mkt = code_to_market(code)

        # Margin financing (两融)
        m_info = (margin_map or {}).get(code)
        is_margin = m_info is not None
        margin_bal = _safe_float((m_info or {}).get("rz_balance"))
        margin_buy = _safe_float((m_info or {}).get("rz_buy"))
        margin_net = _safe_float((m_info or {}).get("rz_net"))
        margin_buy_ratio = round(margin_buy / turnover_amount * 100.0, 2) if (is_margin and turnover_amount > 0) else 0.0

        # Fundamentals & 15-day key announcements
        fa_info = (finance_ann_map or {}).get(code) or {}
        net_profit_val = fa_info.get("net_profit")
        is_loss = (net_profit_val is not None and float(net_profit_val) < 0)
        ann_tags: list[str] = []
        ann_highlights: list[str] = []
        reduce_warn = False
        for ann in fa_info.get("announcements") or []:
            t = str(ann.get("title") or "")
            nd = str(ann.get("date") or "")
            matched_tag = ""
            if any(k in t for k in ("减持计划", "预披露", "拟减持", "大股东减持", "董监高减持")):
                matched_tag = "减持计划"
                reduce_warn = True
            elif any(k in t for k in ("立案", "行政处罚", "警示函", "监管函", "责令改正", "问询函")):
                matched_tag = "监管问询"
                if any(k in t for k in ("立案", "行政处罚")):
                    reduce_warn = True
            elif any(k in t for k in ("重大资产重组", "发行股份购买", "收购", "控制权变更", "实际控制人变更", "股权转让")):
                matched_tag = "并购重组"
            elif any(k in t for k in ("回购", "增持计划", "拟增持")):
                matched_tag = "回购增持"
            elif any(k in t for k in ("业绩预告", "业绩快报", "预增", "扭亏")):
                matched_tag = "业绩催化"
            elif any(k in t for k in ("严重异常波动", "停牌核查")) and not any(cb in t for cb in ("转债", "可转换公司债券")):
                matched_tag = "严重异动"
            elif "异常波动" in t and not any(cb in t for cb in ("转债", "可转换公司债券")):
                matched_tag = "异动公告"
            if matched_tag:
                if matched_tag not in ann_tags:
                    ann_tags.append(matched_tag)
                ann_highlights.append(f"[{nd}] {t}")

        # Exact benchmark-adjusted anomaly &控异动 evaluation
        raw_rc = k_info.get("recent_closes") or []
        recent_closes = [(str(x[0]), float(x[1])) for x in raw_rc if isinstance(x, (list, tuple)) and len(x) >= 2]
        raw_rv = k_info.get("recent_volumes") or []
        recent_volumes = [float(v) for v in raw_rv] if len(raw_rv) == len(recent_closes) else None
        anom = evaluate_anomaly_control(
            market=mkt,
            board_type=board_t,
            recent_closes=recent_closes,
            benchmark_series=benchmark_series or {},
            ann_tags=ann_tags,
            ann_highlights=ann_highlights,
            recent_volumes=recent_volumes,
            today_turnover_rate=turnover_rate,
        )
        anomaly_warn = bool(anom.get("anomaly_warning"))

        seal_to_mv = round(seal_amount / circ_mv * 100.0, 2) if circ_mv > 0 else 0.0
        seal_to_amt = round(seal_amount / turnover_amount * 100.0, 2) if turnover_amount > 0 else 0.0

        pattern = classify_seal_pattern(first_seal, break_count, open_pct, intraday_low_pct, pct_chg)
        session = classify_seal_session(first_seal)

        # Keep bars from 09:25 onward for clean plotting (drop 09:15-09:24 pre-auction ticks)
        plot_bars = [b for b in bars if b.time >= "09:25"]

        st = StockZTDetail(
            code=code,
            name=name,
            market=code_to_market(code),
            board_type=code_to_board_type(code),
            pct_chg=pct_chg,
            close_price=close_price,
            pre_close=round(pre_close, 3),
            limit_up_price=close_price,
            turnover_amount=turnover_amount,
            circulating_mv=circ_mv,
            total_mv=total_mv,
            turnover_rate=turnover_rate,
            seal_amount=seal_amount,
            seal_to_mv_pct=seal_to_mv,
            seal_to_amount_pct=seal_to_amt,
            first_seal_time=first_seal,
            last_seal_time=last_seal,
            break_count=break_count,
            zt_stats=zt_stats,
            zt_stats_label=format_zt_stats_label(zt_stats, boards),
            consecutive_boards=boards,
            industry=industry,
            concepts=concepts,
            main_business=main_biz,
            open_price=round(open_price, 3),
            open_pct=open_pct,
            intraday_low_price=round(intraday_low_price, 3),
            intraday_low_pct=intraday_low_pct,
            seal_pattern=pattern,
            seal_session=session,
            intraday_source=intra_source,
            intraday_bars=plot_bars,
            main_net_amount=main_net_amt,
            super_net_amount=super_net_amt,
            large_net_amount=large_net_amt,
            mid_net_amount=mid_net_amt,
            small_net_amount=small_net_amt,
            main_net_pct=main_net_pct,
            super_net_pct=super_net_pct,
            large_net_pct=round(_safe_float(ff_day.get("large_pct"), split_info["large_net_pct"]), 2),
            mid_net_pct=round(_safe_float(ff_day.get("mid_pct"), split_info["mid_net_pct"]), 2),
            small_net_pct=round(_safe_float(ff_day.get("small_pct"), split_info["small_net_pct"]), 2),
            order_split_tag=str(split_info["order_split_tag"]),
            main_net_5d=main_net_5d,
            pos_flow_days_5d=pos_days_5d,
            flow_source=ff_source,
            holder_report_date=str(sh_info.get("holder_report_date") or ""),
            actual_controller=str(sh_info.get("actual_controller") or ""),
            top10_free_ratio_pct=top10_free_ratio,
            major5_free_ratio_pct=major5_free_ratio,
            real_free_mv=real_free_mv,
            seal_to_real_mv_pct=seal_to_real_mv,
            inst_total_ratio_pct=round(_safe_float(sh_info.get("inst_total_ratio_pct")), 2),
            pro_inst_ratio_pct=round(_safe_float(sh_info.get("pro_inst_ratio_pct")), 2),
            holder_num=_safe_int(sh_info.get("holder_num")),
            holder_num_chg_pct=round(_safe_float(sh_info.get("holder_num_chg_pct")), 2),
            holder_num_date=str(sh_info.get("holder_num_date") or ""),
            hold_focus=str(sh_info.get("hold_focus") or ""),
            top_holders=top_holders,
            upcoming_unlock_date=unlock_date,
            upcoming_unlock_days=unlock_days,
            upcoming_unlock_ratio_pct=round(unlock_ratio, 2),
            upcoming_unlock_type=unlock_type,
            unlock_warning=unlock_warn,
            ma_status=ma_status,
            ma5=round(_safe_float(k_info.get("ma5")), 2),
            ma10=round(_safe_float(k_info.get("ma10")), 2),
            ma20=round(_safe_float(k_info.get("ma20")), 2),
            ma60=round(_safe_float(k_info.get("ma60")), 2),
            ma3_spread_pct=round(_safe_float(k_info.get("ma3_spread_pct"), 999.0), 2),
            ma4_spread_pct=round(_safe_float(k_info.get("ma4_spread_pct"), 999.0), 2),
            ma3_pre_min_spread_pct=round(_safe_float(k_info.get("ma3_pre_min_spread_pct"), 999.0), 2),
            ma4_pre_min_spread_pct=round(_safe_float(k_info.get("ma4_pre_min_spread_pct"), 999.0), 2),
            ma3_tight_days_10d=_safe_int(k_info.get("ma3_tight_days_10d")),
            ma4_tight_days_10d=_safe_int(k_info.get("ma4_tight_days_10d")),
            vol_ratio_5d=round(_safe_float(k_info.get("vol_ratio_5d"), 1.0), 2),
            vol_ratio_1d=round(_safe_float(k_info.get("vol_ratio_1d"), 1.0), 2),
            volume_surge_tag=str(k_info.get("volume_surge_tag") or ""),
            pierce_3_lines=bool(k_info.get("pierce_3_lines")),
            pierce_4_lines=bool(k_info.get("pierce_4_lines")),
            ma_align_stage=str(k_info.get("ma_align_stage") or "未粘合"),
            ma_align_note=str(k_info.get("ma_align_note") or ""),
            breakout_60d=breakout_60d,
            breakout_250d=breakout_250d,
            drawdown_250d_pct=dd_250,
            gain_10d_pct=gain_10d,
            gain_30d_pct=gain_30d,
            anomaly_warning=anomaly_warn,
            anomaly_benchmark=str(anom.get("anomaly_benchmark") or ""),
            dev_3d_pct=round(_safe_float(anom.get("dev_3d_pct")), 2),
            dev_3d_days=_safe_int(anom.get("dev_3d_days"), 1),
            dev_10d_pct=round(_safe_float(anom.get("dev_10d_pct")), 2),
            dev_30d_pct=round(_safe_float(anom.get("dev_30d_pct")), 2),
            min_dev_10d_pct=round(_safe_float(anom.get("min_dev_10d_pct")), 2),
            normal_anomaly_10d_count=_safe_int(anom.get("normal_anomaly_10d_count")),
            normal_anomaly_10d_limit=_safe_int(anom.get("normal_anomaly_10d_limit"), 4),
            neg_anomaly_10d_count=_safe_int(anom.get("neg_anomaly_10d_count")),
            triggered_3d_today=bool(anom.get("triggered_3d_today")),
            trigger_3d_clause=str(anom.get("trigger_3d_clause") or ""),
            triggered_1d_lhb_today=bool(anom.get("triggered_1d_lhb_today")),
            lhb_1d_clauses=list(anom.get("lhb_1d_clauses") or []),
            triggered_severe_today=bool(anom.get("triggered_severe_today")),
            severe_direction=str(anom.get("severe_direction") or ""),
            next_zt_triggers_3d=bool(anom.get("next_zt_triggers_3d")),
            next_zt_dev_3d_pct=round(_safe_float(anom.get("next_zt_dev_3d_pct")), 2),
            next_day_safe_3d_gain_pct=anom.get("next_day_safe_3d_gain_pct"),
            next_day_safe_gain_pct=anom.get("next_day_safe_gain_pct"),
            severe_headroom_pct=anom.get("severe_headroom_pct"),
            est_boards_to_severe=anom.get("est_boards_to_severe"),
            tightest_severe_rule=str(anom.get("tightest_severe_rule") or ""),
            recent_normal_triggers=list(anom.get("recent_normal_triggers") or []),
            next_day_zt_triggers_severe=bool(anom.get("next_day_zt_triggers_severe")),
            anomaly_control_stage=str(anom.get("anomaly_control_stage") or "安全区间"),
            anomaly_control_note=str(anom.get("anomaly_control_note") or ""),
            is_margin_target=is_margin,
            margin_balance=margin_bal,
            margin_net_buy=margin_net,
            margin_buy_ratio_pct=margin_buy_ratio,
            fin_report_type=str(fa_info.get("fin_report_type") or ""),
            revenue_yoy_pct=fa_info.get("revenue_yoy_pct"),
            profit_yoy_pct=fa_info.get("profit_yoy_pct"),
            deduct_profit_yoy_pct=fa_info.get("deduct_profit_yoy_pct"),
            net_profit=net_profit_val,
            pe_ttm=fa_info.get("pe_ttm"),
            pb=fa_info.get("pb"),
            roe_pct=fa_info.get("roe_pct"),
            is_loss_making=is_loss,
            ann_tags=ann_tags,
            ann_highlights=ann_highlights[:5],
            reduce_warning=reduce_warn,
            td9_count=_safe_int(k_info.get("td9_count")),
            td9_label=str(k_info.get("td9_label") or ""),
            winner_pct=round(_safe_float(k_info.get("winner_pct")), 1),
            chip_avg_cost=round(_safe_float(k_info.get("chip_avg_cost")), 2),
            chip_conc_90_pct=round(_safe_float(k_info.get("chip_conc_90_pct")), 2),
            chip_peak_price=round(_safe_float(k_info.get("chip_peak_price")), 2),
            chip_peak_tag=str(k_info.get("chip_peak_tag") or ""),
        )
        st.process_summary = build_process_summary(st)
        zt_stocks.append(st)

    # Sort ZT stocks: consecutive boards desc, first seal time asc, seal amount desc
    zt_stocks.sort(key=lambda s: (-s.consecutive_boards, s.first_seal_time, -s.seal_amount))
    zt_codes = {s.code for s in zt_stocks}

    # 2. Parse ZB stocks
    zb_stocks: list[ZhaBanStock] = []
    if not zb_df.empty:
        for _, row in zb_df.iterrows():
            zb_stocks.append(
                ZhaBanStock(
                    code=str(row.get("代码", "")).zfill(6),
                    name=str(row.get("名称", "")).strip(),
                    pct_chg=round(_safe_float(row.get("涨跌幅")), 2),
                    close_price=_safe_float(row.get("最新价")),
                    limit_up_price=_safe_float(row.get("涨停价")),
                    turnover_amount=_safe_float(row.get("成交额")),
                    turnover_rate=round(_safe_float(row.get("换手率")), 2),
                    first_seal_time=format_hhmmss(row.get("首次封板时间")),
                    break_count=_safe_int(row.get("炸板次数")),
                    zt_stats=str(row.get("涨停统计", "")).strip(),
                    amplitude=round(_safe_float(row.get("振幅")), 2),
                    industry=str(row.get("所属行业", "其他")).strip() or "其他",
                )
            )
    zb_stocks.sort(key=lambda s: -s.pct_chg)

    # 3. Parse DT stocks
    dt_stocks: list[DieTingStock] = []
    if not dt_df.empty:
        for _, row in dt_df.iterrows():
            dt_stocks.append(
                DieTingStock(
                    code=str(row.get("代码", "")).zfill(6),
                    name=str(row.get("名称", "")).strip(),
                    pct_chg=round(_safe_float(row.get("涨跌幅")), 2),
                    close_price=_safe_float(row.get("最新价")),
                    turnover_amount=_safe_float(row.get("成交额")),
                    turnover_rate=round(_safe_float(row.get("换手率")), 2),
                    seal_amount=_safe_float(row.get("封单资金")),
                    last_seal_time=format_hhmmss(row.get("最后封板时间")),
                    consecutive_dt=max(1, _safe_int(row.get("连续跌停"), 1)),
                    open_count=_safe_int(row.get("开板次数")),
                    industry=str(row.get("所属行业", "其他")).strip() or "其他",
                )
            )
    dt_stocks.sort(key=lambda s: (-s.consecutive_dt, -s.seal_amount))

    # 4. Parse Previous ZT stocks
    prev_zt_stocks: list[PreviousZTStock] = []
    if not prev_zt_df.empty:
        for _, row in prev_zt_df.iterrows():
            c = str(row.get("代码", "")).zfill(6)
            prev_zt_stocks.append(
                PreviousZTStock(
                    code=c,
                    name=str(row.get("名称", "")).strip(),
                    pct_chg=round(_safe_float(row.get("涨跌幅")), 2),
                    close_price=_safe_float(row.get("最新价")),
                    turnover_amount=_safe_float(row.get("成交额")),
                    turnover_rate=round(_safe_float(row.get("换手率")), 2),
                    yesterday_seal_time=format_hhmmss(row.get("昨日封板时间")),
                    yesterday_boards=max(1, _safe_int(row.get("昨日连板数"), 1)),
                    zt_stats=str(row.get("涨停统计", "")).strip(),
                    industry=str(row.get("所属行业", "其他")).strip() or "其他",
                    promoted_today=c in zt_codes,
                )
            )
    prev_zt_stocks.sort(key=lambda s: (-s.yesterday_boards, -s.pct_chg))

    # 5. Theme clustering & distributions
    theme_clusters = assign_primary_themes(zt_stocks)
    industry_counts = Counter(s.industry for s in zt_stocks).most_common()
    pattern_counts = Counter(s.seal_pattern for s in zt_stocks).most_common()
    session_order = [
        "集合竞价(09:25)",
        "早盘前30分(09:30-10:00)",
        "上午盘(10:00-11:30)",
        "午后盘(13:00-14:30)",
        "尾盘(14:30-15:00)",
    ]
    raw_sess = Counter(s.seal_session for s in zt_stocks)
    session_counts = [(k, raw_sess.get(k, 0)) for k in session_order]
    ladder = build_ladder(zt_stocks)

    # 5.5 Parse Dragon-Tiger List (龙虎榜) and cross-link with ZT stocks
    zt_by_code = {s.code: s for s in zt_stocks}
    pool_ind_by_code: dict[str, str] = {}
    for p_item in (*zb_stocks, *dt_stocks, *prev_zt_stocks):
        if p_item.industry and p_item.industry != "其他":
            pool_ind_by_code.setdefault(p_item.code, p_item.industry)
    lhb_stocks: list[LHBStock] = []
    if lhb_df is not None and not lhb_df.empty:
        grouped_lhb: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for _, row in lhb_df.iterrows():
            c = str(row.get("代码", "")).zfill(6)
            grouped_lhb[c].append(row.to_dict())

        seats_lookup = lhb_seats_map or {}
        for c, rows in grouped_lhb.items():
            # Prefer single-day entry over 3-day cumulative entry for primary metrics
            single_rows = [r for r in rows if "连续三个交易日" not in str(r.get("上榜原因", ""))]
            primary = single_rows[0] if single_rows else rows[0]
            reasons = list(dict.fromkeys(str(r.get("上榜原因", "")).strip() for r in rows if r.get("上榜原因")))
            primary_reason = reasons[0] if reasons else ""

            net_amt = _safe_float(primary.get("龙虎榜净买额"))
            seat_raw = seats_lookup.get(c) or {}
            buy_seats = parse_lhb_seats(seat_raw.get("buy") or [], primary_reason)
            sell_seats = parse_lhb_seats(seat_raw.get("sell") or [], primary_reason)

            inst_net, north_net, lasa_ratio, tags, verdict, lhb_sum = analyze_lhb_chip_structure(
                buy_seats, sell_seats, net_amt
            )

            zt_match = zt_by_code.get(c)
            c_info = concepts_map.get(c) or {}
            lhb_concepts = (
                list(zt_match.concepts[:4])
                if zt_match
                else _filter_concepts(list(c_info.get("concepts") or []))[:4]
            )
            lhb_industry = (
                zt_match.industry
                if zt_match and zt_match.industry
                else (
                    str(c_info.get("industry") or "").strip()
                    or pool_ind_by_code.get(c, "")
                )
            )
            lhb_item = LHBStock(
                code=c,
                name=str(primary.get("名称", "")).strip(),
                pct_chg=round(_safe_float(primary.get("涨跌幅")), 2),
                close_price=_safe_float(primary.get("收盘价")),
                turnover_rate=round(_safe_float(primary.get("换手率")), 2),
                circulating_mv=_safe_float(primary.get("流通市值")),
                lhb_net_amount=net_amt,
                lhb_buy_amount=_safe_float(primary.get("龙虎榜买入额")),
                lhb_sell_amount=_safe_float(primary.get("龙虎榜卖出额")),
                lhb_deal_amount=_safe_float(primary.get("龙虎榜成交额")),
                lhb_deal_ratio_pct=round(_safe_float(primary.get("成交额占总成交比")), 2),
                net_ratio_pct=round(_safe_float(primary.get("净买额占总成交比")), 2),
                reasons=reasons,
                em_explain=str(primary.get("解读", "")).strip(),
                is_zt_today=zt_match is not None,
                primary_theme=zt_match.primary_theme if zt_match else "",
                industry=lhb_industry,
                concepts=lhb_concepts,
                inst_net_amount=inst_net,
                north_net_amount=north_net,
                lasa_buy_ratio_pct=lasa_ratio,
                seat_tags=tags,
                chip_verdict=verdict,
                lhb_summary=lhb_sum,
                hot_money_profiles=extract_stock_hot_money_profiles(buy_seats, sell_seats),
                buy_seats=buy_seats,
                sell_seats=sell_seats,
            )
            lhb_stocks.append(lhb_item)

            if zt_match is not None:
                zt_match.on_lhb = True
                zt_match.lhb_net_amount = net_amt
                zt_match.lhb_inst_net = inst_net
                zt_match.lhb_verdict = verdict
                zt_match.lhb_summary = lhb_sum
                zt_match.lhb_tags = tags
                zt_match.lhb_reasons = reasons
                zt_match.lhb_buy_seats = buy_seats
                zt_match.lhb_sell_seats = sell_seats

        # Sort LHB stocks: ZT today first, then net buy descending
        lhb_stocks.sort(key=lambda x: (0 if x.is_zt_today else 1, -x.lhb_net_amount))

    # 5.6 Build national policy radar & sector resonance
    policy_items, policy_signals = build_policy_radar(
        cctv_rows=cctv_rows or [],
        gov_rows=gov_rows or [],
        flash_rows=flash_rows or [],
        zt_stocks=zt_stocks,
    )

    # 5.65 Tonghuashun (同花顺) zero-key cross-validation + optional Fuyao official API
    ths_snapshot = apply_ths_cross_validation(zt_stocks, theme_clusters, ths_sector_raw, fuyao_raw=fuyao_raw)

    # 5.66 Cross-verify mathematical anomaly triggers with official LHB clauses & Fuyao monitor tags
    finalize_zt_anomaly_triggers(zt_stocks)

    # 5.68 Intraday seal-order change & broken-board duration analysis
    apply_seal_order_analysis(zt_stocks, zb_stocks, seal_events_raw or {})

    # 5.69 Bulk company fundamentals & ST-redline grading across all visible report stocks
    fundamentals_map: dict[str, dict[str, Any]] = {}
    if fetcher is not None:
        try:
            vis_codes, vis_names, vis_prices = collect_visible_stocks_meta(
                zt_stocks=zt_stocks,
                zb_stocks=zb_stocks,
                dt_stocks=dt_stocks,
                prev_zt_stocks=prev_zt_stocks,
                lhb_stocks=lhb_stocks,
                market_ma_raw=market_ma_scan_raw,
                capital_inflow_radar=capital_inflow_raw,
                counter_trend_resisters=counter_trend_raw,
                omni_verification=omni_verification_raw,
                big_money_radar=big_money_radar_raw,
            )
            fundamentals_map = build_report_fundamentals_map(
                fetcher=fetcher,
                date_yyyymmdd=date_yyyymmdd,
                codes=vis_codes,
                names_map=vis_names,
                prices_map=vis_prices,
            )
            apply_fundamentals_to_zt_stocks(zt_stocks, fundamentals_map)
        except Exception as exc:
            print(f"[warn] 全站个股基本面批量评级模块运行异常，已安全降级: {exc}")

    # 5.7 Multi-factor potential-stock scoring
    score_potential_stocks(zt_stocks, theme_clusters, policy_signals)

    # 5.8 Assemble full-market 四线合一 / 三线合一 screening results (cross-tagged with ZT & Fuyao hot list)
    ma_raw = market_ma_scan_raw or {}
    f_hot_map = (fuyao_raw or {}).get("hot_map") or {}
    market_ma_stocks: list[MarketMAAlignStock] = []
    seen_ma_codes: set[str] = set()
    for item in ma_raw.get("items") or []:
        c = str(item.get("code") or "").zfill(6)
        if not c or c in seen_ma_codes:
            continue
        seen_ma_codes.add(c)
        hot_info = f_hot_map.get(c) or {}
        zt_ref = next((z for z in zt_stocks if z.code == c), None)
        ind_str = str(item.get("industry") or (zt_ref.industry if zt_ref else "")).strip()
        sub_ind_str = str(item.get("sub_industry") or "").strip()
        raw_c = item.get("concepts") or (zt_ref.concepts if zt_ref else [])
        clean_c = _filter_concepts(list(raw_c))[:4]
        market_ma_stocks.append(
            MarketMAAlignStock(
                code=c,
                name=str(item.get("name") or ""),
                market=code_to_market(c),
                board_type=code_to_board_type(c),
                industry=ind_str,
                sub_industry=sub_ind_str,
                concepts=clean_c,
                close_price=round(_safe_float(item.get("close_price")), 2),
                pct_chg=round(_safe_float(item.get("pct_chg")), 2),
                turnover_amount=_safe_float(item.get("turnover_amount") or item.get("est_amount")),
                turnover_rate=round(_safe_float(item.get("turnover_rate")), 2),
                circulating_mv=_safe_float(item.get("circulating_mv")),
                is_zt_today=(c in zt_codes),
                fuyao_hot_rank=_safe_int(hot_info.get("rank")),
                ma_align_stage=str(item.get("ma_align_stage") or ""),
                ma5=round(_safe_float(item.get("ma5")), 2),
                ma10=round(_safe_float(item.get("ma10")), 2),
                ma20=round(_safe_float(item.get("ma20")), 2),
                ma60=round(_safe_float(item.get("ma60")), 2),
                ma3_spread_pct=round(_safe_float(item.get("ma3_spread_pct"), 999.0), 2),
                ma4_spread_pct=round(_safe_float(item.get("ma4_spread_pct"), 999.0), 2),
                pre_min_spread_pct=round(_safe_float(item.get("pre_min_spread_pct"), 999.0), 2),
                tight_days_10d=_safe_int(item.get("tight_days_10d")),
                vol_ratio_5d=round(_safe_float(item.get("vol_ratio_5d"), 1.0), 2),
                vol_ratio_1d=round(_safe_float(item.get("vol_ratio_1d"), 1.0), 2),
                volume_surge_tag=str(item.get("volume_surge_tag") or ""),
                pierce_lines=bool(item.get("pierce_lines")),
                quality_score=round(_safe_float(item.get("quality_score")), 1),
                ma_align_note=str(item.get("ma_align_note") or ""),
                td9_count=_safe_int(item.get("td9_count")),
                td9_label=str(item.get("td9_label") or ""),
                winner_pct=round(_safe_float(item.get("winner_pct")), 1),
                chip_avg_cost=round(_safe_float(item.get("chip_avg_cost")), 2),
                chip_conc_90_pct=round(_safe_float(item.get("chip_conc_90_pct")), 2),
                chip_peak_price=round(_safe_float(item.get("chip_peak_price")), 2),
                chip_peak_tag=str(item.get("chip_peak_tag") or ""),
            )
        )
    # Ensure any ZT stock that hit 四线/三线合一 is always included in full-market list too
    for s in zt_stocks:
        if s.ma_align_stage != "未粘合" and s.code not in seen_ma_codes:
            seen_ma_codes.add(s.code)
            is4 = s.ma_align_stage.startswith("四线")
            market_ma_stocks.append(
                MarketMAAlignStock(
                    code=s.code,
                    name=s.name,
                    market=s.market,
                    board_type=s.board_type,
                    industry=s.industry,
                    sub_industry="",
                    concepts=list(s.concepts)[:4],
                    close_price=s.close_price,
                    pct_chg=s.pct_chg,
                    turnover_amount=s.turnover_amount,
                    turnover_rate=s.turnover_rate,
                    circulating_mv=s.circulating_mv,
                    is_zt_today=True,
                    fuyao_hot_rank=s.fuyao_hot_rank,
                    ma_align_stage=s.ma_align_stage,
                    ma5=s.ma5,
                    ma10=s.ma10,
                    ma20=s.ma20,
                    ma60=s.ma60,
                    ma3_spread_pct=s.ma3_spread_pct,
                    ma4_spread_pct=s.ma4_spread_pct,
                    pre_min_spread_pct=s.ma4_pre_min_spread_pct if is4 else s.ma3_pre_min_spread_pct,
                    tight_days_10d=s.ma4_tight_days_10d if is4 else s.ma3_tight_days_10d,
                    vol_ratio_5d=s.vol_ratio_5d,
                    vol_ratio_1d=s.vol_ratio_1d,
                    volume_surge_tag=s.volume_surge_tag,
                    pierce_lines=s.pierce_4_lines if is4 else s.pierce_3_lines,
                    quality_score=85.0 if is4 else 72.0,
                    ma_align_note=s.ma_align_note,
                    td9_count=s.td9_count,
                    td9_label=s.td9_label,
                    winner_pct=s.winner_pct,
                    chip_avg_cost=s.chip_avg_cost,
                    chip_conc_90_pct=s.chip_conc_90_pct,
                    chip_peak_price=s.chip_peak_price,
                    chip_peak_tag=s.chip_peak_tag,
                )
            )
    stage_order = {
        "四线合一·刚突破": 0,
        "四线合一·紧密粘合": 1,
        "三线合一·刚突破": 2,
        "三线合一·紧密粘合": 3,
    }
    market_ma_stocks.sort(key=lambda x: (stage_order.get(x.ma_align_stage, 9), -x.quality_score, -x.pct_chg))
    ma_ind_counts = Counter(x.industry for x in market_ma_stocks if x.industry).most_common(15)
    vol_surge_count = sum(1 for x in market_ma_stocks if x.volume_surge_tag)
    market_ma_scan_meta = {
        "enabled": bool(ma_raw.get("enabled")),
        "scanned_count": int(ma_raw.get("scanned_count") or 0),
        "total_hits": int(ma_raw.get("total_hits") or len(market_ma_stocks)),
        "displayed_count": len(market_ma_stocks),
        "volume_surge_count": vol_surge_count,
        "stage_counts": ma_raw.get("stage_counts") or {},
        "top_industries": ma_ind_counts,
    }

    # 6. Market sentiment KPIs
    zt_count = len(zt_stocks)
    zb_count = len(zb_stocks)
    dt_count = len(dt_stocks)
    seal_rate = round(zt_count / (zt_count + zb_count) * 100.0, 2) if (zt_count + zb_count) > 0 else 0.0
    max_boards = max((s.consecutive_boards for s in zt_stocks), default=0)
    lianban_count = sum(1 for s in zt_stocks if s.consecutive_boards >= 2)
    shouban_count = zt_count - lianban_count

    prev_count = len(prev_zt_stocks)
    prev_avg = round(sum(s.pct_chg for s in prev_zt_stocks) / prev_count, 2) if prev_count else 0.0
    prev_red = round(sum(1 for s in prev_zt_stocks if s.pct_chg > 0) / prev_count * 100.0, 2) if prev_count else 0.0
    promoted_all = sum(1 for s in prev_zt_stocks if s.promoted_today)
    promo_rate = round(promoted_all / prev_count * 100.0, 2) if prev_count else 0.0

    prev_lianban = [s for s in prev_zt_stocks if s.yesterday_boards >= 2]
    lb_promo_rate = (
        round(sum(1 for s in prev_lianban if s.promoted_today) / len(prev_lianban) * 100.0, 2)
        if prev_lianban
        else 0.0
    )

    sentiment = MarketSentiment(
        trade_date=date_dash,
        zt_count=zt_count,
        zb_count=zb_count,
        dt_count=dt_count,
        seal_rate_pct=seal_rate,
        max_consecutive_boards=max_boards,
        lianban_count=lianban_count,
        shouban_count=shouban_count,
        prev_zt_count=prev_count,
        prev_zt_avg_pct=prev_avg,
        prev_zt_red_rate_pct=prev_red,
        promotion_rate_pct=promo_rate,
        lianban_promotion_rate_pct=lb_promo_rate,
        total_zt_turnover=sum(s.turnover_amount for s in zt_stocks),
        total_zt_seal=sum(s.seal_amount for s in zt_stocks),
        lhb_count=len(lhb_stocks),
        zt_on_lhb_count=sum(1 for x in lhb_stocks if x.is_zt_today),
        lhb_inst_net_total=sum(x.inst_net_amount for x in lhb_stocks),
        policy_count=len(policy_items),
        policy_s_count=sum(1 for p in policy_items if p.level == "S级·高层定调"),
        policy_funding_count=sum(1 for p in policy_items if p.has_state_funding),
        policy_strong_funding_count=sum(1 for p in policy_items if p.funding_level == "💰强资金落地"),
        zt_main_net_total=sum(s.main_net_amount for s in zt_stocks),
        zt_super_net_total=sum(s.super_net_amount for s in zt_stocks),
        zt_pos_flow_count=sum(1 for s in zt_stocks if s.main_net_amount > 0),
    )

    # 7. Broad market benchmark overview
    mo_raw = market_overview_raw or {}
    market_overview = MarketOverview(
        indices=[
            IndexQuote(
                symbol=str(ix.get("symbol", "")),
                name=str(ix.get("name", "")),
                close=_safe_float(ix.get("close")),
                pct_chg=round(_safe_float(ix.get("pct_chg")), 2),
                amount=_safe_float(ix.get("amount")),
                prev_amount=_safe_float(ix.get("prev_amount")),
            )
            for ix in (mo_raw.get("indices") or [])
        ],
        total_market_amount=_safe_float(mo_raw.get("total_market_amount")),
        prev_market_amount=_safe_float(mo_raw.get("prev_market_amount")),
        amount_delta=_safe_float(mo_raw.get("amount_delta")),
        amount_delta_pct=round(_safe_float(mo_raw.get("amount_delta_pct")), 2),
        intraday_trend=mo_raw.get("intraday_trend") or {},
    )

    huatai_radar: dict[str, Any] = {}
    if fetcher is not None:
        try:
            huatai_radar = build_huatai_zhangle_radar(
                fetcher=fetcher,
                date_yyyymmdd=date_yyyymmdd,
                zt_stocks=zt_stocks,
                market_ma_stocks=market_ma_stocks,
                capital_inflow_radar=capital_inflow_raw,
                counter_trend_resisters=counter_trend_raw,
                lhb_stocks=lhb_stocks,
                ths_snapshot=ths_snapshot,
            )
        except Exception as exc:
            print(f"[warn] 华泰涨乐九转筹码与研报板块模块运行异常，已安全降级: {exc}")

    # Top up fundamentals_map with any additional Huatai focus stocks if needed
    if fetcher is not None and huatai_radar:
        try:
            ht_codes, ht_names, ht_prices = collect_visible_stocks_meta(huatai_radar=huatai_radar)
            extra_ht = [c for c in ht_codes if c not in fundamentals_map]
            if extra_ht:
                fundamentals_map.update(
                    build_report_fundamentals_map(
                        fetcher=fetcher,
                        date_yyyymmdd=date_yyyymmdd,
                        codes=extra_ht,
                        names_map=ht_names,
                        prices_map=ht_prices,
                    )
                )
        except Exception:
            pass

    if capital_inflow_raw and capital_inflow_raw.get("items"):
        try:
            enrich_capital_inflow_dual_outlook(
                capital_inflow_raw,
                fetcher=fetcher,
                date_yyyymmdd=date_yyyymmdd,
                zt_stocks=zt_stocks,
                zb_stocks=zb_stocks,
                prev_zt_stocks=prev_zt_stocks,
                lhb_stocks=lhb_stocks,
                market_ma_stocks=market_ma_stocks,
                counter_trend_resisters=counter_trend_raw,
                theme_clusters=theme_clusters,
                policy_signals=policy_signals,
                fundamentals_map=fundamentals_map,
            )
        except Exception as exc:
            print(f"[warn] 高占比资金抢筹次日双面研判(潜力vs砸盘风险)运行异常，已安全降级: {exc}")

    omni_picks = build_omni_resonance_picks(
        zt_stocks=zt_stocks,
        capital_inflow_radar=capital_inflow_raw,
        market_ma_stocks=market_ma_stocks,
        counter_trend_resisters=counter_trend_raw,
        lhb_stocks=lhb_stocks,
        theme_clusters=theme_clusters,
        policy_signals=policy_signals,
        big_money_radar=big_money_radar_raw,
        fundamentals_map=fundamentals_map,
    )

    calendar_radar: dict[str, Any] = {}
    try:
        calendar_radar = build_key_calendar_tactics_radar(
            date_yyyymmdd=date_yyyymmdd,
            market_overview=market_overview,
            sentiment=sentiment,
            zt_stocks=zt_stocks,
            dt_stocks=dt_stocks,
            lhb_stocks=lhb_stocks,
            policy_items=policy_items,
            policy_signals=policy_signals,
            capital_inflow_radar=capital_inflow_raw,
            big_money_radar=big_money_radar_raw,
            omni_picks=omni_picks,
            fundamentals_map=fundamentals_map,
        )
    except Exception as exc:
        print(f"[warn] 关键日期与主力动向研判雷达运行异常，已安全降级: {exc}")

    return DailyResearchReport(
        trade_date=date_dash,
        generated_at=now_cst().strftime("%Y-%m-%d %H:%M:%S CST"),
        market_overview=market_overview,
        sentiment=sentiment,
        zt_stocks=zt_stocks,
        zb_stocks=zb_stocks,
        dt_stocks=dt_stocks,
        prev_zt_stocks=prev_zt_stocks,
        lhb_stocks=lhb_stocks,
        policy_items=policy_items,
        policy_signals=policy_signals,
        cctv_date=cctv_date,
        theme_clusters=theme_clusters,
        industry_counts=industry_counts,
        pattern_counts=pattern_counts,
        session_counts=session_counts,
        ladder=ladder,
        ths_snapshot=ths_snapshot,
        big_money_radar=big_money_radar_raw or {},
        counter_trend_resisters=counter_trend_raw or {},
        capital_inflow_radar=capital_inflow_raw or {},
        omni_picks=omni_picks,
        omni_verification=omni_verification_raw or {},
        lhb_hot_money_radar=build_today_hot_money_radar(lhb_stocks),
        lhb_hot_money_catalog=get_hot_money_catalog(),
        market_ma_align_stocks=market_ma_stocks,
        market_ma_scan_meta=market_ma_scan_meta,
        huatai_radar=huatai_radar,
        fundamentals_map=fundamentals_map,
        calendar_radar=calendar_radar,
    )
