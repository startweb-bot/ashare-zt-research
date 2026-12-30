"""Styled multi-sheet Excel exporter for A-share daily limit-up research."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .analyzer import format_yuan
from .models import DailyResearchReport

# Styling palette (institutional financial report theme)
NAVY_FILL = PatternFill("solid", fgColor="1E293B")
SUBHEADER_FILL = PatternFill("solid", fgColor="334155")
ZEBRA_FILL = PatternFill("solid", fgColor="F8FAFC")
SECTION_FILL = PatternFill("solid", fgColor="E2E8F0")
RED_BG = PatternFill("solid", fgColor="FEE2E2")
AMBER_BG = PatternFill("solid", fgColor="FEF3C7")
GREEN_BG = PatternFill("solid", fgColor="DCFCE7")

HEADER_FONT = Font(name="PingFang SC", size=10, bold=True, color="FFFFFF")
SECTION_FONT = Font(name="PingFang SC", size=11, bold=True, color="0F172A")
BODY_FONT = Font(name="PingFang SC", size=10, color="1E293B")
BOLD_FONT = Font(name="PingFang SC", size=10, bold=True, color="0F172A")
RED_FONT = Font(name="PingFang SC", size=10, bold=True, color="DC2626")
GREEN_FONT = Font(name="PingFang SC", size=10, bold=True, color="16A34A")
AMBER_FONT = Font(name="PingFang SC", size=10, bold=True, color="B45309")

THIN_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"),
    bottom=Side(style="thin", color="CBD5E1"),
)


def _style_header_row(ws, row_idx: int, col_count: int) -> None:
    ws.row_dimensions[row_idx].height = 24
    for col in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=col)
        cell.fill = NAVY_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER


def _apply_table_widths(ws, widths: list[int]) -> None:
    for idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w


def export_excel(report: DailyResearchReport, output_path: Path | str) -> Path:
    """Write a formatted multi-sheet Excel workbook."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    f_map = report.fundamentals_map or {}

    def _fund_pair(code: str) -> tuple[str, str]:
        f = f_map.get(str(code or "").zfill(6)) or {}
        return str(f.get("fund_badge") or ""), str(f.get("fund_summary") or f.get("fund_short") or "")

    def _style_fund_cell(ws, r_i: int, col_i: int, badge: str) -> None:
        if badge in ("🌟绩优高增", "💎低估绩优"):
            ws.cell(row=r_i, column=col_i).font = RED_FONT
            ws.cell(row=r_i, column=col_i).fill = RED_BG
        elif badge == "🚨微收防ST":
            ws.cell(row=r_i, column=col_i).font = GREEN_FONT
            ws.cell(row=r_i, column=col_i).fill = GREEN_BG
        elif badge.startswith(("⚠️", "📉")):
            ws.cell(row=r_i, column=col_i).font = AMBER_FONT
            ws.cell(row=r_i, column=col_i).fill = AMBER_BG

    # ------------------------------------------------------------------
    # Sheet 1: 涨停明细与过程复盘 (Primary working sheet)
    # ------------------------------------------------------------------
    ws_zt = wb.active
    ws_zt.title = "涨停明细与过程复盘"
    headers = [
        "序号",
        "代码",
        "名称",
        "板块",
        "连板数",
        "涨停统计",
        "主归属题材",
        "所属行业",
        "封板形态",
        "封板时段",
        "涨幅(%)",
        "开盘涨幅(%)",
        "盘中最低(%)",
        "收盘价",
        "首封时间",
        "末封时间",
        "炸板次数",
        "初封封单(亿)",
        "峰值封单(亿)",
        "收盘封单(亿)",
        "封单变化(%)",
        "封单变化趋势",
        "封单/流值(%)",
        "成交额(亿)",
        "换手率(%)",
        "流通市值(亿)",
        "涨停过程文字复盘",
        "封单演变说明",
        "主力净流入(万)",
        "主力净占比(%)",
        "近5日主力(万)",
        "潜力分",
        "潜力分层",
        "龙虎榜资金定性",
        "龙虎榜净买(万)",
        "精准概念标签",
        "主营业务简介",
        "基本面评级",
        "最新财报与估值摘要",
    ]
    ws_zt.append(headers)
    _style_header_row(ws_zt, 1, len(headers))

    for idx, st in enumerate(report.zt_stocks, start=1):
        f_badge, f_sum = _fund_pair(st.code)
        row = [
            idx,
            st.code,
            st.name,
            st.board_type,
            st.consecutive_boards,
            st.zt_stats_label,
            st.primary_theme,
            st.industry,
            st.seal_pattern,
            st.seal_session,
            st.pct_chg,
            st.open_pct,
            st.intraday_low_pct,
            st.close_price,
            st.first_seal_time,
            st.last_seal_time,
            st.break_count,
            round(st.initial_seal_amount / 1e8, 2) if st.initial_seal_amount > 0 else "",
            round(st.peak_seal_amount / 1e8, 2) if st.peak_seal_amount > 0 else "",
            round(st.seal_amount / 1e8, 2),
            st.seal_change_pct if st.seal_change_pct is not None else "",
            st.seal_trend_tag,
            st.seal_to_mv_pct,
            round(st.turnover_amount / 1e8, 2),
            st.turnover_rate,
            round(st.circulating_mv / 1e8, 2),
            st.process_summary,
            st.seal_change_note,
            round(st.main_net_amount / 1e4, 1) if st.flow_source == "sina" else "",
            st.main_net_pct if st.flow_source == "sina" else "",
            round(st.main_net_5d / 1e4, 1) if st.flow_source == "sina" else "",
            st.potential_score,
            st.potential_tier,
            st.lhb_verdict if st.on_lhb else "",
            round(st.lhb_net_amount / 1e4, 1) if st.on_lhb else "",
            "、".join(st.concepts[:10]),
            st.main_business,
            f_badge or st.fund_badge,
            f_sum or st.fund_summary,
        ]
        ws_zt.append(row)
        r_idx = idx + 1
        ws_zt.row_dimensions[r_idx].height = 34
        is_zebra = idx % 2 == 0
        for c_idx in range(1, len(headers) + 1):
            cell = ws_zt.cell(row=r_idx, column=c_idx)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            if is_zebra:
                cell.fill = ZEBRA_FILL
            if c_idx in (27, 28, 36, 37, 39):
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            elif c_idx in (3, 7, 8, 9, 10, 22, 33, 34):
                cell.alignment = Alignment(horizontal="left", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="center", vertical="center")
        _style_fund_cell(ws_zt, r_idx, 38, f_badge or st.fund_badge)

        # Highlights
        if st.consecutive_boards >= 2:
            ws_zt.cell(row=r_idx, column=5).font = RED_FONT
            ws_zt.cell(row=r_idx, column=5).fill = RED_BG
            ws_zt.cell(row=r_idx, column=6).font = RED_FONT
        if st.break_count >= 2:
            ws_zt.cell(row=r_idx, column=17).font = AMBER_FONT
            ws_zt.cell(row=r_idx, column=17).fill = AMBER_BG
        if st.seal_trend_tag in ("🔥持续加单", "🔄回封加码"):
            ws_zt.cell(row=r_idx, column=22).font = RED_FONT
            ws_zt.cell(row=r_idx, column=22).fill = RED_BG
        elif st.seal_trend_tag == "⚠️大幅撤单":
            ws_zt.cell(row=r_idx, column=22).font = AMBER_FONT
            ws_zt.cell(row=r_idx, column=22).fill = AMBER_BG
        if st.open_pct < 0:
            ws_zt.cell(row=r_idx, column=12).font = GREEN_FONT
        elif st.open_pct > 0:
            ws_zt.cell(row=r_idx, column=12).font = RED_FONT
        if st.intraday_low_pct < 0:
            ws_zt.cell(row=r_idx, column=13).font = GREEN_FONT
        if st.flow_source == "sina":
            ws_zt.cell(row=r_idx, column=29).font = RED_FONT if st.main_net_amount >= 0 else GREEN_FONT
        if st.potential_score >= 70:
            ws_zt.cell(row=r_idx, column=32).font = RED_FONT
            ws_zt.cell(row=r_idx, column=32).fill = RED_BG
        if st.on_lhb:
            ws_zt.cell(row=r_idx, column=35).font = RED_FONT if st.lhb_net_amount >= 0 else GREEN_FONT

    ws_zt.freeze_panes = "D2"
    ws_zt.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(report.zt_stocks) + 1}"
    _apply_table_widths(
        ws_zt,
        [6, 10, 12, 9, 8, 11, 16, 13, 12, 18, 9, 11, 11, 9, 11, 11, 9, 12, 12, 12, 12, 14, 12, 11, 10, 12, 46, 38, 14, 12, 14, 9, 14, 18, 14, 36, 40, 14, 48],
    )

    # ------------------------------------------------------------------
    # Sheet 2: 情绪与题材汇总
    # ------------------------------------------------------------------
    ws_sum = wb.create_sheet("情绪与题材汇总")
    s = report.sentiment
    ws_sum.append([f"A股涨停复盘调研汇总 — {report.trade_date}"])
    ws_sum["A1"].font = Font(name="PingFang SC", size=14, bold=True, color="0F172A")
    ws_sum.merge_cells("A1:G1")
    ws_sum.row_dimensions[1].height = 28

    ws_sum.append(["市场核心情绪指标", "数值", "说明"])
    _style_header_row(ws_sum, 2, 3)
    kpis = [
        ("涨停家数（非ST）", s.zt_count, f"其中连板 {s.lianban_count} 只，首板 {s.shouban_count} 只"),
        ("炸板家数", s.zb_count, f"全天封板率 {s.seal_rate_pct:.1f}%"),
        ("跌停家数", s.dt_count, "市场亏钱效应对照"),
        ("最高连板高度", f"{s.max_consecutive_boards}连板", "当前短线空间标尺"),
        ("昨日涨停今日均涨幅", f"{s.prev_zt_avg_pct:+.2f}%", f"昨日涨停红盘率 {s.prev_zt_red_rate_pct:.1f}%（样本 {s.prev_zt_count} 只）"),
        ("整体晋级率 / 连板晋级率", f"{s.promotion_rate_pct:.1f}% / {s.lianban_promotion_rate_pct:.1f}%", "昨日涨停今日继续封板比例"),
        ("涨停股合计成交 / 封单", f"{format_yuan(s.total_zt_turnover)} / {format_yuan(s.total_zt_seal)}", "涨停梯队总吸金规模"),
    ]
    for k, v, note in kpis:
        ws_sum.append([k, v, note])
        r_i = ws_sum.max_row
        ws_sum.row_dimensions[r_i].height = 22
        for c_i in range(1, 4):
            cell = ws_sum.cell(row=r_i, column=c_i)
            cell.font = BOLD_FONT if c_i == 2 else BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(horizontal="left" if c_i != 2 else "center", vertical="center")

    ws_sum.append([])
    ws_sum.append(["一、题材主线归类统计"])
    sec_row = ws_sum.max_row
    ws_sum.cell(row=sec_row, column=1).font = SECTION_FONT
    ws_sum.append(["主归属题材", "涨停家数", "最高连板", "最早首封", "合计封单", "合计成交额", "同花顺交叉验证", "同花顺板块涨跌/净额", "核心涨停股"])
    _style_header_row(ws_sum, ws_sum.max_row, 9)
    for cl in report.theme_clusters:
        names = "、".join(
            f"{x.name}({x.zt_stats_label})" if x.consecutive_boards >= 2 else x.name
            for x in cl.stocks
        )
        ths_metric = (
            f"{cl.ths_board_name} ({cl.ths_pct_chg:+.2f}% / {cl.ths_net_inflow:+.1f}亿)"
            if cl.ths_board_name and cl.ths_pct_chg is not None and cl.ths_net_inflow is not None
            else ""
        )
        ws_sum.append(
            [
                cl.theme,
                cl.count,
                f"{cl.max_boards}连板" if cl.max_boards >= 2 else "首板",
                cl.earliest_seal_time,
                format_yuan(cl.total_seal_amount),
                format_yuan(cl.total_turnover_amount),
                cl.ths_cross_verdict,
                ths_metric,
                names,
            ]
        )
        r_i = ws_sum.max_row
        ws_sum.row_dimensions[r_i].height = 26
        for c_i in range(1, 10):
            cell = ws_sum.cell(row=r_i, column=c_i)
            cell.font = BOLD_FONT if c_i == 1 else BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(
                horizontal="left" if c_i in (1, 8, 9) else "center",
                vertical="center",
                wrap_text=(c_i in (8, 9)),
            )
        if cl.ths_cross_verdict == "双源强共振":
            ws_sum.cell(row=r_i, column=7).font = RED_FONT
            ws_sum.cell(row=r_i, column=7).fill = RED_BG
        elif cl.ths_cross_verdict == "板块分歧流出":
            ws_sum.cell(row=r_i, column=7).font = AMBER_FONT
            ws_sum.cell(row=r_i, column=7).fill = AMBER_BG

    ws_sum.append([])
    ws_sum.append(["二、封板形态与封板时段分布"])
    ws_sum.cell(row=ws_sum.max_row, column=1).font = SECTION_FONT
    ws_sum.append(["封板形态", "家数", "占比(%)", "", "封板时段", "家数", "占比(%)"])
    _style_header_row(ws_sum, ws_sum.max_row, 7)
    max_rows = max(len(report.pattern_counts), len(report.session_counts))
    total_zt = max(1, s.zt_count)
    for i in range(max_rows):
        p_name, p_cnt = report.pattern_counts[i] if i < len(report.pattern_counts) else ("", "")
        p_pct = round(p_cnt / total_zt * 100, 1) if isinstance(p_cnt, int) else ""
        s_name, s_cnt = report.session_counts[i] if i < len(report.session_counts) else ("", "")
        s_pct = round(s_cnt / total_zt * 100, 1) if isinstance(s_cnt, int) else ""
        ws_sum.append([p_name, p_cnt, p_pct, "", s_name, s_cnt, s_pct])
        r_i = ws_sum.max_row
        for c_i in range(1, 8):
            cell = ws_sum.cell(row=r_i, column=c_i)
            cell.font = BODY_FONT
            if c_i != 4:
                cell.border = THIN_BORDER
            cell.alignment = Alignment(horizontal="center" if c_i in (2, 3, 6, 7) else "left", vertical="center")

    _apply_table_widths(ws_sum, [24, 14, 14, 12, 24, 14, 18, 28, 52])

    # ------------------------------------------------------------------
    # Sheet 3: 炸板股池
    # ------------------------------------------------------------------
    ws_zb = wb.create_sheet("炸板股池")
    zb_headers = [
        "序号", "代码", "名称", "所属行业", "最初封单(亿)", "最初封单(手)", "峰值封单(亿)",
        "炸板类型", "封单减少趋势", "首封时间", "首次炸板时间", "多久炸板(首封)", "累计封板时长",
        "炸板次数", "收盘涨幅(%)", "最新价", "涨停价", "涨停统计", "振幅(%)", "成交额(亿)", "换手率(%)",
    ]
    ws_zb.append(zb_headers)
    _style_header_row(ws_zb, 1, len(zb_headers))
    for i, z in enumerate(report.zb_stocks, start=1):
        ws_zb.append([
            i, z.code, z.name, z.industry,
            round(z.initial_seal_amount / 1e8, 2) if z.initial_seal_amount > 0 else "",
            z.initial_seal_hands if z.initial_seal_hands > 0 else "",
            round(z.peak_seal_amount / 1e8, 2) if z.peak_seal_amount > 0 else "",
            z.seal_decay_tag,
            z.seal_trajectory,
            z.first_seal_time,
            z.first_break_time,
            z.first_hold_label,
            z.total_hold_label,
            z.break_count, z.pct_chg, z.close_price, z.limit_up_price,
            z.zt_stats, z.amplitude,
            round(z.turnover_amount / 1e8, 2), z.turnover_rate,
        ])
        r_i = i + 1
        ws_zb.row_dimensions[r_i].height = 26
        for c_i in range(1, len(zb_headers) + 1):
            cell = ws_zb.cell(row=r_i, column=c_i)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(
                horizontal="left" if c_i in (8, 9) else "center",
                vertical="center",
                wrap_text=(c_i == 9),
            )
        if z.first_hold_sec > 0 and z.first_hold_sec <= 60:
            ws_zb.cell(row=r_i, column=12).font = RED_FONT
            ws_zb.cell(row=r_i, column=12).fill = RED_BG
        ws_zb.cell(row=r_i, column=15).font = RED_FONT if z.pct_chg >= 0 else GREEN_FONT
    ws_zb.freeze_panes = "E2"
    ws_zb.auto_filter.ref = f"A1:{get_column_letter(len(zb_headers))}{len(report.zb_stocks) + 1}"
    _apply_table_widths(ws_zb, [6, 10, 12, 13, 13, 12, 13, 17, 28, 11, 12, 14, 14, 9, 12, 9, 9, 10, 10, 11, 10])

    # ------------------------------------------------------------------
    # Sheet 4: 跌停股池
    # ------------------------------------------------------------------
    ws_dt = wb.create_sheet("跌停股池")
    dt_headers = [
        "序号", "代码", "名称", "所属行业", "跌幅(%)", "最新价", "连跌停数",
        "开板次数", "末封时间", "封单额(万)", "成交额(亿)", "换手率(%)",
    ]
    ws_dt.append(dt_headers)
    _style_header_row(ws_dt, 1, len(dt_headers))
    for i, d in enumerate(report.dt_stocks, start=1):
        ws_dt.append([
            i, d.code, d.name, d.industry, d.pct_chg, d.close_price, d.consecutive_dt,
            d.open_count, d.last_seal_time, round(d.seal_amount / 1e4, 1),
            round(d.turnover_amount / 1e8, 2), d.turnover_rate,
        ])
        r_i = i + 1
        for c_i in range(1, len(dt_headers) + 1):
            cell = ws_dt.cell(row=r_i, column=c_i)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(horizontal="center", vertical="center")
        ws_dt.cell(row=r_i, column=5).font = GREEN_FONT
    ws_dt.freeze_panes = "D2"
    _apply_table_widths(ws_dt, [6, 10, 12, 14, 10, 10, 10, 10, 12, 13, 12, 11])

    # ------------------------------------------------------------------
    # Sheet 5: 昨日涨停今日表现
    # ------------------------------------------------------------------
    ws_prev = wb.create_sheet("昨日涨停今日表现")
    prev_headers = [
        "序号", "代码", "名称", "所属行业", "昨日连板", "昨日封板时间", "今日涨幅(%)",
        "今日是否晋级", "最新价", "成交额(亿)", "换手率(%)", "涨停统计",
    ]
    ws_prev.append(prev_headers)
    _style_header_row(ws_prev, 1, len(prev_headers))
    for i, p in enumerate(report.prev_zt_stocks, start=1):
        ws_prev.append([
            i, p.code, p.name, p.industry, p.yesterday_boards, p.yesterday_seal_time,
            p.pct_chg, "是" if p.promoted_today else "否", p.close_price,
            round(p.turnover_amount / 1e8, 2), p.turnover_rate, p.zt_stats,
        ])
        r_i = i + 1
        for c_i in range(1, len(prev_headers) + 1):
            cell = ws_prev.cell(row=r_i, column=c_i)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(horizontal="center", vertical="center")
        ws_prev.cell(row=r_i, column=7).font = RED_FONT if p.pct_chg > 0 else GREEN_FONT
        if p.promoted_today:
            ws_prev.cell(row=r_i, column=8).font = RED_FONT
            ws_prev.cell(row=r_i, column=8).fill = RED_BG
    ws_prev.freeze_panes = "D2"
    _apply_table_widths(ws_prev, [6, 10, 12, 14, 10, 14, 12, 13, 10, 12, 11, 11])

    # ------------------------------------------------------------------
    # Sheet 6: 龙虎榜资金拆解
    # ------------------------------------------------------------------
    ws_lhb = wb.create_sheet("龙虎榜资金拆解")
    lhb_headers = [
        "序号",
        "代码",
        "名称",
        "所属行业",
        "核心概念/题材",
        "是否涨停",
        "涨幅(%)",
        "龙虎榜净买(万)",
        "机构净买(万)",
        "北向净买(万)",
        "拉萨占买五(%)",
        "筹码定性",
        "席位标签",
        "买一席位及买额",
        "卖一席位及卖额",
        "龙虎榜汇总分析",
        "上榜原因",
        "东财解读",
    ]
    ws_lhb.append(lhb_headers)
    _style_header_row(ws_lhb, 1, len(lhb_headers))
    for i, item in enumerate(report.lhb_stocks, start=1):
        top_buy = (
            f"{item.buy_seats[0].tag or item.buy_seats[0].name} ({format_yuan(item.buy_seats[0].buy_amount)})"
            if item.buy_seats
            else ""
        )
        top_sell = (
            f"{item.sell_seats[0].tag or item.sell_seats[0].name} ({format_yuan(item.sell_seats[0].sell_amount)})"
            if item.sell_seats
            else ""
        )
        lhb_con_txt = "、".join(dict.fromkeys(([item.primary_theme] if item.primary_theme else []) + list(item.concepts[:3])))
        hot_style_txt = "、".join(
            f"{hp['side']}·{hp['tag']}[{hp['style_short']}]"
            for hp in (item.hot_money_profiles or [])[:4]
        ) or "、".join(item.seat_tags)
        ws_lhb.append(
            [
                i,
                item.code,
                item.name,
                item.industry,
                lhb_con_txt,
                "涨停" if item.is_zt_today else "",
                item.pct_chg,
                round(item.lhb_net_amount / 1e4, 1),
                round(item.inst_net_amount / 1e4, 1) if item.buy_seats or item.sell_seats else "",
                round(item.north_net_amount / 1e4, 1) if item.buy_seats or item.sell_seats else "",
                item.lasa_buy_ratio_pct if item.buy_seats else "",
                item.chip_verdict,
                hot_style_txt,
                top_buy,
                top_sell,
                item.lhb_summary,
                "；".join(item.reasons),
                item.em_explain,
            ]
        )
        r_i = i + 1
        ws_lhb.row_dimensions[r_i].height = 30
        for c_i in range(1, len(lhb_headers) + 1):
            cell = ws_lhb.cell(row=r_i, column=c_i)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(
                horizontal="left" if c_i in (5, 12, 13, 14, 15, 16, 17, 18) else "center",
                vertical="center",
                wrap_text=(c_i in (5, 14, 15, 16, 17)),
            )
        if item.is_zt_today:
            ws_lhb.cell(row=r_i, column=6).font = RED_FONT
            ws_lhb.cell(row=r_i, column=6).fill = RED_BG
        ws_lhb.cell(row=r_i, column=7).font = RED_FONT if item.pct_chg >= 0 else GREEN_FONT
        ws_lhb.cell(row=r_i, column=8).font = RED_FONT if item.lhb_net_amount >= 0 else GREEN_FONT
        if item.inst_net_amount > 0:
            ws_lhb.cell(row=r_i, column=9).font = RED_FONT
        elif item.inst_net_amount < 0:
            ws_lhb.cell(row=r_i, column=9).font = GREEN_FONT

    ws_lhb.freeze_panes = "D2"
    ws_lhb.auto_filter.ref = f"A1:{get_column_letter(len(lhb_headers))}{len(report.lhb_stocks) + 1}"
    _apply_table_widths(ws_lhb, [6, 10, 12, 13, 24, 9, 9, 14, 13, 13, 13, 16, 22, 28, 28, 36, 30, 24])

    # ------------------------------------------------------------------
    # Sheet 7: 国家政策与板块映射
    # ------------------------------------------------------------------
    ws_pol = wb.create_sheet("国家政策与板块映射")
    pol_headers = [
        "序号",
        "政策级别",
        "国家资金投入",
        "资金投入方式",
        "提及资金规模",
        "信息来源",
        "发布日期",
        "政策标题",
        "映射受益板块",
        "当日共振涨停股",
        "核心摘要",
        "原文链接",
    ]
    ws_pol.append(pol_headers)
    _style_header_row(ws_pol, 1, len(pol_headers))
    for i, p in enumerate(report.policy_items, start=1):
        ws_pol.append(
            [
                i,
                p.level,
                p.funding_level or "方向定调",
                " / ".join(p.funding_types),
                "、".join(p.funding_amounts),
                p.source,
                p.pub_date,
                p.title,
                "、".join(p.mapped_sectors),
                "、".join(p.matched_zt_names),
                p.summary,
                p.url,
            ]
        )
        r_i = i + 1
        ws_pol.row_dimensions[r_i].height = 36
        for c_i in range(1, len(pol_headers) + 1):
            cell = ws_pol.cell(row=r_i, column=c_i)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(
                horizontal="left" if c_i in (4, 8, 9, 10, 11, 12) else "center",
                vertical="center",
                wrap_text=(c_i in (4, 8, 9, 10, 11)),
            )
        if p.level.startswith("S级"):
            ws_pol.cell(row=r_i, column=2).font = RED_FONT
            ws_pol.cell(row=r_i, column=2).fill = RED_BG
        elif p.level.startswith("A级"):
            ws_pol.cell(row=r_i, column=2).font = AMBER_FONT
            ws_pol.cell(row=r_i, column=2).fill = AMBER_BG
        if p.funding_level == "💰强资金落地":
            ws_pol.cell(row=r_i, column=3).font = RED_FONT
            ws_pol.cell(row=r_i, column=3).fill = RED_BG
            ws_pol.cell(row=r_i, column=5).font = RED_FONT
        elif p.funding_level == "💵政策资金支持":
            ws_pol.cell(row=r_i, column=3).font = AMBER_FONT
            ws_pol.cell(row=r_i, column=3).fill = AMBER_BG
        if p.matched_zt_names:
            ws_pol.cell(row=r_i, column=10).font = RED_FONT

    ws_pol.freeze_panes = "F2"
    ws_pol.auto_filter.ref = f"A1:{get_column_letter(len(pol_headers))}{len(report.policy_items) + 1}"
    _apply_table_widths(ws_pol, [6, 15, 16, 20, 16, 13, 15, 38, 24, 24, 50, 32])

    # ------------------------------------------------------------------
    # Sheet 8: 潜力观察榜与资金流向 (Ranked by potential_score)
    # ------------------------------------------------------------------
    ws_pot = wb.create_sheet("潜力观察榜与资金流向")
    pot_headers = [
        "排名",
        "综合潜力分",
        "观察分层",
        "代码",
        "名称",
        "涨停统计",
        "主归属题材",
        "所属行业",
        "核心概念标签",
        "封板形态",
        "首封时间",
        "主力净流入(万)",
        "主力占比(%)",
        "特大单净流入(万)",
        "近5日主力(万)",
        "5日净入天数",
        "封单额(亿)",
        "换手率(%)",
        "多因子亮点",
        "风控提示",
        "同花顺涨停原因",
        "同花顺热榜排名",
        "盘中峰值封单(亿)",
    ]
    ws_pot.append(pot_headers)
    _style_header_row(ws_pot, 1, len(pot_headers))
    ranked = sorted(report.zt_stocks, key=lambda s: (-s.potential_score, -s.main_net_amount))
    for i, st in enumerate(ranked, start=1):
        ws_pot.append(
            [
                i,
                st.potential_score,
                st.potential_tier,
                st.code,
                st.name,
                st.zt_stats_label,
                st.primary_theme,
                st.industry,
                "、".join(st.concepts[:4]),
                st.seal_pattern,
                st.first_seal_time,
                round(st.main_net_amount / 1e4, 1) if st.flow_source == "sina" else "",
                st.main_net_pct if st.flow_source == "sina" else "",
                round(st.super_net_amount / 1e4, 1) if st.flow_source == "sina" else "",
                round(st.main_net_5d / 1e4, 1) if st.flow_source == "sina" else "",
                st.pos_flow_days_5d if st.flow_source == "sina" else "",
                round(st.seal_amount / 1e8, 2),
                st.turnover_rate,
                " | ".join(st.potential_highlights),
                " | ".join(st.potential_risks),
                st.fuyao_zt_reason,
                f"#{st.fuyao_hot_rank}" if st.fuyao_hot_rank > 0 else "",
                round(st.fuyao_max_seal_money / 1e8, 2) if st.fuyao_max_seal_money > 0 else "",
            ]
        )
        r_i = i + 1
        ws_pot.row_dimensions[r_i].height = 30
        for c_i in range(1, len(pot_headers) + 1):
            cell = ws_pot.cell(row=r_i, column=c_i)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(
                horizontal="left" if c_i in (3, 7, 8, 9, 10, 19, 20) else "center",
                vertical="center",
                wrap_text=(c_i in (9, 19, 20)),
            )
        if st.potential_score >= 70:
            ws_pot.cell(row=r_i, column=2).font = RED_FONT
            ws_pot.cell(row=r_i, column=2).fill = RED_BG
        if st.flow_source == "sina":
            ws_pot.cell(row=r_i, column=12).font = RED_FONT if st.main_net_amount >= 0 else GREEN_FONT
            ws_pot.cell(row=r_i, column=15).font = RED_FONT if st.main_net_5d >= 0 else GREEN_FONT
        if st.potential_risks:
            ws_pot.cell(row=r_i, column=20).font = AMBER_FONT

    ws_pot.freeze_panes = "F2"
    ws_pot.auto_filter.ref = f"A1:{get_column_letter(len(pot_headers))}{len(ranked) + 1}"
    _apply_table_widths(ws_pot, [6, 11, 14, 10, 12, 11, 15, 13, 24, 12, 11, 14, 12, 15, 14, 11, 11, 10, 42, 26, 22, 14, 14])

    # ------------------------------------------------------------------
    # Sheet 9: 股东筹码与解禁预警
    # ------------------------------------------------------------------
    ws_sh = wb.create_sheet("股东筹码与解禁预警")
    sh_headers = [
        "序号",
        "代码",
        "名称",
        "所属行业",
        "主归属题材",
        "涨停统计",
        "实际控制人",
        "名义流值(亿)",
        "真实自由流值(亿)",
        "封单/真实流值(%)",
        "≥5%大股东占比(%)",
        "前十大流通占比(%)",
        "机构合计(%)",
        "专业机构(%)",
        "股东户数",
        "户数变动(%)",
        "筹码集中度",
        "近期限售解禁预警",
        "第一大流通股东及占比",
    ]
    ws_sh.append(sh_headers)
    _style_header_row(ws_sh, 1, len(sh_headers))
    for i, st in enumerate(report.zt_stocks, start=1):
        top1 = (
            f"{st.top_holders[0].name} ({st.top_holders[0].hold_ratio_pct:.2f}%, {st.top_holders[0].change_label})"
            if st.top_holders
            else ""
        )
        unlock_txt = (
            f"{'⚠️高危 ' if st.unlock_warning else ''}{st.upcoming_unlock_date}({st.upcoming_unlock_days}天后) "
            f"解禁{st.upcoming_unlock_ratio_pct:.2f}% ({st.upcoming_unlock_type})"
            if st.upcoming_unlock_date
            else ""
        )
        ws_sh.append(
            [
                i,
                st.code,
                st.name,
                st.industry,
                st.primary_theme,
                st.zt_stats_label,
                st.actual_controller,
                round(st.circulating_mv / 1e8, 2),
                round(st.real_free_mv / 1e8, 2),
                st.seal_to_real_mv_pct,
                st.major5_free_ratio_pct,
                st.top10_free_ratio_pct,
                st.inst_total_ratio_pct,
                st.pro_inst_ratio_pct,
                st.holder_num if st.holder_num else "",
                st.holder_num_chg_pct if st.holder_num else "",
                st.hold_focus,
                unlock_txt,
                top1,
            ]
        )
        r_i = i + 1
        ws_sh.row_dimensions[r_i].height = 28
        for c_i in range(1, len(sh_headers) + 1):
            cell = ws_sh.cell(row=r_i, column=c_i)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(
                horizontal="left" if c_i in (5, 7, 18, 19) else "center",
                vertical="center",
                wrap_text=(c_i in (7, 18, 19)),
            )
        if st.holder_num and st.holder_num_chg_pct <= -5.0:
            ws_sh.cell(row=r_i, column=16).font = RED_FONT
        elif st.holder_num and st.holder_num_chg_pct >= 15.0:
            ws_sh.cell(row=r_i, column=16).font = AMBER_FONT
        if st.unlock_warning:
            ws_sh.cell(row=r_i, column=18).font = RED_FONT
            ws_sh.cell(row=r_i, column=18).fill = RED_BG

    ws_sh.freeze_panes = "F2"
    ws_sh.auto_filter.ref = f"A1:{get_column_letter(len(sh_headers))}{len(report.zt_stocks) + 1}"
    _apply_table_widths(ws_sh, [6, 10, 12, 13, 16, 11, 24, 13, 15, 15, 15, 15, 12, 12, 12, 12, 12, 34, 38])

    # ------------------------------------------------------------------
    # Sheet 10: 控异动趋势与两融财报
    # ------------------------------------------------------------------
    ws_tf = wb.create_sheet("控异动趋势与两融财报")
    tf_headers = [
        "序号",
        "代码",
        "名称",
        "所属行业",
        "主归属题材",
        "涨停统计",
        "控异动阶段",
        "官方基准",
        "3日偏离(%)",
        "10日偏离(%)",
        "30日偏离(%)",
        "10日异动次数",
        "明日安全涨幅上限(%)",
        "控异动测算说明",
        "均线合一形态",
        "三线离散(%)",
        "四线离散(%)",
        "突破前最紧(%)",
        "量比(5日)",
        "均线合一说明",
        "均线格局",
        "60日/250日新高",
        "距250日高点(%)",
        "两融标的",
        "融资余额(亿)",
        "融资净买(万)",
        "财报期",
        "营收同比(%)",
        "净利同比(%)",
        "PE-TTM",
        "PB",
        "近15日公告标签",
        "关键公告摘要",
    ]
    ws_tf.append(tf_headers)
    _style_header_row(ws_tf, 1, len(tf_headers))
    for i, st in enumerate(report.zt_stocks, start=1):
        bo_txt = "250日新高" if st.breakout_250d else ("60日新高" if st.breakout_60d else "")
        pre_best = (
            st.ma4_pre_min_spread_pct
            if st.ma_align_stage.startswith("四线")
            else (st.ma3_pre_min_spread_pct if st.ma3_pre_min_spread_pct < 500 else "")
        )
        ws_tf.append(
            [
                i,
                st.code,
                st.name,
                st.industry,
                st.primary_theme,
                st.zt_stats_label,
                st.anomaly_control_stage,
                st.anomaly_benchmark,
                st.dev_3d_pct,
                st.dev_10d_pct,
                st.dev_30d_pct,
                f"{st.normal_anomaly_10d_count}/{st.normal_anomaly_10d_limit}",
                st.next_day_safe_gain_pct if st.next_day_safe_gain_pct is not None else "",
                st.anomaly_control_note,
                st.ma_align_stage,
                st.ma3_spread_pct if st.ma3_spread_pct < 500 else "",
                st.ma4_spread_pct if st.ma4_spread_pct < 500 else "",
                pre_best if (pre_best != "" and pre_best < 500) else "",
                st.vol_ratio_5d,
                st.ma_align_note,
                st.ma_status,
                bo_txt,
                st.drawdown_250d_pct,
                "是" if st.is_margin_target else "否",
                round(st.margin_balance / 1e8, 2) if st.is_margin_target else "",
                round(st.margin_net_buy / 1e4, 1) if st.is_margin_target else "",
                st.fin_report_type,
                st.revenue_yoy_pct if st.revenue_yoy_pct is not None else "",
                st.profit_yoy_pct if st.profit_yoy_pct is not None else "",
                st.pe_ttm if st.pe_ttm is not None else "",
                st.pb if st.pb is not None else "",
                "、".join(st.ann_tags),
                "；".join(st.ann_highlights[:2]),
            ]
        )
        r_i = i + 1
        ws_tf.row_dimensions[r_i].height = 32
        for c_i in range(1, len(tf_headers) + 1):
            cell = ws_tf.cell(row=r_i, column=c_i)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(
                horizontal="left" if c_i in (5, 14, 20, 21, 32, 33) else "center",
                vertical="center",
                wrap_text=(c_i in (14, 20, 32, 33)),
            )
        if st.anomaly_control_stage in ("已触严重异动", "强控异动区"):
            ws_tf.cell(row=r_i, column=7).font = RED_FONT
            ws_tf.cell(row=r_i, column=7).fill = RED_BG
            ws_tf.cell(row=r_i, column=13).font = RED_FONT
        elif st.anomaly_control_stage == "控异动预警":
            ws_tf.cell(row=r_i, column=7).font = AMBER_FONT
            ws_tf.cell(row=r_i, column=7).fill = AMBER_BG
        if st.ma_align_stage.startswith("四线"):
            ws_tf.cell(row=r_i, column=15).font = RED_FONT
            ws_tf.cell(row=r_i, column=15).fill = RED_BG
        elif st.ma_align_stage.startswith("三线"):
            ws_tf.cell(row=r_i, column=15).font = AMBER_FONT
            ws_tf.cell(row=r_i, column=15).fill = AMBER_BG
        if st.breakout_250d:
            ws_tf.cell(row=r_i, column=22).font = RED_FONT
        if st.is_margin_target and st.margin_net_buy != 0:
            ws_tf.cell(row=r_i, column=26).font = RED_FONT if st.margin_net_buy > 0 else GREEN_FONT
        if st.is_loss_making:
            ws_tf.cell(row=r_i, column=29).font = GREEN_FONT
        if st.reduce_warning:
            ws_tf.cell(row=r_i, column=32).font = RED_FONT
            ws_tf.cell(row=r_i, column=32).fill = RED_BG

    ws_tf.freeze_panes = "F2"
    ws_tf.auto_filter.ref = f"A1:{get_column_letter(len(tf_headers))}{len(report.zt_stocks) + 1}"
    _apply_table_widths(
        ws_tf,
        [6, 10, 12, 13, 16, 11, 14, 10, 11, 11, 11, 12, 16, 44, 16, 11, 11, 12, 10, 42, 14, 13, 13, 9, 13, 13, 12, 12, 12, 10, 8, 22, 42],
    )

    # ------------------------------------------------------------------
    # Sheet 11: 全市场四线与三线合一 (All non-ST A-shares, not limited to ZT)
    # ------------------------------------------------------------------
    ws_ma = wb.create_sheet("全市场四线与三线合一")
    ma_headers = [
        "序号",
        "形态质量分",
        "均线合一形态",
        "代码",
        "名称",
        "板块",
        "交易权限标记",
        "所属行业",
        "细分行业",
        "核心概念板块",
        "今日涨停",
        "同花顺热榜",
        "收盘价",
        "涨跌幅(%)",
        "一阳穿线",
        "三线离散(%)",
        "四线离散(%)",
        "突破前最紧(%)",
        "近10日粘合天数",
        "放量标记",
        "5日量比",
        "较昨日量比",
        "成交额(亿)",
        "换手率(%)",
        "流通市值(亿)",
        "MA5",
        "MA10",
        "MA20",
        "MA60",
        "形态测算说明",
        "基本面评级",
        "最新财报与估值摘要",
    ]
    ws_ma.append(ma_headers)
    _style_header_row(ws_ma, 1, len(ma_headers))
    for i, m in enumerate(report.market_ma_align_stocks, start=1):
        f_badge, f_sum = _fund_pair(m.code)
        perm_txt = (
            "⚠️科创板(需权限)"
            if m.board_type == "科创板"
            else ("⚠️创业板(需权限)" if m.board_type == "创业板" else ("北交所(需权限)" if m.board_type == "北交所" else "主板可买卖"))
        )
        ws_ma.append(
            [
                i,
                m.quality_score,
                m.ma_align_stage,
                m.code,
                m.name,
                m.board_type,
                perm_txt,
                m.industry,
                m.sub_industry,
                "、".join(m.concepts[:4]),
                "是" if m.is_zt_today else "否",
                f"#{m.fuyao_hot_rank}" if m.fuyao_hot_rank > 0 else "",
                m.close_price,
                m.pct_chg,
                "是" if m.pierce_lines else "",
                m.ma3_spread_pct if m.ma3_spread_pct < 500 else "",
                m.ma4_spread_pct if m.ma4_spread_pct < 500 else "",
                m.pre_min_spread_pct if m.pre_min_spread_pct < 500 else "",
                m.tight_days_10d,
                m.volume_surge_tag or "平量/缩量",
                m.vol_ratio_5d,
                m.vol_ratio_1d,
                round(m.turnover_amount / 1e8, 2),
                m.turnover_rate if m.turnover_rate > 0 else "",
                round(m.circulating_mv / 1e8, 1) if m.circulating_mv > 0 else "",
                m.ma5,
                m.ma10,
                m.ma20,
                m.ma60 if m.ma60 > 0 else "",
                m.ma_align_note,
                f_badge,
                f_sum,
            ]
        )
        r_i = i + 1
        ws_ma.row_dimensions[r_i].height = 28
        for c_i in range(1, len(ma_headers) + 1):
            cell = ws_ma.cell(row=r_i, column=c_i)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(
                horizontal="left" if c_i in (10, 30, 32) else "center",
                vertical="center",
                wrap_text=(c_i in (10, 30, 32)),
            )
        _style_fund_cell(ws_ma, r_i, 31, f_badge)
        if m.ma_align_stage == "四线合一·刚突破":
            ws_ma.cell(row=r_i, column=3).font = RED_FONT
            ws_ma.cell(row=r_i, column=3).fill = RED_BG
        elif m.ma_align_stage == "四线合一·紧密粘合":
            ws_ma.cell(row=r_i, column=3).font = AMBER_FONT
            ws_ma.cell(row=r_i, column=3).fill = AMBER_BG
        if m.board_type in ("创业板", "科创板"):
            ws_ma.cell(row=r_i, column=7).font = AMBER_FONT
            ws_ma.cell(row=r_i, column=7).fill = AMBER_BG
        if m.is_zt_today:
            ws_ma.cell(row=r_i, column=11).font = RED_FONT
            ws_ma.cell(row=r_i, column=11).fill = RED_BG
        ws_ma.cell(row=r_i, column=14).font = RED_FONT if m.pct_chg >= 0 else GREEN_FONT
        if m.volume_surge_tag in ("巨量起爆", "倍量放量"):
            ws_ma.cell(row=r_i, column=20).font = RED_FONT
            ws_ma.cell(row=r_i, column=20).fill = RED_BG
        elif m.volume_surge_tag == "温和放量":
            ws_ma.cell(row=r_i, column=20).font = AMBER_FONT
            ws_ma.cell(row=r_i, column=20).fill = AMBER_BG

    ws_ma.freeze_panes = "F2"
    ws_ma.auto_filter.ref = f"A1:{get_column_letter(len(ma_headers))}{len(report.market_ma_align_stocks) + 1}"
    _apply_table_widths(
        ws_ma,
        [6, 11, 16, 10, 12, 10, 16, 13, 14, 28, 9, 11, 10, 11, 9, 11, 11, 12, 13, 12, 10, 11, 11, 10, 12, 9, 9, 9, 9, 48, 14, 48],
    )

    # ------------------------------------------------------------------
    # Sheet 12: 大资金持仓与ETF权重变动
    # ------------------------------------------------------------------
    bm = report.big_money_radar or {}
    ws_bm = wb.create_sheet("大资金持仓与ETF权重变动")
    bm_headers = [
        "类别",
        "代码",
        "名称",
        "所属板块/行业",
        "核心概念/细分",
        "关键指标1(权重/规模/家数)",
        "关键指标2(涨跌/市值)",
        "资金/调仓变动",
        "份额/比例变动",
        "方向/信号标记",
        "数据日期",
    ]
    ws_bm.append(bm_headers)
    _style_header_row(ws_bm, 1, len(bm_headers))

    ef = bm.get("etf_flows") or {}
    for direction_lbl, arr in [("ETF净申购(加仓)", ef.get("top_inflows") or []), ("ETF净赎回(减仓)", ef.get("top_outflows") or [])]:
        for x in arr:
            ws_bm.append(
                [
                    direction_lbl,
                    x.get("code", ""),
                    x.get("name", ""),
                    x.get("category", ""),
                    f"净值 {x.get('nav', 0)}",
                    f"规模 {x.get('aum_yi', 0):.1f}亿",
                    f"{x.get('pct_chg', 0):+.2f}%",
                    f"{x.get('net_inflow_yi', 0):+.2f}亿",
                    f"{x.get('share_chg_yi', 0):+.2f}亿份",
                    "大资金申购" if direction_lbl.startswith("ETF净申购") else "大资金赎回",
                    f"{x.get('prev_date', '')}→{x.get('trade_date', '')}",
                ]
            )

    hw = bm.get("heavyweights") or {}
    for x in hw.get("items") or []:
        ws_bm.append(
            [
                "沪深300权重Top30",
                x.get("code", ""),
                x.get("name", ""),
                x.get("industry", ""),
                "、".join(x.get("concepts") or []),
                f"权重 {x.get('weight_pct', 0):.2f}%",
                f"{x.get('pct_chg', 0):+.2f}% (贡献{x.get('index_impact_bps', 0):+.2f})",
                f"主力 {format_yuan(x.get('main_net_amount', 0))}",
                f"5日 {format_yuan(x.get('main_net_5d', 0))}",
                x.get("signal_tag", ""),
                f"{x.get('trade_date', '')} (权重:{x.get('weight_date', '')})",
            ]
        )

    ih = bm.get("institutional_holdings") or {}
    for grp in ih.get("groups") or []:
        glbl = grp.get("label", "机构重仓")
        for x in grp.get("items") or []:
            ws_bm.append(
                [
                    glbl,
                    x.get("code", ""),
                    x.get("name", ""),
                    x.get("industry", ""),
                    "、".join(x.get("concepts") or []),
                    f"{x.get('org_count', 0)}家机构",
                    f"市值 {x.get('hold_value_yi', 0):.2f}亿 (占流{x.get('free_ratio_pct', 0):.2f}%)",
                    f"变动 {x.get('change_value_yi', 0):+.2f}亿",
                    f"{x.get('change_ratio_pct', 0):+.2f}%",
                    x.get("change_action", ""),
                    x.get("report_date", ""),
                ]
            )

    nt = bm.get("national_team") or {}
    wg = nt.get("weight_guard") or {}
    for x in wg.get("items") or []:
        ws_bm.append(
            [
                f"国家队护盘·{x.get('group', '')}",
                x.get("code", ""),
                x.get("name", ""),
                x.get("group", ""),
                "国家队权重护盘阵地",
                f"现价 {x.get('close_price', 0):.2f}",
                f"{x.get('pct_chg', 0):+.2f}%",
                f"主力 {format_yuan(x.get('main_net_amount', 0))}",
                f"5日 {format_yuan(x.get('main_net_5d', 0))}",
                x.get("signal_tag", ""),
                x.get("trade_date", ""),
            ]
        )

    for camp in nt.get("camps") or []:
        clbl = str(camp.get("label") or "国家队重仓")
        for x in camp.get("items") or []:
            act = x.get("change_action", "不变")
            dsh = float(x.get("delta_shares_wan") or 0.0)
            dsh_str = "新进建仓" if act == "新进" else (f"{dsh:+.1f}万股" if dsh else "持股不变")
            ws_bm.append(
                [
                    f"国家队·{clbl}",
                    x.get("code", ""),
                    x.get("name", ""),
                    x.get("industry", ""),
                    "、".join(x.get("concepts") or []),
                    x.get("holders_text", ""),
                    f"市值 {x.get('hold_value_yi', 0):.2f}亿 (占流{x.get('free_ratio_pct', 0):.2f}%)",
                    dsh_str,
                    f"主体数 {x.get('holder_count', 1)}",
                    act,
                    x.get("report_date", ""),
                ]
            )

    for r_i in range(2, ws_bm.max_row + 1):
        ws_bm.row_dimensions[r_i].height = 24
        cat_val = str(ws_bm.cell(row=r_i, column=1).value or "")
        sig_val = str(ws_bm.cell(row=r_i, column=10).value or "")
        for c_i in range(1, len(bm_headers) + 1):
            cell = ws_bm.cell(row=r_i, column=c_i)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(
                horizontal="left" if c_i in (3, 4, 5, 7, 8) else "center",
                vertical="center",
                wrap_text=(c_i in (3, 5)),
            )
        if "申购" in cat_val or sig_val in ("新进", "增仓", "🔥权重拉升护盘", "💰大资金净入", "🛡️ 权重拉升护盘", "📈 逆势/稳健托底"):
            ws_bm.cell(row=r_i, column=10).font = RED_FONT
            ws_bm.cell(row=r_i, column=10).fill = RED_BG
        elif "赎回" in cat_val or sig_val in ("减仓", "⚠️权重放量砸盘", "📉大资金净出", "📉 权重回调承压"):
            ws_bm.cell(row=r_i, column=10).font = AMBER_FONT
            ws_bm.cell(row=r_i, column=10).fill = AMBER_BG

    ws_bm.freeze_panes = "D2"
    ws_bm.auto_filter.ref = f"A1:{get_column_letter(len(bm_headers))}{ws_bm.max_row}"
    _apply_table_widths(ws_bm, [18, 10, 24, 15, 24, 15, 22, 16, 16, 15, 22])

    # ------------------------------------------------------------------
    # Sheet 13: 弱势板块逆势抗跌榜 ('该弱不弱即为强')
    # ------------------------------------------------------------------
    ct = report.counter_trend_resisters or {}
    ws_ct = wb.create_sheet("弱势板块逆势抗跌榜")
    ct_headers = [
        "序号",
        "抗跌强势分",
        "抗跌分层",
        "代码",
        "名称",
        "交易权限标记",
        "所属弱势板块",
        "板块当日跌幅(%)",
        "细分行业",
        "核心概念标签",
        "个股涨跌幅(%)",
        "相对板块超额(%)",
        "当日主力净额(万)",
        "主力净占比(%)",
        "近5日主力(万)",
        "5日净入天数",
        "成交额(亿)",
        "换手率(%)",
        "今日涨停",
        "叠加均线合一",
        "该弱不弱逻辑说明",
        "基本面评级",
        "最新财报与估值摘要",
    ]
    ws_ct.append(ct_headers)
    _style_header_row(ws_ct, 1, len(ct_headers))
    for i, x in enumerate(ct.get("items") or [], start=1):
        f_badge, f_sum = _fund_pair(x.get("code", ""))
        bt = x.get("board_type", "主板")
        perm = "⚠️创业板(需权限)" if bt == "创业板" else ("⚠️科创板(需权限)" if bt == "科创板" else ("北交所(需权限)" if bt == "北交所" else "主板(可直接买卖)"))
        ind_str = x.get("industry", "") + (f"·{x.get('sub_industry')}" if x.get("sub_industry") else "")
        ws_ct.append(
            [
                i,
                x.get("resilience_score", 0),
                x.get("tier", ""),
                x.get("code", ""),
                x.get("name", ""),
                perm,
                x.get("weak_sector", ""),
                x.get("sector_pct_chg", 0),
                ind_str,
                "、".join(x.get("concepts") or []),
                x.get("pct_chg", 0),
                x.get("excess_pct", 0),
                round(x.get("main_net_amount", 0) / 1e4, 1) if x.get("flow_source") == "sina" else "",
                x.get("main_net_pct", 0) if x.get("flow_source") == "sina" else "",
                round(x.get("main_net_5d", 0) / 1e4, 1) if x.get("flow_source") == "sina" else "",
                x.get("pos_days_5d", 0) if x.get("flow_source") == "sina" else "",
                round(x.get("turnover_amount", 0) / 1e8, 2),
                x.get("turnover_rate", 0),
                "涨停" if x.get("is_zt_today") else "",
                x.get("ma_align_stage", ""),
                x.get("resilience_note", ""),
                f_badge,
                f_sum,
            ]
        )
        r_i = i + 1
        ws_ct.row_dimensions[r_i].height = 28
        for c_i in range(1, len(ct_headers) + 1):
            cell = ws_ct.cell(row=r_i, column=c_i)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(
                horizontal="left" if c_i in (9, 10, 21, 23) else "center",
                vertical="center",
                wrap_text=(c_i in (10, 21, 23)),
            )
        _style_fund_cell(ws_ct, r_i, 22, f_badge)
        if x.get("tier") == "逆势大涨·领涨突围":
            ws_ct.cell(row=r_i, column=3).font = RED_FONT
            ws_ct.cell(row=r_i, column=3).fill = RED_BG
        elif x.get("tier") == "横盘抗跌·拒绝杀跌":
            ws_ct.cell(row=r_i, column=3).font = AMBER_FONT
            ws_ct.cell(row=r_i, column=3).fill = AMBER_BG
        if bt in ("创业板", "科创板"):
            ws_ct.cell(row=r_i, column=6).font = AMBER_FONT
            ws_ct.cell(row=r_i, column=6).fill = AMBER_BG
        ws_ct.cell(row=r_i, column=8).font = GREEN_FONT
        ws_ct.cell(row=r_i, column=11).font = RED_FONT if x.get("pct_chg", 0) >= 0 else GREEN_FONT
        ws_ct.cell(row=r_i, column=12).font = RED_FONT
        if x.get("flow_source") == "sina":
            ws_ct.cell(row=r_i, column=13).font = RED_FONT if x.get("main_net_amount", 0) >= 0 else GREEN_FONT

    ws_ct.freeze_panes = "F2"
    ws_ct.auto_filter.ref = f"A1:{get_column_letter(len(ct_headers))}{ws_ct.max_row}"
    _apply_table_widths(ws_ct, [6, 11, 18, 10, 12, 16, 13, 14, 18, 26, 13, 14, 15, 13, 14, 11, 11, 10, 9, 15, 48, 14, 48])

    # ------------------------------------------------------------------
    # Sheet 14: 高占比资金抢筹榜 (主力净入÷流通市值 + 主力净入÷成交额)
    # ------------------------------------------------------------------
    ci = report.capital_inflow_radar or {}
    ws_ci = wb.create_sheet("高占比资金抢筹榜")
    ci_headers = [
        "序号",
        "抢筹综合分",
        "抢筹分层",
        "次日双面定性",
        "次日潜力分",
        "砸盘风险分",
        "属性分组",
        "代码",
        "名称",
        "交易权限标记",
        "所属行业",
        "核心概念标签",
        "涨跌幅(%)",
        "收盘价",
        "占流通市值比(%)",
        "特大单占流比(%)",
        "占成交额比(%)",
        "当日主力净额(万)",
        "特大单净额(万)",
        "近5日主力(万)",
        "5日占流比(%)",
        "5日净入天数",
        "成交额(亿)",
        "换手率(%)",
        "流通市值(亿)",
        "今日涨停",
        "叠加均线合一",
        "次日上涨潜力依据",
        "次日砸盘风险隐患",
        "双口径抢筹拆解说明",
        "基本面评级",
        "最新财报与估值摘要",
    ]
    ws_ci.append(ci_headers)
    _style_header_row(ws_ci, 1, len(ci_headers))
    for i, x in enumerate(ci.get("items") or [], start=1):
        f_badge, f_sum = _fund_pair(x.get("code", ""))
        bt = x.get("board_type", "主板")
        perm = "⚠️创业板(需权限)" if bt == "创业板" else ("⚠️科创板(需权限)" if bt == "科创板" else ("北交所(需权限)" if bt == "北交所" else "主板(可直接买卖)"))
        ind_str = x.get("industry", "") + (f"·{x.get('sub_industry')}" if x.get("sub_industry") else "")
        is_bc = bool(x.get("is_bluechip"))
        v_code = str(x.get("t1_verdict_code") or "")
        ws_ci.append(
            [
                i,
                x.get("inflow_score", 0),
                x.get("tier", ""),
                x.get("t1_verdict_label", ""),
                x.get("t1_potential_score", 0),
                x.get("t1_dump_risk_score", 0),
                "权重蓝筹(置底)" if is_bc else "高弹性标的",
                x.get("code", ""),
                x.get("name", ""),
                perm,
                ind_str,
                "、".join(x.get("concepts") or []),
                x.get("pct_chg", 0),
                x.get("close_price", 0),
                x.get("main_net_mv_pct", 0),
                x.get("super_net_mv_pct", 0),
                x.get("main_net_pct", 0),
                round(x.get("main_net_amount", 0) / 1e4, 1),
                round(x.get("super_net_amount", 0) / 1e4, 1),
                round(x.get("main_net_5d", 0) / 1e4, 1),
                x.get("net_5d_mv_pct", 0),
                x.get("pos_days_5d", 0),
                round(x.get("turnover_amount", 0) / 1e8, 2),
                x.get("turnover_rate", 0),
                round(x.get("circulating_mv", 0) / 1e8, 2),
                "涨停" if x.get("is_zt_today") else "",
                x.get("ma_align_stage", ""),
                x.get("t1_potential_summary", ""),
                x.get("t1_dump_risk_summary", ""),
                x.get("inflow_note", ""),
                f_badge or x.get("fund_badge", ""),
                f_sum or x.get("fund_summary", ""),
            ]
        )
        r_i = i + 1
        ws_ci.row_dimensions[r_i].height = 28
        for c_i in range(1, len(ci_headers) + 1):
            cell = ws_ci.cell(row=r_i, column=c_i)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(
                horizontal="left" if c_i in (11, 12, 28, 29, 30, 32) else "center",
                vertical="center",
                wrap_text=(c_i in (12, 28, 29, 30, 32)),
            )
        _style_fund_cell(ws_ci, r_i, 31, f_badge or str(x.get("fund_badge") or ""))
        if x.get("tier") == "重金扫货·锁仓主升":
            ws_ci.cell(row=r_i, column=3).font = RED_FONT
            ws_ci.cell(row=r_i, column=3).fill = RED_BG
        elif x.get("tier") == "潜伏吸筹·暗中建仓":
            ws_ci.cell(row=r_i, column=3).font = AMBER_FONT
            ws_ci.cell(row=r_i, column=3).fill = AMBER_BG
        if v_code == "high_potential":
            ws_ci.cell(row=r_i, column=4).font = RED_FONT
            ws_ci.cell(row=r_i, column=4).fill = RED_BG
            ws_ci.cell(row=r_i, column=5).font = RED_FONT
        elif v_code == "high_dump_risk":
            ws_ci.cell(row=r_i, column=4).font = GREEN_FONT
            ws_ci.cell(row=r_i, column=4).fill = GREEN_BG
            ws_ci.cell(row=r_i, column=6).font = GREEN_FONT
        elif v_code == "potential_with_caution":
            ws_ci.cell(row=r_i, column=4).font = AMBER_FONT
            ws_ci.cell(row=r_i, column=4).fill = AMBER_BG
        if bt in ("创业板", "科创板"):
            ws_ci.cell(row=r_i, column=10).font = AMBER_FONT
            ws_ci.cell(row=r_i, column=10).fill = AMBER_BG
        ws_ci.cell(row=r_i, column=13).font = RED_FONT if x.get("pct_chg", 0) >= 0 else GREEN_FONT
        ws_ci.cell(row=r_i, column=15).font = RED_FONT
        ws_ci.cell(row=r_i, column=17).font = RED_FONT
        ws_ci.cell(row=r_i, column=18).font = RED_FONT

    ws_ci.freeze_panes = "J2"
    ws_ci.auto_filter.ref = f"A1:{get_column_letter(len(ci_headers))}{ws_ci.max_row}"
    _apply_table_widths(ws_ci, [6, 11, 18, 16, 11, 11, 14, 10, 12, 16, 18, 26, 11, 10, 14, 13, 13, 15, 14, 14, 12, 11, 11, 10, 13, 9, 15, 44, 46, 50, 14, 48])

    # ------------------------------------------------------------------
    # Sheet 15: 全维多模块共振严选 (跨全模块交叉验证核心标的)
    # ------------------------------------------------------------------
    om = report.omni_picks or {}
    ws_om = wb.create_sheet("全维多模块共振严选")
    om_headers = [
        "序号",
        "全维共振分",
        "共振维度数",
        "严选赛道分组",
        "代码",
        "名称",
        "板块权限",
        "所属行业",
        "核心概念",
        "涨跌幅(%)",
        "收盘价",
        "命中模块清单",
        "占流通市值比(%)",
        "主力净占比(%)",
        "成交额(亿)",
        "流通市值(亿)",
        "全方位入选逻辑拆解",
        "安全与排雷核验",
        "基本面评级",
        "最新财报与估值摘要",
    ]
    ws_om.append(om_headers)
    _style_header_row(ws_om, 1, len(om_headers))
    b_title_map = {b.get("key"): b.get("title", "") for b in (om.get("buckets") or [])}
    for i, x in enumerate(om.get("items") or [], start=1):
        f_badge, f_sum = _fund_pair(x.get("code", ""))
        bt = x.get("board_type", "主板")
        perm = "⚠️创业板(需权限)" if bt == "创业板" else ("⚠️科创板(需权限)" if bt == "科创板" else ("北交所(需权限)" if bt == "北交所" else "主板(可直接买卖)"))
        ws_om.append(
            [
                i,
                x.get("omni_score", 0),
                f"{x.get('dim_count', 0)}维共振",
                b_title_map.get(x.get("bucket"), x.get("bucket", "")),
                x.get("code", ""),
                x.get("name", ""),
                perm,
                x.get("industry", ""),
                "、".join(x.get("concepts") or []),
                x.get("pct_chg", 0),
                x.get("close_price", 0),
                " + ".join(x.get("dimensions") or []),
                x.get("main_net_mv_pct", 0),
                x.get("main_net_pct", 0),
                round(x.get("turnover_amount", 0) / 1e8, 2),
                round(x.get("circulating_mv", 0) / 1e8, 2),
                x.get("reason_summary", ""),
                x.get("safety_note", ""),
                f_badge or x.get("fund_badge", ""),
                f_sum or x.get("fund_summary", ""),
            ]
        )
        r_i = i + 1
        ws_om.row_dimensions[r_i].height = 30
        for c_i in range(1, len(om_headers) + 1):
            cell = ws_om.cell(row=r_i, column=c_i)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(
                horizontal="left" if c_i in (8, 9, 12, 17, 18, 20) else "center",
                vertical="center",
                wrap_text=(c_i in (9, 12, 17, 20)),
            )
        _style_fund_cell(ws_om, r_i, 19, f_badge or str(x.get("fund_badge") or ""))
        ws_om.cell(row=r_i, column=2).font = RED_FONT
        ws_om.cell(row=r_i, column=10).font = RED_FONT if x.get("pct_chg", 0) >= 0 else GREEN_FONT

    ws_om.freeze_panes = "G2"
    ws_om.auto_filter.ref = f"A1:{get_column_letter(len(om_headers))}{ws_om.max_row}"
    _apply_table_widths(ws_om, [6, 11, 11, 24, 10, 12, 16, 14, 24, 11, 10, 28, 14, 13, 11, 12, 56, 26, 14, 48])

    # ------------------------------------------------------------------
    # Sheet 16: 上期严选次日实盘验证与归因复盘
    # ------------------------------------------------------------------
    ov = report.omni_verification or {}
    ws_ov = wb.create_sheet("上期严选次日验证与归因")
    ov_headers = [
        "序号",
        "选股交易日",
        "验证交易日",
        "走势核验结论",
        "核心背离败因",
        "原严选赛道",
        "代码",
        "名称",
        "所属行业",
        "前日共振分",
        "前日涨幅(%)",
        "次日开盘(%)",
        "次日最高(%)",
        "次日最低(%)",
        "次日收盘(%)",
        "次日量比",
        "前日主力净入(万)",
        "次日主力净额(万)",
        "板块次日涨跌(%)",
        "完整走势验证与不一致深度归因结论",
    ]
    ws_ov.append(ov_headers)
    _style_header_row(ws_ov, 1, len(ov_headers))
    for i, x in enumerate(ov.get("items") or [], start=1):
        ws_ov.append(
            [
                i,
                ov.get("pick_date", ""),
                ov.get("verify_date", ""),
                x.get("verdict_label", ""),
                x.get("primary_cause", "") or "符合预期",
                x.get("bucket_title", ""),
                x.get("code", ""),
                x.get("name", ""),
                x.get("industry", ""),
                x.get("pick_score", 0),
                x.get("pick_pct_chg", 0),
                x.get("open_pct", 0),
                x.get("high_pct", 0),
                x.get("low_pct", 0),
                x.get("close_pct", 0),
                x.get("vol_chg_ratio", 1.0),
                round(x.get("pick_main_net", 0) / 1e4, 1),
                round(x.get("next_main_net", 0) / 1e4, 1) if x.get("has_next_flow") else "",
                x.get("sector_next_pct") if x.get("sector_next_pct") is not None else "",
                x.get("diagnosis", ""),
            ]
        )
        r_i = i + 1
        ws_ov.row_dimensions[r_i].height = 36
        for c_i in range(1, len(ov_headers) + 1):
            cell = ws_ov.cell(row=r_i, column=c_i)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(
                horizontal="left" if c_i in (9, 20) else "center",
                vertical="center",
                wrap_text=(c_i == 20),
            )
        st_code = x.get("status")
        if st_code == "matched":
            ws_ov.cell(row=r_i, column=4).font = RED_FONT
            ws_ov.cell(row=r_i, column=4).fill = RED_BG
        elif st_code == "diverged":
            ws_ov.cell(row=r_i, column=4).font = GREEN_FONT
            ws_ov.cell(row=r_i, column=5).font = AMBER_FONT
            ws_ov.cell(row=r_i, column=5).fill = AMBER_BG
        ws_ov.cell(row=r_i, column=15).font = RED_FONT if x.get("close_pct", 0) >= 0 else GREEN_FONT

    ws_ov.freeze_panes = "I2"
    ws_ov.auto_filter.ref = f"A1:{get_column_letter(len(ov_headers))}{ws_ov.max_row}"
    _apply_table_widths(ws_ov, [6, 12, 12, 20, 20, 24, 10, 12, 14, 11, 12, 12, 12, 12, 12, 10, 15, 15, 14, 68])

    # ------------------------------------------------------------------
    # Sheet 17: 华泰涨乐九转筹码与研报板块 (神奇九转 + 筹码峰 + 四档资金拆分 + 华泰研报/板块)
    # ------------------------------------------------------------------
    ht = report.huatai_radar or {}
    ws_ht = wb.create_sheet("华泰涨乐九转筹码与研报板块")
    ht_headers = [
        "序号",
        "涨乐特色分组",
        "代码",
        "名称",
        "所属行业",
        "华泰投研/板块标签",
        "涨跌幅(%)",
        "收盘价",
        "神奇九转序列",
        "筹码形态定性",
        "获利盘比例(%)",
        "90%筹码集中度(%)",
        "筹码平均成本",
        "四档大小单定性",
        "主力净额(万)",
        "超大单净额(万)",
        "大单净额(万)",
        "中单净额(万)",
        "小单散户净额(万)",
        "叠加均线合一",
    ]
    ws_ht.append(ht_headers)
    _style_header_row(ws_ht, 1, len(ht_headers))

    ht_rows_export: list[tuple[str, dict[str, Any]]] = []
    seen_ht_codes: set[str] = set()
    for pool_lbl, pool_items in [
        ("⛰️筹码单峰突破", ht.get("chip_breakout_pool") or []),
        ("💎九转绿7~9企稳", ht.get("td9_green_dip_pool") or []),
        ("🔥九转红8~9预警", ht.get("td9_red_warn_pool") or []),
        ("📊全池高弹性指标", ht.get("all_enriched_stocks") or []),
    ]:
        for it in pool_items:
            cd = str(it.get("code") or "")
            if not cd or cd in seen_ht_codes:
                continue
            seen_ht_codes.add(cd)
            ht_rows_export.append((pool_lbl, it))

    for i, (grp_lbl, x) in enumerate(ht_rows_export, start=1):
        td_cnt = int(x.get("td9_count") or 0)
        td_txt = x.get("td9_label") or (f"红{td_cnt}" if td_cnt > 0 else (f"绿{abs(td_cnt)}" if td_cnt < 0 else "—"))
        s_net = float(x.get("super_net_amount") or 0.0)
        m_net = float(x.get("main_net_amount") or 0.0)
        l_net = float(x.get("large_net_amount") or (m_net - s_net))
        mid_net = float(x.get("mid_net_amount") or 0.0)
        sm_net = float(x.get("small_net_amount") or 0.0)
        ws_ht.append(
            [
                i,
                grp_lbl,
                x.get("code", ""),
                x.get("name", ""),
                x.get("industry", ""),
                x.get("huatai_tag", "") or "—",
                x.get("pct_chg", 0),
                x.get("close_price", 0),
                td_txt,
                x.get("chip_peak_tag", ""),
                x.get("winner_pct", 0),
                x.get("chip_conc_90_pct", 0),
                x.get("chip_avg_cost", 0),
                x.get("order_split_tag", ""),
                round(m_net / 1e4, 1) if m_net else 0,
                round(s_net / 1e4, 1) if s_net else 0,
                round(l_net / 1e4, 1) if l_net else 0,
                round(mid_net / 1e4, 1) if mid_net else 0,
                round(sm_net / 1e4, 1) if sm_net else 0,
                x.get("ma_align_stage", ""),
            ]
        )
        r_i = i + 1
        ws_ht.row_dimensions[r_i].height = 26
        for c_i in range(1, len(ht_headers) + 1):
            cell = ws_ht.cell(row=r_i, column=c_i)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(horizontal="center", vertical="center")
        if "红8~9" in grp_lbl:
            ws_ht.cell(row=r_i, column=2).font = AMBER_FONT
            ws_ht.cell(row=r_i, column=2).fill = AMBER_BG
        elif "单峰突破" in grp_lbl:
            ws_ht.cell(row=r_i, column=2).font = RED_FONT
            ws_ht.cell(row=r_i, column=2).fill = RED_BG
        ws_ht.cell(row=r_i, column=7).font = RED_FONT if x.get("pct_chg", 0) >= 0 else GREEN_FONT
        ws_ht.cell(row=r_i, column=15).font = RED_FONT if m_net >= 0 else GREEN_FONT
        ws_ht.cell(row=r_i, column=16).font = RED_FONT if s_net >= 0 else GREEN_FONT

    ws_ht.freeze_panes = "E2"
    ws_ht.auto_filter.ref = f"A1:{get_column_letter(len(ht_headers))}{ws_ht.max_row}"
    _apply_table_widths(ws_ht, [6, 18, 10, 12, 14, 18, 11, 10, 18, 18, 13, 15, 13, 20, 14, 14, 14, 14, 15, 16])

    # ------------------------------------------------------------------
    # Sheet 18: 关键日期节点与主力动向研判 (交割日 / 法定节假日 / 重磅会议 / 结账排雷)
    # ------------------------------------------------------------------
    cal_r = report.calendar_radar or {}
    if cal_r.get("enabled") and (cal_r.get("events") or []):
        ws_cal = wb.create_sheet("关键日期与主力动向研判")
        cal_headers = [
            "序号",
            "节点状态",
            "节点类别",
            "影响级别",
            "关键日期/窗口",
            "关键节点名称",
            "历年主力资金博弈规律",
            "当日实盘主力动向判断",
            "重点敏感板块",
            "先手观察代表股",
        ]
        ws_cal.append(cal_headers)
        _style_header_row(ws_cal, 1, len(cal_headers))
        for idx_c, ev in enumerate(cal_r.get("events") or [], start=1):
            samp_txt = "、".join(
                f"{s.get('name')}({s.get('code')} {s.get('fund_badge', '')})"
                for s in (ev.get("sample_stocks") or [])
            )
            ws_cal.append(
                [
                    idx_c,
                    ev.get("offset_label", ""),
                    ev.get("category", ""),
                    ev.get("impact_level", ""),
                    ev.get("date_display", ""),
                    ev.get("title", ""),
                    ev.get("main_force_rule", ""),
                    ev.get("live_action_note", ""),
                    "、".join(ev.get("focus_sectors") or []),
                    samp_txt,
                ]
            )
            r_i = idx_c + 1
            ws_cal.row_dimensions[r_i].height = 38
            for c_i in range(1, len(cal_headers) + 1):
                cell = ws_cal.cell(row=r_i, column=c_i)
                cell.font = BODY_FONT
                cell.border = THIN_BORDER
                cell.alignment = Alignment(
                    horizontal="left" if c_i in (6, 7, 8, 9, 10) else "center",
                    vertical="center",
                    wrap_text=(c_i in (6, 7, 8, 9, 10)),
                )
            if ev.get("status") == "today":
                ws_cal.cell(row=r_i, column=2).font = RED_FONT
                ws_cal.cell(row=r_i, column=2).fill = RED_BG
            elif ev.get("status") == "imminent":
                ws_cal.cell(row=r_i, column=2).font = AMBER_FONT
                ws_cal.cell(row=r_i, column=2).fill = AMBER_BG
        ws_cal.freeze_panes = "F2"
        ws_cal.auto_filter.ref = f"A1:{get_column_letter(len(cal_headers))}{ws_cal.max_row}"
        _apply_table_widths(ws_cal, [6, 18, 13, 14, 18, 32, 48, 54, 24, 34])

    wb.save(out)
    return out
