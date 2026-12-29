"""Big-money institutional holdings, ETF daily flow/rebalancing & CSI300 heavyweight monitor."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

import akshare as ak
import pandas as pd
import requests

if TYPE_CHECKING:
    from .fetcher import AShareFetcher


ETF_CATEGORY_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("宽基·科创板", ("科创50", "科创100", "科创200", "科创综指", "双创", "上证科创")),
    ("宽基·沪深300", ("沪深300", "300ETF", "300基金", "华夏300", "300增强")),
    ("宽基·中证A500", ("A500", "中证A500")),
    ("宽基·中证500/1000", ("中证500", "500ETF", "中证1000", "1000ETF", "1000基金", "中证2000", "2000ETF")),
    ("宽基·上证50/180", ("上证50", "上证180", "180ETF", "中证A50", "A50ETF")),
    ("宽基·创业板", ("创业板",)),
    ("跨境·港股/海外", ("恒生", "港股", "香港", "纳斯达克", "纳指", "标普", "日经", "中概", "沙特", "德国")),
    ("行业·半导体芯片", ("半导体", "芯片", "集成电路", "科创半导", "科创芯片")),
    ("行业·AI/机器人/算力", ("人工智能", "AI", "机器人", "算力", "云计算", "软件", "信创", "大数据", "计算机", "游戏", "传媒")),
    ("行业·通信/电子", ("通信", "5G", "电子", "消费电子", "光模块")),
    ("行业·券商金融", ("券商", "证券", "金融", "银行", "非银", "保险", "金融科技")),
    ("行业·红利高股息", ("红利", "高股息", "央企", "国企", "中特估", "现金流", "价值")),
    ("行业·新能源/电池", ("新能源", "光伏", "电池", "储能", "锂电", "碳中和", "电力", "电网", "智能车")),
    ("行业·医药医疗", ("医药", "医疗", "创新药", "生物", "中药", "恒生医药")),
    ("行业·军工航天", ("军工", "国防", "航天", "航空", "低空", "卫星")),
    ("行业·消费/酒/农业", ("消费", "酒", "食品", "家电", "农业", "养殖", "旅游")),
    ("行业·周期/资源", ("有色", "稀土", "黄金", "矿业", "煤炭", "油气", "化工", "钢铁", "地产", "基建", "建材")),
    ("债券/货币/商品", ("国债", "城投债", "政金债", "可转债", "信用债", "短融", "货币", "添益", "银华日利", "豆粕", "能源化工")),
]


def classify_etf_category(name: str) -> str:
    """Classify an ETF into broad-based, sector, cross-border, or bond/commodity."""
    nm = str(name or "").strip()
    for cat, kws in ETF_CATEGORY_RULES:
        if any(k in nm for k in kws):
            return cat
    return "其他股票ETF"


def _is_broad_etf(cat: str) -> bool:
    return cat.startswith("宽基·")


def _is_equity_etf(cat: str, name: str) -> bool:
    if cat == "债券/货币/商品":
        return False
    nm = str(name or "")
    if any(k in nm for k in ("债", "货币", "短融", "添益", "日利", "保证金", "黄金", "金ETF", "豆粕")):
        return False
    return True


def _latest_quarter_candidates(date_yyyymmdd: str) -> list[str]:
    """Return candidate published quarter-end dates (YYYY-MM-DD) before date_yyyymmdd."""
    dt = datetime.strptime(date_yyyymmdd, "%Y%m%d")
    y = dt.year
    # Quarterly fund/institutional holdings are typically published ~1 month after quarter end
    all_q = [
        f"{y}-12-31",
        f"{y}-09-30",
        f"{y}-06-30",
        f"{y}-03-31",
        f"{y - 1}-12-31",
        f"{y - 1}-09-30",
    ]
    cutoff = (dt - timedelta(days=20)).strftime("%Y-%m-%d")
    return [q for q in all_q if q <= cutoff][:3]


def _fetch_etf_daily_flows(date_yyyymmdd: str) -> dict[str, Any]:
    """Compute exact 1-day SSE ETF net share creation/redemption & estimated RMB flow (亿元)."""
    date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
    res: dict[str, Any] = {
        "enabled": False,
        "trade_date": date_dash,
        "prev_date": "",
        "broad_net_yi": 0.0,
        "sector_net_yi": 0.0,
        "total_net_yi": 0.0,
        "inflow_count": 0,
        "outflow_count": 0,
        "top_inflows": [],
        "top_outflows": [],
        "broad_summary": [],
    }
    try:
        df_now = ak.fund_etf_scale_sse(date=date_yyyymmdd)
        if df_now is None or df_now.empty:
            return res

        # Find nearest previous trading day with SSE ETF scale data (look back up to 7 calendar days)
        dt = datetime.strptime(date_yyyymmdd, "%Y%m%d")
        df_prev = pd.DataFrame()
        prev_dash = ""
        for delta in range(1, 8):
            cand = (dt - timedelta(days=delta)).strftime("%Y%m%d")
            try:
                tmp = ak.fund_etf_scale_sse(date=cand)
                if tmp is not None and not tmp.empty:
                    df_prev = tmp
                    prev_dash = f"{cand[:4]}-{cand[4:6]}-{cand[6:8]}"
                    break
            except Exception:
                continue
        if df_prev.empty:
            return res

        # Enrich with full ETF name, NAV & daily pct_chg from Tonghuashun ETF spot (date-aligned)
        nav_map: dict[str, dict[str, Any]] = {}
        try:
            df_ths = ak.fund_etf_spot_ths(date=date_yyyymmdd)
            if df_ths is not None and not df_ths.empty:
                for _, r in df_ths.iterrows():
                    c = str(r.get("基金代码", "")).zfill(6)
                    nav_now = pd.to_numeric(r.get("当前-单位净值"), errors="coerce")
                    nav_prev = pd.to_numeric(r.get("前一日-单位净值"), errors="coerce")
                    pct = pd.to_numeric(r.get("增长率"), errors="coerce")
                    nav_map[c] = {
                        "full_name": str(r.get("基金名称", "")).strip(),
                        "nav_now": float(nav_now) if pd.notna(nav_now) and nav_now > 0 else 0.0,
                        "nav_prev": float(nav_prev) if pd.notna(nav_prev) and nav_prev > 0 else 0.0,
                        "pct_chg": round(float(pct), 2) if pd.notna(pct) else 0.0,
                    }
        except Exception:
            pass

        merged = df_now.merge(
            df_prev[["基金代码", "基金份额"]],
            on="基金代码",
            suffixes=("_now", "_prev"),
        )
        items: list[dict[str, Any]] = []
        broad_buckets: dict[str, float] = {}
        broad_total = 0.0
        sector_total = 0.0
        inflow_cnt = 0
        outflow_cnt = 0

        for _, row in merged.iterrows():
            code = str(row.get("基金代码", "")).zfill(6)
            short_name = str(row.get("基金简称", "")).strip()
            info = nav_map.get(code) or {}
            full_name = info.get("full_name") or short_name
            cat = classify_etf_category(full_name + " " + short_name)
            if not _is_equity_etf(cat, full_name + " " + short_name):
                continue

            sh_now = float(row.get("基金份额_now") or 0.0)
            sh_prev = float(row.get("基金份额_prev") or 0.0)
            if sh_now <= 0 or sh_prev <= 0:
                continue
            diff_sh = sh_now - sh_prev
            if abs(diff_sh) < 1e5:
                continue

            nav_now = float(info.get("nav_now") or 1.0)
            nav_prev = float(info.get("nav_prev") or 0.0)
            # Split / merger guard: if NAV jumps/drops >25% overnight, skip share distortion
            if nav_now > 0 and nav_prev > 0 and abs(nav_now / nav_prev - 1.0) > 0.25:
                continue

            net_yi = round(diff_sh * nav_now / 1e8, 2)
            aum_yi = round(sh_now * nav_now / 1e8, 2)
            share_chg_yi = round(diff_sh / 1e8, 2)
            share_chg_pct = round(diff_sh / sh_prev * 100.0, 2)

            if net_yi > 0:
                inflow_cnt += 1
            elif net_yi < 0:
                outflow_cnt += 1

            if _is_broad_etf(cat):
                broad_total += net_yi
                broad_buckets[cat] = round(broad_buckets.get(cat, 0.0) + net_yi, 2)
            else:
                sector_total += net_yi

            items.append(
                {
                    "code": code,
                    "name": full_name,
                    "short_name": short_name,
                    "category": cat,
                    "nav": round(nav_now, 4),
                    "pct_chg": float(info.get("pct_chg") or 0.0),
                    "aum_yi": aum_yi,
                    "share_chg_yi": share_chg_yi,
                    "share_chg_pct": share_chg_pct,
                    "net_inflow_yi": net_yi,
                    "trade_date": date_dash,
                    "prev_date": prev_dash,
                }
            )

        inflows = sorted([x for x in items if x["net_inflow_yi"] > 0], key=lambda x: -x["net_inflow_yi"])[:10]
        outflows = sorted([x for x in items if x["net_inflow_yi"] < 0], key=lambda x: x["net_inflow_yi"])[:10]
        broad_summary = [
            {"category": k, "net_inflow_yi": v}
            for k, v in sorted(broad_buckets.items(), key=lambda kv: -abs(kv[1]))
        ]
        res.update(
            {
                "enabled": bool(items),
                "prev_date": prev_dash,
                "broad_net_yi": round(broad_total, 2),
                "sector_net_yi": round(sector_total, 2),
                "total_net_yi": round(broad_total + sector_total, 2),
                "inflow_count": inflow_cnt,
                "outflow_count": outflow_cnt,
                "top_inflows": inflows,
                "top_outflows": outflows,
                "broad_summary": broad_summary,
            }
        )
    except Exception as exc:
        print(f"[warn] 拉取ETF每日份额申赎调仓失败: {exc}")
    return res


# Official CSI300 Top-30 constituent weight fallback (used when csindex blocks overseas cloud IPs)
CSI300_TOP30_FALLBACK_DATE = "2026-11-30"
CSI300_TOP30_FALLBACK: list[tuple[int, str, str, float]] = [
    (1, "600519", "贵州茅台", 3.912),
    (2, "601318", "中国平安", 2.540),
    (3, "300308", "中际旭创", 2.535),
    (4, "300750", "宁德时代", 2.471),
    (5, "600036", "招商银行", 2.220),
    (6, "000333", "美的集团", 1.923),
    (7, "601899", "紫金矿业", 1.753),
    (8, "603259", "药明康德", 1.621),
    (9, "600900", "长江电力", 1.621),
    (10, "688256", "寒武纪", 1.536),
    (11, "300502", "新易盛", 1.431),
    (12, "601166", "兴业银行", 1.416),
    (13, "601398", "工商银行", 1.244),
    (14, "688981", "中芯国际", 1.181),
    (15, "002475", "立讯精密", 1.111),
    (16, "600030", "中信证券", 1.095),
    (17, "002371", "北方华创", 1.073),
    (18, "300059", "东方财富", 1.025),
    (19, "601328", "交通银行", 0.999),
    (20, "601288", "农业银行", 0.944),
    (21, "600276", "恒瑞医药", 0.934),
    (22, "688012", "中微公司", 0.916),
    (23, "002594", "比亚迪", 0.882),
    (24, "600887", "伊利股份", 0.876),
    (25, "600919", "江苏银行", 0.850),
    (26, "601211", "国泰海通", 0.796),
    (27, "688041", "海光信息", 0.793),
    (28, "601138", "工业富联", 0.776),
    (29, "000651", "格力电器", 0.766),
    (30, "688008", "澜起科技", 0.754),
]


def _fetch_heavyweight_moves(fetcher: AShareFetcher, date_yyyymmdd: str) -> dict[str, Any]:
    """Fetch CSI300 Top 30 heavyweight stocks' daily price/volume/fund-flow moves & index impact."""
    date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
    res: dict[str, Any] = {
        "enabled": False,
        "trade_date": date_dash,
        "weight_date": "",
        "up_count": 0,
        "down_count": 0,
        "total_main_net_yi": 0.0,
        "top_boosters": [],
        "top_draggers": [],
        "items": [],
    }
    try:
        top_meta: list[dict[str, Any]] = []
        weight_date = ""
        try:
            df_w = ak.index_stock_cons_weight_csindex(symbol="000300")
            if df_w is not None and not df_w.empty:
                df_w["权重"] = pd.to_numeric(df_w["权重"], errors="coerce").fillna(0.0)
                df_top = df_w.sort_values("权重", ascending=False).head(30)
                weight_date = str(df_top["日期"].iloc[0])[:10] if "日期" in df_top.columns else ""
                for idx, (_, r) in enumerate(df_top.iterrows(), start=1):
                    c = str(r.get("成分券代码", "")).zfill(6)
                    nm = str(r.get("成分券名称", "")).strip()
                    wt = round(float(r.get("权重") or 0.0), 3)
                    top_meta.append({"rank": idx, "code": c, "name": nm, "weight_pct": wt})
        except Exception:
            top_meta = []

        if not top_meta:
            weight_date = CSI300_TOP30_FALLBACK_DATE
            top_meta = [
                {"rank": rk, "code": c, "name": nm, "weight_pct": wt}
                for rk, c, nm, wt in CSI300_TOP30_FALLBACK
            ]

        codes = [x["code"] for x in top_meta]
        # Determine if date_yyyymmdd is latest closed day (safe to use qt.gtimg.cn) or historical backfill
        is_latest = True
        try:
            latest_closed = fetcher.resolve_trade_date(None, require_closed=True)
            is_latest = date_yyyymmdd == latest_closed
        except Exception:
            pass

        quote_map: dict[str, dict[str, float]] = {}
        if is_latest:
            syms = [f"{'sh' if c.startswith(('6', '9')) else 'sz'}{c}" for c in codes]
            try:
                rq = requests.get(
                    f"https://qt.gtimg.cn/q={','.join(syms)}",
                    headers={"User-Agent": "Mozilla/5.0"},
                    timeout=10,
                )
                rq.encoding = "gbk"
                for line in rq.text.splitlines():
                    if '="' not in line:
                        continue
                    parts = line.split('="', 1)[1].rstrip('";').split("~")
                    if len(parts) < 46:
                        continue
                    c = str(parts[2]).zfill(6)
                    close_p = float(parts[3] or 0.0)
                    pct = float(parts[32] or 0.0)
                    amt_wan = float(parts[37] or 0.0)
                    tr = float(parts[38] or 0.0)
                    cmv_yi = float(parts[44] or 0.0)
                    quote_map[c] = {
                        "close_price": round(close_p, 2),
                        "pct_chg": round(pct, 2),
                        "turnover_amount": round(amt_wan * 1e4, 2),
                        "turnover_rate": round(tr, 2),
                        "circulating_mv": round(cmv_yi * 1e8, 2),
                    }
            except Exception:
                pass
        else:
            # Historical date-safe fallback via Tencent daily K-line
            k_url = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"

            def _hist_one(c: str) -> tuple[str, dict[str, float]]:
                sym = f"{'sh' if c.startswith(('6', '9')) else 'sz'}{c}"
                try:
                    rk = requests.get(k_url, params={"param": f"{sym},day,,,30,qfq"}, timeout=8)
                    d_obj = (rk.json().get("data") or {}).get(sym) or {}
                    raw = d_obj.get("qfqday") or d_obj.get("day") or []
                    rows = [x for x in raw if len(x) >= 6 and str(x[0])[:10] <= date_dash]
                    if len(rows) >= 2 and str(rows[-1][0])[:10] == date_dash:
                        cl = float(rows[-1][2])
                        pre = float(rows[-2][2])
                        pct = round((cl - pre) / pre * 100.0, 2) if pre > 0 else 0.0
                        vol_h = float(rows[-1][5])
                        return c, {
                            "close_price": round(cl, 2),
                            "pct_chg": pct,
                            "turnover_amount": round(vol_h * 100.0 * cl, 2),
                            "turnover_rate": 0.0,
                            "circulating_mv": 0.0,
                        }
                except Exception:
                    pass
                return c, {}

            with ThreadPoolExecutor(max_workers=6) as pool:
                for c, qd in pool.map(_hist_one, codes):
                    if qd:
                        quote_map[c] = qd

        # Batch fetch Sina daily capital flow & F10 industry/concepts (cached)
        flow_map = fetcher.fetch_batch_fund_flow(codes, date_yyyymmdd)
        c_map, _ = fetcher.fetch_batch_details(
            [(c, 0.0) for c in codes],
            date_yyyymmdd,
            fetch_intraday=False,
            fetch_concepts=True,
        )

        items: list[dict[str, Any]] = []
        up_cnt = 0
        down_cnt = 0
        main_total = 0.0
        for meta in top_meta:
            c = meta["code"]
            q = quote_map.get(c) or {}
            pct = float(q.get("pct_chg") or 0.0)
            cl = float(q.get("close_price") or 0.0)
            amt = float(q.get("turnover_amount") or 0.0)
            tr = float(q.get("turnover_rate") or 0.0)
            ff = flow_map.get(c) or {}
            ff_day = ff.get("day") or {}
            main_net = float(ff_day.get("main_net") or 0.0)
            super_net = float(ff_day.get("super_net") or 0.0)
            main_5d = float(ff.get("main_net_5d") or 0.0)
            pos_5d = int(ff.get("pos_days_5d") or 0)
            ci = c_map.get(c) or {}
            ind = str(ci.get("industry") or "").strip()
            concepts = [x for x in (ci.get("concepts") or []) if len(x) <= 12][:3]
            impact = round(meta["weight_pct"] * pct, 2)

            if pct > 0:
                up_cnt += 1
            elif pct < 0:
                down_cnt += 1
            main_total += main_net

            if pct >= 2.0 and main_net >= 1e8:
                sig = "🔥权重拉升护盘"
            elif main_net >= 2e8:
                sig = "💰大资金净入"
            elif pct <= -2.0 and main_net <= -1e8:
                sig = "⚠️权重放量砸盘"
            elif main_net <= -2e8:
                sig = "📉大资金净出"
            elif abs(pct) >= 2.0:
                sig = "⚡权重异动"
            else:
                sig = "平稳运行"

            items.append(
                {
                    "rank": meta["rank"],
                    "code": c,
                    "name": meta["name"],
                    "industry": ind,
                    "concepts": concepts,
                    "weight_pct": meta["weight_pct"],
                    "close_price": cl,
                    "pct_chg": pct,
                    "index_impact_bps": impact,
                    "turnover_amount": amt,
                    "turnover_rate": tr,
                    "main_net_amount": main_net,
                    "super_net_amount": super_net,
                    "main_net_5d": main_5d,
                    "pos_days_5d": pos_5d,
                    "signal_tag": sig,
                    "trade_date": date_dash,
                    "weight_date": weight_date,
                }
            )

        boosters = sorted([x for x in items if x["index_impact_bps"] > 0], key=lambda x: -x["index_impact_bps"])[:4]
        draggers = sorted([x for x in items if x["index_impact_bps"] < 0], key=lambda x: x["index_impact_bps"])[:4]
        res.update(
            {
                "enabled": bool(items),
                "weight_date": weight_date,
                "up_count": up_cnt,
                "down_count": down_cnt,
                "total_main_net_yi": round(main_total / 1e8, 2),
                "top_boosters": boosters,
                "top_draggers": draggers,
                "items": items,
            }
        )
    except Exception as exc:
        print(f"[warn] 拉取沪深300核心权重股变动失败: {exc}")
    return res


