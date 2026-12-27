"""Dragon-Tiger List (龙虎榜) seat classification, famous hot-money style atlas & chip analytics."""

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


# Structured famous A-share hot-money / quant / retail desk profiles
# style_type values:
#   "顶级格局游资" | "龙头接力游资" | "一日游警惕" | "量化通道" | "散户接盘警惕"
HOT_MONEY_PROFILES: dict[str, dict[str, str]] = {
    "章盟主": {
        "role": "知名游资",
        "style_type": "顶级格局游资",
        "style_short": "趋势大票·格局锁仓",
        "style_desc": "江浙老牌顶级大游资，体量数十亿级，偏爱大市值核心中军、趋势主升浪与高辨识度主线龙头，格局较大。",
        "next_day_tip": "常锁仓做波段或引导主升，主线核心股次日溢价与承接通常较好。",
        "seats_hint": "国泰海通上海江苏路 / 宁波彩虹北路 / 杭州延安路等",
    },
    "陈小群": {
        "role": "知名游资",
        "style_type": "顶级格局游资",
        "style_short": "总龙信仰·强接力",
        "style_desc": "新生代人气顶级游资，重仓聚焦全市场最高辨识度总龙头与主线核心，敢于高位接力、打造市场空间高度。",
        "next_day_tip": "市场号召力极强，次日高溢价概率高；但情绪退潮期也需防一致转分歧。",
        "seats_hint": "中国银河大连黄河路 / 大连金马路等",
    },
    "呼家楼": {
        "role": "知名游资",
        "style_type": "顶级格局游资",
        "style_short": "主线中军·大开大合",
        "style_desc": "北京顶级大资金席位，擅长大容量主线中军与趋势容量核心，单票动辄数亿级出手，偏爱波段锁仓与反包。",
        "next_day_tip": "多以波段趋势为主，次日不易砸盘核按钮，适合观察趋势承接。",
        "seats_hint": "中信建投北京广渠门内 / 广发北京呼家楼 / 中信北京呼家楼等",
    },
    "方新侠": {
        "role": "知名游资",
        "style_type": "顶级格局游资",
        "style_short": "人气核心·大气扫板",
        "style_desc": "西安顶级游资，操作风格大气稳健，偏爱大容量人气龙头、趋势核心与机构共振票，较少做一日游砸盘。",
        "next_day_tip": "主升阶段常与机构形成合力，次日溢价与换手承接偏正面。",
        "seats_hint": "兴业证券陕西分公司 / 西安朱雀大街等",
    },
    "六一中路": {
        "role": "知名游资",
        "style_type": "顶级格局游资",
        "style_short": "题材总龙·高格局锁仓",
        "style_desc": "新生代高人气格局游资，专注主线核心龙头与情绪周期节点，常在分歧日逆势承接并锁仓护盘，口碑极佳。",
        "next_day_tip": "市场跟风意愿强、溢价较高，常具备隔日继续上冲或锁仓做趋势特征。",
        "seats_hint": "招商证券福州六一中路 / 华泰天津东丽开发区二纬路等",
    },
    "深圳彩田路": {
        "role": "知名游资",
        "style_type": "顶级格局游资",
        "style_short": "主线锁仓·新晋顶流",
        "style_desc": "华泰证券深圳彩田路，2026年末爆火的新晋现象级大游资（对标六一中路），单票亿级扫货主线核心与高人气辨识度标的，常与华泰长沙湘江中路协同锁仓，较少次日核按钮。",
        "next_day_tip": "主线核心5000万~亿级主买时溢价与承接极强；小额冷门票需防同席位跟风（真假彩田路）。",
        "seats_hint": "华泰证券深圳彩田路（常与华泰长沙湘江中路协同作战）",
    },
    "湘江中路(彩田路系)": {
        "role": "知名游资",
        "style_type": "顶级格局游资",
        "style_short": "彩田路协同·主线助攻",
        "style_desc": "华泰证券长沙湘江中路，深圳彩田路核心强协同/关联席位，多次同日亿级合力扫货网安、量子、算力与科技主线核心，擅长顺势推升与波段做T。",
        "next_day_tip": "与深圳彩田路双席位同框时主线合力极强；单独介入次级票时注意部分标的次日也会快节奏兑现。",
        "seats_hint": "华泰证券长沙湘江中路（深圳彩田路关联协同席位）",
    },
    "小鳄鱼": {
        "role": "知名游资",
        "style_type": "顶级格局游资",
        "style_short": "趋势龙头·分歧低吸",
        "style_desc": "90后顶尖大游资，资金体量大，擅长趋势容量票、主线中军及龙头分歧低吸，对市场节奏把握极准。",
        "next_day_tip": "很少无脑核按钮，擅长波段滚动做 T，关注 5 日线附近承接。",
        "seats_hint": "南京证券南京大钟亭 / 中投南京太平南路 / 国泰海通南京金融城等",
    },
    "作手新一": {
        "role": "知名游资",
        "style_type": "龙头接力游资",
        "style_short": "纯正龙头·强势接力",
        "style_desc": "80后代表性一线游资，主打纯正短线连板龙头接力与弱转强，出手果断、胜率高，偏爱中小盘高辨识度连板。",
        "next_day_tip": "擅长做连板晋级，次日若符合预期常继续锁仓或加仓，走弱则果断止损。",
        "seats_hint": "国泰海通南京太平南路等",
    },
    "炒股养家": {
        "role": "知名游资",
        "style_type": "龙头接力游资",
        "style_short": "情绪周期·通道排板",
        "style_desc": "A股情绪周期心法创始人，擅长冰点试错与主升排一字/通道打板，注重盈亏比与大局观，兼顾低吸潜伏。",
        "next_day_tip": "买一出现时多具情绪风向标意义，但高开过多时次日也会兑现部分筹码。",
        "seats_hint": "华鑫证券上海宛平南路 / 上海武定路 / 上海红宝石路等",
    },
    "消闲派": {
        "role": "知名游资",
        "style_type": "龙头接力游资",
        "style_short": "主线扫板·快准狠",
        "style_desc": "活跃新生代强势游资，擅长主流热点首板/二板快速扫板与半路点火，资金体量大、反应极快。",
        "next_day_tip": "短线爆发力强，次日若不能继续走强往往兑现干脆，需看早盘承接。",
        "seats_hint": "国泰海通宜昌沿江大道 / 国泰海通宜昌珍珠路 / 北京广渠门内等",
    },
    "宁波桑田路": {
        "role": "知名游资",
        "style_type": "龙头接力游资",
        "style_short": "连板打板·分歧博弈",
        "style_desc": "宁波新生代高频连板游资，极擅高位连板接力、地天板与分歧回封博弈，风格凌厉激进。",
        "next_day_tip": "偏超短接力，次日若封板不牢或高开低走，兑现速度较快。",
        "seats_hint": "国盛证券宁波桑田路",
    },
    "开源西大街": {
        "role": "知名游资",
        "style_type": "龙头接力游资",
        "style_short": "主线共振·强势打板",
        "style_desc": "西北活跃一线游资席位，频繁现身主流科技/军工/周期核心涨停板，常与机构席位形成合力扫板。",
        "next_day_tip": "若同时有机构净买配合，次日延续性较好；单打独斗时注意次日冲高分歧。",
        "seats_hint": "开源证券西安西大街",
    },
    "孙哥/溧阳路": {
        "role": "知名游资",
        "style_type": "龙头接力游资",
        "style_short": "老牌豪强·连板引导",
        "style_desc": "上海老牌实力大游资集群，资金雄厚，擅长主线热点首板点火与强势二板三板引导。",
        "next_day_tip": "次日以换手接力为主，观察早盘是否出现持续买盘承接。",
        "seats_hint": "中信证券上海溧阳路 / 国泰海通上海静安区新闸路等",
    },
    "赵老哥": {
        "role": "知名游资",
        "style_type": "龙头接力游资",
        "style_short": "八年一万倍·龙头主升",
        "style_desc": "江浙传奇游资席位，擅长主流大题材龙头与次新/成长股加速段，注重板块效应与龙头溢价。",
        "next_day_tip": "多以主流热点为主，跟随板块强度决定去留。",
        "seats_hint": "中国银河绍兴证券营业部 / 浙商绍兴分公司等",
    },
    "杭州凤起路": {
        "role": "知名游资",
        "style_type": "龙头接力游资",
        "style_short": "杭帮游资·热点先锋",
        "style_desc": "杭州老牌活跃游资席位，对科技、AI、机器人与消费热点嗅觉敏锐，偏爱首板启动与二板加速。",
        "next_day_tip": "偏短线快进快出，次日冲高分歧时注意落袋节奏。",
        "seats_hint": "中信证券杭州凤起路 / 延安路等",
    },
    "荣超商务": {
        "role": "知名游资",
        "style_type": "顶级格局游资",
        "style_short": "深圳大资·趋势中军",
        "style_desc": "华泰深圳益田路荣超商务中心，历史传奇席位，现多为深圳大游资与私募机构共用，偏好趋势与大容量题材。",
        "next_day_tip": "大资金趋势逻辑偏多，次日波动相对理性。",
        "seats_hint": "华泰证券深圳益田路荣超商务中心",
    },
    "金田路": {
        "role": "知名游资",
        "style_type": "龙头接力游资",
        "style_short": "深圳游资·高位敢死",
        "style_desc": "深圳老牌强势游资席位，敢于在高位连板与妖股分歧点重仓承接。",
        "next_day_tip": "情绪博弈属性强，高弹性伴随高波动。",
        "seats_hint": "光大/申万宏源/东方证券深圳金田路",
    },
    "中关村": {
        "role": "知名游资",
        "style_type": "龙头接力游资",
        "style_short": "京城游资·科技题材",
        "style_desc": "北京活跃游资席位，偏爱计算机、信创、AI、国企改革等政策与科技题材打板。",
        "next_day_tip": "紧贴政策催化节奏，题材持续性决定次日溢价。",
        "seats_hint": "中国银河北京中关村大街",
    },
    "解放南路": {
        "role": "知名游资",
        "style_type": "龙头接力游资",
        "style_short": "宁波敢死队·老牌打板",
        "style_desc": "宁波涨停板敢死队发源地，擅长超短强势板、封板控盘与情绪博弈。",
        "next_day_tip": "短线节奏紧凑，次日讲究顺势兑现。",
        "seats_hint": "光大证券宁波解放南路",
    },
    "上塘路": {
        "role": "知名游资",
        "style_type": "一日游警惕",
        "style_short": "超短一日游·次日易核",
        "style_desc": "杭州极知名超短打板席位，善打低位首板与冷门题材，但以「次日竞价/早盘极速兑现」闻名市场。",
        "next_day_tip": "⚠️ 次日高开或平开易遭快速砸盘兑现，忌次日早盘盲目追高接盘！",
        "seats_hint": "财通证券杭州上塘路 / 杭州体育馆等",
    },
    "佛山系": {
        "role": "知名游资",
        "style_type": "一日游警惕",
        "style_short": "独食封板·隔日砸盘",
        "style_desc": "广佛实力大游资（佛山无影脚），喜欢大资金一家独大直线拉板/独食首板，次日普遍直接兑现出局。",
        "next_day_tip": "⚠️ 独食特征明显，次日缺乏接力合力易大幅低开或冲高回落。",
        "seats_hint": "光大佛山绿景路 / 湘财佛山祖庙路 / 光大佛山季华六路",
    },
    "成都系": {
        "role": "知名游资",
        "style_type": "一日游警惕",
        "style_short": "超跌首板·快进快出",
        "style_desc": "成都帮游资，偏爱超跌反弹首板、小盘冷门题材与日内套利，极少恋战连板格局。",
        "next_day_tip": "⚠️ 次日以高开兑现为主，缺乏主线共振时谨慎接力。",
        "seats_hint": "国泰海通成都北一环 / 华泰成都蜀金路 / 成都南一环",
    },
    "毛老板": {
        "role": "知名游资",
        "style_type": "顶级格局游资",
        "style_short": "重仓大票·硬核趋势",
        "style_desc": "顶级新生代大资金游资，单票敢押数亿元，主攻算力、AI、芯片等大容量核心趋势标的。",
        "next_day_tip": "趋势格局较大，常与机构/北向共振。",
        "seats_hint": "国泰海通北京国贸 / 中信北京总部等",
    },
    "苏南帮": {
        "role": "知名游资",
        "style_type": "一日游警惕",
        "style_short": "套利打板·隔日兑现",
        "style_desc": "苏南地区活跃短线资金，偏好次新、小盘题材与套利打板，操作周期偏短。",
        "next_day_tip": "⚠️ 隔日兑现意愿较强，需防早盘冲高砸盘。",
        "seats_hint": "华泰江阴福泰路 / 东方无锡梁清路 / 银河无锡梁溪路等",
    },
    "北京安贞门": {
        "role": "知名游资",
        "style_type": "一日游警惕",
        "style_short": "强势扫板·快进快出/防砸盘",
        "style_desc": "国泰海通（原国泰君安）北京安贞门，2026年极度活跃的京城猛席，单日动辄数亿元广撒网扫板主线与高人气股，进攻凶猛但兑现砸盘同样果断凌厉。",
        "next_day_tip": "⚠️ 快进快出特征突出，常在次日大举兑现砸盘，高位接力务必防其集中出货！",
        "seats_hint": "国泰海通证券北京安贞门（原国泰君安北京安贞门）",
    },
    "中山东路": {
        "role": "知名游资",
        "style_type": "顶级格局游资",
        "style_short": "核心辨识度·重仓突击",
        "style_desc": "上海新生代实力游资，擅长捕捉题材启动主升段与高辨识度大票，单笔体量较大。",
        "next_day_tip": "主升期锁仓意愿较好，注重板块整体强弱。",
        "seats_hint": "国泰海通上海中山东路 / 上海凯滨路等",
    },
    "国泰海通总部(量化)": {
        "role": "量化",
        "style_type": "量化通道",
        "style_short": "高频量化·双向做T",
        "style_desc": "合并后的超级券商总部席位，汇聚大量程序化量化与融券/做T资金，上榜频率极高。",
        "next_day_tip": "🤖 偏算法高抛低吸与日内波动套利，次日冲高易现程序化兑现。",
        "seats_hint": "国泰海通证券股份有限公司总部",
    },
    "华鑫量化系": {
        "role": "量化",
        "style_type": "量化通道",
        "style_short": "极速通道·量化打板",
        "style_desc": "华鑫极速交易通道席位集群，汇聚大量量化打板与 T0 策略资金，扫板速度快但持仓周期极短。",
        "next_day_tip": "🤖 次日早盘冲高兑现概率高，若无游资/机构接力易回落。",
        "seats_hint": "华鑫上海分公司 / 瑞平路 / 工体东路 / 莘庄 / 南京清凉门等",
    },
    "华泰总部(量化)": {
        "role": "量化",
        "style_type": "量化通道",
        "style_short": "算法量化·趋势轮动",
        "style_desc": "华泰证券总部席位，以机构量化、指增与程序化动量策略为主，常在异动股中双向进出。",
        "next_day_tip": "🤖 严格按量化因子调仓，涨多易卖、跌多易吸。",
        "seats_hint": "华泰证券股份有限公司总部",
    },
    "中金上海(量化)": {
        "role": "量化",
        "style_type": "量化通道",
        "style_short": "量化大军·高频博弈",
        "style_desc": "中金上海分公司，头部量化私募核心席位，覆盖中小盘题材与权重股高频轮动。",
        "next_day_tip": "🤖 持仓偏短线因子轮动，避免追高接量化兑现盘。",
        "seats_hint": "中国国际金融上海分公司 / 中金财富上海分公司",
    },
    "开源量化": {
        "role": "量化",
        "style_type": "量化通道",
        "style_short": "量化打板·快速轮动",
        "style_desc": "开源证券西安太华路，知名量化打板席位，常在放量启动首板/二板高频现身。",
        "next_day_tip": "🤖 次日冲高兑现明显，需结合板块强度判断持续性。",
        "seats_hint": "开源证券西安太华路",
    },
    "外资量化": {
        "role": "量化",
        "style_type": "量化通道",
        "style_short": "外资高频·日内套利",
        "style_desc": "瑞银花园石桥路、高盛世纪大道、摩根银城中路等外资券商量化/QFII高频席位，擅长动量追击与次日兑现。",
        "next_day_tip": "🤖 常做1~2日超短量化套利，单靠外资量化主买时警惕次日获利了结。",
        "seats_hint": "瑞银花园石桥路 / 高盛世纪大道 / 摩根银城中路",
    },
    "中信上海(大资/量化)": {
        "role": "量化",
        "style_type": "量化通道",
        "style_short": "大资金/量化混合",
        "style_desc": "中信证券上海分公司，涵盖头部量化私募与大游资分仓，单日成交体量庞大。",
        "next_day_tip": "🤖 需结合当日买卖是否双向做T判断是真建仓还是量化套利。",
        "seats_hint": "中信证券上海分公司",
    },
    "平安/国信量化": {
        "role": "量化",
        "style_type": "量化通道",
        "style_short": "互联网高频/量化",
        "style_desc": "平安浙江分、国信浙江互联网分等高频通道席位，兼具活跃大户与程序化策略资金。",
        "next_day_tip": "🤖 筹码换手较快，关注次日量能承接。",
        "seats_hint": "平安证券浙江分公司 / 国信浙江互联网分公司",
    },
    "拉萨天团": {
        "role": "拉萨散户",
        "style_type": "散户接盘警惕",
        "style_short": "东财西藏·散户大本营",
        "style_desc": "东方财富拉萨团结路/东环路/山南/昌都等西藏席位，代表全市场散户集中接盘力量。",
        "next_day_tip": "⚠️ 买五中拉萨系占比 ≥30% 说明筹码大幅派发给散户，次日接力胜率显著下降！",
        "seats_hint": "东方财富拉萨东环路/团结路/金融城/山南/昌都",
    },
}

