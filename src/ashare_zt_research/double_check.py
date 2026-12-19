"""Evening double-check utility: verify whether latest closed A-share report is published, else trigger backfill."""

from __future__ import annotations

import argparse
import base64
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import requests

from .fetcher import AShareFetcher, now_cst


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="zt-double-check",
        description="检查最近一个已收盘 A 股交易日的复盘报告是否已上线；若未出报告则自动触发 GitHub Actions 补跑",
    )
    parser.add_argument(
        "--repo",
        type=str,
        default="startweb-bot/ashare-zt-research",
        help="GitHub 仓库（owner/name，默认：startweb-bot/ashare-zt-research）",
    )
    parser.add_argument(
        "--workflow",
        type=str,
        default="daily-review.yml",
        help="待触发的 GitHub Actions 工作流文件名（默认：daily-review.yml）",
    )
    parser.add_argument(
        "--date",
        type=str,
        default=None,
        help="可选：显式检查指定交易日（YYYYMMDD 或 YYYY-MM-DD）；默认检查当前最近一个已收盘交易日",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path("cache"),
        help="交易日历本地缓存目录（默认：./cache）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="仅检查状态，不实际触发补跑",
    )
    return parser.parse_args(argv)


def fetch_live_manifest(repo: str) -> list[dict[str, Any]]:
    """Fetch live manifest.json from gh-pages via gh CLI, falling back to public GitHub Pages URL."""
    try:
        proc = subprocess.run(
            ["gh", "api", f"repos/{repo}/contents/manifest.json?ref=gh-pages", "--jq", ".content"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            raw = base64.b64decode(proc.stdout.strip()).decode("utf-8")
            data = json.loads(raw)
            if isinstance(data, list):
                return data
    except Exception:
        pass

    owner, name = repo.split("/", 1)
    url = f"https://{owner}.github.io/{name}/manifest.json"
    try:
        r = requests.get(url, timeout=12, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        data = r.json()
        if isinstance(data, list):
            return data
    except Exception as exc:
        print(f"[warn] 读取线上 manifest.json 失败: {exc}", file=sys.stderr)
    return []


def has_active_workflow_run(repo: str, workflow: str) -> bool:
    """Return True if a workflow run is already queued or in_progress."""
    try:
        proc = subprocess.run(
            [
                "gh",
                "run",
                "list",
                "--repo",
                repo,
                "--workflow",
                workflow,
                "--limit",
                "5",
                "--json",
                "status",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            runs = json.loads(proc.stdout)
            return any(r.get("status") in ("queued", "in_progress", "waiting") for r in runs)
    except Exception:
        pass
    return False


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    fetcher = AShareFetcher(cache_dir=args.cache_dir, use_cache=True)
    now = now_cst()

    try:
        date_yyyymmdd = fetcher.resolve_trade_date(args.date, require_closed=True)
    except Exception as exc:
        print(f"[skip] {exc}")
        return 0

    date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
    print(f"==> [Double Check] 当前北京时间：{now.strftime('%Y-%m-%d %H:%M:%S CST')}｜核验目标交易日：{date_dash}")

    manifest = fetch_live_manifest(args.repo)
    matched = next((x for x in manifest if str(x.get("trade_date")) == date_dash), None)

    if matched and int(matched.get("zt_count") or 0) > 0 and int(matched.get("lhb_count") or 0) > 0:
        print(
            f"[ok] {date_dash} 复盘报告已上线且完整（涨停 {matched.get('zt_count')} 只 / "
            f"龙虎榜 {matched.get('lhb_count')} 只 / 更新于 {matched.get('updated_at')}），无需补跑。"
        )
        return 0

    reason = "尚未生成" if not matched else f"数据不完整（涨停 {matched.get('zt_count')} / 龙虎榜 {matched.get('lhb_count')}）"
    print(f"[miss] {date_dash} 复盘报告{reason}！")

    if has_active_workflow_run(args.repo, args.workflow):
        print("[wait] 检测到 GitHub Actions 已有运行中或排队中的任务，避免重复触发。")
        return 0

    if args.dry_run:
        print(f"[dry-run] 将触发: gh workflow run {args.workflow} --repo {args.repo} -f date={date_yyyymmdd}")
        return 0

    print(f"==> 正在触发云端补跑：gh workflow run {args.workflow} --repo {args.repo} -f date={date_yyyymmdd}")
    proc = subprocess.run(
        ["gh", "workflow", "run", args.workflow, "--repo", args.repo, "-f", f"date={date_yyyymmdd}"],
        capture_output=True,
        text=True,
        timeout=20,
    )
    if proc.returncode != 0:
        print(f"[error] 触发补跑失败: {proc.stderr.strip() or proc.stdout.strip()}", file=sys.stderr)
        return 1

    print(proc.stdout.strip() or f"[ok] 已成功触发 {date_dash} 补跑任务！")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
