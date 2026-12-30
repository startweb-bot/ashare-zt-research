"""Core data models for A-share daily limit-up research."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class IntradayBar:
    """Single intraday minute bar (1-min or 5-min fallback)."""

    time: str  # HH:MM
    open: float
    close: float
    high: float
    low: float
    volume: float  # hands or shares depending on source
    amount: float  # yuan
    avg_price: float = 0.0
    pct_chg: float = 0.0  # relative to pre_close (%)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LHBSeat:
    """Single top-5 Dragon-Tiger List (龙虎榜) trading seat."""

    name: str
    role: str  # 机构 / 北向 / 知名游资 / 量化 / 拉萨散户 / 普通席位
    tag: str  # e.g. 章盟主 / 机构专用 / 拉萨天团
    buy_amount: float
    sell_amount: float
    net_amount: float
    buy_ratio_pct: float
    sell_ratio_pct: float
    style_type: str = ""  # 顶级格局游资 / 龙头接力游资 / 一日游警惕 / 量化通道 / 散户接盘警惕 / 机构资金
    style_short: str = ""  # 简短风格标签，如 趋势大票·格局锁仓
    style_desc: str = ""  # 操盘风格说明

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LHBStock:
    """Dragon-Tiger List (龙虎榜) summary & top-5 seats for one stock."""

    code: str
    name: str
    pct_chg: float
    close_price: float
    turnover_rate: float
    circulating_mv: float
    lhb_net_amount: float
    lhb_buy_amount: float
    lhb_sell_amount: float
    lhb_deal_amount: float
    lhb_deal_ratio_pct: float
    net_ratio_pct: float
    reasons: list[str]
    em_explain: str  # 东财自带解读
    is_zt_today: bool = False
    primary_theme: str = ""
    industry: str = ""
    concepts: list[str] = field(default_factory=list)
    inst_net_amount: float = 0.0
    north_net_amount: float = 0.0
    lasa_buy_ratio_pct: float = 0.0
    seat_tags: list[str] = field(default_factory=list)
    chip_verdict: str = ""
    lhb_summary: str = ""
    hot_money_profiles: list[dict[str, Any]] = field(default_factory=list)
    buy_seats: list[LHBSeat] = field(default_factory=list)
    sell_seats: list[LHBSeat] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PolicyItem:
    """Single national policy, CCTV news item, or macro flash with sector mapping."""

    title: str
    source: str  # 新闻联播 / 中国政府网 / 部委政策库 / 财联社电报 / 东财要闻
    pub_date: str  # YYYY-MM-DD or YYYY-MM-DD HH:MM
    level: str  # S级·高层定调 / A级·部委政策 / B级·产业催化
    summary: str
    url: str = ""
    mapped_sectors: list[str] = field(default_factory=list)
    matched_zt_codes: list[str] = field(default_factory=list)
    matched_zt_names: list[str] = field(default_factory=list)
    # National fiscal / capital investment detection (国家资金投入监测)
    has_state_funding: bool = False
    funding_level: str = ""  # 💰强资金落地 / 💵政策资金支持 / ""
    funding_types: list[str] = field(default_factory=list)  # 特别国债/专项债 / 财政拨款/补贴 / 央行工具/信贷 / 国资基金/大基金 / 重大工程/投资
    funding_amounts: list[str] = field(default_factory=list)  # 提取的具体金额表述，如 3000亿元 / 1.2万亿元
    funding_amount_max_yi: float = 0.0  # 最大提及金额折合亿元

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PolicySectorSignal:
    """Aggregated policy-to-sector resonance signal."""

    sector: str
    policy_count: int
    top_level: str  # S级·高层定调 / A级·部委政策 / B级·产业催化
    sample_titles: list[str] = field(default_factory=list)
    sample_items: list[dict[str, str]] = field(default_factory=list)  # [{title, pub_date, source, funding_level}]
    matched_zt_codes: list[str] = field(default_factory=list)
    matched_zt_names: list[str] = field(default_factory=list)
    funding_policy_count: int = 0
    has_strong_funding: bool = False
    funding_types: list[str] = field(default_factory=list)
    funding_amounts: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TopHolder:
    """Single top-10 circulating shareholder record."""

    rank: int
    name: str
    holder_type: str
    hold_ratio_pct: float  # 占流通股比例 (%)
    change_label: str  # 新进 / 不变 / 增持 / 减持 / 具体股数变动

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class IndexQuote:
    """Daily quote for a major A-share benchmark index."""

    symbol: str  # sh000001 / sz399001 / sz399006 / sh000688
    name: str
    close: float
    pct_chg: float
    amount: float  # 成交额 (元)
    prev_amount: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MarketOverview:
    """Broad A-share market benchmark backdrop for the trading day."""

    indices: list[IndexQuote] = field(default_factory=list)
    total_market_amount: float = 0.0  # 沪深两市总成交额 (元)
    prev_market_amount: float = 0.0  # 昨日沪深两市总成交额 (元)
    amount_delta: float = 0.0  # 较昨日放缩量 (元)
    amount_delta_pct: float = 0.0  # 较昨日放缩量 (%)
    intraday_trend: dict[str, Any] = field(default_factory=dict)  # 四大指数5分钟分时趋势 + 沪深实时成交额与放量拐点

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class StockZTDetail:
    """Comprehensive limit-up record for one stock on a given trading day."""

    code: str
    name: str
    market: str  # SH / SZ / BJ
    board_type: str  # 主板 / 创业板 / 科创板 / 北交所
    pct_chg: float
    close_price: float
    pre_close: float
    limit_up_price: float
    turnover_amount: float  # 成交额 (元)
    circulating_mv: float  # 流通市值 (元)
    total_mv: float  # 总市值 (元)
    turnover_rate: float  # 换手率 (%)
    seal_amount: float  # 封板资金 (元)
    seal_to_mv_pct: float  # 封单占流通市值 (%)
    seal_to_amount_pct: float  # 封成比: 封单/成交额 (%)
    first_seal_time: str  # HH:MM:SS
    last_seal_time: str  # HH:MM:SS
    break_count: int  # 炸板次数
    zt_stats: str  # e.g. "5/4" -> 5天4板
    zt_stats_label: str  # e.g. "5天4板"
    consecutive_boards: int  # 连板数
    industry: str  # 所属行业

    # Concept & theme fields
    concepts: list[str] = field(default_factory=list)
    primary_theme: str = "其他/独立题材"
    main_business: str = ""

    # Intraday process fields
    open_price: float = 0.0
    open_pct: float = 0.0
    intraday_low_price: float = 0.0
    intraday_low_pct: float = 0.0
    seal_pattern: str = ""  # 一字板 / T字板 / 早盘秒板 / ...
    seal_session: str = ""  # 集合竞价 / 早盘(09:30-10:00) / 上午盘 / 午后盘 / 尾盘
    process_summary: str = ""  # 涨停过程自然语言还原
    intraday_source: str = ""  # eastmoney_1m / tencent_1m / sina_5m / none
    intraday_bars: list[IntradayBar] = field(default_factory=list)

    # Dragon-Tiger List (龙虎榜) fields if stock appeared on LHB today
    on_lhb: bool = False
    lhb_net_amount: float = 0.0
    lhb_inst_net: float = 0.0
    lhb_verdict: str = ""
    lhb_summary: str = ""
    lhb_tags: list[str] = field(default_factory=list)
    lhb_reasons: list[str] = field(default_factory=list)
    lhb_buy_seats: list[LHBSeat] = field(default_factory=list)
    lhb_sell_seats: list[LHBSeat] = field(default_factory=list)

    # Capital flow (新浪特大单/大单/中单/小单) & multi-factor potential score
    main_net_amount: float = 0.0  # 主力净流入 = 特大单 + 大单 (元)
    super_net_amount: float = 0.0  # 特大单净流入 (元)
    large_net_amount: float = 0.0  # 大单净流入 (元)
    mid_net_amount: float = 0.0  # 中单净流入 (元)
    small_net_amount: float = 0.0  # 小单净流入 (元)
    main_net_pct: float = 0.0  # 主力净占比 (%)
    super_net_pct: float = 0.0  # 特大单净占比 (%)
    large_net_pct: float = 0.0  # 大单净占比 (%)
    mid_net_pct: float = 0.0  # 中单净占比 (%)
    small_net_pct: float = 0.0  # 小单净占比 (%)
    order_split_tag: str = ""  # 🐋超大单主导扫货 / 🤝超/大单合力抢筹 / 📈大单主买吸筹 / 🚨主力出·小单散户接 等
    main_net_5d: float = 0.0  # 近5日主力累计净流入 (元)
    pos_flow_days_5d: int = 0  # 近5日主力净流入天数
    flow_source: str = ""  # sina / none
    potential_score: float = 0.0  # 多因子综合潜力分 (0-100)
    potential_tier: str = ""  # 连板核心卡位 / 低位首板抢筹 / 机构逻辑驱动 / 高位风向标 / 普通观察 / 风险警示
    potential_highlights: list[str] = field(default_factory=list)
    potential_risks: list[str] = field(default_factory=list)

    # Shareholder structure, chip concentration, real free float & unlock warning (F10)
    holder_report_date: str = ""
    actual_controller: str = ""
    top10_free_ratio_pct: float = 0.0  # 前十大流通股东合计占流通股 (%)
    major5_free_ratio_pct: float = 0.0  # 持股>=5%大股东占流通股 (%)
    real_free_mv: float = 0.0  # 真实自由流通市值 = 流通市值 * (1 - major5/100)
    seal_to_real_mv_pct: float = 0.0  # 封单占真实自由流通市值 (%)
    inst_total_ratio_pct: float = 0.0  # 机构/法人合计占流通股 (%)
    pro_inst_ratio_pct: float = 0.0  # 专业机构(基金/社保/QFII/险资/券商)占流通股 (%)
    holder_num: int = 0  # 最新股东户数
    holder_num_chg_pct: float = 0.0  # 股东户数较上期变动 (%)
    holder_num_date: str = ""  # 股东户数统计日期
    hold_focus: str = ""  # 筹码集中度定性
    top_holders: list[TopHolder] = field(default_factory=list)
    upcoming_unlock_date: str = ""  # 近期最近一次限售解禁日
    upcoming_unlock_days: int = -1  # 距当前交易日天数
    upcoming_unlock_ratio_pct: float = 0.0  # 解禁占总股本比例 (%)
    upcoming_unlock_type: str = ""  # 解禁股份类型
    unlock_warning: bool = False  # 是否触发解禁排雷预警

    # Technical trend, breakout & severe anomaly regulatory redline (260d qfq K-line)
    ma_status: str = ""  # 多头排列 / 站上MA20与MA60 / 站上MA20 / 空头反抽
    ma5: float = 0.0
    ma10: float = 0.0
    ma20: float = 0.0
    ma60: float = 0.0
    ma3_spread_pct: float = 999.0  # 当日 MA5/10/20 离散度 (%)
    ma4_spread_pct: float = 999.0  # 当日 MA5/10/20/60 离散度 (%)
    ma3_pre_min_spread_pct: float = 999.0  # 突破前5日三线最紧离散度 (%)
    ma4_pre_min_spread_pct: float = 999.0  # 突破前5日四线最紧离散度 (%)
    ma3_tight_days_10d: int = 0  # 近10日三线粘合天数
    ma4_tight_days_10d: int = 0  # 近10日四线粘合天数
    vol_ratio_5d: float = 1.0  # 当日量比 (较前5日均量)
    vol_ratio_1d: float = 1.0  # 较昨日放量倍数
    volume_surge_tag: str = ""  # 巨量起爆 / 倍量放量 / 温和放量 / ""
    pierce_3_lines: bool = False  # 一阳穿三线
    pierce_4_lines: bool = False  # 一阳穿四线
    ma_align_stage: str = "未粘合"  # 四线合一·刚突破 / 四线合一·紧密粘合 / 三线合一·刚突破 / 三线合一·紧密粘合 / 未粘合
    ma_align_note: str = ""  # 均线四线/三线合一测算说明
    breakout_60d: bool = False
    breakout_250d: bool = False
    drawdown_250d_pct: float = 0.0  # 距250日高点回撤 (%, <=0)
    gain_10d_pct: float = 0.0  # 近10交易日累计涨幅 (%)
    gain_30d_pct: float = 0.0  # 近30交易日累计涨幅 (%)
    anomaly_warning: bool = False  # 逼近或触及正向严重异动红线预警
    anomaly_benchmark: str = ""  # 偏离值基准指数 (上证A股/深证A指/创业板综/科创50/北证50)
    dev_3d_pct: float = 0.0  # 当前周期(1~3日)累计偏离值 (%)
    dev_3d_days: int = 1  # 当前3日周期已累计天数 (1~3)
    dev_10d_pct: float = 0.0  # 10日最大正向累计偏离值 (%)
    dev_30d_pct: float = 0.0  # 30日最大正向累计偏离值 (%)
    min_dev_10d_pct: float = 0.0  # 10日最大负向跌幅偏离值 (%)
    normal_anomaly_10d_count: int = 0  # 近10日同正向普通异动次数
    normal_anomaly_10d_limit: int = 4  # 10日次数红线 (主板4次 / 双创3次 / 北交0)
    neg_anomaly_10d_count: int = 0  # 近10日同负向普通异动次数
    triggered_3d_today: bool = False  # 今日是否触发3日普通异常波动(发异动公告+重置周期)
    trigger_3d_clause: str = ""  # 今日3日普通异动触发精确条款
    triggered_1d_lhb_today: bool = False  # 今日是否触发单日龙虎榜异动(±7%/±15%/振幅/换手)
    lhb_1d_clauses: list[str] = field(default_factory=list)  # 单日龙虎榜异动触发条款列表
    triggered_severe_today: bool = False  # 今日是否新触发严重异常波动
    severe_direction: str = ""  # "up" (正向暴涨严重异动) / "down" (前期暴跌负向严重异动监控期) / ""
    next_zt_triggers_3d: bool = False  # 明日若涨停是否触发3日普通异动
    next_zt_dev_3d_pct: float = 0.0  # 明日若涨停预计3日累计偏离值 (%)
    next_day_safe_3d_gain_pct: float | None = None  # 明日不触3日普通异动的涨幅上限 (%)
    next_day_safe_gain_pct: float | None = None  # 明日压严重异动收盘涨幅上限 (%，仅明日涨停会触严重异动时有值)
    severe_headroom_pct: float | None = None  # 距最近严重异动红线的单步涨幅余量 (%)
    est_boards_to_severe: float | None = None  # 预计距离触发严重异动剩余连板数
    tightest_severe_rule: str = ""  # 最先逼近的严重异动具体条款
    recent_normal_triggers: list[dict[str, Any]] = field(default_factory=list)  # 近10日历次普通异动明细
    next_day_zt_triggers_severe: bool = False  # 明日再涨停是否触发严重异动
    anomaly_control_stage: str = "安全区间"  # 已触严重异动 / 强控异动区 / 控异动预警 / 普通异动区 / 安全区间
    anomaly_control_note: str = ""  # 控异动阶段与压盘上限说明

    # Margin financing (两融杠杆资金)
    is_margin_target: bool = False
    margin_balance: float = 0.0  # 融资余额 (元)
    margin_net_buy: float = 0.0  # 当日融资净买入 (元)
    margin_buy_ratio_pct: float = 0.0  # 融资买入占当日成交比 (%)

    # Fundamentals & recent 15-day key announcements (F10 OperationsRequired)
    fin_report_type: str = ""  # e.g. 2026三季报
    revenue_yoy_pct: float | None = None
    profit_yoy_pct: float | None = None
    deduct_profit_yoy_pct: float | None = None
    net_profit: float | None = None  # 归母净利润 (元)
    pe_ttm: float | None = None
    pb: float | None = None
    roe_pct: float | None = None
    is_loss_making: bool = False
    fund_grade: str = ""  # high_growth / value_quality / improving / steady / weak / loss / st_risk
    fund_badge: str = ""  # 🌟绩优高增 / 💎低估绩优 / 📈盈利增长 / ⚖️盈利稳健 / 📉业绩承压 / ⚠️业绩亏损 / 🚨微收防ST
    fund_tone: str = "gray"
    fund_score: float = 50.0
    st_risk_flag: bool = False
    st_risk_note: str = ""
    fund_short: str = ""
    fund_summary: str = ""
    ann_tags: list[str] = field(default_factory=list)  # 减持计划 / 并购重组 / 回购增持 / 异动核查 / 监管问询
    ann_highlights: list[str] = field(default_factory=list)  # 近15日重要公告标题
    reduce_warning: bool = False  # 近期存在减持/立案/监管利空公告

    # Tonghuashun (同花顺) zero-key cross-validation + optional Fuyao official API fields
    ths_led_boards: list[str] = field(default_factory=list)  # 同花顺官方认定领涨股所属板块
    ths_board_name: str = ""  # 同花顺对应概念/行业板块名
    ths_board_pct_chg: float | None = None  # 同花顺对应板块当日涨跌幅 (%)
    ths_board_net_yi: float | None = None  # 同花顺对应板块当日资金净额 (亿元)
    ths_cross_verdict: str = ""  # 同花顺领涨+净入 / 同花顺板块领涨股 / 双源资金共振 / 板块分歧流出
    fuyao_zt_reason: str = ""  # 同花顺扶摇官方涨停原因归因
    fuyao_max_seal_money: float = 0.0  # 同花顺扶摇盘中峰值封单额 (元)
    fuyao_hot_rank: int = 0  # 同花顺24h热股人气榜排名 (1-100, 0=未上榜)
    fuyao_hot_rank_change: int | None = None  # 人气排名变动
    fuyao_monitor_label: str = ""  # 交易所官方异动监控标签 (严重异动 / 重点监控)
    fuyao_monitor_period: str = ""  # 官方监控区间 (YYYY-MM-DD ~ YYYY-MM-DD)

    # Intraday seal-order change & break-duration detection (封单变化检测)
    initial_seal_amount: float = 0.0  # 首次封板瞬间封单额 (元)
    initial_seal_hands: int = 0  # 首次封板封单手数
    peak_seal_amount: float = 0.0  # 盘中峰值封单额 (元)
    seal_change_pct: float | None = None  # 收盘封单较初封变化 (%)
    seal_retain_pct: float | None = None  # 收盘封单占峰值留存率 (%)
    seal_trend_tag: str = ""  # 🔥持续加单 / 🔄回封加码 / 🔒稳固锁板 / ⚖️温和回落 / ⚠️大幅撤单
    first_break_time: str = ""  # 首次炸板/开板时刻
    first_hold_sec: int = 0  # 首次封板持续交易秒数
    first_hold_label: str = ""  # 首封持续耗时中文描述
    seal_timeline: list[dict[str, Any]] = field(default_factory=list)  # 封板-开板-收盘时间轴
    seal_change_note: str = ""  # 一句话封单变化摘要

    # Huatai Zhangle (涨乐财富通同源) TD9 神奇九转, CYQ 筹码峰 & 华泰研报/板块共振标签
    td9_count: int = 0  # +1..+9=红1~红9(上涨九转), -1..-9=绿1~绿9(下跌九转)
    td9_label: str = ""  # 🔥红9·九转高点预警 / 💎绿9·九转企稳抄底 等
    winner_pct: float = 0.0  # CYQ 筹码获利盘比例 (%)
    chip_avg_cost: float = 0.0  # CYQ 筹码平均成本 (元)
    chip_conc_90_pct: float = 0.0  # CYQ 90%筹码集中度 (%)
    chip_peak_price: float = 0.0  # CYQ 主筹峰值价格 (元)
    chip_peak_tag: str = ""  # ⛰️低位单峰突破 / 🔒筹码单峰锁仓 / 🧱上方套牢峰压制 等
    huatai_tag: str = ""  # 📑华泰调研/金股 / 🏛️华泰看多板块

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return d


@dataclass
class ZhaBanStock:
    """Stock that touched limit-up intraday but failed to close at limit-up."""

    code: str
    name: str
    pct_chg: float
    close_price: float
    limit_up_price: float
    turnover_amount: float
    turnover_rate: float
    first_seal_time: str
    break_count: int
    zt_stats: str
    amplitude: float
    industry: str
    # Broken-board seal-order decay & break-duration detection
    initial_seal_amount: float = 0.0  # 最初封单额 (元)
    initial_seal_hands: int = 0  # 最初封单手数
    peak_seal_amount: float = 0.0  # 盘中峰值封单额 (元)
    seal_decay_tag: str = ""  # ⚡秒炸砸穿(<1分) / 📉阶梯撤单递减 / 🎢冲高断崖衰减 / ⏰尾盘突袭炸板 / 🌊板上消耗炸板
    first_break_time: str = ""  # 首次炸板时间
    final_break_time: str = ""  # 彻底炸板时间
    first_hold_sec: int = 0  # 首次封住多久炸板 (秒)
    first_hold_label: str = ""  # 首次封住耗时 (如 12秒即炸 / 15分42秒)
    total_hold_sec: int = 0  # 全天累计封板时长 (秒)
    total_hold_label: str = ""  # 累计封板时长
    seal_trajectory: str = ""  # 封单减少趋势链 (如 2.78亿 → 2.44亿 → 1.98亿 → 0)
    seal_timeline: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DieTingStock:
    """Limit-down stock for sentiment contrast."""

    code: str
    name: str
    pct_chg: float
    close_price: float
    turnover_amount: float
    turnover_rate: float
    seal_amount: float
    last_seal_time: str
    consecutive_dt: int
    open_count: int
    industry: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PreviousZTStock:
    """Yesterday's limit-up stock performance today."""

    code: str
    name: str
    pct_chg: float
    close_price: float
    turnover_amount: float
    turnover_rate: float
    yesterday_seal_time: str
    yesterday_boards: int
    zt_stats: str
    industry: str
    promoted_today: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ThemeCluster:
    """Grouped limit-up theme cluster."""

    theme: str
    count: int
    max_boards: int
    total_seal_amount: float
    total_turnover_amount: float
    earliest_seal_time: str
    stocks: list[StockZTDetail] = field(default_factory=list)
    # Tonghuashun (同花顺) cross-validation metrics
    ths_board_name: str = ""
    ths_pct_chg: float | None = None
    ths_net_inflow: float | None = None  # 亿元
    ths_leader_stock: str = ""
    ths_driver_event: str = ""
    ths_cross_verdict: str = ""


