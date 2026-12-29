"""GitHub Pages static site & historical index builder."""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from jinja2 import Template

from .analyzer import format_yuan
from .fetcher import now_cst
from .models import DailyResearchReport

INDEX_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>A股每日涨停与龙虎榜复盘看板</title>
<style>
  :root {
    --bg: #f4f6fa;
    --surface: #ffffff;
    --surface-2: #f8fafc;
    --border: #e2e8f0;
    --text: #0f172a;
    --muted: #64748b;
    --up: #dc2626;
    --up-soft: #fee2e2;
    --down: #16a34a;
    --amber: #d97706;
    --amber-soft: #fef3c7;
    --blue: #2563eb;
    --blue-soft: #dbeafe;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.55;
  }
  .wrap { max-width: 1120px; margin: 0 auto; padding: 24px 18px 56px; }
  .hero {
    background: linear-gradient(135deg, #0f172a 0%, #1e293b 65%, #1d4ed8 100%);
    color: #fff; border-radius: 16px; padding: 24px 26px; margin-bottom: 20px;
    box-shadow: 0 10px 30px rgba(15, 23, 42, 0.18);
  }
  .hero h1 { margin: 0 0 6px; font-size: 24px; }
  .hero p { margin: 0; color: #cbd5e1; font-size: 13.5px; }
  .latest-card, .ledger-card {
    background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
    padding: 18px 20px; margin-bottom: 20px; box-shadow: 0 2px 10px rgba(15,23,42,.05);
  }
  .ledger-card {
    border-color: rgba(37, 99, 235, 0.28);
    background: linear-gradient(180deg, rgba(219, 234, 254, 0.35) 0%, var(--surface) 60%);
  }
  .latest-head { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; margin-bottom: 12px; }
  .btn-primary {
    display: inline-block; background: var(--blue); color: #fff; text-decoration: none;
    padding: 8px 16px; border-radius: 9px; font-weight: 600; font-size: 13.5px;
  }
  .btn-primary:hover { opacity: 0.92; }
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(135px, 1fr)); gap: 10px; }
  .kpi { background: var(--surface-2); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; }
  .kpi .l { font-size: 11.5px; color: var(--muted); }
  .kpi .v { font-size: 19px; font-weight: 700; margin-top: 2px; font-variant-numeric: tabular-nums; }
  .up { color: var(--up); } .down { color: var(--down); } .blue { color: var(--blue); } .amber { color: var(--amber); }
  .panel {
    background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
    padding: 16px 18px; box-shadow: 0 2px 10px rgba(15,23,42,.05);
  }
  .panel h2 { margin: 0 0 12px; font-size: 16px; }
  .table-wrap { overflow-x: auto; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { padding: 10px 10px; border-bottom: 1px solid var(--border); text-align: left; white-space: nowrap; }
  th { color: var(--muted); font-weight: 600; background: var(--surface-2); }
  .pill { display: inline-block; padding: 2px 8px; border-radius: 99px; font-size: 11.5px; font-weight: 600; background: var(--blue-soft); color: var(--blue); margin-right: 4px; }
  .pill-up { background: var(--up-soft); color: var(--up); }
  a.row-link { color: var(--blue); font-weight: 600; text-decoration: none; }
  a.row-link:hover { text-decoration: underline; }
  .mob-history-cards { display: none; }
  .mob-day-card {
    display: block; text-decoration: none; color: inherit;
    background: var(--surface-2); border: 1px solid var(--border); border-radius: 11px;
    padding: 11px 12px; margin-bottom: 10px;
  }
  .mob-day-card:last-child { margin-bottom: 0; }
  .mob-day-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 8px; }
  .mob-day-metrics { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; margin-bottom: 8px; }
  .mob-day-m { background: var(--surface); border: 1px solid var(--border); border-radius: 7px; padding: 5px 7px; }
  .mob-day-m .l { font-size: 10.5px; color: var(--muted); }
  .mob-day-m .v { font-size: 13px; font-weight: 700; font-variant-numeric: tabular-nums; margin-top: 1px; }
  .mob-day-tags { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; font-size: 11.5px; color: var(--muted); }
  .footer { text-align: center; color: var(--muted); font-size: 12px; margin-top: 24px; }
  @media (max-width: 640px) {
    html, body { overflow-x: clip; }
    .wrap { padding: 11px 10px 38px; }
    .hero { padding: 15px 14px; border-radius: 13px; margin-bottom: 12px; }
    .hero h1 { font-size: 18px; line-height: 1.3; }
    .hero p { font-size: 11.5px; line-height: 1.45; }
    .latest-card, .ledger-card, .panel { padding: 12px 12px; border-radius: 12px; margin-bottom: 13px; }
    .latest-head { gap: 8px; }
    .btn-primary { width: 100%; text-align: center; padding: 9px 14px; font-size: 13px; }
    .kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 7px; }
    .kpis .kpi:last-child:nth-child(odd) { grid-column: span 2; }
    .kpi { padding: 8px 10px; }
    .kpi .l { font-size: 11px; }
    .kpi .v { font-size: 16.5px; }
    .pill { margin-bottom: 3px; font-size: 11px; }
    .desktop-history-table { display: none; }
    .mob-history-cards { display: block; }
  }
