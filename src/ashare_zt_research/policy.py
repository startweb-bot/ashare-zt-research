"""National policy monitoring, CCTV Xinwen Lianbo parsing, and A-share sector mapping."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from .models import PolicyItem, PolicySectorSignal, StockZTDetail

LEVEL_ORDER = {"S级·高层定调": 0, "A级·部委政策": 1, "B级·产业催化": 2}

OFFICIAL_AUTHORITATIVE_SOURCES: tuple[str, ...] = (
    "中国政府网",
    "国家发改委",
    "财政部",
    "中国人民银行",
    "中国证监会",
    "国务院国资委",
    "国家统计局",
    "部委政策库",
    "新闻联播",
    "国家队/大行公告",
)

# National fiscal / state-capital funding rules: (channel_label, keywords)
STATE_FUNDING_RULES: list[tuple[str, tuple[str, ...]]] = [
    (
        "特别国债/专项债",
        (
            "超长期特别国债",
            "特别国债",
            "地方政府专项债",
            "专项债",
            "增发国债",
            "国债资金",
            "两重建设资金",
            "两新资金",
            "发行国债",
        ),
    ),
    (
        "财政拨款/补贴",
        (
            "财政部下达",
            "中央财政",
            "财政补贴",
            "财政资金",
            "财政支出",
            "财政拨款",
            "财政投入",
            "中央预算内投资",
            "预算内投资",
            "财政贴息",
            "贴息",
            "以旧换新补贴",
            "大规模设备更新",
            "消费品以旧换新",
            "财政金融协同促内需",
            "基础设施REITs",
            "消费补贴",
            "购新补贴",
            "育儿补贴",
            "奖补资金",
            "专项资金",
            "转移支付",
            "下达资金",
            "安排资金",
            "减税降费",
            "财政支持",
        ),
    ),
    (
        "央行工具/信贷",
        (
            "再贷款",
            "结构性货币政策工具",
            "互换便利",
            "股票回购增持再贷款",
            "专项再贷款",
            "政策性开发性金融工具",
            "抵押补充贷款",
            "PSL",
            "释放长期流动性",
            "信贷投放",
            "专项贷款",
            "中长期贷款",
            "金融支持",
            "降准",
            "降息",
        ),
    ),
    (
        "国资基金/大行参设",
        (
            "国家集成电路",
            "大基金",
            "中国互联网投资基金",
            "互联网投资基金",
            "网络安全基金",
            "国家创业投资引导基金",
            "国家引导基金",
            "引导基金",
            "产业投资基金",
            "政府投资基金",
            "母基金",
            "央企基金",
            "国资基金",
            "国新投资",
            "中央汇金",
            "平准基金",
            "战略性新兴产业基金",
            "未来产业基金",
            "国家队",
            "宽基ETF",
            "沪深300ETF",
            "ETF净流入",
            "ETF净申购",
            "险资举牌",
            "举牌",
            "社保基金新进",
            "公募调仓",
            "认缴出资",
            "认缴安排",
            "拟出资",
            "以自有资金出资",
            "基金总规模",
            "注资",
            "增资",
        ),
    ),
    (
        "重大工程/投资",
        (
            "重大项目投资",
            "重大工程投资",
            "总投资",
            "计划投资",
            "新增投资",
            "扩大有效投资",
            "基建投资",
            "电网投资",
            "水利投资",
            "铁路投资",
            "算力投资",
            "固定资产投资",
            "投资规模",
            "资本开支",
            "项目清单",
            "投资项目",
        ),
    ),
]

STRONG_FUNDING_TRIGGERS: tuple[str, ...] = (
    "超长期特别国债",
    "特别国债",
    "地方政府专项债",
    "专项债",
    "中央预算内投资",
    "预算内投资",
    "财政部下达",
    "中央财政",
    "财政补贴",
    "财政拨款",
    "财政贴息",
    "下达资金",
    "安排资金",
    "以旧换新补贴",
    "大规模设备更新",
    "消费品以旧换新",
    "财政金融协同促内需",
    "购新补贴",
    "奖补资金",
    "专项资金",
    "再贷款",
    "互换便利",
    "股票回购增持再贷款",
    "大基金",
    "中国互联网投资基金",
    "互联网投资基金",
    "网络安全基金",
    "国家创业投资引导基金",
    "国家引导基金",
    "政府投资基金",
    "平准基金",
    "中央汇金",
    "认缴出资",
    "认缴安排",
    "基金总规模",
    "以自有资金出资",
    "注资",
)

STATE_GIANT_KEYWORDS: tuple[str, ...] = (
    "工商银行",
    "农业银行",
    "中国银行",
    "建设银行",
    "交通银行",
    "邮储银行",
    "国有大行",
    "中国人寿",
    "中国平安",
    "中国太保",
    "新华保险",
    "中国人保",
    "中国移动",
    "中国电信",
    "中国联通",
    "国家电网",
    "中国电科",
    "中国石油",
    "中国石化",
    "中央汇金",
    "国新投资",
    "中国诚通",
    "社保基金",
)

# Context words around numbers that represent fines/company revenue/sales/people rather than state funding
NON_FUNDING_AMOUNT_CTX: tuple[str, ...] = (
    "罚款",
    "罚没",
    "没收",
    "涉案",
    "欺诈",
    "违法所得",
    "被罚",
    "营收",
    "营业收入",
    "销售额",
    "销售收入",
    "带动销售",
    "成交额",
    "总资产",
    "资产总额",
    "净利润",
    "市值",
    "亏损",
)

FOREIGN_CENTRAL_BANK_NOISE: tuple[str, ...] = (
    "俄罗斯央行",
    "欧洲央行",
    "日本央行",
    "英国央行",
    "韩国央行",
    "印度央行",
    "美联储",
    "瑞士央行",
    "澳洲联储",
)

_AMOUNT_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(万亿元|亿元|亿美元|(?:万亿|亿)(?!人|户|次|千瓦|吨|平|亩|股|份|件|台|只|家|元))")


STATE_ENTITY_CONTEXT: tuple[str, ...] = (
    "中央",
    "国务院",
    "国家",
    "财政",
    "政府",
    "央行",
    "人民银行",
    "发改委",
    "工信部",
    "商务部",
    "国资委",
    "科技部",
    "能源局",
    "数据局",
    "央企",
    "国企",
    "国资",
    "大基金",
    "引导基金",
    "特别国债",
    "专项债",
    *STATE_GIANT_KEYWORDS,
)


def detect_state_funding(title: str, content: str, source: str = "") -> dict[str, Any]:
    """Detect whether a policy involves concrete state fiscal / capital investment and extract scale."""
    text = f"{title} {content[:1500]}"
    if any(fb in title for fb in FOREIGN_CENTRAL_BANK_NOISE) or "记账式贴现" in title or "记账式附息" in title:
        return {
            "has_state_funding": False,
            "funding_level": "",
            "funding_types": [],
            "funding_amounts": [],
            "funding_amount_max_yi": 0.0,
        }
    is_state_ctx = (
        source in OFFICIAL_AUTHORITATIVE_SOURCES
        or any(k in text for k in STATE_ENTITY_CONTEXT)
    )
    if not is_state_ctx:
        return {
            "has_state_funding": False,
            "funding_level": "",
            "funding_types": [],
            "funding_amounts": [],
            "funding_amount_max_yi": 0.0,
        }

    matched_types: list[str] = []
    for label, kws in STATE_FUNDING_RULES:
        if any(k in text for k in kws):
            matched_types.append(label)

    # Extract monetary amounts that are NOT fines / company revenue noise
    amount_entries: list[tuple[float, str]] = []
    seen_disp: set[str] = set()
    max_yi = 0.0
    if matched_types or any(k in text for k in ("投资", "资金", "基金", "补贴", "预算", "国债", "财政", "贷款", "拨款", "出资", "认缴")):
        for m in _AMOUNT_RE.finditer(text):
            start = max(0, m.start() - 12)
            end = min(len(text), m.end() + 10)
            ctx = text[start:end]
            if any(bad in ctx for bad in NON_FUNDING_AMOUNT_CTX):
                continue
            raw_num = m.group(1).replace(",", "")
            val = float(raw_num)
            unit = m.group(2)
            if val <= 0:
                continue
            if "万亿" in unit:
                yi_val = val * 10000.0
                disp = f"{raw_num}万亿元"
            elif "美元" in unit:
                yi_val = val * 7.2
                disp = f"{raw_num}亿美元"
            else:
                yi_val = val
                disp = f"{raw_num}亿元"
            if yi_val >= 1.0:
                if disp not in seen_disp:
                    seen_disp.add(disp)
                    amount_entries.append((yi_val, disp))
                if yi_val > max_yi:
                    max_yi = yi_val

    # Keep headline amount first + largest scales (e.g. "100亿元", "1000亿元", "301亿元")
    amounts: list[str] = []
    if amount_entries:
        first_disp = amount_entries[0][1]
        amounts.append(first_disp)
        for _, disp in sorted(amount_entries[1:], key=lambda x: -x[0]):
            if disp not in amounts:
                amounts.append(disp)
            if len(amounts) >= 3:
                break

    has_strong_kw = any(k in text for k in STRONG_FUNDING_TRIGGERS)
    has_funding = bool(matched_types) or max_yi >= 10.0

    if not has_funding:
        return {
            "has_state_funding": False,
            "funding_level": "",
            "funding_types": [],
            "funding_amounts": [],
            "funding_amount_max_yi": 0.0,
        }

    if has_strong_kw or max_yi >= 10.0:
        level = "💰强资金落地"
    else:
        level = "💵政策资金支持"

    if not matched_types:
        matched_types = ["重大工程/投资"]

    return {
        "has_state_funding": True,
        "funding_level": level,
        "funding_types": matched_types[:3],
        "funding_amounts": amounts[:3],
        "funding_amount_max_yi": round(max_yi, 2),
    }

S_LEVEL_KEYWORDS = (
    "习近平",
    "中央政治局",
    "中央经济工作会议",
    "中央金融工作会议",
    "中央深改委",
    "中共中央",
    "国务院常务会议",
    "国常会",
    "国务院办公厅",
    "国务院印发",
    "国务院关于",
    "国务院总理",
    "李强",
    "全国人大常委会",
    "十五五",
)

A_LEVEL_KEYWORDS = (
    "证监会",
    "人民银行",
    "央行",
    "发改委",
    "国家发展改革委",
    "工信部",
    "工业和信息化部",
    "财政部",
    "商务部",
    "国资委",
    "科技部",
    "金融监管总局",
    "国家金融监督管理总局",
    "国家能源局",
    "国家数据局",
    "国铁集团",
    "医保局",
    "国家医保局",
    "农业农村部",
    "住建部",
    "自然资源部",
    "交通运输部",
    "生态环境部",
    "国家卫健委",
    "中央汇金",
    "两办",
    "降准",
    "降息",
    "LPR",
    "超长期特别国债",
    "专项债",
    "条例",
)

# Noise filter for non-market political/social/sports/crime headlines
NOISE_KEYWORDS = (
    "涉嫌严重违纪违法",
    "纪律审查",
    "监察调查",
    "致电慰问",
    "致贺电",
    "致唁电",
    "纪念",
    "诞辰",
    "国家宪法日",
    "宪法宣传",
    "宣传教育",
    "心理健康",
    "精神卫生",
    "哲学社会科学",
    "会计专业技术资格考试",
    "典型案例征集",
    "行政处罚案件违法所得",
    "记账式贴现",
    "记账式附息",
    "俄罗斯央行",
    "欧洲央行",
    "日本央行",
    "国际联播快讯",
    "国内联播快讯",
    "足球",
    "篮球",
    "奥运会",
    "天气预报",
    "强降雨",
    "暴雪",
)

# Policy keyword rules -> (A-share policy sector label, trigger keywords, ZT stock matching keywords)
POLICY_SECTOR_RULES: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = [
    (
        "资本市场改革 / 稳市",
        (
            "证监会",
            "资本市场",
            "稳市",
            "平准基金",
            "中央汇金",
            "违规减持",
            "违规转让证券",
            "未公开信息交易",
            "中长期资金",
            "并购重组",
            "退市",
            "公募基金",
            "科创板",
            "北交所",
        ),
        ("证券", "多元金融", "银行", "并购重组", "股权转让", "创投", "金融科技"),
    ),
    (
        "宏观财政 / 货币宽信用",
        (
            "财政政策",
            "货币政策",
            "降准",
            "降息",
            "LPR",
            "逆周期",
            "超长期特别国债",
            "专项债",
            "化债",
            "中央预算内投资",
            "央行",
            "人民银行",
            "经济工作",
        ),
        ("银行", "保险", "证券", "多元金融", "房地产", "基建"),
    ),
    (
        "人工智能与国产算力",
        (
            "人工智能",
            "大模型",
            "算力",
            "数据中心",
            "IDC",
            "智算",
            "东数西算",
            "数字中国",
            "数字经济",
            "数据要素",
            "国家数据局",
            "信息基础设施",
            "中国互联网投资基金",
            "互联网投资基金",
            "昇腾",
            "AI",
        ),
        ("人工智能", "AI", "算力", "华为", "软件开发", "IT服务", "通信", "大数据", "数据要素", "云计算"),
    ),
    (
        "量子科技与网安信创",
        (
            "量子",
            "抗量子",
            "商用密码",
            "密码技术",
            "网络安全",
            "网络安全基金",
            "中国互联网投资基金",
            "互联网投资基金",
            "网信",
            "信息基础设施",
            "数据安全",
            "信息安全",
            "信创",
            "自主可控",
            "国产软件",
        ),
        ("量子", "网络安全", "数据安全", "信创", "国产软件", "计算机", "软件开发"),
    ),
    (
        "半导体与集成电路",
        ("半导体", "集成电路", "芯片", "光刻机", "存储芯片", "国产替代", "晶圆", "HBM"),
        ("半导体", "芯片", "光刻机", "存储", "电子", "集成电路", "元件"),
    ),
    (
        "商业航天与低空经济",
        ("商业航天", "航天", "卫星", "天问", "探月", "深空", "火箭", "低空经济", "无人机", "eVTOL", "民航"),
        ("商业航天", "卫星", "航天", "无人机", "低空", "航空", "军工"),
    ),
    (
        "高端制造与轨交机器人",
        ("机器人", "具身智能", "人形机器人", "高端装备", "智能制造", "工业母机", "CR450", "高铁", "动车组", "国铁", "设备更新"),
        ("机器人", "专用设备", "通用设备", "轨交", "汽车零部件", "高端装备", "工业母机"),
    ),
    (
        "扩内需 / “两新”促消费",
        (
            "以旧换新",
            "两新",
            "促消费",
            "扩大内需",
            "扩内需",
            "消费券",
            "首发经济",
            "家电",
            "汽车消费",
            "零售",
            "文旅",
            "服务消费",
            "冰雪经济",
        ),
        ("家电", "白色家电", "小家电", "白酒", "食品", "饮料", "零售", "百货", "商业", "旅游", "电商", "汽车"),
    ),
    (
        "“两重”基建与电力新能源",
        (
            "两重",
            "重大战略",
            "水利",
            "电网",
            "特高压",
            "储能",
            "新能源",
            "绿电",
            "绿色电力",
            "核电",
            "核聚变",
            "氢能",
            "光伏",
            "风电",
            "碳中和",
            "国家能源局",
        ),
        ("储能", "光伏", "风电", "风能", "核电", "氢能", "电网", "电力", "新能源", "工程", "建筑", "水电"),
    ),
    (
        "农业农村现代化 / 种业",
        ("农业农村现代化", "农业强国", "乡村振兴", "粮食安全", "种业", "耕地", "灌区", "农机", "三农", "海洋牧场", "渔业"),
        ("农业", "种植", "种业", "农化", "渔业", "水产", "养殖", "农机"),
    ),
    (
        "生物制造与医药健康",
        ("生物制造", "合成生物", "创新药", "医保", "集采", "医疗器械", "生物医药", "银发经济", "养老", "卫健委"),
        ("医药", "生物", "制药", "医疗", "诊断", "养老", "健康"),
    ),
    (
        "国企改革与市值管理",
        ("国企改革", "央企", "国资委", "市值管理", "央国企", "国有企业", "资产整合"),
        ("央国企改革", "国企改革", "中字头", "央企"),
    ),
    (
        "房地产与城市更新",
        ("房地产", "止跌回稳", "城市更新", "城中村", "保障性住房", "住建部", "房贷", "公积金"),
        ("房地产", "建筑", "建材", "装修", "家居", "水泥"),
    ),
    (
        "基础教育与职业教育",
        ("基础教育", "职业教育", "教育强国", "高等教育", "教育部", "人才培养"),
        ("教育", "出版", "传媒"),
    ),
    (
        "化工反内卷与关键矿产",
        ("稀土", "关键矿产", "锂电", "电池", "化工", "反内卷", "产能出清", "绿色低碳", "民爆", "钛白粉"),
        ("化学", "化工", "民爆", "钛", "稀土", "小金属", "能源金属", "电池", "新材料"),
    ),
    (
        "对外开放与跨境贸易",
        ("自贸区", "自贸港", "海南自贸", "跨境电商", "外贸", "出口", "一带一路", "关税", "进博会", "商务部"),
        ("跨境", "贸易", "港口", "航运", "物流", "自贸", "外贸", "出海"),
    ),
]


def _classify_policy_level(title: str, content: str, source: str) -> str | None:
    """Grade policy importance (S/A/B) or return None if irrelevant noise."""
    text = f"{title} {content[:300]}"
    if any(n in title for n in NOISE_KEYWORDS):
        # Allow CCTV '国内联播快讯' ONLY if body mentions economic/policy keywords
        if "国内联播快讯" in title and any(k in content for k in A_LEVEL_KEYWORDS):
            return "A级·部委政策"
        return None

    if source in (
        "中国政府网",
        "国家发改委",
        "财政部",
        "中国人民银行",
        "中国证监会",
        "国务院国资委",
        "部委政策库",
    ):
        # Filter purely diplomatic bilateral courtesies without domestic market policy substance
        if "会见" in title and not any(k in text for k in ("证监会", "资本市场", "金融", "投资", "央行", "经济", "贸易")):
            return None
        if any(k in text for k in S_LEVEL_KEYWORDS) or any(
            k in title
            for k in ("经国务院同意", "大规模设备更新和消费品以旧换新", "财政金融协同促内需", "货币政策委员会", "常态化稳市机制", "资本市场改革发展稳定")
        ):
            return "S级·高层定调"
        return "A级·部委政策"

    if source == "国家统计局":
        if any(k in title for k in ("GDP", "工业企业利润", "PMI", "制造业采购经理", "固定资产投资", "社会消费品零售", "CPI")):
            return "A级·部委政策"
        for _, triggers, _ in POLICY_SECTOR_RULES:
            if any(t in title for t in triggers):
                return "A级·部委政策"
        return None

    # Official state-owned giant / big-bank major fund investment announcements
    if source == "国家队/大行公告":
        f_info = detect_state_funding(title, content)
        if f_info["funding_amount_max_yi"] >= 500.0 or (
            f_info["funding_amount_max_yi"] >= 50.0 and any(k in text for k in ("国家", "中国互联网投资基金", "大基金", "引导基金", "网络安全"))
        ):
            return "S级·高层定调"
        return "A级·部委政策"

    # Flash news (CLS / Eastmoney / THS): only grade S/A when the TITLE itself is a direct policy release
    # OR a state-owned bank / central SOE / national fund commits major capital (>=10B/1B scale)
    if source in ("财联社电报", "东财要闻", "同花顺快讯"):
        if any(k in title for k in S_LEVEL_KEYWORDS):
            return "S级·高层定调"
        if any(k in title for k in A_LEVEL_KEYWORDS):
            return "A级·部委政策"
        if any(g in text for g in STATE_GIANT_KEYWORDS) and any(
            fk in text for fk in ("基金", "出资", "认缴", "注资", "增资", "投资")
        ):
            f_info = detect_state_funding(title, content)
            if f_info["has_state_funding"] and f_info["funding_amount_max_yi"] >= 500.0:
                return "S级·高层定调"
            if f_info["has_state_funding"] and f_info["funding_amount_max_yi"] >= 10.0:
                return "A级·部委政策"
        for _, triggers, _ in POLICY_SECTOR_RULES:
            if any(t in title for t in triggers):
                return "B级·产业催化"
        return None

    if any(k in text for k in S_LEVEL_KEYWORDS):
        if source == "新闻联播" and not any(
            kw in text
            for kw in (
                "经济",
                "发展",
                "产业",
                "科技",
                "创新",
                "改革",
                "农业",
                "市场",
                "投资",
                "消费",
                "金融",
                "制造",
                "能源",
                "物流",
                "十五五",
                "贸易",
            )
        ):
            return None
        return "S级·高层定调"

    if any(k in text for k in A_LEVEL_KEYWORDS):
        return "A级·部委政策"

    # Check B-level industrial policy / catalyst match
    for _, triggers, _ in POLICY_SECTOR_RULES:
        if any(t in text for t in triggers):
            return "B级·产业催化"

    return None


def _map_sectors(title: str, content: str) -> list[str]:
    text = f"{title} {content[:1100]}"
    matched: list[str] = []
    for sector, triggers, _ in POLICY_SECTOR_RULES:
        hits = sum(1 for t in triggers if t in text)
        if hits >= 1:
            matched.append((hits, sector))
    matched.sort(key=lambda x: -x[0])
    return [sec for _, sec in matched[:3]]


def _match_zt_stocks_for_sectors(
    sectors: list[str], zt_stocks: list[StockZTDetail]
) -> tuple[list[str], list[str]]:
    """Find today's limit-up stocks resonating with mapped policy sectors."""
    if not sectors or not zt_stocks:
        return [], []

    match_tokens: list[str] = []
    sector_set = set(sectors)
    for sec, _, stock_kws in POLICY_SECTOR_RULES:
        if sec in sector_set:
            match_tokens.extend(stock_kws)

    codes: list[str] = []
    names: list[str] = []
    for st in zt_stocks:
        haystack = " ".join([st.primary_theme, st.industry, *st.concepts[:12]])
        if any(tok in haystack for tok in match_tokens):
            codes.append(st.code)
            names.append(st.name)
    return codes, names