# Seat keyword -> profile key in HOT_MONEY_PROFILES (ordered most specific first)
FAMOUS_SEATS: list[tuple[str, str]] = [
    ("上海长宁区江苏路", "章盟主"),
    ("江苏路证券营业部", "章盟主"),
    ("宁波彩虹北路", "章盟主"),
    ("南京太平南路", "作手新一"),
    ("大连黄河路", "陈小群"),
    ("大连金马路", "陈小群"),
    ("宁波桑田路", "宁波桑田路"),
    ("北京呼家楼", "呼家楼"),
    ("北京广渠门内", "呼家楼"),
    ("西安朱雀大街", "方新侠"),
    ("兴业证券股份有限公司陕西分公司", "方新侠"),
    ("西安西大街", "开源西大街"),
    ("福州六一中路", "六一中路"),
    ("天津东丽开发区二纬路", "六一中路"),
    ("华泰证券股份有限公司深圳彩田路", "深圳彩田路"),
    ("华泰证券深圳彩田路", "深圳彩田路"),
    ("华泰证券股份有限公司长沙湘江中路", "湘江中路(彩田路系)"),
    ("华泰证券长沙湘江中路", "湘江中路(彩田路系)"),
    ("国泰海通证券股份有限公司北京安贞门", "北京安贞门"),
    ("国泰海通证券北京安贞门", "北京安贞门"),
    ("国泰君安证券股份有限公司北京安贞门", "北京安贞门"),
    ("国泰君安证券北京安贞门", "北京安贞门"),
    ("南京金融城", "小鳄鱼"),
    ("南京大钟亭", "小鳄鱼"),
    ("上海溧阳路", "孙哥/溧阳路"),
    ("上海静安区新闸路", "孙哥/溧阳路"),
    ("上海中山东路", "中山东路"),
    ("上海凯滨路", "中山东路"),
    ("杭州上塘路", "上塘路"),
    ("杭州体育馆", "上塘路"),
    ("益田路荣超", "荣超商务"),
    ("深圳金田路", "金田路"),
    ("北京中关村大街", "中关村"),
    ("宜昌沿江大道", "消闲派"),
    ("宜昌珍珠路", "消闲派"),
    ("上海武定路", "炒股养家"),
    ("上海宛平南路", "炒股养家"),
    ("上海红宝石路", "炒股养家"),
    ("绍兴证券营业部", "赵老哥"),
    ("杭州凤起路", "杭州凤起路"),
    ("佛山绿景路", "佛山系"),
    ("佛山祖庙路", "佛山系"),
    ("佛山季华六路", "佛山系"),
    ("成都北一环", "成都系"),
    ("成都南一环", "成都系"),
    ("成都蜀金路", "成都系"),
    ("北京国贸", "毛老板"),
    ("宁波解放南路", "解放南路"),
    ("江阴福泰路", "苏南帮"),
    ("无锡梁清路", "苏南帮"),
    ("无锡梁溪路", "苏南帮"),
    ("国泰海通证券股份有限公司总部", "国泰海通总部(量化)"),
    ("华鑫证券有限责任公司上海分公司", "华鑫量化系"),
    ("华鑫证券上海分公司", "华鑫量化系"),
    ("华鑫证券有限责任公司上海徐汇区瑞平路", "华鑫量化系"),
    ("华鑫证券有限责任公司北京工体东路", "华鑫量化系"),
    ("华鑫证券有限责任公司南京清凉门", "华鑫量化系"),
    ("华鑫证券有限责任公司上海莘庄", "华鑫量化系"),
    ("华鑫证券有限责任公司上海金山", "华鑫量化系"),
    ("华鑫证券有限责任公司泉州杏秀路", "华鑫量化系"),
    ("华泰证券股份有限公司总部", "华泰总部(量化)"),
    ("中国国际金融股份有限公司上海分公司", "中金上海(量化)"),
    ("中金财富证券有限公司上海分公司", "中金上海(量化)"),
    ("开源证券股份有限公司西安太华路", "开源量化"),
    ("瑞银证券有限责任公司上海花园石桥路", "外资量化"),
    ("高盛(中国)证券有限责任公司上海浦东新区世纪大道", "外资量化"),
    ("摩根大通证券(中国)有限公司上海银城中路", "外资量化"),
    ("中信证券股份有限公司上海分公司", "中信上海(大资/量化)"),
    ("平安证券股份有限公司浙江分公司", "平安/国信量化"),
    ("国信证券股份有限公司浙江互联网分公司", "平安/国信量化"),
]