def _fetch_institutional_holdings(fetcher: AShareFetcher, date_yyyymmdd: str) -> dict[str, Any]:
    """Fetch latest quarterly heavy holdings & rebalancing for 公募基金/社保基金/险资/QFII."""
    res: dict[str, Any] = {
        "enabled": False,
        "report_date": "",
        "groups": [],
    }
    sess = requests.Session()
    sess.headers.update({"User-Agent": "Mozilla/5.0", "Referer": "http://data.eastmoney.com/"})

    group_defs = [
        ("public_fund", "公募基金重仓", "1"),
        ("social_security", "社保基金重仓", "3"),
        ("insurance", "险资重仓", "5"),
        ("qfii", "QFII外资重仓", "2"),
    ]
    q_candidates = _latest_quarter_candidates(date_yyyymmdd)
    chosen_q = ""

    raw_by_group: dict[str, list[dict[str, Any]]] = {}
    for q_date in q_candidates:
        try:
            r0 = sess.get(
                "http://data.eastmoney.com/dataapi/zlsj/list",
                params={
                    "date": q_date,
                    "type": "1",
                    "zjc": "0",
                    "sortField": "HOLD_VALUE",
                    "sortDirec": "1",
                    "pageNum": "1",
                    "pageSize": "200",
                    "p": "1",
                    "pageNo": "1",
                },
                timeout=12,
            )
            rows0 = (r0.json() or {}).get("data") or []
            if rows0:
                chosen_q = q_date
                raw_by_group["public_fund"] = list(rows0)
                break
        except Exception:
            continue

    if not chosen_q:
        return res

    # Also merge top newly-added/increased positions for public_fund
    try:
        r0_add = sess.get(
            "http://data.eastmoney.com/dataapi/zlsj/list",
            params={
                "date": chosen_q,
                "type": "1",
                "zjc": "0",
                "sortField": "HOLDCHA_VALUE",
                "sortDirec": "1",
                "pageNum": "1",
                "pageSize": "100",
                "p": "1",
                "pageNo": "1",
            },
            timeout=10,
        )
        seen0 = {str(x.get("SECURITY_CODE") or "") for x in raw_by_group["public_fund"]}
        for rx in (r0_add.json() or {}).get("data") or []:
            sc = str(rx.get("SECURITY_CODE") or "")
            if sc and sc not in seen0:
                seen0.add(sc)
                raw_by_group["public_fund"].append(rx)
    except Exception:
        pass

    for key, _, type_code in group_defs[1:]:
        merged_rows: list[dict[str, Any]] = []
        seen_sc: set[str] = set()
        for sort_f, psz in (("HOLD_VALUE", "250"), ("HOLDCHA_VALUE", "100")):
            try:
                time.sleep(0.08)
                rg = sess.get(
                    "http://data.eastmoney.com/dataapi/zlsj/list",
                    params={
                        "date": chosen_q,
                        "type": type_code,
                        "zjc": "0",
                        "sortField": sort_f,
                        "sortDirec": "1",
                        "pageNum": "1",
                        "pageSize": psz,
                        "p": "1",
                        "pageNo": "1",
                    },
                    timeout=12,
                )
                for rx in (rg.json() or {}).get("data") or []:
                    sc = str(rx.get("SECURITY_CODE") or "")
                    if sc and sc not in seen_sc:
                        seen_sc.add(sc)
                        merged_rows.append(rx)
            except Exception:
                continue
        raw_by_group[key] = merged_rows

    # Keep full fetched holdings per group without artificial 14-stock truncation
    selected_by_group: dict[str, list[dict[str, Any]]] = {}
    all_codes: list[str] = []
    for key, label, _ in group_defs:
        rows = raw_by_group.get(key) or []
        parsed: list[dict[str, Any]] = []
        for r in rows:
            c = str(r.get("SECURITY_CODE") or "").zfill(6)
            nm = str(r.get("SECURITY_NAME_ABBR") or "").strip()
            if not c or not nm or nm.startswith(("ST", "*ST")):
                continue
            hv = float(r.get("HOLD_VALUE") or 0.0)
            chg_val = float(r.get("HOLDCHA_VALUE") or 0.0)
            chg_ratio = float(r.get("HOLDCHA_RATIO") or 0.0)
            free_ratio = float(r.get("FREESHARES_RATIO") or 0.0)
            h_num = int(r.get("HOULD_NUM") or 0)
            chg_act = str(r.get("HOLDCHA") or "不变").strip()
            parsed.append(
                {
                    "code": c,
                    "name": nm,
                    "org_count": h_num,
                    "hold_value_yi": round(hv / 1e8, 2),
                    "free_ratio_pct": round(free_ratio, 2),
                    "change_action": chg_act,
                    "change_value_yi": round(chg_val / 1e8, 2),
                    "change_ratio_pct": round(chg_ratio, 2),
                    "report_date": str(r.get("REPORT_DATE") or chosen_q)[:10],
                }
            )
        picked = sorted(parsed, key=lambda x: (-x["hold_value_yi"], -x["org_count"]))
        selected_by_group[key] = picked
        all_codes.extend(x["code"] for x in picked)

    uniq_codes = list(dict.fromkeys(all_codes))
    c_map = _bulk_fetch_board_tags_em(sess, fetcher, uniq_codes, date_yyyymmdd)

    groups_out: list[dict[str, Any]] = []
    for key, label, _ in group_defs:
        picked = selected_by_group.get(key) or []
        add_cnt = sum(1 for x in picked if x["change_action"] in ("新进", "增仓"))
        cut_cnt = sum(1 for x in picked if x["change_action"] == "减仓")
        for x in picked:
            ci = c_map.get(x["code"]) or {}
            x["industry"] = str(ci.get("industry") or "").strip()
            x["concepts"] = [t for t in (ci.get("concepts") or []) if len(t) <= 12][:3]
        groups_out.append(
            {
                "key": key,
                "label": label,
                "report_date": chosen_q,
                "add_count": add_cnt,
                "cut_count": cut_cnt,
                "items": picked,
            }
        )

    res.update(
        {
            "enabled": any(g["items"] for g in groups_out),
            "report_date": chosen_q,
            "groups": groups_out,
        }
    )
    return res


