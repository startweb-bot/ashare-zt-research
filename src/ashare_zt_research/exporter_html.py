"""Self-contained interactive HTML daily research report generator (zero external CDN deps)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jinja2 import Template

from .analyzer import format_yuan
from .models import DailyResearchReport

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>A股涨停深度复盘报告 — {{ trade_date }}</title>
<style>
  :root {
    --bg: #f4f6fa;
    --surface: #ffffff;
    --surface-2: #f8fafc;
    --border: #e2e8f0;
    --text: #0f172a;
    --text-muted: #64748b;
    --up: #dc2626;
    --up-soft: #fee2e2;
    --down: #16a34a;
    --down-soft: #dcfce7;
    --amber: #d97706;
    --amber-soft: #fef3c7;
    --blue: #2563eb;
    --blue-soft: #dbeafe;
    --purple: #7c3aed;
    --purple-soft: #ede9fe;
    --shadow: 0 1px 3px rgba(15, 23, 42, 0.06), 0 4px 14px rgba(15, 23, 42, 0.04);
  }
  [data-theme="dark"] {
    --bg: #0b1120;
    --surface: #111827;
    --surface-2: #1e293b;
    --border: #273449;
    --text: #f1f5f9;
    --text-muted: #94a3b8;
    --up: #f87171;
    --up-soft: rgba(239, 68, 68, 0.18);
    --down: #4ade80;
    --down-soft: rgba(34, 197, 94, 0.16);
    --amber: #fbbf24;
    --amber-soft: rgba(245, 158, 11, 0.18);
    --blue: #60a5fa;
    --blue-soft: rgba(59, 130, 246, 0.18);
    --purple: #a78bfa;
    --purple-soft: rgba(139, 92, 246, 0.2);
    --shadow: 0 2px 12px rgba(0, 0, 0, 0.35);
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Helvetica Neue", "Microsoft YaHei", sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.5;
    font-size: 13.5px;
  }
  .container { max-width: 1440px; margin: 0 auto; padding: 18px 22px 48px; }

  /* Header */
  .topbar {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 12px; margin-bottom: 18px; padding-bottom: 14px; border-bottom: 1px solid var(--border);
  }
  .title-wrap h1 { margin: 0; font-size: 21px; font-weight: 700; letter-spacing: -0.01em; }
  .title-wrap .sub { color: var(--text-muted); font-size: 12.5px; margin-top: 2px; }
  .topbar-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .tab-bar {
    display: inline-flex; flex-wrap: wrap; background: var(--surface); border: 1px solid var(--border);
    border-radius: 10px; padding: 3px; gap: 3px;
  }
  .tab-btn {
    border: none; background: transparent; color: var(--text-muted); padding: 5px 9.5px;
    border-radius: 7px; cursor: pointer; font-size: 12px; font-weight: 500; transition: all .15s;
    white-space: nowrap;
  }
  .tab-btn:hover { color: var(--text); }
  .tab-btn.active { background: var(--blue); color: #fff; }
  .theme-toggle {
    border: 1px solid var(--border); background: var(--surface); color: var(--text);
    padding: 7px 12px; border-radius: 9px; cursor: pointer; font-size: 12.5px;
  }

  /* KPI Grid (8 cards -> clean 4x2 symmetry on desktop, 2x4 on mobile) */
  .kpi-grid {
    display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 12px; margin-bottom: 18px;
  }
  @media (max-width: 960px) { .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
  .kpi-card {
    background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
    padding: 13px 15px; box-shadow: var(--shadow);
  }
  .kpi-label { font-size: 12px; color: var(--text-muted); margin-bottom: 5px; }
  .kpi-val { font-size: 22px; font-weight: 700; font-variant-numeric: tabular-nums; }
  .kpi-sub { font-size: 11.5px; color: var(--text-muted); margin-top: 3px; }
  .c-up { color: var(--up); }
  .c-down { color: var(--down); }
  .c-amber { color: var(--amber); }
  .c-blue { color: var(--blue); }

  /* Panels */
  .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-bottom: 16px; }
  @media (max-width: 960px) { .grid-2 { grid-template-columns: 1fr; } }
  .panel {
    background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
    padding: 16px 18px; box-shadow: var(--shadow); margin-bottom: 16px;
  }
  .panel-title {
    font-size: 15px; font-weight: 700; margin: 0 0 12px; display: flex;
    align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px;
  }
  .panel-title small { font-weight: 400; font-size: 12px; color: var(--text-muted); }

  /* Bar Chart rows */
  .bar-row { display: grid; grid-template-columns: 145px 1fr 64px; align-items: center; gap: 10px; margin-bottom: 8px; }
  .bar-label { font-size: 12.5px; color: var(--text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .bar-track { height: 12px; background: var(--surface-2); border-radius: 99px; overflow: hidden; border: 1px solid var(--border); }
  .bar-fill { height: 100%; border-radius: 99px; transition: width .3s; }
  .bar-num { text-align: right; font-size: 12px; color: var(--text-muted); font-variant-numeric: tabular-nums; }

  /* Ladder */
  .ladder-row {
    display: flex; align-items: flex-start; gap: 12px; padding: 10px 0;
    border-bottom: 1px dashed var(--border);
  }
  .ladder-row:last-child { border-bottom: none; }
  .ladder-badge {
    min-width: 112px; padding: 5px 10px; border-radius: 8px; font-weight: 700;
    font-size: 12.5px; text-align: center; background: var(--up-soft); color: var(--up);
    flex-shrink: 0;
  }
  .ladder-badge.secondary { background: var(--amber-soft); color: var(--amber); }
  .ladder-badge.neutral { background: var(--surface-2); color: var(--text-muted); border: 1px solid var(--border); }
  .chip-list { display: flex; flex-wrap: wrap; gap: 7px; }
  .stock-chip {
    display: inline-flex; align-items: center; flex-wrap: wrap; gap: 5px; padding: 5px 10px;
    border-radius: 8px; border: 1px solid var(--border); background: var(--surface);
    cursor: pointer; font-size: 12.5px; transition: all .15s;
  }
  .stock-chip:hover { border-color: var(--blue); transform: translateY(-1px); background: var(--blue-soft); }
  .stock-chip .nm { font-weight: 700; white-space: nowrap; }
  .stock-chip .meta { font-size: 11px; color: var(--text-muted); white-space: nowrap; }

  /* Two-row structured stock mini-cards (prevents pill/name wrapping & clarifies hierarchy) */
  .stock-list { display: flex; flex-direction: column; gap: 7px; }
  .stock-grid {
    display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
    gap: 8px; flex: 1; min-width: 0;
  }
  .stock-item {
    display: flex; flex-direction: column; gap: 5px;
    padding: 8px 11px; border-radius: 9px;
    border: 1px solid var(--border); background: var(--surface);
    cursor: pointer; transition: border-color .15s, background .15s, transform .12s;
  }
  .stock-item:hover { border-color: var(--blue); background: var(--blue-soft); transform: translateY(-1px); }
  .stock-item.static { cursor: default; }
  .stock-item.static:hover { transform: none; border-color: var(--border); background: var(--surface); }
  .si-row {
    display: flex; align-items: center; justify-content: space-between;
    gap: 8px; min-width: 0;
  }
  .si-left {
    display: flex; align-items: center; gap: 5px; flex-wrap: wrap; min-width: 0;
  }
  .si-name { font-weight: 700; font-size: 13.5px; color: var(--text); white-space: nowrap; }
  .si-metric {
    font-weight: 700; font-size: 13px; white-space: nowrap; flex-shrink: 0;
    font-variant-numeric: tabular-nums;
  }
  .si-sector {
    display: flex; align-items: center; gap: 4px; flex-wrap: wrap; min-width: 0;
  }
  .si-sec-tag {
    display: inline-flex; align-items: center; padding: 1px 6px; border-radius: 5px;
    font-size: 11px; font-weight: 500; white-space: nowrap; flex-shrink: 0; line-height: 1.35;
    background: var(--surface-2); color: var(--text-muted); border: 1px solid var(--border);
  }
  .si-sec-tag.concept {
    background: var(--blue-soft); color: var(--blue); border-color: transparent;
  }
  .si-sub {
    font-size: 11.5px; color: var(--text-muted); white-space: nowrap; flex-shrink: 0;
    font-variant-numeric: tabular-nums;
  }
  @media (max-width: 640px) {
    .si-row { flex-wrap: wrap; }
    .ladder-row { flex-direction: column; }
  }

  /* Theme cards */
  .theme-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(430px, 1fr)); gap: 14px; }
  .theme-grid.grid-2-cards { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  @media (max-width: 1024px) {
    .theme-grid { grid-template-columns: 1fr; }
    .theme-grid.grid-2-cards { grid-template-columns: 1fr; }
  }
  .theme-card {
    background: var(--surface-2); border: 1px solid var(--border); border-radius: 11px; padding: 13px 14px;
    min-width: 0;
  }
  .theme-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; gap: 8px; flex-wrap: wrap; }
  .theme-name { font-weight: 700; font-size: 14px; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .pill {
    display: inline-flex; align-items: center; padding: 2px 7px; border-radius: 99px;
    font-size: 11px; font-weight: 600; white-space: nowrap; flex-shrink: 0; line-height: 1.35;
  }
  .pill-up { background: var(--up-soft); color: var(--up); }
  .pill-blue { background: var(--blue-soft); color: var(--blue); }
  .pill-amber { background: var(--amber-soft); color: var(--amber); }
  .pill-purple { background: var(--purple-soft); color: var(--purple); }
  .pill-gray { background: var(--surface); color: var(--text-muted); border: 1px solid var(--border); }
  .theme-stats { font-size: 11.5px; color: var(--text-muted); margin-bottom: 9px; display: flex; gap: 12px; flex-wrap: wrap; }

  /* Filters & Table */
  .filter-bar { display: flex; flex-wrap: wrap; gap: 9px; margin-bottom: 12px; align-items: center; }
  .filter-bar input, .filter-bar select {
    padding: 7px 11px; border-radius: 8px; border: 1px solid var(--border);
    background: var(--surface-2); color: var(--text); font-size: 13px; outline: none;
  }
  .filter-bar input { min-width: 240px; flex: 1; }
  .filter-bar input:focus, .filter-bar select:focus { border-color: var(--blue); }
  .table-wrap { overflow-x: auto; border: 1px solid var(--border); border-radius: 10px; }
  table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
  th, td { padding: 9px 10px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: middle; }
  th {
    background: var(--surface-2); font-weight: 600; color: var(--text-muted);
    white-space: nowrap; position: sticky; top: 0; user-select: none;
  }
  th.sortable { cursor: pointer; }
  th.sortable:hover { color: var(--text); }
  tbody tr { cursor: pointer; transition: background .12s; }
  tbody tr:hover { background: var(--blue-soft); }
  .num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .center { text-align: center; white-space: nowrap; }
  .proc-cell { max-width: 340px; min-width: 220px; font-size: 12px; color: var(--text-muted); line-height: 1.45; }
  .spark-cell { width: 112px; }

  /* Modal */
  .modal-backdrop {
    position: fixed; inset: 0; background: rgba(15, 23, 42, 0.62); z-index: 999;
    display: none; align-items: center; justify-content: center; padding: 18px;
  }
  .modal-backdrop.open { display: flex; }
  .modal {
    background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
    width: 100%; max-width: 920px; max-height: 92vh; overflow-y: auto;
    padding: 20px 22px; box-shadow: 0 20px 60px rgba(0, 0, 0, 0.35);
  }
  .modal-header {
    display: flex; align-items: flex-start; justify-content: space-between;
    gap: 12px; padding-bottom: 12px; border-bottom: 1px solid var(--border); margin-bottom: 14px;
  }
  .modal-close {
    border: 1px solid var(--border); background: var(--surface-2); color: var(--text);
    width: 32px; height: 32px; border-radius: 8px; cursor: pointer; font-size: 17px;
  }
  .detail-kpis {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(125px, 1fr));
    gap: 9px; margin-bottom: 14px;
  }
  .dk-box {
    background: var(--surface-2); border: 1px solid var(--border); border-radius: 9px; padding: 8px 10px;
  }
  .dk-box .l { font-size: 11px; color: var(--text-muted); }
  .dk-box .v { font-size: 15px; font-weight: 700; margin-top: 2px; font-variant-numeric: tabular-nums; }
  .chart-box {
    background: var(--surface-2); border: 1px solid var(--border); border-radius: 10px;
    padding: 12px; margin-bottom: 14px; position: relative;
  }
  .chart-tooltip {
    position: absolute; pointer-events: none; background: rgba(15, 23, 42, 0.92); color: #fff;
    padding: 6px 9px; border-radius: 7px; font-size: 11.5px; display: none; z-index: 10;
    white-space: nowrap;
  }
  .summary-box {
    background: var(--blue-soft); border-left: 4px solid var(--blue); border-radius: 8px;
    padding: 10px 13px; margin-bottom: 12px; font-size: 13px;
  }
  .concept-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
  .concept-tag {
    padding: 3px 8px; border-radius: 6px; font-size: 11.5px; background: var(--surface-2);
    border: 1px solid var(--border); cursor: pointer;
  }
  .concept-tag:hover { border-color: var(--blue); color: var(--blue); }
  .mkt-chart-wrap {
    margin-top: 10px; padding-top: 10px; border-top: 1px dashed var(--border);
  }
  .mkt-insight-bar {
    display: flex; align-items: center; justify-content: space-between;
    flex-wrap: wrap; gap: 8px; margin-bottom: 8px;
  }
  .mkt-idx-btn {
    border: 1px solid var(--border); background: var(--surface-2); color: var(--text-muted);
    padding: 2px 9px; border-radius: 99px; font-size: 11px; font-weight: 600; cursor: pointer;
    white-space: nowrap; transition: all .15s;
  }
  .mkt-idx-btn.active { background: var(--blue); color: #fff; border-color: var(--blue); }
  .mkt-svg-box {
    position: relative; background: var(--surface-2); border: 1px solid var(--border);
    border-radius: 10px; padding: 8px 10px 4px;
  }
  .mkt-tooltip {
    position: absolute; pointer-events: none; background: rgba(15, 23, 42, 0.94); color: #f8fafc;
    padding: 8px 11px; border-radius: 8px; font-size: 11.5px; line-height: 1.55;
    display: none; z-index: 20; white-space: nowrap; box-shadow: 0 8px 24px rgba(0, 0, 0, 0.25);
  }
  .hidden { display: none !important; }
</style>
</head>
<body>
<div class="container">
  <div class="topbar">
    <div class="title-wrap">
      <h1>A股每日涨停深度复盘报告 <span class="c-up">{{ trade_date }}</span></h1>
      <div class="sub">生成时间：{{ generated_at }} ｜ 点击任意涨停股可查看 1 分钟分时涨停过程与核心概念</div>
    </div>
    <div class="topbar-actions">
      <div class="tab-bar">
        <button class="tab-btn active" data-tab="overview">总览与题材主线</button>
        <button class="tab-btn" data-tab="potential-tab">潜力观察榜 &amp; 资金流向</button>
        <button class="tab-btn" data-tab="ma-scan-tab">🧲 全市场四线/三线合一 ({{ market_ma_count }})</button>
        <button class="tab-btn" data-tab="counter-tab">🛡️ 逆势抗跌·弱转强 ({{ counter_trend_count }})</button>
        <button class="tab-btn" data-tab="policy-tab">国家政策雷达 ({{ sentiment.policy_count }})</button>
        <button class="tab-btn" data-tab="zt-table">涨停明细与过程 ({{ sentiment.zt_count }})</button>
        <button class="tab-btn" data-tab="lhb-table">龙虎榜资金 ({{ sentiment.lhb_count }})</button>
        <button class="tab-btn" data-tab="zbdt-table">炸板/跌停池 ({{ sentiment.zb_count }}/{{ sentiment.dt_count }})</button>
        <button class="tab-btn" data-tab="prev-table">昨日涨停溢价 ({{ sentiment.prev_zt_count }})</button>
      </div>
      <button class="theme-toggle" id="themeBtn">切换深色模式</button>
    </div>
  </div>

  <!-- Market Benchmark Strip + Interactive Intraday Index & Volume-Surge Chart -->
  {% if market_overview.indices %}
  <div class="panel" style="padding:12px 16px;margin-bottom:14px;">
    <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;">
      <div style="display:flex;flex-wrap:wrap;align-items:center;gap:18px;">
        {% for ix in market_overview.indices %}
        <div style="display:flex;align-items:baseline;gap:6px;">
          <span style="font-size:12.5px;color:var(--text-muted);font-weight:600;">{{ ix.name }}</span>
          <strong style="font-size:15px;font-variant-numeric:tabular-nums;" class="{{ 'c-up' if ix.pct_chg >= 0 else 'c-down' }}">{{ "%.2f"|format(ix.close) }}</strong>
          <span style="font-size:12px;font-weight:600;font-variant-numeric:tabular-nums;" class="{{ 'c-up' if ix.pct_chg >= 0 else 'c-down' }}">{{ "%+.2f"|format(ix.pct_chg) }}%</span>
        </div>
        {% endfor %}
      </div>
      <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
        {% if market_overview.total_market_amount > 0 %}
        <div style="font-size:12.5px;color:var(--text-muted);">
          沪深总成交 <strong style="color:var(--text);font-size:14px;">{{ market_amount_str }}</strong>
          <span class="{{ 'c-up' if market_overview.amount_delta >= 0 else 'c-down' }}" style="font-weight:600;margin-left:4px;">({{ market_delta_str }})</span>
        </div>
        {% endif %}
        <button type="button" class="mkt-idx-btn" id="mktChartToggleBtn" style="display:none;">📉 收起趋势与放量图</button>
      </div>
    </div>
    <div id="mktChartWrap" class="mkt-chart-wrap hidden">
      <div class="mkt-insight-bar">
        <div id="mktVolumeInsights" style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;"></div>
        <div id="mktIdxSelector" style="display:flex;align-items:center;gap:5px;flex-wrap:wrap;"></div>
      </div>
      <div class="mkt-svg-box">
        <div id="mktChartLegend" style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;font-size:11px;color:var(--text-muted);margin-bottom:4px;"></div>
        <div id="mktChartSvgWrap" style="position:relative;"></div>
        <div class="mkt-tooltip" id="mktTooltip"></div>
      </div>
    </div>
  </div>
  {% endif %}

  <!-- KPI Strip -->
  <div class="kpi-grid">
    <div class="kpi-card">
      <div class="kpi-label">涨停家数（非ST）</div>
      <div class="kpi-val c-up">{{ sentiment.zt_count }}</div>
      <div class="kpi-sub">连板 {{ sentiment.lianban_count }} 只 ｜ 首板 {{ sentiment.shouban_count }} 只</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">炸板数 / 封板率</div>
      <div class="kpi-val {{ 'c-up' if sentiment.seal_rate_pct >= 65 else ('c-amber' if sentiment.seal_rate_pct >= 50 else 'c-down') }}">{{ sentiment.seal_rate_pct }}%</div>
      <div class="kpi-sub">炸板 {{ sentiment.zb_count }} 只 ｜ 触板总计 {{ sentiment.zt_count + sentiment.zb_count }} 只</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">跌停家数</div>
      <div class="kpi-val {{ 'c-down' if sentiment.dt_count >= 20 else '' }}">{{ sentiment.dt_count }}</div>
      <div class="kpi-sub">涨跌停比 {{ "%.2f"|format(sentiment.zt_count / (sentiment.dt_count if sentiment.dt_count else 1)) }}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">最高连板高度</div>
      <div class="kpi-val c-up">{{ sentiment.max_consecutive_boards }}连板</div>
      <div class="kpi-sub">连板晋级率 {{ sentiment.lianban_promotion_rate_pct }}%</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">昨日涨停今日均涨幅</div>
      <div class="kpi-val {{ 'c-up' if sentiment.prev_zt_avg_pct >= 0 else 'c-down' }}">{{ "%+.2f"|format(sentiment.prev_zt_avg_pct) }}%</div>
      <div class="kpi-sub">红盘率 {{ sentiment.prev_zt_red_rate_pct }}% ｜ 整体晋级率 {{ sentiment.promotion_rate_pct }}%</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">涨停总封单 / 总成交</div>
      <div class="kpi-val c-blue">{{ total_seal_str }}</div>
      <div class="kpi-sub">涨停池成交额合计 {{ total_turnover_str }}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">龙虎榜上榜 / 涨停上榜</div>
      <div class="kpi-val c-amber">{{ sentiment.lhb_count }} / {{ sentiment.zt_on_lhb_count }}</div>
      <div class="kpi-sub">上榜机构净买 {{ lhb_inst_net_str }}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">涨停池主力净流入</div>
      <div class="kpi-val {{ 'c-up' if sentiment.zt_main_net_total >= 0 else 'c-down' }}">{{ zt_main_net_str }}</div>
      <div class="kpi-sub">特大单 {{ zt_super_net_str }} ｜ 净入 {{ sentiment.zt_pos_flow_count }}/{{ sentiment.zt_count }}只</div>
    </div>
  </div>

  <!-- TAB 1: Overview -->
  <section id="tab-overview">
    <div class="grid-2">
      <div class="panel" style="margin-bottom:0">
        <div class="panel-title">首封时间分布 <small>观察资金进攻节奏</small></div>
        <div id="sessionChart"></div>
      </div>
      <div class="panel" style="margin-bottom:0">
        <div class="panel-title">封板形态分布 <small>一字/T字/秒板/分歧/烂板/午后</small></div>
        <div id="patternChart"></div>
      </div>
    </div>

    <div class="panel">
      <div class="panel-title">国家政策与当日涨停共振速览 <small>来源：新闻联播({{ cctv_date or '无' }}) / 中国政府网 / 部委政策库 / 财联社电报</small></div>
      <div class="theme-grid" id="overviewPolicyGrid"></div>
    </div>

    <div class="panel">
      <div class="panel-title">连板梯队与人气高标 <small>点击个股查看 1 分钟分时涨停过程</small></div>
      <div id="ladderBox"></div>
    </div>

    <div class="panel" id="thsCrossPanel">
      <div class="panel-title">🔄 同花顺 × 东财双源交叉验证（免 Key 公共源）<small id="thsCrossMeta">对比同花顺 387 个概念板块资金净流入与官方领涨股，印证涨停主线真伪</small></div>
      <div class="grid-2" style="margin-bottom:0;" id="thsCrossGrid"></div>
    </div>

    <div class="panel">
      <div class="panel-title">核心题材主线归类 <small>按精准概念加权聚类，共 {{ theme_count }} 组（含同花顺板块资金与领涨印证）</small></div>
      <div class="theme-grid" id="themeGrid"></div>
    </div>

    <div class="panel">
      <div class="panel-title">所属行业分布（Top 12）<small>东方财富行业分类</small></div>
      <div id="industryChart"></div>
    </div>
  </section>

  <!-- TAB 1.2: Potential Screening & Capital Flow -->
  <section id="tab-potential-tab" class="hidden">
    <div class="panel" id="anomalyRadarPanel">
      <div class="panel-title">🚦 今日控异动雷达（交易所官方偏离值口径）<small>按沪/深/创/科对应基准指数精确测算：10日+100%、30日+200%、10日同向普通异动4次(主板)/3次(双创)，并测算明日压异动涨幅上限</small></div>
      <div class="theme-grid" id="anomalyRadarGrid"></div>
    </div>
    <div class="panel" id="maAlignRadarPanel">
      <div class="panel-title">🧲 今日四线合一 / 三线合一雷达（均线粘合与突破）<small>四线=MA5/10/20/60，三线=MA5/10/20；同时区分「刚突破（前期粘合+一阳穿线起爆）」与「紧密粘合（离散度≤3%）」</small></div>
      <div class="theme-grid grid-2-cards" id="maAlignRadarGrid"></div>
    </div>
    <div class="panel">
      <div class="panel-title">多因子潜力观察分组 <small>综合主力/特大单资金(30) + 封板质量(25) + 龙虎榜筹码(20) + 题材政策共振(15) + 换手健康度(10)，仅供参考非投资建议</small></div>
      <div class="theme-grid" id="potentialTierGrid"></div>
    </div>
    <div class="panel">
      <div class="panel-title">涨停股主力资金流向与潜力评分排行 <small>数据来源：新浪特大单/大单资金流（含近5日累计），点击任意行看 1 分钟分时与龙虎榜</small></div>
      <div class="filter-bar">
        <input type="text" id="potSearch" placeholder="搜索代码 / 名称 / 题材 / 亮点 / 风险..." />
        <select id="potTierFilter">
          <option value="">全部观察分层</option>
          <option value="连板核心卡位">连板核心卡位</option>
          <option value="低位首板抢筹">低位首板抢筹</option>
          <option value="机构逻辑驱动">机构逻辑驱动</option>
          <option value="高位风向标">高位风向标</option>
          <option value="普通观察">普通观察</option>
          <option value="风险警示">风险警示</option>
        </select>
        <select id="potSortSelect">
          <option value="potential_score">按综合潜力分排序</option>
          <option value="main_net_amount">按当日主力净流入排序</option>
          <option value="main_net_pct">按主力净占比排序</option>
          <option value="super_net_amount">按特大单净流入排序</option>
          <option value="main_net_5d">按近5日主力累计排序</option>
        </select>
        <span id="potFilterCount" style="color:var(--text-muted);font-size:12.5px;"></span>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th class="center">综合分</th>
              <th class="center">分层</th>
              <th class="center">股票</th>
              <th class="center">连板 / 形态</th>
              <th>所属板块 / 题材概念</th>
              <th class="num">主力净流入</th>
              <th class="num">主力占比</th>
              <th class="num">特大单净流入</th>
              <th class="num">近5日主力 (天数)</th>
              <th class="num">封单 / 换手</th>
              <th>核心亮点与风险提示</th>
            </tr>
          </thead>
          <tbody id="potTbody"></tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- TAB 1.3: Full-Market 四线合一 / 三线合一 Scanner -->
  <section id="tab-ma-scan-tab" class="hidden">
    <div class="panel">
      <div class="panel-title">🌐 全市场 A 股四线合一 / 三线合一雷达（不限于涨停股）<small id="maScanMeta">扫描全市场非 ST A 股，按「四线=MA5/10/20/60、三线=MA5/10/20」同时捕获刚放量突破启动与极度粘合潜伏标的</small></div>
      <div class="theme-grid grid-2-cards" id="marketMaSummaryGrid"></div>
    </div>
    <div class="panel">
      <div class="panel-title">全市场四线/三线合一精选明细 <small>点击今日涨停股可直接弹窗看 1 分钟分时；已过滤成交额过低的僵尸票</small></div>
      <div class="filter-bar">
        <input type="text" id="maScanSearch" placeholder="搜索代码 / 名称 / 行业 / 概念 / 形态..." />
        <select id="maScanStageFilter">
          <option value="">全部形态分级</option>
          <option value="all_4">仅四线合一（突破+粘合）</option>
          <option value="all_3">仅三线合一（突破+粘合）</option>
          <option value="四线合一·刚突破">四线合一·刚突破</option>
          <option value="四线合一·紧密粘合">四线合一·紧密粘合</option>
          <option value="三线合一·刚突破">三线合一·刚突破</option>
          <option value="三线合一·紧密粘合">三线合一·紧密粘合</option>
        </select>
        <select id="maScanIndustryFilter">
          <option value="">全部所属行业</option>
        </select>
        <select id="maScanBoardFilter">
          <option value="">全部板块（含双创）</option>
          <option value="main_only">✅ 仅沪深主板（可买卖）</option>
          <option value="no_20cm">排除创业板/科创板</option>
          <option value="restricted_20cm">⚠️ 仅创业板/科创板（无权限）</option>
          <option value="创业板">仅创业板 (300/301)</option>
          <option value="科创板">仅科创板 (688/689)</option>
          <option value="北交所">仅北交所</option>
        </select>
        <select id="maScanTypeFilter">
          <option value="">全部状态（涨停 + 非涨停）</option>
          <option value="vol_surge">🔥 仅放量异动（温和放量及以上）</option>
          <option value="vol_heavy">💥 仅倍量 / 巨量起爆（≥2倍量）</option>
          <option value="non_zt_vol">⚡ 非涨停 + 放量异动（重点潜伏启动）</option>
          <option value="non_zt">仅非涨停（潜伏 / 刚启动）</option>
          <option value="zt_only">仅今日涨停</option>
          <option value="pierce">仅一阳穿四线 / 一阳穿三线</option>
          <option value="hot">仅同花顺热榜 Top100</option>
        </select>
        <select id="maScanSortSelect">
          <option value="quality_score">按形态质量分排序</option>
          <option value="pct_chg">按当日涨幅排序</option>
          <option value="tightest">按当前离散度最紧排序</option>
          <option value="vol_ratio_5d">按 5 日量比排序</option>
          <option value="turnover_amount">按成交额排序</option>
        </select>
        <span id="maScanFilterCount" style="color:var(--text-muted);font-size:12.5px;"></span>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th class="center">质量分</th>
              <th class="center">均线合一形态</th>
              <th class="center">股票</th>
              <th>所属行业 / 核心概念板块</th>
              <th class="num">当日涨幅</th>
              <th class="num">收盘价</th>
              <th class="center">当前离散 / 突破前最紧</th>
              <th class="center">近10日粘合</th>
              <th class="center">放量状态 / 量比</th>
              <th class="num">成交额 / 换手 / 流值</th>
              <th class="center">MA5 / 10 / 20 / 60</th>
              <th>形态测算说明</th>
            </tr>
          </thead>
          <tbody id="maScanTbody"></tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- TAB 1.4: Weak-Sector Counter-Trend Resisters ('该弱不弱即为强') -->
  <section id="tab-counter-tab" class="hidden">
    <div class="panel">
      <div class="panel-title">🛡️ 弱势板块「该弱不弱即为强」逆势抗跌雷达 <small id="ctMeta">当所属行业板块整体大跌走弱时，筛选逆势拉升突围、稳步收红或横盘拒绝跟跌且有资金承接的强势标的</small></div>
      <div id="ctWeakSectorStrip" style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px;"></div>
      <div class="theme-grid" id="ctSummaryGrid"></div>
    </div>
    <div class="panel">
      <div class="panel-title">弱势板块逆势走强 / 横盘抗跌精选明细 <small>已剔除 ST 及日成交不足 5000 万标的；支持一键过滤沪深主板与主力净流入托盘票</small></div>
      <div class="filter-bar">
        <input type="text" id="ctSearch" placeholder="搜索代码 / 名称 / 弱势板块 / 行业 / 概念 / 逻辑说明..." />
        <select id="ctTierFilter">
          <option value="">全部抗跌分层</option>
          <option value="逆势大涨·领涨突围">🔥 逆势大涨·领涨突围 (≥+3%)</option>
          <option value="逆势收红·抗跌走稳">💪 逆势收红·抗跌走稳 (+0.3%~+3%)</option>
          <option value="横盘抗跌·拒绝杀跌">🛡️ 横盘抗跌·拒绝杀跌 (-0.8%~+0.3%)</option>
        </select>
        <select id="ctSectorFilter">
          <option value="">全部弱势板块</option>
        </select>
        <select id="ctBoardFilter">
          <option value="">全部板块（含双创）</option>
          <option value="main_only">✅ 仅沪深主板（可买卖）</option>
          <option value="no_20cm">排除创业板/科创板</option>
          <option value="restricted_20cm">⚠️ 仅创业板/科创板（无权限）</option>
          <option value="创业板">仅创业板 (300/301)</option>
          <option value="科创板">仅科创板 (688/689)</option>
          <option value="北交所">仅北交所</option>
        </select>
        <select id="ctFlowFilter">
          <option value="">全部资金状态</option>
          <option value="main_in">💰 仅主力净流入托盘 (&gt;0)</option>
          <option value="main_big">🔥 主力净流入 ≥ 3000万</option>
          <option value="non_zt">⚡ 仅非涨停（逆势潜伏/横盘）</option>
          <option value="ma_hit">🧲 叠加四线/三线合一</option>
        </select>
        <select id="ctSortSelect">
          <option value="resilience_score">按抗跌强势分排序</option>
          <option value="excess_pct">按相对板块超额涨幅排序</option>
          <option value="main_net_amount">按当日主力净流入排序</option>
          <option value="pct_chg">按个股涨幅排序</option>
          <option value="turnover_amount">按成交额排序</option>
        </select>
        <span id="ctFilterCount" style="color:var(--text-muted);font-size:12.5px;"></span>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th class="center">强势分</th>
              <th class="center">抗跌分层</th>
              <th class="center">股票</th>
              <th class="center">所属弱势板块 (跌幅)</th>
              <th>细分行业 / 核心概念</th>
              <th class="num">个股涨跌 / 超额</th>
              <th class="num">当日主力净额</th>
              <th class="num">近5日主力</th>
              <th class="num">成交 / 换手</th>
              <th>「该弱不弱」强势拆解</th>
            </tr>
          </thead>
          <tbody id="ctTbody"></tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- TAB 1.5: National Policy Radar -->
  <section id="tab-policy-tab" class="hidden">
    <div class="panel" id="policyFundingPanel">
      <div class="panel-title">💰 国家资金投入重点监测（财政拨款 / 特别国债 / 专项债 / 再贷款 / 国有大行与央企参设产业基金）<small id="policyFundingMeta">共捕获 {{ sentiment.policy_funding_count }} 条含国家资金投入政策（其中强资金落地 {{ sentiment.policy_strong_funding_count }} 条）</small></div>
      <div class="theme-grid" id="policyFundingGrid"></div>
    </div>

    <div class="panel" id="nationalTeamPanel">
      <div class="panel-title">🏛️ 国家队专项监测（中央汇金/国新扫货宽基ETF与银行大权重 · 社保/养老金/国家大基金/国资险资）<small id="nationalTeamMeta">日频追踪中央汇金/国新宽基ETF护盘与国有大行/险资/中字头权重阵地，季报追踪五大国家队阵营官方重仓与新进增仓</small></div>

      <div class="grid-2" style="margin-bottom:16px;" id="ntGuardGrid"></div>

      <div style="padding-top:14px;border-top:1px solid var(--border);" id="ntCampsSection">
        <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
          <div style="font-size:13.5px;font-weight:700;">🧭 国家队五大阵营官方持仓与新进增仓追踪（汇金证金国新 / 国家大基金 / 社保 / 养老金 / 国资险资与鸿鹄基金）</div>
          <div id="ntCampsDateBadge" style="font-size:12px;color:var(--text-muted);"></div>
        </div>
        <div id="ntCampTabs" style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px;"></div>
        <div id="ntCampDesc" style="font-size:12px;color:var(--text-muted);margin-bottom:8px;"></div>
        <div class="filter-bar" style="margin-bottom:8px;">
          <input type="text" id="ntCampSearch" placeholder="搜索股票代码 / 名称 / 所属板块 / 国家队主体或组合名..." />
          <select id="ntCampActFilter">
            <option value="">全部变动动作</option>
            <option value="add">仅看新进 / 增仓</option>
            <option value="new">仅看新进建仓</option>
            <option value="cut">仅看减仓</option>
          </select>
          <span id="ntCampCount" style="color:var(--text-muted);font-size:12px;"></span>
        </div>
        <div class="table-wrap" style="max-height:380px;overflow-y:auto;">
          <table style="font-size:12px;">
            <thead>
              <tr>
                <th class="center">#</th>
                <th>股票 / 代码</th>
                <th>所属板块 / 概念</th>
                <th>国家队主体 / 组合</th>
                <th class="num">持仓市值</th>
                <th class="num">占流通比</th>
                <th class="center">变动动作</th>
                <th class="num">持股变动</th>
                <th class="center">报告期日期</th>
              </tr>
            </thead>
            <tbody id="ntCampTbody"></tbody>
          </table>
        </div>
      </div>
    </div>

    <div class="panel" id="bigMoneyRadarPanel">
      <div class="panel-title">🏦 大资金持仓 · 基金/ETF 调仓 · 沪深300权重股变动监测 <small id="bigMoneyMeta">追踪沪市 ETF 每日净申赎、沪深300核心权重股异动与公募/社保/险资/QFII最新重仓调仓（全部标注精确日期与所属板块）</small></div>

      <div style="margin-bottom:16px;" id="bmEtfSection">
        <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
          <div style="font-size:13.5px;font-weight:700;">📊 基金与 ETF 每日资金申赎调仓（官方份额变动 × 当日净值）</div>
          <div id="bmEtfDateBadge" style="font-size:12px;color:var(--text-muted);"></div>
        </div>
        <div id="bmEtfSummaryBar" style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;"></div>
        <div class="grid-2" style="margin-bottom:0;" id="bmEtfGrid"></div>
      </div>

      <div style="margin-bottom:16px;padding-top:14px;border-top:1px solid var(--border);" id="bmHwSection">
        <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
          <div style="font-size:13.5px;font-weight:700;">⚖️ 沪深300 核心权重股每日变动与主力资金调仓（Top 30 权重）</div>
          <div id="bmHwDateBadge" style="font-size:12px;color:var(--text-muted);"></div>
        </div>
        <div class="grid-2" style="margin-bottom:10px;" id="bmHwHighlightGrid"></div>
        <div class="filter-bar" style="margin-bottom:8px;">
          <input type="text" id="bmHwSearch" placeholder="搜索权重股代码 / 名称 / 行业 / 概念 / 变动信号..." />
          <select id="bmHwSort">
            <option value="rank">按沪深300权重排序</option>
            <option value="abs_impact">按指数拉动/拖累影响排序</option>
            <option value="main_net_desc">按主力净流入排序</option>
            <option value="main_net_asc">按主力净流出排序</option>
            <option value="pct_desc">按当日涨幅排序</option>
            <option value="pct_asc">按当日跌幅排序</option>
          </select>
          <span id="bmHwCount" style="color:var(--text-muted);font-size:12px;"></span>
        </div>
        <div class="table-wrap" style="max-height:360px;overflow-y:auto;">
          <table style="font-size:12px;">
            <thead>
              <tr>
                <th class="center">权重#</th>
                <th>股票 / 代码</th>
                <th>所属板块 / 概念</th>
                <th class="num">沪深300权重</th>
                <th class="num">当日涨跌</th>
                <th class="num">指数贡献</th>
                <th class="num">当日主力净额</th>
                <th class="num">近5日主力</th>
                <th class="num">成交额</th>
                <th class="center">变动信号</th>
                <th class="center">数据日期</th>
              </tr>
            </thead>
            <tbody id="bmHwTbody"></tbody>
          </table>
        </div>
      </div>

      <div style="padding-top:14px;border-top:1px solid var(--border);" id="bmInstSection">
        <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
          <div style="font-size:13.5px;font-weight:700;">🏛️ 四大类大资金最新持仓与调仓动向（公募基金 / 社保基金 / 险资 / QFII）</div>
          <div id="bmInstDateBadge" style="font-size:12px;color:var(--text-muted);"></div>
        </div>
        <div class="filter-bar" style="margin-bottom:8px;">
          <div id="bmInstTabs" style="display:flex;gap:6px;flex-wrap:wrap;"></div>
          <select id="bmInstActFilter">
            <option value="">全部持仓动作</option>
            <option value="add">🔥 仅增仓 / 新进调仓</option>
            <option value="cut">📉 仅减仓调仓</option>
          </select>
          <input type="text" id="bmInstSearch" placeholder="搜索代码 / 名称 / 行业 / 概念..." />
          <span id="bmInstCount" style="color:var(--text-muted);font-size:12px;"></span>
        </div>
        <div class="table-wrap" style="max-height:360px;overflow-y:auto;">
          <table style="font-size:12px;">
            <thead>
              <tr>
                <th class="center">#</th>
                <th>股票 / 代码</th>
                <th>所属板块 / 概念</th>
                <th class="center">持仓机构家数</th>
                <th class="num">持股市值(亿)</th>
                <th class="num">占流通股</th>
                <th class="center">本季调仓方向</th>
                <th class="num">变动市值(亿)</th>
                <th class="num">持股变动</th>
                <th class="center">报告期日期</th>
              </tr>
            </thead>
            <tbody id="bmInstTbody"></tbody>
          </table>
        </div>
      </div>
    </div>

    <div class="panel">
      <div class="panel-title">政策 → A股板块共振矩阵 <small>优先置顶含国家资金投入的受益板块，自动交叉印证当日涨停股</small></div>
      <div class="theme-grid" id="policySignalGrid"></div>
    </div>
    <div class="panel">
      <div class="panel-title">国家政策、新闻联播与重磅要闻明细 <small>共 {{ sentiment.policy_count }} 条（S级高层定调 {{ sentiment.policy_s_count }} 条 ｜ 国家资金投入 {{ sentiment.policy_funding_count }} 条）</small></div>
      <div class="filter-bar">
        <input type="text" id="policySearch" placeholder="搜索政策标题 / 摘要 / 资金金额 / 映射板块 / 共振涨停股..." />
        <select id="policyFundingFilter">
          <option value="">全部政策（含普通定调）</option>
          <option value="funding_all">💰 仅国家资金投入政策</option>
          <option value="funding_strong">🔥 仅强资金落地（国债/财政/补贴/大基金/大额投资）</option>
        </select>
        <select id="policyLevelFilter">
          <option value="">全部政策级别</option>
          <option value="S级·高层定调">S级·高层定调</option>
          <option value="A级·部委政策">A级·部委政策</option>
          <option value="B级·产业催化">B级·产业催化</option>
        </select>
        <select id="policySourceFilter">
          <option value="">全部来源</option>
          <option value="新闻联播">新闻联播</option>
          <option value="中国政府网">中国政府网</option>
          <option value="部委政策库">部委政策库</option>
          <option value="国家队/大行公告">国家队/大行公告</option>
          <option value="财联社电报">财联社电报</option>
          <option value="东财要闻">东财要闻</option>
          <option value="同花顺快讯">同花顺快讯</option>
        </select>
        <select id="policySectorFilter"><option value="">全部映射板块</option></select>
        <span id="policyFilterCount" style="color:var(--text-muted);font-size:12.5px;"></span>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th class="center">级别 / 来源</th>
              <th class="center">日期</th>
              <th>政策标题与核心摘要</th>
              <th>映射受益板块</th>
              <th>当日共振涨停股</th>
            </tr>
          </thead>
          <tbody id="policyTbody"></tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- TAB 2: ZT Table -->
  <section id="tab-zt-table" class="hidden">
    <div class="panel">
      <div class="filter-bar">
        <input type="text" id="searchInput" placeholder="搜索代码 / 名称 / 概念 / 行业 / 涨停过程..." />
        <select id="themeFilter"><option value="">全部题材主线</option></select>
        <select id="industryFilter"><option value="">全部行业</option></select>
        <select id="patternFilter"><option value="">全部封板形态</option></select>
        <select id="boardFilter">
          <option value="">全部板数</option>
          <option value="lianban">仅连板 (≥2板)</option>
          <option value="shouban">仅首板 (1板)</option>
        </select>
        <select id="anomalyFilter">
          <option value="">全部控异动状态</option>
          <option value="alert_all">仅控异动警戒区（预警及以上）</option>
          <option value="已触严重异动">已触严重异动</option>
          <option value="强控异动区">强控异动区</option>
          <option value="控异动预警">控异动预警</option>
          <option value="普通异动区">普通异动区</option>
          <option value="安全区间">安全区间</option>
        </select>
        <select id="maAlignFilter">
          <option value="">全部均线合一形态</option>
          <option value="all_hits">仅四线/三线合一命中</option>
          <option value="all_4">仅四线合一（突破+粘合）</option>
          <option value="all_3">仅三线合一（突破+粘合）</option>
          <option value="四线合一·刚突破">四线合一·刚突破</option>
          <option value="四线合一·紧密粘合">四线合一·紧密粘合</option>
          <option value="三线合一·刚突破">三线合一·刚突破</option>
          <option value="三线合一·紧密粘合">三线合一·紧密粘合</option>
        </select>
        <select id="sealTrendFilter">
          <option value="">全部封单变化</option>
          <option value="add">🔥 封单加单 / 回封加码</option>
          <option value="steady">🔒 稳固锁板</option>
          <option value="drop">⚠️ 大幅撤单警惕</option>
        </select>
        <span id="filterCount" style="color:var(--text-muted);font-size:12.5px;"></span>
      </div>
      <div class="table-wrap">
        <table id="ztTable">
          <thead>
            <tr>
              <th class="center">股票</th>
              <th class="center sortable" data-key="consecutive_boards">连板 / 统计 ↕</th>
              <th>主归属题材 / 行业</th>
              <th class="center">封板形态</th>
              <th class="center">1分钟分时</th>
              <th class="num sortable" data-key="open_pct">开盘% ↕</th>
              <th class="num sortable" data-key="intraday_low_pct">盘中最低% ↕</th>
              <th class="center sortable" data-key="first_seal_time">首封 / 末封 ↕</th>
              <th class="center sortable" data-key="break_count">炸板 / 耗时 ↕</th>
              <th class="num sortable" data-key="seal_amount">封单变化检测 ↕</th>
              <th class="num sortable" data-key="main_net_amount">主力 / 5日净流 ↕</th>
              <th class="num sortable" data-key="turnover_amount">成交 / 换手 ↕</th>
              <th class="center sortable" data-key="potential_score">潜力分 ↕</th>
              <th>涨停过程文字复盘</th>
            </tr>
          </thead>
          <tbody id="ztTbody"></tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- TAB 2.5: LHB Table -->
  <section id="tab-lhb-table" class="hidden">
    <div class="panel" id="hotMoneyRadarPanel">
      <div class="panel-title">
        <span>🐉 今日现身知名游资动向与操盘风格速览 <small id="hotMoneyMeta">自动识别一线顶级格局游资、连板龙头游资、一日游席位与高频量化通道</small></span>
        <button type="button" class="mkt-idx-btn" id="hotMoneyCatalogToggleBtn">📖 展开 A 股知名游资风格全图谱</button>
      </div>
      <div class="theme-grid" id="hotMoneyRadarGrid"></div>
      <div id="hotMoneyCatalogWrap" class="hidden" style="margin-top:14px;padding-top:14px;border-top:1px dashed var(--border);">
        <div style="font-size:13.5px;font-weight:700;margin-bottom:8px;">📖 A 股知名游资与量化席位风格速查手册（按五大操盘流派归类）</div>
        <div class="theme-grid" id="hotMoneyCatalogGrid"></div>
      </div>
    </div>
    <div class="panel">
      <div class="panel-title">当日龙虎榜资金拆解（点击行查看买卖前五席位与游资风格）<small>共 {{ sentiment.lhb_count }} 只上榜，其中今日涨停 {{ sentiment.zt_on_lhb_count }} 只</small></div>
      <div class="filter-bar">
        <input type="text" id="lhbSearch" placeholder="搜索代码 / 名称 / 板块行业 / 游资名(如章盟主、开源西大街) / 风格 / 上榜原因..." />
        <select id="lhbFilter">
          <option value="all">全部上榜股</option>
          <option value="zt">仅今日涨停上榜</option>
          <option value="inst_buy">机构净买 (&gt;0)</option>
          <option value="top_hot">👑 顶级格局游资现身</option>
          <option value="relay_hot">⚡ 龙头接力游资现身</option>
          <option value="oneday_hot">🔪 一日游席位警惕</option>
          <option value="hot">全部知名游资 / 量化现身</option>
          <option value="lasa">拉萨散户接盘警惕 (≥30%)</option>
        </select>
        <span id="lhbFilterCount" style="color:var(--text-muted);font-size:12.5px;"></span>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>代码 / 名称</th>
              <th>所属板块 / 概念</th>
              <th class="center">今日状态</th>
              <th class="num">涨幅</th>
              <th class="num">龙虎榜净买</th>
              <th class="num">机构净买</th>
              <th class="num">北向净买</th>
              <th class="center">拉萨占买五</th>
              <th class="center">筹码定性</th>
              <th>知名席位与摘要</th>
              <th>上榜原因</th>
            </tr>
          </thead>
          <tbody id="lhbTbody"></tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- TAB 3: Combined ZB & DT Table -->
  <section id="tab-zbdt-table" class="hidden">
    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:12px;">
      <button type="button" class="mkt-idx-btn active" data-zbdt="all" style="padding:5px 12px;font-size:12px;">全部展示（炸板 {{ sentiment.zb_count }} + 跌停 {{ sentiment.dt_count }}）</button>
      <button type="button" class="mkt-idx-btn" data-zbdt="zb" style="padding:5px 12px;font-size:12px;">仅看炸板池 ({{ sentiment.zb_count }})</button>
      <button type="button" class="mkt-idx-btn" data-zbdt="dt" style="padding:5px 12px;font-size:12px;">仅看跌停池 ({{ sentiment.dt_count }})</button>
    </div>
    <div class="panel" id="zbSubPanel">
      <div class="panel-title">当日炸板股池（最初封单 · 减少趋势 · 多久炸板）<small>共 {{ sentiment.zb_count }} 只 ｜ 封板率 {{ sentiment.seal_rate_pct }}%</small></div>
      <div id="zbDecaySummary" style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px;"></div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>代码 / 名称</th>
              <th>行业</th>
              <th class="num">最初封单 (手数)</th>
              <th>封单减少趋势</th>
              <th class="center">多久炸板 (首封 / 累计)</th>
              <th class="num">收盘涨幅</th>
              <th class="center">炸板次数</th>
              <th class="num">振幅</th>
              <th class="num">成交 / 换手</th>
            </tr>
          </thead>
          <tbody id="zbTbody"></tbody>
        </table>
      </div>
    </div>
    <div class="panel" id="dtSubPanel">
      <div class="panel-title">当日跌停股池 <small>共 {{ sentiment.dt_count }} 只</small></div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>代码 / 名称</th><th>行业</th><th class="num">跌幅</th><th class="num">最新价</th>
              <th class="center">连跌停</th><th class="center">开板次数</th><th class="center">末封时间</th>
              <th class="num">封单资金</th><th class="num">成交额</th><th class="num">换手率</th>
            </tr>
          </thead>
          <tbody id="dtTbody"></tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- TAB 5: Previous ZT Table -->
  <section id="tab-prev-table" class="hidden">
    <div class="panel">
      <div class="panel-title">昨日涨停股今日表现（短线接力溢价观察）<small>均涨幅 {{ "%+.2f"|format(sentiment.prev_zt_avg_pct) }}%，红盘率 {{ sentiment.prev_zt_red_rate_pct }}%</small></div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>代码 / 名称</th><th>行业</th><th class="center">昨日连板</th><th class="center">昨日首封</th>
              <th class="num">今日涨幅</th><th class="center">今日晋级</th><th class="num">成交额</th>
              <th class="num">换手率</th><th class="center">涨停统计</th>
            </tr>
          </thead>
          <tbody id="prevTbody"></tbody>
        </table>
      </div>
    </div>
  </section>
</div>

<!-- Stock Detail Modal -->
<div class="modal-backdrop" id="detailModal">
  <div class="modal">
    <div class="modal-header">
      <div>
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <h2 id="mTitle" style="margin:0;font-size:19px;"></h2>
          <span id="mBadges"></span>
        </div>
        <div id="mSub" style="font-size:12.5px;color:var(--text-muted);margin-top:3px;"></div>
      </div>
      <button class="modal-close" id="modalCloseBtn">×</button>
    </div>
    <div class="summary-box" id="mSummary"></div>
    <div class="detail-kpis" id="mKpis"></div>
    <div class="chart-box">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;font-size:12px;color:var(--text-muted);">
        <span id="mChartTitle">当日 1 分钟分时涨停轨迹</span>
        <span>红线：分时价 ｜ 橙线：均价 ｜ 红虚线：涨停价 ｜ 灰虚线：昨收</span>
      </div>
      <div id="mChartSvgWrap" style="position:relative;"></div>
      <div class="chart-tooltip" id="chartTooltip"></div>
    </div>
    <div id="mLhbSection" class="hidden" style="margin-bottom:14px;">
      <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:6px;flex-wrap:wrap;gap:6px;">
        <div style="font-size:13px;font-weight:700;">龙虎榜买卖前五席位拆解</div>
        <div id="mLhbMeta" style="font-size:12px;color:var(--text-muted);"></div>
      </div>
      <div id="mLhbSummary" class="summary-box" style="background:var(--amber-soft);border-left-color:var(--amber);margin-bottom:8px;"></div>
      <div class="grid-2" style="margin-bottom:0;">
        <div class="table-wrap"><table style="font-size:11.5px;"><thead><tr><th>买方前五营业部</th><th class="num">买入</th><th class="num">净额</th></tr></thead><tbody id="mLhbBuyBody"></tbody></table></div>
        <div class="table-wrap"><table style="font-size:11.5px;"><thead><tr><th>卖方前五营业部</th><th class="num">卖出</th><th class="num">净额</th></tr></thead><tbody id="mLhbSellBody"></tbody></table></div>
      </div>
    </div>
    <div id="mShareholderSection" class="hidden" style="margin-bottom:14px;">
      <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:6px;flex-wrap:wrap;gap:6px;">
        <div style="font-size:13px;font-weight:700;">股东持股比例、筹码集中度与限售解禁排雷</div>
        <div id="mShMeta" style="font-size:12px;color:var(--text-muted);"></div>
      </div>
      <div id="mUnlockBanner" class="summary-box hidden" style="background:var(--up-soft);border-left-color:var(--up);color:var(--up);margin-bottom:8px;"></div>
      <div class="detail-kpis" id="mShKpis" style="margin-bottom:8px;"></div>
      <div class="table-wrap"><table style="font-size:11.5px;"><thead><tr><th class="center">#</th><th>前十大流通股东名称</th><th class="center">股东性质</th><th class="num">占流通股%</th><th class="center">持股变动</th></tr></thead><tbody id="mTopHoldersBody"></tbody></table></div>
    </div>
    <div id="mTechFinSection" class="hidden" style="margin-bottom:14px;">
      <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:6px;flex-wrap:wrap;gap:6px;">
        <div style="font-size:13px;font-weight:700;">控异动精准测算 · 趋势突破 · 两融杠杆 · 财务公告</div>
        <div id="mTfMeta" style="font-size:12px;color:var(--text-muted);"></div>
      </div>
      <div id="mAnnAlertBanner" class="summary-box hidden" style="background:var(--up-soft);border-left-color:var(--up);color:var(--up);margin-bottom:8px;"></div>
      <div id="mAnomalyBox" class="summary-box hidden" style="margin-bottom:8px;"></div>
      <div id="mMaAlignBox" class="summary-box hidden" style="margin-bottom:8px;"></div>
      <div class="detail-kpis" id="mTfKpis" style="margin-bottom:8px;"></div>
      <div id="mAnnList" style="font-size:12px;color:var(--text-muted);line-height:1.6;"></div>
    </div>
    <div style="margin-bottom:10px;">
      <div style="font-size:12px;color:var(--text-muted);font-weight:600;">精准概念标签（点击可在明细表中按该概念筛选）</div>
      <div class="concept-tags" id="mConcepts"></div>
    </div>
    <div>
      <div style="font-size:12px;color:var(--text-muted);font-weight:600;">主营业务简介</div>
      <div id="mBiz" style="font-size:12.5px;margin-top:4px;color:var(--text);"></div>
    </div>
  </div>
</div>

<script>
const REPORT_DATA = {{ payload_json }};

const fmtYuan = (v) => {
  if (Math.abs(v) >= 1e8) return (v / 1e8).toFixed(2) + "亿";
  if (Math.abs(v) >= 1e4) return Math.round(v / 1e4) + "万";
  return Math.round(v) + "元";
};
const fmtPct = (v) => (v >= 0 ? "+" : "") + Number(v).toFixed(2) + "%";
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
const sectorMicroTag = (ind, theme) => {
  const i = (ind || "").trim();
  const t = (theme || "").trim();
  let html = "";
  if (i && i !== "其他") html += `<span class="si-sec-tag">${esc(i)}</span>`;
  if (t && t !== i && t !== "独立/公告题材" && t !== "其他/独立题材") {
    html += `<span class="si-sec-tag concept">${esc(t)}</span>`;
  }
  return html;
};
const renderStockItem = ({ name, badgesHtml = "", metricHtml = "", sectorHtml = "", subText = "", clickAttr = "", title = "", isStatic = false }) => `
  <div class="stock-item${isStatic ? ' static' : ''}" ${clickAttr}${title ? ` title="${esc(title)}"` : ''}>
    <div class="si-row">
      <div class="si-left"><span class="si-name">${esc(name)}</span>${badgesHtml}</div>
      ${metricHtml ? `<div class="si-metric">${metricHtml}</div>` : ''}
    </div>
    ${(sectorHtml || subText) ? `<div class="si-row">
      <div class="si-sector">${sectorHtml}</div>
      ${subText ? `<div class="si-sub">${esc(subText)}</div>` : ''}
    </div>` : ''}
  </div>
`;
const sectorShortText = (s) => {
  if (!s) return "";
  const i = (s.industry || "").trim();
  const t = (s.primary_theme || "").trim();
  if (t && t !== "独立/公告题材" && t !== "其他/独立题材" && i && i !== t && i !== "其他") return `${i}·${t}`;
  return (i && i !== "其他") ? i : (t || "");
};

// Stock lookup map
const stockByCode = {};
REPORT_DATA.zt_stocks.forEach(s => { stockByCode[s.code] = s; });
const lhbByCode = {};
(REPORT_DATA.lhb_stocks || []).forEach(x => { lhbByCode[x.code] = x; });

// Theme Toggle
const themeBtn = document.getElementById("themeBtn");
themeBtn.addEventListener("click", () => {
  const isDark = document.documentElement.getAttribute("data-theme") === "dark";
  document.documentElement.setAttribute("data-theme", isDark ? "light" : "dark");
  themeBtn.textContent = isDark ? "切换深色模式" : "切换浅色模式";
});

// Tab switching
document.querySelectorAll(".tab-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    const target = btn.dataset.tab;
    ["overview", "potential-tab", "ma-scan-tab", "counter-tab", "policy-tab", "zt-table", "lhb-table", "zbdt-table", "prev-table"].forEach(id => {
      document.getElementById("tab-" + id).classList.toggle("hidden", id !== target);
    });
  });
});

// Sub-toggle inside combined 炸板/跌停池 tab
document.querySelectorAll("[data-zbdt]").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("[data-zbdt]").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    const mode = btn.dataset.zbdt;
    document.getElementById("zbSubPanel").classList.toggle("hidden", mode === "dt");
    document.getElementById("dtSubPanel").classList.toggle("hidden", mode === "zb");
  });
});

// Interactive Top Market Index Trend + Real-Time Volume Surge Chart
let mktFocusSym = "all";
const MKT_INDEX_META = [
  { sym: "sh000001", name: "上证指数", color: "#dc2626" },
  { sym: "sz399001", name: "深证成指", color: "#2563eb" },
  { sym: "sz399006", name: "创业板指", color: "#d97706" },
  { sym: "sh000688", name: "科创50", color: "#7c3aed" },
];

function initMarketIntradayChart() {
  const tr = (REPORT_DATA.market_overview || {}).intraday_trend || {};
  const wrap = document.getElementById("mktChartWrap");
  const toggleBtn = document.getElementById("mktChartToggleBtn");
  if (!wrap || !tr.enabled || !(tr.bars || []).length) return;

  wrap.classList.remove("hidden");
  if (toggleBtn) {
    toggleBtn.style.display = "inline-flex";
    toggleBtn.addEventListener("click", () => {
      const hidden = wrap.classList.toggle("hidden");
      toggleBtn.textContent = hidden ? "📈 展开趋势与放量图" : "📉 收起趋势与放量图";
    });
  }

  // Render Volume Surge Insights & 4-Session Breakdown
  const va = tr.volume_analysis || {};
  const insEl = document.getElementById("mktVolumeInsights");
  if (insEl) {
    const sessPills = (va.sessions || []).map(ss => {
      const sign = ss.delta_yi >= 0 ? "+" : "";
      const cls = ss.delta_yi >= 20 ? "pill-up" : (ss.delta_yi <= -20 ? "pill-gray" : "pill-gray");
      const sty = ss.delta_yi <= -20 ? "color:var(--down);" : "";
      return `<span class="pill ${cls}" style="font-size:10.5px;${sty}" title="${esc(ss.label)}：今日${ss.now_yi}亿 vs 昨日${ss.prev_yi}亿">${esc(ss.label)} ${sign}${Number(ss.delta_yi).toFixed(0)}亿 (${sign}${Number(ss.delta_pct).toFixed(0)}%)</span>`;
    }).join("");
    const turnPill = va.cum_turn_note
      ? `<span class="pill ${va.cum_turn_note.includes('放量') || va.cum_turn_note.includes('转放') ? 'pill-up' : 'pill-amber'}">🔥 ${esc(va.cum_turn_note)}</span>`
      : "";
    const winPill = va.strongest_15m_window && va.strongest_15m_delta_yi > 0
      ? `<span class="pill pill-amber">⚡ 最强放量段 ${esc(va.strongest_15m_window)} (+${Number(va.strongest_15m_delta_yi).toFixed(0)}亿 / +${Number(va.strongest_15m_delta_pct).toFixed(0)}%)</span>`
      : "";
    insEl.innerHTML = `${turnPill}${winPill}${sessPills}`;
  }

  // Render Index Focus Selector Buttons
  const selEl = document.getElementById("mktIdxSelector");
  if (selEl) {
    const btns = [{ sym: "all", name: "四指叠加" }, ...MKT_INDEX_META];
    const renderBtns = () => {
      selEl.innerHTML = btns.map(b =>
        `<button type="button" class="mkt-idx-btn ${mktFocusSym === b.sym ? 'active' : ''}" data-sym="${b.sym}">${esc(b.name)}</button>`
      ).join("");
      selEl.querySelectorAll("button").forEach(btn => {
        btn.addEventListener("click", () => {
          mktFocusSym = btn.dataset.sym;
          renderBtns();
          renderMarketIntradaySvg();
        });
      });
    };
    renderBtns();
  }

  renderMarketIntradaySvg();
}

function renderMarketIntradaySvg() {
  const tr = (REPORT_DATA.market_overview || {}).intraday_trend || {};
  const bars = tr.bars || [];
  const times = tr.times || [];
  const series = tr.series || {};
  const va = tr.volume_analysis || {};
  const svgWrap = document.getElementById("mktChartSvgWrap");
  const tooltip = document.getElementById("mktTooltip");
  const legendEl = document.getElementById("mktChartLegend");
  if (!svgWrap || !bars.length) return;

  const activeMeta = mktFocusSym === "all"
    ? MKT_INDEX_META
    : MKT_INDEX_META.filter(m => m.sym === mktFocusSym);

  if (legendEl) {
    const lineLegend = activeMeta.map(m => {
      const pts = series[m.sym] || [];
      const lastPct = pts.length ? pts[pts.length - 1].pct : 0;
      return `<span style="display:inline-flex;align-items:center;gap:4px;"><span style="display:inline-block;width:12px;height:2.5px;background:${m.color};border-radius:2px;"></span><strong style="color:var(--text);">${esc(m.name)}</strong><span class="${lastPct >= 0 ? 'c-up' : 'c-down'}">${fmtPct(lastPct)}</span></span>`;
    }).join("");
    legendEl.innerHTML = `
      <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;">${lineLegend}</div>
      <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
        <span>柱状图：沪深两市 5 分钟实时成交额(亿)</span>
        <span style="display:inline-flex;align-items:center;gap:4px;"><span style="display:inline-block;width:14px;border-top:1.8px dashed #64748b;"></span>昨日(${esc(tr.prev_date || '-')})同段成交</span>
        <span>🔴红点 = 较昨放量≥15%</span>
      </div>
    `;
  }

  const W = 1160, H = 276;
  const pL = 52, pR = 54, pT = 14;
  const topH = 132;     // Upper pane: 14 .. 146
  const gapH = 18;      // Gap: 146 .. 164
  const botTop = pT + topH + gapH; // 164
  const botH = 88;      // Lower pane: 164 .. 252
  const plotW = W - pL - pR;
  const n = bars.length;

  const allPcts = [0];
  activeMeta.forEach(m => (series[m.sym] || []).forEach(pt => allPcts.push(pt.pct)));
  let minP = Math.min(...allPcts);
  let maxP = Math.max(...allPcts);
  const padP = Math.max(0.25, (maxP - minP) * 0.12);
  minP -= padP; maxP += padP;
  const spanP = Math.max(0.5, maxP - minP);

  // Cap volume Y-axis against the 09:35 opening auction spike so intraday 09:40~15:00 bars stay tall & legible
  const nonOpenVols = bars.slice(1).flatMap(b => [b.amt_yi || 0, b.prev_amt_yi || 0]);
  const rawMaxVol = Math.max(10, ...bars.map(b => Math.max(b.amt_yi || 0, b.prev_amt_yi || 0)));
  const intradayMaxVol = Math.max(10, ...nonOpenVols);
  const volCapped = rawMaxVol > intradayMaxVol * 1.45;
  const maxVol = (volCapped ? intradayMaxVol * 1.22 : rawMaxVol * 1.12);

  const xAt = (i) => pL + ((i + 0.5) / n) * plotW;
  const yPct = (p) => pT + topH - ((p - minP) / spanP) * topH;
  const yVol = (v) => botTop + botH - (Math.min(Math.max(0, v), maxVol) / maxVol) * botH;

  // Grid lines for upper pane
  const yZero = yPct(0);
  const midHigh = (maxP + 0) / 2;
  const midLow = (minP + 0) / 2;
  const pctTicks = [maxP, 0, minP];
  if (Math.abs(maxP) > 0.8) pctTicks.push(midHigh);
  if (Math.abs(minP) > 0.8) pctTicks.push(midLow);
  const pctGridSvg = pctTicks.map(v => {
    const y = yPct(v);
    const isZero = Math.abs(v) < 1e-6;
    return `
      <line x1="${pL}" y1="${y.toFixed(1)}" x2="${W - pR}" y2="${y.toFixed(1)}"
        stroke="${isZero ? '#94a3b8' : 'var(--border)'}" stroke-width="${isZero ? '1.1' : '0.8'}"
        stroke-dasharray="${isZero ? '4,3' : '2,3'}"/>
      <text x="${pL - 6}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" font-size="10"
        fill="${v > 0.01 ? 'var(--up)' : (v < -0.01 ? 'var(--down)' : 'var(--text-muted)')}">${v >= 0 ? '+' : ''}${v.toFixed(1)}%</text>
    `;
  }).join("");

  // Midday separator (between 11:30 and 13:05)
  const midIdx = times.findIndex(t => t >= "13:00");
  const midLineSvg = midIdx > 0 ? (() => {
    const mx = (xAt(midIdx - 1) + xAt(midIdx)) / 2;
    return `<line x1="${mx.toFixed(1)}" y1="${pT}" x2="${mx.toFixed(1)}" y2="${botTop + botH}" stroke="var(--border)" stroke-dasharray="3,3" stroke-width="1"/>
      <text x="${mx.toFixed(1)}" y="${(botTop - 5).toFixed(1)}" text-anchor="middle" font-size="9.5" fill="var(--text-muted)">午休分界</text>`;
  })() : "";

  // Volume inflection vertical marker
  const turnIdx = va.cum_turn_time ? times.indexOf(va.cum_turn_time) : -1;
  const turnMarkerSvg = turnIdx >= 0 ? (() => {
    const tx = xAt(turnIdx);
    const anchor = turnIdx > n * 0.78 ? "end" : (turnIdx < n * 0.15 ? "start" : "middle");
    const txLbl = anchor === "start" ? tx + 4 : (anchor === "end" ? tx - 4 : tx);
    return `
      <line x1="${tx.toFixed(1)}" y1="${pT}" x2="${tx.toFixed(1)}" y2="${botTop + botH}"
        stroke="#ef4444" stroke-width="1.2" stroke-dasharray="4,2" opacity="0.75"/>
      <text x="${txLbl.toFixed(1)}" y="${(pT + 10).toFixed(1)}" text-anchor="${anchor}" font-size="10" font-weight="700" fill="#dc2626">🔥放量拐点 ${esc(va.cum_turn_time)}</text>
    `;
  })() : "";

  // Index polylines + collision-free right-edge % labels
  const endLabels = [];
  const linesSvg = activeMeta.map(m => {
    const pts = series[m.sym] || [];
    if (!pts.length) return "";
    const poly = pts.map((pt, i) => `${xAt(i).toFixed(1)},${yPct(pt.pct).toFixed(1)}`).join(" ");
    const strokeW = (mktFocusSym !== "all" || m.sym === "sh000001") ? 2.1 : 1.5;
    const last = pts[pts.length - 1];
    const ly = yPct(last.pct);
    endLabels.push({ y: ly, pct: last.pct, color: m.color });
    return `
      <polyline fill="none" stroke="${m.color}" stroke-width="${strokeW}" points="${poly}" stroke-linejoin="round"/>
      <circle cx="${xAt(pts.length - 1).toFixed(1)}" cy="${ly.toFixed(1)}" r="2.8" fill="${m.color}"/>
    `;
  }).join("");
  endLabels.sort((a, b) => a.y - b.y);
  for (let i = 1; i < endLabels.length; i++) {
    if (endLabels[i].y - endLabels[i - 1].y < 12) {
      endLabels[i].y = endLabels[i - 1].y + 12;
    }
  }
  const endLabelsSvg = endLabels.map(lb =>
    `<text x="${W - pR + 5}" y="${(lb.y + 3.5).toFixed(1)}" font-size="10" font-weight="700" fill="${lb.color}">${fmtPct(lb.pct)}</text>`
  ).join("");

  // Lower pane: 5-min SH+SZ turnover bars + yesterday dashed line
  const barW = Math.max(4, (plotW / n) * 0.66);
  const volGridSvg = [maxVol * 0.85, maxVol * 0.42, 0].map(v => {
    const y = yVol(v);
    return `
      <line x1="${pL}" y1="${y.toFixed(1)}" x2="${W - pR}" y2="${y.toFixed(1)}" stroke="var(--border)" stroke-width="0.7" stroke-dasharray="2,3"/>
      <text x="${pL - 6}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" font-size="9.5" fill="var(--text-muted)">${Math.round(v)}亿</text>
    `;
  }).join("");

  const barsSvg = bars.map((b, i) => {
    const cx = xAt(i);
    const bx = cx - barW / 2;
    const by = yVol(b.amt_yi);
    const bh = Math.max(1, botTop + botH - by);
    const fill = b.sh_up ? "rgba(220, 38, 38, 0.72)" : "rgba(22, 163, 74, 0.60)";
    const isCapped = b.amt_yi > maxVol;
    const capTxt = isCapped
      ? `<text x="${(cx + barW / 2 + 3).toFixed(1)}" y="${(botTop + 9).toFixed(1)}" font-size="9" font-weight="700" fill="var(--up)">↑${Math.round(b.amt_yi)}亿</text>`
      : "";
    const surgeDot = b.is_surge && !isCapped
      ? `<circle cx="${cx.toFixed(1)}" cy="${Math.max(botTop + 3, by - 4).toFixed(1)}" r="2.7" fill="#dc2626" stroke="#fff" stroke-width="0.8"/>`
      : "";
    return `<rect x="${bx.toFixed(1)}" y="${by.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" rx="1.5" fill="${fill}"/>${capTxt}${surgeDot}`;
  }).join("");

  const prevPts = bars
    .map((b, i) => b.prev_amt_yi > 0 ? `${xAt(i).toFixed(1)},${yVol(b.prev_amt_yi).toFixed(1)}` : null)
    .filter(Boolean)
    .join(" ");
  const prevLineSvg = prevPts
    ? `<polyline fill="none" stroke="#64748b" stroke-width="1.5" stroke-dasharray="4,3" points="${prevPts}" opacity="0.85"/>`
    : "";

  // X-axis time ticks
  const labelTimes = new Set(["09:35", "10:00", "10:30", "11:00", "11:30", "13:30", "14:00", "14:30", "15:00"]);
  const xTicksSvg = times.map((t, i) => {
    if (!labelTimes.has(t)) return "";
    return `<text x="${xAt(i).toFixed(1)}" y="${H - 6}" text-anchor="middle" font-size="10" fill="var(--text-muted)">${esc(t)}</text>`;
  }).join("");

  svgWrap.innerHTML = `
    <svg id="mktTrendSvg" viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;cursor:crosshair;">
      ${pctGridSvg}
      ${volGridSvg}
      ${midLineSvg}
      ${turnMarkerSvg}
      ${linesSvg}
      ${endLabelsSvg}
      ${barsSvg}
      ${prevLineSvg}
      ${xTicksSvg}
      <line id="mktCrossX" x1="0" y1="${pT}" x2="0" y2="${botTop + botH}" stroke="var(--blue)" stroke-width="1.1" stroke-dasharray="3,2" style="display:none;"/>
    </svg>
  `;

  const svg = document.getElementById("mktTrendSvg");
  const crossX = document.getElementById("mktCrossX");
  svg.addEventListener("mousemove", (evt) => {
    const rect = svg.getBoundingClientRect();
    const relX = ((evt.clientX - rect.left) / rect.width) * W;
    if (relX < pL || relX > W - pR) {
      tooltip.style.display = "none";
      crossX.style.display = "none";
      return;
    }
    const idx = Math.min(n - 1, Math.max(0, Math.floor(((relX - pL) / plotW) * n)));
    const b = bars[idx];
    const cx = xAt(idx);
    crossX.setAttribute("x1", cx.toFixed(1));
    crossX.setAttribute("x2", cx.toFixed(1));
    crossX.style.display = "block";

    const idxBits = MKT_INDEX_META.map(m => {
      const pt = (series[m.sym] || [])[idx];
      if (!pt) return "";
      const clr = pt.pct >= 0 ? "#f87171" : "#4ade80";
      return `<span style="margin-right:8px;">${esc(m.name.slice(0, 2))} <strong style="color:${clr};">${fmtPct(pt.pct)}</strong></span>`;
    }).join("");
    const dSign = b.delta_yi >= 0 ? "+" : "";
    const cdSign = b.cum_delta_yi >= 0 ? "+" : "";
    const surgeBadge = b.is_surge ? ` <span style="color:#fbbf24;font-weight:700;">🔥放量(${b.surge_ratio.toFixed(2)}x)</span>` : "";
    tooltip.innerHTML = `
      <div style="font-weight:700;margin-bottom:2px;">🕒 ${esc(tr.trade_date)} ${esc(b.time)}${surgeBadge}</div>
      <div>${idxBits}</div>
      <div>5分钟两市成交：<strong>${b.amt_yi.toFixed(1)}亿</strong>${b.prev_amt_yi > 0 ? `（较昨同段 <strong style="color:${b.delta_yi >= 0 ? '#f87171' : '#4ade80'};">${dSign}${b.delta_yi.toFixed(1)}亿</strong>）` : ''}</div>
      <div>累计两市成交：<strong>${(b.cum_amt_yi >= 10000 ? (b.cum_amt_yi / 10000).toFixed(2) + '万亿' : b.cum_amt_yi.toFixed(0) + '亿')}</strong>${b.prev_cum_amt_yi > 0 ? `（较昨同时段 <strong style="color:${b.cum_delta_yi >= 0 ? '#f87171' : '#4ade80'};">${cdSign}${b.cum_delta_yi.toFixed(0)}亿 / ${cdSign}${b.cum_delta_pct.toFixed(1)}%</strong>）` : ''}</div>
    `;
    tooltip.style.display = "block";
    const px = evt.clientX - rect.left;
    const tipW = tooltip.offsetWidth || 310;
    tooltip.style.left = Math.min(rect.width - tipW - 8, Math.max(8, px > rect.width * 0.62 ? px - tipW - 14 : px + 14)) + "px";
    tooltip.style.top = "18px";
  });
  svg.addEventListener("mouseleave", () => {
    tooltip.style.display = "none";
    crossX.style.display = "none";
  });
}

initMarketIntradayChart();

// Helper: Horizontal Bar Chart
function renderBarList(elId, items, color) {
  const wrap = document.getElementById(elId);
  const maxVal = Math.max(1, ...items.map(x => x[1]));
  const total = Math.max(1, REPORT_DATA.zt_stocks.length);
  wrap.innerHTML = items.map(([label, cnt]) => {
    const w = Math.round((cnt / maxVal) * 100);
    const pct = ((cnt / total) * 100).toFixed(1);
    return `<div class="bar-row">
      <div class="bar-label" title="${esc(label)}">${esc(label)}</div>
      <div class="bar-track"><div class="bar-fill" style="width:${w}%;background:${color};"></div></div>
      <div class="bar-num">${cnt}只 (${pct}%)</div>
    </div>`;
  }).join("");
}

renderBarList("sessionChart", REPORT_DATA.session_counts, "var(--up)");
renderBarList("patternChart", REPORT_DATA.pattern_counts, "var(--blue)");
renderBarList("industryChart", REPORT_DATA.industry_counts.slice(0, 12), "var(--purple)");

// Render Policy Radar (Overview Top 4 + Full Policy Tab)
function policyLevelPill(lv) {
  if (lv.startsWith("S级")) return `<span class="pill pill-up">${esc(lv)}</span>`;
  if (lv.startsWith("A级")) return `<span class="pill pill-amber">${esc(lv)}</span>`;
  return `<span class="pill pill-blue">${esc(lv)}</span>`;
}

function policyFundingPill(lv) {
  if (lv === "💰强资金落地") return `<span class="pill pill-up">${esc(lv)}</span>`;
  if (lv === "💵政策资金支持") return `<span class="pill pill-amber">${esc(lv)}</span>`;
  return "";
}

function renderPolicyFundingCards() {
  const grid = document.getElementById("policyFundingGrid");
  if (!grid) return;
  const fItems = (REPORT_DATA.policy_items || []).filter(p => p.has_state_funding);
  if (!fItems.length) {
    grid.innerHTML = `<div class="theme-card" style="grid-column:1/-1;"><div style="font-size:12px;color:var(--text-muted);">当期政策以方向定调与行业监管为主，暂未监测到新增明确财政拨款/特别国债/国资基金等大额国家资金投入公告。</div></div>`;
    return;
  }
  grid.innerHTML = fItems.slice(0, 9).map(p => {
    const titleHtml = p.url
      ? `<a href="${esc(p.url)}" target="_blank" rel="noopener" style="color:var(--blue);font-weight:700;text-decoration:none;font-size:13px;">${esc(p.title)} ↗</a>`
      : `<strong style="font-size:13px;">${esc(p.title)}</strong>`;
    const typePills = (p.funding_types || []).map(t => `<span class="pill pill-amber" style="font-size:10.5px;">${esc(t)}</span>`).join(" ");
    const amtPills = (p.funding_amounts || []).map(a => `<span class="pill pill-up" style="font-size:10.5px;">规模:${esc(a)}</span>`).join(" ");
    const secPills = (p.mapped_sectors || []).map(s => `<span class="pill pill-blue" style="font-size:10.5px;">${esc(s)}</span>`).join(" ");
    const ztChips = (p.matched_zt_codes || []).slice(0, 4).map(code => {
      const s = stockByCode[code];
      if (!s) return "";
      const secTxt = sectorShortText(s);
      return `<span class="pill pill-up" style="cursor:pointer;font-size:10.5px;" onclick="openStockModal('${s.code}')" title="${esc(secTxt)}">${esc(s.name)}${secTxt ? '<span style="opacity:0.78;font-weight:400;">·' + esc(s.industry || s.primary_theme) + '</span>' : ''}</span>`;
    }).join(" ");
    return `<div class="theme-card" style="${p.funding_level === '💰强资金落地' ? 'border-color:rgba(220,38,38,0.35);' : ''}">
      <div class="theme-head" style="margin-bottom:6px;">
        <div style="display:flex;gap:4px;flex-wrap:wrap;align-items:center;">${policyFundingPill(p.funding_level)} ${policyLevelPill(p.level)}</div>
        <div style="display:flex;gap:4px;align-items:center;flex-wrap:wrap;">
          <span class="pill pill-gray" style="font-size:10.5px;">📅 ${esc(p.pub_date || REPORT_DATA.trade_date)}</span>
          <span style="font-size:11px;color:var(--text-muted);">${esc(p.source)}</span>
        </div>
      </div>
      <div style="margin-bottom:6px;line-height:1.4;">${titleHtml}</div>
      <div style="display:flex;gap:4px;flex-wrap:wrap;margin-bottom:6px;">${amtPills} ${typePills}</div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:6px;line-height:1.45;">${esc((p.summary||'').slice(0, 110))}${(p.summary||'').length > 110 ? '…' : ''}</div>
      <div style="display:flex;gap:4px;flex-wrap:wrap;align-items:center;">
        <span style="font-size:11px;color:var(--text-muted);">受益板块:</span> ${secPills}
        ${ztChips ? `<span style="font-size:11px;color:var(--text-muted);margin-left:4px;">涨停:</span> ${ztChips}` : ''}
      </div>
    </div>`;
  }).join("");
}

function renderPolicySignalCard(sig) {
  const chips = (sig.matched_zt_codes || []).map(code => {
    const s = stockByCode[code];
    if (!s) return "";
    return renderStockItem({
      name: s.name,
      badgesHtml: boardPermMicroBadge(s.board_type),
      metricHtml: `<span class="pill ${s.consecutive_boards >= 2 ? 'pill-up' : 'pill-gray'}">${esc(s.zt_stats_label)}</span>`,
      sectorHtml: sectorMicroTag(s.industry, s.primary_theme),
      subText: `首封${s.first_seal_time.slice(0, 5)} · ${s.seal_pattern}`,
      clickAttr: `onclick="openStockModal('${s.code}')"`,
    });
  }).join("");
  const sampleItems = (sig.sample_items && sig.sample_items.length)
    ? sig.sample_items.slice(0, 3)
    : (sig.sample_titles || []).slice(0, 2).map(t => ({ title: t, pub_date: REPORT_DATA.trade_date || "", source: "" }));
  const titlesHtml = sampleItems.map(it => {
    const dtTxt = (it.pub_date || REPORT_DATA.trade_date || "").slice(0, 10);
    return `<div style="font-size:12px;color:var(--text-muted);margin-bottom:4px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${esc((dtTxt ? '[' + dtTxt + '] ' : '') + it.title)}">
      ${dtTxt ? `<span class="pill pill-gray" style="font-size:10px;padding:0 4px;margin-right:4px;">${esc(dtTxt)}</span>` : ''}${esc(it.title)}
    </div>`;
  }).join("");
  const fundBadge = sig.has_strong_funding
    ? `<span class="pill pill-up">💰强资金落地 (${sig.funding_policy_count}条)</span>`
    : (sig.funding_policy_count > 0 ? `<span class="pill pill-amber">💵含资金支持 (${sig.funding_policy_count}条)</span>` : "");
  const fundDetail = (sig.funding_policy_count > 0)
    ? `<div style="font-size:11.5px;margin-bottom:6px;padding:3px 7px;border-radius:6px;background:var(--up-soft);color:var(--up);display:flex;flex-wrap:wrap;gap:6px;">
        <span>渠道: ${esc((sig.funding_types||[]).join(' / ') || '国家资金支持')}</span>
        ${(sig.funding_amounts||[]).length ? `<strong>规模: ${esc(sig.funding_amounts.join('、'))}</strong>` : ''}
      </div>`
    : "";
  return `<div class="theme-card" style="${sig.has_strong_funding ? 'border-color:rgba(220,38,38,0.35);' : ''}">
    <div class="theme-head">
      <div class="theme-name">${esc(sig.sector)} <span class="pill pill-gray">${sig.policy_count}条</span> ${fundBadge}</div>
      ${policyLevelPill(sig.top_level)}
    </div>
    ${fundDetail}
    ${titlesHtml}
    <div class="stock-list" style="margin-top:8px;">
      ${chips || '<span style="font-size:11.5px;color:var(--text-muted);">当日暂无直接共振涨停股（可关注后续发酵）</span>'}
    </div>
  </div>`;
}

renderPolicyFundingCards();

const policySignals = REPORT_DATA.policy_signals || [];
document.getElementById("overviewPolicyGrid").innerHTML = policySignals.length
  ? policySignals.slice(0, 6).map(renderPolicySignalCard).join("")
  : `<div style="color:var(--text-muted);font-size:12.5px;">暂无国家政策数据</div>`;
document.getElementById("policySignalGrid").innerHTML = policySignals.length
  ? policySignals.map(renderPolicySignalCard).join("")
  : `<div style="color:var(--text-muted);font-size:12.5px;">暂无国家政策共振信号</div>`;

const policySectorSel = document.getElementById("policySectorFilter");
policySignals.forEach(sig => {
  const opt = document.createElement("option");
  opt.value = sig.sector; opt.textContent = sig.sector; policySectorSel.appendChild(opt);
});

function renderPolicyTable() {
  const q = (document.getElementById("policySearch").value || "").trim().toLowerCase();
  const ff = (document.getElementById("policyFundingFilter") || {}).value || "";
  const lv = document.getElementById("policyLevelFilter").value;
  const src = document.getElementById("policySourceFilter").value;
  const sec = document.getElementById("policySectorFilter").value;
  const rows = (REPORT_DATA.policy_items || []).filter(p => {
    if (ff === "funding_all" && !p.has_state_funding) return false;
    if (ff === "funding_strong" && p.funding_level !== "💰强资金落地") return false;
    if (lv && p.level !== lv) return false;
    if (src && p.source !== src) return false;
    if (sec && !(p.mapped_sectors || []).includes(sec)) return false;
    if (q) {
      const hay = [p.title, p.summary, p.source, p.funding_level, ...(p.funding_types||[]), ...(p.funding_amounts||[]), ...(p.mapped_sectors||[]), ...(p.matched_zt_names||[])].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
  document.getElementById("policyFilterCount").textContent = `显示 ${rows.length} / ${(REPORT_DATA.policy_items||[]).length} 条`;
  document.getElementById("policyTbody").innerHTML = rows.map(p => {
    const titleHtml = p.url
      ? `<a href="${esc(p.url)}" target="_blank" rel="noopener" style="color:var(--blue);font-weight:700;text-decoration:none;">${esc(p.title)} ↗</a>`
      : `<strong>${esc(p.title)}</strong>`;
    const fMetaHtml = p.has_state_funding
      ? `<div style="margin-top:4px;display:flex;gap:4px;flex-wrap:wrap;">
          ${(p.funding_amounts || []).map(a => `<span class="pill pill-up" style="font-size:10.5px;">规模:${esc(a)}</span>`).join("")}
          ${(p.funding_types || []).map(t => `<span class="pill pill-amber" style="font-size:10.5px;">${esc(t)}</span>`).join("")}
        </div>`
      : "";
    const secHtml = (p.mapped_sectors || []).map(s => `<span class="pill pill-blue" style="margin:2px;">${esc(s)}</span>`).join("");
    const ztHtml = (p.matched_zt_codes || []).map(code => {
      const s = stockByCode[code];
      if (!s) return "";
      const secLbl = s.industry && s.industry !== "其他" ? s.industry : s.primary_theme;
      return `<span class="pill pill-up" style="cursor:pointer;margin:2px;" onclick="openStockModal('${s.code}')" title="${esc(sectorShortText(s))}">${esc(s.name)}${secLbl ? '<span style="opacity:0.78;font-weight:400;">(' + esc(secLbl) + ')</span>' : ''}</span>`;
    }).join("") || `<span style="color:var(--text-muted);font-size:11.5px;">—</span>`;
    return `<tr style="cursor:default;">
      <td class="center">
        <div>${policyLevelPill(p.level)}</div>
        ${p.has_state_funding ? `<div style="margin-top:3px;">${policyFundingPill(p.funding_level)}</div>` : ''}
        <div style="font-size:11px;color:var(--text-muted);margin-top:3px;">${esc(p.source)}</div>
      </td>
      <td class="center" style="font-size:11.5px;white-space:nowrap;">
        <span class="pill pill-gray" style="font-size:10.5px;">📅 ${esc(p.pub_date || REPORT_DATA.trade_date)}</span>
      </td>
      <td style="max-width:460px;">
        <div><span style="font-size:11px;color:var(--text-muted);margin-right:4px;">[${esc((p.pub_date || REPORT_DATA.trade_date || '').slice(0, 10))}]</span>${titleHtml}</div>
        ${fMetaHtml}
        <div style="font-size:11.5px;color:var(--text-muted);margin-top:3px;line-height:1.45;">${esc(p.summary)}</div>
      </td>
      <td style="max-width:210px;">${secHtml}</td>
      <td style="max-width:210px;">${ztHtml}</td>
    </tr>`;
  }).join("");
}
["policySearch", "policyFundingFilter", "policyLevelFilter", "policySourceFilter", "policySectorFilter"].forEach(id => {
  const el = document.getElementById(id);
  if (el) {
    el.addEventListener("input", renderPolicyTable);
    el.addEventListener("change", renderPolicyTable);
  }
});
renderPolicyTable();

// Render Big-Money Holdings, ETF Daily Rebalancing & CSI300 Heavyweights inside Policy Radar
let activeInstGroupKey = "public_fund";
let activeNtCampKey = "huijin_guoxin";

function renderNationalTeamRadar() {
  const panel = document.getElementById("nationalTeamPanel");
  const nt = (REPORT_DATA.big_money_radar || {}).national_team || {};
  if (!panel) return;
  if (!nt.enabled) {
    panel.classList.add("hidden");
    return;
  }

  // 1. Top 2-col daily guard cards: Huijin/Guoxin broad ETF sweep + Bank/Insurer/SOE weight guard
  const eg = nt.broad_etf_guard || {};
  const wg = nt.weight_guard || {};
  const fmtFlow = (v) => `${v >= 0 ? '+' : ''}${Number(v || 0).toFixed(2)}亿`;
  const etfSigCls = eg.signal_level === "strong" ? "pill-up" : (eg.signal_level === "positive" ? "pill-blue" : (eg.signal_level === "warn" ? "pill-amber" : "pill-gray"));
  const wSigCls = wg.signal_level === "strong" ? "pill-up" : (wg.signal_level === "positive" ? "pill-blue" : "pill-gray");

  const etfSummaryPills = (eg.broad_summary || []).slice(0, 5).map(b =>
    `<span class="pill ${b.net_inflow_yi >= 0 ? 'pill-up' : 'pill-gray'}" style="font-size:10.5px;">${esc(b.category)} ${fmtFlow(b.net_inflow_yi)}</span>`
  ).join("");
  const etfRowsHtml = (eg.core_inflows || []).map(x => `
    <tr style="cursor:default;">
      <td>
        <div style="font-weight:700;">${esc(x.name)}</div>
        <div style="font-size:10.5px;color:var(--text-muted);">${esc(x.code)} · ${esc(x.category)}</div>
      </td>
      <td class="num ${x.pct_chg >= 0 ? 'c-up' : 'c-down'}">${fmtPct(x.pct_chg)}</td>
      <td class="num c-up" style="font-weight:700;">${fmtFlow(x.net_inflow_yi)}</td>
      <td class="num" style="font-size:11px;color:var(--text-muted);">${x.share_chg_yi >= 0 ? '+' : ''}${Number(x.share_chg_yi || 0).toFixed(2)}亿份</td>
    </tr>
  `).join("") || `<tr><td colspan="4" class="center" style="color:var(--text-muted);">当日宽基/央企ETF无显著净申购</td></tr>`;

  const guardCardsHtml = (wg.items || []).map(x => {
    const grpCls = x.group === "国有大行" ? "pill-blue" : (x.group.includes("险资") ? "pill-purple" : "pill-gray");
    const sigShort = x.signal_tag.includes("护盘") ? "🛡️护盘" : (x.signal_tag.includes("托底") ? "📈托底" : (x.signal_tag.includes("承压") ? "📉承压" : ""));
    return renderStockItem({
      name: x.name,
      badgesHtml: `<span class="pill ${grpCls}" style="font-size:10px;padding:1px 5px;">${esc(x.group)}</span>${sigShort ? `<span class="pill ${x.pct_chg >= 0 ? 'pill-up' : 'pill-amber'}" style="font-size:10px;padding:1px 5px;">${sigShort}</span>` : ''}`,
      metricHtml: `<span class="${x.pct_chg >= 0 ? 'c-up' : 'c-down'}">${fmtPct(x.pct_chg)}</span>`,
      sectorHtml: "",
      subText: `主力${fmtYuan(x.main_net_amount)} · 5日${fmtYuan(x.main_net_5d)}`,
      isStatic: true,
    });
  }).join("");

  const guardGrid = document.getElementById("ntGuardGrid");
  if (guardGrid) {
    guardGrid.innerHTML = `
      <div class="theme-card">
        <div class="theme-head">
          <div class="theme-name">🛡️ 中央汇金 / 国新 · 宽基与央企ETF扫货监测</div>
          <span class="pill ${etfSigCls}">${esc(eg.signal_label || '宽基申赎监测')}</span>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-bottom:8px;">
          <span class="pill pill-blue" style="font-size:11px;">📅 ${esc(eg.prev_date || '')} → ${esc(eg.trade_date || nt.trade_date)}</span>
          <span class="pill ${eg.broad_net_yi >= 0 ? 'pill-up' : 'pill-amber'}" style="font-size:11px;">宽基ETF合计 ${fmtFlow(eg.broad_net_yi)}</span>
          ${etfSummaryPills}
        </div>
        <div class="table-wrap">
          <table style="font-size:11.5px;">
            <thead><tr><th>核心宽基 / 央企ETF</th><th class="num">涨跌</th><th class="num">净申购</th><th class="num">份额变动</th></tr></thead>
            <tbody>${etfRowsHtml}</tbody>
          </table>
        </div>
      </div>
      <div class="theme-card">
        <div class="theme-head">
          <div class="theme-name">🏦 国有六大行 / 国资险资 / 中字头 · 大权重护盘阵地</div>
          <span class="pill ${wSigCls}">${esc(wg.signal_label || '权重阵地监测')}</span>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-bottom:8px;">
          <span class="pill pill-blue" style="font-size:11px;">📅 ${esc(wg.trade_date || nt.trade_date)}</span>
          <span class="pill ${wg.avg_pct >= 0 ? 'pill-up' : 'pill-gray'}" style="font-size:11px;">14权重涨${wg.up_count||0}/${wg.total_count||14} · 均涨${fmtPct(wg.avg_pct||0)}</span>
          <span class="pill ${wg.bank_avg_pct >= 0 ? 'pill-up' : 'pill-gray'}" style="font-size:11px;">六大行均涨${fmtPct(wg.bank_avg_pct||0)} · 主力${fmtFlow(wg.bank_main_yi||0)}</span>
          <span class="pill ${wg.main_net_yi >= 0 ? 'pill-up' : 'pill-amber'}" style="font-size:11px;">全组主力${fmtFlow(wg.main_net_yi||0)}</span>
        </div>
        <div class="stock-list" style="max-height:310px;overflow-y:auto;">${guardCardsHtml}</div>
      </div>
    `;
  }

  // 2. Five National Team Camps quarterly official holdings
  const camps = nt.camps || [];
  const campsSec = document.getElementById("ntCampsSection");
  if (camps.length) {
    const dtBadge = document.getElementById("ntCampsDateBadge");
    if (dtBadge) dtBadge.innerHTML = `<span class="pill pill-purple">📅 官方季报前十大流通股东：${esc(nt.report_date)}</span>`;
    activeNtCampKey = camps[0].key;
    const tabWrap = document.getElementById("ntCampTabs");
    const renderNtTabs = () => {
      tabWrap.innerHTML = camps.map(c => `
        <button type="button" class="pill ${c.key === activeNtCampKey ? 'pill-blue' : 'pill-gray'}" style="cursor:pointer;border:none;padding:5px 10px;font-size:12px;${c.key === activeNtCampKey ? 'background:var(--blue);color:#fff;' : ''}" data-ckey="${esc(c.key)}">
          ${esc(c.label)} (${c.total_count}只 · 新/增${c.add_count})
        </button>
      `).join("");
      tabWrap.querySelectorAll("button").forEach(btn => {
        btn.addEventListener("click", () => {
          activeNtCampKey = btn.dataset.ckey;
          renderNtTabs();
          renderNationalTeamCampTable();
        });
      });
    };
    renderNtTabs();
    renderNationalTeamCampTable();
  } else if (campsSec) {
    campsSec.classList.add("hidden");
  }
}

function renderNationalTeamCampTable() {
  const nt = (REPORT_DATA.big_money_radar || {}).national_team || {};
  const camps = nt.camps || [];
  const camp = camps.find(c => c.key === activeNtCampKey) || camps[0];
  if (!camp) return;
  const descEl = document.getElementById("ntCampDesc");
  if (descEl) descEl.textContent = camp.desc || "";
  const q = ((document.getElementById("ntCampSearch") || {}).value || "").trim().toLowerCase();
  const af = (document.getElementById("ntCampActFilter") || {}).value || "";
  const rows = (camp.items || []).filter(x => {
    if (af === "add" && !["新进", "增仓"].includes(x.change_action)) return false;
    if (af === "new" && x.change_action !== "新进") return false;
    if (af === "cut" && x.change_action !== "减仓") return false;
    if (q) {
      const hay = [x.code, x.name, x.industry, ...(x.concepts || []), x.holders_text, x.change_action].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
  const cntEl = document.getElementById("ntCampCount");
  if (cntEl) cntEl.textContent = `显示 ${rows.length} / ${(camp.items || []).length} 只（${camp.label}）`;
  const tbody = document.getElementById("ntCampTbody");
  if (!tbody) return;
  tbody.innerHTML = rows.map((x, idx) => {
    const cPills = (x.concepts || []).slice(0, 2).map(c =>
      `<span class="pill pill-blue" style="font-size:10px;padding:1px 4px;margin:1px 2px 0 0;">${esc(c)}</span>`
    ).join("");
    const actCls = x.change_action === "新进" ? "pill-up" : (x.change_action === "增仓" ? "pill-blue" : (x.change_action === "减仓" ? "pill-amber" : "pill-gray"));
    const deltaStr = x.change_action === "新进"
      ? `<span class="c-up" style="font-weight:700;">新进建仓</span>`
      : (x.delta_shares_wan ? `<span class="${x.delta_shares_wan >= 0 ? 'c-up' : 'c-down'}" style="font-weight:600;">${x.delta_shares_wan >= 0 ? '+' : ''}${Number(x.delta_shares_wan).toFixed(1)}万股</span>` : `<span style="color:var(--text-muted);">持股不变</span>`);
    return `<tr style="cursor:default;">
      <td class="center">${idx + 1}</td>
      <td><strong>${esc(x.name)}</strong> <span style="color:var(--text-muted);font-size:11px;">${esc(x.code)}</span></td>
      <td><div style="font-weight:600;">${esc(x.industry || '—')}</div><div>${cPills}</div></td>
      <td style="font-size:11.5px;max-width:240px;">${esc(x.holders_text || '—')}</td>
      <td class="num" style="font-weight:700;">${Number(x.hold_value_yi || 0).toFixed(2)}亿</td>
      <td class="num">${Number(x.free_ratio_pct || 0).toFixed(2)}%</td>
      <td class="center"><span class="pill ${actCls}">${esc(x.change_action)}</span></td>
      <td class="num">${deltaStr}</td>
      <td class="center" style="font-size:11px;color:var(--text-muted);white-space:nowrap;">📅 ${esc(x.report_date)}</td>
    </tr>`;
  }).join("") || `<tr><td colspan="9" class="center" style="color:var(--text-muted);">当前筛选下无匹配记录</td></tr>`;
}

["ntCampSearch", "ntCampActFilter"].forEach(id => {
  const el = document.getElementById(id);
  if (el) { el.addEventListener("input", renderNationalTeamCampTable); el.addEventListener("change", renderNationalTeamCampTable); }
});
renderNationalTeamRadar();

function renderBigMoneyRadar() {
  const panel = document.getElementById("bigMoneyRadarPanel");
  const bm = REPORT_DATA.big_money_radar || {};
  if (!panel) return;
  if (!bm.enabled) {
    panel.classList.add("hidden");
    return;
  }

  // 1. ETF Daily Creation/Redemption Flows
  const ef = bm.etf_flows || {};
  const etfSec = document.getElementById("bmEtfSection");
  if (ef.enabled) {
    const dtBadge = document.getElementById("bmEtfDateBadge");
    if (dtBadge) dtBadge.innerHTML = `<span class="pill pill-blue">📅 份额对比：${esc(ef.prev_date)} → ${esc(ef.trade_date)}</span>`;
    const bar = document.getElementById("bmEtfSummaryBar");
    if (bar) {
      const fmtFlow = (v) => `${v >= 0 ? '+' : ''}${Number(v).toFixed(2)}亿`;
      const bPills = (ef.broad_summary || []).slice(0, 5).map(b =>
        `<span class="pill ${b.net_inflow_yi >= 0 ? 'pill-up' : 'pill-gray'}" style="font-size:11px;">${esc(b.category)} ${fmtFlow(b.net_inflow_yi)}</span>`
      ).join("");
      bar.innerHTML = `
        <span class="pill ${ef.total_net_yi >= 0 ? 'pill-up' : 'pill-amber'}">沪市股票ETF合计净申赎 ${fmtFlow(ef.total_net_yi)}</span>
        <span class="pill ${ef.broad_net_yi >= 0 ? 'pill-up' : 'pill-gray'}">宽基ETF ${fmtFlow(ef.broad_net_yi)}</span>
        <span class="pill ${ef.sector_net_yi >= 0 ? 'pill-blue' : 'pill-gray'}">行业主题ETF ${fmtFlow(ef.sector_net_yi)}</span>
        <span class="pill pill-gray">净申购 ${ef.inflow_count} 只 / 净赎回 ${ef.outflow_count} 只</span>
        ${bPills}
      `;
    }
    const buildEtfRows = (arr, isIn) => (arr || []).map(x => `
      <tr style="cursor:default;">
        <td>
          <div style="font-weight:700;">${esc(x.name)}</div>
          <div style="font-size:11px;color:var(--text-muted);">${esc(x.code)} · 规模${Number(x.aum_yi||0).toFixed(1)}亿</div>
        </td>
        <td><span class="pill ${x.category.startsWith('宽基') ? 'pill-purple' : 'pill-blue'}" style="font-size:10.5px;">${esc(x.category)}</span></td>
        <td class="num ${x.pct_chg >= 0 ? 'c-up' : 'c-down'}">${fmtPct(x.pct_chg)}</td>
        <td class="num ${isIn ? 'c-up' : 'c-down'}" style="font-weight:700;">${x.net_inflow_yi >= 0 ? '+' : ''}${Number(x.net_inflow_yi).toFixed(2)}亿</td>
        <td class="num" style="font-size:11px;color:var(--text-muted);">${x.share_chg_yi >= 0 ? '+' : ''}${Number(x.share_chg_yi).toFixed(2)}亿份</td>
        <td class="center" style="font-size:11px;color:var(--text-muted);white-space:nowrap;">${esc(x.trade_date)}</td>
      </tr>
    `).join("") || `<tr><td colspan="6" class="center" style="color:var(--text-muted);">当日无显著记录</td></tr>`;

    document.getElementById("bmEtfGrid").innerHTML = `
      <div class="theme-card">
        <div class="theme-head"><div class="theme-name">🔥 ETF 净申购 Top 10（大资金加仓）</div><span class="pill pill-up">📅 ${esc(ef.trade_date)}</span></div>
        <div class="table-wrap"><table style="font-size:11.5px;"><thead><tr><th>ETF名称 / 规模</th><th>所属赛道</th><th class="num">涨跌</th><th class="num">估算净申购</th><th class="num">份额变动</th><th class="center">日期</th></tr></thead><tbody>${buildEtfRows(ef.top_inflows, true)}</tbody></table></div>
      </div>
      <div class="theme-card">
        <div class="theme-head"><div class="theme-name">❄️ ETF 净赎回 Top 10（大资金减仓）</div><span class="pill pill-amber">📅 ${esc(ef.trade_date)}</span></div>
        <div class="table-wrap"><table style="font-size:11.5px;"><thead><tr><th>ETF名称 / 规模</th><th>所属赛道</th><th class="num">涨跌</th><th class="num">估算净赎回</th><th class="num">份额变动</th><th class="center">日期</th></tr></thead><tbody>${buildEtfRows(ef.top_outflows, false)}</tbody></table></div>
      </div>
    `;
  } else if (etfSec) {
    etfSec.classList.add("hidden");
  }

  // 2. CSI300 Heavyweight Moves
  const hw = bm.heavyweights || {};
  const hwSec = document.getElementById("bmHwSection");
  if (hw.enabled) {
    const dtBadge = document.getElementById("bmHwDateBadge");
    if (dtBadge) {
      dtBadge.innerHTML = `<span class="pill pill-blue">📅 交易日：${esc(hw.trade_date)}</span> <span class="pill pill-gray">权重基准：${esc(hw.weight_date || '-')}</span> <span class="pill ${hw.total_main_net_yi >= 0 ? 'pill-up' : 'pill-amber'}">Top30主力合计 ${hw.total_main_net_yi >= 0 ? '+' : ''}${Number(hw.total_main_net_yi).toFixed(2)}亿 (涨${hw.up_count}/跌${hw.down_count})</span>`;
    }
    const buildHwChips = (arr, isUp) => (arr || []).map(x => renderStockItem({
      name: x.name,
      badgesHtml: `<span class="pill pill-gray" style="font-size:10px;padding:1px 5px;">权重${Number(x.weight_pct).toFixed(2)}%</span>`,
      metricHtml: `<span class="${isUp ? 'c-up' : 'c-down'}">${fmtPct(x.pct_chg)}</span>`,
      sectorHtml: sectorMicroTag(x.industry, (x.concepts || [])[0] || ""),
      subText: `主力${fmtYuan(x.main_net_amount)} · 贡献${x.index_impact_bps >= 0 ? '+' : ''}${Number(x.index_impact_bps).toFixed(2)}`,
      isStatic: true,
    })).join("") || `<span style="font-size:11.5px;color:var(--text-muted);">—</span>`;

    document.getElementById("bmHwHighlightGrid").innerHTML = `
      <div class="theme-card">
        <div class="theme-head"><div class="theme-name">📈 权重护盘拉动指数 Top 4</div><span class="pill pill-up">📅 ${esc(hw.trade_date)}</span></div>
        <div class="stock-list">${buildHwChips(hw.top_boosters, true)}</div>
      </div>
      <div class="theme-card">
        <div class="theme-head"><div class="theme-name">📉 权重压盘拖累指数 Top 4</div><span class="pill pill-amber">📅 ${esc(hw.trade_date)}</span></div>
        <div class="stock-list">${buildHwChips(hw.top_draggers, false)}</div>
      </div>
    `;
    renderHeavyweightTable();
  } else if (hwSec) {
    hwSec.classList.add("hidden");
  }

  // 3. Institutional Quarterly Holdings (公募/社保/险资/QFII)
  const ih = bm.institutional_holdings || {};
  const ihSec = document.getElementById("bmInstSection");
  if (ih.enabled && (ih.groups || []).length) {
    const dtBadge = document.getElementById("bmInstDateBadge");
    if (dtBadge) dtBadge.innerHTML = `<span class="pill pill-purple">📅 机构季报持仓期：${esc(ih.report_date)}</span>`;
    const tabWrap = document.getElementById("bmInstTabs");
    activeInstGroupKey = ih.groups[0].key;
    const renderTabs = () => {
      tabWrap.innerHTML = ih.groups.map(g => `
        <button type="button" class="pill ${g.key === activeInstGroupKey ? 'pill-blue' : 'pill-gray'}" style="cursor:pointer;border:none;padding:5px 10px;font-size:12px;${g.key === activeInstGroupKey ? 'background:var(--blue);color:#fff;' : ''}" data-gkey="${esc(g.key)}">
          ${esc(g.label)} (${g.items.length}只 · 增/新${g.add_count})
        </button>
      `).join("");
      tabWrap.querySelectorAll("button").forEach(btn => {
        btn.addEventListener("click", () => {
          activeInstGroupKey = btn.dataset.gkey;
          renderTabs();
          renderInstTable();
        });
      });
    };
    renderTabs();
    renderInstTable();
  } else if (ihSec) {
    ihSec.classList.add("hidden");
  }
}

function renderHeavyweightTable() {
  const hw = (REPORT_DATA.big_money_radar || {}).heavyweights || {};
  const all = hw.items || [];
  const q = ((document.getElementById("bmHwSearch") || {}).value || "").trim().toLowerCase();
  const sk = (document.getElementById("bmHwSort") || {}).value || "rank";
  let rows = all.filter(x => {
    if (!q) return true;
    const hay = [x.code, x.name, x.industry, ...(x.concepts||[]), x.signal_tag].join(" ").toLowerCase();
    return hay.includes(q);
  });
  rows.sort((a, b) => {
    if (sk === "abs_impact") return Math.abs(b.index_impact_bps) - Math.abs(a.index_impact_bps);
    if (sk === "main_net_desc") return b.main_net_amount - a.main_net_amount;
    if (sk === "main_net_asc") return a.main_net_amount - b.main_net_amount;
    if (sk === "pct_desc") return b.pct_chg - a.pct_chg;
    if (sk === "pct_asc") return a.pct_chg - b.pct_chg;
    return a.rank - b.rank;
  });
  const cntEl = document.getElementById("bmHwCount");
  if (cntEl) cntEl.textContent = `显示 ${rows.length} / ${all.length} 只`;
  const tbody = document.getElementById("bmHwTbody");
  if (!tbody) return;
  tbody.innerHTML = rows.map(x => {
    const cPills = (x.concepts || []).slice(0, 2).map(c =>
      `<span class="pill pill-blue" style="font-size:10px;padding:1px 4px;margin:1px 2px 0 0;">${esc(c)}</span>`
    ).join("");
    const sigCls = x.signal_tag.includes("拉升") || x.signal_tag.includes("净入") ? "pill-up"
      : (x.signal_tag.includes("砸盘") || x.signal_tag.includes("净出") ? "pill-amber" : "pill-gray");
    return `<tr style="cursor:default;">
      <td class="center"><strong>#${x.rank}</strong></td>
      <td><strong>${esc(x.name)}</strong> <span style="color:var(--text-muted);font-size:11px;">${esc(x.code)}</span></td>
      <td><div style="font-weight:600;">${esc(x.industry || '—')}</div><div>${cPills}</div></td>
      <td class="num" style="font-weight:600;">${Number(x.weight_pct).toFixed(2)}%</td>
      <td class="num ${x.pct_chg >= 0 ? 'c-up' : 'c-down'}" style="font-weight:700;">${fmtPct(x.pct_chg)}</td>
      <td class="num ${x.index_impact_bps >= 0 ? 'c-up' : 'c-down'}">${x.index_impact_bps >= 0 ? '+' : ''}${Number(x.index_impact_bps).toFixed(2)}</td>
      <td class="num ${x.main_net_amount >= 0 ? 'c-up' : 'c-down'}" style="font-weight:700;">${fmtYuan(x.main_net_amount)}</td>
      <td class="num">
        <div class="${x.main_net_5d >= 0 ? 'c-up' : 'c-down'}">${fmtYuan(x.main_net_5d)}</div>
        <div style="font-size:10.5px;color:var(--text-muted);">5日${x.pos_days_5d}天净入</div>
      </td>
      <td class="num">${fmtYuan(x.turnover_amount)}</td>
      <td class="center"><span class="pill ${sigCls}" style="font-size:10.5px;">${esc(x.signal_tag)}</span></td>
      <td class="center" style="font-size:11px;color:var(--text-muted);white-space:nowrap;">${esc(x.trade_date)}</td>
    </tr>`;
  }).join("");
}

function renderInstTable() {
  const ih = (REPORT_DATA.big_money_radar || {}).institutional_holdings || {};
  const grp = (ih.groups || []).find(g => g.key === activeInstGroupKey) || (ih.groups || [])[0];
  if (!grp) return;
  const q = ((document.getElementById("bmInstSearch") || {}).value || "").trim().toLowerCase();
  const af = (document.getElementById("bmInstActFilter") || {}).value || "";
  const rows = (grp.items || []).filter(x => {
    if (af === "add" && !["增仓", "新进"].includes(x.change_action)) return false;
    if (af === "cut" && x.change_action !== "减仓") return false;
    if (q) {
      const hay = [x.code, x.name, x.industry, ...(x.concepts||[]), x.change_action].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
  const cntEl = document.getElementById("bmInstCount");
  if (cntEl) cntEl.textContent = `显示 ${rows.length} / ${(grp.items||[]).length} 只（${grp.label}）`;
  const tbody = document.getElementById("bmInstTbody");
  if (!tbody) return;
  tbody.innerHTML = rows.map((x, idx) => {
    const cPills = (x.concepts || []).slice(0, 2).map(c =>
      `<span class="pill pill-blue" style="font-size:10px;padding:1px 4px;margin:1px 2px 0 0;">${esc(c)}</span>`
    ).join("");
    const actCls = x.change_action === "新进" ? "pill-up" : (x.change_action === "增仓" ? "pill-blue" : (x.change_action === "减仓" ? "pill-amber" : "pill-gray"));
    return `<tr style="cursor:default;">
      <td class="center">${idx + 1}</td>
      <td><strong>${esc(x.name)}</strong> <span style="color:var(--text-muted);font-size:11px;">${esc(x.code)}</span></td>
      <td><div style="font-weight:600;">${esc(x.industry || '—')}</div><div>${cPills}</div></td>
      <td class="center">${x.org_count} 家</td>
      <td class="num" style="font-weight:700;">${Number(x.hold_value_yi||0).toFixed(2)}亿</td>
      <td class="num">${Number(x.free_ratio_pct||0).toFixed(2)}%</td>
      <td class="center"><span class="pill ${actCls}">${esc(x.change_action)}</span></td>
      <td class="num ${x.change_value_yi >= 0 ? 'c-up' : 'c-down'}" style="font-weight:600;">${x.change_value_yi >= 0 ? '+' : ''}${Number(x.change_value_yi||0).toFixed(2)}亿</td>
      <td class="num ${x.change_ratio_pct >= 0 ? 'c-up' : 'c-down'}">${fmtPct(x.change_ratio_pct||0)}</td>
      <td class="center" style="font-size:11px;color:var(--text-muted);white-space:nowrap;">📅 ${esc(x.report_date)}</td>
    </tr>`;
  }).join("");
}

["bmHwSearch", "bmHwSort"].forEach(id => {
  const el = document.getElementById(id);
  if (el) { el.addEventListener("input", renderHeavyweightTable); el.addEventListener("change", renderHeavyweightTable); }
});
["bmInstSearch", "bmInstActFilter"].forEach(id => {
  const el = document.getElementById(id);
  if (el) { el.addEventListener("input", renderInstTable); el.addEventListener("change", renderInstTable); }
});
renderBigMoneyRadar();

// Render Ladder
const ladderBox = document.getElementById("ladderBox");
ladderBox.innerHTML = Object.entries(REPORT_DATA.ladder).map(([bucket, codes]) => {
  const cls = bucket.includes("连板") ? "" : (bucket.includes("反包") ? "secondary" : "neutral");
  const chips = codes.map(code => {
    const s = stockByCode[code];
    return renderStockItem({
      name: s.name,
      badgesHtml: boardPermMicroBadge(s.board_type),
      metricHtml: `<span class="c-up">+${s.pct_chg.toFixed(1)}%</span>`,
      sectorHtml: sectorMicroTag(s.industry, s.primary_theme),
      subText: `${s.first_seal_time.slice(0, 5)} · ${s.seal_pattern}`,
      clickAttr: `onclick="openStockModal('${s.code}')"`,
    });
  }).join("");
  return `<div class="ladder-row">
    <div class="ladder-badge ${cls}">${esc(bucket)} (${codes.length})</div>
    <div class="stock-grid">${chips}</div>
  </div>`;
}).join("");

// Render Tonghuashun × Eastmoney Cross-Validation Panel
function thsVerdictPill(v) {
  if (!v) return "";
  if (v === "双源强共振" || v === "同花顺领涨+净入") return `<span class="pill pill-up">${esc(v)}</span>`;
  if (v === "同花顺领涨印证" || v === "同花顺板块领涨股" || v === "板块资金净入" || v === "双源资金共振") return `<span class="pill pill-blue">${esc(v)}</span>`;
  if (v.includes("分歧") || v.includes("流出")) return `<span class="pill pill-amber">${esc(v)}</span>`;
  return `<span class="pill pill-gray">${esc(v)}</span>`;
}

function renderThsCrossPanel() {
  const panel = document.getElementById("thsCrossPanel");
  const grid = document.getElementById("thsCrossGrid");
  const snap = REPORT_DATA.ths_snapshot || {};
  if (!snap.enabled) {
    if (panel) panel.classList.add("hidden");
    return;
  }
  const meta = document.getElementById("thsCrossMeta");
  if (meta) {
    const fuyaoTxt = snap.fuyao_enabled
      ? ` ｜ 扶摇官方API(${snap.fuyao_status}): 涨停归因 ${snap.fuyao_reason_hits || 0} 只 / 热榜命中 ${snap.fuyao_hot_hits || 0} 只 / 官方监控 ${snap.fuyao_monitor_hits || 0} 只`
      : "";
    meta.textContent = `同花顺 ${snap.concept_count || 0} 概念 / ${snap.industry_count || 0} 行业实时快照 ｜ 今日涨停股获同花顺官方「领涨股」印证 ${snap.led_zt_count || 0} 只${fuyaoTxt}`;
  }
  const byName = {};
  REPORT_DATA.zt_stocks.forEach(s => { byName[s.name.replace(/Ａ/g, "A").trim()] = s; });

  const inflowRows = (snap.top_inflow_concepts || []).map(b => {
    const ztHit = byName[(b.leader || "").replace(/Ａ/g, "A").trim()];
    const leaderHtml = ztHit
      ? `<span class="pill pill-up" style="cursor:pointer;" onclick="openStockModal('${ztHit.code}')">${esc(b.leader)} (涨停${ztHit.industry ? '·' + esc(ztHit.industry) : ''})</span>`
      : `<span>${esc(b.leader || '-')}</span>`;
    return `<tr style="cursor:default;">
      <td style="font-weight:600;">${esc(b.name)}</td>
      <td class="num ${b.net_yi >= 0 ? 'c-up' : 'c-down'}" style="font-weight:700;">${b.net_yi >= 0 ? '+' : ''}${Number(b.net_yi).toFixed(1)}亿</td>
      <td class="num ${b.pct_chg >= 0 ? 'c-up' : 'c-down'}">${fmtPct(b.pct_chg)}</td>
      <td class="center">${leaderHtml}</td>
    </tr>`;
  }).join("");

  const ledStocks = REPORT_DATA.zt_stocks.filter(s => (s.ths_led_boards || []).length > 0);
  const ledChips = ledStocks.map(s => renderStockItem({
    name: s.name,
    badgesHtml: `<span class="pill pill-up" style="font-size:10.5px;">${esc(s.ths_led_boards[0])}${s.ths_led_boards.length > 1 ? ' +' + (s.ths_led_boards.length - 1) : ''}</span>`,
    metricHtml: `<span class="pill ${s.consecutive_boards >= 2 ? 'pill-up' : 'pill-gray'}">${esc(s.zt_stats_label)}</span>`,
    sectorHtml: sectorMicroTag(s.industry, s.primary_theme),
    subText: s.ths_board_net_yi !== null && s.ths_board_net_yi !== undefined
      ? `板块净额${s.ths_board_net_yi >= 0 ? '+' : ''}${Number(s.ths_board_net_yi).toFixed(1)}亿`
      : `首封${s.first_seal_time.slice(0, 5)}`,
    clickAttr: `onclick="openStockModal('${s.code}')"`,
  })).join("");

  grid.innerHTML = `
    <div class="theme-card">
      <div class="theme-head"><div class="theme-name">同花顺概念资金净流入 Top 8</div><span class="pill pill-blue">亿元</span></div>
      <div class="table-wrap"><table style="font-size:12px;"><thead><tr><th>同花顺概念</th><th class="num">资金净额</th><th class="num">板块涨幅</th><th class="center">官方领涨股</th></tr></thead><tbody>${inflowRows}</tbody></table></div>
    </div>
    <div class="theme-card">
      <div class="theme-head"><div class="theme-name">涨停股 × 同花顺官方「领涨股」印证</div><span class="pill pill-up">${ledStocks.length}只命中</span></div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;">以下当日涨停标的在同花顺概念/行业实时榜单中位列全板块第 1 领涨股，具备更强双源情绪辨识度：</div>
      <div class="stock-list" style="max-height:360px;overflow-y:auto;">${ledChips || '<span style="font-size:12px;color:var(--text-muted);">当日暂无直接重合的领涨股</span>'}</div>
    </div>
  `;
}
renderThsCrossPanel();

// Render Theme Clusters
const themeGrid = document.getElementById("themeGrid");
themeGrid.innerHTML = REPORT_DATA.theme_clusters.map(cl => {
  const chips = cl.codes.map(code => {
    const s = stockByCode[code];
    const bTag = s.consecutive_boards >= 2
      ? `<span class="pill pill-up">${esc(s.zt_stats_label)}</span>`
      : (s.zt_stats_label !== "首板" ? `<span class="pill pill-amber">${esc(s.zt_stats_label)}</span>` : `<span class="pill pill-gray">首板</span>`);
    return renderStockItem({
      name: s.name,
      badgesHtml: boardPermMicroBadge(s.board_type),
      metricHtml: bTag,
      sectorHtml: sectorMicroTag(s.industry, ""),
      subText: `首封${s.first_seal_time.slice(0, 5)} · 封${fmtYuan(s.seal_amount)}`,
      clickAttr: `onclick="openStockModal('${s.code}')"`,
    });
  }).join("");
  const thsLine = cl.ths_board_name
    ? `<div style="font-size:11.5px;margin-bottom:8px;padding:4px 8px;border-radius:6px;background:var(--bg);color:var(--text-muted);display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
        ${thsVerdictPill(cl.ths_cross_verdict)}
        <span>同花顺[${esc(cl.ths_board_name)}]</span>
        <span class="${(cl.ths_pct_chg||0) >= 0 ? 'c-up' : 'c-down'}" style="font-weight:600;">${fmtPct(cl.ths_pct_chg||0)}</span>
        <span class="${(cl.ths_net_inflow||0) >= 0 ? 'c-up' : 'c-down'}" style="font-weight:600;">净额${(cl.ths_net_inflow||0) >= 0 ? '+' : ''}${Number(cl.ths_net_inflow||0).toFixed(1)}亿</span>
        ${cl.ths_leader_stock ? `<span>领涨:${esc(cl.ths_leader_stock)}</span>` : ''}
      </div>`
    : "";
  return `<div class="theme-card">
    <div class="theme-head">
      <div class="theme-name">${esc(cl.theme)} <span class="pill pill-blue">${cl.count}只</span></div>
      <span class="pill ${cl.max_boards >= 2 ? 'pill-up' : 'pill-gray'}">最高${cl.max_boards >= 2 ? cl.max_boards + '连板' : '首板'}</span>
    </div>
    <div class="theme-stats">
      <span>最早首封 ${esc(cl.earliest_seal_time.slice(0,5))}</span>
      <span>总封单 ${fmtYuan(cl.total_seal_amount)}</span>
      <span>总成交 ${fmtYuan(cl.total_turnover_amount)}</span>
    </div>
    ${thsLine}
    <div class="stock-list">${chips}</div>
  </div>`;
}).join("");

// Inline mini sparkline SVG
function buildSparkline(s) {
  const bars = s.intraday_bars || [];
  if (bars.length < 2) return `<span style="color:var(--text-muted);font-size:11px;">无分时</span>`;
  const W = 104, H = 32, pad = 3;
  const pcts = bars.map(b => b.pct_chg);
  const minP = Math.min(-1, ...pcts);
  const maxP = Math.max(s.pct_chg, ...pcts, 1);
  const span = Math.max(0.5, maxP - minP);
  const xAt = (i) => pad + (i / (bars.length - 1)) * (W - pad * 2);
  const yAt = (p) => H - pad - ((p - minP) / span) * (H - pad * 2);
  const pts = bars.map((b, i) => `${xAt(i).toFixed(1)},${yAt(b.pct_chg).toFixed(1)}`).join(" ");
  const yZero = yAt(0).toFixed(1);
  return `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">
    <line x1="${pad}" y1="${yZero}" x2="${W-pad}" y2="${yZero}" stroke="var(--border)" stroke-dasharray="2,2" stroke-width="1"/>
    <polyline fill="none" stroke="var(--up)" stroke-width="1.5" points="${pts}"/>
  </svg>`;
}

// Populate filters
const fillSelect = (id, values) => {
  const sel = document.getElementById(id);
  values.forEach(v => {
    const opt = document.createElement("option");
    opt.value = v; opt.textContent = v; sel.appendChild(opt);
  });
};
fillSelect("themeFilter", REPORT_DATA.theme_clusters.map(c => c.theme));
fillSelect("industryFilter", REPORT_DATA.industry_counts.map(x => x[0]));
fillSelect("patternFilter", REPORT_DATA.pattern_counts.map(x => x[0]));

// Table filter + sort state
let sortKey = "consecutive_boards";
let sortAsc = false;

function patternPill(p) {
  if (p === "一字板" || p === "早盘秒板") return `<span class="pill pill-up">${esc(p)}</span>`;
  if (p === "T字板" || p === "烂板回封" || p === "分歧回封") return `<span class="pill pill-amber">${esc(p)}</span>`;
  if (p === "尾盘偷袭板") return `<span class="pill pill-purple">${esc(p)}</span>`;
  return `<span class="pill pill-blue">${esc(p)}</span>`;
}

function anomalyPill(stage) {
  if (stage === "已触严重异动") return `<span class="pill pill-up">已触严重异动</span>`;
  if (stage === "强控异动区") return `<span class="pill pill-up">强控异动区</span>`;
  if (stage === "控异动预警") return `<span class="pill pill-amber">控异动预警</span>`;
  if (stage === "普通异动区") return `<span class="pill pill-blue">普通异动区</span>`;
  return `<span class="pill pill-gray">安全区间</span>`;
}

function anomalyMicroBadge(s) {
  const st = s.anomaly_control_stage || "";
  if (st === "已触严重异动") return ` <span class="pill pill-up" style="font-size:10px;padding:1px 5px;" title="${esc(s.anomaly_control_note||'')}">严重异动</span>`;
  if (st === "强控异动区") return ` <span class="pill pill-up" style="font-size:10px;padding:1px 5px;" title="${esc(s.anomaly_control_note||'')}">强控异动</span>`;
  if (st === "控异动预警") return ` <span class="pill pill-amber" style="font-size:10px;padding:1px 5px;" title="${esc(s.anomaly_control_note||'')}">控异动</span>`;
  return "";
}

function maAlignPill(stage) {
  if (stage === "四线合一·刚突破") return `<span class="pill pill-up">四线合一·刚突破</span>`;
  if (stage === "四线合一·紧密粘合") return `<span class="pill pill-purple">四线合一·紧密粘合</span>`;
  if (stage === "三线合一·刚突破") return `<span class="pill pill-blue">三线合一·刚突破</span>`;
  if (stage === "三线合一·紧密粘合") return `<span class="pill pill-amber">三线合一·紧密粘合</span>`;
  return "";
}

function maAlignMicroBadge(s) {
  const st = s.ma_align_stage || "";
  if (st === "四线合一·刚突破") return ` <span class="pill pill-up" style="font-size:10px;padding:1px 5px;" title="${esc(s.ma_align_note||'')}">四线突破</span>`;
  if (st === "四线合一·紧密粘合") return ` <span class="pill pill-purple" style="font-size:10px;padding:1px 5px;" title="${esc(s.ma_align_note||'')}">四线粘合</span>`;
  if (st === "三线合一·刚突破") return ` <span class="pill pill-blue" style="font-size:10px;padding:1px 5px;" title="${esc(s.ma_align_note||'')}">三线突破</span>`;
  if (st === "三线合一·紧密粘合") return ` <span class="pill pill-amber" style="font-size:10px;padding:1px 5px;" title="${esc(s.ma_align_note||'')}">三线粘合</span>`;
  return "";
}

function sealTrendPill(tag) {
  if (!tag) return "";
  if (tag === "🔥持续加单" || tag === "🔄回封加码") return `<span class="pill pill-up" style="font-size:10px;padding:1px 5px;">${esc(tag)}</span>`;
  if (tag === "🔒稳固锁板") return `<span class="pill pill-blue" style="font-size:10px;padding:1px 5px;">${esc(tag)}</span>`;
  if (tag === "⚠️大幅撤单") return `<span class="pill pill-amber" style="font-size:10px;padding:1px 5px;">${esc(tag)}</span>`;
  return `<span class="pill pill-gray" style="font-size:10px;padding:1px 5px;">${esc(tag)}</span>`;
}

function zbDecayPill(tag) {
  if (!tag) return "";
  if (tag.includes("秒炸") || tag.includes("秒开")) return `<span class="pill pill-up" style="font-size:10.5px;">${esc(tag)}</span>`;
  if (tag.includes("撤单") || tag.includes("断崖")) return `<span class="pill pill-amber" style="font-size:10.5px;">${esc(tag)}</span>`;
  if (tag.includes("尾盘")) return `<span class="pill pill-purple" style="font-size:10.5px;">${esc(tag)}</span>`;
  return `<span class="pill pill-blue" style="font-size:10.5px;">${esc(tag)}</span>`;
}

function renderZtTable() {
  const q = document.getElementById("searchInput").value.trim().toLowerCase();
  const tf = document.getElementById("themeFilter").value;
  const indf = document.getElementById("industryFilter").value;
  const pf = document.getElementById("patternFilter").value;
  const bf = document.getElementById("boardFilter").value;
  const af = document.getElementById("anomalyFilter").value;
  const mf = document.getElementById("maAlignFilter").value;
  const stf = (document.getElementById("sealTrendFilter") || {}).value || "";

  let rows = REPORT_DATA.zt_stocks.filter(s => {
    if (tf && s.primary_theme !== tf) return false;
    if (indf && s.industry !== indf) return false;
    if (pf && s.seal_pattern !== pf) return false;
    if (bf === "lianban" && s.consecutive_boards < 2) return false;
    if (bf === "shouban" && s.consecutive_boards >= 2) return false;
    if (af === "alert_all" && !["已触严重异动", "强控异动区", "控异动预警"].includes(s.anomaly_control_stage)) return false;
    if (af && af !== "alert_all" && s.anomaly_control_stage !== af) return false;
    if (mf === "all_hits" && (!s.ma_align_stage || s.ma_align_stage === "未粘合")) return false;
    if (mf === "all_4" && !(s.ma_align_stage || "").startsWith("四线")) return false;
    if (mf === "all_3" && !(s.ma_align_stage || "").startsWith("三线")) return false;
    if (mf && !["all_hits", "all_4", "all_3"].includes(mf) && s.ma_align_stage !== mf) return false;
    if (stf === "add" && !["🔥持续加单", "🔄回封加码"].includes(s.seal_trend_tag)) return false;
    if (stf === "steady" && s.seal_trend_tag !== "🔒稳固锁板") return false;
    if (stf === "drop" && s.seal_trend_tag !== "⚠️大幅撤单") return false;
    if (q) {
      const hay = [s.code, s.name, s.primary_theme, s.industry, s.seal_pattern, s.seal_trend_tag, s.seal_change_note, s.process_summary, s.anomaly_control_stage, s.anomaly_control_note, s.ma_align_stage, s.ma_align_note, ...(s.concepts||[])].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  rows.sort((a, b) => {
    let va = a[sortKey], vb = b[sortKey];
    if (typeof va === "string") return sortAsc ? va.localeCompare(vb) : vb.localeCompare(va);
    return sortAsc ? (va - vb) : (vb - va);
  });

  document.getElementById("filterCount").textContent = `显示 ${rows.length} / ${REPORT_DATA.zt_stocks.length} 只`;
  document.getElementById("ztTbody").innerHTML = rows.map(s => `
    <tr onclick="openStockModal('${s.code}')">
      <td class="center">
        <div style="font-weight:700;">${esc(s.name)}${s.fuyao_hot_rank > 0 ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 5px;">🔥热#' + s.fuyao_hot_rank + '</span>' : ''}${maAlignMicroBadge(s)}${anomalyMicroBadge(s)}${(s.ths_led_boards && s.ths_led_boards.length) ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 5px;" title="同花顺领涨:' + esc(s.ths_led_boards.join('、')) + '">同花顺领涨</span>' : ''}${s.on_lhb ? ' <span class="pill pill-amber" style="font-size:10px;padding:1px 5px;">榜</span>' : ''}${s.breakout_250d ? ' <span class="pill pill-blue" style="font-size:10px;padding:1px 4px;">新高</span>' : ''}${s.unlock_warning ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 5px;">解禁</span>' : ''}${s.reduce_warning ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 5px;">减持</span>' : ''}</div>
        <div style="font-size:11px;color:var(--text-muted);">${esc(s.code)} · ${esc(s.board_type)}${s.industry ? ' · ' + esc(s.industry) : ''}${s.ma_status ? ' · ' + esc(s.ma_status) : ''}</div>
      </td>
      <td class="center">
        <span class="pill ${s.consecutive_boards >= 2 ? 'pill-up' : 'pill-gray'}">${esc(s.zt_stats_label)}</span>
        <div style="font-size:11px;color:var(--text-muted);margin-top:2px;">+${s.pct_chg.toFixed(2)}%</div>
      </td>
      <td>
        <div style="font-weight:600;">${esc(s.primary_theme)}</div>
        <div style="font-size:11px;color:var(--text-muted);">${esc(s.industry)}${s.fuyao_zt_reason ? ' · <span style="color:var(--blue);font-weight:600;">同花顺:' + esc(s.fuyao_zt_reason) + '</span>' : ''}</div>
        <div style="margin-top:2px;">${(s.concepts || []).slice(0, 2).map(c => `<span class="pill pill-blue" style="font-size:10px;padding:1px 4px;margin:1px 2px 0 0;cursor:pointer;" onclick="event.stopPropagation();document.getElementById('searchInput').value='${esc(c)}';renderZtTable();">${esc(c)}</span>`).join("")}</div>
      </td>
      <td class="center">${patternPill(s.seal_pattern)}</td>
      <td class="center spark-cell">${buildSparkline(s)}</td>
      <td class="num ${s.open_pct >= 0 ? 'c-up' : 'c-down'}">${fmtPct(s.open_pct)}</td>
      <td class="num ${s.intraday_low_pct >= 0 ? 'c-up' : 'c-down'}">${fmtPct(s.intraday_low_pct)}</td>
      <td class="center">
        <div style="font-weight:600;">${esc(s.first_seal_time)}</div>
        <div style="font-size:11px;color:var(--text-muted);">末 ${esc(s.last_seal_time)}</div>
      </td>
      <td class="center ${s.break_count >= 2 ? 'c-amber' : ''}" style="font-weight:${s.break_count ? 700 : 400};">
        <div>${s.break_count}次</div>
        ${s.first_break_time ? `<div style="font-size:10.5px;color:var(--amber);font-weight:500;">${esc(s.first_hold_label.replace('后于', '@').replace('开板', ''))}</div>` : '<div style="font-size:10.5px;color:var(--text-muted);">未开板</div>'}
      </td>
      <td class="num">
        <div style="font-weight:700;">${fmtYuan(s.seal_amount)} ${sealTrendPill(s.seal_trend_tag)}</div>
        ${s.initial_seal_amount > 0 ? `<div style="font-size:11px;color:var(--text-muted);">初${fmtYuan(s.initial_seal_amount)} <span class="${(s.seal_change_pct||0) >= 0 ? 'c-up' : 'c-amber'}" style="font-weight:600;">${s.seal_change_pct !== null && s.seal_change_pct !== undefined ? (s.seal_change_pct >= 0 ? '+' : '') + Number(s.seal_change_pct).toFixed(0) + '%' : ''}</span>${s.peak_seal_amount > s.seal_amount * 1.25 ? ' · 峰' + fmtYuan(s.peak_seal_amount) : ''}</div>` : `<div style="font-size:11px;color:var(--text-muted);">占流 ${s.seal_to_mv_pct.toFixed(2)}%</div>`}
      </td>
      <td class="num">
        <div class="${s.main_net_amount >= 0 ? 'c-up' : 'c-down'}" style="font-weight:600;">${s.flow_source === 'sina' ? fmtYuan(s.main_net_amount) : '-'}</div>
        <div style="font-size:11px;color:var(--text-muted);">${s.flow_source === 'sina' ? '5日 ' + fmtYuan(s.main_net_5d) : ''}</div>
      </td>
      <td class="num">
        <div>${fmtYuan(s.turnover_amount)}</div>
        <div style="font-size:11px;color:var(--text-muted);">换 ${s.turnover_rate.toFixed(1)}%</div>
      </td>
      <td class="center">
        <span class="pill ${s.potential_score >= 70 ? 'pill-up' : (s.potential_score >= 55 ? 'pill-blue' : 'pill-gray')}">${Number(s.potential_score||0).toFixed(0)}</span>
      </td>
      <td class="proc-cell">
        <div>${esc(s.process_summary)}</div>
        ${s.seal_change_note ? `<div style="font-size:11px;color:var(--blue);margin-top:3px;">📊 ${esc(s.seal_change_note)}</div>` : ''}
      </td>
    </tr>
  `).join("");
}

["searchInput", "themeFilter", "industryFilter", "patternFilter", "boardFilter", "anomalyFilter", "maAlignFilter", "sealTrendFilter"].forEach(id => {
  const el = document.getElementById(id);
  if (el) { el.addEventListener("input", renderZtTable); el.addEventListener("change", renderZtTable); }
});
document.querySelectorAll("#ztTable th.sortable").forEach(th => {
  th.addEventListener("click", () => {
    const k = th.dataset.key;
    if (sortKey === k) sortAsc = !sortAsc;
    else { sortKey = k; sortAsc = (k === "first_seal_time"); }
    renderZtTable();
  });
});
renderZtTable();

// Render Potential Screening & Capital Flow Tab
function tierPill(t) {
  if (t === "连板核心卡位") return `<span class="pill pill-up">${esc(t)}</span>`;
  if (t === "低位首板抢筹") return `<span class="pill pill-blue">${esc(t)}</span>`;
  if (t === "机构逻辑驱动") return `<span class="pill pill-purple">${esc(t)}</span>`;
  if (t === "高位风向标" || t === "风险警示") return `<span class="pill pill-amber">${esc(t)}</span>`;
  return `<span class="pill pill-gray">${esc(t || '普通观察')}</span>`;
}

function renderAnomalyRadar() {
  const grid = document.getElementById("anomalyRadarGrid");
  if (!grid) return;
  const groups = [
    ["已触严重异动", "已触发10日+100%/30日+200%/10日同向异动次数红线，处于10日重点监控期（防停牌核查）"],
    ["强控异动区", "明日继续涨停将直接触发严重异动，主力大概率需要精准压收盘涨幅控异动"],
    ["控异动预警", "10日/30日偏离已进入深水区或近10日已累计多次普通异动，2日内有触红线压力"],
  ];
  const anyHit = REPORT_DATA.zt_stocks.some(s => ["已触严重异动", "强控异动区", "控异动预警"].includes(s.anomaly_control_stage));
  if (!anyHit) {
    const normList = REPORT_DATA.zt_stocks.filter(s => s.anomaly_control_stage === "普通异动区");
    const normChips = normList.slice(0, 10).map(s => renderStockItem({
      name: s.name,
      badgesHtml: boardPermMicroBadge(s.board_type),
      metricHtml: `<span class="c-up">3日${fmtPct(s.dev_3d_pct)}</span>`,
      sectorHtml: sectorMicroTag(s.industry, s.primary_theme),
      subText: `${s.zt_stats_label} · 异动${s.normal_anomaly_10d_count}/${s.normal_anomaly_10d_limit}次`,
      clickAttr: `onclick="openStockModal('${s.code}')"`,
    })).join("");
    grid.innerHTML = `<div class="theme-card" style="grid-column:1/-1;">
      <div class="theme-head"><div class="theme-name"><span class="pill pill-blue">全市场控异动状态温和</span></div><span class="pill pill-gray">普通异动区 ${normList.length} 只</span></div>
      <div style="font-size:12px;color:var(--text-muted);margin-bottom:${normList.length ? '8px' : '0'};">当日涨停股均未触及严重异动或强控异动阈值（10日+100% / 30日+200% / 10日同向4次或3次）。${normList.length ? '以下为进入普通3日异动区标的：' : ''}</div>
      ${normChips ? `<div class="stock-grid">${normChips}</div>` : ''}
    </div>`;
    return;
  }
  grid.innerHTML = groups.map(([stage, desc]) => {
    const items = REPORT_DATA.zt_stocks
      .filter(s => s.anomaly_control_stage === stage)
      .sort((a, b) => (b.dev_10d_pct - a.dev_10d_pct) || (b.dev_30d_pct - a.dev_30d_pct));
    const chips = items.map(s => {
      const capStr = (s.next_day_safe_gain_pct !== null && s.next_day_safe_gain_pct !== undefined)
        ? `明日安全≤${fmtPct(s.next_day_safe_gain_pct)}`
        : `10日${fmtPct(s.dev_10d_pct)}`;
      return renderStockItem({
        name: s.name,
        badgesHtml: `${boardPermMicroBadge(s.board_type)}<span class="pill pill-gray" style="font-size:10px;padding:1px 5px;">${esc(s.zt_stats_label)}</span>`,
        metricHtml: `<span class="pill ${stage === '控异动预警' ? 'pill-amber' : 'pill-up'}">${esc(capStr)}</span>`,
        sectorHtml: sectorMicroTag(s.industry, s.primary_theme),
        subText: `10日${fmtPct(s.dev_10d_pct)} / 30日${fmtPct(s.dev_30d_pct)} · ${s.normal_anomaly_10d_count}/${s.normal_anomaly_10d_limit}次`,
        clickAttr: `onclick="openStockModal('${s.code}')"`,
        title: s.anomaly_control_note || "",
      });
    }).join("");
    return `<div class="theme-card">
      <div class="theme-head">
        <div class="theme-name">${anomalyPill(stage)} <span class="pill pill-gray">${items.length}只</span></div>
      </div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;">${esc(desc)}</div>
      <div class="stock-list">${chips || '<span style="font-size:11.5px;color:var(--text-muted);">当日无此类标的</span>'}</div>
    </div>`;
  }).join("");
}

function boardPermMicroBadge(bt) {
  if (bt === "科创板") return ` <span class="pill pill-purple" style="font-size:10px;padding:1px 5px;" title="科创板(688/689)需开通科创板交易权限">⚠️科创</span>`;
  if (bt === "创业板") return ` <span class="pill pill-amber" style="font-size:10px;padding:1px 5px;" title="创业板(300/301)需开通创业板交易权限">⚠️创业</span>`;
  if (bt === "北交所") return ` <span class="pill pill-gray" style="font-size:10px;padding:1px 5px;" title="北交所标的需开通北交所交易权限">北交</span>`;
  return "";
}

function renderMaAlignRadar() {
  const grid = document.getElementById("maAlignRadarGrid");
  if (!grid) return;
  const groups = [
    ["四线合一·刚突破", "MA5/10/20/60 前期粘合 + 今日涨停向上突破/一阳穿四线（最强起爆信号）"],
    ["四线合一·紧密粘合", "MA5/10/20/60 当日离散度 ≤ 3.0%，长中短期成本高度一致"],
    ["三线合一·刚突破", "MA5/10/20 前期粘合 + 今日涨停向上突破/一阳穿三线"],
    ["三线合一·紧密粘合", "MA5/10/20 当日离散度 ≤ 3.0%，短中期均线收敛蓄势"],
  ];
  const anyHit = REPORT_DATA.zt_stocks.some(s => s.ma_align_stage && s.ma_align_stage !== "未粘合");
  if (!anyHit) {
    grid.innerHTML = `<div class="theme-card" style="grid-column:1/-1;">
      <div class="theme-head"><div class="theme-name"><span class="pill pill-gray">当日涨停池暂无四线/三线合一标的</span></div></div>
      <div style="font-size:12px;color:var(--text-muted);">当日涨停股均处于均线发散或超跌反抽结构，暂无 MA5/10/20/60 或 MA5/10/20 高度粘合突破标的。</div>
    </div>`;
    return;
  }
  grid.innerHTML = groups.map(([stage, desc]) => {
    const is4 = stage.startsWith("四线");
    const items = REPORT_DATA.zt_stocks
      .filter(s => s.ma_align_stage === stage)
      .sort((a, b) => (is4 ? (a.ma4_spread_pct - b.ma4_spread_pct) : (a.ma3_spread_pct - b.ma3_spread_pct)));
    const chips = items.map(s => {
      const sp = is4 ? s.ma4_spread_pct : s.ma3_spread_pct;
      const preSp = is4 ? s.ma4_pre_min_spread_pct : s.ma3_pre_min_spread_pct;
      const pillCls = stage === "四线合一·刚突破" ? "pill-up" : (stage === "四线合一·紧密粘合" ? "pill-purple" : (stage === "三线合一·刚突破" ? "pill-blue" : "pill-amber"));
      return renderStockItem({
        name: s.name,
        badgesHtml: `${boardPermMicroBadge(s.board_type)}${volSurgeMicroBadge(s.volume_surge_tag)}<span class="pill pill-gray" style="font-size:10px;padding:1px 5px;">${esc(s.zt_stats_label)}</span>`,
        metricHtml: `<span class="pill ${pillCls}">最紧${Number(preSp).toFixed(1)}% · 量${Number(s.vol_ratio_5d || 1).toFixed(1)}x</span>`,
        sectorHtml: sectorMicroTag(s.industry, s.primary_theme),
        subText: `当前离散${Number(sp).toFixed(1)}% · 额${fmtYuan(s.turnover_amount)}`,
        clickAttr: `onclick="openStockModal('${s.code}')"`,
        title: s.ma_align_note || "",
      });
    }).join("");
    return `<div class="theme-card">
      <div class="theme-head">
        <div class="theme-name">${maAlignPill(stage)} <span class="pill pill-gray">${items.length}只</span></div>
      </div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;">${esc(desc)}</div>
      <div class="stock-list">${chips || '<span style="font-size:11.5px;color:var(--text-muted);">当日无此类标的</span>'}</div>
    </div>`;
  }).join("");
}

function renderPotentialTierCards() {
  const tiers = [
    ["连板核心卡位", "2～4连板资金强承接 + 主线共振"],
    ["低位首板抢筹", "首板主力/特大单高占比启动"],
    ["机构逻辑驱动", "龙虎榜机构席位大额净买入"],
    ["高位风向标", "5连板及以上情绪锚（防分歧）"],
    ["风险警示", "主力净流出或拉萨高占比接盘"],
  ];
  const grid = document.getElementById("potentialTierGrid");
  grid.innerHTML = tiers.map(([tierName, desc]) => {
    const items = REPORT_DATA.zt_stocks
      .filter(s => s.potential_tier === tierName)
      .sort((a, b) => (b.potential_score - a.potential_score) || (b.main_net_amount - a.main_net_amount));
    const chips = items.slice(0, 8).map(s => renderStockItem({
      name: s.name,
      badgesHtml: `${boardPermMicroBadge(s.board_type)}<span class="pill pill-gray" style="font-size:10px;padding:1px 5px;">${esc(s.zt_stats_label)}</span>`,
      metricHtml: `<span class="pill ${s.potential_score >= 70 ? 'pill-up' : 'pill-blue'}">${Number(s.potential_score || 0).toFixed(0)}分</span>`,
      sectorHtml: sectorMicroTag(s.industry, s.primary_theme),
      subText: `主力${s.flow_source === 'sina' ? fmtYuan(s.main_net_amount) : '-'} · 封${fmtYuan(s.seal_amount)}`,
      clickAttr: `onclick="openStockModal('${s.code}')"`,
    })).join("");
    return `<div class="theme-card">
      <div class="theme-head">
        <div class="theme-name">${tierPill(tierName)} <span class="pill pill-gray">${items.length}只</span></div>
      </div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;">${esc(desc)}</div>
      <div class="stock-list">${chips || '<span style="font-size:11.5px;color:var(--text-muted);">当日无符合标的</span>'}</div>
    </div>`;
  }).join("");
}

function renderPotentialTable() {
  const q = (document.getElementById("potSearch").value || "").trim().toLowerCase();
  const tf = document.getElementById("potTierFilter").value;
  const sk = document.getElementById("potSortSelect").value;
  let rows = REPORT_DATA.zt_stocks.filter(s => {
    if (tf && s.potential_tier !== tf) return false;
    if (q) {
      const hay = [s.code, s.name, s.primary_theme, s.industry, ...(s.concepts||[]), s.potential_tier, ...(s.potential_highlights||[]), ...(s.potential_risks||[])].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
  rows.sort((a, b) => (b[sk] - a[sk]) || (b.main_net_amount - a.main_net_amount));
  document.getElementById("potFilterCount").textContent = `显示 ${rows.length} / ${REPORT_DATA.zt_stocks.length} 只`;
  document.getElementById("potTbody").innerHTML = rows.map(s => {
    const hiHtml = (s.potential_highlights || []).map(h => `<span class="pill pill-blue" style="margin:1px 2px;">${esc(h)}</span>`).join("");
    const rkHtml = (s.potential_risks || []).map(r => `<span class="pill pill-amber" style="margin:1px 2px;">⚠ ${esc(r)}</span>`).join("");
    const potConPills = (s.concepts || []).slice(0, 3).map(c =>
      `<span class="pill pill-blue" style="font-size:10px;padding:1px 5px;margin:1px 2px 0 0;cursor:pointer;" onclick="event.stopPropagation();document.getElementById('potSearch').value='${esc(c)}';renderPotentialTable();">${esc(c)}</span>`
    ).join("");
    return `<tr onclick="openStockModal('${s.code}')">
      <td class="center"><strong style="font-size:15px;" class="${s.potential_score >= 70 ? 'c-up' : 'c-blue'}">${Number(s.potential_score||0).toFixed(0)}</strong></td>
      <td class="center">${tierPill(s.potential_tier)}</td>
      <td class="center">
        <div style="font-weight:700;">${esc(s.name)}${boardPermMicroBadge(s.board_type)}${maAlignMicroBadge(s)}${anomalyMicroBadge(s)}${s.on_lhb ? ' <span class="pill pill-amber" style="font-size:10px;padding:1px 4px;">榜</span>' : ''}${s.breakout_250d ? ' <span class="pill pill-blue" style="font-size:10px;padding:1px 4px;">新高</span>' : ''}${s.unlock_warning ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 4px;">解禁</span>' : ''}${s.reduce_warning ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 4px;">减持</span>' : ''}</div>
        <div style="font-size:11px;color:var(--text-muted);">${esc(s.code)}${s.industry ? ' · <strong>' + esc(s.industry) + '</strong>' : ''}${s.real_free_mv ? ' · 实流' + fmtYuan(s.real_free_mv) : ''}${s.ma_status ? ' · ' + esc(s.ma_status) : ''}</div>
      </td>
      <td class="center">
        <span class="pill ${s.consecutive_boards >= 2 ? 'pill-up' : 'pill-gray'}">${esc(s.zt_stats_label)}</span>
        <div style="font-size:11px;color:var(--text-muted);margin-top:2px;">${esc(s.seal_pattern)} · ${esc(s.first_seal_time.slice(0,5))}</div>
      </td>
      <td style="min-width:155px;max-width:210px;">
        <div style="font-weight:600;">${esc(s.primary_theme)}</div>
        <div style="font-size:11px;color:var(--text-muted);">${esc(s.industry)}</div>
        <div style="margin-top:2px;">${potConPills}</div>
      </td>
      <td class="num ${s.main_net_amount >= 0 ? 'c-up' : 'c-down'}" style="font-weight:700;">${s.flow_source==='sina' ? fmtYuan(s.main_net_amount) : '-'}</td>
      <td class="num ${s.main_net_pct >= 0 ? 'c-up' : 'c-down'}">${s.flow_source==='sina' ? fmtPct(s.main_net_pct) : '-'}</td>
      <td class="num ${s.super_net_amount >= 0 ? 'c-up' : 'c-down'}">${s.flow_source==='sina' ? fmtYuan(s.super_net_amount) : '-'}</td>
      <td class="num">
        <div class="${s.main_net_5d >= 0 ? 'c-up' : 'c-down'}">${s.flow_source==='sina' ? fmtYuan(s.main_net_5d) : '-'}</div>
        <div style="font-size:11px;color:var(--text-muted);">${s.flow_source==='sina' ? '5日' + s.pos_flow_days_5d + '天净入' : ''}</div>
      </td>
      <td class="num"><div>${fmtYuan(s.seal_amount)}</div><div style="font-size:11px;color:var(--text-muted);">换 ${s.turnover_rate.toFixed(1)}%</div></td>
      <td style="max-width:300px;">${hiHtml}${rkHtml}</td>
    </tr>`;
  }).join("");
}
["potSearch", "potTierFilter", "potSortSelect"].forEach(id => {
  document.getElementById(id).addEventListener("input", renderPotentialTable);
  document.getElementById(id).addEventListener("change", renderPotentialTable);
});
renderAnomalyRadar();
renderMaAlignRadar();
renderPotentialTierCards();
renderPotentialTable();

// Render Full-Market 四线合一 / 三线合一 Tab
function renderMarketMaScanSummary() {
  const meta = REPORT_DATA.market_ma_scan_meta || {};
  const list = REPORT_DATA.market_ma_align_stocks || [];
  const metaEl = document.getElementById("maScanMeta");
  const grid = document.getElementById("marketMaSummaryGrid");
  if (!grid) return;
  if (!meta.enabled && !list.length) {
    grid.innerHTML = `<div class="theme-card" style="grid-column:1/-1;"><div style="font-size:12.5px;color:var(--text-muted);">本次运行未开启全市场四线/三线合一扫描（去掉 --no-market-ma-scan 即可启用）。</div></div>`;
    return;
  }
  const sc = meta.stage_counts || {};
  if (metaEl) {
    metaEl.textContent = `全市场共扫描 ${meta.scanned_count || 0} 只非 ST A 股 ｜ 总命中 ${meta.total_hits || list.length} 只（展示精选 ${list.length} 只，其中明显放量动作 ${meta.volume_surge_count || 0} 只）`;
  }
  const groups = [
    ["四线合一·刚突破", "MA5/10/20/60 粘合后放量阳线突破（含非涨停启动 + 涨停起爆）"],
    ["四线合一·紧密粘合", "MA5/10/20/60 离散度 ≤ 2.5% 极度粘合蓄势（待变盘潜伏池）"],
    ["三线合一·刚突破", "MA5/10/20 粘合后放量阳线突破（短中期启动信号）"],
    ["三线合一·紧密粘合", "MA5/10/20 离散度 ≤ 1.8% 极度粘合蓄势（短线变盘观察池）"],
  ];
  grid.innerHTML = groups.map(([stage, desc]) => {
    const items = list.filter(x => x.ma_align_stage === stage);
    const totalCnt = sc[stage] !== undefined ? sc[stage] : items.length;
    const is4 = stage.startsWith("四线");
    const chips = items.slice(0, 10).map(x => {
      const sp = is4 ? x.ma4_spread_pct : x.ma3_spread_pct;
      const clickAttr = x.is_zt_today ? `onclick="openStockModal('${x.code}')"` : `onclick="document.getElementById('maScanSearch').value='${esc(x.code)}';renderMarketMaScanTable();"`;
      const badges = `${boardPermMicroBadge(x.board_type)}${volSurgeMicroBadge(x.volume_surge_tag)}${x.is_zt_today ? '<span class="pill pill-up" style="font-size:10px;padding:1px 5px;">涨停</span>' : ''}${x.fuyao_hot_rank > 0 ? '<span class="pill pill-up" style="font-size:10px;padding:1px 5px;">🔥热#' + x.fuyao_hot_rank + '</span>' : ''}`;
      return renderStockItem({
        name: x.name,
        badgesHtml: badges,
        metricHtml: `<span class="${x.pct_chg >= 0 ? 'c-up' : 'c-down'}">${fmtPct(x.pct_chg)}</span>`,
        sectorHtml: sectorMicroTag(x.industry, (x.concepts || [])[0] || ""),
        subText: `离散${Number(sp).toFixed(1)}% · 量${Number(x.vol_ratio_5d || 1).toFixed(1)}x · 额${fmtYuan(x.turnover_amount)}`,
        clickAttr,
        title: x.ma_align_note || "",
      });
    }).join("");
    return `<div class="theme-card">
      <div class="theme-head">
        <div class="theme-name">${maAlignPill(stage)} <span class="pill pill-gray">全市场 ${totalCnt} 只</span></div>
      </div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;">${esc(desc)}</div>
      <div class="stock-list">${chips || '<span style="font-size:11.5px;color:var(--text-muted);">当日无符合高质量条件的标的</span>'}</div>
    </div>`;
  }).join("");
}

function volSurgeMicroBadge(tag) {
  if (tag === "巨量起爆") return ` <span class="pill pill-up" style="font-size:10px;padding:1px 5px;">🔥巨量</span>`;
  if (tag === "倍量放量") return ` <span class="pill pill-up" style="font-size:10px;padding:1px 5px;">📈倍量</span>`;
  if (tag === "温和放量") return ` <span class="pill pill-amber" style="font-size:10px;padding:1px 5px;">📶放量</span>`;
  return "";
}

function volSurgePill(tag) {
  if (tag === "巨量起爆") return `<span class="pill pill-up">🔥巨量起爆</span>`;
  if (tag === "倍量放量") return `<span class="pill pill-up">📈倍量放量</span>`;
  if (tag === "温和放量") return `<span class="pill pill-amber">📶温和放量</span>`;
  return `<span style="font-size:11px;color:var(--text-muted);">平量/缩量</span>`;
}

function renderMarketMaScanTable() {
  const q = (document.getElementById("maScanSearch").value || "").trim().toLowerCase();
  const sf = document.getElementById("maScanStageFilter").value;
  const indf = (document.getElementById("maScanIndustryFilter") || {}).value || "";
  const bdf = (document.getElementById("maScanBoardFilter") || {}).value || "";
  const tf = document.getElementById("maScanTypeFilter").value;
  const sk = document.getElementById("maScanSortSelect").value;
  const all = REPORT_DATA.market_ma_align_stocks || [];
  let rows = all.filter(x => {
    if (sf === "all_4" && !(x.ma_align_stage || "").startsWith("四线")) return false;
    if (sf === "all_3" && !(x.ma_align_stage || "").startsWith("三线")) return false;
    if (sf && sf !== "all_4" && sf !== "all_3" && x.ma_align_stage !== sf) return false;
    if (indf && x.industry !== indf) return false;
    if (bdf === "main_only" && x.board_type !== "主板") return false;
    if (bdf === "no_20cm" && (x.board_type === "创业板" || x.board_type === "科创板")) return false;
    if (bdf === "restricted_20cm" && x.board_type !== "创业板" && x.board_type !== "科创板") return false;
    if (bdf && !["main_only", "no_20cm", "restricted_20cm"].includes(bdf) && x.board_type !== bdf) return false;
    if (tf === "vol_surge" && !x.volume_surge_tag) return false;
    if (tf === "vol_heavy" && !["巨量起爆", "倍量放量"].includes(x.volume_surge_tag)) return false;
    if (tf === "non_zt_vol" && (x.is_zt_today || !x.volume_surge_tag)) return false;
    if (tf === "non_zt" && x.is_zt_today) return false;
    if (tf === "zt_only" && !x.is_zt_today) return false;
    if (tf === "pierce" && !x.pierce_lines) return false;
    if (tf === "hot" && !(x.fuyao_hot_rank > 0)) return false;
    if (q) {
      const hay = [x.code, x.name, x.board_type, x.industry, x.sub_industry, x.volume_surge_tag, ...(x.concepts||[]), x.ma_align_stage, x.ma_align_note].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
  rows.sort((a, b) => {
    if (sk === "tightest") {
      const sa = (a.ma_align_stage || "").startsWith("四线") ? a.ma4_spread_pct : a.ma3_spread_pct;
      const sb = (b.ma_align_stage || "").startsWith("四线") ? b.ma4_spread_pct : b.ma3_spread_pct;
      return sa - sb;
    }
    return (b[sk] - a[sk]) || (b.quality_score - a.quality_score);
  });
  document.getElementById("maScanFilterCount").textContent = `显示 ${rows.length} / ${all.length} 只`;
  document.getElementById("maScanTbody").innerHTML = rows.map(x => {
    const is4 = (x.ma_align_stage || "").startsWith("四线");
    const curSp = is4 ? x.ma4_spread_pct : x.ma3_spread_pct;
    const trClick = x.is_zt_today ? `onclick="openStockModal('${x.code}')"` : `style="cursor:default;"`;
    const indLabel = x.industry ? (x.sub_industry ? `${x.industry} · ${x.sub_industry}` : x.industry) : "—";
    const cPills = (x.concepts || []).slice(0, 3).map(c =>
      `<span class="pill pill-blue" style="font-size:10px;padding:1px 5px;margin:1px 2px 0 0;cursor:pointer;" onclick="event.stopPropagation();document.getElementById('maScanSearch').value='${esc(c)}';renderMarketMaScanTable();">${esc(c)}</span>`
    ).join("");
    return `<tr ${trClick}>
      <td class="center"><strong style="font-size:14.5px;" class="${x.quality_score >= 75 ? 'c-up' : 'c-blue'}">${Number(x.quality_score||0).toFixed(0)}</strong></td>
      <td class="center">${maAlignPill(x.ma_align_stage)}</td>
      <td class="center">
        <div style="font-weight:700;">${esc(x.name)}${boardPermMicroBadge(x.board_type)}${volSurgeMicroBadge(x.volume_surge_tag)}${x.is_zt_today ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 4px;">涨停</span>' : ''}${x.fuyao_hot_rank > 0 ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 4px;">🔥热#' + x.fuyao_hot_rank + '</span>' : ''}${x.pierce_lines ? ' <span class="pill pill-blue" style="font-size:10px;padding:1px 4px;">穿线</span>' : ''}</div>
        <div style="font-size:11px;color:var(--text-muted);">${esc(x.code)} · ${esc(x.board_type)}${(x.board_type === '创业板' || x.board_type === '科创板') ? '(需权限)' : ''}</div>
      </td>
      <td style="min-width:165px;max-width:220px;">
        <div style="font-weight:600;font-size:12px;">${esc(indLabel)}</div>
        <div style="margin-top:2px;">${cPills}</div>
      </td>
      <td class="num ${x.pct_chg >= 0 ? 'c-up' : 'c-down'}" style="font-weight:700;">${fmtPct(x.pct_chg)}</td>
      <td class="num">${Number(x.close_price||0).toFixed(2)}</td>
      <td class="center">
        <div style="font-weight:600;">${Number(curSp).toFixed(1)}%</div>
        <div style="font-size:11px;color:var(--text-muted);">前最紧 ${Number(x.pre_min_spread_pct||0).toFixed(1)}%</div>
      </td>
      <td class="center">${x.tight_days_10d}天</td>
      <td class="center">
        <div>${volSurgePill(x.volume_surge_tag)}</div>
        <div style="font-size:11px;color:var(--text-muted);margin-top:2px;">5日 <strong class="${x.vol_ratio_5d >= 2 ? 'c-up' : ''}">${Number(x.vol_ratio_5d||1).toFixed(1)}x</strong> · 昨 ${Number(x.vol_ratio_1d||1).toFixed(1)}x</div>
      </td>
      <td class="num">
        <div>${fmtYuan(x.turnover_amount)}</div>
        <div style="font-size:11px;color:var(--text-muted);">${x.turnover_rate ? '换' + Number(x.turnover_rate).toFixed(1) + '%' : ''}${x.circulating_mv ? ' · 流' + fmtYuan(x.circulating_mv) : ''}</div>
      </td>
      <td class="center" style="font-size:11px;color:var(--text-muted);white-space:nowrap;">${x.ma5}/${x.ma10}/${x.ma20}/${x.ma60||'-'}</td>
      <td class="proc-cell">${esc(x.ma_align_note)}</td>
    </tr>`;
  }).join("");
}
const maIndSel = document.getElementById("maScanIndustryFilter");
if (maIndSel) {
  const indPairs = (REPORT_DATA.market_ma_scan_meta || {}).top_industries || [];
  const seenInd = new Set();
  indPairs.forEach(([ind, cnt]) => {
    if (!ind || seenInd.has(ind)) return;
    seenInd.add(ind);
    const opt = document.createElement("option");
    opt.value = ind; opt.textContent = `${ind} (${cnt}只)`; maIndSel.appendChild(opt);
  });
  (REPORT_DATA.market_ma_align_stocks || []).forEach(x => {
    if (!x.industry || seenInd.has(x.industry)) return;
    seenInd.add(x.industry);
    const opt = document.createElement("option");
    opt.value = x.industry; opt.textContent = x.industry; maIndSel.appendChild(opt);
  });
}
["maScanSearch", "maScanStageFilter", "maScanIndustryFilter", "maScanBoardFilter", "maScanTypeFilter", "maScanSortSelect"].forEach(id => {
  const el = document.getElementById(id);
  if (el) {
    el.addEventListener("input", renderMarketMaScanTable);
    el.addEventListener("change", renderMarketMaScanTable);
  }
});
renderMarketMaScanSummary();
renderMarketMaScanTable();

// Render Weak-Sector Counter-Trend Resisters ('该弱不弱即为强') Tab
function ctTierPill(tier) {
  if (tier === "逆势大涨·领涨突围") return `<span class="pill pill-up">🔥逆势大涨</span>`;
  if (tier === "逆势收红·抗跌走稳") return `<span class="pill pill-blue">💪逆势收红</span>`;
  if (tier === "横盘抗跌·拒绝杀跌") return `<span class="pill pill-purple">🛡️横盘抗跌</span>`;
  return `<span class="pill pill-gray">${esc(tier)}</span>`;
}

function renderCounterTrendSummary() {
  const ct = REPORT_DATA.counter_trend_resisters || {};
  const list = ct.items || [];
  const metaEl = document.getElementById("ctMeta");
  const stripEl = document.getElementById("ctWeakSectorStrip");
  const grid = document.getElementById("ctSummaryGrid");
  if (!grid) return;

  if (!ct.enabled || !list.length) {
    grid.innerHTML = `<div class="theme-card" style="grid-column:1/-1;"><div style="font-size:12.5px;color:var(--text-muted);">${ct.skipped_historical ? '弱势板块实时扫描仅适用于最新收盘交易日，历史回补自动跳过。' : '当日无显著下跌行业板块或暂无满足流动性条件的逆势抗跌标的。'}</div></div>`;
    return;
  }

  const tc = ct.tier_counts || {};
  if (metaEl) {
    metaEl.textContent = `当日弱势下跌板块 ${ct.weak_sector_count || 0} 个（精选展示 ${list.length} 只抗跌标的，其中主力逆势净流入托盘 ${ct.main_inflow_count || 0} 只）`;
  }

  if (stripEl) {
    const pills = (ct.weak_sectors || []).map(ws =>
      `<button type="button" class="mkt-idx-btn" style="color:var(--down);border-color:rgba(22,163,74,0.35);" onclick="document.getElementById('ctSectorFilter').value='${esc(ws.name)}';renderCounterTrendTable();" title="点击仅看「${esc(ws.name)}」板块内的抗跌股">${esc(ws.name)} <strong>${fmtPct(ws.pct_chg)}</strong> (${ws.resister_count}只)</button>`
    ).join("");
    stripEl.innerHTML = `<span style="font-size:11.5px;color:var(--text-muted);align-self:center;font-weight:600;">当日弱势板块（点击筛选）：</span>${pills}<button type="button" class="mkt-idx-btn" onclick="document.getElementById('ctSectorFilter').value='';renderCounterTrendTable();">重置全部</button>`;
  }

  const groups = [
    ["逆势大涨·领涨突围", "所属板块下跌，但个股逆势大涨 ≥+3% 且跑赢板块 ≥+5%（弱市突围真龙）"],
    ["逆势收红·抗跌走稳", "所属板块下跌，个股稳步逆势收红 +0.3%~+3%（筹码强承接）"],
    ["横盘抗跌·拒绝杀跌", "所属板块大跌 ≤-1.6%，但个股保持不变/微震 (-0.8%~+0.3%) 拒绝跟跌（该弱不弱）"],
  ];
  grid.innerHTML = groups.map(([tier, desc]) => {
    const items = list.filter(x => x.tier === tier);
    const totalCnt = tc[tier] !== undefined ? tc[tier] : items.length;
    const cards = items.slice(0, 8).map(x => {
      const clickAttr = x.is_zt_today
        ? `onclick="openStockModal('${x.code}')"`
        : `onclick="document.getElementById('ctSearch').value='${esc(x.code)}';renderCounterTrendTable();"`;
      const mnPill = x.flow_source === "sina" && x.main_net_amount >= 1e7
        ? `<span class="pill pill-up" style="font-size:10px;padding:1px 5px;">主力+${fmtYuan(x.main_net_amount)}</span>`
        : "";
      const badges = `${boardPermMicroBadge(x.board_type)}${mnPill}${x.is_zt_today ? '<span class="pill pill-up" style="font-size:10px;padding:1px 5px;">涨停</span>' : ''}${x.ma_align_stage ? '<span class="pill pill-purple" style="font-size:10px;padding:1px 5px;">' + esc(x.ma_align_stage.slice(0, 4)) + '</span>' : ''}`;
      return renderStockItem({
        name: x.name,
        badgesHtml: badges,
        metricHtml: `<span class="${x.pct_chg >= 0 ? 'c-up' : 'c-down'}">${fmtPct(x.pct_chg)}</span>`,
        sectorHtml: `<span class="si-sec-tag" style="color:var(--down);">${esc(x.weak_sector)} ${fmtPct(x.sector_pct_chg)}</span>${sectorMicroTag(x.industry !== x.weak_sector ? x.industry : '', (x.concepts || [])[0] || '')}`,
        subText: `超额+${Number(x.excess_pct).toFixed(1)}% · 额${fmtYuan(x.turnover_amount)}`,
        clickAttr,
        title: x.resilience_note || "",
      });
    }).join("");
    return `<div class="theme-card">
      <div class="theme-head">
        <div class="theme-name">${ctTierPill(tier)} <span class="pill pill-gray">共 ${totalCnt} 只</span></div>
      </div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;">${esc(desc)}</div>
      <div class="stock-list">${cards || '<span style="font-size:11.5px;color:var(--text-muted);">当日无符合标的</span>'}</div>
    </div>`;
  }).join("");
}

function renderCounterTrendTable() {
  const ct = REPORT_DATA.counter_trend_resisters || {};
  const all = ct.items || [];
  const q = ((document.getElementById("ctSearch") || {}).value || "").trim().toLowerCase();
  const tf = (document.getElementById("ctTierFilter") || {}).value || "";
  const sf = (document.getElementById("ctSectorFilter") || {}).value || "";
  const bf = (document.getElementById("ctBoardFilter") || {}).value || "";
  const ff = (document.getElementById("ctFlowFilter") || {}).value || "";
  const sk = (document.getElementById("ctSortSelect") || {}).value || "resilience_score";

  let rows = all.filter(x => {
    if (tf && x.tier !== tf) return false;
    if (sf && x.weak_sector !== sf) return false;
    if (bf === "main_only" && x.board_type !== "主板") return false;
    if (bf === "no_20cm" && (x.board_type === "创业板" || x.board_type === "科创板")) return false;
    if (bf === "restricted_20cm" && x.board_type !== "创业板" && x.board_type !== "科创板") return false;
    if (bf && !["main_only", "no_20cm", "restricted_20cm"].includes(bf) && x.board_type !== bf) return false;
    if (ff === "main_in" && !(x.main_net_amount > 0)) return false;
    if (ff === "main_big" && !(x.main_net_amount >= 3e7)) return false;
    if (ff === "non_zt" && x.is_zt_today) return false;
    if (ff === "ma_hit" && !x.ma_align_stage) return false;
    if (q) {
      const hay = [x.code, x.name, x.board_type, x.weak_sector, x.industry, x.sub_industry, ...(x.concepts || []), x.tier, x.resilience_note].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  rows.sort((a, b) => (b[sk] - a[sk]) || (b.resilience_score - a.resilience_score));
  const cntEl = document.getElementById("ctFilterCount");
  if (cntEl) cntEl.textContent = `显示 ${rows.length} / ${all.length} 只`;
  const tbody = document.getElementById("ctTbody");
  if (!tbody) return;

  tbody.innerHTML = rows.map(x => {
    const trClick = x.is_zt_today ? `onclick="openStockModal('${x.code}')"` : `style="cursor:default;"`;
    const indLabel = x.industry ? (x.sub_industry ? `${x.industry} · ${x.sub_industry}` : x.industry) : "—";
    const cPills = (x.concepts || []).slice(0, 3).map(c =>
      `<span class="pill pill-blue" style="font-size:10px;padding:1px 5px;margin:1px 2px 0 0;cursor:pointer;" onclick="event.stopPropagation();document.getElementById('ctSearch').value='${esc(c)}';renderCounterTrendTable();">${esc(c)}</span>`
    ).join("");
    return `<tr ${trClick}>
      <td class="center"><strong style="font-size:14.5px;" class="${x.resilience_score >= 70 ? 'c-up' : 'c-blue'}">${Number(x.resilience_score || 0).toFixed(0)}</strong></td>
      <td class="center">${ctTierPill(x.tier)}</td>
      <td class="center">
        <div style="font-weight:700;">${esc(x.name)}${boardPermMicroBadge(x.board_type)}${x.is_zt_today ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 4px;">涨停</span>' : ''}${x.ma_align_stage ? ' <span class="pill pill-purple" style="font-size:10px;padding:1px 4px;">' + esc(x.ma_align_stage.slice(0, 4)) + '</span>' : ''}${x.fuyao_hot_rank > 0 ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 4px;">🔥热#' + x.fuyao_hot_rank + '</span>' : ''}</div>
        <div style="font-size:11px;color:var(--text-muted);">${esc(x.code)} · ${esc(x.board_type)}${(x.board_type === '创业板' || x.board_type === '科创板') ? '(需权限)' : ''}</div>
      </td>
      <td class="center">
        <div style="font-weight:600;">${esc(x.weak_sector)}</div>
        <div class="c-down" style="font-size:11.5px;font-weight:700;">${fmtPct(x.sector_pct_chg)}</div>
      </td>
      <td style="min-width:160px;max-width:215px;">
        <div style="font-weight:600;font-size:12px;">${esc(indLabel)}</div>
        <div style="margin-top:2px;">${cPills}</div>
      </td>
      <td class="num">
        <div class="${x.pct_chg >= 0 ? 'c-up' : 'c-down'}" style="font-weight:700;">${fmtPct(x.pct_chg)}</div>
        <div class="c-up" style="font-size:11px;">超额 +${Number(x.excess_pct).toFixed(2)}%</div>
      </td>
      <td class="num">
        <div class="${x.main_net_amount >= 0 ? 'c-up' : 'c-down'}" style="font-weight:700;">${x.flow_source === 'sina' ? fmtYuan(x.main_net_amount) : '-'}</div>
        <div style="font-size:11px;color:var(--text-muted);">${x.flow_source === 'sina' ? fmtPct(x.main_net_pct) : ''}</div>
      </td>
      <td class="num">
        <div class="${x.main_net_5d >= 0 ? 'c-up' : 'c-down'}">${x.flow_source === 'sina' ? fmtYuan(x.main_net_5d) : '-'}</div>
        <div style="font-size:11px;color:var(--text-muted);">${x.flow_source === 'sina' ? '5日' + x.pos_days_5d + '天净入' : ''}</div>
      </td>
      <td class="num">
        <div>${fmtYuan(x.turnover_amount)}</div>
        <div style="font-size:11px;color:var(--text-muted);">换 ${Number(x.turnover_rate || 0).toFixed(1)}%</div>
      </td>
      <td class="proc-cell">${esc(x.resilience_note)}</td>
    </tr>`;
  }).join("");
}

const ctSecSel = document.getElementById("ctSectorFilter");
if (ctSecSel) {
  ((REPORT_DATA.counter_trend_resisters || {}).weak_sectors || []).forEach(ws => {
    const opt = document.createElement("option");
    opt.value = ws.name;
    opt.textContent = `${ws.name} (${ws.pct_chg.toFixed(2)}% · ${ws.resister_count}只)`;
    ctSecSel.appendChild(opt);
  });
}
["ctSearch", "ctTierFilter", "ctSectorFilter", "ctBoardFilter", "ctFlowFilter", "ctSortSelect"].forEach(id => {
  const el = document.getElementById(id);
  if (el) {
    el.addEventListener("input", renderCounterTrendTable);
    el.addEventListener("change", renderCounterTrendTable);
  }
});
renderCounterTrendSummary();
renderCounterTrendTable();

// Render LHB Table & Famous Hot-Money Style Radar
function hotStyleTypePill(st) {
  if (st === "顶级格局游资") return `<span class="pill pill-up">👑顶级格局</span>`;
  if (st === "龙头接力游资") return `<span class="pill pill-blue">⚡龙头接力</span>`;
  if (st === "一日游警惕") return `<span class="pill pill-amber">🔪一日游警惕</span>`;
  if (st === "量化通道") return `<span class="pill pill-purple">🤖量化通道</span>`;
  if (st === "散户接盘警惕") return `<span class="pill pill-gray" style="color:var(--down);">👥散户警惕</span>`;
  return st ? `<span class="pill pill-gray">${esc(st)}</span>` : "";
}

function seatRoleBadge(role, tag, styleType) {
  const txt = tag || role;
  if (role === "机构") return `<span class="pill pill-purple">${esc(txt)}</span>`;
  if (role === "北向") return `<span class="pill pill-blue">${esc(txt)}</span>`;
  if (role === "知名游资") {
    const cls = styleType === "一日游警惕" ? "pill-amber" : (styleType === "龙头接力游资" ? "pill-blue" : "pill-up");
    return `<span class="pill ${cls}">${esc(txt)}</span>`;
  }
  if (role === "量化") return `<span class="pill pill-purple">${esc(txt)}</span>`;
  if (role === "拉萨散户") return `<span class="pill pill-gray" style="color:var(--down);">${esc(txt)}</span>`;
  return "";
}

function verdictPill(v) {
  if (!v) return "";
  if (v.includes("合力") || v.includes("机构主导") || v.includes("游资主封")) return `<span class="pill pill-up">${esc(v)}</span>`;
  if (v.includes("拉萨") || v.includes("出货") || v.includes("净卖") || v.includes("一日游")) return `<span class="pill pill-amber">${esc(v)}</span>`;
  return `<span class="pill pill-blue">${esc(v)}</span>`;
}

function renderHotMoneyRadarAndCatalog() {
  const radar = REPORT_DATA.lhb_hot_money_radar || [];
  const catalog = REPORT_DATA.lhb_hot_money_catalog || [];
  const metaEl = document.getElementById("hotMoneyMeta");
  const grid = document.getElementById("hotMoneyRadarGrid");
  const catWrap = document.getElementById("hotMoneyCatalogWrap");
  const catGrid = document.getElementById("hotMoneyCatalogGrid");
  const toggleBtn = document.getElementById("hotMoneyCatalogToggleBtn");

  if (toggleBtn && catWrap) {
    toggleBtn.addEventListener("click", () => {
      const hidden = catWrap.classList.toggle("hidden");
      toggleBtn.textContent = hidden ? "📖 展开 A 股知名游资风格全图谱" : "📕 收起游资风格全图谱";
    });
  }

  if (metaEl) {
    const hotCnt = radar.filter(d => d.role === "知名游资").length;
    const quantCnt = radar.filter(d => d.role === "量化").length;
    metaEl.textContent = `今日龙虎榜共识别活跃知名游资 ${hotCnt} 家 / 知名量化通道 ${quantCnt} 家（点击任意游资名可在下方明细表精准筛选）`;
  }

  if (grid) {
    if (!radar.length) {
      grid.innerHTML = `<div class="theme-card" style="grid-column:1/-1;"><div style="font-size:12px;color:var(--text-muted);">当日龙虎榜前五席位中暂未匹配到典型知名游资，可点击右上角查看 A 股知名游资风格全图谱。</div></div>`;
    } else {
      grid.innerHTML = radar.slice(0, 12).map(d => {
        const netCls = d.total_net >= 0 ? "c-up" : "c-down";
        const stockCards = (d.stocks || []).slice(0, 5).map(st => renderStockItem({
          name: st.name,
          badgesHtml: `<span class="pill ${st.side === '买' ? 'pill-up' : (st.side === '卖' ? 'pill-gray' : 'pill-amber')}" style="font-size:10px;padding:1px 5px;${st.side === '卖' ? 'color:var(--down);' : ''}">${esc(st.side)}</span>${st.is_zt_today ? '<span class="pill pill-up" style="font-size:10px;padding:1px 4px;">涨停</span>' : ''}`,
          metricHtml: `<span class="${st.net_amount >= 0 ? 'c-up' : 'c-down'}">${st.net_amount >= 0 ? '+' : ''}${fmtYuan(st.net_amount)}</span>`,
          sectorHtml: sectorMicroTag(st.industry, st.primary_theme),
          subText: fmtPct(st.pct_chg),
          clickAttr: `onclick="openLhbOrStockModal('${st.code}')"`,
        })).join("");
        return `<div class="theme-card" style="${d.style_type === '顶级格局游资' ? 'border-color:rgba(220,38,38,0.35);' : (d.style_type === '一日游警惕' ? 'border-color:rgba(217,119,6,0.4);' : '')}">
          <div class="theme-head">
            <div class="theme-name" style="cursor:pointer;" onclick="document.getElementById('lhbSearch').value='${esc(d.tag)}';renderLhbTable();" title="点击在下方龙虎榜中筛选「${esc(d.tag)}」">
              <span>${esc(d.tag)}</span> ${hotStyleTypePill(d.style_type)}
            </div>
            <span class="${netCls}" style="font-size:12.5px;font-weight:700;white-space:nowrap;">净${d.total_net >= 0 ? '+' : ''}${fmtYuan(d.total_net)}</span>
          </div>
          <div style="font-size:11.5px;color:var(--text);font-weight:600;margin-bottom:3px;">风格：${esc(d.style_short)}</div>
          <div style="font-size:11.5px;color:var(--text-muted);line-height:1.45;margin-bottom:6px;">${esc(d.style_desc)}<div style="color:var(--blue);margin-top:2px;">💡 ${esc(d.next_day_tip)}</div></div>
          <div class="stock-list">${stockCards}</div>
        </div>`;
      }).join("");
    }
  }

  if (catGrid && catalog.length) {
    const groups = [
      ["顶级格局游资", "👑 顶级格局游资（趋势大票 / 主线总龙 / 锁仓溢价高）"],
      ["龙头接力游资", "⚡ 龙头接力 / 连板打板游资（情绪拐点 / 强弱转换）"],
      ["一日游警惕", "🔪 一日游 / 次日易砸盘席位（防核按钮 / 忌无脑接盘）"],
      ["量化通道", "🤖 知名量化 / 极速通道席位（高频做T / 冲高易兑现）"],
      ["散户接盘警惕", "👥 散户大本营席位（高位接盘警示）"],
    ];
    catGrid.innerHTML = groups.map(([stKey, title]) => {
      const members = catalog.filter(c => c.style_type === stKey);
      if (!members.length) return "";
      const rowsHtml = members.map(m => `
        <div class="stock-item static" style="gap:3px;">
          <div class="si-row">
            <div class="si-left"><span class="si-name">${esc(m.tag)}</span><span class="si-sec-tag concept">${esc(m.style_short)}</span></div>
          </div>
          <div style="font-size:11.5px;color:var(--text-muted);line-height:1.45;">${esc(m.style_desc)}</div>
          <div style="font-size:11px;color:var(--blue);">💡 ${esc(m.next_day_tip)}</div>
          <div style="font-size:10.5px;color:var(--text-muted);">代表席位：${esc(m.seats_hint || '')}</div>
        </div>
      `).join("");
      return `<div class="theme-card">
        <div class="theme-head"><div class="theme-name">${esc(title)} <span class="pill pill-gray">${members.length}家</span></div></div>
        <div class="stock-list">${rowsHtml}</div>
      </div>`;
    }).join("");
  }
}

function renderLhbTable() {
  const q = (document.getElementById("lhbSearch").value || "").trim().toLowerCase();
  const f = document.getElementById("lhbFilter").value;
  const rows = (REPORT_DATA.lhb_stocks || []).filter(x => {
    const hps = x.hot_money_profiles || [];
    if (f === "zt" && !x.is_zt_today) return false;
    if (f === "inst_buy" && !(x.inst_net_amount > 0)) return false;
    if (f === "top_hot" && !hps.some(h => h.style_type === "顶级格局游资")) return false;
    if (f === "relay_hot" && !hps.some(h => h.style_type === "龙头接力游资")) return false;
    if (f === "oneday_hot" && !hps.some(h => h.style_type === "一日游警惕")) return false;
    if (f === "hot" && !(x.buy_seats || []).some(s => s.role === "知名游资" || s.role === "量化")) return false;
    if (f === "lasa" && !(x.lasa_buy_ratio_pct >= 30)) return false;
    if (q) {
      const seatNames = [...(x.buy_seats||[]), ...(x.sell_seats||[])].map(s => s.name + " " + s.tag + " " + (s.style_short || "") + " " + (s.style_type || "")).join(" ");
      const hay = [x.code, x.name, x.industry, x.primary_theme, ...(x.concepts||[]), x.chip_verdict, x.lhb_summary, ...(x.reasons||[]), ...(x.seat_tags||[]), seatNames].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
  document.getElementById("lhbFilterCount").textContent = `显示 ${rows.length} / ${(REPORT_DATA.lhb_stocks||[]).length} 只`;
  document.getElementById("lhbTbody").innerHTML = rows.map(x => {
    const lhbConPills = (x.concepts || []).slice(0, 3).map(c =>
      `<span class="pill pill-blue" style="font-size:10px;padding:1px 4px;margin:1px 2px 0 0;cursor:pointer;" onclick="event.stopPropagation();document.getElementById('lhbSearch').value='${esc(c)}';renderLhbTable();">${esc(c)}</span>`
    ).join("");
    const hotPills = (x.hot_money_profiles || []).slice(0, 4).map(h => {
      const cls = h.style_type === "顶级格局游资" ? "pill-up"
        : (h.style_type === "龙头接力游资" ? "pill-blue"
        : (h.style_type === "一日游警惕" ? "pill-amber" : "pill-purple"));
      const tip = `${h.tag}（${h.style_type}·${h.style_short}）：${h.style_desc}｜${h.next_day_tip}`;
      return `<span class="pill ${cls}" style="font-size:10px;padding:1px 5px;margin:1px 3px 2px 0;cursor:pointer;" title="${esc(tip)}" onclick="event.stopPropagation();document.getElementById('lhbSearch').value='${esc(h.tag)}';renderLhbTable();">${esc(h.side)}·${esc(h.tag)}<span style="opacity:0.82;font-weight:400;">[${esc(h.style_short)}]</span></span>`;
    }).join("");
    return `
    <tr onclick="openLhbOrStockModal('${x.code}')">
      <td>
        <div><strong>${esc(x.name)}</strong> <span style="color:var(--text-muted);font-size:11px;">${esc(x.code)}</span></div>
        ${x.industry ? `<div style="font-size:11px;color:var(--text-muted);">${esc(x.industry)}</div>` : ''}
      </td>
      <td style="min-width:140px;max-width:200px;">
        <div style="font-weight:600;font-size:12px;">${esc(x.primary_theme || x.industry || '—')}</div>
        ${x.primary_theme && x.industry && x.primary_theme !== x.industry ? `<div style="font-size:11px;color:var(--text-muted);">${esc(x.industry)}</div>` : ''}
        <div style="margin-top:2px;">${lhbConPills}</div>
      </td>
      <td class="center">${x.is_zt_today ? '<span class="pill pill-up">今日涨停</span>' : '<span class="pill pill-gray">非涨停</span>'}</td>
      <td class="num ${x.pct_chg >= 0 ? 'c-up' : 'c-down'}" style="font-weight:600;">${fmtPct(x.pct_chg)}</td>
      <td class="num ${x.lhb_net_amount >= 0 ? 'c-up' : 'c-down'}" style="font-weight:700;">${fmtYuan(x.lhb_net_amount)}</td>
      <td class="num ${x.inst_net_amount > 0 ? 'c-up' : (x.inst_net_amount < 0 ? 'c-down' : '')}">${(x.buy_seats && x.buy_seats.length) ? fmtYuan(x.inst_net_amount) : '-'}</td>
      <td class="num ${x.north_net_amount > 0 ? 'c-up' : (x.north_net_amount < 0 ? 'c-down' : '')}">${(x.buy_seats && x.buy_seats.length) ? fmtYuan(x.north_net_amount) : '-'}</td>
      <td class="center ${x.lasa_buy_ratio_pct >= 30 ? 'c-amber' : ''}">${(x.buy_seats && x.buy_seats.length) ? x.lasa_buy_ratio_pct.toFixed(0) + '%' : '-'}</td>
      <td class="center">${verdictPill(x.chip_verdict)}</td>
      <td class="proc-cell">
        ${hotPills ? `<div style="margin-bottom:3px;display:flex;flex-wrap:wrap;">${hotPills}</div>` : ''}
        <div>${esc(x.lhb_summary)}</div>
      </td>
      <td style="font-size:11.5px;color:var(--text-muted);max-width:210px;">${esc((x.reasons||[]).join("；"))}</td>
    </tr>
  `;
  }).join("");
}
document.getElementById("lhbSearch").addEventListener("input", renderLhbTable);
document.getElementById("lhbFilter").addEventListener("change", renderLhbTable);
renderHotMoneyRadarAndCatalog();
renderLhbTable();

// Render Secondary Tabs (ZB, DT, Prev ZT)
const zbSummaryEl = document.getElementById("zbDecaySummary");
if (zbSummaryEl) {
  const zbs = REPORT_DATA.zb_stocks || [];
  const cntFast = zbs.filter(z => z.first_hold_sec > 0 && z.first_hold_sec <= 60).length;
  const cntDecay = zbs.filter(z => (z.seal_decay_tag || "").includes("撤单") || (z.seal_decay_tag || "").includes("断崖")).length;
  const cntLate = zbs.filter(z => (z.seal_decay_tag || "").includes("尾盘")).length;
  const maxInit = Math.max(0, ...zbs.map(z => z.initial_seal_amount || 0));
  zbSummaryEl.innerHTML = `
    <span class="pill pill-up">⚡ 秒炸(&lt;1分钟) ${cntFast} 只</span>
    <span class="pill pill-amber">📉 阶梯撤单/冲高断崖 ${cntDecay} 只</span>
    <span class="pill pill-purple">⏰ 尾盘炸板 ${cntLate} 只</span>
    ${maxInit > 0 ? `<span class="pill pill-gray">最大初始封单 ${fmtYuan(maxInit)}</span>` : ''}
  `;
}

document.getElementById("zbTbody").innerHTML = REPORT_DATA.zb_stocks.map(z => {
  const tlTip = (z.seal_timeline || []).map(ev => ev.label).join(" ｜ ");
  const handsTxt = z.initial_seal_hands >= 10000 ? (z.initial_seal_hands / 10000).toFixed(1) + "万手" : (z.initial_seal_hands ? z.initial_seal_hands + "手" : "");
  return `
  <tr style="cursor:default;" title="${esc(tlTip)}">
    <td>
      <div><strong>${esc(z.name)}</strong> <span style="color:var(--text-muted);font-size:11px;">${esc(z.code)}</span></div>
      <div style="font-size:11px;color:var(--text-muted);">首封 ${esc(z.first_seal_time)} · ${esc(z.zt_stats || '0/0')}</div>
    </td>
    <td><span class="pill pill-gray">${esc(z.industry || '其他')}</span></td>
    <td class="num">
      <div style="font-weight:700;">${z.initial_seal_amount > 0 ? fmtYuan(z.initial_seal_amount) : '—'}</div>
      <div style="font-size:11px;color:var(--text-muted);">${handsTxt}${z.peak_seal_amount > z.initial_seal_amount * 1.15 ? ' · 峰' + fmtYuan(z.peak_seal_amount) : ''}</div>
    </td>
    <td style="min-width:190px;max-width:270px;">
      <div>${zbDecayPill(z.seal_decay_tag)}</div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-top:3px;font-variant-numeric:tabular-nums;">${esc(z.seal_trajectory || '—')}</div>
    </td>
    <td class="center">
      <div style="font-weight:700;" class="${(z.first_hold_sec > 0 && z.first_hold_sec <= 60) ? 'c-up' : 'c-amber'}">${esc(z.first_hold_label || '—')}</div>
      <div style="font-size:11px;color:var(--text-muted);">${z.first_break_time ? '首炸 ' + esc(z.first_break_time.slice(0, 5)) : ''}${z.total_hold_label && z.break_count > 1 ? ' · 累计' + esc(z.total_hold_label) : ''}</div>
    </td>
    <td class="num ${z.pct_chg >= 0 ? 'c-up' : 'c-down'}" style="font-weight:700;">
      <div>${fmtPct(z.pct_chg)}</div>
      <div style="font-size:11px;color:var(--text-muted);font-weight:400;">${z.close_price.toFixed(2)}/${z.limit_up_price.toFixed(2)}</div>
    </td>
    <td class="center c-amber" style="font-weight:700;">${z.break_count}次</td>
    <td class="num">${z.amplitude.toFixed(2)}%</td>
    <td class="num">
      <div>${fmtYuan(z.turnover_amount)}</div>
      <div style="font-size:11px;color:var(--text-muted);">换 ${z.turnover_rate.toFixed(1)}%</div>
    </td>
  </tr>
`;
}).join("");

document.getElementById("dtTbody").innerHTML = REPORT_DATA.dt_stocks.map(d => `
  <tr style="cursor:default;">
    <td><strong>${esc(d.name)}</strong> <span style="color:var(--text-muted);font-size:11px;">${esc(d.code)}</span></td>
    <td><span class="pill pill-gray">${esc(d.industry || '其他')}</span></td>
    <td class="num c-down" style="font-weight:600;">${fmtPct(d.pct_chg)}</td>
    <td class="num">${d.close_price.toFixed(2)}</td>
    <td class="center"><span class="pill ${d.consecutive_dt >= 2 ? 'pill-up' : 'pill-gray'}">${d.consecutive_dt}连跌停</span></td>
    <td class="center">${d.open_count}</td>
    <td class="center">${esc(d.last_seal_time)}</td>
    <td class="num">${fmtYuan(d.seal_amount)}</td>
    <td class="num">${fmtYuan(d.turnover_amount)}</td>
    <td class="num">${d.turnover_rate.toFixed(1)}%</td>
  </tr>
`).join("");

document.getElementById("prevTbody").innerHTML = REPORT_DATA.prev_zt_stocks.map(p => {
  const ztRef = stockByCode[p.code];
  const clickAttr = ztRef ? `onclick="openStockModal('${p.code}')"` : `style="cursor:default;"`;
  return `
  <tr ${clickAttr}>
    <td><strong>${esc(p.name)}</strong> <span style="color:var(--text-muted);font-size:11px;">${esc(p.code)}</span></td>
    <td><span class="pill pill-gray">${esc(p.industry || '其他')}</span>${ztRef && ztRef.primary_theme ? ' <span class="pill pill-blue" style="font-size:10.5px;">' + esc(ztRef.primary_theme) + '</span>' : ''}</td>
    <td class="center">${p.yesterday_boards}板</td>
    <td class="center">${esc(p.yesterday_seal_time)}</td>
    <td class="num ${p.pct_chg >= 0 ? 'c-up' : 'c-down'}" style="font-weight:600;">${fmtPct(p.pct_chg)}</td>
    <td class="center">${p.promoted_today ? '<span class="pill pill-up">晋级成功</span>' : '<span class="pill pill-gray">断板</span>'}</td>
    <td class="num">${fmtYuan(p.turnover_amount)}</td>
    <td class="num">${p.turnover_rate.toFixed(1)}%</td>
    <td class="center">${esc(p.zt_stats)}</td>
  </tr>
`;
}).join("");

// Modal & Interactive 1-Min SVG Chart
const modal = document.getElementById("detailModal");
document.getElementById("modalCloseBtn").addEventListener("click", () => modal.classList.remove("open"));
modal.addEventListener("click", (e) => { if (e.target === modal) modal.classList.remove("open"); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") modal.classList.remove("open"); });

function fillLhbModalSection(lhbItem) {
  const sec = document.getElementById("mLhbSection");
  if (!lhbItem || (!(lhbItem.buy_seats||[]).length && !(lhbItem.sell_seats||[]).length)) {
    sec.classList.add("hidden");
    return;
  }
  sec.classList.remove("hidden");
  document.getElementById("mLhbMeta").textContent = (lhbItem.reasons || []).join(" ｜ ");
  document.getElementById("mLhbSummary").innerHTML = `<strong>筹码定性：${esc(lhbItem.chip_verdict)}</strong> — ${esc(lhbItem.lhb_summary)}`;
  document.getElementById("mLhbBuyBody").innerHTML = (lhbItem.buy_seats || []).map(st => `
    <tr style="cursor:default;">
      <td>
        <div>${esc(st.name)} ${seatRoleBadge(st.role, st.tag, st.style_type)}${st.style_short ? ` <span class="si-sec-tag concept" style="font-size:10px;">${esc(st.style_short)}</span>` : ''}</div>
        ${st.style_desc ? `<div style="font-size:10.5px;color:var(--text-muted);margin-top:2px;">${esc(st.style_desc)}</div>` : ''}
      </td>
      <td class="num c-up">${fmtYuan(st.buy_amount)}</td>
      <td class="num ${st.net_amount >= 0 ? 'c-up' : 'c-down'}">${fmtYuan(st.net_amount)}</td>
    </tr>
  `).join("");
  document.getElementById("mLhbSellBody").innerHTML = (lhbItem.sell_seats || []).map(st => `
    <tr style="cursor:default;">
      <td>
        <div>${esc(st.name)} ${seatRoleBadge(st.role, st.tag, st.style_type)}${st.style_short ? ` <span class="si-sec-tag concept" style="font-size:10px;">${esc(st.style_short)}</span>` : ''}</div>
        ${st.style_desc ? `<div style="font-size:10.5px;color:var(--text-muted);margin-top:2px;">${esc(st.style_desc)}</div>` : ''}
      </td>
      <td class="num c-down">${fmtYuan(st.sell_amount)}</td>
      <td class="num ${st.net_amount >= 0 ? 'c-up' : 'c-down'}">${fmtYuan(st.net_amount)}</td>
    </tr>
  `).join("");
}

function openLhbOrStockModal(code) {
  if (stockByCode[code]) { openStockModal(code); return; }
  const x = lhbByCode[code];
  if (!x) return;
  document.getElementById("mTitle").textContent = `${x.name}（${x.code}）`;
  document.getElementById("mBadges").innerHTML = `<span class="pill pill-amber">龙虎榜</span> ${x.industry ? '<span class="pill pill-gray">' + esc(x.industry) + '</span> ' : ''}${verdictPill(x.chip_verdict)}`;
  document.getElementById("mSub").textContent = `${x.industry ? '所属行业：' + x.industry + ' ｜ ' : ''}收盘 ${x.close_price.toFixed(2)}（${fmtPct(x.pct_chg)}）｜ 换手 ${x.turnover_rate.toFixed(1)}% ｜ 东财解读：${x.em_explain || '-'}`;
  document.getElementById("mSummary").innerHTML = `<strong>龙虎榜资金摘要：</strong>${esc(x.lhb_summary)}`;
  const kpis = [
    ["龙虎榜净买", fmtYuan(x.lhb_net_amount), x.lhb_net_amount >= 0 ? "c-up" : "c-down"],
    ["龙虎榜买入", fmtYuan(x.lhb_buy_amount), "c-up"],
    ["龙虎榜卖出", fmtYuan(x.lhb_sell_amount), "c-down"],
    ["龙虎榜成交占比", x.lhb_deal_ratio_pct.toFixed(1) + "%", "c-blue"],
    ["机构净买", fmtYuan(x.inst_net_amount), x.inst_net_amount >= 0 ? "c-up" : "c-down"],
    ["北向净买", fmtYuan(x.north_net_amount), x.north_net_amount >= 0 ? "c-up" : "c-down"],
  ];
  document.getElementById("mKpis").innerHTML = kpis.map(([l, v, cls]) =>
    `<div class="dk-box"><div class="l">${l}</div><div class="v ${cls}">${esc(v)}</div></div>`
  ).join("");
  document.getElementById("mChartTitle").textContent = "非涨停上榜股（未拉取分钟分时）";
  document.getElementById("mChartSvgWrap").innerHTML = `<div style="padding:20px;text-align:center;color:var(--text-muted);font-size:12px;">该标的当日未封死涨停，下方为完整龙虎榜买卖前五席位拆解</div>`;
  fillLhbModalSection(x);
  document.getElementById("mShareholderSection").classList.add("hidden");
  document.getElementById("mTechFinSection").classList.add("hidden");
  document.getElementById("mConcepts").innerHTML = (x.concepts && x.concepts.length)
    ? x.concepts.map(c => `<span class="concept-tag">${esc(c)}</span>`).join("")
    : `<span style="color:var(--text-muted);font-size:12px;">—</span>`;
  document.getElementById("mBiz").textContent = (x.reasons || []).join("；") || "—";
  modal.classList.add("open");
}

function fillShareholderSection(s) {
  const sec = document.getElementById("mShareholderSection");
  if (!s || (!(s.top_holders||[]).length && !s.holder_num)) {
    sec.classList.add("hidden");
    return;
  }
  sec.classList.remove("hidden");
  document.getElementById("mShMeta").textContent =
    `股东报告期：${s.holder_report_date || '-'} ｜ 实际控制人：${s.actual_controller || '-'}`;

  const banner = document.getElementById("mUnlockBanner");
  if (s.upcoming_unlock_date) {
    banner.classList.remove("hidden");
    banner.style.background = s.unlock_warning ? "var(--up-soft)" : "var(--amber-soft)";
    banner.style.borderLeftColor = s.unlock_warning ? "var(--up)" : "var(--amber)";
    banner.style.color = s.unlock_warning ? "var(--up)" : "var(--amber)";
    banner.innerHTML = `<strong>${s.unlock_warning ? '⚠️ 限售解禁高危预警：' : 'ℹ️ 近期解禁提示：'}</strong>将于 <strong>${esc(s.upcoming_unlock_date)}</strong>（${s.upcoming_unlock_days}天后）解禁占总股本 <strong>${Number(s.upcoming_unlock_ratio_pct||0).toFixed(2)}%</strong>（${esc(s.upcoming_unlock_type || '限售股份')}）`;
  } else {
    banner.classList.add("hidden");
  }

  const chgColor = s.holder_num_chg_pct <= -5 ? "c-up" : (s.holder_num_chg_pct >= 15 ? "c-amber" : "");
  const shKpis = [
    ["真实自由流通盘", `${fmtYuan(s.real_free_mv)} (封单占${Number(s.seal_to_real_mv_pct||0).toFixed(1)}%)`, "c-blue"],
    ["前十大 / ≥5%大股东", `${Number(s.top10_free_ratio_pct||0).toFixed(1)}% / ${Number(s.major5_free_ratio_pct||0).toFixed(1)}%`, ""],
    ["机构合计 / 专业机构", `${Number(s.inst_total_ratio_pct||0).toFixed(1)}% / ${Number(s.pro_inst_ratio_pct||0).toFixed(1)}%`, ""],
    ["股东户数 / 变动", s.holder_num ? `${(s.holder_num/10000).toFixed(2)}万户 (${fmtPct(s.holder_num_chg_pct)})` : "-", chgColor],
    ["筹码集中度", `${s.hold_focus || '-'} (${s.holder_num_date || ''})`, ""],
  ];
  document.getElementById("mShKpis").innerHTML = shKpis.map(([l, v, cls]) =>
    `<div class="dk-box"><div class="l">${l}</div><div class="v ${cls}" style="font-size:13.5px;">${esc(v)}</div></div>`
  ).join("");

  document.getElementById("mTopHoldersBody").innerHTML = (s.top_holders || []).map(h => {
    const chgCls = h.change_label.includes("新进") || h.change_label.includes("增持") ? "c-up" : (h.change_label.includes("减持") ? "c-down" : "");
    return `<tr style="cursor:default;">
      <td class="center">${h.rank}</td>
      <td>${esc(h.name)}</td>
      <td class="center"><span class="pill pill-gray">${esc(h.holder_type || '-')}</span></td>
      <td class="num" style="font-weight:600;">${Number(h.hold_ratio_pct||0).toFixed(2)}%</td>
      <td class="center ${chgCls}">${esc(h.change_label)}</td>
    </tr>`;
  }).join("");
}

function fillTechFinSection(s) {
  const sec = document.getElementById("mTechFinSection");
  if (!s || (!s.ma_status && !s.fin_report_type && !s.is_margin_target && !(s.ann_highlights||[]).length && !s.anomaly_control_stage)) {
    sec.classList.add("hidden");
    return;
  }
  sec.classList.remove("hidden");
  document.getElementById("mTfMeta").textContent =
    `控异动基准：${s.anomaly_benchmark || '-'} ｜ 财报期：${s.fin_report_type || '-'} ｜ ${s.is_margin_target ? '两融标的' : '非两融标的'}`;

  const ab = document.getElementById("mAnnAlertBanner");
  const alerts = [];
  if (s.reduce_warning) alerts.push("近期发布减持计划/监管利空公告，注意接力风险");
  if (alerts.length) {
    ab.classList.remove("hidden");
    ab.innerHTML = `<strong>⚠️ 公告风控预警：</strong>` + esc(alerts.join("；"));
  } else {
    ab.classList.add("hidden");
  }

  const anomBox = document.getElementById("mAnomalyBox");
  if (s.anomaly_control_stage) {
    anomBox.classList.remove("hidden");
    const isRed = s.anomaly_control_stage === "已触严重异动" || s.anomaly_control_stage === "强控异动区";
    const isAmb = s.anomaly_control_stage === "控异动预警";
    anomBox.style.background = isRed ? "var(--up-soft)" : (isAmb ? "var(--amber-soft)" : "var(--blue-soft)");
    anomBox.style.borderLeftColor = isRed ? "var(--up)" : (isAmb ? "var(--amber)" : "var(--blue)");
    const capHtml = (s.next_day_safe_gain_pct !== null && s.next_day_safe_gain_pct !== undefined)
      ? ` ｜ <strong>明日压异动涨幅上限：${fmtPct(s.next_day_safe_gain_pct)}</strong>${s.next_day_zt_triggers_severe ? '（明日若再涨停将触发严重异动）' : ''}`
      : "";
    anomBox.innerHTML = `<strong>🚦 控异动阶段：${esc(s.anomaly_control_stage)}</strong>${capHtml}<div style="margin-top:3px;font-size:12px;">${esc(s.anomaly_control_note || '')}</div>`;
  } else {
    anomBox.classList.add("hidden");
  }

  const maBox = document.getElementById("mMaAlignBox");
  if (s.ma_align_stage && s.ma_align_stage !== "未粘合") {
    maBox.classList.remove("hidden");
    const is4 = s.ma_align_stage.startsWith("四线");
    maBox.style.background = is4 ? "var(--up-soft)" : "var(--blue-soft)";
    maBox.style.borderLeftColor = is4 ? "var(--up)" : "var(--blue)";
    maBox.innerHTML = `<strong>🧲 均线合一信号：${esc(s.ma_align_stage)}</strong> ｜ MA5=${s.ma5||'-'} / MA10=${s.ma10||'-'} / MA20=${s.ma20||'-'} / MA60=${s.ma60||'-'}<div style="margin-top:3px;font-size:12px;">${esc(s.ma_align_note || '')}</div>`;
  } else {
    maBox.classList.add("hidden");
  }

  const posTxt = s.breakout_250d ? "创250日新高" : (s.breakout_60d ? "突破60日新高" : `距年高 ${Number(s.drawdown_250d_pct||0).toFixed(1)}%`);
  const fmtOpt = (v, suf="%") => (v === null || v === undefined) ? "-" : (Number(v) >= 0 && suf==="%" ? "+" : "") + Number(v).toFixed(1) + suf;
  const anomColor = (s.anomaly_control_stage === "已触严重异动" || s.anomaly_control_stage === "强控异动区") ? "c-up" : (s.anomaly_control_stage === "控异动预警" ? "c-amber" : "");
  const maSpTxt = (s.ma3_spread_pct < 500 ? `${Number(s.ma3_spread_pct).toFixed(1)}%` : "-") + " / " + (s.ma4_spread_pct < 500 ? `${Number(s.ma4_spread_pct).toFixed(1)}%` : "-");
  const kpis = [
    ["3日 / 10日 / 30日偏离", `${fmtPct(s.dev_3d_pct||0)} / ${fmtPct(s.dev_10d_pct||0)} / ${fmtPct(s.dev_30d_pct||0)}`, anomColor],
    ["10日普通异动 / 明日上限", `${s.normal_anomaly_10d_count||0}/${s.normal_anomaly_10d_limit||4}次 · ${(s.next_day_safe_gain_pct!==null&&s.next_day_safe_gain_pct!==undefined)?fmtPct(s.next_day_safe_gain_pct):'—'}`, anomColor],
    ["三线 / 四线离散度", `${maSpTxt} · 量比${Number(s.vol_ratio_5d||1).toFixed(1)}x`, (s.ma_align_stage && s.ma_align_stage !== "未粘合") ? "c-up" : ""],
    ["均线 / 突破", `${s.ma_status || '-'} · ${posTxt}`, s.breakout_250d ? "c-up" : (s.ma_status === "空头反抽" ? "c-amber" : "")],
    ["融资净买 / 余额", s.is_margin_target ? `${fmtYuan(s.margin_net_buy)} / ${fmtYuan(s.margin_balance)}` : "非两融", s.margin_net_buy > 0 ? "c-up" : (s.margin_net_buy < 0 ? "c-down" : "")],
    ["营收 / 净利同比", `${fmtOpt(s.revenue_yoy_pct)} / ${fmtOpt(s.profit_yoy_pct)}`, s.is_loss_making ? "c-down" : ((s.profit_yoy_pct||0) >= 30 ? "c-up" : "")],
    ["PE-TTM / PB / ROE", `${s.pe_ttm ?? '-'} / ${s.pb ?? '-'} / ${s.roe_pct !== null && s.roe_pct !== undefined ? s.roe_pct + '%' : '-'}`, s.is_loss_making ? "c-amber" : ""],
  ];
  document.getElementById("mTfKpis").innerHTML = kpis.map(([l, v, cls]) =>
    `<div class="dk-box"><div class="l">${l}</div><div class="v ${cls}" style="font-size:13px;">${esc(v)}</div></div>`
  ).join("");

  const tagPills = (s.ann_tags || []).map(t => {
    const cls = (t === "减持计划" || t === "监管问询" || t === "严重异动") ? "pill-up" : ((t === "并购重组" || t === "回购增持" || t === "业绩催化") ? "pill-blue" : "pill-gray");
    return `<span class="pill ${cls}" style="margin-right:4px;">${esc(t)}</span>`;
  }).join("");
  const annLines = (s.ann_highlights || []).map(a => `<div>• ${esc(a)}</div>`).join("");
  document.getElementById("mAnnList").innerHTML = (tagPills || annLines)
    ? `<div style="margin-bottom:4px;">${tagPills}</div>${annLines}`
    : `<span>近 15 日无重大减持/重组/异动类公告</span>`;
}

function openStockModal(code) {
  const s = stockByCode[code];
  if (!s) return;
  document.getElementById("mTitle").textContent = `${s.name}（${s.code}）`;
  document.getElementById("mBadges").innerHTML = `
    <span class="pill pill-up">${esc(s.zt_stats_label)}</span>
    <span class="pill pill-blue">${esc(s.primary_theme)}</span>
    ${patternPill(s.seal_pattern)}
    ${tierPill(s.potential_tier)}
    <span class="pill pill-up">潜力分 ${Number(s.potential_score||0).toFixed(0)}</span>
    ${s.ma_align_stage && s.ma_align_stage !== "未粘合" ? maAlignPill(s.ma_align_stage) : ''}
    ${s.fuyao_hot_rank > 0 ? `<span class="pill pill-up">🔥同花顺热榜#${s.fuyao_hot_rank}</span>` : ''}
    ${(s.ths_led_boards && s.ths_led_boards.length) ? `<span class="pill pill-up">同花顺领涨:${esc(s.ths_led_boards[0])}</span>` : ''}
    ${s.anomaly_control_stage && s.anomaly_control_stage !== "安全区间" ? anomalyPill(s.anomaly_control_stage) : ''}
    ${s.on_lhb ? verdictPill(s.lhb_verdict) : ''}
  `;
  document.getElementById("mSub").textContent =
    `${s.market} · ${s.board_type} ｜ 所属行业：${s.industry} ｜ 昨收 ${s.pre_close.toFixed(2)} → 收盘 ${s.close_price.toFixed(2)}（+${s.pct_chg.toFixed(2)}%）`;
  const hiTxt = (s.potential_highlights||[]).join(" · ");
  const rkTxt = (s.potential_risks||[]).join(" · ");
  const tlHtml = (s.seal_timeline && s.seal_timeline.length)
    ? `<div style="margin-top:6px;font-size:11.5px;display:flex;gap:5px;flex-wrap:wrap;align-items:center;"><strong>封单时间轴：</strong>${s.seal_timeline.map(ev => `<span class="pill ${ev.type === 'open' ? 'pill-amber' : (ev.type === 'close' ? 'pill-blue' : 'pill-up')}" style="font-size:10.5px;">${esc(ev.label)}</span>`).join("→")}</div>`
    : "";
  document.getElementById("mSummary").innerHTML =
    `<strong>涨停过程复盘：</strong>${esc(s.process_summary)}` +
    (s.seal_change_note ? `<div style="margin-top:4px;font-size:12px;"><strong>封单变化检测：</strong>${sealTrendPill(s.seal_trend_tag)} ${esc(s.seal_change_note)}</div>` : "") +
    tlHtml +
    (s.fuyao_zt_reason ? `<div style="margin-top:4px;font-size:12px;"><strong>同花顺官方涨停归因：</strong><span class="c-blue" style="font-weight:600;">${esc(s.fuyao_zt_reason)}</span>${s.fuyao_max_seal_money > 0 ? ' ｜ 盘中峰值封单 <strong>' + fmtYuan(s.fuyao_max_seal_money) + '</strong>' : ''}</div>` : "") +
    (hiTxt ? `<div style="margin-top:5px;font-size:12px;"><strong>多因子亮点：</strong>${esc(hiTxt)}${rkTxt ? ' ｜ <span class="c-amber"><strong>风控提示：</strong>' + esc(rkTxt) + '</span>' : ''}</div>` : "");

  const kpis = [
    ["开盘竞价", fmtPct(s.open_pct), s.open_pct >= 0 ? "c-up" : "c-down"],
    ["盘中最低", fmtPct(s.intraday_low_pct), s.intraday_low_pct >= 0 ? "c-up" : "c-down"],
    ["首次 / 末封", `${s.first_seal_time.slice(0,5)} / ${s.last_seal_time.slice(0,5)}`, "c-up"],
    ["炸板次数", s.break_count + " 次", s.break_count >= 2 ? "c-amber" : ""],
    ["主力净流入", s.flow_source==='sina' ? `${fmtYuan(s.main_net_amount)} (${fmtPct(s.main_net_pct)})` : "-", s.main_net_amount >= 0 ? "c-up" : "c-down"],
    ["特大单 / 5日主力", s.flow_source==='sina' ? `${fmtYuan(s.super_net_amount)} / ${fmtYuan(s.main_net_5d)}` : "-", s.main_net_5d >= 0 ? "c-up" : "c-down"],
    ["收盘封单", fmtYuan(s.seal_amount) + ` (${s.seal_to_mv_pct.toFixed(2)}%)`, "c-blue"],
    ["成交 / 换手", fmtYuan(s.turnover_amount) + ` (${s.turnover_rate.toFixed(1)}%)`, ""],
  ];
  document.getElementById("mKpis").innerHTML = kpis.map(([l, v, cls]) =>
    `<div class="dk-box"><div class="l">${l}</div><div class="v ${cls}">${esc(v)}</div></div>`
  ).join("");

  document.getElementById("mChartTitle").textContent =
    `当日分时涨停轨迹（数据源：${s.intraday_source || '无'}，共 ${(s.intraday_bars||[]).length} 个分钟节点）`;
  renderDetailIntradayChart(s);
  fillLhbModalSection(lhbByCode[code]);
  fillShareholderSection(s);
  fillTechFinSection(s);

  document.getElementById("mConcepts").innerHTML = (s.concepts && s.concepts.length)
    ? s.concepts.map(c => `<span class="concept-tag" onclick="filterByConcept('${esc(c)}')">${esc(c)}</span>`).join("")
    : `<span style="color:var(--text-muted);font-size:12px;">暂无概念标签</span>`;
  document.getElementById("mBiz").textContent = s.main_business || "暂无主营业务简介";

  modal.classList.add("open");
}

function filterByConcept(concept) {
  modal.classList.remove("open");
  document.querySelector('.tab-btn[data-tab="zt-table"]').click();
  document.getElementById("themeFilter").value = "";
  document.getElementById("industryFilter").value = "";
  document.getElementById("patternFilter").value = "";
  document.getElementById("boardFilter").value = "";
  document.getElementById("anomalyFilter").value = "";
  document.getElementById("maAlignFilter").value = "";
  document.getElementById("searchInput").value = concept;
  renderZtTable();
}

function renderDetailIntradayChart(s) {
  const wrap = document.getElementById("mChartSvgWrap");
  const tooltip = document.getElementById("chartTooltip");
  const bars = s.intraday_bars || [];
  if (bars.length < 2) {
    wrap.innerHTML = `<div style="padding:36px;text-align:center;color:var(--text-muted);">当前日期暂无可用分钟级分时数据</div>`;
    return;
  }

  const W = 840, H = 260, pL = 52, pR = 54, pT = 16, pB = 26;
  const priceH = 162, volTop = pT + priceH + 14, volH = H - volTop - pB;
  const plotW = W - pL - pR;

  const prices = bars.flatMap(b => [b.close, b.avg_price || b.close]);
  prices.push(s.pre_close, s.limit_up_price);
  const minP = Math.min(...prices);
  const maxP = Math.max(...prices);
  const padP = Math.max((maxP - minP) * 0.08, s.pre_close * 0.005);
  const yMin = minP - padP, yMax = maxP + padP;
  const maxVol = Math.max(1, ...bars.map(b => b.volume));

  const xAt = (i) => pL + (i / (bars.length - 1)) * plotW;
  const yPrice = (p) => pT + (1 - (p - yMin) / (yMax - yMin)) * priceH;
  const yVol = (v) => volTop + volH - (v / maxVol) * volH;

  const pricePts = bars.map((b, i) => `${xAt(i).toFixed(1)},${yPrice(b.close).toFixed(1)}`).join(" ");
  const avgPts = bars.map((b, i) => `${xAt(i).toFixed(1)},${yPrice(b.avg_price || b.close).toFixed(1)}`).join(" ");
  const areaPts = `${xAt(0).toFixed(1)},${(pT+priceH).toFixed(1)} ${pricePts} ${xAt(bars.length-1).toFixed(1)},${(pT+priceH).toFixed(1)}`;

  const yPre = yPrice(s.pre_close);
  const yLim = yPrice(s.limit_up_price);

  // Locate first & last seal bar indices
  const findBarIdx = (hhmmss) => {
    const hm = (hhmmss || "").slice(0, 5);
    let idx = bars.findIndex(b => b.time >= hm);
    return idx >= 0 ? idx : -1;
  };
  const firstIdx = findBarIdx(s.first_seal_time);
  const lastIdx = findBarIdx(s.last_seal_time);

  // Time axis labels
  const tickMarks = ["09:30", "10:30", "11:30", "14:00", "15:00"];
  const xTicksHtml = tickMarks.map(tm => {
    const idx = bars.findIndex(b => b.time >= tm);
    if (idx < 0) return "";
    const x = xAt(idx);
    return `<line x1="${x}" y1="${pT}" x2="${x}" y2="${volTop+volH}" stroke="var(--border)" stroke-width="0.7" stroke-dasharray="2,3"/>
            <text x="${x}" y="${H-6}" text-anchor="middle" fill="var(--text-muted)" font-size="11">${tm}</text>`;
  }).join("");

  const barW = Math.max(1.2, (plotW / bars.length) * 0.68);
  const volRects = bars.map((b, i) => {
    const h = Math.max(1, (b.volume / maxVol) * volH);
    const col = b.close >= (i > 0 ? bars[i-1].close : s.pre_close) ? "var(--up)" : "var(--down)";
    return `<rect x="${(xAt(i) - barW/2).toFixed(1)}" y="${(volTop + volH - h).toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" fill="${col}" opacity="0.65"/>`;
  }).join("");

  const markerHtml = (idx, label, color, dy) => {
    if (idx < 0) return "";
    const cx = xAt(idx), cy = yPrice(bars[idx].close);
    return `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="4.2" fill="${color}" stroke="#fff" stroke-width="1.5"/>
            <text x="${Math.min(W - pR - 26, Math.max(pL + 26, cx)).toFixed(1)}" y="${(cy + dy).toFixed(1)}" text-anchor="middle" fill="${color}" font-size="11" font-weight="700">${label}</text>`;
  };

  wrap.innerHTML = `
    <svg id="detailSvg" viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;cursor:crosshair;">
      <defs>
        <linearGradient id="ztArea" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="var(--up)" stop-opacity="0.18"/>
          <stop offset="100%" stop-color="var(--up)" stop-opacity="0.01"/>
        </linearGradient>
      </defs>
      ${xTicksHtml}
      <line x1="${pL}" y1="${yPre.toFixed(1)}" x2="${W-pR}" y2="${yPre.toFixed(1)}" stroke="var(--text-muted)" stroke-dasharray="4,3" stroke-width="1"/>
      <text x="${pL-6}" y="${(yPre+3).toFixed(1)}" text-anchor="end" fill="var(--text-muted)" font-size="10.5">${s.pre_close.toFixed(2)}</text>
      <text x="${W-pR+5}" y="${(yPre+3).toFixed(1)}" fill="var(--text-muted)" font-size="10.5">0.0%</text>

      <line x1="${pL}" y1="${yLim.toFixed(1)}" x2="${W-pR}" y2="${yLim.toFixed(1)}" stroke="var(--up)" stroke-dasharray="4,3" stroke-width="1"/>
      <text x="${pL-6}" y="${(yLim+3).toFixed(1)}" text-anchor="end" fill="var(--up)" font-size="10.5">${s.limit_up_price.toFixed(2)}</text>
      <text x="${W-pR+5}" y="${(yLim+3).toFixed(1)}" fill="var(--up)" font-size="10.5">+${s.pct_chg.toFixed(1)}%</text>

      <polygon points="${areaPts}" fill="url(#ztArea)"/>
      <polyline fill="none" stroke="var(--amber)" stroke-width="1.3" points="${avgPts}"/>
      <polyline fill="none" stroke="var(--up)" stroke-width="2" points="${pricePts}"/>
      ${volRects}
      ${markerHtml(firstIdx, "首封 " + s.first_seal_time.slice(0,5), "#dc2626", -9)}
      ${(lastIdx >= 0 && lastIdx !== firstIdx) ? markerHtml(lastIdx, "末封 " + s.last_seal_time.slice(0,5), "#2563eb", 15) : ""}
      <line id="crossX" x1="0" y1="${pT}" x2="0" y2="${volTop+volH}" stroke="var(--blue)" stroke-width="1" stroke-dasharray="3,2" style="display:none;"/>
    </svg>
  `;

  const svg = document.getElementById("detailSvg");
  const crossX = document.getElementById("crossX");
  svg.addEventListener("mousemove", (evt) => {
    const rect = svg.getBoundingClientRect();
    const relX = ((evt.clientX - rect.left) / rect.width) * W;
    if (relX < pL || relX > W - pR) { tooltip.style.display = "none"; crossX.style.display = "none"; return; }
    const idx = Math.min(bars.length - 1, Math.max(0, Math.round(((relX - pL) / plotW) * (bars.length - 1))));
    const b = bars[idx];
    const cx = xAt(idx);
    crossX.setAttribute("x1", cx); crossX.setAttribute("x2", cx); crossX.style.display = "block";
    tooltip.innerHTML = `<strong>${b.time}</strong> ｜ 价 ${b.close.toFixed(2)}（${fmtPct(b.pct_chg)}）｜ 均 ${(b.avg_price||b.close).toFixed(2)} ｜ 额 ${fmtYuan(b.amount)}`;
    tooltip.style.display = "block";
    const px = (evt.clientX - rect.left);
    tooltip.style.left = Math.min(rect.width - 260, Math.max(8, px + 12)) + "px";
    tooltip.style.top = "36px";
  });
  svg.addEventListener("mouseleave", () => { tooltip.style.display = "none"; crossX.style.display = "none"; });
}
</script>
</body>
</html>
"""


