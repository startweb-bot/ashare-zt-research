"""Huatai Securities & Zhangle CaiFuTong (华泰证券 / 涨乐财富通) intelligence engine.

Integrates four high-value Huatai / Zhangle research & technical dimensions using public,
cloud-safe, zero-key endpoints and authentic daily K-line algorithms:
  1. 神奇九转 (TD Sequential 红1~9 / 绿1~9) & CYQ 筹码峰分布 (获利盘比例 / 平均成本 / 90%集中度 / 单峰密集突破)
  2. 主力资金四档拆分 (超大单 / 大单 / 中单 / 小单散户 净流入、净占比与机构散户博弈定性)
  3. 华泰证券研究所研报观点、月度金股提及与华泰实地机构调研标的追踪
  4. 华泰看多板块 × 全市场行业/概念板块主力资金流共振矩阵 + 华泰系龙虎榜营业部当日作战追踪
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

import requests

from .capital_inflow import is_bluechip_stock
from .ma_align import classify_four_tier_order_flow, evaluate_td9_and_chip_peak

if TYPE_CHECKING:
    from .fetcher import AShareFetcher


# Standardized sector mapping for Huatai Securities research views -> A-share industries & concepts
HUATAI_SECTOR_KEYWORDS: list[tuple[str, list[str], list[str]]] = [
    (
        "AI算力与存储芯片(HBM)",
        ["算力", "HBM", "高宽带内存", "存储芯片", "AI芯片", "光模块", "服务器", "智算中心", "AIDC", "CPO", "液冷"],
        ["半导体", "通信设备", "计算机设备", "算力租赁", "存储芯片", "CPO概念", "东数西算"],
    ),
    (
        "半导体与先进封装",
        ["半导体", "晶圆", "先进封装", "光刻", "芯片设计", "功率器件", "国产替代", "集成电路"],
        ["半导体", "电子", "电子信息", "芯片概念", "先进封装"],
    ),
    (
        "人形机器人与高端装备",
        ["机器人", "人形机器人", "具身智能", "减速器", "丝杠", "工业母机", "机床", "自动化设备", "机械"],
        ["通用设备", "专用设备", "自动化设备", "机械行业", "人形机器人", "减速器", "机器人概念"],
    ),
    (
        "智能驾驶与汽车出海",
        ["乘用车", "汽车出口", "智能驾驶", "自动驾驶", "智驾", "新能源汽车", "汽车零部件", "车路云"],
        ["汽车整车", "汽车零部件", "汽车", "汽车制造", "无人驾驶", "汽车电子"],
    ),
    (
        "信创、网安与数据要素",
        ["信创", "网络安全", "数据要素", "国产软件", "操作系统", "鸿蒙", "量子", "数字经济"],
        ["软件开发", "IT服务", "网络安全", "数据要素", "信创"],
    ),
    (
        "AI应用与传媒游戏",
        ["AI应用", "大模型", "智能体", "Agent", "游戏", "传媒", "影视", "跨年档", "短剧"],
        ["文化传媒", "游戏", "互联网服务", "AIGC概念", "AI应用"],
    ),
    (
        "商业航天与国防军工",
        ["商业航天", "卫星", "军工", "导弹", "航空发动机", "低轨卫星", "航天"],
        ["航天航空", "国防军工", "军民融合", "军工航天", "商业航天", "卫星导航"],
    ),
    (
        "低空经济与eVTOL",
        ["低空经济", "飞行汽车", "eVTOL", "无人机", "通用航空"],
        ["低空经济", "飞行汽车(eVTOL)", "航天航空"],
    ),
    (
        "电力设备、锂电与新能源",
        ["锂电", "固态电池", "储能", "光伏", "风电", "电网", "特高压", "电力设备", "核电"],
        ["电池", "电网设备", "光伏设备", "风电设备", "电力", "锂电池", "固态电池"],
    ),
    (
        "大消费、零售与食品饮料",
        ["消费", "零售", "超市", "饮料", "无糖茶", "白酒", "家电", "促消费", "以旧换新", "免税", "商贸"],
        ["商业百货", "食品饮料", "家电行业", "旅游酒店", "零售"],
    ),
    (
        "医药生物与创新药",
        ["创新药", "医药", "生物药", "单抗", "集采", "医疗器械", "CXO", "中药"],
        ["化学制药", "生物制品", "医疗器械", "中药", "医药生物"],
    ),
    (
        "非银金融、券商与并购做市",
        ["券商", "做市", "非银", "保险", "资本市场", "并购重组", "投行"],
        ["证券", "保险", "非银金融", "多元金融"],
    ),
    (
        "有色金属、黄金与稀土资源",
        ["黄金", "铜", "铝", "稀土", "小金属", "有色", "贵金属", "钨", "锑"],
        ["有色金属", "贵金属", "小金属", "能源金属", "稀土永磁"],
    ),
    (
        "高股息红利与央国企价值",
        ["红利", "高股息", "央企", "国企改革", "银行", "煤炭", "市值管理"],
        ["银行", "煤炭", "公用事业", "石油石化", "交通运输", "国企改革"],
    ),
    (
        "房地产企稳与基建化债",
        ["地产", "房地产", "城中村", "基建", "化债", "建材", "物业"],
        ["房地产", "房地产开发", "建筑装饰", "工程建设", "水泥建材"],
    ),
]


_SHORT_HUATAI_TOPIC: dict[str, str] = {
    "AI算力与存储芯片(HBM)": "AI算力/HBM",
    "半导体与先进封装": "半导体/封测",
    "人形机器人与高端装备": "机器人/装备",
    "智能驾驶与汽车出海": "智驾/汽车出海",
    "信创、网安与数据要素": "信创/网安",
    "AI应用与传媒游戏": "AI应用/传媒",
    "商业航天与国防军工": "商业航天/军工",
    "低空经济与eVTOL": "低空经济",
    "电力设备、锂电与新能源": "电网/锂电",
    "大消费、零售与食品饮料": "大消费/零售",
    "医药生物与创新药": "医药/创新药",
    "非银金融、券商与并购做市": "券商/非银",
    "有色金属、黄金与稀土资源": "有色/稀土",
    "高股息红利与央国企价值": "红利/央国企",
    "房地产企稳与基建化债": "地产/化债",
}


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        if v is None or v == "":
            return default
        return float(v)
    except Exception:
        return default


def _code_to_market_lower(code: str) -> str:
    c = str(code).zfill(6)
    if c.startswith(("6", "9")):
        return "bj" if c.startswith("92") else "sh"
    if c.startswith(("4", "8")):
        return "bj"
    return "sz"


def _strip_html(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", str(s or ""))).strip()


def _map_text_to_sectors(text: str) -> list[tuple[str, list[str]]]:
    hits: list[tuple[str, list[str]]] = []
    for label, kws, board_aliases in HUATAI_SECTOR_KEYWORDS:
        if any(k in text for k in kws):
            hits.append((label, board_aliases))
    return hits


def _fetch_em_search_articles(
    sess: requests.Session,
    keyword: str,
    scope: str = "default",
    page_size: int = 25,
) -> list[dict[str, Any]]:
    payload = {
        "uid": "",
        "keyword": keyword,
        "type": ["cmsArticleWebOld"],
        "client": "web",
        "clientType": "web",
        "clientVersion": "curr",
        "param": {
            "cmsArticleWebOld": {
                "searchScope": scope,
                "sort": "time",
                "pageIndex": 1,
                "pageSize": page_size,
                "preTag": "",
                "postTag": "",
            }
        },
    }
    url = "https://search-api-web.eastmoney.com/search/jsonp?cb=j&param=" + urllib.parse.quote(
        json.dumps(payload, ensure_ascii=False)
    )
    try:
        r = sess.get(url, timeout=8)
        if r.status_code != 200 or not r.text:
            return []
        txt = r.text.strip()
        if txt.startswith("j(") and txt.endswith(")"):
            txt = txt[2:-1]
        d = json.loads(txt)
        return ((d.get("result") or {}).get("cmsArticleWebOld")) or []
    except Exception:
        return []


def _fetch_huatai_research_and_surveys(
    sess: requests.Session,
    date_dash: str,
    stock_name_to_code: dict[str, str],
) -> dict[str, Any]:
    """Fetch date-bounded Huatai Securities research views, surveyed stocks & gold-stock mentions."""
    try:
        dt_end = datetime.strptime(date_dash, "%Y-%m-%d")
    except Exception:
        dt_end = datetime.utcnow()
    min_date = (dt_end - timedelta(days=40)).strftime("%Y-%m-%d")

    queries = [
        ("华泰证券", "title", 28),
        ("华泰证券", "default", 35),
        ("华泰证券 金股", "default", 20),
        ("券商金股", "title", 15),
    ]
    raw_articles: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(_fetch_em_search_articles, sess, kw, sc, ps) for kw, sc, ps in queries]
        for f in futs:
            raw_articles.extend(f.result() or [])

    seen_keys: set[str] = set()
    research_views: list[dict[str, Any]] = []
    focus_stocks_map: dict[str, dict[str, Any]] = {}
    sector_counter: Counter[str] = Counter()
    sector_aliases_map: dict[str, set[str]] = {}
    sector_samples: dict[str, list[dict[str, str]]] = {}

    # Prepare unambiguous stock names (>=3 chars or 2-char non-generic names) excluding 华泰证券 itself
    ambiguous_names = {"华泰证券", "中国银行", "建设银行", "工商银行", "农业银行", "交通银行", "中信证券", "国泰海通"}
    valid_names = [
        (nm, cd)
        for nm, cd in stock_name_to_code.items()
        if len(nm) >= 3 and nm not in ambiguous_names and "ST" not in nm.upper()
    ]

    for art in raw_articles:
        pub_dt = str(art.get("date") or "")[:10]
        if not pub_dt or pub_dt > date_dash or pub_dt < min_date:
            continue
        title = _strip_html(art.get("title") or "")
        content = _strip_html(art.get("content") or "")
        art_url = str(art.get("url") or "").strip()
        dedup_k = str(art.get("code") or title)
        if not title or dedup_k in seen_keys:
            continue
        seen_keys.add(dedup_k)

        combined = f"{title} {content}"
        has_huatai = "华泰证券" in combined or "华泰研究" in combined or "华泰策略" in combined or "华泰固收" in combined
        is_gold_article = ("金股" in title) and ("券商" in title or "华泰" in combined)

        # Skip unrelated Huatai H-share shareholding disclosures or ETF suspension notices
        if any(skip_k in title for skip_k in ("停牌", "H股好仓", "好仓比例", "淡仓比例", "华泰柏瑞", "质押", "解押")):
            continue

        # 1. Check institutional survey fast-report: 【调研快报】XXX接待华泰证券...
        m_surv = re.search(r"【调研快报】([A-Za-z0-9\u4e00-\u9fa5]{2,8})接待.*?(华泰证券)", combined)
        if m_surv:
            st_nm = m_surv.group(1).strip()
            st_cd = stock_name_to_code.get(st_nm, "")
            if st_cd and st_cd != "601688":
                focus_stocks_map[st_cd] = {
                    "code": st_cd,
                    "name": st_nm,
                    "tag": "📑华泰实地调研",
                    "date": pub_dt,
                    "note": title,
                    "url": art_url,
                }
            continue

        if not has_huatai and not is_gold_article:
            continue

        # Extract Huatai-specific sentence if embedded in a broader article
        ht_snippet = content
        for sent in re.split(r"[。；！\n]", content):
            if "华泰" in sent and len(sent.strip()) >= 14:
                ht_snippet = sent.strip() + "。"
                break

        # Require genuine research / strategy / sector / gold-stock content
        is_research_tone = any(
            kw in combined
            for kw in ("华泰证券：", "研报", "分析师", "看多", "看好", "认为", "预计", "策略", "金股", "买入", "增持", "推荐", "景气", "行情", "配置")
        )
        if not is_research_tone:
            continue

        mapped = _map_text_to_sectors(f"{title} {ht_snippet}")
        mapped_labels = [m[0] for m in mapped[:3]]
        for lbl, aliases in mapped[:3]:
            sector_counter[lbl] += 2 if "华泰证券" in title else 1
            sector_aliases_map.setdefault(lbl, set()).update(aliases)
            if len(sector_samples.setdefault(lbl, [])) < 3:
                sector_samples[lbl].append({"date": pub_dt, "title": title, "snippet": ht_snippet[:110], "url": art_url})

        cat = "月度金股" if "金股" in title else ("宏观策略" if any(k in title for k in ("策略", "行情", "FOMC", "配置", "A股")) else "行业研报")
        research_views.append(
            {
                "date": pub_dt,
                "category": cat,
                "title": title,
                "summary": ht_snippet[:140],
                "sectors": mapped_labels,
                "url": art_url,
            }
        )

        # Extract mentioned A-share stocks inside gold-stock or Huatai research items
        for nm, cd in valid_names:
            if nm in title or (is_gold_article and nm in content) or ("华泰" in ht_snippet and nm in ht_snippet):
                if cd not in focus_stocks_map:
                    tag_lbl = "🌟券商/华泰金股" if ("金股" in combined) else "📑华泰研报覆盖"
                    focus_stocks_map[cd] = {
                        "code": cd,
                        "name": nm,
                        "tag": tag_lbl,
                        "date": pub_dt,
                        "note": f"[{pub_dt}] {title}",
                        "url": art_url,
                    }

    research_views.sort(key=lambda x: (0 if "华泰" in x["title"] else 1, x["date"]), reverse=False)
    # Keep newest & prioritize explicit Huatai-titled views
    research_views.sort(key=lambda x: (x["date"], 1 if "华泰" in x["title"] else 0), reverse=True)

    bullish_sectors: list[dict[str, Any]] = []
    for lbl, weight in sector_counter.most_common(10):
        bullish_sectors.append(
            {
                "sector": lbl,
                "mention_weight": weight,
                "aliases": sorted(sector_aliases_map.get(lbl, set())),
                "samples": sector_samples.get(lbl, []),
            }
        )

    return {
        "research_views": research_views[:16],
        "bullish_sectors": bullish_sectors,
        "focus_stocks": list(focus_stocks_map.values())[:24],
        "focus_by_code": focus_stocks_map,
    }


def _fetch_sina_sector_flows(sess: requests.Session) -> list[dict[str, Any]]:
    """Fetch Sina / TDX-style industry & concept sector capital flows (主力净流入 & 领涨股)."""
    out: list[dict[str, Any]] = []
    url = "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_bkzj_bk"
    for fenlei, kind in (("0", "行业板块"), ("1", "概念板块")):
        try:
            r = sess.get(
                url,
                params={"page": "1", "num": "60", "sort": "netamount", "asc": "0", "fenlei": fenlei},
                timeout=8,
            )
            r.encoding = "gbk"
            arr = r.json()
            if not isinstance(arr, list):
                continue
            for it in arr:
                nm = str(it.get("name") or "").strip()
                if not nm:
                    continue
                net_amt = _safe_float(it.get("netamount"))
                in_amt = _safe_float(it.get("inamount"))
                out_amt = _safe_float(it.get("outamount"))
                ratio_pct = round(_safe_float(it.get("ratioamount")) * 100.0, 2)
                avg_pct = round(_safe_float(it.get("avg_changeratio")) * 100.0, 2)
                ts_sym = str(it.get("ts_symbol") or "").strip().lower()
                ts_code = re.sub(r"^[a-z]+", "", ts_sym).zfill(6) if ts_sym else ""
                out.append(
                    {
                        "name": nm,
                        "kind": kind,
                        "pct_chg": avg_pct,
                        "net_yi": round(net_amt / 1e8, 2),
                        "in_yi": round(in_amt / 1e8, 2),
                        "out_yi": round(out_amt / 1e8, 2),
                        "net_ratio_pct": ratio_pct,
                        "leader_code": ts_code,
                        "leader_name": str(it.get("ts_name") or "").strip(),
                        "leader_pct_chg": round(_safe_float(it.get("ts_changeratio")) * 100.0, 2),
                    }
                )
        except Exception:
            continue
    return out


def _batch_fetch_td9_cyq(
    fetcher: AShareFetcher,
    targets: list[tuple[str, float]],
    date_yyyymmdd: str,
) -> dict[str, dict[str, Any]]:
    """Concurrently compute TD9 + CYQ chip peak for (code, turnover_rate) pairs with per-day disk cache."""
    date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
    cache_dir = fetcher._day_cache_dir(date_yyyymmdd) / "td9_cyq"
    cache_dir.mkdir(parents=True, exist_ok=True)

    results: dict[str, dict[str, Any]] = {}
    todo: list[tuple[str, float]] = []
    for code, tr in targets:
        cp = cache_dir / f"{code}.json"
        cached = fetcher._read_json_cache(cp)
        if isinstance(cached, dict) and "winner_pct" in cached:
            results[code] = cached
        else:
            todo.append((code, tr))

    if not todo:
        return results

    sess = requests.Session()
    sess.headers.update({"User-Agent": "Mozilla/5.0"})
    adapter = requests.adapters.HTTPAdapter(pool_connections=10, pool_maxsize=10)
    sess.mount("https://", adapter)
    k_url = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"

    def _work(item: tuple[str, float]) -> tuple[str, dict[str, Any]]:
        c, tr = item
        sym = f"{_code_to_market_lower(c)}{c}"
        for attempt in range(2):
            try:
                time.sleep(0.02)
                r = sess.get(k_url, params={"param": f"{sym},day,,,110,qfq"}, timeout=8)
                if r.status_code == 200 and r.content:
                    d_obj = (r.json().get("data") or {}).get(sym) or {}
                    raw = d_obj.get("qfqday") or d_obj.get("day") or []
                    rows = [row for row in raw if len(row) >= 6 and str(row[0])[:10] <= date_dash]
                    if len(rows) >= 6:
                        res = evaluate_td9_and_chip_peak(rows, today_turnover_rate=tr)
                        fetcher._write_json_cache(cache_dir / f"{c}.json", res)
                        return c, res
            except Exception:
                if attempt == 0:
                    time.sleep(0.25)
        return c, {}

    with ThreadPoolExecutor(max_workers=6) as pool:
        for c, res in pool.map(_work, todo):
            if res:
                results[c] = res
    sess.close()
    return results


def build_huatai_zhangle_radar(
    fetcher: AShareFetcher,
    date_yyyymmdd: str,
    zt_stocks: list[Any],
    market_ma_stocks: list[Any],
    capital_inflow_radar: dict[str, Any] | None,
    counter_trend_resisters: dict[str, Any] | None,
    lhb_stocks: list[Any],
    ths_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Enrich all candidate pools with Zhangle TD9/CYQ/4-tier order splits & build Huatai research/sector radar."""
    date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
    sess = requests.Session()
    sess.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
            ),
            "Referer": "https://finance.sina.com.cn/",
        }
    )

    # Build comprehensive stock name -> code dictionary
    name_to_code: dict[str, str] = {}
    for st_rec in fetcher.fetch_all_a_stock_list(date_yyyymmdd):
        nm = str(st_rec.get("name") or "").strip()
        cd = str(st_rec.get("code") or "").zfill(6)
        if nm and cd:
            name_to_code[nm] = cd
    for z in zt_stocks or []:
        name_to_code[z.name] = z.code
    for m in market_ma_stocks or []:
        name_to_code[m.name] = m.code
    for ci_it in ((capital_inflow_radar or {}).get("items") or []):
        if ci_it.get("name") and ci_it.get("code"):
            name_to_code[str(ci_it["name"])] = str(ci_it["code"]).zfill(6)

    # 1. Fetch Huatai Securities research views, bullish sectors & surveyed/gold stocks
    ht_res_cache = fetcher._day_cache_dir(date_yyyymmdd) / "huatai_research.json"
    ht_intel = fetcher._read_json_cache(ht_res_cache)
    if not isinstance(ht_intel, dict) or "research_views" not in ht_intel:
        ht_intel = _fetch_huatai_research_and_surveys(sess, date_dash, name_to_code)
        if ht_intel.get("research_views") or ht_intel.get("bullish_sectors"):
            fetcher._write_json_cache(ht_res_cache, ht_intel)

    focus_by_code: dict[str, dict[str, Any]] = ht_intel.get("focus_by_code") or {
        str(x.get("code") or "").zfill(6): x for x in (ht_intel.get("focus_stocks") or []) if x.get("code")
    }
    bullish_sectors: list[dict[str, Any]] = ht_intel.get("bullish_sectors") or []

    # Build fast lookup from alias keyword -> Huatai bullish sector name
    alias_to_ht_sector: dict[str, str] = {}
    for bs in bullish_sectors:
        sec_lbl = bs["sector"]
        for al in bs.get("aliases") or []:
            if al and al not in alias_to_ht_sector:
                alias_to_ht_sector[al] = sec_lbl

    def _resolve_huatai_tag(code: str, industry: str, concepts: list[str]) -> tuple[str, str]:
        if code in focus_by_code:
            return str(focus_by_code[code].get("tag") or "📑华泰覆盖"), str(focus_by_code[code].get("note") or "")
        for token in [industry, *(concepts or [])]:
            tk = str(token or "").strip()
            if not tk:
                continue
            if tk in alias_to_ht_sector:
                sec_lbl = alias_to_ht_sector[tk]
                return f"🏛️华泰看多:{_SHORT_HUATAI_TOPIC.get(sec_lbl, sec_lbl[:6])}", sec_lbl
            for al, sec_lbl in alias_to_ht_sector.items():
                if len(al) >= 2 and (al in tk or tk in al):
                    return f"🏛️华泰看多:{_SHORT_HUATAI_TOPIC.get(sec_lbl, sec_lbl[:6])}", sec_lbl
        return "", ""

    # 2. Enrich ZT, MA-scan, Capital-Inflow & Counter-Trend pools with TD9 + CYQ + 4-Tier Order Split + Huatai Tags
    already_cyq: dict[str, dict[str, Any]] = {}
    need_cyq: dict[str, float] = {}

    for z in zt_stocks or []:
        # 4-tier order split on ZT stock
        if z.flow_source == "sina":
            mid_est = round(
                -(z.main_net_amount + z.small_net_amount), 2
            ) if getattr(z, "mid_net_amount", 0.0) == 0.0 and (z.main_net_amount or z.small_net_amount) else z.mid_net_amount
            z.mid_net_amount = mid_est
            sp = classify_four_tier_order_flow(
                z.super_net_amount,
                z.large_net_amount,
                z.mid_net_amount,
                z.small_net_amount,
                z.turnover_amount,
            )
            z.large_net_pct = sp["large_net_pct"]
            z.mid_net_pct = sp["mid_net_pct"]
            z.small_net_pct = sp["small_net_pct"]
            z.order_split_tag = sp["order_split_tag"]
        if getattr(z, "chip_peak_tag", ""):
            already_cyq[z.code] = {
                "td9_count": z.td9_count,
                "td9_label": z.td9_label,
                "winner_pct": z.winner_pct,
                "chip_avg_cost": z.chip_avg_cost,
                "chip_conc_90_pct": z.chip_conc_90_pct,
                "chip_peak_price": z.chip_peak_price,
                "chip_peak_tag": z.chip_peak_tag,
            }
        else:
            need_cyq[z.code] = z.turnover_rate

    for m in market_ma_stocks or []:
        if getattr(m, "chip_peak_tag", ""):
            already_cyq[m.code] = {
                "td9_count": m.td9_count,
                "td9_label": m.td9_label,
                "winner_pct": m.winner_pct,
                "chip_avg_cost": m.chip_avg_cost,
                "chip_conc_90_pct": m.chip_conc_90_pct,
                "chip_peak_price": m.chip_peak_price,
                "chip_peak_tag": m.chip_peak_tag,
            }
        elif m.code not in already_cyq:
            need_cyq[m.code] = m.turnover_rate

    ci_items = (capital_inflow_radar or {}).get("items") or []
    for it in ci_items:
        c = str(it.get("code") or "").zfill(6)
        if c and c not in already_cyq and c not in need_cyq:
            need_cyq[c] = _safe_float(it.get("turnover_rate"))

    ct_items = (counter_trend_resisters or {}).get("items") or []
    for it in ct_items:
        c = str(it.get("code") or "").zfill(6)
        if c and c not in already_cyq and c not in need_cyq:
            need_cyq[c] = _safe_float(it.get("turnover_rate"))

    fetched_cyq = _batch_fetch_td9_cyq(fetcher, list(need_cyq.items()), date_yyyymmdd) if need_cyq else {}
    all_cyq = {**already_cyq, **fetched_cyq}

    # Apply back onto ZT, MA, CI, and CT items
    for z in zt_stocks or []:
        cq = all_cyq.get(z.code) or {}
        if cq:
            z.td9_count = int(cq.get("td9_count") or 0)
            z.td9_label = str(cq.get("td9_label") or "")
            z.winner_pct = _safe_float(cq.get("winner_pct"))
            z.chip_avg_cost = _safe_float(cq.get("chip_avg_cost"))
            z.chip_conc_90_pct = _safe_float(cq.get("chip_conc_90_pct"))
            z.chip_peak_price = _safe_float(cq.get("chip_peak_price"))
            z.chip_peak_tag = str(cq.get("chip_peak_tag") or "")
        ht_tag, _ = _resolve_huatai_tag(z.code, z.industry, z.concepts)
        z.huatai_tag = ht_tag

    for m in market_ma_stocks or []:
        cq = all_cyq.get(m.code) or {}
        if cq:
            m.td9_count = int(cq.get("td9_count") or 0)
            m.td9_label = str(cq.get("td9_label") or "")
            m.winner_pct = _safe_float(cq.get("winner_pct"))
            m.chip_avg_cost = _safe_float(cq.get("chip_avg_cost"))
            m.chip_conc_90_pct = _safe_float(cq.get("chip_conc_90_pct"))
            m.chip_peak_price = _safe_float(cq.get("chip_peak_price"))
            m.chip_peak_tag = str(cq.get("chip_peak_tag") or "")
        ht_tag, _ = _resolve_huatai_tag(m.code, m.industry, m.concepts)
        m.huatai_tag = ht_tag

    for it in ci_items:
        c = str(it.get("code") or "").zfill(6)
        cq = all_cyq.get(c) or {}
        it["td9_count"] = int(cq.get("td9_count") or 0)
        it["td9_label"] = str(cq.get("td9_label") or "")
        it["winner_pct"] = _safe_float(cq.get("winner_pct"))
        it["chip_avg_cost"] = _safe_float(cq.get("chip_avg_cost"))
        it["chip_conc_90_pct"] = _safe_float(cq.get("chip_conc_90_pct"))
        it["chip_peak_price"] = _safe_float(cq.get("chip_peak_price"))
        it["chip_peak_tag"] = str(cq.get("chip_peak_tag") or "")
        if not it.get("order_split_tag"):
            s_net = _safe_float(it.get("super_net_amount"))
            l_net = _safe_float(it.get("large_net_amount") or (_safe_float(it.get("main_net_amount")) - s_net))
            m_net = _safe_float(it.get("mid_net_amount"))
            sm_net = _safe_float(it.get("small_net_amount"))
            it.update(classify_four_tier_order_flow(s_net, l_net, m_net, sm_net, _safe_float(it.get("turnover_amount"))))
        ht_tag, _ = _resolve_huatai_tag(c, str(it.get("industry") or ""), list(it.get("concepts") or []))
        it["huatai_tag"] = ht_tag

    for it in ct_items:
        c = str(it.get("code") or "").zfill(6)
        cq = all_cyq.get(c) or {}
        it["td9_count"] = int(cq.get("td9_count") or 0)
        it["td9_label"] = str(cq.get("td9_label") or "")
        it["winner_pct"] = _safe_float(cq.get("winner_pct"))
        it["chip_avg_cost"] = _safe_float(cq.get("chip_avg_cost"))
        it["chip_conc_90_pct"] = _safe_float(cq.get("chip_conc_90_pct"))
        it["chip_peak_price"] = _safe_float(cq.get("chip_peak_price"))
        it["chip_peak_tag"] = str(cq.get("chip_peak_tag") or "")
        ht_tag, _ = _resolve_huatai_tag(c, str(it.get("industry") or ""), list(it.get("concepts") or []))
        it["huatai_tag"] = ht_tag

    # 3. Build Sector Capital Flow & Huatai Bullish Resonance Matrix
    live_Same_Day = False
    try:
        r_qt = sess.get("https://qt.gtimg.cn/q=sh000001", timeout=6)
        r_qt.encoding = "gbk"
        p0 = r_qt.text.split("~")
        live_Same_Day = len(p0) > 30 and str(p0[30])[:8] == date_yyyymmdd
    except Exception:
        pass

    sec_cache = fetcher._day_cache_dir(date_yyyymmdd) / "huatai_sector_flows.json"
    raw_sectors = fetcher._read_json_cache(sec_cache)
    if not isinstance(raw_sectors, list) or not raw_sectors:
        if live_Same_Day:
            raw_sectors = _fetch_sina_sector_flows(sess)
            if raw_sectors:
                fetcher._write_json_cache(sec_cache, raw_sectors)
        else:
            raw_sectors = []
            # Fallback to THS snapshot boards on historical dates so zero future leakage occurs
            for b in ((ths_snapshot or {}).get("top_inflow_concepts") or []) + ((ths_snapshot or {}).get("top_inflow_industries") or []):
                raw_sectors.append(
                    {
                        "name": str(b.get("name") or ""),
                        "kind": "概念板块" if b.get("kind") == "concept" else "行业板块",
                        "pct_chg": _safe_float(b.get("pct_chg")),
                        "net_yi": _safe_float(b.get("net_yi")),
                        "in_yi": 0.0,
                        "out_yi": 0.0,
                        "net_ratio_pct": 0.0,
                        "leader_code": "",
                        "leader_name": str(b.get("leader") or ""),
                        "leader_pct_chg": 0.0,
                    }
                )

    sess.close()

    # Count today's ZT and Capital-Inflow hits per board token
    zt_token_hits: Counter[str] = Counter()
    for z in zt_stocks or []:
        if z.industry:
            zt_token_hits[z.industry] += 1
        for cp in z.concepts or []:
            zt_token_hits[cp] += 1
    ci_token_hits: Counter[str] = Counter()
    for it in ci_items:
        if not it.get("is_bluechip"):
            if it.get("industry"):
                ci_token_hits[str(it["industry"])] += 1
            for cp in it.get("concepts") or []:
                ci_token_hits[str(cp)] += 1

    sector_matrix: list[dict[str, Any]] = []
    seen_sec_names: set[str] = set()
    for sb in raw_sectors:
        nm = sb["name"]
        if not nm or nm in seen_sec_names:
            continue
        seen_sec_names.add(nm)
        ht_sec = ""
        for al, sec_lbl in alias_to_ht_sector.items():
            if len(al) >= 2 and (al in nm or nm in al):
                ht_sec = sec_lbl
                break
        zt_cnt = zt_token_hits.get(nm, 0)
        if zt_cnt == 0:
            zt_cnt = sum(v for k, v in zt_token_hits.items() if len(nm) >= 2 and (nm in k or k in nm))
        ci_cnt = ci_token_hits.get(nm, 0)
        resonance_level = (1 if ht_sec else 0) + (1 if sb["net_yi"] >= 5.0 else 0) + (1 if zt_cnt >= 2 else 0)
        sector_matrix.append(
            {
                **sb,
                "huatai_bullish_topic": ht_sec,
                "zt_count": zt_cnt,
                "ci_count": ci_cnt,
                "resonance_level": resonance_level,
            }
        )

    sector_matrix.sort(key=lambda x: (-x["resonance_level"], -x["net_yi"], -x["zt_count"]))

    # Also attach matched today's ZT/CI stocks onto each Huatai bullish_sector
    for bs in bullish_sectors:
        matched_stocks: list[dict[str, Any]] = []
        aliases = bs.get("aliases") or []
        for z in zt_stocks or []:
            toks = [z.industry, z.primary_theme, *(z.concepts or [])]
            if any(any(al in tk or tk in al for al in aliases if len(al) >= 2) for tk in toks if tk):
                matched_stocks.append({"code": z.code, "name": z.name, "pct_chg": z.pct_chg, "badge": z.zt_stats_label})
        for it in ci_items:
            if len(matched_stocks) >= 8 or it.get("is_bluechip") or it.get("is_zt_today"):
                continue
            toks = [str(it.get("industry") or ""), *(it.get("concepts") or [])]
            if any(any(al in tk or tk in al for al in aliases if len(al) >= 2) for tk in toks if tk):
                matched_stocks.append(
                    {
                        "code": str(it["code"]).zfill(6),
                        "name": it["name"],
                        "pct_chg": _safe_float(it.get("pct_chg")),
                        "badge": f"占流{it.get('main_net_mv_pct', 0):.2f}%",
                    }
                )
        bs["matched_stocks"] = matched_stocks[:6]

    # 4. Build unified candidate pool for Zhangle 3 Special Pools (筹码单峰突破 / 绿9企稳暗吸 / 红9高危见顶)
    unified: dict[str, dict[str, Any]] = {}

    def _upsert(code: str, rec: dict[str, Any]) -> None:
        if not code or any(b in str(rec.get("name") or "").upper() for b in ("ST", "退")):
            return
        if code not in unified:
            unified[code] = rec
        else:
            for k, v in rec.items():
                if v not in (None, "", 0, 0.0, []) and not unified[code].get(k):
                    unified[code][k] = v

    for z in zt_stocks or []:
        _upsert(
            z.code,
            {
                "code": z.code,
                "name": z.name,
                "board_type": z.board_type,
                "industry": z.industry,
                "concepts": list(z.concepts)[:3],
                "close_price": z.close_price,
                "pct_chg": z.pct_chg,
                "turnover_amount": z.turnover_amount,
                "turnover_rate": z.turnover_rate,
                "circulating_mv": z.circulating_mv,
                "is_zt_today": True,
                "is_bluechip": is_bluechip_stock(z.industry, "", z.circulating_mv),
                "main_net_amount": z.main_net_amount,
                "super_net_amount": z.super_net_amount,
                "large_net_amount": z.large_net_amount,
                "mid_net_amount": z.mid_net_amount,
                "small_net_amount": z.small_net_amount,
                "main_net_pct": z.main_net_pct,
                "super_net_pct": z.super_net_pct,
                "small_net_pct": z.small_net_pct,
                "order_split_tag": z.order_split_tag,
                "ma_align_stage": z.ma_align_stage if z.ma_align_stage != "未粘合" else "",
                "td9_count": z.td9_count,
                "td9_label": z.td9_label,
                "winner_pct": z.winner_pct,
                "chip_avg_cost": z.chip_avg_cost,
                "chip_conc_90_pct": z.chip_conc_90_pct,
                "chip_peak_price": z.chip_peak_price,
                "chip_peak_tag": z.chip_peak_tag,
                "huatai_tag": z.huatai_tag,
            },
        )
    for it in ci_items:
        _upsert(str(it.get("code") or "").zfill(6), dict(it))
    for m in market_ma_stocks or []:
        _upsert(
            m.code,
            {
                "code": m.code,
                "name": m.name,
                "board_type": m.board_type,
                "industry": m.industry,
                "concepts": list(m.concepts)[:3],
                "close_price": m.close_price,
                "pct_chg": m.pct_chg,
                "turnover_amount": m.turnover_amount,
                "turnover_rate": m.turnover_rate,
                "circulating_mv": m.circulating_mv,
                "is_zt_today": m.is_zt_today,
                "is_bluechip": is_bluechip_stock(m.industry, m.sub_industry, m.circulating_mv),
                "ma_align_stage": m.ma_align_stage,
                "td9_count": m.td9_count,
                "td9_label": m.td9_label,
                "winner_pct": m.winner_pct,
                "chip_avg_cost": m.chip_avg_cost,
                "chip_conc_90_pct": m.chip_conc_90_pct,
                "chip_peak_price": m.chip_peak_price,
                "chip_peak_tag": m.chip_peak_tag,
                "huatai_tag": m.huatai_tag,
            },
        )
    for it in ct_items:
        _upsert(
            str(it.get("code") or "").zfill(6),
            {
                **it,
                "is_bluechip": is_bluechip_stock(str(it.get("industry") or ""), str(it.get("sub_industry") or ""), _safe_float(it.get("circulating_mv"))),
            },
        )

    chip_breakout_pool: list[dict[str, Any]] = []
    td9_green_dip_pool: list[dict[str, Any]] = []
    td9_red_warn_pool: list[dict[str, Any]] = []

    for u in unified.values():
        conc = _safe_float(u.get("chip_conc_90_pct"), 99.0)
        win = _safe_float(u.get("winner_pct"))
        td_c = int(u.get("td9_count") or 0)
        m_net = _safe_float(u.get("main_net_amount"))
        s_net = _safe_float(u.get("super_net_amount"))
        sm_net = _safe_float(u.get("small_net_amount"))
        is_bc = bool(u.get("is_bluechip"))

        # Pool A: ⛰️ 筹码单峰密集 × 超大单/主力扫货突破 (exclude bluechips & Red-9 exhaustion)
        if not is_bc and 0 < conc <= 14.5 and win >= 72.0 and td_c < 9 and (s_net >= 1.5e7 or m_net >= 2.5e7):
            chip_breakout_pool.append(u)

        # Pool B: 💎 神奇九转·绿6~绿9超跌衰竭 × 资金逆势暗吸 (exclude bluechips)
        if not is_bc and td_c <= -5 and (m_net > 0 or _safe_float(u.get("excess_pct")) >= 2.0):
            td9_green_dip_pool.append(u)

        # Pool C: 🔥 神奇九转·红8/红9短线高危见顶预警
        if td_c >= 8:
            warn_note = f"日K连续{td_c}日高于4日前收盘({u.get('td9_label')})"
            if sm_net > 1e7 and m_net < 0:
                warn_note += " + 🚨主力流出/散户小单接盘，警惕短线见顶回调"
            elif s_net < -1e7:
                warn_note += " + ⚠️超大单暗中兑现，不宜高位追涨"
            elif u.get("is_zt_today"):
                warn_note += "，处于加速九转高位区，次日一旦断板分歧需果断止盈"
            else:
                warn_note += "，短线多头动能进入九转衰竭观察窗，谨防冲高回落"
            td9_red_warn_pool.append({**u, "td9_warn_note": warn_note})

    chip_breakout_pool.sort(
        key=lambda x: (
            0 if x.get("order_split_tag") == "🐋超大单主导扫货" else 1,
            _safe_float(x.get("chip_conc_90_pct"), 99.0),
            -_safe_float(x.get("super_net_amount")),
        )
    )
    td9_green_dip_pool.sort(
        key=lambda x: (
            int(x.get("td9_count") or 0),  # -9 first, then -8, -7...
            -_safe_float(x.get("main_net_amount")),
        )
    )
    td9_red_warn_pool.sort(
        key=lambda x: (
            -int(x.get("td9_count") or 0),
            1 if _safe_float(x.get("main_net_amount")) >= 0 else 0,  # outflow first!
            -_safe_float(x.get("pct_chg")),
        )
    )

    # 5. Huatai Securities LHB Branch Activity Radar (华泰证券旗下营业部当日龙虎榜追踪)
    desks_map: dict[str, dict[str, Any]] = {}
    for lhb in lhb_stocks or []:
        for side, seats in (("买", lhb.buy_seats or []), ("卖", lhb.sell_seats or [])):
            for st in seats:
                sn = str(st.name or "")
                if "华泰证券" not in sn:
                    continue
                short_branch = (
                    sn.replace("华泰证券股份有限公司", "华泰")
                    .replace("证券营业部", "")
                    .strip()
                )
                rec = desks_map.setdefault(
                    short_branch,
                    {
                        "branch": short_branch,
                        "full_name": sn,
                        "role": st.role or "普通营业部",
                        "tag": st.tag or short_branch,
                        "style_type": st.style_type or "",
                        "style_short": st.style_short or "",
                        "total_buy": 0.0,
                        "total_sell": 0.0,
                        "total_net": 0.0,
                        "stocks": [],
                    },
                )
                rec["total_buy"] = round(rec["total_buy"] + float(st.buy_amount or 0.0), 2)
                rec["total_sell"] = round(rec["total_sell"] + float(st.sell_amount or 0.0), 2)
                rec["total_net"] = round(rec["total_net"] + float(st.net_amount or 0.0), 2)
                if not any(s_it["code"] == lhb.code for s_it in rec["stocks"]):
                    rec["stocks"].append(
                        {
                            "code": lhb.code,
                            "name": lhb.name,
                            "side": "净买" if st.net_amount >= 0 else "净卖",
                            "net_amount": round(float(st.net_amount or 0.0), 2),
                            "pct_chg": lhb.pct_chg,
                            "is_zt_today": lhb.is_zt_today,
                            "industry": lhb.industry,
                        }
                    )

    huatai_lhb_desks = sorted(desks_map.values(), key=lambda d: -abs(d["total_net"]))

    return {
        "enabled": True,
        "trade_date": date_dash,
        "research_views": ht_intel.get("research_views") or [],
        "bullish_sectors": bullish_sectors,
        "focus_stocks": ht_intel.get("focus_stocks") or [],
        "sector_matrix": sector_matrix[:36],
        "chip_breakout_pool": chip_breakout_pool[:24],
        "td9_green_dip_pool": td9_green_dip_pool[:20],
        "td9_red_warn_pool": td9_red_warn_pool[:20],
        "huatai_lhb_desks": huatai_lhb_desks[:16],
        "all_enriched_stocks": sorted(
            [u for u in unified.values() if not u.get("is_bluechip")],
            key=lambda x: (-_safe_float(x.get("super_net_amount")), _safe_float(x.get("chip_conc_90_pct"), 99.0)),
        )[:120],
    }