# Core National Team heavyweight guard basket: Big-6 State Banks, State Insurers, Central SOE pillars
NATIONAL_TEAM_GUARD_BASKET: list[tuple[str, str, str]] = [
    ("601398", "工商银行", "国有大行"),
    ("601288", "农业银行", "国有大行"),
    ("601988", "中国银行", "国有大行"),
    ("601939", "建设银行", "国有大行"),
    ("601328", "交通银行", "国有大行"),
    ("601658", "邮储银行", "国有大行"),
    ("601628", "中国人寿", "国资险资"),
    ("601318", "中国平安", "险资权重"),
    ("601336", "新华保险", "国资险资"),
    ("601601", "中国太保", "国资险资"),
    ("600941", "中国移动", "中字头央企"),
    ("601857", "中国石油", "中字头央企"),
    ("600028", "中国石化", "中字头央企"),
    ("600900", "长江电力", "中字头央企"),
]


def _short_nt_holder_label(raw_name: str) -> str:
    """Shorten verbose official National Team / institutional holder names for readable UI display."""
    s = str(raw_name or "").strip()
    if "中央汇金投资" in s:
        return "中央汇金投资"
    if "中央汇金资产" in s:
        return "中央汇金资管"
    if "中国证券金融" in s:
        return "中国证金"
    if "国新投资" in s:
        return "国新投资"
    if "国新宏盛" in s:
        return "国新宏盛(国新系)"
    if "国新发展" in s:
        return "国新发展(国新系)"
    if "中国国新" in s:
        return "中国国新控股"
    if "北京诚通金控" in s:
        return "诚通金控(诚通系)"
    if "中国诚通" in s:
        return "中国诚通"
    if "国家集成电路产业投资基金二期" in s:
        return "国家大基金二期(芯片)"
    if "国家集成电路产业投资基金三期" in s:
        return "国家大基金三期(芯片)"
    if "国家集成电路产业投资基金" in s:
        return "国家大基金一期(芯片)"
    if "中国互联网投资基金" in s:
        return "中国互联网投资基金(网安)"
    if "鸿鹄志远" in s:
        return "鸿鹄志远(人寿+新华试点)"
    if "中国人寿保险" in s:
        return "中国人寿"
    if "新华人寿" in s:
        return "新华人寿"
    if "中国人民财产保险" in s or "中国人民保险" in s:
        return "中国人保"
    if "中国平安人寿" in s or "中国平安财产" in s:
        return "平安险资"
    if "中国太平洋" in s:
        return "太保险资"
    if "泰康人寿" in s:
        return "泰康人寿"
    if "基本养老保险基金" in s:
        return s.replace("基本养老保险基金", "养老金")
    if "全国社保基金" in s:
        return s.replace("全国社保基金", "社保")
    if "社保基金" in s:
        idx = s.find("社保基金")
        return s[idx:]
    return s[:16]