def get_hot_money_catalog() -> list[dict[str, str]]:
    """Return full curated atlas of famous A-share hot-money & quant styles for reference UI."""
    order = {"顶级格局游资": 0, "龙头接力游资": 1, "一日游警惕": 2, "量化通道": 3, "散户接盘警惕": 4}
    out = [{"tag": k, **v} for k, v in HOT_MONEY_PROFILES.items()]
    out.sort(key=lambda x: order.get(x["style_type"], 9))
    return out


def classify_seat_detail(seat_name: str) -> tuple[str, str, str, str, str]:
    """Return (role, tag, style_type, style_short, style_desc) for a trading seat."""
    name = str(seat_name or "").strip()
    if not name:
        return "普通席位", "", "", "", ""
    if "机构专用" in name:
        return "机构", "机构专用", "机构资金", "公募/社保/险资", "机构专用席位，代表公募、险资、社保或QFII等中长线配置/趋势逻辑资金。"
    if "沪股通专用" in name:
        return "北向", "沪股通", "北向资金", "外资北向通道", "沪股通专用席位，反映外资与跨境通道资金流向。"
    if "深股通专用" in name:
        return "北向", "深股通", "北向资金", "外资北向通道", "深股通专用席位，反映外资与跨境通道资金流向。"
    if "东方财富证券" in name and any(k in name for k in ("拉萨", "山南", "昌都", "林芝", "日喀则")):
        p = HOT_MONEY_PROFILES["拉萨天团"]
        return p["role"], "拉萨天团", p["style_type"], p["style_short"], p["style_desc"]

    for keyword, profile_key in FAMOUS_SEATS:
        if keyword in name:
            p = HOT_MONEY_PROFILES[profile_key]
            return p["role"], profile_key, p["style_type"], p["style_short"], p["style_desc"]

    return "普通席位", "", "", "", ""


