"""Multi-factor objective potential-stock scoring engine for A-share daily limit-up review.

Dimensions (max 100 pts, objective quantitative research reference — not investment advice):
  1. Capital Flow Strength (up to 30 pts): main net inflow, super-large order ratio, 5-day persistence.
  2. Seal Quality & Strength (up to 25 pts): seal pattern, first-seal speed, seal-to-MV ratio, zero breaks.
  3. LHB Chip Structure (up to 20 pts): institutional / northbound / famous hot-money alignment; penalize Lasa retail or institutional dumping.
  4. Theme & Policy Resonance (up to 15 pts): active multi-stock main theme + S/A-level policy resonance + 2-3 board positioning.
  5. Turnover & Float Health (up to 10 pts): healthy turnover band (4%-16%) and nimble circulating MV.
"""

from __future__ import annotations

from .models import PolicySectorSignal, StockZTDetail, ThemeCluster


def _fmt_yuan(val: float) -> str:
    if abs(val) >= 1e8:
        return f"{val / 1e8:.2f}亿"
    if abs(val) >= 1e4:
        return f"{val / 1e4:.0f}万"
    return f"{val:.0f}元"


def score_potential_stocks(
    zt_stocks: list[StockZTDetail],
    theme_clusters: list[ThemeCluster],
    policy_signals: list[PolicySectorSignal],
) -> None:
    """In-place compute potential_score, potential_tier, potential_highlights & potential_risks."""
    policy_zt_set = {c for ps in policy_signals for c in ps.matched_zt_codes}
    strong_funding_zt_set = {c for ps in policy_signals if ps.has_strong_funding for c in ps.matched_zt_codes}
    theme_size = {cl.theme: cl.count for cl in theme_clusters}

    for s in zt_stocks:
        score = 0.0
        highlights: list[str] = []
        risks: list[str] = []

        # 1. Capital Flow Strength (up to 30 pts)
        has_flow = s.flow_source not in ("", "none")
        if has_flow:
            if s.main_net_pct >= 25.0:
                score += 17.0
                highlights.append(f"主力净占比{s.main_net_pct:.1f}%")
            elif s.main_net_pct >= 15.0:
                score += 12.0
                highlights.append(f"主力净占比{s.main_net_pct:.1f}%")
            elif s.main_net_pct >= 6.0:
                score += 7.0
            elif s.main_net_amount < 0:
                score -= 12.0
                risks.append(f"主力净流出{_fmt_yuan(abs(s.main_net_amount))}")

            if s.main_net_amount >= 1.5e8:
                score += 7.0
                highlights.append(f"主力净买{_fmt_yuan(s.main_net_amount)}")
            elif s.main_net_amount >= 6.0e7:
                score += 4.0

            if s.super_net_pct >= 20.0:
                score += 3.0
                highlights.append(f"特大单占比{s.super_net_pct:.1f}%")

            if s.main_net_5d > 0 and s.pos_flow_days_5d >= 3:
                score += 3.0
                highlights.append(f"5日{s.pos_flow_days_5d}天主力净入")

        # 2. Seal Quality & Intraday Strength (up to 25 pts)
        if s.seal_pattern in ("一字板", "早盘秒板"):
            score += 14.0
        elif s.seal_pattern in ("T字板", "早盘强势板", "深水反核板"):
            score += 12.0
        elif s.seal_pattern in ("分歧回封", "上午震荡板"):
            score += 8.0
        elif s.seal_pattern == "午后拉升板":
            score += 6.0
        elif s.seal_pattern == "烂板回封":
            score += 2.0
            risks.append(f"盘中炸板{s.break_count}次")
        elif s.seal_pattern == "尾盘偷袭板":
            score -= 4.0
            risks.append("尾盘偷袭封板")

        if s.seal_to_mv_pct >= 3.0:
            score += 8.0
            highlights.append(f"封单占流值{s.seal_to_mv_pct:.1f}%")
        elif s.seal_to_mv_pct >= 1.2:
            score += 5.0

        if s.break_count == 0:
            score += 3.0

        # 3. Dragon-Tiger List Chip Structure (up to 20 pts)
        if s.on_lhb:
            if s.lhb_verdict in ("机构+游资合力", "机构主导净买"):
                score += 14.0
                highlights.append(f"龙虎榜:{s.lhb_verdict}")
            elif s.lhb_verdict in ("知名游资主封", "北向资金主买", "主力净买主导"):
                score += 10.0
                highlights.append(f"龙虎榜:{s.lhb_verdict}")
            elif "拉萨" in s.lhb_verdict or "出货" in s.lhb_verdict:
                score -= 10.0
                risks.append(f"龙虎榜:{s.lhb_verdict}")

            if s.lhb_inst_net >= 3.0e7:
                score += 6.0
                highlights.append(f"机构净买{_fmt_yuan(s.lhb_inst_net)}")
            elif s.lhb_inst_net <= -5.0e7:
                score -= 5.0
                risks.append(f"机构净卖{_fmt_yuan(abs(s.lhb_inst_net))}")

        # 4. Theme & Policy Resonance (up to 15 pts)
        tsize = theme_size.get(s.primary_theme, 1)
        if s.primary_theme != "独立/公告题材" and tsize >= 5:
            score += 7.0
            highlights.append(f"主线:{s.primary_theme}({tsize}只)")
        elif s.primary_theme != "独立/公告题材" and tsize >= 3:
            score += 4.0

        if s.code in strong_funding_zt_set:
            score += 6.0
            highlights.append("国家资金政策共振")
        elif s.code in policy_zt_set:
            score += 4.0
            highlights.append("国家政策共振")

        # 4.5 Tonghuashun (同花顺) cross-validation bonus / divergence notice
        if s.ths_cross_verdict == "同花顺领涨+净入":
            score += 3.0
            highlights.append(f"同花顺领涨+净入:{s.ths_led_boards[0]}")
        elif len(s.ths_led_boards) >= 3:
            score += 2.0
            highlights.append(f"同花顺{len(s.ths_led_boards)}板块领涨")
        elif s.ths_cross_verdict == "双源资金共振" and s.ths_board_net_yi is not None:
            score += 2.0
            highlights.append(f"同花顺板块净入+{s.ths_board_net_yi:.1f}亿")
        elif s.ths_cross_verdict == "板块分歧流出" and s.ths_board_net_yi is not None:
            risks.append(f"同花顺[{s.ths_board_name}]净流出{abs(s.ths_board_net_yi):.1f}亿")

        if 1 <= s.fuyao_hot_rank <= 20:
            score += 3.0
            highlights.append(f"同花顺热榜#{s.fuyao_hot_rank}")
        elif 21 <= s.fuyao_hot_rank <= 50:
            score += 1.5
            highlights.append(f"同花顺热榜#{s.fuyao_hot_rank}")

        if 2 <= s.consecutive_boards <= 3:
            score += 4.0
            highlights.append(f"{s.zt_stats_label}卡位")
        elif s.consecutive_boards >= 5:
            risks.append(f"高位{s.consecutive_boards}连板防分歧")

        # 5. Turnover & Float Health (up to 10 pts)
        if 4.0 <= s.turnover_rate <= 16.0:
            score += 8.0
        elif 1.5 <= s.turnover_rate < 4.0:
            score += 5.0
        elif s.turnover_rate > 28.0:
            score -= 5.0
            risks.append(f"极高换手{s.turnover_rate:.1f}%")
        elif s.turnover_rate < 1.5 and s.consecutive_boards >= 3:
            risks.append("缩量连板注意筹码断层")

        if 0 < s.real_free_mv <= 6.0e9:
            score += 2.0
            if s.major5_free_ratio_pct >= 25.0:
                highlights.append(f"真实流值{_fmt_yuan(s.real_free_mv)}")
        elif 0 < s.circulating_mv <= 1.5e10:
            score += 2.0

        # 6. Shareholder chip concentration bonus & restricted-share unlock red flag
        if s.holder_num > 0 and s.holder_num_chg_pct <= -8.0:
            score += 3.0
            highlights.append(f"户数降{abs(s.holder_num_chg_pct):.1f}%筹码集中")
        elif s.holder_num > 0 and s.holder_num_chg_pct >= 25.0:
            score -= 2.0
            risks.append(f"股东户数激增+{s.holder_num_chg_pct:.0f}%")

        if s.unlock_warning:
            score -= 12.0
            risks.insert(
                0,
                f"解禁预警:{s.upcoming_unlock_date}({s.upcoming_unlock_days}天后)解禁{s.upcoming_unlock_ratio_pct:.1f}%",
            )

        # 7. Technical trend, breakout & severe anomaly regulatory redline
        if s.breakout_250d:
            score += 5.0
            highlights.append("创250日新高")
        elif s.breakout_60d:
            score += 3.0
            highlights.append("突破60日新高")

        if s.ma_status == "多头排列":
            score += 3.0
        elif s.ma_status == "空头反抽":
            score -= 3.0
            risks.append("均线空头反抽")

        if s.ma_align_stage == "四线合一·刚突破":
            score += 6.0
            highlights.insert(0, "四线合一突破")
        elif s.ma_align_stage == "四线合一·紧密粘合":
            score += 4.0
            highlights.append("四线紧密粘合")
        elif s.ma_align_stage == "三线合一·刚突破":
            score += 4.0
            highlights.append("三线合一突破")
        elif s.ma_align_stage == "三线合一·紧密粘合":
            score += 2.0
            highlights.append("三线紧密粘合")

        if s.anomaly_control_stage == "已触严重异动":
            score -= 10.0
            risks.insert(0, f"已触严重异动(10日偏离{s.dev_10d_pct:+.0f}%/30日{s.dev_30d_pct:+.0f}%)")
        elif s.anomaly_control_stage == "强控异动区":
            score -= 7.0
            cap_s = f"≤{s.next_day_safe_gain_pct:+.1f}%" if s.next_day_safe_gain_pct is not None else "压盘"
            risks.insert(0, f"强控异动:明日需控在{cap_s}(再板即触严重异动)")
        elif s.anomaly_control_stage == "控异动预警":
            score -= 3.0
            risks.append(
                f"控异动预警(10日偏离{s.dev_10d_pct:+.0f}%/{s.normal_anomaly_10d_count}/{s.normal_anomaly_10d_limit}次)"
            )

        # 8. Margin financing (两融杠杆资金共振)
        if s.is_margin_target:
            if s.margin_net_buy >= 3.0e7:
                score += 3.0
                highlights.append(f"融资净买{_fmt_yuan(s.margin_net_buy)}")
            elif s.margin_net_buy <= -3.0e7:
                score -= 2.0
                risks.append(f"融资净偿还{_fmt_yuan(abs(s.margin_net_buy))}")

        # 9. Fundamentals & 15-day key announcements
        if "并购重组" in s.ann_tags:
            score += 4.0
            highlights.append("公告:并购重组")
        elif "回购增持" in s.ann_tags:
            score += 2.0
            highlights.append("公告:回购增持")

        if getattr(s, "st_risk_flag", False):
            score -= 10.0
            risks.insert(0, getattr(s, "st_risk_note", "") or "微收亏损防年报*ST红线")
        elif getattr(s, "fund_grade", "") == "high_growth":
            score += 5.5
            highlights.append(f"基本面:绩优高增(净利+{s.profit_yoy_pct or 0:.0f}%)")
        elif getattr(s, "fund_grade", "") == "value_quality":
            score += 4.5
            highlights.append(f"基本面:低估绩优(PE {s.pe_ttm or 0:.1f}x)")
        elif not s.is_loss_making and s.profit_yoy_pct is not None and s.profit_yoy_pct >= 25.0:
            score += 3.0
            highlights.append(f"净利增+{s.profit_yoy_pct:.0f}%")
        elif getattr(s, "fund_grade", "") == "weak":
            score -= 2.0
            risks.append(f"基本面:{getattr(s, 'fund_badge', '业绩承压')}")
        elif s.is_loss_making:
            score -= 3.5
            risks.append("最新财报亏损(纯题材博弈)")

        if s.reduce_warning:
            score -= 8.0
            risks.insert(0, "近期减持/监管利空公告")

        score = max(0.0, min(100.0, round(score, 1)))
        s.potential_score = score
        s.potential_highlights = highlights[:7]
        s.potential_risks = risks[:5]

        # Tier classification
        if (
            s.unlock_warning
            or s.reduce_warning
            or (has_flow and s.main_net_amount < 0)
            or (s.on_lhb and ("拉萨" in s.lhb_verdict or "出货" in s.lhb_verdict))
        ):
            s.potential_tier = "风险警示"
        elif s.consecutive_boards >= 5:
            s.potential_tier = "高位风向标"
        elif s.on_lhb and s.lhb_inst_net >= 5.0e7 and score >= 48.0:
            s.potential_tier = "机构逻辑驱动"
        elif 2 <= s.consecutive_boards <= 4 and score >= 62.0:
            s.potential_tier = "连板核心卡位"
        elif s.consecutive_boards == 1 and score >= 62.0:
            s.potential_tier = "低位首板抢筹"
        else:
            s.potential_tier = "普通观察"