def _parse_holder_change(raw_chg: Any) -> tuple[str, float]:
    """Parse Eastmoney HOLD_NUM_CHANGE into (action_label, numeric_share_delta)."""
    s = str(raw_chg or "").strip()
    if not s or s == "不变":
        return "不变", 0.0
    if s == "新进":
        return "新进", 0.0
    try:
        v = float(s.replace(",", ""))
        if v > 0:
            return "增仓", v
        if v < 0:
            return "减仓", v
    except Exception:
        pass
    return "不变", 0.0


def _query_freeholders_em(
    sess: requests.Session,
    filter_expr: str,
    page_size: int = 500,
    max_pages: int = 10,
) -> list[dict[str, Any]]:
    """Query Eastmoney RPT_F10_EH_FREEHOLDERS across all pages without artificial row truncation."""
    eff_size = max(50, min(500, int(page_size or 500)))
    all_rows: list[dict[str, Any]] = []
    for page_no in range(1, max_pages + 1):
        try:
            r = sess.get(
                "https://datacenter-web.eastmoney.com/api/data/v1/get",
                params={
                    "reportName": "RPT_F10_EH_FREEHOLDERS",
                    "columns": (
                        "SECURITY_CODE,SECURITY_NAME_ABBR,HOLDER_NAME,HOLDER_TYPE,"
                        "HOLD_NUM,FREE_HOLDNUM_RATIO,HOLD_NUM_CHANGE,HOLDER_MARKET_CAP,END_DATE"
                    ),
                    "filter": filter_expr,
                    "pageSize": str(eff_size),
                    "pageNumber": str(page_no),
                    "sortColumns": "HOLDER_MARKET_CAP",
                    "sortTypes": "-1",
                },
                timeout=12,
            )
            res = r.json().get("result") or {}
            rows = res.get("data") or []
            if not rows:
                break
            all_rows.extend(rows)
            total_pages = int(res.get("pages") or 1)
            if page_no >= total_pages or len(rows) < eff_size:
                break
            time.sleep(0.05)
        except Exception:
            break
    return all_rows