def build_policy_radar(
    cctv_rows: list[dict[str, Any]],
    gov_rows: list[dict[str, Any]],
    flash_rows: list[dict[str, Any]],
    zt_stocks: list[StockZTDetail],
) -> tuple[list[PolicyItem], list[PolicySectorSignal]]:
    """Consolidate, deduplicate, grade, and map policies against today's limit-up stocks."""
    raw_items: list[PolicyItem] = []
    seen_titles: set[str] = set()

    def _add_candidate(title: str, content: str, source: str, pub_date: str, url: str = "") -> None:
        clean_title = str(title or "").strip().replace("\n", " ")
        clean_content = str(content or "").strip().replace("\n", " ")
        if not clean_title or len(clean_title) < 6:
            return
        s_dedup = re.sub(r"[《》“”\"'、，。：；！？\s（）()【】\[\]]", "", clean_title)
        s_dedup = (
            s_dedup.replace("国家发展改革委", "发改委")
            .replace("国家发改委", "发改委")
            .replace("有关负责同志", "")
            .replace("有关负责人", "")
            .replace("有关部门负责人", "")
        )
        dedup_key = s_dedup[:22]
        if dedup_key in seen_titles:
            return

        level = _classify_policy_level(clean_title, clean_content, source)
        if not level:
            return

        sectors = _map_sectors(clean_title, clean_content)
        funding = detect_state_funding(clean_title, clean_content, source=source)
        # For flash news (noisy), require at least one concrete mapped sector OR explicit strong state funding
        if source in ("财联社电报", "东财要闻", "同花顺快讯") and not sectors and not funding["has_state_funding"]:
            return

        seen_titles.add(dedup_key)
        summary = clean_content[:160] + ("…" if len(clean_content) > 160 else "")
        if not summary:
            summary = clean_title

        zt_codes, zt_names = _match_zt_stocks_for_sectors(sectors, zt_stocks)
        raw_items.append(
            PolicyItem(
                title=clean_title,
                source=source,
                pub_date=str(pub_date or "").strip(),
                level=level,
                summary=summary,
                url=str(url or "").strip(),
                mapped_sectors=sectors or ["宏观综合"],
                matched_zt_codes=zt_codes[:8],
                matched_zt_names=zt_names[:8],
                has_state_funding=bool(funding["has_state_funding"]),
                funding_level=str(funding["funding_level"]),
                funding_types=list(funding["funding_types"]),
                funding_amounts=list(funding["funding_amounts"]),
                funding_amount_max_yi=float(funding["funding_amount_max_yi"]),
            )
        )

    def _norm_dedup_key(t: str) -> str:
        s = re.sub(r"[《》“”\"'、，。：；！？\s（）()【】\[\]]", "", t)
        s = (
            s.replace("国家发展改革委", "发改委")
            .replace("国家发改委", "发改委")
            .replace("有关负责同志", "")
            .replace("有关负责人", "")
            .replace("有关部门负责人", "")
        )
        return s[:22]

    # Process authoritative official sources FIRST so media reposts are automatically deduplicated away
    # 1. Official gov.cn & central ministry portals
    for r in gov_rows:
        _add_candidate(
            r.get("title", ""),
            r.get("summary", ""),
            r.get("source", "中国政府网"),
            r.get("pub_date", ""),
            r.get("url", ""),
        )

    # 2. CCTV Xinwen Lianbo
    for r in cctv_rows:
        d = str(r.get("date", "")).strip()
        if len(d) == 8 and d.isdigit():
            d = f"{d[:4]}-{d[4:6]}-{d[6:8]}"
        _add_candidate(r.get("title", ""), r.get("content", ""), "新闻联播", d)

    # 3. State-giant statutory announcements first, then CLS/Eastmoney/THS flashes
    ordered_flashes = sorted(
        flash_rows,
        key=lambda r: 0 if r.get("source") == "国家队/大行公告" else 1,
    )
    for r in ordered_flashes:
        _add_candidate(
            r.get("title", ""),
            r.get("content", ""),
            r.get("source", "财联社电报"),
            r.get("pub_date", ""),
            r.get("url", ""),
        )

    # Sort: concrete state-capital / fiscal funding items FIRST, then official .gov.cn / ministry sources, then level & date
    source_order = {
        "中国政府网": 0,
        "财政部": 1,
        "国家发改委": 2,
        "中国人民银行": 3,
        "中国证监会": 4,
        "国务院国资委": 5,
        "部委政策库": 6,
        "国家队/大行公告": 7,
        "新闻联播": 8,
        "国家统计局": 9,
        "财联社电报": 10,
        "同花顺快讯": 11,
        "东财要闻": 12,
    }
    funding_order = {"💰强资金落地": 0, "💵政策资金支持": 1, "": 2}

    def _date_day_num(dt_str: str) -> int:
        digits = re.sub(r"\D", "", str(dt_str or "")[:10])
        return int(digits[:8]) if len(digits) >= 8 else 0

    def _selection_priority_key(x: PolicyItem) -> tuple[Any, ...]:
        is_official = 0 if x.source in OFFICIAL_AUTHORITATIVE_SOURCES else 1
        if x.funding_level == "💰强资金落地":
            tier = 0
        elif x.funding_level == "💵政策资金支持":
            tier = 1
        elif is_official == 0:
            tier = 2
        else:
            tier = 3
        return (
            tier,
            is_official,
            -_date_day_num(x.pub_date),
            LEVEL_ORDER.get(x.level, 9),
            -round(float(x.funding_amount_max_yi or 0.0), 2),
            source_order.get(x.source, 15),
        )

    def _chronological_display_key(x: PolicyItem) -> tuple[Any, ...]:
        """Primary sort by latest publication date (YYYY-MM-DD desc); within same day prioritize funding & official authority."""
        is_official = 0 if x.source in OFFICIAL_AUTHORITATIVE_SOURCES else 1
        return (
            -_date_day_num(x.pub_date),
            funding_order.get(x.funding_level, 2),
            is_official,
            LEVEL_ORDER.get(x.level, 9),
            -round(float(x.funding_amount_max_yi or 0.0), 2),
            -len(x.matched_zt_codes or []),
            source_order.get(x.source, 15),
        )

    raw_items.sort(key=_selection_priority_key)

    # Keep top 65 highest-signal policy items while preventing any single non-funding feed from crowding out other ministries
    funding_items = [x for x in raw_items if x.has_state_funding]
    src_non_fund_cnt: dict[str, int] = defaultdict(int)
    official_non_funding: list[PolicyItem] = []
    for x in raw_items:
        if x.has_state_funding or x.source not in OFFICIAL_AUTHORITATIVE_SOURCES:
            continue
        cap = 14 if x.source == "中国政府网" else 10
        if src_non_fund_cnt[x.source] < cap:
            src_non_fund_cnt[x.source] += 1
            official_non_funding.append(x)
    flash_non_funding = [x for x in raw_items if not x.has_state_funding and x.source not in OFFICIAL_AUTHORITATIVE_SOURCES][:12]
    items = (funding_items + official_non_funding + flash_non_funding)[:65]
    # Final output ordered chronologically: newest date first, older dates placed behind
    items.sort(key=_chronological_display_key)

    # Aggregate PolicySectorSignal (policy-to-sector resonance + funding summary)
    by_sector: dict[str, list[PolicyItem]] = defaultdict(list)
    for it in items:
        for sec in it.mapped_sectors:
            if sec == "宏观综合":
                continue
            by_sector[sec].append(it)

    signals: list[PolicySectorSignal] = []
    for sec, plist in by_sector.items():
        top_lvl = min((p.level for p in plist), key=lambda lv: LEVEL_ORDER.get(lv, 9))
        zt_codes, zt_names = _match_zt_stocks_for_sectors([sec], zt_stocks)
        f_items = [p for p in plist if p.has_state_funding]
        has_strong = any(p.funding_level == "💰强资金落地" for p in f_items)
        f_types = list(dict.fromkeys(ft for p in f_items for ft in p.funding_types))[:3]
        def _amt_key(s: str) -> float:
            m = _AMOUNT_RE.search(s)
            if not m:
                return 0.0
            v = float(m.group(1).replace(",", ""))
            u = m.group(2)
            return v * 10000.0 if "万亿" in u else (v * 7.2 if "美元" in u else v)

        f_amts = sorted(
            dict.fromkeys(am for p in f_items for am in p.funding_amounts),
            key=_amt_key,
            reverse=True,
        )[:3]
        # Prefer showing newest date first, then funding-backed official policy titles in sample_items
        ordered_p = sorted(
            plist,
            key=lambda p: (-_date_day_num(p.pub_date), funding_order.get(p.funding_level, 2), LEVEL_ORDER.get(p.level, 9)),
        )
        signals.append(
            PolicySectorSignal(
                sector=sec,
                policy_count=len(plist),
                top_level=top_lvl,
                sample_titles=[p.title for p in ordered_p[:3]],
                sample_items=[
                    {
                        "title": p.title,
                        "pub_date": p.pub_date,
                        "source": p.source,
                        "funding_level": p.funding_level,
                    }
                    for p in ordered_p[:3]
                ],
                matched_zt_codes=zt_codes[:10],
                matched_zt_names=zt_names[:10],
                funding_policy_count=len(f_items),
                has_strong_funding=has_strong,
                funding_types=f_types,
                funding_amounts=f_amts,
            )
        )

    signals.sort(
        key=lambda s: (
            0 if s.has_strong_funding else (1 if s.funding_policy_count > 0 else 2),
            0 if s.matched_zt_codes else 1,
            LEVEL_ORDER.get(s.top_level, 9),
            -len(s.matched_zt_codes),
            -s.policy_count,
        )
    )
    return items, signals
