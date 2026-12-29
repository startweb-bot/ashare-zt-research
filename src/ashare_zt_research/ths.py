"""Tonghuashun (同花顺) zero-key cross-validation engine (Eastmoney × Tonghuashun).

Uses zero-key public Tonghuashun endpoints via AkShare:
  - stock_fund_flow_concept_ths(symbol="即时"): 387 concept boards (pct_chg, inflow, outflow, net, 领涨股)
  - stock_fund_flow_industry_ths(symbol="即时"): ~90 industry boards (pct_chg, net, 领涨股)
  - stock_board_concept_summary_ths(): recent concept driver events (概念名称 / 驱动事件)

Also reserves an optional THS_API_KEY environment hook for future official Financial-API upgrades.
"""

from __future__ import annotations

import os
import re
from typing import Any

from .models import StockZTDetail, ThemeCluster

# Common Eastmoney -> Tonghuashun concept/industry name bridges
EM_TO_THS_ALIASES: dict[str, list[str]] = {
    "锂电池概念": ["锂电池", "电池", "固态电池", "能源金属"],
    "电池技术": ["固态电池", "电池", "锂电池"],
    "量子科技": ["量子科技", "量子计算"],
    "电商概念": ["互联网电商", "跨境电商", "电子商务"],
    "数据要素": ["数据要素", "数字经济", "数据确权"],
    "3D打印": ["3D打印", "增材制造"],
    "央国企改革": ["国企改革", "中字头股票", "同花顺中特估100"],
    "海南自贸": ["海南自贸区", "免税店"],
    "深圳特区": ["深圳国企改革", "粤港澳大湾区"],
    "核能核电": ["核电", "可控核聚变"],
    "商业航天": ["商业航天", "卫星导航"],
    "低空经济": ["低空经济", "飞行汽车(eVTOL)"],
    "人形机器人": ["人形机器人", "机器人概念"],
    "算力与AI芯片": ["算力租赁", "东数西算(算力)", "半导体"],
    "人工智能": ["人工智能", "AIGC概念", "AI应用"],
    "医药生物": ["化学制药", "生物制品", "创新药", "中药"],
    "半导体": ["半导体", "芯片概念", "先进封装"],
    "稀土永磁": ["稀土永磁", "小金属概念"],
    "信创与网络安全": ["网络安全", "信创", "国产软件"],
}


def _norm_stock_name(name: str) -> str:
    s = str(name or "").strip().upper()
    s = s.replace("Ａ", "A").replace("Ｂ", "B").replace(" ", "")
    return s


def _norm_board_name(name: str) -> str:
    s = str(name or "").strip()
    s = re.sub(r"\([^)]*\)|（[^）]*）", "", s)
    for suf in ("概念股", "概念", "板块", "题材", "主题", "行业", "产业链"):
        if len(s) > len(suf) + 1 and s.endswith(suf):
            s = s[: -len(suf)]
    return s.strip()