def _bulk_fetch_board_tags_em(
    sess: requests.Session,
    fetcher: AShareFetcher,
    codes: list[str],
    date_yyyymmdd: str,
) -> dict[str, dict[str, Any]]:
    """Fast batch industry & precise-concept lookup via RPT_F10_CORETHEME_BOARDTYPE (hundreds of stocks in ~2s)."""
    if not codes:
        return {}
    cache_path = fetcher._day_cache_dir(date_yyyymmdd) / "bulk_board_tags.json"
    cached = fetcher._read_json_cache(cache_path)
    tag_map: dict[str, dict[str, Any]] = cached if isinstance(cached, dict) else {}

    # Also reuse any per-stock F10 concept cache files already on disk
    concepts_dir = fetcher._day_cache_dir(date_yyyymmdd) / "concepts"
    missing: list[str] = []
    for raw_c in codes:
        c = str(raw_c or "").zfill(6)
        if not c:
            continue
        if c in tag_map and tag_map[c].get("industry"):
            continue
        p_single = concepts_dir / f"{c}.json"
        if p_single.exists():
            sc = fetcher._read_json_cache(p_single)
            if isinstance(sc, dict) and sc.get("industry"):
                tag_map[c] = {
                    "industry": str(sc.get("industry") or "").strip(),
                    "concepts": [t for t in (sc.get("concepts") or []) if len(str(t)) <= 12][:3],
                }
                continue
        missing.append(c)

    missing = list(dict.fromkeys(missing))
    if not missing:
        return tag_map

    url = "https://datacenter-web.eastmoney.com/api/data/v1/get"
    # 1. Batch fetch primary industry (BOARD_RANK=1) in chunks of 160 codes
    for i in range(0, len(missing), 160):
        chunk = missing[i : i + 160]
        in_clause = ",".join(f'"{c}"' for c in chunk)
        try:
            r = sess.get(
                url,
                params={
                    "reportName": "RPT_F10_CORETHEME_BOARDTYPE",
                    "columns": "SECURITY_CODE,BOARD_NAME,BOARD_RANK",
                    "filter": f"(SECURITY_CODE in ({in_clause}))(BOARD_RANK=1)",
                    "pageSize": "500",
                    "pageNumber": "1",
                },
                timeout=10,
            )
            for row in ((r.json().get("result") or {}).get("data") or []):
                sc = str(row.get("SECURITY_CODE") or "").zfill(6)
                bn = str(row.get("BOARD_NAME") or "").strip()
                if sc and bn:
                    tag_map.setdefault(sc, {"industry": "", "concepts": []})["industry"] = bn
        except Exception:
            continue

    # 2. Batch fetch precise concepts (IS_PRECISE="1") in chunks of 42 codes (~350-420 rows per page)
    for i in range(0, len(missing), 42):
        chunk = missing[i : i + 42]
        in_clause = ",".join(f'"{c}"' for c in chunk)
        try:
            r = sess.get(
                url,
                params={
                    "reportName": "RPT_F10_CORETHEME_BOARDTYPE",
                    "columns": "SECURITY_CODE,BOARD_NAME,BOARD_RANK",
                    "filter": f'(SECURITY_CODE in ({in_clause}))(IS_PRECISE="1")',
                    "sortColumns": "SECURITY_CODE,BOARD_RANK",
                    "sortTypes": "1,1",
                    "pageSize": "500",
                    "pageNumber": "1",
                },
                timeout=10,
            )
            for row in ((r.json().get("result") or {}).get("data") or []):
                sc = str(row.get("SECURITY_CODE") or "").zfill(6)
                bn = str(row.get("BOARD_NAME") or "").strip()
                if not sc or not bn or len(bn) > 12:
                    continue
                rec = tag_map.setdefault(sc, {"industry": "", "concepts": []})
                if bn not in rec["concepts"] and len(rec["concepts"]) < 3:
                    rec["concepts"].append(bn)
        except Exception:
            continue

    fetcher._write_json_cache(cache_path, tag_map)
    return tag_map


