"""Next-day T+1 verification & root-cause post-mortem engine for Omni-Resonance Picks.

On trading day T (`date_yyyymmdd`), retrieves ALL picks selected in previous trading day T-1's
`全维多模块共振·核心严选池` (`omni_picks`), evaluates whether each stock's actual T+1 market action
(open, intraday high/low, close, volume change, MA5/MA10 support, main-force capital flow,
and sector move) matched its bucket's selection thesis, and produces a complete, multi-factor
diagnostic attribution conclusion for every divergent / underperforming stock as well as a
portfolio-level post-mortem summary.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import requests

from .capital_inflow import fetch_high_ratio_capital_inflow
from .synthesis import build_omni_resonance_picks

if TYPE_CHECKING:
    from .fetcher import AShareFetcher


BUCKET_LABELS = {
    "zt_core": "🔥 涨停主升·多维共振核心",
    "breakout_surge": "⚡ 未涨停起爆·突破共振精选",
    "stealth_accum": "🧲 低位潜伏·暗吸蓄势精选",
}


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        if v is None or v == "":
            return default
        return float(v)
    except Exception:
        return default


def _fmt_yuan_short(val: float) -> str:
    v = abs(float(val or 0.0))
    sign = "-" if float(val or 0.0) < 0 else "+"
    if v >= 1e8:
        return f"{sign}{v / 1e8:.2f}亿"
    if v >= 1e4:
        return f"{sign}{v / 1e4:.0f}万"
    return f"{sign}{v:.0f}元"


def _resolve_previous_trade_date(fetcher: AShareFetcher, date_yyyymmdd: str) -> str:
    """Return previous valid A-share trading day YYYYMMDD before date_yyyymmdd."""
    date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
    cal = fetcher.fetch_trade_calendar()
    prev_days = [d for d in cal if d < date_dash]
    return prev_days[-1].replace("-", "") if prev_days else ""


def _reconstruct_omni_from_report_dict(
    fetcher: AShareFetcher,
    prev_yyyymmdd: str,
    report_dict: dict[str, Any],
) -> dict[str, Any]:
    """Extract or reconstruct omni_picks from a parsed REPORT_DATA dict of prev_yyyymmdd."""
    existing = report_dict.get("omni_picks") or {}
    if isinstance(existing, dict) and existing.get("enabled") and existing.get("items"):
        return existing

    zt_raw = report_dict.get("zt_stocks") or []
    if not zt_raw:
        return {}

    ci_radar = report_dict.get("capital_inflow_radar") or {}
    if not ci_radar.get("enabled"):
        seed_quotes: dict[str, dict[str, Any]] = {}
        for x in zt_raw:
            c = str(x.get("code") or "").zfill(6)
            if c:
                seed_quotes[c] = {
                    "name": x.get("name", ""),
                    "close_price": _safe_float(x.get("close_price")),
                    "pct_chg": _safe_float(x.get("pct_chg")),
                    "turnover_amount": _safe_float(x.get("turnover_amount")),
                    "turnover_rate": _safe_float(x.get("turnover_rate")),
                    "circulating_mv": _safe_float(x.get("circulating_mv")),
                    "industry": x.get("industry", ""),
                    "sub_industry": "",
                    "concepts": x.get("concepts") or [],
                }
        for x in report_dict.get("market_ma_align_stocks") or []:
            c = str(x.get("code") or "").zfill(6)
            if c and c not in seed_quotes:
                seed_quotes[c] = {
                    "name": x.get("name", ""),
                    "close_price": _safe_float(x.get("close_price")),
                    "pct_chg": _safe_float(x.get("pct_chg")),
                    "turnover_amount": _safe_float(x.get("turnover_amount")),
                    "turnover_rate": _safe_float(x.get("turnover_rate")),
                    "circulating_mv": _safe_float(x.get("circulating_mv")),
                    "industry": x.get("industry", ""),
                    "sub_industry": x.get("sub_industry", ""),
                    "concepts": x.get("concepts") or [],
                }
        for x in ((report_dict.get("counter_trend_resisters") or {}).get("items") or []):
            c = str(x.get("code") or "").zfill(6)
            if c and c not in seed_quotes:
                seed_quotes[c] = {
                    "name": x.get("name", ""),
                    "close_price": _safe_float(x.get("close_price")),
                    "pct_chg": _safe_float(x.get("pct_chg")),
                    "turnover_amount": _safe_float(x.get("turnover_amount")),
                    "turnover_rate": _safe_float(x.get("turnover_rate")),
                    "circulating_mv": _safe_float(x.get("circulating_mv")),
                    "industry": x.get("industry", ""),
                    "sub_industry": x.get("sub_industry", ""),
                    "concepts": x.get("concepts") or [],
                }
        zt_set = {str(x.get("code") or "").zfill(6) for x in zt_raw}
        ma_map = {
            str(x.get("code") or "").zfill(6): str(x.get("ma_align_stage") or "")
            for x in (report_dict.get("market_ma_align_stocks") or [])
        }
        ci_radar = fetch_high_ratio_capital_inflow(
            fetcher=fetcher,
            date_yyyymmdd=prev_yyyymmdd,
            zt_code_set=zt_set,
            ma_align_map=ma_map,
            seed_quotes=seed_quotes,
        )

    zt_objs = [SimpleNamespace(**x) for x in zt_raw]
    zt_by_code = {s.code: s for s in zt_objs}
    ma_objs = [SimpleNamespace(**x) for x in (report_dict.get("market_ma_align_stocks") or [])]
    lhb_objs = [SimpleNamespace(**x) for x in (report_dict.get("lhb_stocks") or [])]
    pol_objs = [SimpleNamespace(**x) for x in (report_dict.get("policy_signals") or [])]
    cl_objs = [
        SimpleNamespace(
            **{
                **cl,
                "stocks": [zt_by_code[c] for c in (cl.get("codes") or []) if c in zt_by_code],
            }
        )
        for cl in (report_dict.get("theme_clusters") or [])
    ]

    return build_omni_resonance_picks(
        zt_stocks=zt_objs,
        capital_inflow_radar=ci_radar,
        market_ma_stocks=ma_objs,
        counter_trend_resisters=report_dict.get("counter_trend_resisters"),
        lhb_stocks=lhb_objs,
        theme_clusters=cl_objs,
        policy_signals=pol_objs,
        big_money_radar=report_dict.get("big_money_radar"),
    )


def _extract_report_dict_from_html(html_text: str) -> dict[str, Any]:
    m = re.search(r"const REPORT_DATA = (\{.*?\});\n", html_text, re.S)
    if not m:
        return {}
    try:
        return json.loads(m.group(1))
    except Exception:
        return {}


def _load_previous_omni_picks(
    fetcher: AShareFetcher,
    prev_yyyymmdd: str,
    out_dir: Path | None = None,
    site_dir: Path | None = None,
    pages_url: str = "",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (prev_omni_picks, prev_lhb_meta_by_code) for prev_yyyymmdd via multi-tier lookup."""
    prev_cache = fetcher._day_cache_dir(prev_yyyymmdd) / "omni_picks.json"
    prev_lhb_meta: dict[str, Any] = {}

    # Check local HTML / JSON archives first (gives both omni_picks AND prev LHB details for diagnosis)
    candidate_files: list[Path] = []
    if site_dir is not None:
        candidate_files.append(Path(site_dir) / "reports" / f"zt_report_{prev_yyyymmdd}.html")
    if out_dir is not None:
        candidate_files.append(Path(out_dir) / f"zt_report_{prev_yyyymmdd}.json")
        candidate_files.append(Path(out_dir) / f"zt_report_{prev_yyyymmdd}.html")
    candidate_files.append(Path("output") / f"preview_{prev_yyyymmdd}.html")

    for fp in candidate_files:
        if not fp.exists():
            continue
        try:
            txt = fp.read_text(encoding="utf-8")
            d = json.loads(txt) if fp.suffix == ".json" else _extract_report_dict_from_html(txt)
            if d:
                for lx in d.get("lhb_stocks") or []:
                    prev_lhb_meta[str(lx.get("code") or "").zfill(6)] = lx
                omni = _reconstruct_omni_from_report_dict(fetcher, prev_yyyymmdd, d)
                if omni.get("enabled") and omni.get("items"):
                    fetcher._write_json_cache(prev_cache, omni)
                    return omni, prev_lhb_meta
        except Exception:
            continue

    if prev_cache.exists():
        try:
            cached_omni = json.loads(prev_cache.read_text(encoding="utf-8"))
            if isinstance(cached_omni, dict) and cached_omni.get("enabled") and cached_omni.get("items"):
                return cached_omni, prev_lhb_meta
        except Exception:
            pass

    # Tier 3: Try remote GitHub Pages archive if available
    remote_bases = [b.rstrip("/") for b in [pages_url, "https://startweb-bot.github.io/ashare-zt-research"] if b]
    for base in remote_bases:
        try:
            r = requests.get(f"{base}/reports/zt_report_{prev_yyyymmdd}.html", timeout=10)
            if r.status_code == 200 and "REPORT_DATA" in r.text:
                d = _extract_report_dict_from_html(r.text)
                if d:
                    for lx in d.get("lhb_stocks") or []:
                        prev_lhb_meta[str(lx.get("code") or "").zfill(6)] = lx
                    omni = _reconstruct_omni_from_report_dict(fetcher, prev_yyyymmdd, d)
                    if omni.get("enabled") and omni.get("items"):
                        fetcher._write_json_cache(prev_cache, omni)
                        return omni, prev_lhb_meta
        except Exception:
            continue

    return {}, prev_lhb_meta