@dataclass
class MarketSentiment:
    """Daily A-share short-term sentiment KPIs."""

    trade_date: str  # YYYY-MM-DD
    zt_count: int
    zb_count: int
    dt_count: int
    seal_rate_pct: float  # 封板率 = zt / (zt + zb)
    max_consecutive_boards: int
    lianban_count: int  # >=2连板数
    shouban_count: int  # 首板数
    prev_zt_count: int
    prev_zt_avg_pct: float  # 昨日涨停今日平均涨幅
    prev_zt_red_rate_pct: float  # 昨日涨停今日红盘率
    promotion_rate_pct: float  # 昨日涨停今日连板晋级率
    lianban_promotion_rate_pct: float  # 昨日连板今日晋级率
    total_zt_turnover: float  # 涨停股总成交额
    total_zt_seal: float  # 涨停股总封单额
    lhb_count: int = 0  # 龙虎榜上榜股票数(去重)
    zt_on_lhb_count: int = 0  # 涨停股上榜数
    lhb_inst_net_total: float = 0.0  # 上榜股机构合计净买额
    policy_count: int = 0  # 当期捕获国家政策与要闻数
    policy_s_count: int = 0  # S级高层定调数量
    policy_funding_count: int = 0  # 含国家资金投入的政策条数
    policy_strong_funding_count: int = 0  # 强资金落地（含明确金额/国债/补贴/大基金）条数
    zt_main_net_total: float = 0.0  # 涨停池主力合计净流入 (元)
    zt_super_net_total: float = 0.0  # 涨停池特大单合计净流入 (元)
    zt_pos_flow_count: int = 0  # 主力净流入涨停家数

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MarketMAAlignStock:
    """Full-market A-share 四线合一 / 三线合一 candidate (not restricted to limit-up stocks)."""

    code: str
    name: str
    market: str
    board_type: str
    industry: str = ""
    sub_industry: str = ""
    concepts: list[str] = field(default_factory=list)
    close_price: float = 0.0
    pct_chg: float = 0.0
    turnover_amount: float = 0.0  # 成交额 (元)
    turnover_rate: float = 0.0  # 换手率 (%)
    circulating_mv: float = 0.0  # 流通市值 (元)
    is_zt_today: bool = False
    fuyao_hot_rank: int = 0
    ma_align_stage: str = ""  # 四线合一·刚突破 / 四线合一·紧密粘合 / 三线合一·刚突破 / 三线合一·紧密粘合
    ma5: float = 0.0
    ma10: float = 0.0
    ma20: float = 0.0
    ma60: float = 0.0
    ma3_spread_pct: float = 999.0
    ma4_spread_pct: float = 999.0
    pre_min_spread_pct: float = 999.0
    tight_days_10d: int = 0
    vol_ratio_5d: float = 1.0
    vol_ratio_1d: float = 1.0
    volume_surge_tag: str = ""  # 巨量起爆 / 倍量放量 / 温和放量 / ""
    pierce_lines: bool = False
    quality_score: float = 0.0
    ma_align_note: str = ""
    td9_count: int = 0
    td9_label: str = ""
    winner_pct: float = 0.0
    chip_avg_cost: float = 0.0
    chip_conc_90_pct: float = 0.0
    chip_peak_price: float = 0.0
    chip_peak_tag: str = ""
    huatai_tag: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DailyResearchReport:
    """Complete daily research output."""

    trade_date: str  # YYYY-MM-DD
    generated_at: str
    market_overview: MarketOverview
    sentiment: MarketSentiment
    zt_stocks: list[StockZTDetail]
    zb_stocks: list[ZhaBanStock]
    dt_stocks: list[DieTingStock]
    prev_zt_stocks: list[PreviousZTStock]
    lhb_stocks: list[LHBStock]
    policy_items: list[PolicyItem]
    policy_signals: list[PolicySectorSignal]
    cctv_date: str
    theme_clusters: list[ThemeCluster]
    industry_counts: list[tuple[str, int]]
    pattern_counts: list[tuple[str, int]]
    session_counts: list[tuple[str, int]]
    ladder: dict[str, list[StockZTDetail]]
    ths_snapshot: dict[str, Any] = field(default_factory=dict)
    big_money_radar: dict[str, Any] = field(default_factory=dict)
    counter_trend_resisters: dict[str, Any] = field(default_factory=dict)
    capital_inflow_radar: dict[str, Any] = field(default_factory=dict)
    omni_picks: dict[str, Any] = field(default_factory=dict)
    omni_verification: dict[str, Any] = field(default_factory=dict)
    lhb_hot_money_radar: list[dict[str, Any]] = field(default_factory=list)
    lhb_hot_money_catalog: list[dict[str, str]] = field(default_factory=list)
    market_ma_align_stocks: list[MarketMAAlignStock] = field(default_factory=list)
    market_ma_scan_meta: dict[str, Any] = field(default_factory=dict)
    huatai_radar: dict[str, Any] = field(default_factory=dict)
    fundamentals_map: dict[str, dict[str, Any]] = field(default_factory=dict)
    calendar_radar: dict[str, Any] = field(default_factory=dict)