def _match_ths_board(
    em_name: str,
    cluster_stock_names: set[str],
    all_boards: list[dict[str, Any]],
    by_norm: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    if not em_name or em_name == "独立/公告题材":
        return None
    norm = _norm_board_name(em_name)
    if norm in by_norm:
        return by_norm[norm]

    # Alias lookup
    for alias in EM_TO_THS_ALIASES.get(em_name, []):
        an = _norm_board_name(alias)
        if an in by_norm:
            return by_norm[an]

    # Substring match (prefer shortest / closest board name)
    candidates: list[dict[str, Any]] = []
    if len(norm) >= 2:
        for b in all_boards:
            bn = b["_norm"]
            if len(bn) >= 2 and (norm in bn or bn in norm):
                candidates.append(b)
    if candidates:
        candidates.sort(
            key=lambda b: (
                0 if _norm_stock_name(b.get("leader", "")) in cluster_stock_names else 1,
                abs(len(b["_norm"]) - len(norm)),
                -(b.get("net_yi") or 0.0),
            )
        )
        return candidates[0]

    # Fallback: if any stock in this cluster is officially crowned 领涨股 of a THS concept board
    led_cands = [
        b for b in all_boards if b.get("kind") == "concept" and _norm_stock_name(b.get("leader", "")) in cluster_stock_names
    ]
    if led_cands:
        led_cands.sort(key=lambda b: (-(b.get("net_yi") or 0.0), -(b.get("pct_chg") or 0.0)))
        return led_cands[0]
    return None


def apply_ths_cross_validation(
    zt_stocks: list[StockZTDetail],
    theme_clusters: list[ThemeCluster],
    ths_raw: dict[str, Any] | None,
    fuyao_raw: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Cross-validate Eastmoney themes & ZT stocks against Tonghuashun boards & optional Fuyao API."""
    api_key_set = bool((os.environ.get("FUYAO_API_KEY") or os.environ.get("THS_API_KEY") or "").strip())
    fuyao = fuyao_raw or {}
    f_enabled = bool(fuyao.get("enabled"))
    f_status = str(fuyao.get("status") or ("no_key" if not api_key_set else "disabled"))
    f_zt_map = fuyao.get("limit_up_map") or {}
    f_hot_map = fuyao.get("hot_map") or {}
    f_mon_map = fuyao.get("monitor_map") or {}
    f_errors = fuyao.get("errors") or []

    # 0. Apply official Fuyao enrichment (works even if zero-key snapshot was skipped on historical date)
    f_reason_hits = 0
    f_hot_hits = 0
    f_mon_hits = 0
    if f_enabled:
        for s in zt_stocks:
            fz = f_zt_map.get(s.code)
            if fz:
                reason = str(fz.get("reason") or "").strip()
                if reason:
                    s.fuyao_zt_reason = reason
                    f_reason_hits += 1
                s.fuyao_max_seal_money = float(fz.get("max_seal_money") or 0.0)
            fh = f_hot_map.get(s.code)
            if fh and int(fh.get("rank") or 0) > 0:
                s.fuyao_hot_rank = int(fh["rank"])
                s.fuyao_hot_rank_change = fh.get("rank_change")
                f_hot_hits += 1
            fm = f_mon_map.get(s.code)
            if fm:
                s.fuyao_monitor_label = str(fm.get("label") or "重点监控")
                s.fuyao_monitor_period = str(fm.get("period") or "")
                f_mon_hits += 1
                # Upgrade控异动 stage with official exchange monitoring confirmation (preserve up/down severe_direction)
                s.anomaly_control_stage = "已触严重异动"
                if not getattr(s, "severe_direction", ""):
                    s.severe_direction = "up" if getattr(s, "dev_10d_pct", 0.0) >= 45.0 else "down"
                s.anomaly_warning = getattr(s, "severe_direction", "up") != "down"
                if getattr(s, "severe_direction", "") == "down":
                    s.next_day_safe_gain_pct = None
                prefix = f"【同花顺官方监控名单：{s.fuyao_monitor_label}" + (
                    f" ({s.fuyao_monitor_period})" if s.fuyao_monitor_period else ""
                ) + "】"
                if prefix not in s.anomaly_control_note:
                    s.anomaly_control_note = prefix + s.anomaly_control_note

    raw = ths_raw or {}
    concepts = raw.get("concepts") or []
    industries = raw.get("industries") or []
    drivers_raw = raw.get("drivers") or []

    fuyao_meta = {
        "fuyao_enabled": f_enabled,
        "fuyao_status": f_status,
        "fuyao_reason_hits": f_reason_hits,
        "fuyao_hot_hits": f_hot_hits,
        "fuyao_monitor_hits": f_mon_hits,
        "fuyao_monitor_total": len(f_mon_map),
        "fuyao_errors": f_errors[:5],
    }

    if not concepts and not industries:
        return {
            "enabled": False,
            "api_key_configured": api_key_set,
            "concept_count": 0,
            "industry_count": 0,
            "led_zt_count": 0,
            "top_inflow_concepts": [],
            "top_gain_concepts": [],
            "top_inflow_industries": [],
            **fuyao_meta,
        }

    # Build concept driver lookup
    driver_map: dict[str, str] = {}
    for d in drivers_raw:
        cname = str(d.get("name") or "").strip()
        ev = str(d.get("event") or "").strip()
        if cname and ev:
            driver_map[_norm_board_name(cname)] = ev

    all_boards: list[dict[str, Any]] = []
    by_norm: dict[str, dict[str, Any]] = {}
    leader_to_boards: dict[str, list[dict[str, Any]]] = {}

    for kind, src_list in (("concept", concepts), ("industry", industries)):
        for item in src_list:
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            norm = _norm_board_name(name)
            rec = {
                "kind": kind,
                "name": name,
                "_norm": norm,
                "pct_chg": round(float(item.get("pct_chg") or 0.0), 2),
                "inflow_yi": round(float(item.get("inflow_yi") or 0.0), 2),
                "outflow_yi": round(float(item.get("outflow_yi") or 0.0), 2),
                "net_yi": round(float(item.get("net_yi") or 0.0), 2),
                "company_count": int(item.get("company_count") or 0),
                "leader": str(item.get("leader") or "").strip(),
                "leader_pct": round(float(item.get("leader_pct") or 0.0), 2),
                "driver": driver_map.get(norm, ""),
            }
            all_boards.append(rec)
            # Prefer concept over industry when names collide
            if norm not in by_norm or kind == "concept":
                by_norm[norm] = rec
            ln = _norm_stock_name(rec["leader"])
            if ln and ln != "--":
                leader_to_boards.setdefault(ln, []).append(rec)

    # 1. Cross-validate ThemeClusters
    cluster_match_map: dict[str, dict[str, Any]] = {}
    for cl in theme_clusters:
        cl_names = {_norm_stock_name(s.name) for s in cl.stocks}
        matched = _match_ths_board(cl.theme, cl_names, all_boards, by_norm)
        if not matched:
            continue
        cluster_match_map[cl.theme] = matched
        cl.ths_board_name = matched["name"]
        cl.ths_pct_chg = matched["pct_chg"]
        cl.ths_net_inflow = matched["net_yi"]
        cl.ths_leader_stock = matched["leader"]
        cl.ths_driver_event = matched["driver"]

        leader_in_cluster = _norm_stock_name(matched["leader"]) in cl_names
        if matched["net_yi"] > 0 and (matched["pct_chg"] >= 0 or leader_in_cluster):
            cl.ths_cross_verdict = "双源强共振"
        elif leader_in_cluster or matched["pct_chg"] >= 0.5:
            cl.ths_cross_verdict = "同花顺领涨印证"
        elif matched["net_yi"] > 0:
            cl.ths_cross_verdict = "板块资金净入"
        else:
            cl.ths_cross_verdict = "板块分歧流出"

    # 2. Cross-validate individual StockZTDetail
    led_zt_count = 0
    for s in zt_stocks:
        sn = _norm_stock_name(s.name)
        led_list = leader_to_boards.get(sn) or []
        if led_list:
            led_zt_count += 1
            led_list.sort(key=lambda b: (0 if b["kind"] == "concept" else 1, -b["net_yi"], -b["pct_chg"]))
            s.ths_led_boards = list(dict.fromkeys(b["name"] for b in led_list))[:5]

        # Choose reference THS board: cluster match -> first led board -> industry match
        ref_board = cluster_match_map.get(s.primary_theme)
        if ref_board is None and led_list:
            ref_board = led_list[0]
        if ref_board is None and s.industry:
            ref_board = _match_ths_board(s.industry, {sn}, all_boards, by_norm)

        if ref_board is not None:
            s.ths_board_name = ref_board["name"]
            s.ths_board_pct_chg = ref_board["pct_chg"]
            s.ths_board_net_yi = ref_board["net_yi"]

        if s.ths_led_boards and (ref_board is not None and ref_board["net_yi"] > 0):
            s.ths_cross_verdict = "同花顺领涨+净入"
        elif s.ths_led_boards:
            s.ths_cross_verdict = "同花顺板块领涨股"
        elif ref_board is not None and ref_board["net_yi"] > 0 and ref_board["pct_chg"] >= 0:
            s.ths_cross_verdict = "双源资金共振"
        elif ref_board is not None and ref_board["net_yi"] < -5.0 and ref_board["pct_chg"] < -0.5:
            s.ths_cross_verdict = "板块分歧流出"

    def _clean_board(b: dict[str, Any]) -> dict[str, Any]:
        return {
            "name": b["name"],
            "pct_chg": b["pct_chg"],
            "net_yi": b["net_yi"],
            "inflow_yi": b["inflow_yi"],
            "company_count": b["company_count"],
            "leader": b["leader"],
            "leader_pct": b["leader_pct"],
            "driver": b["driver"],
        }

    concept_recs = [b for b in all_boards if b["kind"] == "concept"]
    ind_recs = [b for b in all_boards if b["kind"] == "industry"]

    top_inflow_concepts = [_clean_board(b) for b in sorted(concept_recs, key=lambda x: -x["net_yi"])[:8]]
    top_gain_concepts = [_clean_board(b) for b in sorted(concept_recs, key=lambda x: -x["pct_chg"])[:8]]
    top_inflow_industries = [_clean_board(b) for b in sorted(ind_recs, key=lambda x: -x["net_yi"])[:6]]

    return {
        "enabled": True,
        "api_key_configured": api_key_set,
        "concept_count": len(concept_recs),
        "industry_count": len(ind_recs),
        "led_zt_count": led_zt_count,
        "top_inflow_concepts": top_inflow_concepts,
        "top_gain_concepts": top_gain_concepts,
        "top_inflow_industries": top_inflow_industries,
        **fuyao_meta,
    }