def _fetch_next_day_bars(codes: list[str], verify_yyyymmdd: str) -> dict[str, dict[str, Any]]:
    """Fetch exact OHLCV + MA5/MA10 on verify_yyyymmdd for all pick codes (historical & live safe)."""
    verify_dash = f"{verify_yyyymmdd[:4]}-{verify_yyyymmdd[4:6]}-{verify_yyyymmdd[6:8]}"
    sess = requests.Session()
    sess.headers.update({"User-Agent": "Mozilla/5.0"})

    # Check if live Tencent quote snapshot matches verify_yyyymmdd (gives exact turnover_amount & rate)
    live_map: dict[str, dict[str, float]] = {}
    try:
        r0 = sess.get("https://qt.gtimg.cn/q=sh000001", timeout=6)
        r0.encoding = "gbk"
        p0 = r0.text.split("~")
        if len(p0) > 30 and str(p0[30])[:8] == verify_yyyymmdd:
            for i in range(0, len(codes), 60):
                batch = codes[i : i + 60]
                syms = [
                    f"{'sh' if c.startswith(('6', '9')) else ('bj' if c.startswith(('8', '4')) else 'sz')}{c}"
                    for c in batch
                ]
                rq = sess.get("https://qt.gtimg.cn/q=" + ",".join(syms), timeout=8)
                rq.encoding = "gbk"
                for line in rq.text.strip().splitlines():
                    if "~" not in line:
                        continue
                    pts = line.split("~")
                    if len(pts) < 46:
                        continue
                    c = str(pts[2]).zfill(6)
                    pre = _safe_float(pts[4])
                    cl = _safe_float(pts[3])
                    op = _safe_float(pts[5])
                    hi = _safe_float(pts[33])
                    lo = _safe_float(pts[34])
                    live_map[c] = {
                        "pre_close": pre,
                        "open": op,
                        "high": hi,
                        "low": lo,
                        "close": cl,
                        "open_pct": round((op - pre) / pre * 100.0, 2) if pre > 0 else 0.0,
                        "high_pct": round((hi - pre) / pre * 100.0, 2) if pre > 0 else 0.0,
                        "low_pct": round((lo - pre) / pre * 100.0, 2) if pre > 0 else 0.0,
                        "close_pct": round(_safe_float(pts[32]), 2),
                        "turnover_amount": round(_safe_float(pts[37]) * 1e4, 2),
                        "turnover_rate": round(_safe_float(pts[38]), 2),
                    }
    except Exception:
        pass

    k_url = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"

    def _pull_k(c: str) -> tuple[str, dict[str, Any]]:
        sym = f"{'sh' if c.startswith(('6', '9')) else ('bj' if c.startswith(('8', '4')) else 'sz')}{c}"
        lq = live_map.get(c) or {}
        try:
            rk = sess.get(k_url, params={"param": f"{sym},day,,,20,qfq"}, timeout=8)
            d_obj = (rk.json().get("data") or {}).get(sym) or {}
            raw = d_obj.get("qfqday") or d_obj.get("day") or []
            rows = [x for x in raw if len(x) >= 6 and str(x[0])[:10] <= verify_dash]
            closes = [_safe_float(x[2]) for x in rows if _safe_float(x[2]) > 0]
            ma5 = round(sum(closes[-5:]) / 5.0, 2) if len(closes) >= 5 else 0.0
            ma10 = round(sum(closes[-10:]) / 10.0, 2) if len(closes) >= 10 else 0.0

            if len(rows) >= 2 and str(rows[-1][0])[:10] == verify_dash:
                cur = rows[-1]
                pre = _safe_float(rows[-2][2])
                op = _safe_float(cur[1])
                cl = _safe_float(cur[2])
                hi = _safe_float(cur[3])
                lo = _safe_float(cur[4])
                vol_h = _safe_float(cur[5])
                return c, {
                    "open": round(lq.get("open") or op, 2),
                    "high": round(lq.get("high") or hi, 2),
                    "low": round(lq.get("low") or lo, 2),
                    "close": round(lq.get("close") or cl, 2),
                    "open_pct": lq.get("open_pct") if "open_pct" in lq else (round((op - pre) / pre * 100.0, 2) if pre > 0 else 0.0),
                    "high_pct": lq.get("high_pct") if "high_pct" in lq else (round((hi - pre) / pre * 100.0, 2) if pre > 0 else 0.0),
                    "low_pct": lq.get("low_pct") if "low_pct" in lq else (round((lo - pre) / pre * 100.0, 2) if pre > 0 else 0.0),
                    "close_pct": lq.get("close_pct") if "close_pct" in lq else (round((cl - pre) / pre * 100.0, 2) if pre > 0 else 0.0),
                    "turnover_amount": lq.get("turnover_amount") or round(vol_h * 100.0 * cl, 2),
                    "turnover_rate": lq.get("turnover_rate") or 0.0,
                    "ma5": ma5,
                    "ma10": ma10,
                }
            if lq:
                cl = lq["close"]
                # Append live close if K-line hasn't rolled over yet right after 15:00
                c_series = closes + ([cl] if (not rows or str(rows[-1][0])[:10] < verify_dash) else [])
                return c, {
                    **lq,
                    "ma5": round(sum(c_series[-5:]) / 5.0, 2) if len(c_series) >= 5 else ma5,
                    "ma10": round(sum(c_series[-10:]) / 10.0, 2) if len(c_series) >= 10 else ma10,
                }
        except Exception:
            if lq:
                return c, {**lq, "ma5": 0.0, "ma10": 0.0}
        return c, {}

    out: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for c, info in pool.map(_pull_k, codes):
            if info:
                out[c] = info
    sess.close()
    return out


