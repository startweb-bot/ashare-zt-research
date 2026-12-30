"""Multi-module omni-angle stock synthesis engine ('全维多模块共振·综合严选').

Cross-validates every candidate across all research modules in the report:
  1. 涨停盘口与多因子潜力 (首封/封单/换手/连板卡位/控异动安全垫/F10股东解禁减持排雷)
  2. 全市场高占比资金抢筹 (主力净入÷流通市值 + 主力净入÷成交额 + 近5日连续吸筹)
  3. 全市场四线合一/三线合一 (MA5/10/20/60 粘合放量突破、倍量/巨量起爆、一阳穿线)
  4. 弱势板块逆势抗跌 ('该弱不弱即为强' 逆势突围与资金托盘)
  5. 题材主线 × 同花顺双源印证 × 国家政策催化 (主线集群规模、双源强共振、官方领涨、S/A级政策)
  6. 龙虎榜席位与机构底仓校验 (机构净买、顶级格局/接力游资加分；严格排雷拉萨接盘、一日游独食、大额解禁/减持与严重异动红线)

Outputs three actionable, non-bluechip high-elasticity pools for the Overview first screen:
  - 涨停主升·多维共振核心 (Limit-up leaders with multi-module confirmation & clean risk profile)
  - 未涨停起爆·突破共振精选 (Non-limit-up active breakouts >= +4.0% with capital + MA/resilience resonance)
  - 低位潜伏·暗吸蓄势精选 (Non-limit-up mild-gain < +4.0% stealth accumulation with multi-module support)
"""

from __future__ import annotations

import math
from typing import Any

from .capital_inflow import is_bluechip_stock


OMNI_BUCKETS = (
    ("zt_core", "🔥 涨停主升·多维共振核心", "已封板且同时获高占比资金、均线突破、主线政策或机构/格局游资多重印证，已剔除解禁/减持/严重异动/拉萨接盘雷"),
    ("breakout_surge", "⚡ 未涨停起爆·突破共振精选", "尚未涨停（涨幅≥+4%），但同时命中高占比大资金抢筹 + 四线/三线放量突破或逆势突围、机构净买"),
    ("stealth_accum", "🧲 低位潜伏·暗吸蓄势精选", "涨幅温和（<+4%不追高），股价未大动但大资金高占流比暗中吃货，叠加均线粘合穿线或弱市逆势抗跌托盘"),
)


def _fmt_yi_wan(val: float) -> str:
    v = abs(float(val or 0.0))
    sign = "-" if float(val or 0.0) < 0 else ""
    if v >= 1e8:
        return f"{sign}{v / 1e8:.2f}亿"
    if v >= 1e4:
        return f"{sign}{v / 1e4:.0f}万"
    return f"{sign}{v:.0f}元"