def classify_seat(seat_name: str) -> tuple[str, str]:
    """Backward-compatible (role, tag) classifier."""
    role, tag, _, _, _ = classify_seat_detail(seat_name)
    return role, tag


def _fmt_amt(val: float) -> str:
    if abs(val) >= 1e8:
        return f"{val / 1e8:.2f}亿"
    if abs(val) >= 1e4:
        return f"{val / 1e4:.0f}万"
    return f"{val:.0f}元"


def extract_stock_hot_money_profiles(
    buy_seats: list[LHBSeat],
    sell_seats: list[LHBSeat],
) -> list[dict[str, Any]]:
    """Aggregate famous hot-money & quant desks appearing on one stock's buy/sell list."""
    by_tag: dict[str, dict[str, Any]] = {}
    for side, seats in (("买", buy_seats), ("卖", sell_seats)):
        for s in seats:
            if s.role not in ("知名游资", "量化") or not s.tag:
                continue
            prof = HOT_MONEY_PROFILES.get(s.tag) or {}
            entry = by_tag.get(s.tag)
            if entry is None:
                entry = {
                    "tag": s.tag,
                    "role": s.role,
                    "style_type": prof.get("style_type", s.style_type),
                    "style_short": prof.get("style_short", s.style_short),
                    "style_desc": prof.get("style_desc", s.style_desc),
                    "next_day_tip": prof.get("next_day_tip", ""),
                    "sides": set(),
                    "buy_amount": 0.0,
                    "sell_amount": 0.0,
                    "net_amount": 0.0,
                }
                by_tag[s.tag] = entry
            entry["sides"].add(side)
            entry["buy_amount"] += s.buy_amount
            entry["sell_amount"] += s.sell_amount
            entry["net_amount"] += s.net_amount

    order = {"顶级格局游资": 0, "龙头接力游资": 1, "一日游警惕": 2, "量化通道": 3}
    res: list[dict[str, Any]] = []
    for e in by_tag.values():
        sides = e.pop("sides")
        e["side"] = "做T" if len(sides) == 2 else next(iter(sides))
        e["buy_amount"] = round(e["buy_amount"], 2)
        e["sell_amount"] = round(e["sell_amount"], 2)
        e["net_amount"] = round(e["net_amount"], 2)
        res.append(e)
    res.sort(key=lambda x: (0 if x["side"] == "买" else (1 if x["side"] == "做T" else 2), order.get(x["style_type"], 9), -abs(x["net_amount"])))
    return res