def _evaluate_single_pick(
    pick: dict[str, Any],
    bar: dict[str, Any],
    next_flow: dict[str, Any],
    is_zt_next: bool,
    is_zb_next: bool,
    is_dt_next: bool,
    sector_next_pct: float | None,
    sh_index_pct: float,
    prev_lhb_item: dict[str, Any] | None,
) -> dict[str, Any]:
    """Classify next-day consistency and synthesize a complete root-cause diagnosis if diverged."""
    bucket = str(pick.get("bucket") or "zt_core")
    op_pct = _safe_float(bar.get("open_pct"))
    hi_pct = _safe_float(bar.get("high_pct"))
    lo_pct = _safe_float(bar.get("low_pct"))
    cl_pct = _safe_float(bar.get("close_pct"))
    cl_price = _safe_float(bar.get("close"))
    ma5 = _safe_float(bar.get("ma5"))
    ma10 = _safe_float(bar.get("ma10"))
    next_amt = _safe_float(bar.get("turnover_amount"))
    prev_amt = _safe_float(pick.get("turnover_amount"))
    vol_chg_ratio = round(next_amt / prev_amt, 2) if prev_amt > 0 and next_amt > 0 else 1.0

    ff_day = (next_flow or {}).get("day") or {}
    has_next_flow = (next_flow or {}).get("source") == "sina" and bool(ff_day)
    next_main_net = _safe_float(ff_day.get("main_net")) if has_next_flow else 0.0
    next_main_pct = _safe_float(ff_day.get("main_pct")) if has_next_flow else 0.0
    prev_main_net = _safe_float(pick.get("main_net_amount"))

    upper_shadow = round(hi_pct - cl_pct, 2)
    broke_ma5 = bool(ma5 > 0 and cl_price > 0 and cl_price < ma5 * 0.996)
    broke_ma10 = bool(ma10 > 0 and cl_price > 0 and cl_price < ma10 * 0.995)

    # 1. Determine Verdict Tier: "matched" (一致/符合预期) | "partial" (盘中给肉但回落/整固) | "diverged" (不一致/背离)
    status = "matched"
    verdict_label = "✅ 走势一致·符合预期"

    if bucket == "zt_core":
        if is_zt_next:
            status = "matched"
            verdict_label = "🎯 连板晋级·超预期"
        elif cl_pct >= 2.0 or (hi_pct >= 5.0 and cl_pct >= 0.0):
            status = "matched"
            verdict_label = "✅ 高溢价承接·符合预期"
        elif hi_pct >= 3.0 and cl_pct > -2.0:
            status = "partial"
            verdict_label = "⚠️ 冲高回落·兑现分歧"
        elif -1.2 <= cl_pct < 2.0 and hi_pct >= 1.2 and not is_dt_next:
            status = "partial"
            verdict_label = "⚖️ 温和换手·弱溢价分歧"
        else:
            status = "diverged"
            verdict_label = "❌ 接力走弱·不及预期"

    elif bucket == "breakout_surge":
        if is_zt_next or cl_pct >= 5.0:
            status = "matched"
            verdict_label = "🎯 加速主升·超预期"
        elif cl_pct >= 1.2 or (hi_pct >= 3.5 and cl_pct >= 0.0):
            status = "matched"
            verdict_label = "✅ 突破延续·符合预期"
        elif -1.2 <= cl_pct < 1.2 and not broke_ma5 and next_main_net > -4e7:
            status = "partial"
            verdict_label = "⚖️ 缩量回踩·突破整固"
        else:
            status = "diverged"
            verdict_label = "❌ 突破回杀·不及预期"

    else:  # stealth_accum (低位潜伏·暗吸蓄势)
        if is_zt_next or cl_pct >= 3.0:
            status = "matched"
            verdict_label = "🎯 潜伏起爆·超预期"
        elif cl_pct >= 0.3 or (hi_pct >= 2.0 and cl_pct >= -0.4):
            status = "matched"
            verdict_label = "✅ 温和推升·符合预期"
        elif -1.0 <= cl_pct < 0.3 and not broke_ma5 and next_main_net >= -2.5e7:
            status = "matched"
            verdict_label = "✅ 窄幅锁仓·蓄势有效"
        elif -1.8 <= cl_pct < -0.4 and not broke_ma10:
            status = "partial"
            verdict_label = "⚠️ 潜伏微调·承接偏弱"
        else:
            status = "diverged"
            verdict_label = "❌ 潜伏破位·不及预期"

    # 2. Build Concise Match Note OR Complete Multi-Factor Root-Cause Diagnosis for Diverged / Partial Picks
    cause_tags: list[str] = []
    primary_cause = ""
    diagnosis_full = ""

    if status == "matched":
        flow_bit = f"，今日主力继续净入{_fmt_yuan_short(next_main_net)}" if (has_next_flow and next_main_net > 5e6) else ""
        diagnosis_full = (
            f"走势与昨日多维严选逻辑一致：开盘{op_pct:+.2f}%，盘中最高冲至{hi_pct:+.2f}%，收盘{cl_pct:+.2f}%"
            f"（成交量比{vol_chg_ratio:.2f}x{flow_bit}），多头结构得到实盘验证。"
        )
    else:
        # Deep 5-angle root-cause attribution for every non-matching / fading stock!
        diag_parts: list[str] = []

        # Angle 1: Intraday Price & Auction Microstructure
        if is_zb_next:
            cause_tags.append("冲板炸板回落")
            diag_parts.append(
                f"【盘口分时】盘中曾上冲至{hi_pct:+.2f}%触及涨停，但封单承接不足炸板回落{upper_shadow:.1f}个百分点收于{cl_pct:+.2f}%，打板接力盘日内被套"
            )
        elif op_pct <= -1.5 and hi_pct <= 0.5:
            cause_tags.append("竞价低开闷杀无反抽")
            diag_parts.append(
                f"【竞价弱转弱】早盘竞价直接低开{op_pct:+.2f}%且全天最高仅{hi_pct:+.2f}%（最低下探{lo_pct:+.2f}%），开盘即确认买盘断层、多头放弃抵抗"
            )
        elif op_pct >= 1.5 and cl_pct < 0:
            cause_tags.append("高开低走诱多兑现")
            diag_parts.append(
                f"【高开派发】竞价高开{op_pct:+.2f}%冲至{hi_pct:+.2f}%后遭获利盘持续砸盘，日内倒跌{hi_pct - cl_pct:.1f}个百分点收阴({cl_pct:+.2f}%)，属典型高开兑现走势"
            )
        elif hi_pct >= 3.0 and upper_shadow >= 3.5:
            cause_tags.append("冲高大幅回落")
            diag_parts.append(
                f"【冲高受阻】盘中虽一度冲高{hi_pct:+.2f}%兑现部分溢价，但上方抛压沉重回落{upper_shadow:.1f}%收于{cl_pct:+.2f}%，跟风接力意愿不足"
            )
        elif status == "partial" and cl_pct >= 0:
            cause_tags.append("缩量窄幅换手整固" if vol_chg_ratio < 0.85 else "低开修复震荡整固")
            diag_parts.append(
                f"【盘口整固】开盘{op_pct:+.2f}%（日内波动{lo_pct:+.2f}%~{hi_pct:+.2f}%），虽未立即加速大涨但承接尚可小幅收红({cl_pct:+.2f}%，量比{vol_chg_ratio:.2f}x)，属突破后换手消化前日获利盘"
            )
        else:
            cause_tags.append("单边缩量阴跌" if vol_chg_ratio < 0.8 else "放量震荡走弱")
            diag_parts.append(
                f"【日内走弱】开盘{op_pct:+.2f}%，全天缺乏主动攻击波（最高{hi_pct:+.2f}% / 最低{lo_pct:+.2f}%），收盘走弱至{cl_pct:+.2f}%（量比{vol_chg_ratio:.2f}x）"
            )

        # Angle 2: Capital Flow Reversal Check (主力是否一日游反手砸盘)
        if has_next_flow:
            if next_main_net <= -2e7 and prev_main_net > 0:
                dump_ratio = min(999, round(abs(next_main_net) / max(prev_main_net, 1.0) * 100))
                cause_tags.append("主力一日游反手出货")
                diag_parts.append(
                    f"【资金反转】昨日主力净入{_fmt_yuan_short(prev_main_net)}，今日反手大幅净流出{_fmt_yuan_short(next_main_net)}"
                    f"（净占比{next_main_pct:+.1f}%，回吐昨日净入的{dump_ratio}%），确认短线资金做「一日游」套利兑现"
                )
            elif next_main_net < 0:
                diag_parts.append(
                    f"【资金承接】今日主力转为小幅净流出{_fmt_yuan_short(next_main_net)}（净占比{next_main_pct:+.1f}%），昨日抢筹资金未继续加仓锁仓"
                )
            elif next_main_net > 1e7:
                diag_parts.append(
                    f"【资金背离】今日主力仍净流入{_fmt_yuan_short(next_main_net)}，说明下跌主要由中小单/散户恐慌浮筹涌出所致，主力尚未完全撤退"
                )

        # Angle 3: Sector Drag vs Individual Stock Laggard Check
        ind_name = str(pick.get("industry") or "所属")
        if sector_next_pct is not None:
            if sector_next_pct <= -1.3:
                cause_tags.append("板块集体退潮拖累")
                diag_parts.append(
                    f"【板块拖累】{ind_name}板块今日整体回撤{sector_next_pct:+.2f}%，板块效应一日游退潮导致个股难以独善其身"
                )
            elif sector_next_pct >= 0.6 and cl_pct <= -1.5:
                cause_tags.append("板块飘红个股掉队")
                diag_parts.append(
                    f"【伪龙掉队】{ind_name}板块今日整体上涨{sector_next_pct:+.2f}%，但该股逆板块下跌{cl_pct:+.2f}%，属板块内辨识度不足的后排/卡位失败标的"
                )
        elif sh_index_pct <= -1.0:
            cause_tags.append("大盘普跌环境压制")
            diag_parts.append(f"【市场环境】受大盘指数走弱({sh_index_pct:+.2f}%)风险偏好收缩拖累")

        # Angle 4: Technical Support / Fake Breakout Check
        ma_st = str(pick.get("ma_align_stage") or "")
        if "刚突破" in ma_st and broke_ma5:
            cause_tags.append("均线假突破跌回密集区")
            diag_parts.append(
                f"【技术破位】昨日「{ma_st}」突破后今日未能守住均线支撑，收盘({cl_price:.2f})跌回MA5({ma5:.2f})下方形成短线『假突破』，前期粘合筹码转为短线阻力"
            )
        elif bucket == "stealth_accum" and (broke_ma5 or broke_ma10):
            cause_tags.append("潜伏跌破均线支撑")
            diag_parts.append(
                f"【支撑失守】低位潜伏形态今日收盘({cl_price:.2f})跌破{'MA10(' + f'{ma10:.2f})' if broke_ma10 else 'MA5(' + f'{ma5:.2f})'}防守位，短线蓄势节奏被破坏"
            )

        # Angle 5: Ex-Ante Hidden Weakness / Model Post-Mortem Lesson
        prev_pct = _safe_float(pick.get("pct_chg"))
        prev_verdict = str((prev_lhb_item or {}).get("chip_verdict") or "")
        lessons: list[str] = []
        if "量化" in prev_verdict:
            cause_tags.append("前日量化席位主导博弈")
            lessons.append("昨日龙虎榜实为「量化主导博弈」，量化资金次日习惯竞价/早盘无脑冲高砸盘做T，缺乏格局锁仓意愿")
        if bucket == "breakout_surge" and prev_pct >= 7.0 and "龙虎榜机构" not in (pick.get("dimensions") or []):
            lessons.append(f"昨日未封板但涨幅已达{prev_pct:+.2f}%（冲高未板本身说明尾盘已有分歧且积累较大短线获利盘），缺乏机构席位锁仓时次日极易回吐")
        if bucket == "stealth_accum" and op_pct <= -1.0:
            lessons.append("单日暗中吸筹股若次日竞价低开<-1%且无主动买盘拉红，说明主力仅试盘而非立即主升，应等放量过前高再右侧确认")
        if not lessons:
            if op_pct <= -1.2:
                lessons.append("强势共振股次日正常预期应平高开，竞价显著低开即代表『预期差转弱』，实操中早盘反抽不翻红应第一时间去弱留强")
            else:
                lessons.append("次日量能承接未能延续前日强度，实操中冲高分时跌破均价线应及时兑现保护利润")

        diag_parts.append(f"【复盘结论与启示】{'；'.join(lessons)}。")

        # Pick most informative primary cause badge
        priority_causes = [
            "主力一日游反手出货",
            "前日量化席位主导博弈",
            "均线假突破跌回密集区",
            "板块集体退潮拖累",
            "板块飘红个股掉队",
            "冲板炸板回落",
            "竞价低开闷杀无反抽",
            "高开低走诱多兑现",
            "潜伏跌破均线支撑",
            "冲高大幅回落",
        ]
        primary_cause = next((c for c in priority_causes if c in cause_tags), (cause_tags[0] if cause_tags else "资金接力断层"))
        diagnosis_full = " ".join(diag_parts)

    return {
        "code": pick["code"],
        "name": pick["name"],
        "board_type": pick.get("board_type", "主板"),
        "industry": pick.get("industry", ""),
        "concepts": pick.get("concepts") or [],
        "bucket": bucket,
        "bucket_title": BUCKET_LABELS.get(bucket, bucket),
        "pick_score": pick.get("omni_score", 0),
        "pick_dim_count": pick.get("dim_count", 0),
        "pick_dimensions": pick.get("dimensions") or [],
        "pick_pct_chg": pick.get("pct_chg", 0),
        "pick_reason": pick.get("reason_summary", ""),
        "pick_main_net": prev_main_net,
        "pick_mv_pct": pick.get("main_net_mv_pct", 0),
        "open_pct": op_pct,
        "high_pct": hi_pct,
        "low_pct": lo_pct,
        "close_pct": cl_pct,
        "close_price": cl_price,
        "upper_shadow_pct": upper_shadow,
        "vol_chg_ratio": vol_chg_ratio,
        "next_turnover_amount": next_amt,
        "has_next_flow": has_next_flow,
        "next_main_net": round(next_main_net, 2),
        "next_main_pct": round(next_main_pct, 1),
        "sector_next_pct": sector_next_pct,
        "broke_ma5": broke_ma5,
        "broke_ma10": broke_ma10,
        "is_zt_next": is_zt_next,
        "is_zb_next": is_zb_next,
        "is_dt_next": is_dt_next,
        "status": status,  # "matched" | "partial" | "diverged"
        "verdict_label": verdict_label,
        "primary_cause": primary_cause,
        "cause_tags": cause_tags,
        "diagnosis": diagnosis_full,
    }


