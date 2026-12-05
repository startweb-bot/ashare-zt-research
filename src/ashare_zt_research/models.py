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

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DailyResearchReport:
    """Complete daily research output."""

    trade_date: str  # YYYY-MM-DD
    generated_at: str
    sentiment: MarketSentiment
    zt_stocks: list[StockZTDetail]
    zb_stocks: list[ZhaBanStock]
    dt_stocks: list[DieTingStock]
    prev_zt_stocks: list[PreviousZTStock]
    theme_clusters: list[ThemeCluster]
    industry_counts: list[tuple[str, int]]
    pattern_counts: list[tuple[str, int]]
    session_counts: list[tuple[str, int]]
    ladder: dict[str, list[StockZTDetail]]