def build_today_hot_money_radar(lhb_stocks: list[LHBStock]) -> list[dict[str, Any]]:
    """Aggregate today's active famous hot-money & quant desks across all LHB stocks."""
    desk_map: dict[str, dict[str, Any]] = {}
    for st in lhb_stocks:
        for hp in st.hot_money_profiles:
            tag = hp["tag"]
            if tag not in desk_map:
                desk_map[tag] = {
                    "tag": tag,
                    "role": hp["role"],
                    "style_type": hp["style_type"],
                    "style_short": hp["style_short"],
                    "style_desc": hp["style_desc"],
                    "next_day_tip": hp["next_day_tip"],
                    "total_buy": 0.0,
                    "total_sell": 0.0,
                    "total_net": 0.0,
                    "stocks": [],
                }
            d = desk_map[tag]
            d["total_buy"] += hp["buy_amount"]
            d["total_sell"] += hp["sell_amount"]
            d["total_net"] += hp["net_amount"]
            d["stocks"].append(
                {
                    "code": st.code,
                    "name": st.name,
                    "industry": st.industry,
                    "primary_theme": st.primary_theme,
                    "pct_chg": st.pct_chg,
                    "is_zt_today": st.is_zt_today,
                    "side": hp["side"],
                    "net_amount": hp["net_amount"],
                    "buy_amount": hp["buy_amount"],
                }
            )

    order = {"顶级格局游资": 0, "龙头接力游资": 1, "一日游警惕": 2, "量化通道": 3}
    items = list(desk_map.values())
    for d in items:
        d["total_buy"] = round(d["total_buy"], 2)
        d["total_sell"] = round(d["total_sell"], 2)
        d["total_net"] = round(d["total_net"], 2)
        d["stocks"].sort(key=lambda x: (-abs(x["net_amount"]), -x["pct_chg"]))
    items.sort(key=lambda x: (order.get(x["style_type"], 9), -x["total_buy"]))
    return items