def build_omni_resonance_picks(
    zt_stocks: list[Any],
    capital_inflow_radar: dict[str, Any] | None,
    market_ma_stocks: list[Any],
    counter_trend_resisters: dict[str, Any] | None,
    lhb_stocks: list[Any],
    theme_clusters: list[Any],
    policy_signals: list[Any],
    big_money_radar: dict[str, Any] | None = None,
    fundamentals_map: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Synthesize top high-conviction picks across all modules with strict risk filtering."""
    f_map = fundamentals_map or {}
    zt_by_code = {s.code: s for s in (zt_stocks or [])}
    ci_by_code = {
        str(x.get("code") or "").zfill(6): x
        for x in ((capital_inflow_radar or {}).get("items") or [])
        if x.get("code")
    }
    ma_by_code = {m.code: m for m in (market_ma_stocks or [])}
    ct_by_code = {
        str(x.get("code") or "").zfill(6): x
        for x in ((counter_trend_resisters or {}).get("items") or [])
        if x.get("code")
    }
    lhb_by_code = {x.code: x for x in (lhb_stocks or [])}

    # Index strong themes (top clusters / dual-source resonance)
    strong_theme_map: dict[str, Any] = {}
    for cl in theme_clusters or []:
        if cl.count >= 2 or cl.ths_cross_verdict in ("双源强共振", "同花顺领涨+净入", "双源资金共振"):
            for s in cl.stocks:
                if s.code not in strong_theme_map:
                    strong_theme_map[s.code] = cl

    # Index policy-backed ZT stocks & policy-backed sectors
    policy_by_zt_code: dict[str, list[str]] = {}
    policy_sectors: dict[str, str] = {}
    for sig in policy_signals or []:
        policy_sectors[sig.sector] = sig.top_level
        for c in sig.matched_zt_codes or []:
            policy_by_zt_code.setdefault(c, []).append(sig.sector)

    # Index quarterly institutional / National Team backing
    inst_backing_by_code: dict[str, list[str]] = {}
    bm = big_money_radar or {}
    for camp in ((bm.get("national_team") or {}).get("camps") or []):
        lbl = str(camp.get("label") or "国家队")
        for it in camp.get("items") or []:
            c = str(it.get("code") or "").zfill(6)
            if c:
                inst_backing_by_code.setdefault(c, []).append(lbl)
    for grp in ((bm.get("institutional_holdings") or {}).get("groups") or []):
        lbl = str(grp.get("label") or "机构重仓")
        for it in grp.get("items") or []:
            c = str(it.get("code") or "").zfill(6)
            if c and lbl not in inst_backing_by_code.get(c, []):
                inst_backing_by_code.setdefault(c, []).append(lbl)

    candidate_codes = (
        set(zt_by_code.keys())
        | set(ci_by_code.keys())
        | set(ma_by_code.keys())
        | set(ct_by_code.keys())
    )

    evaluated: list[dict[str, Any]] = []
    excluded_risk_count = 0

    for code in candidate_codes:
        z = zt_by_code.get(code)
        ci = ci_by_code.get(code)
        ma = ma_by_code.get(code)
        ct = ct_by_code.get(code)
        lhb = lhb_by_code.get(code)

        # Basic metadata resolution
        name = (
            (z.name if z else "")
            or (ci.get("name") if ci else "")
            or (ma.name if ma else "")
            or (ct.get("name") if ct else "")
        )
        if not name or any(bad in name.upper() for bad in ("ST", "退")):
            continue

        board_type = (
            (z.board_type if z else "")
            or (ci.get("board_type") if ci else "")
            or (ma.board_type if ma else "")
            or (ct.get("board_type") if ct else "主板")
        )
        industry = (
            (z.industry if z else "")
            or (ci.get("industry") if ci else "")
            or (ma.industry if ma else "")
            or (ct.get("industry") if ct else "")
        )
        sub_industry = (
            (ci.get("sub_industry") if ci else "")
            or (ma.sub_industry if ma else "")
            or (ct.get("sub_industry") if ct else "")
        )
        concepts = list(
            (z.concepts if z and z.concepts else None)
            or (ci.get("concepts") if ci and ci.get("concepts") else None)
            or (ma.concepts if ma and ma.concepts else None)
            or (ct.get("concepts") if ct and ct.get("concepts") else [])
        )[:4]

        close_price = float(
            (z.close_price if z else 0.0)
            or (ci.get("close_price") if ci else 0.0)
            or (ma.close_price if ma else 0.0)
            or (ct.get("close_price") if ct else 0.0)
        )
        pct_chg = float(
            z.pct_chg
            if z
            else (
                ci.get("pct_chg")
                if ci is not None
                else (ma.pct_chg if ma else (ct.get("pct_chg") if ct else 0.0))
            )
        )
        turnover_amount = float(
            (z.turnover_amount if z else 0.0)
            or (ci.get("turnover_amount") if ci else 0.0)
            or (ma.turnover_amount if ma else 0.0)
            or (ct.get("turnover_amount") if ct else 0.0)
        )
        turnover_rate = float(
            (z.turnover_rate if z else 0.0)
            or (ci.get("turnover_rate") if ci else 0.0)
            or (ma.turnover_rate if ma else 0.0)
            or (ct.get("turnover_rate") if ct else 0.0)
        )
        circulating_mv = float(
            (z.circulating_mv if z else 0.0)
            or (ci.get("circulating_mv") if ci else 0.0)
            or (ma.circulating_mv if ma else 0.0)
            or (ct.get("circulating_mv") if ct else 0.0)
        )

        # 1. Hard Exclusions: Blue-chips & major risk landmines
        if (ci and ci.get("is_bluechip")) or is_bluechip_stock(industry, sub_industry, circulating_mv):
            continue
        if turnover_amount < 6e7:
            continue

        if z:
            # Hard risk filters on limit-up stocks
            if z.unlock_warning or z.reduce_warning or z.anomaly_control_stage == "已触严重异动":
                excluded_risk_count += 1
                continue
            if z.potential_tier == "风险警示":
                excluded_risk_count += 1
                continue
            if z.flow_source == "sina" and z.main_net_amount < -2e7:
                excluded_risk_count += 1
                continue
            if z.consecutive_boards >= 6:
                # Pure high-altitude emotion gamble (>5 boards) excluded from safe omni-picks
                excluded_risk_count += 1
                continue

        if lhb:
            verdict = str(lhb.chip_verdict or "")
            if lhb.lasa_buy_ratio_pct >= 30.0 or "散户接盘" in verdict or "一日游席位主买" in verdict:
                excluded_risk_count += 1
                continue
            if lhb.lhb_net_amount < -4e7 and lhb.inst_net_amount <= 0:
                excluded_risk_count += 1
                continue

        if ci and ci.get("t1_verdict_code") == "high_dump_risk" and float(ci.get("t1_dump_risk_score") or 0.0) >= 48.0:
            # Exclude severe T+1 bull-trap / dump-risk stocks (e.g. failed limit-up blow-outs or deep upper-shadow traps)
            excluded_risk_count += 1
            continue

        f_prof = f_map.get(code) or {}
        if bool(f_prof.get("st_risk_flag")):
            # Hard-exclude financial delisting *ST redline stocks (annualized revenue <3亿 main / <1亿 20cm + loss, or BPS<=0)
            excluded_risk_count += 1
            continue

        # 2. Multi-Dimension Evidence Collection & Scoring
        dims: list[str] = []
        tags: list[dict[str, str]] = []  # {text, tone: up/blue/purple/amber/gray}
        reasons: list[str] = []
        score = 0.0

        is_zt = z is not None

        # Dimension A: High-Ratio Capital Inflow (资金高占比抢筹)
        mv_pct = float(ci.get("main_net_mv_pct") or 0.0) if ci else (
            round(z.main_net_amount / z.circulating_mv * 100.0, 2)
            if (z and z.flow_source == "sina" and z.main_net_amount > 0 and z.circulating_mv > 0)
            else 0.0
        )
        amt_pct = float(ci.get("main_net_pct") or 0.0) if ci else (
            float(z.main_net_pct or 0.0) if (z and z.flow_source == "sina") else 0.0
        )
        main_net = float(ci.get("main_net_amount") or 0.0) if ci else (
            float(z.main_net_amount or 0.0) if (z and z.flow_source == "sina") else 0.0
        )
        pos_5d = int((ci.get("pos_days_5d") if ci else (getattr(z, "pos_flow_days_5d", 0) if z else 0)) or 0)
        main_5d = float((ci.get("main_net_5d") if ci else (getattr(z, "main_net_5d", 0.0) if z else 0.0)) or 0.0)

        if ci or (mv_pct >= 0.8 and amt_pct >= 15.0 and main_net >= 2e7):
            dims.append("资金抢筹")
            cap_pts = min(30.0, 12.0 + mv_pct * 3.2 + max(0.0, amt_pct - 10.0) * 0.25)
            score += cap_pts
            tags.append({"text": f"💰占流{mv_pct:.2f}%·净占{amt_pct:.0f}%", "tone": "up"})
            reasons.append(f"主力净入+{_fmt_yi_wan(main_net)}(吃掉流通盘{mv_pct:.2f}%/净占{amt_pct:.1f}%)")
            if pos_5d >= 3 and main_5d > main_net * 0.85:
                score += 4.5
                tags.append({"text": f"📈5日{pos_5d}天净入", "tone": "blue"})
            if ci:
                ci_v = str(ci.get("t1_verdict_code") or "")
                if ci_v == "high_potential":
                    score += 4.0
                elif ci_v == "high_dump_risk":
                    score -= 11.5
                    tags.insert(0, {"text": "⚠️防次日兑现抛压", "tone": "amber"})

        # Dimension B: MA4 / MA3 Convergence & Breakout (四线/三线合一)
        ma_stage = (
            (ma.ma_align_stage if ma else "")
            or (z.ma_align_stage if z and z.ma_align_stage != "未粘合" else "")
            or (ci.get("ma_align_stage") if ci else "")
            or (ct.get("ma_align_stage") if ct else "")
        )
        vol_tag = (ma.volume_surge_tag if ma else (z.volume_surge_tag if z else "")) or ""
        vol_r5 = float(ma.vol_ratio_5d if ma else (z.vol_ratio_5d if z else 1.0))
        pierce = bool(ma.pierce_lines if ma else (z.pierce_4_lines or z.pierce_3_lines if z else False))
        if ma_stage and ma_stage != "未粘合":
            dims.append("均线合一")
            if ma_stage == "四线合一·刚突破":
                score += 24.0
                tags.append({"text": "🧲四线突破", "tone": "up"})
            elif ma_stage == "三线合一·刚突破":
                score += 19.5
                tags.append({"text": "🧲三线突破", "tone": "purple"})
            elif ma_stage == "四线合一·紧密粘合":
                score += 18.0
                tags.append({"text": "🧲四线粘合", "tone": "purple"})
            else:
                score += 14.0
                tags.append({"text": "🧲三线粘合", "tone": "blue"})
            v_desc = f"+{vol_tag}({vol_r5:.1f}x)" if vol_tag else ""
            p_desc = "+一阳穿线" if pierce else ""
            reasons.append(f"技术形态{ma_stage}{v_desc}{p_desc}")
            if vol_tag in ("巨量起爆", "倍量放量"):
                score += 4.0

        # Dimension C: Weak-Sector Counter-Trend Resilience (该弱不弱即为强)
        if ct:
            dims.append("逆势抗跌")
            ex = float(ct.get("excess_pct") or 0.0)
            ws = str(ct.get("weak_sector") or "")
            score += min(18.0, 10.0 + ex * 1.2)
            tags.append({"text": f"🛡️逆势+{ex:.1f}%", "tone": "blue"})
            reasons.append(f"在弱势{ws}板块中逆势跑赢+{ex:.1f}%")

        # Dimension D: Dragon-Tiger List Institutional / Top Hot-Money Confirmation (龙虎榜机构/格局游资)
        quant_dominated = False
        if lhb:
            verdict = str(lhb.chip_verdict or "")
            hps = lhb.hot_money_profiles or []
            top_hot_names = [
                h.get("tag") for h in hps if h.get("style_type") in ("顶级格局游资", "龙头接力游资")
            ]
            if lhb.inst_net_amount >= 1.5e7 or "机构" in verdict:
                dims.append("龙虎榜机构")
                score += min(25.0, 15.5 + max(0.0, lhb.inst_net_amount) / 1.5e7 * 2.4)
                tags.append({"text": f"🏛️机构净买+{_fmt_yi_wan(max(lhb.inst_net_amount, lhb.lhb_net_amount))}", "tone": "up"})
                reasons.append(f"龙虎榜{verdict}(机构净买+{_fmt_yi_wan(lhb.inst_net_amount)})")
            elif top_hot_names:
                dims.append("格局游资")
                score += 15.0
                hm_lbl = "·".join(str(x) for x in top_hot_names[:2])
                tags.append({"text": f"👑{hm_lbl}", "tone": "up"})
                reasons.append(f"获知名格局/接力游资({hm_lbl})主封")
            elif lhb.north_net_amount >= 1.5e7:
                dims.append("北向净买")
                score += 11.0
                tags.append({"text": f"🌏北向+{_fmt_yi_wan(lhb.north_net_amount)}", "tone": "blue"})
            if "量化" in verdict and lhb.inst_net_amount < 1.5e7:
                quant_dominated = True
                score -= 10.0
                tags.insert(0, {"text": "🤖量化博弈(防做T)", "tone": "amber"})

        # Dimension E: Core Theme Cluster / THS Dual-Source Leader / State Policy Resonance
        cl = strong_theme_map.get(code)
        pol_hits = policy_by_zt_code.get(code) or []
        if not pol_hits and industry and industry in policy_sectors:
            pol_hits = [industry]

        theme_pol_hit = False
        if z and (cl or z.ths_led_boards):
            theme_pol_hit = True
            t_pts = 0.0
            if cl:
                t_pts += min(12.0, 5.0 + cl.count * 1.1)
                if cl.ths_cross_verdict in ("双源强共振", "同花顺领涨+净入"):
                    t_pts += 4.5
                tags.append({"text": f"🔥主线:{cl.theme}({cl.count}只)", "tone": "blue"})
                reasons.append(f"属当日核心主线「{cl.theme}」({cl.ths_cross_verdict or f'梯队{cl.count}只'})")
            if z.ths_led_boards:
                t_pts += 4.0
                tags.append({"text": f"🏆同花顺领涨", "tone": "up"})
            score += t_pts

        if pol_hits:
            theme_pol_hit = True
            score += 6.0
            tags.append({"text": f"📜政策:{pol_hits[0]}", "tone": "amber"})
            if not cl:
                reasons.append(f"受益当期「{pol_hits[0]}」政策催化")

        if theme_pol_hit:
            dims.append("主线/政策")

        # Dimension F: ZT Board Quality & Institutional Quarterly Backing
        if z:
            dims.append("涨停动能")
            # Reward strong early/clean seal & healthy 1-3 board position
            q_pts = (z.potential_score or 50.0) * 0.22
            if z.consecutive_boards in (2, 3):
                q_pts += 5.5
                tags.insert(0, {"text": f"{z.consecutive_boards}连板卡位", "tone": "up"})
            elif z.consecutive_boards == 1:
                q_pts += 3.0
                tags.insert(0, {"text": "首板启动", "tone": "gray"})
            else:
                tags.insert(0, {"text": z.zt_stats_label, "tone": "amber"})

            if getattr(z, "seal_trend_tag", "") in ("🔥持续加单", "🔒稳固锁板") or float(getattr(z, "seal_to_mv_pct", 0.0) or 0.0) >= 1.2:
                q_pts += 3.5
            if z.breakout_250d:
                q_pts += 3.0
                tags.append({"text": "🚀一年新高", "tone": "blue"})
            if z.anomaly_control_stage == "强控异动区":
                q_pts -= 5.0
            score += q_pts

        inst_holders = inst_backing_by_code.get(code) or []
        if inst_holders:
            dims.append("国家队/机构底仓")
            score += 5.0
            tags.append({"text": f"🏦{inst_holders[0][:4]}底仓", "tone": "purple"})

        fuyao_rk = int(
            (z.fuyao_hot_rank if z else 0)
            or (ci.get("fuyao_hot_rank") if ci else 0)
            or (ma.fuyao_hot_rank if ma else 0)
            or (ct.get("fuyao_hot_rank") if ct else 0)
        )
        if fuyao_rk > 0 and fuyao_rk <= 60:
            score += 2.5

        # Dimension G: Zhangle TD9 (神奇九转), CYQ Chip Peak (筹码单峰密集), 4-Tier Order Split & Huatai Research
        td9_cnt = int(
            (getattr(z, "td9_count", 0) if z else 0)
            or (ci.get("td9_count") if ci else 0)
            or (getattr(ma, "td9_count", 0) if ma else 0)
            or (ct.get("td9_count") if ct else 0)
        )
        td9_lbl = str(
            (getattr(z, "td9_label", "") if z else "")
            or (ci.get("td9_label") if ci else "")
            or (getattr(ma, "td9_label", "") if ma else "")
            or (ct.get("td9_label") if ct else "")
        )
        chip_tag = str(
            (getattr(z, "chip_peak_tag", "") if z else "")
            or (ci.get("chip_peak_tag") if ci else "")
            or (getattr(ma, "chip_peak_tag", "") if ma else "")
            or (ct.get("chip_peak_tag") if ct else "")
        )
        win_pct = float(
            (getattr(z, "winner_pct", 0.0) if z else 0.0)
            or (ci.get("winner_pct") if ci else 0.0)
            or (getattr(ma, "winner_pct", 0.0) if ma else 0.0)
            or (ct.get("winner_pct") if ct else 0.0)
        )
        conc_90 = float(
            (getattr(z, "chip_conc_90_pct", 0.0) if z else 0.0)
            or (ci.get("chip_conc_90_pct") if ci else 0.0)
            or (getattr(ma, "chip_conc_90_pct", 0.0) if ma else 0.0)
            or (ct.get("chip_conc_90_pct") if ct else 0.0)
        )
        order_split = str(
            (getattr(z, "order_split_tag", "") if z else "")
            or (ci.get("order_split_tag") if ci else "")
        )
        ht_tag = str(
            (getattr(z, "huatai_tag", "") if z else "")
            or (ci.get("huatai_tag") if ci else "")
            or (getattr(ma, "huatai_tag", "") if ma else "")
            or (ct.get("huatai_tag") if ct else "")
        )

        if chip_tag in ("⛰️低位单峰突破", "🔒筹码单峰锁仓"):
            score += 5.0
            tags.append({"text": f"{chip_tag}({conc_90:.0f}%)", "tone": "purple"})
            reasons.append(f"筹码{chip_tag[2:]}(获利盘{win_pct:.0f}%/90%集中度{conc_90:.1f}%)")
        if order_split == "🐋超大单主导扫货":
            score += 3.5
            tags.append({"text": "🐋超大单主导", "tone": "up"})
        if ht_tag:
            if "调研" in ht_tag or "金股" in ht_tag or "研报" in ht_tag:
                dims.append("华泰投研")
                score += 5.5
                tags.append({"text": ht_tag, "tone": "up"})
                reasons.append(f"获{ht_tag[1:]}印证")
            else:
                score += 3.0
                tags.append({"text": ht_tag, "tone": "blue"})
        if td9_cnt <= -7:
            score += 4.5
            tags.append({"text": f"💎九转绿{abs(td9_cnt)}企稳", "tone": "blue"})
        elif td9_cnt == 9:
            if not is_zt:
                score -= 6.5
                tags.insert(0, {"text": "🔥红9预警(防追高)", "tone": "amber"})
            else:
                tags.append({"text": "🔥九转红9加速", "tone": "amber"})

        # Dimension H: Company Fundamental Quality & Valuation Cushion (公司基本面核验)
        f_grade = str(f_prof.get("fund_grade") or "")
        f_badge = str(f_prof.get("fund_badge") or "")
        f_short = str(f_prof.get("fund_short") or "")
        if f_grade in ("high_growth", "value_quality"):
            dims.append("绩优基本面")
            score += 7.5 if f_grade == "high_growth" else 6.0
            tags.append({"text": f_badge, "tone": "up" if f_grade == "high_growth" else "blue"})
            if f_short:
                reasons.append(f"基本面{f_badge[1:]}({f_short})")
        elif f_grade == "improving":
            score += 3.5
            tags.append({"text": f_badge, "tone": "blue"})
        elif f_grade == "weak":
            score -= 2.5
        elif f_grade == "loss":
            score -= 4.5
            tags.append({"text": f_badge or "⚠️业绩亏损", "tone": "amber"})

        uniq_dims = list(dict.fromkeys(dims))
        dim_count = len(uniq_dims)

        # Require genuine multi-module resonance!
        # - For ZT stocks: must hit ZT + at least 2 other independent dimensions (>=3 total), OR ZT + huge capital/inst (>=78 score)
        # - For non-ZT stocks: must hit at least 2 independent modules (e.g. 高占比资金 + 均线合一, or 高占比资金 + 逆势抗跌, or 均线突破 + 逆势抗跌)
        if is_zt:
            if dim_count < 3 and score < 58.0:
                continue
            bucket = "zt_core"
        else:
            # Non-ZT must have at least 2 real modules (excluding single-module noise)
            core_non_zt_mods = sum(1 for k in ("资金抢筹", "均线合一", "逆势抗跌", "龙虎榜机构") if k in uniq_dims)
            if core_non_zt_mods < 2:
                continue
            if pct_chg >= 4.0:
                bucket = "breakout_surge"
                if pct_chg >= 7.5 and "龙虎榜机构" not in uniq_dims:
                    score -= 6.5
                    tags.append({"text": "⚠️日内涨幅偏高未封板", "tone": "amber"})
            elif pct_chg >= -1.5:
                bucket = "stealth_accum"
            else:
                continue

        # Smooth concave mapping onto 60..98.5 so top multi-dimension picks stay well-differentiated
        raw_strength = max(0.0, score + max(0, dim_count - 2) * 5.0)
        omni_score = round(min(98.5, max(60.0, 50.0 + 48.5 * (1.0 - math.exp(-0.023 * raw_strength)))), 1)

        safety_bits = ["非权重蓝筹"]
        if z:
            safety_bits.append("无解禁/减持雷")
            if z.anomaly_control_stage in ("安全区间", "普通异动区"):
                safety_bits.append("异动安全")
            elif z.next_day_safe_gain_pct is not None:
                safety_bits.append(f"明日压异动≤+{z.next_day_safe_gain_pct:.1f}%")
        elif turnover_amount >= 2e8:
            safety_bits.append(f"流动性充沛({_fmt_yi_wan(turnover_amount)})")
        if quant_dominated:
            safety_bits.append("⚠️含量化高频席位")
        if td9_cnt == 9 and not is_zt:
            safety_bits.append("⚠️日K红9注意冲高分歧")
        elif chip_tag in ("⛰️低位单峰突破", "🔒筹码单峰锁仓"):
            safety_bits.append(f"筹码集中{conc_90:.1f}%")
        if f_badge and f_grade not in ("", "unknown"):
            safety_bits.append(f"{f_badge}({f_short.split(' · ')[0]})" if f_short else f_badge)

        bucket_title = dict((k, t) for k, t, _ in OMNI_BUCKETS).get(bucket, "")
        evaluated.append(
            {
                "code": code,
                "name": name,
                "board_type": board_type,
                "is_main_board": board_type == "主板",
                "industry": industry,
                "sub_industry": sub_industry,
                "concepts": concepts,
                "close_price": round(close_price, 2),
                "pct_chg": round(pct_chg, 2),
                "turnover_amount": round(turnover_amount, 2),
                "turnover_rate": round(turnover_rate, 2),
                "circulating_mv": round(circulating_mv, 2),
                "is_zt_today": is_zt,
                "on_lhb": lhb is not None,
                "bucket": bucket,
                "bucket_title": bucket_title,
                "omni_score": omni_score,
                "dim_count": dim_count,
                "dimensions": uniq_dims,
                "tags": tags[:6],
                "reason_summary": "；".join(reasons[:3]),
                "safety_note": " · ".join(safety_bits),
                "fund_grade": f_grade,
                "fund_badge": f_badge,
                "fund_short": f_short,
                "main_net_amount": round(main_net, 2),
                "main_net_mv_pct": round(mv_pct, 2),
                "main_net_pct": round(amt_pct, 1),
                "ma_align_stage": ma_stage,
                "td9_count": td9_cnt,
                "td9_label": td9_lbl,
                "chip_peak_tag": chip_tag,
                "winner_pct": round(win_pct, 1),
                "chip_conc_90_pct": round(conc_90, 2),
                "order_split_tag": order_split,
                "huatai_tag": ht_tag,
            }
        )

    evaluated.sort(key=lambda x: (-x["omni_score"], -x["dim_count"], -x["main_net_mv_pct"], -x["pct_chg"]))

    buckets_out: list[dict[str, Any]] = []
    selected_all: list[dict[str, Any]] = []
    per_bucket_cap = {"zt_core": 8, "breakout_surge": 8, "stealth_accum": 8}

    for b_key, b_title, b_desc in OMNI_BUCKETS:
        b_all = [x for x in evaluated if x["bucket"] == b_key]
        # Ensure strong main-board coverage even if 20cm stocks dominate top 8:
        top_slice = b_all[: per_bucket_cap[b_key]]
        main_in_top = sum(1 for x in top_slice if x["is_main_board"])
        if main_in_top < 4:
            extra_main = [x for x in b_all[per_bucket_cap[b_key] :] if x["is_main_board"]][: (4 - main_in_top)]
            top_slice = top_slice + extra_main
        selected_all.extend(top_slice)
        buckets_out.append(
            {
                "key": b_key,
                "title": b_title,
                "desc": b_desc,
                "total_qualified": len(b_all),
                "items": top_slice,
            }
        )

    return {
        "enabled": bool(selected_all),
        "total_candidates_checked": len(candidate_codes),
        "excluded_risk_count": excluded_risk_count,
        "total_selected": len(selected_all),
        "main_board_selected": sum(1 for x in selected_all if x["is_main_board"]),
        "buckets": buckets_out,
        "items": selected_all,
    }
