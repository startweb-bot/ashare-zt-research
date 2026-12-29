"""CLI entry point for A-share daily limit-up & Dragon-Tiger List research program."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests

from .analyzer import build_daily_report, format_yuan
from .big_money import fetch_big_money_radar
from .capital_inflow import fetch_high_ratio_capital_inflow
from .counter_trend import fetch_counter_trend_resisters
from .exporter_excel import export_excel
from .exporter_html import export_html
from .exporter_pages import update_pages_site
from .fetcher import AShareFetcher, now_cst
from .models import DailyResearchReport
from .omni_verification import fetch_and_verify_previous_omni_picks
from .seal_monitor import fetch_seal_order_events


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="zt-research",
        description="A股每日涨停与龙虎榜深度调研程序：盘口指标 + 1分钟分时涨停过程 + 题材主线归类 + 龙虎榜席位拆解",
    )
    parser.add_argument(
        "--date",
        type=str,
        default=None,
        help="目标交易日（YYYYMMDD 或 YYYY-MM-DD）；省略时自动定位最近一个有效交易日",
    )
    parser.add_argument(
        "--today-only",
        action="store_true",
        help="自动定位最近一个已收盘的有效交易日（兼容旧参数，严格按北京时间 15:30 收盘门槛，不再错标非交易日）",
    )
    parser.add_argument(
        "--skip-if-exists",
        action="store_true",
        help="若 --site-dir 的 manifest.json 中该交易日已存在且龙虎榜数据完整，则跳过本次重复运行并返回 0",
    )
    parser.add_argument(
        "--require-lhb-today",
        action="store_true",
        help="定时任务保护：若目标为当日且北京时间早于 18:00 且龙虎榜尚未出齐(<10只)，安全跳过等待下一班次",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("reports"),
        help="报告输出目录（默认：./reports）",
    )
    parser.add_argument(
        "--site-dir",
        type=Path,
        default=None,
        help="GitHub Pages 静态站点目录（传入后自动复制 HTML 报告、更新历史索引 index.html 与 manifest.json）",
    )
    parser.add_argument(
        "--pages-url",
        type=str,
        default=os.environ.get("PAGES_URL", ""),
        help="GitHub Pages 公开访问根地址（用于可选 Webhook 摘要卡片中的报告直达链接）",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path("cache"),
        help="本地数据缓存目录（默认：./cache）",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="忽略本地缓存，强制重新从网络拉取最新数据",
    )
    parser.add_argument(
        "--no-intraday",
        action="store_true",
        help="跳过 1 分钟分时拉取（极速模式）",
    )
    parser.add_argument(
        "--no-concepts",
        action="store_true",
        help="跳过 F10 概念与主营业务拉取",
    )
    parser.add_argument(
        "--no-lhb",
        action="store_true",
        help="跳过龙虎榜总表与买卖前五席位拉取",
    )
    parser.add_argument(
        "--no-policy",
        action="store_true",
        help="跳过国家政策、新闻联播与财经快讯监测",
    )
    parser.add_argument(
        "--no-fund-flow",
        action="store_true",
        help="跳过新浪个股主力/特大单资金流向拉取",
    )
    parser.add_argument(
        "--no-shareholders",
        action="store_true",
        help="跳过 F10 十大流通股东、股东户数与限售解禁排雷拉取",
    )
    parser.add_argument(
        "--no-extra-factors",
        action="store_true",
        help="跳过大盘指数、260日趋势突破、两融净买与财务公告排雷拉取",
    )
    parser.add_argument(
        "--no-ths",
        action="store_true",
        help="跳过同花顺免Key板块资金流、概念驱动与领涨股交叉验证",
    )
    parser.add_argument(
        "--no-market-ma-scan",
        action="store_true",
        help="跳过全市场 5000+ 只非 ST A股的四线合一/三线合一扫描（极速模式）",
    )
    parser.add_argument(
        "--lhb-extra-limit",
        type=int,
        default=20,
        help="除全部涨停上榜股外，额外拉取买卖前五席位的非涨停龙虎榜股票数量上限（按净买额绝对值排序，默认 20）",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="并发拉取线程数（默认：4，建议不超过 6 以避免限流）",
    )
    parser.add_argument(
        "--export-json",
        action="store_true",
        help="同时导出完整结构化 JSON 数据",
    )
    return parser.parse_args(argv)


def _send_optional_webhooks(report: DailyResearchReport, html_name: str, pages_url: str) -> None:
    """Optionally notify Feishu / DingTalk / WeCom if webhook env vars are configured."""
    s = report.sentiment
    top_themes = "、".join(
        f"{cl.theme}({cl.count})"
        for cl in report.theme_clusters[:4]
        if cl.theme != "独立/公告题材"
    )
    top_lhb = "、".join(
        f"{x.name}({format_yuan(x.lhb_net_amount)})"
        for x in report.lhb_stocks[:3]
    )
    report_link = f"{pages_url.rstrip('/')}/reports/{html_name}" if pages_url else ""

    lines = [
        f"📊 A股每日涨停与龙虎榜复盘 ({report.trade_date})",
        f"• 涨停 {s.zt_count} 只（连板 {s.lianban_count} / 最高 {s.max_consecutive_boards}板）｜ 炸板 {s.zb_count} 只（封板率 {s.seal_rate_pct}%）｜ 跌停 {s.dt_count} 只",
        f"• 昨涨停均涨 {s.prev_zt_avg_pct:+.2f}%（红盘率 {s.prev_zt_red_rate_pct}%）｜ 连板晋级率 {s.lianban_promotion_rate_pct}%",
        f"• 核心题材：{top_themes or '分散'}",
    ]
    om = report.omni_picks or {}
    if om.get("enabled") and om.get("items"):
        omni_top = "、".join(
            f"{it['name']}({it.get('dim_count', 0)}维·{float(it.get('omni_score') or 0):.0f}分)"
            for it in (om.get("items") or [])[:4]
            if it.get("name")
        )
        lines.append(f"• 🎯 核心严选池（共 {om.get('total_selected', len(om.get('items') or []))} 只）：{omni_top}")
    ov = report.omni_verification or {}
    if ov.get("enabled") and int(ov.get("total_picks") or 0) > 0:
        lines.append(
            f"• 📋 上期({ov.get('pick_date')})严选次日回验：一致 {ov.get('matched_count', 0)}/{ov.get('total_picks', 0)} 只"
            f"（一致率 {float(ov.get('match_rate_pct') or 0):.1f}%｜均收 {float(ov.get('avg_close_pct') or 0):+.2f}% / "
            f"均高 {float(ov.get('avg_high_pct') or 0):+.2f}%）"
        )
    if s.lhb_count:
        lines.append(
            f"• 龙虎榜：{s.lhb_count} 只上榜（涨停 {s.zt_on_lhb_count} 只），机构净买 {format_yuan(s.lhb_inst_net_total)}；焦点：{top_lhb}"
        )
    if s.zt_pos_flow_count:
        pot_top = "、".join(
            [
                f"{st.name}({st.potential_score:.0f}分)"
                for st in sorted(report.zt_stocks, key=lambda x: (-x.potential_score, -x.main_net_amount))
                if st.potential_tier not in ("风险警示", "高位风向标")
            ][:3]
        )
        lines.append(
            f"• 涨停主力净流入 {format_yuan(s.zt_main_net_total)}（特大单 {format_yuan(s.zt_super_net_total)}）"
            + (f"｜潜力观察：{pot_top}" if pot_top else "")
        )
    if report.policy_signals:
        pol_str = "、".join(
            f"{ps.sector}({len(ps.matched_zt_codes)}涨停)" if ps.matched_zt_codes else ps.sector
            for ps in report.policy_signals[:3]
        )
        lines.append(f"• 国家政策共振（共 {s.policy_count} 条 / S级 {s.policy_s_count} 条）：{pol_str}")
    if report_link:
        lines.append(f"• 在线交互报告：{report_link}")
    text = "\n".join(lines)

    feishu = os.environ.get("FEISHU_WEBHOOK", "").strip()
    if feishu:
        try:
            requests.post(feishu, json={"msg_type": "text", "content": {"text": text}}, timeout=10)
            print("    已发送飞书 Webhook 复盘摘要")
        except Exception as exc:
            print(f"[warn] 飞书推送失败: {exc}")

    wecom = os.environ.get("WECOM_WEBHOOK", "").strip()
    if wecom:
        try:
            requests.post(wecom, json={"msgtype": "text", "text": {"content": text}}, timeout=10)
            print("    已发送企业微信 Webhook 复盘摘要")
        except Exception as exc:
            print(f"[warn] 企业微信推送失败: {exc}")

    dingtalk = os.environ.get("DINGTALK_WEBHOOK", "").strip()
    if dingtalk:
        try:
            requests.post(dingtalk, json={"msgtype": "text", "text": {"content": text}}, timeout=10)
            print("    已发送钉钉 Webhook 复盘摘要")
        except Exception as exc:
            print(f"[warn] 钉钉推送失败: {exc}")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    fetcher = AShareFetcher(
        cache_dir=args.cache_dir,
        use_cache=not args.refresh,
        max_workers=max(1, args.workers),
    )

    try:
        date_yyyymmdd = fetcher.resolve_trade_date(args.date, require_closed=True)
    except Exception as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 1

    date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
    print(f"==> 目标已收盘交易日：{date_dash}（当前北京时间：{now_cst().strftime('%Y-%m-%d %H:%M:%S')}）")

    # Idempotency check for scheduled / safety-net runs
    if args.skip_if_exists and args.site_dir is not None:
        manifest_path = Path(args.site_dir) / "manifest.json"
        if manifest_path.exists():
            try:
                existing = json.loads(manifest_path.read_text(encoding="utf-8"))
                matched = next((x for x in existing if str(x.get("trade_date")) == date_dash), None)
                if matched and (args.no_lhb or int(matched.get("lhb_count") or 0) > 0):
                    print(
                        f"[skip] {date_dash} 报告已存在且数据完整（涨停 {matched.get('zt_count')} 只 / "
                        f"龙虎榜 {matched.get('lhb_count')} 只），跳过重复生成。"
                    )
                    return 0
            except Exception:
                pass

    zt_df = fetcher.fetch_zt_pool(date_yyyymmdd, allow_empty=args.today_only)
    if zt_df.empty:
        if args.today_only:
            print(f"[skip] {date_dash} 为非交易日或收盘数据尚未发布，已安全跳过。")
            return 0
        print(f"[error] {date_dash} 无涨停池数据（可能为非交易日或收盘数据尚未更新）。", file=sys.stderr)
        return 1

    zb_df = fetcher.fetch_zb_pool(date_yyyymmdd)
    dt_df = fetcher.fetch_dt_pool(date_yyyymmdd)
    prev_zt_df = fetcher.fetch_prev_zt_pool(date_yyyymmdd)
    lhb_df = fetcher.fetch_lhb_summary(date_yyyymmdd) if not args.no_lhb else None
    seal_events_raw = fetch_seal_order_events(fetcher, date_yyyymmdd)

    lhb_unique = lhb_df["代码"].nunique() if (lhb_df is not None and not lhb_df.empty) else 0
    if args.require_lhb_today and not args.no_lhb:
        now = now_cst()
        if date_dash == now.strftime("%Y-%m-%d") and now.hour < 18 and lhb_unique < 10:
            print(
                f"[skip] {date_dash} 龙虎榜尚未出齐（当前仅 {lhb_unique} 只，北京时间 {now.strftime('%H:%M')}），"
                "已安全跳过，等待晚间班次生成完整报告。"
            )
            return 0
    print(
        f"    已获取基础股池：涨停 {len(zt_df)} 只｜炸板 {len(zb_df)} 只｜跌停 {len(dt_df)} 只｜"
        f"昨日涨停 {len(prev_zt_df)} 只｜龙虎榜 {lhb_unique} 只"
    )

    # Batch concepts & intraday for all ZT stocks
    batch_items: list[tuple[str, float]] = []
    zt_code_set: set[str] = set()
    for _, row in zt_df.iterrows():
        code = str(row.get("代码", "")).zfill(6)
        zt_code_set.add(code)
        close_p = float(row.get("最新价", 0.0) or 0.0)
        pct = float(row.get("涨跌幅", 0.0) or 0.0)
        est_pre = round(close_p / (1.0 + pct / 100.0), 4) if (100.0 + pct) != 0 else close_p
        batch_items.append((code, est_pre))

    if not args.no_concepts or not args.no_intraday:
        print(
            f"    正在拉取 {len(batch_items)} 只涨停股的"
            f"{'精准概念' if not args.no_concepts else ''}"
            f"{'与' if (not args.no_concepts and not args.no_intraday) else ''}"
            f"{'1分钟分时过程' if not args.no_intraday else ''}（已开启本地缓存）..."
        )
    concepts_map, intraday_map = fetcher.fetch_batch_details(
        batch_items,
        date_yyyymmdd,
        fetch_intraday=not args.no_intraday,
        fetch_concepts=not args.no_concepts,
    )

    intraday_ok = sum(1 for v in intraday_map.values() if v.get("bars"))
    concepts_ok = sum(1 for v in concepts_map.values() if v.get("concepts"))
    print(f"    涨停补全完成：分时轨迹 {intraday_ok}/{len(batch_items)} 只｜精准概念 {concepts_ok}/{len(batch_items)} 只")

    # Individual stock capital flow (Sina MoneyFlow)
    fund_flow_map: dict[str, dict] = {}
    if not args.no_fund_flow:
        print(f"    正在拉取 {len(batch_items)} 只涨停股的主力/特大单资金流向（含近5日累计）...")
        fund_flow_map = fetcher.fetch_batch_fund_flow([c for c, _ in batch_items], date_yyyymmdd)
        ff_ok = sum(1 for v in fund_flow_map.values() if v.get("day"))
        print(f"    资金流向补全完成：{ff_ok}/{len(batch_items)} 只")

    # Shareholder structure, chip concentration & upcoming unlock check (F10)
    shareholders_map: dict[str, dict] = {}
    if not args.no_shareholders:
        print(f"    正在拉取 {len(batch_items)} 只涨停股的股东持股比例、筹码集中度与限售解禁预警...")
        shareholders_map = fetcher.fetch_batch_shareholders([c for c, _ in batch_items], date_yyyymmdd)
        sh_ok = sum(1 for v in shareholders_map.values() if v.get("top_holders") or v.get("holder_num"))
        print(f"    股东筹码补全完成：{sh_ok}/{len(batch_items)} 只")

    # Broad market overview, 260d K-line trend/breakout, benchmark deviation indices, margin & F10 financials/ann
    market_overview_raw: dict = {}
    benchmark_series: dict[str, dict[str, float]] = {}
    kline_map: dict[str, dict] = {}
    margin_map: dict[str, dict] = {}
    finance_ann_map: dict[str, dict] = {}
    if not args.no_extra_factors:
        print("    正在拉取大盘指数与异动基准指数、260日趋势突破、两融净买与最新财报/公告...")
        market_overview_raw = fetcher.fetch_market_overview(date_yyyymmdd)
        benchmark_series = fetcher.fetch_benchmark_series(date_yyyymmdd)
        kline_map = fetcher.fetch_batch_kline_metrics([c for c, _ in batch_items], date_yyyymmdd)
        margin_map = fetcher.fetch_margin_financing(date_yyyymmdd)
        finance_ann_map = fetcher.fetch_batch_finance_and_ann([c for c, _ in batch_items], date_yyyymmdd)
        kl_ok = sum(1 for v in kline_map.values() if v.get("ma_status"))
        fa_ok = sum(1 for v in finance_ann_map.values() if v.get("fin_report_type") or v.get("announcements"))
        mg_hit = sum(1 for c, _ in batch_items if c in margin_map)
        print(
            f"    进阶因子补全完成：大盘指数 {len(market_overview_raw.get('indices') or [])} 个｜"
            f"异动基准 {len(benchmark_series)} 个｜趋势日K {kl_ok}/{len(batch_items)}｜"
            f"两融命中 {mg_hit} 只｜财务公告 {fa_ok}/{len(batch_items)}"
        )

    # Batch LHB top-5 seats: all ZT stocks on LHB + top N non-ZT LHB stocks by abs(net buy)
    lhb_seats_map: dict[str, dict] = {}
    if not args.no_lhb and lhb_df is not None and not lhb_df.empty:
        lhb_codes_zt: list[str] = []
        lhb_non_zt_scored: list[tuple[str, float]] = []
        seen_c: set[str] = set()
        for _, row in lhb_df.iterrows():
            c = str(row.get("代码", "")).zfill(6)
            if c in seen_c:
                continue
            seen_c.add(c)
            if c in zt_code_set:
                lhb_codes_zt.append(c)
            else:
                lhb_non_zt_scored.append((c, abs(float(row.get("龙虎榜净买额") or 0.0))))
        lhb_non_zt_scored.sort(key=lambda x: -x[1])
        seat_targets = lhb_codes_zt + [c for c, _ in lhb_non_zt_scored[: max(0, args.lhb_extra_limit)]]
        print(
            f"    正在拉取 {len(seat_targets)} 只龙虎榜个股的买卖前五席位（含全部 {len(lhb_codes_zt)} 只涨停上榜股）..."
        )
        lhb_seats_map = fetcher.fetch_batch_lhb_seats(seat_targets, date_yyyymmdd)
        seats_ok = sum(1 for v in lhb_seats_map.values() if v.get("buy") or v.get("sell"))
        print(f"    龙虎榜席位补全完成：{seats_ok}/{len(seat_targets)} 只")

        # Enrich all non-ZT LHB stocks with industry & core concepts (cached, ~1-2s)
        lhb_need_concepts = [c for c in seen_c if c not in concepts_map]
        if lhb_need_concepts and not args.no_concepts:
            lhb_c_map, _ = fetcher.fetch_batch_details(
                [(c, 0.0) for c in lhb_need_concepts],
                date_yyyymmdd,
                fetch_intraday=False,
                fetch_concepts=True,
            )
            concepts_map.update(lhb_c_map)

    # National policy, CCTV Xinwen Lianbo & macro flashes
    cctv_date, cctv_rows, gov_rows, flash_rows = "", [], [], []
    if not args.no_policy:
        print("    正在拉取国家政策、新闻联播与财联社/东财重点要闻...")
        cctv_date, cctv_rows = fetcher.fetch_cctv_news(date_yyyymmdd)
        gov_rows = fetcher.fetch_gov_policies(date_yyyymmdd)
        flash_rows = fetcher.fetch_policy_flash_news(date_yyyymmdd)
        print(
            f"    政策源补全完成：新闻联播({cctv_date or '无'}) {len(cctv_rows)} 条｜"
            f"政府网/部委 {len(gov_rows)} 条｜财经电报 {len(flash_rows)} 条"
        )

    # Big-money institutional holdings, ETF daily creation/redemption & CSI300 heavyweight moves
    big_money_radar_raw: dict = {}
    if not args.no_policy:
        print("    正在拉取大资金持仓(公募/社保/险资/QFII)、ETF每日申赎调仓与沪深300权重股变动...")
        big_money_radar_raw = fetch_big_money_radar(fetcher, date_yyyymmdd)
        if big_money_radar_raw.get("enabled"):
            ef = big_money_radar_raw.get("etf_flows") or {}
            hw = big_money_radar_raw.get("heavyweights") or {}
            ih = big_money_radar_raw.get("institutional_holdings") or {}
            nt = big_money_radar_raw.get("national_team") or {}
            nt_camps = nt.get("camps") or []
            print(
                f"    大资金/ETF/权重补全完成：ETF净申赎({ef.get('prev_date','')}→{ef.get('trade_date','')}) "
                f"宽基 {ef.get('broad_net_yi',0):+.1f}亿 / 行业 {ef.get('sector_net_yi',0):+.1f}亿｜"
                f"沪深300权重Top30 涨{hw.get('up_count',0)}跌{hw.get('down_count',0)} 主力{hw.get('total_main_net_yi',0):+.1f}亿｜"
                f"四大机构重仓({ih.get('report_date','无')}) {len(ih.get('groups') or [])}组｜"
                f"国家队专项({nt.get('report_date','无')}) {len(nt_camps)}大阵营"
            )

    # Tonghuashun (同花顺) zero-key sector fund flow & optional Fuyao official API enrichment
    ths_sector_raw: dict = {}
    fuyao_raw: dict = {}
    if not args.no_ths:
        print("    正在拉取同花顺免Key概念/行业资金流向与官方领涨股（交叉验证）...")
        ths_sector_raw = fetcher.fetch_ths_sector_snapshot(date_yyyymmdd)
        if ths_sector_raw.get("skipped_historical"):
            print("    同花顺实时板块快照仅适用于最新收盘交易日，历史补跑自动跳过防未来数据污染。")
        else:
            print(
                f"    同花顺交叉源补全完成：概念板块 {len(ths_sector_raw.get('concepts') or [])} 个｜"
                f"行业板块 {len(ths_sector_raw.get('industries') or [])} 个｜驱动事件 {len(ths_sector_raw.get('drivers') or [])} 条"
            )
        fuyao_raw = fetcher.fetch_fuyao_enrichment(date_yyyymmdd)
        if fuyao_raw.get("enabled"):
            f_errs = fuyao_raw.get("errors") or []
            print(
                f"    同花顺扶摇 API ({fuyao_raw.get('status')}): "
                f"涨停池 {len(fuyao_raw.get('limit_up_map') or {})} 只｜"
                f"热股榜 {len(fuyao_raw.get('hot_map') or {})} 只｜"
                f"官方异动监控 {len(fuyao_raw.get('monitor_map') or {})} 只"
                + (f"｜异常: {'; '.join(f_errs[:2])}" if f_errs else "")
            )

    # Full-market A-share 四线合一 / 三线合一 scanner (~5,300 non-ST stocks, ~45s first run, cached)
    market_ma_scan_raw: dict = {}
    if not args.no_market_ma_scan:
        print("    正在扫描全市场非 ST A股（5000+只）的四线合一 / 三线合一形态（已开启缓存）...")
        market_ma_scan_raw = fetcher.fetch_market_ma_scan(date_yyyymmdd, scan_workers=16)
        sc = market_ma_scan_raw.get("stage_counts") or {}
        print(
            f"    全市场均线合一扫描完成：扫描 {market_ma_scan_raw.get('scanned_count', 0)} 只｜"
            f"四线突破 {sc.get('四线合一·刚突破', 0)} / 四线粘合 {sc.get('四线合一·紧密粘合', 0)} / "
            f"三线突破 {sc.get('三线合一·刚突破', 0)} / 三线粘合 {sc.get('三线合一·紧密粘合', 0)} 只"
        )

    # Weak-sector counter-trend strength scanner ('该弱不弱即为强')
    counter_trend_raw: dict = {}
    print("    正在扫描弱势下跌板块中的「逆势走强 / 横盘抗跌（该弱不弱即为强）」标的...")
    ma_stage_by_code = {
        str(x.get("code") or "").zfill(6): str(x.get("ma_align_stage") or "")
        for x in (market_ma_scan_raw.get("items") or [])
    }
    counter_trend_raw = fetch_counter_trend_resisters(
        fetcher=fetcher,
        date_yyyymmdd=date_yyyymmdd,
        zt_code_set=zt_code_set,
        ma_align_map=ma_stage_by_code,
        fuyao_hot_map=(fuyao_raw.get("hot_map") or {}),
        ths_industries=(ths_sector_raw.get("industries") or []),
    )
    if counter_trend_raw.get("enabled"):
        tc = counter_trend_raw.get("tier_counts") or {}
        print(
            f"    逆势抗跌扫描完成：弱势板块 {counter_trend_raw.get('weak_sector_count', 0)} 个｜"
            f"逆势大涨 {tc.get('逆势大涨·领涨突围', 0)} / 逆势收红 {tc.get('逆势收红·抗跌走稳', 0)} / "
            f"横盘抗跌 {tc.get('横盘抗跌·拒绝杀跌', 0)} 只（精选 {len(counter_trend_raw.get('items') or [])} 只，"
            f"主力净入托盘 {counter_trend_raw.get('main_inflow_count', 0)} 只）"
        )

    # Full-market high-ratio capital inflow scanner ('资金高占比抢筹雷达')
    capital_inflow_raw: dict = {}
    if not args.no_fund_flow:
        print("    正在扫描全市场「高占比资金抢筹（主力净流入占流通市值比 + 占成交额比）」标的...")
        seed_quotes: dict[str, dict] = {}
        for _, r_zt in zt_df.iterrows():
            c_z = str(r_zt.get("代码", "")).zfill(6)
            if c_z:
                seed_quotes[c_z] = {
                    "name": str(r_zt.get("名称", "")).strip(),
                    "close_price": float(r_zt.get("最新价") or 0.0),
                    "pct_chg": float(r_zt.get("涨跌幅") or 0.0),
                    "turnover_amount": float(r_zt.get("成交额") or 0.0),
                    "turnover_rate": float(r_zt.get("换手率") or 0.0),
                    "circulating_mv": float(r_zt.get("流通市值") or 0.0),
                    "industry": str((concepts_map.get(c_z) or {}).get("industry") or r_zt.get("所属行业") or ""),
                    "sub_industry": str((concepts_map.get(c_z) or {}).get("sub_industry") or ""),
                    "concepts": list((concepts_map.get(c_z) or {}).get("concepts") or []),
                }
        for _, r_zb in zb_df.iterrows():
            c_b = str(r_zb.get("代码", "")).zfill(6)
            if c_b and c_b not in seed_quotes:
                seed_quotes[c_b] = {
                    "name": str(r_zb.get("名称", "")).strip(),
                    "close_price": float(r_zb.get("最新价") or 0.0),
                    "pct_chg": float(r_zb.get("涨跌幅") or 0.0),
                    "turnover_amount": float(r_zb.get("成交额") or 0.0),
                    "turnover_rate": float(r_zb.get("换手率") or 0.0),
                    "circulating_mv": float(r_zb.get("流通市值") or 0.0),
                    "industry": str(r_zb.get("所属行业") or ""),
                }
        for m_it in (market_ma_scan_raw.get("items") or []):
            c_m = str(m_it.get("code") or "").zfill(6)
            if c_m and c_m not in seed_quotes:
                seed_quotes[c_m] = {
                    "name": str(m_it.get("name") or "").strip(),
                    "close_price": float(m_it.get("close_price") or 0.0),
                    "pct_chg": float(m_it.get("pct_chg") or 0.0),
                    "turnover_amount": float(m_it.get("turnover_amount") or 0.0),
                    "turnover_rate": float(m_it.get("turnover_rate") or 0.0),
                    "circulating_mv": float(m_it.get("circulating_mv") or 0.0),
                    "industry": str(m_it.get("industry") or ""),
                    "sub_industry": str(m_it.get("sub_industry") or ""),
                    "concepts": list(m_it.get("concepts") or []),
                }
        for ct_it in (counter_trend_raw.get("items") or []):
            c_t = str(ct_it.get("code") or "").zfill(6)
            if c_t and c_t not in seed_quotes:
                seed_quotes[c_t] = {
                    "name": str(ct_it.get("name") or "").strip(),
                    "close_price": float(ct_it.get("close_price") or 0.0),
                    "pct_chg": float(ct_it.get("pct_chg") or 0.0),
                    "turnover_amount": float(ct_it.get("turnover_amount") or 0.0),
                    "turnover_rate": float(ct_it.get("turnover_rate") or 0.0),
                    "circulating_mv": float(ct_it.get("circulating_mv") or 0.0),
                    "industry": str(ct_it.get("industry") or ""),
                    "sub_industry": str(ct_it.get("sub_industry") or ""),
                    "concepts": list(ct_it.get("concepts") or []),
                }

        capital_inflow_raw = fetch_high_ratio_capital_inflow(
            fetcher=fetcher,
            date_yyyymmdd=date_yyyymmdd,
            zt_code_set=zt_code_set,
            ma_align_map=ma_stage_by_code,
            fuyao_hot_map=(fuyao_raw.get("hot_map") or {}),
            seed_quotes=seed_quotes,
        )
        if capital_inflow_raw.get("enabled"):
            ci_tc = capital_inflow_raw.get("tier_counts") or {}
            print(
                f"    高占比资金抢筹扫描完成：高弹性 {capital_inflow_raw.get('elastic_count', 0)} 只"
                f"（主升 {ci_tc.get('重金扫货·锁仓主升', 0)} / 未涨停抢筹 {ci_tc.get('未涨停重金抢筹', 0)} / "
                f"潜伏吸筹 {ci_tc.get('潜伏吸筹·暗中建仓', 0)}）｜蓝筹单列 {capital_inflow_raw.get('bluechip_count', 0)} 只"
            )

    # T+1 Next-Day Verification & Post-Mortem of Previous Day's Omni-Resonance Picks
    print("    正在回验上一交易日「核心严选池」今日实际走势并生成不一致深度归因结论...")
    zb_code_set = {str(r.get("代码", "")).zfill(6) for _, r in zb_df.iterrows()} if not zb_df.empty else set()
    dt_code_set = {str(r.get("代码", "")).zfill(6) for _, r in dt_df.iterrows()} if not dt_df.empty else set()
    sh_pct = 0.0
    for ix in (market_overview_raw.get("indices") or []):
        if "上证" in str(ix.get("name") or ""):
            sh_pct = float(ix.get("pct_chg") or 0.0)
            break
    omni_verification_raw = fetch_and_verify_previous_omni_picks(
        fetcher=fetcher,
        date_yyyymmdd=date_yyyymmdd,
        today_zt_codes=zt_code_set,
        today_zb_codes=zb_code_set,
        today_dt_codes=dt_code_set,
        ths_industries=(ths_sector_raw.get("industries") or []),
        sh_index_pct=sh_pct,
        out_dir=args.out_dir,
        site_dir=args.site_dir,
        pages_url=args.pages_url,
    )
    if omni_verification_raw.get("enabled"):
        print(
            f"    上期严选池({omni_verification_raw.get('pick_date')})次日验证完成："
            f"共 {omni_verification_raw.get('total_picks', 0)} 只｜"
            f"符合预期 {omni_verification_raw.get('matched_count', 0)} 只"
            f"（一致率 {omni_verification_raw.get('match_rate_pct', 0):.1f}% / "
            f"给溢价率 {omni_verification_raw.get('profit_opp_rate_pct', 0):.1f}%）｜"
            f"不一致归因 {omni_verification_raw.get('diverged_count', 0)} 只"
        )

    report = build_daily_report(
        date_yyyymmdd=date_yyyymmdd,
        zt_df=zt_df,
        zb_df=zb_df,
        dt_df=dt_df,
        prev_zt_df=prev_zt_df,
        concepts_map=concepts_map,
        intraday_map=intraday_map,
        lhb_df=lhb_df,
        lhb_seats_map=lhb_seats_map,
        cctv_date=cctv_date,
        cctv_rows=cctv_rows,
        gov_rows=gov_rows,
        flash_rows=flash_rows,
        fund_flow_map=fund_flow_map,
        shareholders_map=shareholders_map,
        market_overview_raw=market_overview_raw,
        kline_map=kline_map,
        margin_map=margin_map,
        finance_ann_map=finance_ann_map,
        benchmark_series=benchmark_series,
        ths_sector_raw=ths_sector_raw,
        fuyao_raw=fuyao_raw,
        market_ma_scan_raw=market_ma_scan_raw,
        big_money_radar_raw=big_money_radar_raw,
        counter_trend_raw=counter_trend_raw,
        capital_inflow_raw=capital_inflow_raw,
        omni_verification_raw=omni_verification_raw,
        seal_events_raw=seal_events_raw,
        fetcher=fetcher,
    )
    if (report.omni_picks or {}).get("enabled"):
        fetcher._write_json_cache(fetcher._day_cache_dir(date_yyyymmdd) / "omni_picks.json", report.omni_picks)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    html_path = export_html(report, args.out_dir / f"zt_report_{date_yyyymmdd}.html")
    xlsx_path = export_excel(report, args.out_dir / f"zt_report_{date_yyyymmdd}.xlsx")

    extra_paths: list[Path] = []
    if args.export_json:
        json_path = args.out_dir / f"zt_report_{date_yyyymmdd}.json"
        json_payload = {
            "trade_date": report.trade_date,
            "generated_at": report.generated_at,
            "market_overview": report.market_overview.to_dict(),
            "sentiment": report.sentiment.to_dict(),
            "zt_stocks": [s.to_dict() for s in report.zt_stocks],
            "zb_stocks": [z.to_dict() for z in report.zb_stocks],
            "dt_stocks": [d.to_dict() for d in report.dt_stocks],
            "prev_zt_stocks": [p.to_dict() for p in report.prev_zt_stocks],
            "lhb_stocks": [x.to_dict() for x in report.lhb_stocks],
            "policy_items": [p.to_dict() for p in report.policy_items],
            "policy_signals": [ps.to_dict() for ps in report.policy_signals],
            "ths_snapshot": report.ths_snapshot,
            "big_money_radar": report.big_money_radar,
            "counter_trend_resisters": report.counter_trend_resisters,
            "capital_inflow_radar": report.capital_inflow_radar,
            "omni_picks": report.omni_picks,
            "omni_verification": report.omni_verification,
            "huatai_radar": report.huatai_radar,
            "lhb_hot_money_radar": report.lhb_hot_money_radar,
            "market_ma_scan_meta": report.market_ma_scan_meta,
            "market_ma_align_stocks": [m.to_dict() for m in report.market_ma_align_stocks],
        }
        json_path.write_text(json.dumps(json_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        extra_paths.append(json_path)

    pages_index: Path | None = None
    if args.site_dir is not None:
        pages_index = update_pages_site(report, html_path, args.site_dir)

    _send_optional_webhooks(report, html_path.name, args.pages_url)

    # Console summary
    s = report.sentiment
    mo = report.market_overview
    print("\n" + "=" * 68)
    print(f"📊 A股涨停、龙虎榜、资金与政策综合复盘 ({report.trade_date})")
    print("=" * 68)
    if mo.indices:
        ix_line = " | ".join(f"{ix.name} {ix.close:.2f}({ix.pct_chg:+.2f}%)" for ix in mo.indices)
        print(f"大盘: {ix_line}")
        if mo.total_market_amount > 0:
            amt_s = f"{mo.total_market_amount / 1e12:.2f}万亿" if mo.total_market_amount >= 1e12 else format_yuan(mo.total_market_amount)
            sign = "+" if mo.amount_delta >= 0 else "-"
            print(f"沪深总成交: {amt_s} (较昨日 {sign}{format_yuan(abs(mo.amount_delta))} / {mo.amount_delta_pct:+.1f}%)")
    print(
        f"涨停: {s.zt_count}只 (连板 {s.lianban_count} / 首板 {s.shouban_count}) | "
        f"炸板: {s.zb_count}只 (封板率 {s.seal_rate_pct}%) | 跌停: {s.dt_count}只"
    )
    print(
        f"最高连板: {s.max_consecutive_boards}连板 | "
        f"昨涨停均涨: {s.prev_zt_avg_pct:+.2f}% (红盘率 {s.prev_zt_red_rate_pct}%) | "
        f"连板晋级率: {s.lianban_promotion_rate_pct}%"
    )
    print(
        f"涨停合计成交: {format_yuan(s.total_zt_turnover)} | 合计封单: {format_yuan(s.total_zt_seal)} | "
        f"龙虎榜: {s.lhb_count}只 (涨停上榜 {s.zt_on_lhb_count}只, 机构净买 {format_yuan(s.lhb_inst_net_total)})"
    )
    print("\n🔥 核心题材主线 Top 5:")
    for cl in report.theme_clusters[:5]:
        top_names = "、".join(
            f"{x.name}({x.zt_stats_label})" if x.consecutive_boards >= 2 else x.name
            for x in cl.stocks[:5]
        )
        print(f"  - {cl.theme} ({cl.count}只, 最高{cl.max_boards}板, 封单{format_yuan(cl.total_seal_amount)}): {top_names}")

    if report.lhb_stocks:
        print("\n🐉 龙虎榜涨停焦点 Top 5:")
        for item in [x for x in report.lhb_stocks if x.is_zt_today][:5]:
            print(f"  - {item.name}({item.code}) [{item.chip_verdict}]: {item.lhb_summary}")

    if report.zt_stocks:
        ranked_pot = sorted(report.zt_stocks, key=lambda x: (-x.potential_score, -x.main_net_amount))
        print(
            f"\n💰 涨停池主力资金合计: {format_yuan(s.zt_main_net_total)} "
            f"(特大单 {format_yuan(s.zt_super_net_total)}, 净流入 {s.zt_pos_flow_count}/{s.zt_count}只)"
        )
        print("⭐ 多因子潜力观察 Top 5（客观量化复盘参考，非投资建议）:")
        for st in ranked_pot[:5]:
            print(
                f"  - [{st.potential_score:.0f}分|{st.potential_tier}] {st.name}({st.code}) {st.zt_stats_label} "
                f"| 主力{format_yuan(st.main_net_amount)}({st.main_net_pct:+.1f}%) / 实流{format_yuan(st.real_free_mv)} "
                f"| {' / '.join(st.potential_highlights[:3])}"
            )
        unlock_alerts = [st for st in report.zt_stocks if st.unlock_warning]
        if unlock_alerts:
            print(f"\n⚠️ 近期大额限售解禁排雷预警（共 {len(unlock_alerts)} 只）:")
            for st in unlock_alerts:
                print(
                    f"  - {st.name}({st.code}) {st.zt_stats_label}: {st.upcoming_unlock_date} "
                    f"({st.upcoming_unlock_days}天后) 解禁 {st.upcoming_unlock_ratio_pct:.2f}% ({st.upcoming_unlock_type})"
                )
        anomaly_alerts = [
            st
            for st in report.zt_stocks
            if st.anomaly_control_stage in ("已触严重异动", "强控异动区", "控异动预警")
        ]
        if anomaly_alerts:
            stage_ord = {"已触严重异动": 0, "强控异动区": 1, "控异动预警": 2}
            anomaly_alerts.sort(key=lambda x: (stage_ord.get(x.anomaly_control_stage, 9), -x.dev_10d_pct))
            print(f"\n🚦 控异动阶段监测（共 {len(anomaly_alerts)} 只进入控异动警戒区）:")
            for st in anomaly_alerts:
                if st.next_day_safe_gain_pct is not None:
                    cap_txt = f"明日压异动上限 {st.next_day_safe_gain_pct:+.2f}%"
                elif st.anomaly_control_stage == "已触严重异动":
                    cap_txt = "超跌负向严重异动监控期" if getattr(st, "severe_direction", "") == "down" else "已入10日重点监控期"
                elif getattr(st, "est_boards_to_severe", None) is not None:
                    cap_txt = f"预计约 {st.est_boards_to_severe:.1f} 板触{getattr(st, 'tightest_severe_rule', '') or '严重异动'}"
                else:
                    cap_txt = "关注后续连板偏离"
                print(
                    f"  - [{st.anomaly_control_stage}] {st.name}({st.code}) {st.zt_stats_label} "
                    f"| 基准:{st.anomaly_benchmark} 10日偏离{st.dev_10d_pct:+.1f}% / 30日偏离{st.dev_30d_pct:+.1f}% "
                    f"/ 10日异动{st.normal_anomaly_10d_count}/{st.normal_anomaly_10d_limit}次 | {cap_txt}"
                )
        ma_hits = [st for st in report.zt_stocks if st.ma_align_stage != "未粘合"]
        if ma_hits:
            ma_ord = {
                "四线合一·刚突破": 0,
                "四线合一·紧密粘合": 1,
                "三线合一·刚突破": 2,
                "三线合一·紧密粘合": 3,
            }
            ma_hits.sort(
                key=lambda x: (
                    ma_ord.get(x.ma_align_stage, 9),
                    min(x.ma4_spread_pct, x.ma3_spread_pct),
                )
            )
            print(f"\n🧲 四线合一 / 三线合一检测（共命中 {len(ma_hits)} 只涨停股）:")
            for st in ma_hits:
                is4 = st.ma_align_stage.startswith("四线")
                cur_sp = st.ma4_spread_pct if is4 else st.ma3_spread_pct
                pre_sp = st.ma4_pre_min_spread_pct if is4 else st.ma3_pre_min_spread_pct
                tdays = st.ma4_tight_days_10d if is4 else st.ma3_tight_days_10d
                print(
                    f"  - [{st.ma_align_stage}] {st.name}({st.code}) {st.zt_stats_label} "
                    f"| 当前离散{cur_sp:.1f}% / 突破前最紧{pre_sp:.1f}% / 近10日粘合{tdays}天 / 量比{st.vol_ratio_5d:.1f}x"
                )
        if report.market_ma_scan_meta.get("enabled") and report.market_ma_align_stocks:
            meta = report.market_ma_scan_meta
            sc = meta.get("stage_counts") or {}
            print(
                f"\n🌐 全市场四线合一 / 三线合一精选（扫描 {meta.get('scanned_count', 0)} 只非 ST A股｜"
                f"四线突破 {sc.get('四线合一·刚突破', 0)} / 四线粘合 {sc.get('四线合一·紧密粘合', 0)} / "
                f"三线突破 {sc.get('三线合一·刚突破', 0)} / 三线粘合 {sc.get('三线合一·紧密粘合', 0)} 只）:"
            )
            non_zt_4b = [x for x in report.market_ma_align_stocks if x.ma_align_stage == "四线合一·刚突破" and not x.is_zt_today]
            non_zt_4t = [x for x in report.market_ma_align_stocks if x.ma_align_stage == "四线合一·紧密粘合" and not x.is_zt_today]
            for x in non_zt_4b[:6]:
                hot_s = f" 🔥热#{x.fuyao_hot_rank}" if x.fuyao_hot_rank > 0 else ""
                bd_s = f" [⚠️{x.board_type}]" if x.board_type in ("创业板", "科创板") else (f" [{x.board_type}]" if x.board_type == "北交所" else "")
                vol_s = f" [{x.volume_surge_tag}]" if x.volume_surge_tag else ""
                sec_s = f" [{x.industry}{('·' + x.sub_industry) if x.sub_industry else ''}" + (f" / {'·'.join(x.concepts[:2])}" if x.concepts else "") + "]" if x.industry else ""
                print(
                    f"  - [四线突破·非涨停]{bd_s}{vol_s} {x.name}({x.code}){hot_s}{sec_s} {x.pct_chg:+.2f}% "
                    f"| 离散{x.ma4_spread_pct:.1f}% / 前最紧{x.pre_min_spread_pct:.1f}% / 粘合{x.tight_days_10d}天 / 量比{x.vol_ratio_5d:.1f}x(昨{x.vol_ratio_1d:.1f}x) / 额{format_yuan(x.turnover_amount)}"
                )
            for x in non_zt_4t[:4]:
                hot_s = f" 🔥热#{x.fuyao_hot_rank}" if x.fuyao_hot_rank > 0 else ""
                bd_s = f" [⚠️{x.board_type}]" if x.board_type in ("创业板", "科创板") else (f" [{x.board_type}]" if x.board_type == "北交所" else "")
                vol_s = f" [{x.volume_surge_tag}]" if x.volume_surge_tag else ""
                sec_s = f" [{x.industry}{('·' + x.sub_industry) if x.sub_industry else ''}" + (f" / {'·'.join(x.concepts[:2])}" if x.concepts else "") + "]" if x.industry else ""
                print(
                    f"  - [四线粘合·潜伏]{bd_s}{vol_s} {x.name}({x.code}){hot_s}{sec_s} {x.pct_chg:+.2f}% "
                    f"| 离散{x.ma4_spread_pct:.1f}% / 粘合{x.tight_days_10d}天 / 量比{x.vol_ratio_5d:.1f}x(昨{x.vol_ratio_1d:.1f}x) / 额{format_yuan(x.turnover_amount)}"
                )
        red_alerts = [st for st in report.zt_stocks if st.reduce_warning]
        if red_alerts:
            print(f"\n🚨 减持/监管公告排雷预警（共 {len(red_alerts)} 只）:")
            for st in red_alerts:
                print(f"  - {st.name}({st.code}) {st.zt_stats_label}: {'、'.join(st.ann_tags)}")

    if report.ths_snapshot.get("enabled"):
        ths_snap = report.ths_snapshot
        led_zts = [st for st in report.zt_stocks if st.ths_led_boards]
        print(
            f"\n🔄 同花顺 × 东财双源交叉验证（同花顺 {ths_snap.get('concept_count', 0)} 概念 / "
            f"{ths_snap.get('industry_count', 0)} 行业｜涨停股获同花顺官方领涨印证 {len(led_zts)} 只）:"
        )
        for st in led_zts[:6]:
            b_net = f" 板块净额{st.ths_board_net_yi:+.1f}亿" if st.ths_board_net_yi is not None else ""
            print(
                f"  - [同花顺领涨股] {st.name}({st.code}) {st.zt_stats_label} "
                f"→ 领涨板块: {'、'.join(st.ths_led_boards[:3])}{b_net}"
            )
        top_inflow = ths_snap.get("top_inflow_concepts") or []
        if top_inflow:
            top_txt = "、".join(f"{x['name']}({x['net_yi']:+.1f}亿/{x['pct_chg']:+.1f}%)" for x in top_inflow[:4])
            print(f"  - 同花顺概念资金净流入 Top4: {top_txt}")
        if ths_snap.get("fuyao_enabled"):
            print(
                f"  - 扶摇官方 API [{ths_snap.get('fuyao_status')}]: 精准涨停归因 {ths_snap.get('fuyao_reason_hits', 0)}/{s.zt_count}只｜"
                f"同花顺热榜命中 {ths_snap.get('fuyao_hot_hits', 0)}只｜官方重点监控命中 {ths_snap.get('fuyao_monitor_hits', 0)}只"
            )
            hot_zts = sorted([st for st in report.zt_stocks if st.fuyao_hot_rank > 0], key=lambda x: x.fuyao_hot_rank)
            if hot_zts:
                h_txt = "、".join(
                    f"{st.name}(热#{st.fuyao_hot_rank}" + (f"·{st.fuyao_zt_reason}" if st.fuyao_zt_reason else "") + ")"
                    for st in hot_zts[:5]
                )
                print(f"  - 同花顺热榜涨停人气 Top5: {h_txt}")

    if report.policy_signals:
        print(
            f"\n🏛️ 国家政策与板块共振 Top 5（共捕获 {s.policy_count} 条，S级 {s.policy_s_count} 条，"
            f"含国家资金投入 {s.policy_funding_count} 条 / 强资金落地 {s.policy_strong_funding_count} 条）:"
        )
        for ps in report.policy_signals[:5]:
            zt_txt = "、".join(ps.matched_zt_names[:5]) if ps.matched_zt_names else "暂无直接共振涨停"
            f_tag = (
                f" [💰强资金{'·' + '、'.join(ps.funding_amounts[:2]) if ps.funding_amounts else ''}]"
                if ps.has_strong_funding
                else (f" [💵资金支持{ps.funding_policy_count}条]" if ps.funding_policy_count else "")
            )
            print(f"  - {ps.sector} [{ps.top_level}, {ps.policy_count}条]{f_tag} → 共振涨停: {zt_txt}")
        funding_policies = [p for p in report.policy_items if p.has_state_funding]
        if funding_policies:
            print(f"\n💰 国家资金投入重点监测（共 {len(funding_policies)} 条，优先展示真金白银政策）:")
            for p in funding_policies[:6]:
                amt_s = f" 规模:{'、'.join(p.funding_amounts)}" if p.funding_amounts else ""
                ft_s = "/".join(p.funding_types)
                print(
                    f"  - [{p.pub_date}] [{p.funding_level}|{ft_s}{amt_s}] {p.title} → 受益: {'、'.join(p.mapped_sectors)}"
                )

    bm = report.big_money_radar or {}
    if bm.get("enabled"):
        ef = bm.get("etf_flows") or {}
        hw = bm.get("heavyweights") or {}
        ih = bm.get("institutional_holdings") or {}
        print("\n🏦 大资金持仓 · 基金/ETF 调仓 · 沪深300权重股变动:")
        if ef.get("enabled"):
            top_in = "、".join(f"{x['name']}({x['net_inflow_yi']:+.1f}亿)" for x in (ef.get("top_inflows") or [])[:4])
            top_out = "、".join(f"{x['name']}({x['net_inflow_yi']:+.1f}亿)" for x in (ef.get("top_outflows") or [])[:3])
            print(
                f"  - ETF每日申赎 [{ef.get('prev_date')}→{ef.get('trade_date')}]: "
                f"宽基 {ef.get('broad_net_yi',0):+.1f}亿 / 行业 {ef.get('sector_net_yi',0):+.1f}亿"
            )
            if top_in:
                print(f"    · 净申购Top: {top_in}")
            if top_out:
                print(f"    · 净赎回Top: {top_out}")
        if hw.get("enabled"):
            boost = "、".join(f"{x['name']}[{x.get('industry','')}] ({x['pct_chg']:+.2f}%)" for x in (hw.get("top_boosters") or [])[:3])
            drag = "、".join(f"{x['name']}[{x.get('industry','')}] ({x['pct_chg']:+.2f}%)" for x in (hw.get("top_draggers") or [])[:3])
            print(
                f"  - 沪深300权重Top30 [{hw.get('trade_date')} | 权重基准:{hw.get('weight_date')}]: "
                f"涨{hw.get('up_count')}跌{hw.get('down_count')} 主力合计{hw.get('total_main_net_yi',0):+.1f}亿"
            )
            if boost:
                print(f"    · 拉动护盘: {boost}")
            if drag:
                print(f"    · 拖累压盘: {drag}")
        if ih.get("enabled"):
            g_str = " ｜ ".join(
                f"{g['label']}(前2: {'/'.join(x['name'] for x in g['items'][:2])})"
                for g in (ih.get("groups") or [])
                if g.get("items")
            )
            print(f"  - 四大机构重仓 [{ih.get('report_date')}]: {g_str}")
        nt = bm.get("national_team") or {}
        if nt.get("enabled"):
            eg = nt.get("broad_etf_guard") or {}
            wg = nt.get("weight_guard") or {}
            print(
                f"  - 国家队护盘监测 [{nt.get('trade_date')}]: {eg.get('signal_label','')} (宽基{eg.get('broad_net_yi',0):+.1f}亿) ｜ "
                f"{wg.get('signal_label','')} (六大行均涨{wg.get('bank_avg_pct',0):+.2f}% / 14权重主力{wg.get('main_net_yi',0):+.1f}亿)"
            )
            c_str = " ｜ ".join(
                f"{c['label']}({c['total_count']}只,新/增{c['add_count']})"
                for c in (nt.get("camps") or [])
                if c.get("items")
            )
            if c_str:
                print(f"  - 国家队五大阵营持仓 [{nt.get('report_date')}]: {c_str}")

    ct = report.counter_trend_resisters or {}
    if ct.get("enabled"):
        tc = ct.get("tier_counts") or {}
        items_ct = ct.get("items") or []
        print(
            f"\n🛡️ 弱势板块「该弱不弱即为强」逆势抗跌筛选（弱势板块 {ct.get('weak_sector_count', 0)} 个｜"
            f"逆势大涨 {tc.get('逆势大涨·领涨突围', 0)} / 逆势收红 {tc.get('逆势收红·抗跌走稳', 0)} / "
            f"横盘抗跌 {tc.get('横盘抗跌·拒绝杀跌', 0)} 只）:"
        )
        for tier_lbl, lim in [("逆势大涨·领涨突围", 4), ("逆势收红·抗跌走稳", 3), ("横盘抗跌·拒绝杀跌", 4)]:
            grp = [x for x in items_ct if x.get("tier") == tier_lbl][:lim]
            for x in grp:
                bd_s = f"[⚠️{x['board_type']}] " if x["board_type"] in ("创业板", "科创板") else ""
                mn_s = f"主力{format_yuan(x['main_net_amount'])}" if x.get("flow_source") == "sina" else ""
                print(
                    f"  - [{tier_lbl[:4]}] {bd_s}{x['name']}({x['code']}) [{x['weak_sector']}{x['sector_pct_chg']:+.1f}%] "
                    f"个股{x['pct_chg']:+.2f}%(超额+{x['excess_pct']:.1f}%) | {mn_s} | 额{format_yuan(x['turnover_amount'])}"
                )

    ci = report.capital_inflow_radar or {}
    if ci.get("enabled"):
        ci_tc = ci.get("tier_counts") or {}
        ci_items = [x for x in (ci.get("items") or []) if not x.get("is_bluechip")]
        print(
            f"\n💰 全市场高占比资金抢筹（弹性 {ci.get('elastic_count', 0)} 只｜蓝筹单列 {ci.get('bluechip_count', 0)} 只｜"
            f"主升 {ci_tc.get('重金扫货·锁仓主升', 0)} / 未涨停抢筹 {ci_tc.get('未涨停重金抢筹', 0)} / "
            f"潜伏吸筹 {ci_tc.get('潜伏吸筹·暗中建仓', 0)} 只）:"
        )
        for x in ci_items[:8]:
            zt_tag = "[涨停] " if x.get("is_zt_today") else ""
            print(
                f"  - [{x.get('tier', '')[:4]}] {zt_tag}{x['name']}({x['code']}) {x['pct_chg']:+.2f}% | "
                f"主力+{format_yuan(x['main_net_amount'])} (占流值 {x['main_net_mv_pct']:.2f}% / 净占比 {x['main_net_pct']:.1f}%) | "
                f"流{format_yuan(x['circulating_mv'])}"
            )

    om = report.omni_picks or {}
    if om.get("enabled"):
        print(
            f"\n🎯 全维多模块共振·核心严选（跨模块核验 {om.get('total_candidates_checked', 0)} 只｜"
            f"排雷剔除 {om.get('excluded_risk_count', 0)} 只｜严选 {om.get('total_selected', 0)} 只）:"
        )
        for b in om.get("buckets") or []:
            for x in (b.get("items") or [])[:3]:
                print(
                    f"  - [{b['title'][2:6]}·{x['dim_count']}维 {x['omni_score']:.0f}分] "
                    f"{x['name']}({x['code']}) {x['pct_chg']:+.2f}% | {'/'.join(x['dimensions'])} | {x['reason_summary']}"
                )

    ov = report.omni_verification or {}
    if ov.get("enabled"):
        print(
            f"\n📋 上期核心严选池({ov.get('pick_date')})次日({ov.get('verify_date')})实盘回验："
            f"一致 {ov.get('matched_count', 0)}/{ov.get('total_picks', 0)} 只"
            f"（一致率 {ov.get('match_rate_pct', 0):.1f}%｜给溢价率 {ov.get('profit_opp_rate_pct', 0):.1f}%｜"
            f"均收 {ov.get('avg_close_pct', 0):+.2f}% / 均高 {ov.get('avg_high_pct', 0):+.2f}%）"
        )
        print(f"  - 结论: {ov.get('overall_conclusion', '')}")
        divs = [x for x in (ov.get("items") or []) if x.get("status") == "diverged"]
        for x in divs[:5]:
            print(f"  - [❌背离归因·{x.get('primary_cause')}] {x['name']}({x['code']}) 收{x['close_pct']:+.2f}%: {x['diagnosis']}")

    ht = report.huatai_radar or {}
    if ht.get("enabled"):
        bs_txt = "、".join(x["sector"] for x in (ht.get("bullish_sectors") or [])[:4])
        cp_cnt = len(ht.get("chip_breakout_pool") or [])
        g9_cnt = len(ht.get("td9_green_dip_pool") or [])
        r9_cnt = len(ht.get("td9_red_warn_pool") or [])
        print(
            f"\n🏛️ 华泰涨乐投研 · 神奇九转与筹码峰雷达："
            f"研报观点 {len(ht.get('research_views') or [])} 条｜看多方向: {bs_txt or '均衡'}｜"
            f"筹码单峰突破 {cp_cnt} 只 / 九转绿7~9企稳 {g9_cnt} 只 / 红8~9高点预警 {r9_cnt} 只"
        )

    print("\n✅ 报告已生成:")
    print(f"  - 交互式 HTML 报告: {html_path.resolve()}")
    print(f"  - Excel 明细工作簿: {xlsx_path.resolve()}")
    if pages_index:
        print(f"  - GitHub Pages 首页: {pages_index.resolve()}")
    for p in extra_paths:
        print(f"  - JSON 结构化数据: {p.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