def _fetch_national_team_radar(
    fetcher: AShareFetcher,
    date_yyyymmdd: str,
    etf_flows: dict[str, Any],
    heavyweights: dict[str, Any],
) -> dict[str, Any]:
    """Build dedicated National Team monitor:
    1) Daily Huijin/Guoxin broad-ETF sweep & State-bank/SOE weight guard;
    2) Quarterly official holdings across 5 camps:
       Huijin/CSF/Guoxin/Chengtong, National Big Funds (IC/Cyber), Social Security, Pension, State Insurers/Honghu.
    """
    date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
    res: dict[str, Any] = {
        "enabled": False,
        "trade_date": date_dash,
        "report_date": "",
        "broad_etf_guard": {},
        "weight_guard": {},
        "camps": [],
    }

    # 1A. Broad-based & Central-SOE ETF sweep signal (Huijin / Guoxin primary tool)
    broad_net = float(etf_flows.get("broad_net_yi") or 0.0)
    all_in = etf_flows.get("top_inflows") or []
    all_out = etf_flows.get("top_outflows") or []
    core_etf_in = [
        x for x in all_in
        if str(x.get("category", "")).startswith("宽基·") or "央企" in str(x.get("name", "")) or "红利" in str(x.get("name", ""))
    ][:6]
    core_etf_out = [
        x for x in all_out
        if str(x.get("category", "")).startswith("宽基·") or "央企" in str(x.get("name", ""))
    ][:4]
    max_single_in = max((float(x.get("net_inflow_yi") or 0.0) for x in core_etf_in), default=0.0)
    if broad_net >= 50.0 or max_single_in >= 30.0:
        etf_sig = "🛡️ 宽基ETF显著放量扫货护盘"
        etf_sig_level = "strong"
    elif broad_net >= 15.0:
        etf_sig = "📈 宽基ETF温和净申购托底"
        etf_sig_level = "positive"
    elif broad_net <= -30.0:
        etf_sig = "⚠️ 宽基ETF出现大额净赎回"
        etf_sig_level = "warn"
    else:
        etf_sig = "⚖️ 宽基ETF申赎总体平稳"
        etf_sig_level = "neutral"

    broad_etf_guard = {
        "enabled": bool(etf_flows.get("enabled")),
        "trade_date": etf_flows.get("trade_date") or date_dash,
        "prev_date": etf_flows.get("prev_date") or "",
        "broad_net_yi": broad_net,
        "signal_label": etf_sig,
        "signal_level": etf_sig_level,
        "broad_summary": etf_flows.get("broad_summary") or [],
        "core_inflows": core_etf_in,
        "core_outflows": core_etf_out,
    }

    # 1B. State-bank / State-insurer / Central-SOE heavyweight guard basket
    hw_by_code = {str(x.get("code", "")): x for x in (heavyweights.get("items") or [])}
    missing_codes = [c for c, _, _ in NATIONAL_TEAM_GUARD_BASKET if c not in hw_by_code]
    extra_quotes: dict[str, dict[str, float]] = {}
    extra_flows: dict[str, dict[str, Any]] = {}
    if missing_codes:
        is_latest = True
        try:
            latest_closed = fetcher.resolve_trade_date(None, require_closed=True)
            is_latest = date_yyyymmdd == latest_closed
        except Exception:
            pass
        if is_latest:
            syms = [f"sh{c}" if c.startswith(("6", "9")) else f"sz{c}" for c in missing_codes]
            try:
                rq = requests.get(
                    f"https://qt.gtimg.cn/q={','.join(syms)}",
                    headers={"User-Agent": "Mozilla/5.0"},
                    timeout=10,
                )
                rq.encoding = "gbk"
                for line in rq.text.splitlines():
                    if '="' not in line:
                        continue
                    parts = line.split('="', 1)[1].rstrip('";').split("~")
                    if len(parts) < 46:
                        continue
                    c = str(parts[2]).zfill(6)
                    extra_quotes[c] = {
                        "close_price": round(float(parts[3] or 0.0), 2),
                        "pct_chg": round(float(parts[32] or 0.0), 2),
                        "turnover_amount": round(float(parts[37] or 0.0) * 1e4, 2),
                    }
            except Exception:
                pass
        else:
            k_url = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"
            for c in missing_codes:
                sym = f"sh{c}" if c.startswith(("6", "9")) else f"sz{c}"
                try:
                    rk = requests.get(k_url, params={"param": f"{sym},day,,,30,qfq"}, timeout=8)
                    d_obj = (rk.json().get("data") or {}).get(sym) or {}
                    raw = d_obj.get("qfqday") or d_obj.get("day") or []
                    rows = [x for x in raw if len(x) >= 6 and str(x[0])[:10] <= date_dash]
                    if len(rows) >= 2 and str(rows[-1][0])[:10] == date_dash:
                        cl, pre = float(rows[-1][2]), float(rows[-2][2])
                        extra_quotes[c] = {
                            "close_price": round(cl, 2),
                            "pct_chg": round((cl - pre) / pre * 100.0, 2) if pre > 0 else 0.0,
                            "turnover_amount": round(float(rows[-1][5]) * 100.0 * cl, 2),
                        }
                except Exception:
                    continue
        try:
            extra_flows = fetcher.fetch_batch_fund_flow(missing_codes, date_yyyymmdd)
        except Exception:
            extra_flows = {}

    guard_items: list[dict[str, Any]] = []
    for code, name, group_lbl in NATIONAL_TEAM_GUARD_BASKET:
        if code in hw_by_code:
            h = hw_by_code[code]
            pct = float(h.get("pct_chg") or 0.0)
            cl = float(h.get("close_price") or 0.0)
            amt = float(h.get("turnover_amount") or 0.0)
            m_net = float(h.get("main_net_amount") or 0.0)
            m_5d = float(h.get("main_net_5d") or 0.0)
        else:
            q = extra_quotes.get(code) or {}
            ff = extra_flows.get(code) or {}
            ff_d = ff.get("day") or {}
            pct = float(q.get("pct_chg") or 0.0)
            cl = float(q.get("close_price") or 0.0)
            amt = float(q.get("turnover_amount") or 0.0)
            m_net = float(ff_d.get("main_net") or 0.0)
            m_5d = float(ff.get("main_net_5d") or 0.0)

        if pct >= 0.8 and m_net >= 5e7:
            g_sig = "🛡️ 权重拉升护盘"
        elif pct >= 0 and m_net > 0:
            g_sig = "📈 逆势/稳健托底"
        elif pct <= -1.2 and m_net <= -5e7:
            g_sig = "📉 权重回调承压"
        else:
            g_sig = "平稳运行"

        guard_items.append(
            {
                "code": code,
                "name": name,
                "group": group_lbl,
                "close_price": cl,
                "pct_chg": pct,
                "turnover_amount": amt,
                "main_net_amount": m_net,
                "main_net_5d": m_5d,
                "signal_tag": g_sig,
                "trade_date": date_dash,
            }
        )

    bank_items = [x for x in guard_items if x["group"] == "国有大行"]
    bank_avg_pct = round(sum(x["pct_chg"] for x in bank_items) / len(bank_items), 2) if bank_items else 0.0
    bank_main_yi = round(sum(x["main_net_amount"] for x in bank_items) / 1e8, 2)
    guard_up = sum(1 for x in guard_items if x["pct_chg"] > 0)
    guard_avg_pct = round(sum(x["pct_chg"] for x in guard_items) / len(guard_items), 2) if guard_items else 0.0
    guard_main_yi = round(sum(x["main_net_amount"] for x in guard_items) / 1e8, 2)

    if guard_up >= 9 and (guard_main_yi >= 3.0 or bank_avg_pct >= 0.3):
        w_sig = "🛡️ 银行/险资/中字头合力护盘托底"
        w_level = "strong"
    elif guard_up >= 7 or bank_avg_pct >= 0:
        w_sig = "📈 权重阵地偏稳有承接"
        w_level = "positive"
    else:
        w_sig = "📉 权重阵地同步回调整固"
        w_level = "neutral"

    weight_guard = {
        "enabled": bool(guard_items),
        "trade_date": date_dash,
        "up_count": guard_up,
        "total_count": len(guard_items),
        "avg_pct": guard_avg_pct,
        "main_net_yi": guard_main_yi,
        "bank_avg_pct": bank_avg_pct,
        "bank_main_yi": bank_main_yi,
        "signal_label": w_sig,
        "signal_level": w_level,
        "items": guard_items,
    }

    # 2. Quarterly official holdings across 5 National Team camps (RPT_F10_EH_FREEHOLDERS)
    sess = requests.Session()
    sess.headers.update({"User-Agent": "Mozilla/5.0", "Referer": "http://data.eastmoney.com/"})
    q_candidates = _latest_quarter_candidates(date_yyyymmdd)
    chosen_q = ""
    probe_huijin: list[dict[str, Any]] = []
    for qd in q_candidates:
        probe_huijin = _query_freeholders_em(
            sess,
            f"(END_DATE='{qd}')(HOLDER_NAME=\"中央汇金资产管理有限责任公司\")",
            page_size=500,
        )
        if probe_huijin:
            chosen_q = qd
            break

    camps_out: list[dict[str, Any]] = []
    if chosen_q:
        camp_specs: list[tuple[str, str, str, list[tuple[str, int]]]] = [
            (
                "huijin_guoxin",
                "🏛️ 汇金/证金/国新诚通",
                "中央汇金投资与资管、中国证金、国新投资/国新宏盛/国新发展及中国诚通/诚通金控最新流通重仓与新进增持（全量展示）",
                [
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"中央汇金投资有限责任公司\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"中央汇金资产管理有限责任公司\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"中国证券金融股份有限公司\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"国新投资有限公司\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"国新宏盛投资(北京)有限公司\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"国新发展投资管理有限公司\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"中国国新控股有限责任公司\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"中国诚通控股集团有限公司\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"北京诚通金控投资有限公司\")", 500),
                ],
            ),
            (
                "big_fund",
                "💾 国家大基金(芯片/网安)",
                "国家集成电路产业投资基金(一期/二期/三期)及中国互联网投资基金(网安大基金)最新官方重仓与变动（全量展示）",
                [
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"国家集成电路产业投资基金股份有限公司\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"华芯投资管理有限责任公司-国家集成电路产业投资基金二期股份有限公司\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"国家集成电路产业投资基金二期股份有限公司\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"国家集成电路产业投资基金三期股份有限公司\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"中国互联网投资基金(有限合伙)\")", 500),
                ],
            ),
            (
                "social_security",
                "🛡️ 全国社保基金",
                "全国社保基金各组合最新前十大流通重仓与新进/增仓标的（全量分页拉取，左侧价值与高成长风向标）",
                [
                    (f"(END_DATE='{chosen_q}')(HOLDER_TYPE=\"全国社保基金\")", 500),
                ],
            ),
            (
                "pension",
                "👴 基本养老金",
                "基本养老保险基金各组合最新前十大流通重仓与新进/增仓标的（全量分页拉取，稳健绝对收益长线资金）",
                [
                    (f"(END_DATE='{chosen_q}')(HOLDER_TYPE=\"基本养老基金\")", 500),
                ],
            ),
            (
                "state_insurance",
                "🏢 国资险资/鸿鹄基金",
                "鸿鹄志远长期改革试点基金(人寿+新华)及中国人寿/新华/人保/太保/平安等险资最新流通重仓（全量展示）",
                [
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"国丰兴华(北京)私募基金管理有限公司-鸿鹄志远(上海)私募投资基金有限公司\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"中国人寿保险股份有限公司-传统-普通保险产品-005L-CT001沪\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"新华人寿保险股份有限公司-分红-个人分红-018L-FH002沪\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"新华人寿保险股份有限公司-传统-普通保险产品-018L-CT001沪\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"中国人民财产保险股份有限公司-传统-普通保险产品-008C-CT001沪\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"中国太平洋人寿保险股份有限公司-传统-普通保险产品\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_NAME=\"中国平安人寿保险股份有限公司-传统-普通保险产品\")", 500),
                    (f"(END_DATE='{chosen_q}')(HOLDER_TYPE=\"保险公司\")", 500),
                ],
            ),
        ]

        raw_by_camp: dict[str, list[dict[str, Any]]] = {}
        all_nt_codes: list[str] = []

        for c_key, c_label, c_desc, queries in camp_specs:
            rows: list[dict[str, Any]] = []
            for flt, psz in queries:
                if c_key == "huijin_guoxin" and "中央汇金资产管理有限责任公司" in flt:
                    rows.extend(probe_huijin)
                else:
                    rows.extend(_query_freeholders_em(sess, flt, page_size=psz))
                    time.sleep(0.06)

            # Aggregate by stock code within this camp
            by_code: dict[str, dict[str, Any]] = {}
            for r in rows:
                code = str(r.get("SECURITY_CODE") or "").zfill(6)
                name = str(r.get("SECURITY_NAME_ABBR") or "").strip()
                if not code or not name or name.startswith(("ST", "*ST")):
                    continue
                h_short = _short_nt_holder_label(str(r.get("HOLDER_NAME") or ""))
                mv_yi = float(r.get("HOLDER_MARKET_CAP") or 0.0) / 1e8
                fr_pct = float(r.get("FREE_HOLDNUM_RATIO") or 0.0)
                act, delta_sh = _parse_holder_change(r.get("HOLD_NUM_CHANGE"))

                rec = by_code.get(code)
                if rec is None:
                    rec = {
                        "code": code,
                        "name": name,
                        "holders": [],
                        "hold_value_yi": 0.0,
                        "free_ratio_pct": 0.0,
                        "delta_shares": 0.0,
                        "actions": set(),
                        "is_honghu": False,
                        "report_date": str(r.get("END_DATE") or chosen_q)[:10],
                    }
                    by_code[code] = rec
                if h_short and h_short not in rec["holders"]:
                    rec["holders"].append(h_short)
                if "鸿鹄" in h_short:
                    rec["is_honghu"] = True
                rec["hold_value_yi"] += mv_yi
                rec["free_ratio_pct"] += fr_pct
                rec["delta_shares"] += delta_sh
                rec["actions"].add(act)

            parsed_list: list[dict[str, Any]] = []
            for rec in by_code.values():
                acts = rec["actions"]
                if "新进" in acts:
                    final_act = "新进"
                elif rec["delta_shares"] > 0 or ("增仓" in acts and "减仓" not in acts):
                    final_act = "增仓"
                elif rec["delta_shares"] < 0 or "减仓" in acts:
                    final_act = "减仓"
                else:
                    final_act = "不变"

                parsed_list.append(
                    {
                        "code": rec["code"],
                        "name": rec["name"],
                        "holders_text": "、".join(rec["holders"][:3]) + (f" 等{len(rec['holders'])}个" if len(rec["holders"]) > 3 else ""),
                        "holder_count": len(rec["holders"]),
                        "hold_value_yi": round(rec["hold_value_yi"], 2),
                        "free_ratio_pct": round(rec["free_ratio_pct"], 2),
                        "change_action": final_act,
                        "delta_shares_wan": round(rec["delta_shares"] / 1e4, 2),
                        "is_honghu": rec["is_honghu"],
                        "report_date": rec["report_date"],
                    }
                )

            # Keep 100% of all unique holdings without artificial 20-stock truncation
            if c_key == "state_insurance":
                picked = sorted(
                    parsed_list,
                    key=lambda x: (0 if x["is_honghu"] else 1, -x["hold_value_yi"]),
                )
            elif c_key == "big_fund":
                picked = sorted(
                    parsed_list,
                    key=lambda x: (0 if "互联网" in x["holders_text"] else 1, -x["hold_value_yi"]),
                )
            else:
                picked = sorted(parsed_list, key=lambda x: -x["hold_value_yi"])

            raw_by_camp[c_key] = picked
            all_nt_codes.extend(x["code"] for x in picked)

        uniq_nt = list(dict.fromkeys(all_nt_codes))
        nt_cmap = _bulk_fetch_board_tags_em(sess, fetcher, uniq_nt, date_yyyymmdd)

        for c_key, c_label, c_desc, _ in camp_specs:
            picked = raw_by_camp.get(c_key) or []
            for x in picked:
                ci = nt_cmap.get(x["code"]) or {}
                x["industry"] = str(ci.get("industry") or "").strip()
                x["concepts"] = [t for t in (ci.get("concepts") or []) if len(t) <= 12][:3]
                x.pop("is_honghu", None)
            add_cnt = sum(1 for x in picked if x["change_action"] in ("新进", "增仓"))
            cut_cnt = sum(1 for x in picked if x["change_action"] == "减仓")
            camps_out.append(
                {
                    "key": c_key,
                    "label": c_label,
                    "desc": c_desc,
                    "report_date": chosen_q,
                    "total_count": len(picked),
                    "add_count": add_cnt,
                    "cut_count": cut_cnt,
                    "items": picked,
                }
            )

    res.update(
        {
            "enabled": bool(broad_etf_guard.get("enabled") or weight_guard.get("enabled") or any(c["items"] for c in camps_out)),
            "report_date": chosen_q,
            "broad_etf_guard": broad_etf_guard,
            "weight_guard": weight_guard,
            "camps": camps_out,
        }
    )
    return res