def analyze_lhb_chip_structure(
    buy_seats: list[LHBSeat],
    sell_seats: list[LHBSeat],
    net_amount: float,
) -> tuple[float, float, float, list[str], str, str]:
    """Analyze institutional/northbound/retail/hot-money flows from top-5 seats.

    Returns: (inst_net, north_net, lasa_buy_ratio_pct, tags, verdict, summary)
    """
    inst_buy = sum(s.buy_amount for s in buy_seats if s.role == "机构")
    inst_sell_in_buy = sum(s.sell_amount for s in buy_seats if s.role == "机构")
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
    has_oneday_buy = any(s.style_type == "一日游警惕" for s in buy_seats)
    has_top_hot_buy = any(s.style_type == "顶级格局游资" for s in buy_seats)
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
    elif has_top_hot_buy and hot_buy >= 2.0e7:
        verdict = "顶级格局游资主封"
    elif has_oneday_buy and hot_buy >= 1.5e7 and inst_net <= 0:
        verdict = "一日游席位主买(防砸)"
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

    # Build concise summary with famous hot-money style tags
    bits: list[str] = [f"龙虎榜净买{_fmt_amt(net_amount)}"]
    if abs(inst_net) >= 1e6:
        bits.append(f"机构{'净买' if inst_net >= 0 else '净卖'}{_fmt_amt(abs(inst_net))}")
    if abs(north_net) >= 5e6:
        bits.append(f"北向{'净买' if north_net >= 0 else '净卖'}{_fmt_amt(abs(north_net))}")
    hot_items: list[str] = []
    seen_h: set[str] = set()
    for s in buy_seats:
        if s.role in ("知名游资", "量化") and s.tag and s.tag not in seen_h:
            seen_h.add(s.tag)
            hot_items.append(f"{s.tag}({s.style_short})" if s.style_short else s.tag)
    if hot_items:
        bits.append("买榜：" + "、".join(hot_items[:3]))
    if lasa_ratio >= 20.0:
        bits.append(f"拉萨系占买五{lasa_ratio:.0f}%")

    return round(inst_net, 2), round(north_net, 2), lasa_ratio, tags, verdict, "；".join(bits)


def parse_lhb_seats(raw_rows: list[dict[str, Any]], primary_type: str | None = None) -> list[LHBSeat]:
    """Parse Eastmoney top-5 buy or sell seat rows, tagging famous hot-money styles."""
    if not raw_rows:
        return []

    target_type = primary_type
    if not target_type:
        types = [str(r.get("类型", "")).strip() for r in raw_rows if r.get("类型")]
        single_day = [t for t in types if "连续三个交易日" not in t]
        target_type = single_day[0] if single_day else (types[0] if types else "")

    filtered = [r for r in raw_rows if not target_type or str(r.get("类型", "")).strip() == target_type]
    seats: list[LHBSeat] = []
    for r in filtered[:5]:
        name = str(r.get("交易营业部名称", "")).strip()
        role, tag, style_type, style_short, style_desc = classify_seat_detail(name)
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
                style_type=style_type,
                style_short=style_short,
                style_desc=style_desc,
            )
        )
    return seats