</style>
</head>
<body>
<div class="wrap">
  <div class="hero">
    <h1>A股每日涨停、龙虎榜与全维共振复盘看板</h1>
    <p>由 GitHub Actions 每个交易日收盘后自动运行生成 ｜ 涵盖核心严选多维共振池、次日T+1实盘验证归因、高占比资金抢筹、全市场均线合一、涨停1分钟分时与龙虎榜席位拆解</p>
  </div>

  {% if latest %}
  <div class="latest-card">
    <div class="latest-head">
      <div>
        <span class="pill pill-up">最新复盘</span>
        <strong style="font-size:18px;margin-left:4px;">{{ latest.trade_date }}</strong>
        <span style="color:var(--muted);font-size:12.5px;margin-left:8px;">主线：{{ latest.top_themes | join(' / ') }}</span>
      </div>
      <a class="btn-primary" href="{{ latest.report_href }}">查看 {{ latest.trade_date }} 完整交互报告 →</a>
    </div>
    <div class="kpis">
      <div class="kpi"><div class="l">涨停家数</div><div class="v up">{{ latest.zt_count }}</div></div>
      <div class="kpi"><div class="l">封板率 / 炸板</div><div class="v amber">{{ latest.seal_rate_pct }}% ({{ latest.zb_count }})</div></div>
      <div class="kpi"><div class="l">跌停家数</div><div class="v down">{{ latest.dt_count }}</div></div>
      <div class="kpi"><div class="l">最高连板</div><div class="v up">{{ latest.max_boards }}连板</div></div>
      <div class="kpi"><div class="l">昨涨停均涨</div><div class="v {{ 'up' if latest.prev_zt_avg_pct >= 0 else 'down' }}">{{ "%+.2f"|format(latest.prev_zt_avg_pct) }}%</div></div>
      <div class="kpi"><div class="l">龙虎榜(涨停上榜)</div><div class="v blue">{{ latest.lhb_count }} ({{ latest.zt_on_lhb_count }})</div></div>
      <div class="kpi"><div class="l">涨停主力净流入</div><div class="v up">{{ latest.zt_main_net_str or '-' }}</div></div>
      <div class="kpi"><div class="l">沪深两市总成交</div><div class="v blue">{{ latest.market_amount_str or '-' }}</div></div>
      <div class="kpi"><div class="l">国家政策(S级)</div><div class="v amber">{{ latest.policy_count or 0 }} ({{ latest.policy_s_count or 0 }})</div></div>
    </div>
    {% if latest.top_omni_picks %}
    <div style="margin-top:10px;font-size:12.5px;color:var(--muted);">
      <strong>🎯 核心严选多维共振代表：</strong>
      {% for op in latest.top_omni_picks %}<span class="pill pill-up">{{ op }}</span>{% endfor %}
    </div>
    {% elif latest.top_potentials %}
    <div style="margin-top:10px;font-size:12.5px;color:var(--muted);">
      <strong>多因子潜力观察 Top 4：</strong>
      {% for pt in latest.top_potentials %}<span class="pill pill-up">{{ pt }}</span>{% endfor %}
    </div>
    {% endif %}
    {% if latest.omni_verify %}
    <div style="margin-top:8px;font-size:12.5px;color:var(--muted);">
      <strong>📋 上期({{ latest.omni_verify.pick_date }})严选今日实盘回验：</strong>
      <span class="pill {{ 'pill-up' if latest.omni_verify.match_rate_pct >= 55 else '' }}">一致 {{ latest.omni_verify.matched_count }}/{{ latest.omni_verify.total_picks }} ({{ latest.omni_verify.match_rate_pct }}%)</span>
      <span class="pill">不败率 {{ latest.omni_verify.unbeaten_rate_pct }}%</span>
      <span class="pill {{ 'pill-up' if latest.omni_verify.avg_close_pct >= 0 else '' }}">均收 {{ "%+.2f"|format(latest.omni_verify.avg_close_pct) }}% / 均高 {{ "%+.2f"|format(latest.omni_verify.avg_high_pct) }}%</span>
    </div>
    {% endif %}
    {% if latest.top_policy_sectors %}
    <div style="margin-top:10px;font-size:12.5px;color:var(--muted);">
      <strong>政策共振方向：</strong>
      {% for ps in latest.top_policy_sectors %}<span class="pill" style="background:var(--amber-soft);color:var(--amber);">{{ ps }}</span>{% endfor %}
    </div>
    {% endif %}
  </div>
  {% endif %}

  {% if verify_ledger %}
  <div class="ledger-card">
    <div class="latest-head" style="margin-bottom:10px;">
      <div>
        <span class="pill">T+1 实盘跟踪</span>
        <strong style="font-size:16px;margin-left:4px;">📈 核心严选池 · 历史实盘次日验证累计账本</strong>
      </div>
      <span style="font-size:12px;color:var(--muted);">覆盖涨停主升 · 未涨停突破 · 低位潜伏三大严选池全量跟踪</span>
    </div>
    <div class="kpis">
      <div class="kpi"><div class="l">累计回验交易日</div><div class="v blue">{{ verify_ledger.days }} 天</div></div>
      <div class="kpi"><div class="l">累计核验严选股</div><div class="v">{{ verify_ledger.total_picks }} 只</div></div>
      <div class="kpi"><div class="l">符合预期一致率</div><div class="v up">{{ verify_ledger.match_rate_pct }}%</div></div>
      <div class="kpi"><div class="l">不败率 (一致+整固)</div><div class="v blue">{{ verify_ledger.unbeaten_rate_pct }}%</div></div>
      <div class="kpi"><div class="l">次日平均收盘溢价</div><div class="v {{ 'up' if verify_ledger.avg_close_pct >= 0 else 'down' }}">{{ "%+.2f"|format(verify_ledger.avg_close_pct) }}%</div></div>
      <div class="kpi"><div class="l">次日盘中均高 / 涨停</div><div class="v up">{{ "%+.2f"|format(verify_ledger.avg_high_pct) }}% ({{ verify_ledger.next_zt_count }}板)</div></div>
    </div>
  </div>
  {% endif %}

  <div class="panel">
    <h2>历史复盘归档（共 {{ records | length }} 个交易日）</h2>
    <div class="table-wrap desktop-history-table">
      <table>
        <thead>
          <tr>
            <th>交易日</th>
            <th>涨停</th>
            <th>炸板 / 封板率</th>
            <th>跌停</th>
            <th>最高连板</th>
            <th>昨涨停均涨</th>
            <th>龙虎榜(涨停)</th>
            <th>涨停主力净流</th>
            <th>核心题材主线 Top 3</th>
            <th>核心严选 / 潜力代表</th>
            <th>上期严选次日回验</th>
            <th>报告</th>
          </tr>
        </thead>
        <tbody>
          {% for r in records %}
          <tr>
            <td><a class="row-link" href="{{ r.report_href }}"><strong>{{ r.trade_date }}</strong></a></td>
            <td class="up"><strong>{{ r.zt_count }}</strong></td>
            <td>{{ r.zb_count }} / {{ r.seal_rate_pct }}%</td>
            <td class="down">{{ r.dt_count }}</td>
            <td class="up">{{ r.max_boards }}板</td>
            <td class="{{ 'up' if r.prev_zt_avg_pct >= 0 else 'down' }}">{{ "%+.2f"|format(r.prev_zt_avg_pct) }}%</td>
            <td>{{ r.lhb_count }} ({{ r.zt_on_lhb_count }})</td>
            <td class="up"><strong>{{ r.zt_main_net_str or '-' }}</strong></td>
            <td>{% for t in r.top_themes %}<span class="pill">{{ t }}</span>{% endfor %}</td>
            <td>
              {% if r.top_omni_picks %}
                {% for op in r.top_omni_picks[:2] %}<span class="pill pill-up">{{ op }}</span>{% endfor %}
              {% else %}
                {% for pt in (r.top_potentials or [])[:2] %}<span class="pill pill-up">{{ pt }}</span>{% endfor %}
              {% endif %}
            </td>
            <td>
              {% if r.omni_verify %}
                <span class="pill {{ 'pill-up' if r.omni_verify.match_rate_pct >= 55 else '' }}">一致 {{ r.omni_verify.matched_count }}/{{ r.omni_verify.total_picks }} ({{ r.omni_verify.match_rate_pct }}%)</span>
                <span class="{{ 'up' if r.omni_verify.avg_close_pct >= 0 else 'down' }}" style="font-weight:700;">{{ "%+.2f"|format(r.omni_verify.avg_close_pct) }}%</span>
              {% else %}
                <span style="color:var(--muted);">—</span>
              {% endif %}
            </td>
            <td><a class="row-link" href="{{ r.report_href }}">打开报告 →</a></td>
          </tr>
          {% endfor %}
        </tbody>
      </table>
    </div>
    <div class="mob-history-cards">
      {% for r in records %}
      <a class="mob-day-card" href="{{ r.report_href }}">
        <div class="mob-day-head">
          <strong style="font-size:15px;">📅 {{ r.trade_date }}</strong>
          <span class="pill" style="margin:0;">打开报告 →</span>
        </div>
        <div class="mob-day-metrics">
          <div class="mob-day-m"><div class="l">涨停 / 连板</div><div class="v up">{{ r.zt_count }}只 ({{ r.max_boards }}板)</div></div>
          <div class="mob-day-m"><div class="l">封板率 / 跌停</div><div class="v amber">{{ r.seal_rate_pct }}% / {{ r.dt_count }}跌</div></div>
          <div class="mob-day-m"><div class="l">昨涨停均涨</div><div class="v {{ 'up' if r.prev_zt_avg_pct >= 0 else 'down' }}">{{ "%+.2f"|format(r.prev_zt_avg_pct) }}%</div></div>
          <div class="mob-day-m"><div class="l">涨停主力净流</div><div class="v up">{{ r.zt_main_net_str or '-' }}</div></div>
          <div class="mob-day-m"><div class="l">龙虎榜(涨停)</div><div class="v blue">{{ r.lhb_count }} ({{ r.zt_on_lhb_count }})</div></div>
          <div class="mob-day-m"><div class="l">两市成交</div><div class="v">{{ r.market_amount_str or '-' }}</div></div>
        </div>
        <div class="mob-day-tags">
          {% for t in r.top_themes %}<span class="pill">{{ t }}</span>{% endfor %}
          {% if r.top_omni_picks %}
            {% for op in r.top_omni_picks[:2] %}<span class="pill pill-up">{{ op }}</span>{% endfor %}
          {% elif r.top_potentials %}
            {% for pt in r.top_potentials[:2] %}<span class="pill pill-up">{{ pt }}</span>{% endfor %}
          {% endif %}
          {% if r.omni_verify %}
            <span class="pill {{ 'pill-up' if r.omni_verify.match_rate_pct >= 55 else '' }}">回验一致 {{ r.omni_verify.match_rate_pct }}% ({{ "%+.2f"|format(r.omni_verify.avg_close_pct) }}%)</span>
          {% endif %}
        </div>
      </a>
      {% endfor %}
    </div>
  </div>

  <div class="footer">
    最后更新时间：{{ updated_at }} ｜ Powered by ashare-zt-research &amp; GitHub Pages
  </div>