def fetch_big_money_radar(fetcher: AShareFetcher, date_yyyymmdd: str) -> dict[str, Any]:
    """Orchestrate ETF daily flows, CSI300 heavyweight moves, institutional holdings & National Team radar."""
    cache_path = fetcher._day_cache_dir(date_yyyymmdd) / "big_money_radar_v3.json"
    cached = fetcher._read_json_cache(cache_path)
    if cached is not None and isinstance(cached, dict) and cached.get("enabled") and (cached.get("national_team") or {}).get("enabled"):
        return cached

    etf_flows = _fetch_etf_daily_flows(date_yyyymmdd)
    heavyweights = _fetch_heavyweight_moves(fetcher, date_yyyymmdd)
    inst_holdings = _fetch_institutional_holdings(fetcher, date_yyyymmdd)
    national_team = _fetch_national_team_radar(fetcher, date_yyyymmdd, etf_flows, heavyweights)

    payload = {
        "enabled": bool(
            etf_flows.get("enabled")
            or heavyweights.get("enabled")
            or inst_holdings.get("enabled")
            or national_team.get("enabled")
        ),
        "trade_date": f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}",
        "etf_flows": etf_flows,
        "heavyweights": heavyweights,
        "institutional_holdings": inst_holdings,
        "national_team": national_team,
    }
    if payload["enabled"]:
        fetcher._write_json_cache(cache_path, payload)
    return payload