def export_html(report: DailyResearchReport, output_path: Path | str) -> Path:
    """Render and write the standalone interactive HTML research report."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    payload: dict[str, Any] = {
        "trade_date": report.trade_date,
        "market_overview": report.market_overview.to_dict(),
        "sentiment": report.sentiment.to_dict(),
        "zt_stocks": [s.to_dict() for s in report.zt_stocks],
        "zb_stocks": [z.to_dict() for z in report.zb_stocks],
        "dt_stocks": [d.to_dict() for d in report.dt_stocks],
        "prev_zt_stocks": [p.to_dict() for p in report.prev_zt_stocks],
        "lhb_stocks": [x.to_dict() for x in report.lhb_stocks],
        "policy_items": [p.to_dict() for p in report.policy_items],
        "policy_signals": [ps.to_dict() for ps in report.policy_signals],
        "cctv_date": report.cctv_date,
        "theme_clusters": [
            {
                "theme": cl.theme,
                "count": cl.count,
                "max_boards": cl.max_boards,
                "total_seal_amount": cl.total_seal_amount,
                "total_turnover_amount": cl.total_turnover_amount,
                "earliest_seal_time": cl.earliest_seal_time,
                "codes": [s.code for s in cl.stocks],
                "ths_board_name": cl.ths_board_name,
                "ths_pct_chg": cl.ths_pct_chg,
                "ths_net_inflow": cl.ths_net_inflow,
                "ths_leader_stock": cl.ths_leader_stock,
                "ths_driver_event": cl.ths_driver_event,
                "ths_cross_verdict": cl.ths_cross_verdict,
            }
            for cl in report.theme_clusters
        ],
        "ths_snapshot": report.ths_snapshot,
        "big_money_radar": report.big_money_radar,
        "counter_trend_resisters": report.counter_trend_resisters,
        "lhb_hot_money_radar": report.lhb_hot_money_radar,
        "lhb_hot_money_catalog": report.lhb_hot_money_catalog,
        "market_ma_scan_meta": report.market_ma_scan_meta,
        "market_ma_align_stocks": [m.to_dict() for m in report.market_ma_align_stocks],
        "industry_counts": report.industry_counts,
        "pattern_counts": report.pattern_counts,
        "session_counts": report.session_counts,
        "ladder": {k: [s.code for s in v] for k, v in report.ladder.items()},
    }

    # Safely escape </script> inside embedded JSON and forbid NaN/Infinity
    payload_json = json.dumps(payload, ensure_ascii=False, allow_nan=False).replace("</", "<\\/")

    mo = report.market_overview
    market_amount_str = (
        f"{mo.total_market_amount / 1e12:.2f}万亿"
        if mo.total_market_amount >= 1e12
        else format_yuan(mo.total_market_amount)
    )
    delta_sign = "+" if mo.amount_delta >= 0 else "-"
    market_delta_str = f"{delta_sign}{format_yuan(abs(mo.amount_delta))} / {mo.amount_delta_pct:+.1f}%"

    tpl = Template(HTML_TEMPLATE)
    html = tpl.render(
        trade_date=report.trade_date,
        generated_at=report.generated_at,
        market_overview=mo,
        market_amount_str=market_amount_str,
        market_delta_str=market_delta_str,
        sentiment=report.sentiment,
        theme_count=len(report.theme_clusters),
        total_seal_str=format_yuan(report.sentiment.total_zt_seal),
        total_turnover_str=format_yuan(report.sentiment.total_zt_turnover),
        lhb_inst_net_str=format_yuan(report.sentiment.lhb_inst_net_total),
        zt_main_net_str=format_yuan(report.sentiment.zt_main_net_total),
        zt_super_net_str=format_yuan(report.sentiment.zt_super_net_total),
        cctv_date=report.cctv_date,
        market_ma_count=len(report.market_ma_align_stocks),
        counter_trend_count=len((report.counter_trend_resisters or {}).get("items") or []),
        payload_json=payload_json,
    )
    out.write_text(html, encoding="utf-8")
    return out
