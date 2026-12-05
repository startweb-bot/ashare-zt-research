"""Dragon-Tiger List (龙虎榜) seat classification and chip-structure analytics."""

from __future__ import annotations

import math
from typing import Any

from .models import LHBSeat, LHBStock


def _num(val: Any) -> float:
    """Safely coerce numeric values, converting None/NaN/inf to 0.0."""
    if val is None:
        return 0.0
    try:
        f = float(val)
        return 0.0 if (math.isnan(f) or math.isinf(f)) else f
    except Exception:
        return 0.0

# Curated well-known A-share seat keyword -> label & role
# Role values: 知名游资 / 量化
FAMOUS_SEATS: list[tuple[str, str, str]] = [
    ("上海长宁区江苏路", "章盟主", "知名游资"),
    ("江苏路证券营业部", "章盟主", "知名游资"),
    ("南京太平南路", "作手新一", "知名游资"),
    ("大连黄河路", "陈小群", "知名游资"),
    ("宁波桑田路", "桑田路", "知名游资"),
    ("北京呼家楼", "呼家楼", "知名游资"),
    ("西安朱雀大街", "方新侠", "知名游资"),
    ("西安西大街", "开源西大街", "知名游资"),
    ("福州六一中路", "六一中路", "知名游资"),
    ("上海溧阳路", "溧阳路", "知名游资"),
    ("上海凯滨路", "凯滨路", "知名游资"),
    ("杭州上塘路", "上塘路", "知名游资"),
    ("益田路荣超", "荣超商务", "知名游资"),
    ("北京中关村大街", "中关村", "知名游资"),
    ("北京广渠门内大街", "消闲派", "知名游资"),
    ("宜昌沿江大道", "消闲派", "知名游资"),
    ("上海武定路", "炒股养家/武定路", "知名游资"),
    ("上海宛平南路", "华鑫宛平南", "量化"),
    ("华鑫证券有限责任公司上海分公司", "华鑫上海(量化)", "量化"),
    ("华鑫证券上海分公司", "华鑫上海(量化)", "量化"),
    ("中国国际金融股份有限公司上海分公司", "中金上海(量化)", "量化"),
    ("瑞银证券有限责任公司上海花园石桥路", "瑞银量化", "量化"),
    ("高盛(中国)证券有限责任公司上海浦东新区世纪大道", "高盛量化", "量化"),
    ("摩根大通证券(中国)有限公司上海银城中路", "摩根量化", "量化"),
    ("华泰证券股份有限公司总部", "华泰总部(量化)", "量化"),
    ("开源证券股份有限公司西安太华路", "开源量化", "量化"),
    ("中国银河证券股份有限公司北京中关村大街", "中关村游资", "知名游资"),
    ("宁波解放南路", "解放南路", "知名游资"),
    ("成都北一环", "成都系", "知名游资"),
    ("成都南北一环", "成都系", "知名游资"),
    ("深圳深南东路", "深圳游资", "知名游资"),
    ("上海浦东新区锦康路", "游资席位", "知名游资"),
    ("上海浦东新区前滩大道", "上海前滩", "知名游资"),
]


def classify_seat(seat_name: str) -> tuple[str, str]:
    """Return (role, tag) for a Dragon-Tiger List trading seat."""
    name = str(seat_name or "").strip()
    if not name:
        return "普通席位", ""
    if "机构专用" in name:
        return "机构", "机构专用"
    if "沪股通专用" in name:
        return "北向", "沪股通"
    if "深股通专用" in name:
        return "北向", "深股通"
    if "东方财富证券" in name and "拉萨" in name:
        return "拉萨散户", "拉萨天团"

    for keyword, label, role in FAMOUS_SEATS:
        if keyword in name:
            return role, label

    return "普通席位", ""


def _fmt_amt(val: float) -> str:
    if abs(val) >= 1e8:
        return f"{val / 1e8:.2f}亿"
    if abs(val) >= 1e4:
        return f"{val / 1e4:.0f}万"
    return f"{val:.0f}元"


