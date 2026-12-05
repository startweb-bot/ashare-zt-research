"""CLI entry point for A-share daily limit-up research program."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .analyzer import build_daily_report, format_yuan
from .exporter_excel import export_excel
from .exporter_html import export_html
from .fetcher import AShareFetcher


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="zt-research",
        description="A股每日涨停股票深度调研程序：盘口指标 + 封板形态 + 1分钟分时涨停过程 + 题材主线归类",
    )
    parser.add_argument(
        "--date",
        type=str,
        default=None,
        help="目标交易日（YYYYMMDD 或 YYYY-MM-DD）；省略时自动定位最近一个有效交易日",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("reports"),
        help="报告输出目录（默认：./reports）",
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
        "--workers",
        type=int,
        default=4,
        help="并发拉取个股概念/分时的线程数（默认：4，建议不超过 6 以避免限流）",
    )
    parser.add_argument(
        "--export-json",
        action="store_true",
        help="同时导出完整结构化 JSON 数据，便于二次分析或接入脚本",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    fetcher = AShareFetcher(
        cache_dir=args.cache_dir,
        use_cache=not args.refresh,
        max_workers=max(1, args.workers),
    )

    try:
        date_yyyymmdd = fetcher.resolve_trade_date(args.date)
    except Exception as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 1

    date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
    print(f"==> 开始调研 A 股涨停复盘数据：{date_dash}")

    zt_df = fetcher.fetch_zt_pool(date_yyyymmdd)
    if zt_df.empty:
        print(f"[error] {date_dash} 无涨停池数据（可能为非交易日或收盘数据尚未更新）。", file=sys.stderr)
        return 1

    zb_df = fetcher.fetch_zb_pool(date_yyyymmdd)
    dt_df = fetcher.fetch_dt_pool(date_yyyymmdd)
    prev_zt_df = fetcher.fetch_prev_zt_pool(date_yyyymmdd)
    print(
        f"    已获取基础股池：涨停 {len(zt_df)} 只｜炸板 {len(zb_df)} 只｜跌停 {len(dt_df)} 只｜昨日涨停 {len(prev_zt_df)} 只"
    )

    # Prepare batch list (code, estimated pre_close)
    batch_items: list[tuple[str, float]] = []
    for _, row in zt_df.iterrows():
        code = str(row.get("代码", "")).zfill(6)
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
    print(f"    数据补全完成：分时轨迹 {intraday_ok}/{len(batch_items)} 只｜精准概念 {concepts_ok}/{len(batch_items)} 只")

    report = build_daily_report(
        date_yyyymmdd=date_yyyymmdd,
        zt_df=zt_df,
        zb_df=zb_df,
        dt_df=dt_df,
        prev_zt_df=prev_zt_df,
        concepts_map=concepts_map,
        intraday_map=intraday_map,
    )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    html_path = export_html(report, args.out_dir / f"zt_report_{date_yyyymmdd}.html")
    xlsx_path = export_excel(report, args.out_dir / f"zt_report_{date_yyyymmdd}.xlsx")

    extra_paths: list[Path] = []
    if args.export_json:
        json_path = args.out_dir / f"zt_report_{date_yyyymmdd}.json"
        json_payload = {
            "trade_date": report.trade_date,
            "generated_at": report.generated_at,
            "sentiment": report.sentiment.to_dict(),
            "zt_stocks": [s.to_dict() for s in report.zt_stocks],
            "zb_stocks": [z.to_dict() for z in report.zb_stocks],
            "dt_stocks": [d.to_dict() for d in report.dt_stocks],
            "prev_zt_stocks": [p.to_dict() for p in report.prev_zt_stocks],
        }
        json_path.write_text(json.dumps(json_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        extra_paths.append(json_path)

    # Console summary
    s = report.sentiment
    print("\n" + "=" * 64)
    print(f"📊 A股涨停复盘摘要 ({report.trade_date})")
    print("=" * 64)
    print(
        f"涨停: {s.zt_count}只 (连板 {s.lianban_count} / 首板 {s.shouban_count}) | "
        f"炸板: {s.zb_count}只 (封板率 {s.seal_rate_pct}%) | 跌停: {s.dt_count}只"
    )
    print(
        f"最高连板: {s.max_consecutive_boards}连板 | "
        f"昨涨停均涨: {s.prev_zt_avg_pct:+.2f}% (红盘率 {s.prev_zt_red_rate_pct}%) | "
        f"连板晋级率: {s.lianban_promotion_rate_pct}%"
    )
    print(f"涨停合计成交: {format_yuan(s.total_zt_turnover)} | 合计封单: {format_yuan(s.total_zt_seal)}")
    print("\n🔥 核心题材主线 Top 5:")
    for cl in report.theme_clusters[:5]:
        top_names = "、".join(
            f"{x.name}({x.zt_stats_label})" if x.consecutive_boards >= 2 else x.name
            for x in cl.stocks[:5]
        )
        print(f"  - {cl.theme} ({cl.count}只, 最高{cl.max_boards}板, 封单{format_yuan(cl.total_seal_amount)}): {top_names}")
    print("\n✅ 报告已生成:")
    print(f"  - 交互式 HTML 报告: {html_path.resolve()}")
    print(f"  - Excel 明细工作簿: {xlsx_path.resolve()}")
    for p in extra_paths:
        print(f"  - JSON 结构化数据: {p.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