def fetch_and_verify_previous_omni_picks(
    fetcher: AShareFetcher,
    date_yyyymmdd: str,
    today_zt_codes: set[str] | None = None,
    today_zb_codes: set[str] | None = None,
    today_dt_codes: set[str] | None = None,
    ths_industries: list[dict[str, Any]] | None = None,
    sh_index_pct: float = 0.0,
    out_dir: Path | None = None,
    site_dir: Path | None = None,
    pages_url: str = "",
) -> dict[str, Any]:
    """Verify all picks from T-1's 核心严选池 against T's actual market performance."""
    cache_path = fetcher._day_cache_dir(date_yyyymmdd) / "omni_verification.json"
    cached = fetcher._read_json_cache(cache_path)
    if isinstance(cached, dict) and cached.get("enabled") and cached.get("items"):
        return cached

    verify_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
    prev_yyyymmdd = _resolve_previous_trade_date(fetcher, date_yyyymmdd)
    empty: dict[str, Any] = {
        "enabled": False,
        "pick_date": "",
        "verify_date": verify_dash,
        "total_picks": 0,
        "matched_count": 0,
        "partial_count": 0,
        "diverged_count": 0,
        "match_rate_pct": 0.0,
        "profit_opp_rate_pct": 0.0,
        "avg_close_pct": 0.0,
        "avg_high_pct": 0.0,
        "next_zt_count": 0,
        "bucket_stats": [],
        "cause_distribution": [],
        "overall_conclusion": "",
        "actionable_lessons": [],
        "items": [],
    }
    if not prev_yyyymmdd:
        return empty

    pick_dash = f"{prev_yyyymmdd[:4]}-{prev_yyyymmdd[4:6]}-{prev_yyyymmdd[6:8]}"
    prev_omni, prev_lhb_meta = _load_previous_omni_picks(
        fetcher=fetcher,
        prev_yyyymmdd=prev_yyyymmdd,
        out_dir=out_dir,
        site_dir=site_dir,
        pages_url=pages_url,
    )
    raw_picks = prev_omni.get("items") or []
    if not raw_picks:
        return empty

    codes = [str(x.get("code") or "").zfill(6) for x in raw_picks if x.get("code")]
    bars_map = _fetch_next_day_bars(codes, date_yyyymmdd)
    next_flow_map = fetcher.fetch_batch_fund_flow(codes, date_yyyymmdd)

    # Build sector performance lookup from THS industries if available
    sec_pct_map: dict[str, float] = {}
    for ind_row in ths_industries or []:
        nm = str(ind_row.get("name") or "").strip()
        if nm:
            sec_pct_map[nm] = _safe_float(ind_row.get("pct_chg"))

    zt_set = today_zt_codes or set()
    zb_set = today_zb_codes or set()
    dt_set = today_dt_codes or set()

    results: list[dict[str, Any]] = []
    for p in raw_picks:
        c = str(p.get("code") or "").zfill(6)
        bar = bars_map.get(c)
        if not bar:
            continue
        ind = str(p.get("industry") or "").strip()
        sec_pct = sec_pct_map.get(ind)
        if sec_pct is None and ind:
            # Fuzzy prefix match (e.g. "电力设备" vs "电气设备", "计算机" vs "计算机应用")
            for k_nm, k_val in sec_pct_map.items():
                if ind[:2] and ind[:2] in k_nm:
                    sec_pct = k_val
                    break

        ev = _evaluate_single_pick(
            pick=p,
            bar=bar,
            next_flow=next_flow_map.get(c) or {},
            is_zt_next=(c in zt_set or bar.get("close_pct", 0) >= 9.85 and p.get("board_type") == "主板"),
            is_zb_next=(c in zb_set),
            is_dt_next=(c in dt_set),
            sector_next_pct=sec_pct,
            sh_index_pct=sh_index_pct,
            prev_lhb_item=prev_lhb_meta.get(c),
        )
        results.append(ev)

    if not results:
        return empty

    total = len(results)
    matched = [x for x in results if x["status"] == "matched"]
    partial = [x for x in results if x["status"] == "partial"]
    diverged = [x for x in results if x["status"] == "diverged"]

    # Consistency rate counts fully matched; intraday profit-opportunity rate counts high_pct >= 2.0% or matched
    match_rate = round(len(matched) / total * 100.0, 1)
    strict_or_partial_rate = round((len(matched) + len(partial)) / total * 100.0, 1)
    profit_opp_rate = round(
        sum(1 for x in results if x["high_pct"] >= 2.0 or x["status"] == "matched") / total * 100.0,
        1,
    )
    avg_close = round(sum(x["close_pct"] for x in results) / total, 2)
    avg_high = round(sum(x["high_pct"] for x in results) / total, 2)
    next_zt_cnt = sum(1 for x in results if x["is_zt_next"])

    # Bucket-level stats & dedicated per-pool post-mortem conclusion for all 3 pools
    bucket_stats: list[dict[str, Any]] = []
    for b_key, b_title in BUCKET_LABELS.items():
        grp = [x for x in results if x["bucket"] == b_key]
        if not grp:
            continue
        m_grp = [x for x in grp if x["status"] == "matched"]
        d_grp = [x for x in grp if x["status"] == "diverged"]
        p_grp = [x for x in grp if x["status"] == "partial"]
        m_cnt, d_cnt, p_cnt = len(m_grp), len(d_grp), len(p_grp)
        best = max(grp, key=lambda x: x["close_pct"])
        worst = min(grp, key=lambda x: x["close_pct"])
        b_match_rate = round(m_cnt / len(grp) * 100.0, 1)
        b_unbeaten_rate = round((m_cnt + p_cnt) / len(grp) * 100.0, 1)
        b_avg_cl = round(sum(x["close_pct"] for x in grp) / len(grp), 2)
        b_avg_hi = round(sum(x["high_pct"] for x in grp) / len(grp), 2)

        b_causes = Counter(
            x["primary_cause"]
            for x in grp
            if (x["status"] == "diverged" or (x["status"] == "partial" and x["close_pct"] < 0))
            and x["primary_cause"]
        )
        b_top_causes = [{"cause": k, "count": v} for k, v in b_causes.most_common(3)]

        # Synthesize dedicated per-pool verification & root-cause conclusion
        b_conc_parts: list[str] = [
            f"本池共核验 {len(grp)} 只：符合预期 {m_cnt} 只（一致率 {b_match_rate:.0f}% / 不败率 {b_unbeaten_rate:.0f}%），"
            f"分歧整固 {p_cnt} 只，不及预期 {d_cnt} 只（池均收 {b_avg_cl:+.2f}% / 盘中均高 {b_avg_hi:+.2f}%）。"
        ]
        if m_grp:
            top_winners = "、".join(
                f"{w['name']}({w['close_pct']:+.2f}%)"
                for w in sorted(m_grp, key=lambda z: -z["close_pct"])[:3]
            )
            b_conc_parts.append(f"兑现代表：{top_winners}。")

        if d_grp:
            div_sample = "、".join(
                f"{w['name']}({w['close_pct']:+.2f}%)"
                for w in sorted(d_grp, key=lambda z: z["close_pct"])[:3]
            )
            cause_txt = "、".join(f"{c['cause']}({c['count']}只)" for c in b_top_causes) or "资金接力断层"
            if b_key == "zt_core":
                advice = "打板/接力核心若前日属纯量化席位主导或次日竞价低开无承接，极易出现一日游兑现，应优先锁定有机构净买或主线最早首封的真龙头。"
            elif b_key == "breakout_surge":
                advice = "未涨停突破精选股若前日大涨未封板且无机构席位加持，次日一旦平低开跌破 MA5 即构成短线『假突破』，实操中严禁追高、须以回踩 5 日线缩量企稳确认真突破。"
            else:
                advice = "低位潜伏精选股重在『暗吸蓄势』而非次日必爆，部分单日吸筹属主力试盘建仓；若次日竞价低开<-1%或收盘跌破 MA5/MA10 防守线，说明蓄势破位应及时止损或等右侧放量过前高再介入。"
            b_conc_parts.append(f"不一致归因（{div_sample}）：主因集中于{cause_txt}。结论启示：{advice}")
        else:
            b_conc_parts.append("本池全部标的次日走势均符合或基本符合多头预期，无破位背离个股。")

        bucket_stats.append(
            {
                "key": b_key,
                "title": b_title,
                "total": len(grp),
                "matched_count": m_cnt,
                "partial_count": p_cnt,
                "diverged_count": d_cnt,
                "match_rate_pct": b_match_rate,
                "unbeaten_rate_pct": b_unbeaten_rate,
                "avg_close_pct": b_avg_cl,
                "avg_high_pct": b_avg_hi,
                "best_stock": f"{best['name']}({best['close_pct']:+.2f}%)",
                "worst_stock": f"{worst['name']}({worst['close_pct']:+.2f}%)",
                "top_causes": b_top_causes,
                "bucket_conclusion": " ".join(b_conc_parts),
            }
        )

    # Aggregate failure causes strictly across diverged stocks (plus negative-close partial fades)
    cause_counter: Counter[str] = Counter()
    for x in results:
        if x["status"] == "diverged" or (x["status"] == "partial" and x["close_pct"] < 0):
            if x["primary_cause"]:
                cause_counter[x["primary_cause"]] += 1

    cause_dist = [{"cause": k, "count": v} for k, v in cause_counter.most_common(6)]

    # Compare institutional-backed picks vs non-institutional picks for empirical insight!
    inst_picks = [x for x in results if "龙虎榜机构" in x["pick_dimensions"]]
    non_inst_picks = [x for x in results if "龙虎榜机构" not in x["pick_dimensions"]]

    # Synthesize Portfolio-Level Conclusion & Actionable Strategy Lessons
    best_bucket = max(bucket_stats, key=lambda b: b["avg_close_pct"]) if bucket_stats else None
    weak_bucket = min(bucket_stats, key=lambda b: b["avg_close_pct"]) if bucket_stats else None

    summary_sentences: list[str] = [
        f"对上一交易日（{pick_dash}）核心严选池共 {total} 只标的进行 {verify_dash} 全量实盘回验："
        f"完全符合预期 {len(matched)} 只（一致率 {match_rate:.1f}%），冲高回落/良性整固 {len(partial)} 只（合计不败率 {strict_or_partial_rate:.1f}%），"
        f"走势背离不及预期 {len(diverged)} 只；全池平均收盘 {avg_close:+.2f}%（盘中平均最高冲高 {avg_high:+.2f}%，日内给溢价率 {profit_opp_rate:.1f}%，命中 {next_zt_cnt} 只次日涨停）。"
    ]
    if best_bucket and weak_bucket and best_bucket["key"] != weak_bucket["key"]:
        summary_sentences.append(
            f"分赛道看，「{best_bucket['title']}」表现最强（一致率 {best_bucket['match_rate_pct']:.0f}%，均收 {best_bucket['avg_close_pct']:+.2f}%，代表：{best_bucket['best_stock']}），"
            f"而「{weak_bucket['title']}」承接相对偏弱（均收 {weak_bucket['avg_close_pct']:+.2f}%）。"
        )
    if len(inst_picks) >= 2:
        inst_avg = round(sum(x["close_pct"] for x in inst_picks) / len(inst_picks), 2)
        inst_win = round(sum(1 for x in inst_picks if x["status"] == "matched") / len(inst_picks) * 100.0, 0)
        summary_sentences.append(
            f"多因子交叉归因显示：昨日叠加「龙虎榜机构净买」的 {len(inst_picks)} 只严选股今日一致率高达 {inst_win:.0f}%、平均收盘 {inst_avg:+.2f}%，真机构锁仓溢价显著优于纯游资/量化博弈标的。"
        )
    if diverged:
        top_causes_str = "、".join(f"{c['cause']}({c['count']}只)" for c in cause_dist[:3])
        div_names = "、".join(f"{x['name']}({x['close_pct']:+.2f}%)" for x in sorted(diverged, key=lambda z: z["close_pct"])[:4])
        summary_sentences.append(
            f"针对 {len(diverged)} 只不及预期标的（如 {div_names}），核心背离根源集中于：{top_causes_str}。"
        )

    lessons_out: list[str] = []
    low_open_diverged = [x for x in diverged if x["open_pct"] <= -1.2]
    if low_open_diverged:
        lessons_out.append(
            f"【竞价过滤纪律】本次 {len(diverged)} 只背离股中有 {len(low_open_diverged)} 只在早盘竞价即低开 ≤ -1.2%（弱于多维共振应有的平高开预期）：实盘中严选股次日若竞价大幅低开且开盘 15 分钟不能放量翻红，代表资金放弃接力，应直接放弃介入或第一时间去弱留强。"
        )
    if any("量化" in x["primary_cause"] or "一日游" in x["primary_cause"] for x in diverged + partial):
        lessons_out.append(
            "【席位纯度修正】量化主导或单日脉冲吸筹而无机构配合的标的，次日极易出现『主力反手砸盘一日游』；优先聚焦龙虎榜有机构净买或近 5 日连续 3 天以上净流入的共振票。"
        )
    if any("假突破" in x["primary_cause"] for x in diverged):
        lessons_out.append(
            "【均线突破确认】未涨停的四线/三线突破股若前日涨幅已超 +7% 但未封板，次日不宜追高，须以『回踩不破 MA5 均线且缩量承接』作为真突破确认标准。"
        )
    if any("板块集体退潮" in x["primary_cause"] for x in diverged):
        lessons_out.append(
            "【板块联动风控】当个股所属行业板块早盘整体跌幅超过 -1.5% 进入退潮分歧时，后排跟风共振股胜率骤降，仅保留板块内最早涨停或机构重金锁仓的唯一核心。"
        )
    if not lessons_out:
        lessons_out.append("【执行纪律】坚持分歧低吸、冲高分批兑现，跌破 5 日均线严格执行短线防守。")

    # Sort items so diverged stocks can be inspected clearly, or keep grouped:
    # Default order: diverged first? Wait: in UI we provide instant filter tabs (全部 / ❌不一致深度归因 / ✅符合预期),
    # let's sort by status priority in diverging view, and in default `items` put diverged & partial highlighted or keep bucket+score order!
    payload = {
        "enabled": True,
        "pick_date": pick_dash,
        "verify_date": verify_dash,
        "total_picks": total,
        "matched_count": len(matched),
        "partial_count": len(partial),
        "diverged_count": len(diverged),
        "match_rate_pct": match_rate,
        "unbeaten_rate_pct": strict_or_partial_rate,
        "profit_opp_rate_pct": profit_opp_rate,
        "avg_close_pct": avg_close,
        "avg_high_pct": avg_high,
        "next_zt_count": next_zt_cnt,
        "bucket_stats": bucket_stats,
        "cause_distribution": cause_dist,
        "overall_conclusion": " ".join(summary_sentences),
        "actionable_lessons": lessons_out,
        "items": results,
    }
    fetcher._write_json_cache(cache_path, payload)
    return payload