def analyze_lhb_chip_structure(
    buy_seats: list[LHBSeat],
    sell_seats: list[LHBSeat],
    net_amount: float,
) -> tuple[float, float, float, list[str], str, str]:
    """Analyze institutional/northbound/retail/hot-money flows from top-5 seats.

    Returns: (inst_net, north_net, lasa_buy_ratio_pct, tags, verdict, summary)
    """
    # Deduplicate same-seat appearance across buy & sell lists when computing net flows
    inst_buy = sum(s.buy_amount for s in buy_seats if s.role == "机构")
    inst_sell_in_buy = sum(s.sell_amount for s in buy_seats if s.role == "机构")
    # Seats in sell list that were NOT already counted in buy list (approximate via exact tuple match)
    buy_keys = {(s.name, round(s.buy_amount, 1), round(s.sell_amount, 1)) for s in buy_seats}
    extra_sell_seats = [
        s for s in sell_seats if (s.name, round(s.buy_amount, 1), round(s.sell_amount, 1)) not in buy_keys
    ]

    inst_extra_buy = sum(s.buy_amount for s in extra_sell_seats if s.role == "机构")
    inst_extra_sell = sum(s.sell_amount for s in extra_sell_seats if s.role == "机构")
    inst_net = (inst_buy + inst_extra_buy) - (inst_sell_in_buy + inst_extra_sell)

    north_buy = sum(s.buy_amount for s in buy_seats if s.role == "北向") + sum(
        s.buy_amount for s in extra_sell_seats if s.role == "北向"
    )
    north_sell = sum(s.sell_amount for s in buy_seats if s.role == "北向") + sum(
        s.sell_amount for s in extra_sell_seats if s.role == "北向"
    )
    north_net = north_buy - north_sell

    total_buy5 = sum(s.buy_amount for s in buy_seats)
    lasa_buy = sum(s.buy_amount for s in buy_seats if s.role == "拉萨散户")
    quant_buy = sum(s.buy_amount for s in buy_seats if s.role == "量化")
    hot_buy = sum(s.buy_amount for s in buy_seats if s.role == "知名游资")

    lasa_ratio = round(lasa_buy / total_buy5 * 100.0, 1) if total_buy5 > 0 else 0.0
    quant_ratio = round(quant_buy / total_buy5 * 100.0, 1) if total_buy5 > 0 else 0.0

    # Collect highlight tags
    tags: list[str] = []
    seen_tags: set[str] = set()
    for s in buy_seats:
        if s.tag and s.tag not in seen_tags:
            seen_tags.add(s.tag)
            tags.append(s.tag)
    if inst_net < -1.5e7 and "机构卖出" not in seen_tags:
        tags.append("机构卖出")

    # Verdict classification
    if not buy_seats and not sell_seats:
        verdict = "龙虎榜上榜"
    elif lasa_ratio >= 35.0:
        verdict = "拉萨散户接盘警惕"
    elif inst_net >= 1.0e7 and hot_buy >= 2.0e7:
        verdict = "机构+游资合力"
    elif inst_net >= 1.5e7:
        verdict = "机构主导净买"
    elif inst_net <= -2.0e7 and net_amount < 0:
        verdict = "机构大举出货"
    elif hot_buy >= 2.5e7 and net_amount > 0:
        verdict = "知名游资主封"
    elif quant_ratio >= 30.0:
        verdict = "量化主导博弈"
    elif north_net >= 2.0e7:
        verdict = "北向资金主买"
    elif net_amount >= 3.0e7:
        verdict = "主力净买主导"
    elif net_amount <= -3.0e7:
        verdict = "主力净卖分歧"
    else:
        verdict = "游资/普通席位博弈"

    # Build concise summary
    bits: list[str] = [f"龙虎榜净买{_fmt_amt(net_amount)}"]
    if abs(inst_net) >= 1e6:
        bits.append(f"机构{'净买' if inst_net >= 0 else '净卖'}{_fmt_amt(abs(inst_net))}")
    if abs(north_net) >= 5e6:
        bits.append(f"北向{'净买' if north_net >= 0 else '净卖'}{_fmt_amt(abs(north_net))}")
    hot_names = [s.tag for s in buy_seats if s.role in ("知名游资", "量化") and s.tag]
    if hot_names:
        uniq_hot = list(dict.fromkeys(hot_names))
        bits.append("买榜现身：" + "、".join(uniq_hot[:4]))
    if lasa_ratio >= 20.0:
        bits.append(f"拉萨系占买五{lasa_ratio:.0f}%")

    return round(inst_net, 2), round(north_net, 2), lasa_ratio, tags, verdict, "；".join(bits)


def parse_lhb_seats(raw_rows: list[dict[str, Any]], primary_type: str | None = None) -> list[LHBSeat]:
    """Parse Eastmoney top-5 buy or sell seat rows, filtering to one board type if multiple exist."""
    if not raw_rows:
        return []

    target_type = primary_type
    if not target_type:
        types = [str(r.get("类型", "")).strip() for r in raw_rows if r.get("类型")]
        # Prefer single-day reason over 3-day cumulative reason
        single_day = [t for t in types if "连续三个交易日" not in t]
        target_type = single_day[0] if single_day else (types[0] if types else "")

    filtered = [r for r in raw_rows if not target_type or str(r.get("类型", "")).strip() == target_type]
    seats: list[LHBSeat] = []
    for r in filtered[:5]:
        name = str(r.get("交易营业部名称", "")).strip()
        role, tag = classify_seat(name)
        buy_amt = _num(r.get("买入金额"))
        sell_amt = _num(r.get("卖出金额"))
        net_amt = _num(r.get("净额")) if r.get("净额") is not None else (buy_amt - sell_amt)
        buy_ratio = _num(r.get("买入金额-占总成交比例")) * 100.0
        sell_ratio = _num(r.get("卖出金额-占总成交比例")) * 100.0
        seats.append(
            LHBSeat(
                name=name,
                role=role,
                tag=tag,
                buy_amount=buy_amt,
                sell_amount=sell_amt,
                net_amount=net_amt,
                buy_ratio_pct=round(buy_ratio, 2),
                sell_ratio_pct=round(sell_ratio, 2),
            )
        )
    return seats