</div>
</body>
</html>
"""


def update_pages_site(
    report: DailyResearchReport,
    html_report_path: Path | str,
    site_dir: Path | str,
) -> Path:
    """Copy daily HTML report into site_dir/reports/, update manifest.json, and render site_dir/index.html."""
    site = Path(site_dir)
    reports_sub = site / "reports"
    reports_sub.mkdir(parents=True, exist_ok=True)

    src_html = Path(html_report_path)
    dst_html = reports_sub / src_html.name
    if src_html.resolve() != dst_html.resolve():
        shutil.copy2(src_html, dst_html)

    # Load existing manifest
    manifest_path = site / "manifest.json"
    entries: dict[str, dict[str, Any]] = {}
    if manifest_path.exists():
        try:
            raw = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                for item in raw:
                    if isinstance(item, dict) and item.get("trade_date"):
                        entries[str(item["trade_date"])] = item
        except Exception:
            pass

    s = report.sentiment
    top_themes = [
        f"{cl.theme}({cl.count})"
        for cl in report.theme_clusters
        if cl.theme != "独立/公告题材"
    ][:3]
    if not top_themes and report.theme_clusters:
        top_themes = [f"{cl.theme}({cl.count})" for cl in report.theme_clusters[:3]]

    top_policy_sectors = [
        f"{ps.sector}({len(ps.matched_zt_codes)}涨停)" if ps.matched_zt_codes else ps.sector
        for ps in report.policy_signals[:3]
    ]
    top_potentials = [
        f"{st.name}({st.potential_score:.0f}分·{st.zt_stats_label})"
        for st in sorted(report.zt_stocks, key=lambda x: (-x.potential_score, -x.main_net_amount))
        if st.potential_tier not in ("风险警示", "高位风向标")
    ][:4]

    om = report.omni_picks or {}
    omni_items = om.get("items") or []
    top_omni_picks = [
        f"{it['name']}({it.get('dim_count', 0)}维·{float(it.get('omni_score') or 0):.0f}分)"
        for it in omni_items[:4]
        if it.get("name")
    ]
    omni_selected_count = int(om.get("total_selected") or len(omni_items)) if om.get("enabled") else 0

    ov = report.omni_verification or {}
    omni_verify: dict[str, Any] | None = None
    if ov.get("enabled") and int(ov.get("total_picks") or 0) > 0:
        total_p = int(ov.get("total_picks") or 0)
        matched_p = int(ov.get("matched_count") or 0)
        partial_p = int(ov.get("partial_count") or 0)
        diverged_p = int(ov.get("diverged_count") or 0)
        omni_verify = {
            "pick_date": str(ov.get("pick_date") or ""),
            "verify_date": str(ov.get("verify_date") or report.trade_date),
            "total_picks": total_p,
            "matched_count": matched_p,
            "partial_count": partial_p,
            "diverged_count": diverged_p,
            "match_rate_pct": round(float(ov.get("match_rate_pct") or 0.0), 1),
            "unbeaten_rate_pct": round((matched_p + partial_p) / max(1, total_p) * 100.0, 1),
            "profit_opp_rate_pct": round(float(ov.get("profit_opp_rate_pct") or 0.0), 1),
            "avg_close_pct": round(float(ov.get("avg_close_pct") or 0.0), 2),
            "avg_high_pct": round(float(ov.get("avg_high_pct") or 0.0), 2),
            "next_zt_count": int(ov.get("next_zt_count") or 0),
        }

    mo = report.market_overview
    market_amount_str = ""
    if mo.total_market_amount >= 1e12:
        market_amount_str = f"{mo.total_market_amount / 1e12:.2f}万亿"
    elif mo.total_market_amount > 0:
        market_amount_str = format_yuan(mo.total_market_amount)

    entries[report.trade_date] = {
        "trade_date": report.trade_date,
        "market_amount_str": market_amount_str,
        "zt_count": s.zt_count,
        "zb_count": s.zb_count,
        "dt_count": s.dt_count,
        "seal_rate_pct": s.seal_rate_pct,
        "max_boards": s.max_consecutive_boards,
        "lianban_count": s.lianban_count,
        "prev_zt_avg_pct": s.prev_zt_avg_pct,
        "promotion_rate_pct": s.promotion_rate_pct,
        "lhb_count": s.lhb_count,
        "zt_on_lhb_count": s.zt_on_lhb_count,
        "lhb_inst_net_str": format_yuan(s.lhb_inst_net_total),
        "zt_main_net_str": format_yuan(s.zt_main_net_total) if s.zt_pos_flow_count else "",
        "top_potentials": top_potentials,
        "omni_selected_count": omni_selected_count,
        "top_omni_picks": top_omni_picks,
        "omni_verify": omni_verify,
        "policy_count": s.policy_count,
        "policy_s_count": s.policy_s_count,
        "top_policy_sectors": top_policy_sectors,
        "top_themes": top_themes,
        "report_href": f"reports/{dst_html.name}",
        "updated_at": report.generated_at,
    }

    # Sort descending by trade_date, keep records whose report file exists
    records = sorted(
        (v for v in entries.values() if (site / v["report_href"]).exists()),
        key=lambda x: x["trade_date"],
        reverse=True,
    )
    manifest_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")

    # Add .nojekyll so GitHub Pages serves raw files cleanly
    (site / ".nojekyll").write_text("", encoding="utf-8")

    # Aggregate cumulative historical T+1 verification ledger across archived days
    v_recs = [
        r["omni_verify"]
        for r in records
        if isinstance(r.get("omni_verify"), dict) and int(r["omni_verify"].get("total_picks") or 0) > 0
    ]
    verify_ledger: dict[str, Any] | None = None
    if v_recs:
        tot_picks_all = sum(int(v.get("total_picks") or 0) for v in v_recs)
        tot_matched_all = sum(int(v.get("matched_count") or 0) for v in v_recs)
        tot_partial_all = sum(int(v.get("partial_count") or 0) for v in v_recs)
        tot_zt_all = sum(int(v.get("next_zt_count") or 0) for v in v_recs)
        w_close = sum(float(v.get("avg_close_pct") or 0.0) * int(v.get("total_picks") or 0) for v in v_recs) / max(1, tot_picks_all)
        w_high = sum(float(v.get("avg_high_pct") or 0.0) * int(v.get("total_picks") or 0) for v in v_recs) / max(1, tot_picks_all)
        verify_ledger = {
            "days": len(v_recs),
            "total_picks": tot_picks_all,
            "matched_count": tot_matched_all,
            "match_rate_pct": round(tot_matched_all / max(1, tot_picks_all) * 100.0, 1),
            "unbeaten_rate_pct": round((tot_matched_all + tot_partial_all) / max(1, tot_picks_all) * 100.0, 1),
            "avg_close_pct": round(w_close, 2),
            "avg_high_pct": round(w_high, 2),
            "next_zt_count": tot_zt_all,
        }

    tpl = Template(INDEX_TEMPLATE)
    index_html = tpl.render(
        latest=records[0] if records else None,
        records=records,
        verify_ledger=verify_ledger,
        updated_at=now_cst().strftime("%Y-%m-%d %H:%M:%S CST"),
    )
    index_path = site / "index.html"
    index_path.write_text(index_html, encoding="utf-8")
    return index_path
