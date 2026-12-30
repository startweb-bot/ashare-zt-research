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
<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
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
  html, body { overflow-x: clip; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Helvetica Neue", "Microsoft YaHei", sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.5;
    font-size: 13.5px;
  }
  .container { max-width: 1440px; margin: 0 auto; padding: 18px 22px 48px; }

  /* Header & Sticky Nav */
  .topbar {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 12px; margin-bottom: 10px;
  }
  .topbar-controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .topbar-nav-sticky {
    margin-bottom: 16px; padding-bottom: 12px; border-bottom: 1px solid var(--border);
  }
  .title-wrap h1 { margin: 0; font-size: 21px; font-weight: 700; letter-spacing: -0.01em; }
  .title-wrap .sub { color: var(--text-muted); font-size: 12.5px; margin-top: 2px; }
  .topbar-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .tab-bar {
    display: inline-flex; flex-wrap: wrap; background: var(--surface); border: 1px solid var(--border);
    border-radius: 10px; padding: 3px; gap: 3px; max-width: 100%;
  }
  .tab-btn {
    border: none; background: transparent; color: var(--text-muted); padding: 5px 9.5px;
    border-radius: 7px; cursor: pointer; font-size: 12px; font-weight: 500; transition: all .15s;
    white-space: nowrap;
  }
  .tab-btn:hover { color: var(--text); }
  .tab-btn.active { background: var(--blue); color: #fff; }
  .tab-btn.gs-dim:not(.active) { opacity: 0.42; }
  .tab-btn.gs-hit:not(.active) { color: var(--up); font-weight: 700; background: var(--up-soft); }
  .theme-toggle {
    border: 1px solid var(--border); background: var(--surface); color: var(--text);
    padding: 7px 12px; border-radius: 9px; cursor: pointer; font-size: 12.5px;
  }
  .global-search-bar {
    display: flex; align-items: center; gap: 6px; position: relative;
    background: var(--surface); border: 1.5px solid var(--blue); border-radius: 10px;
    padding: 4px 10px; min-width: 270px; box-shadow: 0 1px 6px rgba(37, 99, 235, 0.10);
  }
  .global-search-bar:focus-within { box-shadow: 0 0 0 3px var(--blue-soft); }
  .global-search-bar input {
    border: none; outline: none; background: transparent; color: var(--text);
    font-size: 13px; width: 100%; min-width: 195px; padding: 3px 0;
  }
  .global-search-clear {
    border: none; background: var(--surface-2); color: var(--text-muted);
    border-radius: 99px; width: 20px; height: 20px; font-size: 13px; line-height: 1;
    cursor: pointer; display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0;
  }
  .global-search-clear:hover { background: var(--up-soft); color: var(--up); }
  .global-search-banner {
    background: var(--surface); border: 1.5px solid var(--blue); border-radius: 12px;
    padding: 11px 15px; margin-bottom: 14px; box-shadow: var(--shadow);
    display: flex; flex-direction: column; gap: 8px;
  }
  .omni-panel {
    border: 1.5px solid rgba(37, 99, 235, 0.32);
    background: linear-gradient(180deg, var(--surface) 0%, var(--surface-2) 100%);
  }
  .omni-item {
    display: flex; flex-direction: column; gap: 6px;
    padding: 9px 11px; border-radius: 10px;
    border: 1px solid var(--border); background: var(--surface);
    cursor: pointer; transition: border-color .15s, background .15s, transform .12s;
  }
  .omni-item:hover { border-color: var(--blue); background: var(--blue-soft); transform: translateY(-1px); }
  .omni-tags { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
  .omni-reason {
    font-size: 11.5px; color: var(--text); line-height: 1.45;
    background: var(--surface-2); border-radius: 6px; padding: 5px 8px;
  }
  .omni-foot {
    display: flex; align-items: center; justify-content: space-between;
    gap: 6px; flex-wrap: wrap; font-size: 10.5px; color: var(--text-muted);
  }
  .ov-verify-panel {
    border: 1.5px solid rgba(217, 119, 6, 0.35);
    background: linear-gradient(180deg, var(--surface) 0%, var(--surface-2) 100%);
  }
  .ov-diag-box {
    font-size: 12px; line-height: 1.55; padding: 8px 10px; border-radius: 8px;
    background: var(--surface-2); border-left: 3.5px solid var(--amber); color: var(--text);
  }
  .ov-diag-box.diverged {
    border-left-color: var(--down); background: var(--down-soft);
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
  .grid-2 { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 14px; margin-bottom: 16px; }
  .grid-2 > * { min-width: 0; }
  @media (max-width: 960px) { .grid-2 { grid-template-columns: minmax(0, 1fr); } }
  .panel {
    background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
    padding: 16px 18px; box-shadow: var(--shadow); margin-bottom: 16px;
    scroll-margin-top: 62px;
  }
  .mkt-strip-head {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;
  }
  .mkt-idx-grid {
    display: flex; flex-wrap: wrap; align-items: center; gap: 18px;
  }
  .mkt-idx-item { display: flex; align-items: baseline; gap: 6px; }
  .mkt-turnover-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .modal-meta-strip {
    margin-bottom: 12px; padding-bottom: 10px; border-bottom: 1px dashed var(--border);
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
  .stock-list.scrollable {
    max-height: 540px; overflow-y: auto; padding-right: 4px;
    scrollbar-width: thin;
  }
  .stock-list.scrollable.expanded { max-height: none; overflow-y: visible; padding-right: 0; }
  .card-action-btn {
    border: 1px solid var(--border); background: var(--surface); color: var(--text-muted);
    border-radius: 99px; padding: 2px 8px; font-size: 11px; font-weight: 600;
    cursor: pointer; transition: all .15s; white-space: nowrap;
  }
  .card-action-btn:hover { border-color: var(--blue); color: var(--blue); background: var(--blue-soft); }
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
  .theme-grid.grid-3-cards { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  @media (max-width: 1100px) {
    .theme-grid.grid-3-cards { grid-template-columns: 1fr; }
  }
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
  .pill-down { background: var(--down-soft); color: var(--down); }
  .pill-blue { background: var(--blue-soft); color: var(--blue); }
  .pill-amber { background: var(--amber-soft); color: var(--amber); }
  .pill-purple { background: var(--purple-soft); color: var(--purple); }
  .pill-gray { background: var(--surface); color: var(--text-muted); border: 1px solid var(--border); }
  .ci-dual-wrap {
    margin-bottom: 14px; padding: 12px 14px; border-radius: 11px;
    background: var(--surface-2); border: 1px solid var(--border);
  }
  .ci-dual-card.pot { border: 1.5px solid rgba(220, 38, 38, 0.30); background: var(--surface); }
  .ci-dual-card.risk { border: 1.5px solid rgba(22, 163, 74, 0.36); background: var(--surface); }
  .ci-dual-note {
    font-size: 11.5px; line-height: 1.45; margin-top: 2px; padding: 4px 8px;
    border-radius: 6px; background: var(--surface-2); color: var(--text);
  }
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
  .mob-filter-toggle { display: none; }
  .mobile-fab-wrap {
    position: fixed; right: 14px; bottom: calc(18px + env(safe-area-inset-bottom, 0px));
    z-index: 92; display: none; flex-direction: column; gap: 8px;
  }
  .mobile-fab-btn {
    border: 1px solid var(--border); background: var(--surface); color: var(--text);
    box-shadow: 0 4px 16px rgba(15, 23, 42, 0.18); border-radius: 99px;
    padding: 8px 12px; font-size: 12px; font-weight: 700; cursor: pointer;
    display: inline-flex; align-items: center; justify-content: center; gap: 4px;
  }
  .mobile-fab-btn.primary { background: var(--blue); color: #fff; border-color: var(--blue); }

  /* Comprehensive Mobile & Small-Screen Adaptation */
  @media (max-width: 768px) {
    body { font-size: 13px; -webkit-text-size-adjust: 100%; }
    .container { padding: 10px 10px calc(76px + env(safe-area-inset-bottom, 0px)); }
    .topbar { gap: 8px; margin-bottom: 8px; }
    .title-wrap { width: 100%; }
    .title-wrap h1 { font-size: 17px; line-height: 1.3; }
    .title-wrap .sub { font-size: 11px; line-height: 1.4; }

    /* 2-row topbar controls: full-width search on Row 1, 3 equal-width action buttons on Row 2 */
    .topbar-controls { width: 100%; flex-wrap: wrap; gap: 6px; }
    .global-search-bar { flex: 1 1 100%; width: 100%; min-width: 0; padding: 6px 10px; }
    .global-search-bar input { min-width: 0; font-size: 15px; }
    .topbar-controls > .theme-toggle {
      flex: 1 1 0; justify-content: center; text-align: center;
      padding: 6px 6px; font-size: 12px; white-space: nowrap; min-width: 0;
    }

    /* Sticky horizontal swipe tab bar on mobile with subtle edge hint */
    .topbar-nav-sticky {
      position: sticky; top: 0; z-index: 90;
      background: var(--bg);
      margin: 0 -10px 10px; padding: 5px 10px 7px;
      border-bottom: 1px solid var(--border);
      box-shadow: 0 2px 8px rgba(15, 23, 42, 0.06);
    }
    .tab-bar {
      display: flex; flex-wrap: nowrap; width: 100%;
      overflow-x: auto; -webkit-overflow-scrolling: touch;
      scrollbar-width: none; padding: 3px; gap: 4px;
      -webkit-mask-image: linear-gradient(to right, #000 0%, #000 93%, transparent 100%);
      mask-image: linear-gradient(to right, #000 0%, #000 93%, transparent 100%);
    }
    .tab-bar::-webkit-scrollbar { display: none; }
    .tab-btn { padding: 5.5px 10px; font-size: 12px; flex-shrink: 0; }

    /* Compact 2x2 market benchmark strip & mobile-friendly swipeable chart */
    .mkt-panel { padding: 10px 11px !important; margin-bottom: 10px !important; }
    .mkt-strip-head { gap: 8px; }
    .mkt-idx-grid {
      display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 6px 8px; width: 100%;
    }
    .mkt-idx-item {
      background: var(--surface-2); border: 1px solid var(--border); border-radius: 8px;
      padding: 5px 8px; display: flex; flex-direction: column; align-items: flex-start; gap: 1px;
      min-width: 0; overflow: hidden;
    }
    .mkt-idx-item > span:first-child { font-size: 11px !important; white-space: nowrap; }
    .mkt-idx-nums { display: flex; align-items: baseline; justify-content: space-between; width: 100%; gap: 4px; }
    .mkt-idx-item strong { font-size: 13.5px !important; }
    .mkt-idx-nums > span { font-size: 11px !important; }
    .mkt-turnover-row {
      width: 100%; justify-content: space-between; gap: 6px;
      padding-top: 2px;
    }
    .mkt-turnover-row > div { font-size: 11.5px !important; }
    .mkt-turnover-row strong { font-size: 13px !important; }
    .mkt-svg-box { padding: 8px 8px 4px; }
    #mktChartSvgWrap { overflow-x: auto; -webkit-overflow-scrolling: touch; }
    #mktChartSvgWrap svg { min-width: 580px; }

    /* Global search banner compact spacing on mobile */
    .global-search-banner { padding: 10px 11px; margin-bottom: 10px; }

    /* Compact 2x4 KPI grid */
    .kpi-grid { gap: 7px; margin-bottom: 10px; grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .kpi-card { padding: 9px 10px; border-radius: 10px; }
    .kpi-label { font-size: 11px; margin-bottom: 2px; }
    .kpi-val { font-size: 17px; }
    .kpi-sub { font-size: 10.5px; line-height: 1.35; }

    /* Panels & cards */
    .panel { padding: 11px 11px; border-radius: 11px; margin-bottom: 11px; scroll-margin-top: 56px; }
    .panel-title { font-size: 14px; margin-bottom: 9px; gap: 4px; }
    .panel-title small { font-size: 11px; line-height: 1.4; width: 100%; }
    .theme-grid { gap: 9px; grid-template-columns: minmax(0, 1fr) !important; }
    .theme-card { padding: 10px 10px; border-radius: 10px; }
    .stock-grid { grid-template-columns: minmax(0, 1fr); gap: 7px; }
    .stock-list.scrollable { max-height: 410px; }
    .stock-item { padding: 8px 9px; }
    .omni-item { padding: 9px 10px; }
    .si-sub { white-space: normal; word-break: break-word; text-align: right; line-height: 1.35; }
    .bar-row { grid-template-columns: 96px 1fr 52px; gap: 6px; }
    .bar-label { font-size: 11.5px; }
    .card-action-btn { padding: 4px 9px; font-size: 11.5px; }
    .pill { max-width: 100%; overflow: hidden; text-overflow: ellipsis; }

    /* Collapsible mobile filter bar */
    .filter-bar { gap: 6px; margin-bottom: 9px; }
    .filter-bar input { min-width: 0; flex: 1 1 160px; font-size: 15px; padding: 7px 10px; }
    .filter-bar select { font-size: 14px; padding: 6px 8px; flex: 1 1 calc(50% - 4px); min-width: 110px; }
    .mob-filter-toggle {
      display: inline-flex; align-items: center; justify-content: center; gap: 4px;
      padding: 7px 10px; border-radius: 8px; border: 1px solid var(--border);
      background: var(--surface-2); color: var(--text); font-size: 12px; font-weight: 600;
      cursor: pointer; white-space: nowrap; flex-shrink: 0;
    }
    .mob-filter-toggle.active { border-color: var(--blue); color: var(--blue); background: var(--blue-soft); }
    .filter-bar.has-mob-toggle:not(.mob-expanded) select { display: none; }

    /* Mobile tables with compact frozen stock-name column on horizontal scroll */
    .table-wrap { -webkit-overflow-scrolling: touch; border-radius: 9px; max-width: 100%; }
    table { font-size: 11.5px; }
    th, td { padding: 7px 7px; }
    .proc-cell { min-width: 175px; max-width: 235px; font-size: 11px; }
    table[data-stock-col="1"] th:nth-child(1),
    table[data-stock-col="1"] td:nth-child(1):not([colspan]),
    table[data-stock-col="2"] th:nth-child(2),
    table[data-stock-col="2"] td:nth-child(2):not([colspan]),
    table[data-stock-col="3"] th:nth-child(3),
    table[data-stock-col="3"] td:nth-child(3):not([colspan]),
    table[data-stock-col="4"] th:nth-child(4),
    table[data-stock-col="4"] td:nth-child(4):not([colspan]) {
      position: sticky; left: 0; z-index: 2;
      background: var(--surface);
      width: 122px; min-width: 116px; max-width: 126px;
      overflow: hidden; white-space: normal; word-break: break-word;
      box-shadow: 2px 0 6px rgba(15, 23, 42, 0.08);
    }
    table[data-stock-col="1"] td:nth-child(1) > div,
    table[data-stock-col="2"] td:nth-child(2) > div,
    table[data-stock-col="3"] td:nth-child(3) > div,
    table[data-stock-col="4"] td:nth-child(4) > div {
      max-width: 100%; overflow: hidden; text-overflow: ellipsis;
      flex-wrap: wrap !important; white-space: normal !important;
    }
    table[data-stock-col="1"] th:nth-child(1),
    table[data-stock-col="2"] th:nth-child(2),
    table[data-stock-col="3"] th:nth-child(3),
    table[data-stock-col="4"] th:nth-child(4) {
      z-index: 4; background: var(--surface-2);
    }
    tbody tr:hover td:not([colspan]) { background: var(--blue-soft); }

    /* Tooltips clamped to phone screen width */
    .mkt-tooltip, .chart-tooltip {
      white-space: normal; max-width: calc(100vw - 32px); font-size: 11px; line-height: 1.45;
    }

    /* Native bottom-sheet modal with sleek 1-line sticky title bar & readable charts */
    .modal-backdrop { padding: 0; align-items: flex-end; }
    .modal {
      width: 100%; max-width: 100%; max-height: 92vh; max-height: 92dvh;
      border-radius: 16px 16px 0 0; overflow-x: hidden;
      padding: 12px 12px calc(24px + env(safe-area-inset-bottom, 0px));
    }
    .modal-header {
      position: sticky; top: -12px; z-index: 15;
      background: var(--surface); margin: -12px -12px 10px;
      padding: 11px 12px 9px; border-radius: 16px 16px 0 0;
      align-items: center;
    }
    #mTitle { font-size: 16.5px !important; line-height: 1.25; }
    .modal-close { width: 32px; height: 32px; font-size: 19px; flex-shrink: 0; }
    .summary-box { padding: 9px 10px; font-size: 12px; word-break: break-word; }
    .detail-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; }
    .dk-box { padding: 7px 8px; }
    .dk-box .v { font-size: 13.5px; }
    .chart-box { padding: 9px 9px; }
    .m-chart-head { flex-direction: column !important; align-items: flex-start !important; gap: 3px; font-size: 11px !important; }
    #mChartSvgWrap { overflow-x: auto; -webkit-overflow-scrolling: touch; }
    #mChartSvgWrap svg { min-width: 520px; }

    /* Compact circular FAB that won't cover card buttons */
    .mobile-fab-wrap { right: 10px; bottom: calc(14px + env(safe-area-inset-bottom, 0px)); gap: 7px; }
    .mobile-fab-wrap.visible { display: flex; }
    .mobile-fab-btn {
      width: 40px; height: 40px; padding: 0; border-radius: 50%;
      font-size: 15px; opacity: 0.9;
    }
    .mobile-fab-btn .fab-lbl { display: none; }
  }
  .hidden { display: none !important; }
</style>
</head>
<body>
<div class="container">
  <div class="topbar">
    <div class="title-wrap">
      <h1>A股每日涨停深度复盘报告 <span class="c-up">{{ trade_date }}</span></h1>
      <div class="sub">生成时间：{{ generated_at }} ｜ 点击全站任意股票（含涨停与非涨停精选）均可打开全景多维诊断弹窗</div>
    </div>
    <div class="topbar-controls">
      <div class="global-search-bar" title="输入股票代码或名称（快捷键 /），全站所有模块将仅展示该股票的信息">
        <span style="font-size:14px;flex-shrink:0;">🔍</span>
        <input type="text" id="globalStockInput" list="globalStockDatalist" placeholder="全局搜票：代码/名称，各模块仅看该股..." autocomplete="off" />
        <button type="button" id="globalStockClearBtn" class="global-search-clear hidden" title="清空全局检索">×</button>
      </div>
      <datalist id="globalStockDatalist"></datalist>
      <a class="theme-toggle hidden" id="prevReportBtn" href="#" style="text-decoration:none;display:inline-flex;align-items:center;gap:4px;" title="跳转查看上一交易日复盘报告">← 上期报告</a>
      <a class="theme-toggle" id="archiveIndexBtn" href="../index.html" style="text-decoration:none;display:inline-flex;align-items:center;gap:4px;" title="返回历史复盘归档与胜率账本首页">📚 历史归档</a>
      <button class="theme-toggle" id="themeBtn">深色模式</button>
    </div>
  </div>
  <div class="topbar-nav-sticky">
    <div class="tab-bar">
      <button class="tab-btn active" data-tab="overview">总览与题材主线</button>
      <button class="tab-btn" data-tab="potential-tab">潜力观察榜 &amp; 资金流向</button>
      <button class="tab-btn" data-tab="cap-inflow-tab">💰 资金高占比抢筹 ({{ capital_inflow_count }})</button>
      <button class="tab-btn" data-tab="huatai-tab">🏛️ 华泰/涨乐专版 ({{ huatai_pool_count }})</button>
      <button class="tab-btn" data-tab="ma-scan-tab">🧲 全市场四线/三线合一 ({{ market_ma_count }})</button>
      <button class="tab-btn" data-tab="counter-tab">🛡️ 逆势抗跌·弱转强 ({{ counter_trend_count }})</button>
      <button class="tab-btn" data-tab="policy-tab">国家政策雷达 ({{ sentiment.policy_count }})</button>
      <button class="tab-btn" data-tab="zt-table">涨停明细与过程 ({{ sentiment.zt_count }})</button>
      <button class="tab-btn" data-tab="lhb-table">龙虎榜资金 ({{ sentiment.lhb_count }})</button>
      <button class="tab-btn" data-tab="zbdt-table">炸板/跌停池 ({{ sentiment.zb_count }}/{{ sentiment.dt_count }})</button>
      <button class="tab-btn" data-tab="prev-table">昨日涨停溢价 ({{ sentiment.prev_zt_count }})</button>
    </div>
  </div>

  <!-- Global Stock Search Hit Banner -->
  <div id="globalSearchBanner" class="global-search-banner hidden"></div>

  <!-- TAB 1: Overview -->
  <section id="tab-overview">
    <!-- Market Benchmark Strip + Interactive Intraday Index & Volume-Surge Chart (First Page Only) -->
    {% if market_overview.indices %}
    <div class="panel mkt-panel" style="padding:12px 16px;margin-bottom:14px;">
      <div class="mkt-strip-head">
        <div class="mkt-idx-grid">
          {% for ix in market_overview.indices %}
          <div class="mkt-idx-item">
            <span style="font-size:12.5px;color:var(--text-muted);font-weight:600;">{{ ix.name }}</span>
            <div class="mkt-idx-nums" style="display:inline-flex;align-items:baseline;gap:5px;">
              <strong style="font-size:15px;font-variant-numeric:tabular-nums;" class="{{ 'c-up' if ix.pct_chg >= 0 else 'c-down' }}">{{ "%.2f"|format(ix.close) }}</strong>
              <span style="font-size:12px;font-weight:600;font-variant-numeric:tabular-nums;" class="{{ 'c-up' if ix.pct_chg >= 0 else 'c-down' }}">{{ "%+.2f"|format(ix.pct_chg) }}%</span>
            </div>
          </div>
          {% endfor %}
        </div>
        <div class="mkt-turnover-row">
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

    <!-- KPI Strip (First Page Only) -->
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

    <div class="panel omni-panel" id="omniPicksPanel">
      <div class="panel-title">
        <div>🎯 全维多模块共振·核心严选池 <small id="omniMeta" style="display:block;margin-top:2px;">综合「高占比资金抢筹 × 四线/三线合一 × 弱市逆势抗跌 × 主线政策 × 龙虎榜机构游资 × 公司基本面与*ST红线排雷」跨模块交叉筛选</small></div>
        <div id="omniBoardToggle" style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
          <button type="button" class="mkt-idx-btn active" data-omni-bd="all" style="padding:4px 10px;font-size:11.5px;">全部严选</button>
          <button type="button" class="mkt-idx-btn" data-omni-bd="main" style="padding:4px 10px;font-size:11.5px;">✅ 仅沪深主板</button>
        </div>
      </div>
      <div class="theme-grid grid-3-cards" id="omniPicksGrid"></div>
    </div>

    <div class="panel ov-verify-panel hidden" id="omniVerifyPanel">
      <div class="panel-title">
        <div>📋 上期核心严选池 · 次日实盘走势验证与不一致深度归因 <small id="omniVerifyMeta" style="display:block;margin-top:2px;">逐只复核上期核心严选池在今日的开盘、冲高、收盘、量能与主力流向一致性，并对走势背离标的给出完整败因诊断</small></div>
        <div id="omniVerifyFilterBar" style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
          <button type="button" class="mkt-idx-btn active" data-ov-filter="all" style="padding:4px 10px;font-size:11.5px;">全部核验</button>
          <button type="button" class="mkt-idx-btn" data-ov-filter="diverged" style="padding:4px 10px;font-size:11.5px;">❌ 走势不一致·深度归因</button>
          <button type="button" class="mkt-idx-btn" data-ov-filter="partial" style="padding:4px 10px;font-size:11.5px;">⚠️ 冲高分歧/整固</button>
          <button type="button" class="mkt-idx-btn" data-ov-filter="matched" style="padding:4px 10px;font-size:11.5px;">✅ 符合预期</button>
        </div>
      </div>
      <div id="omniVerifyConclusionBox"></div>
      <div class="theme-grid grid-3-cards" id="omniVerifyBucketGrid"></div>
    </div>

    <div class="grid-2" id="overviewDistRow">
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
      <div class="panel-title">国家政策与当日涨停共振速览 <small>权威信源：中国政府网 / 发改委 / 财政部 / 央行 / 证监会 / 国资委 / 部委政策库 / 新闻联播({{ cctv_date or '无' }})</small></div>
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

    <div class="panel" id="overviewIndustryPanel">
      <div class="panel-title">所属行业分布（Top 12）<small>东方财富行业分类</small></div>
      <div id="industryChart"></div>
    </div>
  </section>

  <!-- TAB 1.2: Potential Screening & Capital Flow -->
  <section id="tab-potential-tab" class="hidden">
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
        <select id="potFundFilter">
          <option value="">全部基本面评级</option>
          <option value="fund_top">🌟 仅绩优高增 / 低估绩优</option>
          <option value="fund_good">📈 仅绩优成长 (高增+低估+盈利增长)</option>
          <option value="fund_profit">✅ 仅持续盈利 (剔除亏损/扣非亏/防ST)</option>
          <option value="fund_risk">⚠️ 仅业绩亏损 / 承压 / 微收防ST</option>
          <option value="fund_st_risk">🚨 仅微收亏损·防年报ST红线</option>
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
      <div id="maCardSortBar" style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:10px;">
        <span style="font-size:11.5px;color:var(--text-muted);font-weight:600;">↕️ 卡片内排序：</span>
        <button type="button" class="mkt-idx-btn active" data-ma-csort="quality_score" style="padding:3px 9px;font-size:11.5px;">默认(质量分↓)</button>
        <button type="button" class="mkt-idx-btn" data-ma-csort="pct_desc" style="padding:3px 9px;font-size:11.5px;">📈 当日涨幅↓</button>
        <button type="button" class="mkt-idx-btn" data-ma-csort="pct_asc" style="padding:3px 9px;font-size:11.5px;">📉 涨幅低位↑</button>
        <button type="button" class="mkt-idx-btn" data-ma-csort="tightest" style="padding:3px 9px;font-size:11.5px;">🎯 离散最紧↑</button>
        <button type="button" class="mkt-idx-btn" data-ma-csort="vol_desc" style="padding:3px 9px;font-size:11.5px;">🔥 5日量比↓</button>
      </div>
      <div class="theme-grid grid-2-cards" id="marketMaSummaryGrid"></div>
    </div>
    <div class="panel">
      <div class="panel-title">全市场四线/三线合一精选明细 <small>点击任意股票均可打开全景诊断弹窗（涨停股含 1 分钟分时）；已过滤成交额过低的僵尸票</small></div>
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
          <option value="">全部状态（弹性优先，蓝筹置底）</option>
          <option value="no_bluechip">🚀 排除权重蓝筹（仅看高弹性标的）</option>
          <option value="bluechip_only">🏛️ 仅看权重蓝筹 / 大盘红利单列池</option>
          <option value="vol_surge">🔥 仅放量异动（温和放量及以上）</option>
          <option value="vol_heavy">💥 仅倍量 / 巨量起爆（≥2倍量）</option>
          <option value="non_zt_vol">⚡ 非涨停 + 放量异动（重点潜伏启动）</option>
          <option value="non_zt">仅非涨停（潜伏 / 刚启动）</option>
          <option value="zt_only">仅今日涨停</option>
          <option value="pierce">仅一阳穿四线 / 一阳穿三线</option>
          <option value="hot">仅同花顺热榜 Top100</option>
          <optgroup label="📊 公司基本面筛选">
            <option value="fund_top">🌟 仅绩优高增 / 低估绩优</option>
            <option value="fund_good">📈 仅绩优成长 (高增+低估+盈利增长)</option>
            <option value="fund_profit">✅ 仅持续盈利 (剔除亏损/扣非亏/防ST)</option>
            <option value="fund_risk">⚠️ 仅业绩亏损 / 承压 / 微收防ST</option>
            <option value="fund_st_risk">🚨 仅微收亏损·防年报ST红线</option>
          </optgroup>
        </select>
        <select id="maScanSortSelect">
          <option value="quality_score">按形态质量分排序</option>
          <option value="pct_chg">按当日涨幅从高到低排序 (↓)</option>
          <option value="pct_chg_asc">按当日涨幅从低到高·低位优先 (↑)</option>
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

  <!-- TAB 1.35: Full-Market High-Ratio Capital Inflow ('资金高占比抢筹') -->
  <section id="tab-cap-inflow-tab" class="hidden">
    <div class="panel">
      <div class="panel-title">💰 全市场「高占比资金抢筹」双口径雷达（主力净入÷流通市值 + 主力净入÷成交额）<small id="ciMeta">扫描全市场非 ST A 股，同时衡量主力单日吃掉多少比例流通盘筹码与当日成交净买纯度；权重蓝筹自动单列置底</small></div>
      <div id="ciIndustryStrip" style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px;"></div>
      <div id="ciCardSortBar" style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:10px;">
        <span style="font-size:11.5px;color:var(--text-muted);font-weight:600;">↕️ 卡片内排序：</span>
        <button type="button" class="mkt-idx-btn active" data-ci-csort="inflow_score" style="padding:3px 9px;font-size:11.5px;">默认(综合净优势↓)</button>
        <button type="button" class="mkt-idx-btn" data-ci-csort="potential_desc" style="padding:3px 9px;font-size:11.5px;">🚀 次日潜力分↓</button>
        <button type="button" class="mkt-idx-btn" data-ci-csort="dump_risk_desc" style="padding:3px 9px;font-size:11.5px;">🚨 砸盘风险分↓</button>
        <button type="button" class="mkt-idx-btn" data-ci-csort="pct_desc" style="padding:3px 9px;font-size:11.5px;">📈 当日涨幅↓</button>
        <button type="button" class="mkt-idx-btn" data-ci-csort="pct_asc" style="padding:3px 9px;font-size:11.5px;">📉 涨幅低位↑</button>
        <button type="button" class="mkt-idx-btn" data-ci-csort="mv_pct_desc" style="padding:3px 9px;font-size:11.5px;">💎 占流值比↓</button>
        <button type="button" class="mkt-idx-btn" data-ci-csort="super_desc" style="padding:3px 9px;font-size:11.5px;">🐋 超大单净额↓</button>
        <button type="button" class="mkt-idx-btn" data-ci-csort="chip_tight" style="padding:3px 9px;font-size:11.5px;">⛰️ 筹码集中度↑</button>
      </div>
      <div id="ciDualOutlookPanel"></div>
      <div class="theme-grid grid-3-cards" id="ciSummaryGrid"></div>
    </div>
    <div class="panel">
      <div class="panel-title">高占比资金抢筹精选明细 <small>点击任意股票均可打开全景诊断弹窗（涨停股含 1 分钟分时）；默认高弹性优先、权重蓝筹置底</small></div>
      <div class="filter-bar">
        <input type="text" id="ciSearch" placeholder="搜索代码 / 名称 / 行业 / 概念 / 抢筹逻辑..." />
        <select id="ciTierFilter">
          <option value="">全部抢筹分层</option>
          <option value="重金扫货·锁仓主升">🔥 重金扫货·锁仓主升 (涨停/≥7%)</option>
          <option value="未涨停重金抢筹">⚡ 未涨停重金抢筹 (+2.5%~+7%)</option>
          <option value="潜伏吸筹·暗中建仓">🧲 潜伏吸筹·暗中建仓 (&lt;+2.5%暗吸)</option>
        </select>
        <select id="ciIndustryFilter">
          <option value="">全部所属行业</option>
        </select>
        <select id="ciBoardFilter">
          <option value="">全部板块（含双创）</option>
          <option value="main_only">✅ 仅沪深主板（可买卖）</option>
          <option value="no_20cm">排除创业板/科创板</option>
          <option value="restricted_20cm">⚠️ 仅创业板/科创板（无权限）</option>
          <option value="创业板">仅创业板 (300/301)</option>
          <option value="科创板">仅科创板 (688/689)</option>
          <option value="北交所">仅北交所</option>
        </select>
        <select id="ciTypeFilter">
          <option value="">全部状态（弹性优先，蓝筹置底）</option>
          <option value="high_potential">🚀 仅看次日高潜力·真建仓低风险</option>
          <option value="safe_no_dump">🛡️ 排除次日砸盘高危股（稳健过滤）</option>
          <option value="caution_only">⚖️ 仅看有潜力·需防分歧标的</option>
          <option value="dump_risk_only">🚨 仅看警惕次日砸盘高危股（排雷对照）</option>
          <option value="no_bluechip">🚀 排除权重蓝筹（仅看高弹性标的）</option>
          <option value="bluechip_only">🏛️ 仅看权重蓝筹 / 大盘单列池</option>
          <option value="non_zt">⚡ 仅非涨停（未涨停抢筹 + 潜伏吸筹）</option>
          <option value="zt_only">🔥 仅今日涨停</option>
          <option value="mv_high">💎 占流通市值比 ≥ 2.0%（极高吃货比）</option>
          <option value="amt_high">🎯 主力净占比 ≥ 25%（高纯度净买）</option>
          <option value="multi_5d">📈 近5日连续吸筹（≥3天净流入）</option>
          <option value="ma_hit">🧲 叠加四线/三线合一</option>
          <optgroup label="📊 公司基本面筛选">
            <option value="fund_top">🌟 仅绩优高增 / 低估绩优</option>
            <option value="fund_good">📈 仅绩优成长 (高增+低估+盈利增长)</option>
            <option value="fund_profit">✅ 仅持续盈利 (剔除亏损/扣非亏/防ST)</option>
            <option value="fund_risk">⚠️ 仅业绩亏损 / 承压 / 微收防ST</option>
            <option value="fund_st_risk">🚨 仅微收亏损·防年报ST红线</option>
          </optgroup>
        </select>
        <select id="ciSortSelect">
          <option value="inflow_score">按双口径抢筹综合分排序</option>
          <option value="t1_potential_score">按次日上涨潜力分从高到低排序 (🚀)</option>
          <option value="t1_dump_risk_score">按次日砸盘风险分从高到低排序 (🚨)</option>
          <option value="t1_net_edge">按潜力净优势(潜力分-砸盘风险)排序</option>
          <option value="fund_score">按公司基本面综合评分从高到低排序 (📊)</option>
          <option value="pct_chg">按当日涨幅从高到低排序 (↓)</option>
          <option value="pct_chg_asc">按当日涨幅从低到高·低位优先 (↑)</option>
          <option value="main_net_mv_pct">按占流通市值比例 (主力÷流值) 排序</option>
          <option value="main_net_pct">按占成交额比例 (主力净占比) 排序</option>
          <option value="main_net_amount">按当日主力净流入额排序</option>
          <option value="super_net_amount">按超大单净流入额排序</option>
          <option value="chip_conc_asc">按90%筹码集中度最紧排序</option>
          <option value="net_5d_mv_pct">按近5日累计占流值比例排序</option>
        </select>
        <span id="ciFilterCount" style="color:var(--text-muted);font-size:12.5px;"></span>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th class="center">抢筹分</th>
              <th class="center">抢筹分层</th>
              <th class="center">次日双面定性</th>
              <th class="center">股票</th>
              <th>所属行业 / 核心概念</th>
              <th class="num">当日涨幅 / 现价</th>
              <th class="num">占流通市值比</th>
              <th class="num">占成交额比</th>
              <th class="num">当日主力 / 特大单</th>
              <th class="num">近5日主力 (占流值)</th>
              <th class="num">成交额 / 换手 / 流值</th>
              <th>双面研判（次日潜力逻辑 vs 砸盘隐患）</th>
            </tr>
          </thead>
          <tbody id="ciTbody"></tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- TAB 1.38: Huatai Securities & Zhangle Wealth Edition ('华泰/涨乐专版') -->
  <section id="tab-huatai-tab" class="hidden">
    <div class="panel">
      <div class="panel-title">
        <div>🏛️ 华泰证券研究所 × 涨乐财富通同源量化专版 <small id="htMeta" style="display:block;margin-top:2px;">融合「华泰研报看多主线 / 月度金股与实地调研 + 华泰板块主力资金共振 + 神奇九转(TD9) / CYQ筹码峰 + 四档大小单深度拆解」</small></div>
      </div>
      <div id="htFocusStrip" style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px;"></div>
      <div class="theme-grid grid-3-cards" id="htBullishGrid" style="margin-bottom:12px;"></div>
      <div id="htViewsBox" style="padding-top:10px;border-top:1px dashed var(--border);"></div>
    </div>

    <div class="panel">
      <div class="panel-title">
        <div>🧭 华泰看多板块 × 全市场行业/概念板块主力资金流共振榜 <small id="htSectorMeta" style="display:block;margin-top:2px;">将华泰研究所看多方向与当日全市场行业/概念板块主力净流入、涨停家数、领涨龙头交叉印证</small></div>
        <div id="htSectorFilterBar" style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
          <button type="button" class="mkt-idx-btn active" data-ht-sec="all" style="padding:3px 9px;font-size:11.5px;">全部活跃板块</button>
          <button type="button" class="mkt-idx-btn" data-ht-sec="huatai" style="padding:3px 9px;font-size:11.5px;">🏛️ 仅华泰看多共振</button>
          <button type="button" class="mkt-idx-btn" data-ht-sec="行业板块" style="padding:3px 9px;font-size:11.5px;">行业板块</button>
          <button type="button" class="mkt-idx-btn" data-ht-sec="概念板块" style="padding:3px 9px;font-size:11.5px;">概念板块</button>
          <select id="htSectorSort" style="padding:3px 8px;font-size:11.5px;border-radius:7px;border:1px solid var(--border);background:var(--surface);color:var(--text);">
            <option value="resonance">按华泰共振+主力净额排序</option>
            <option value="net_yi">按板块主力净流入排序 (↓)</option>
            <option value="pct_chg">按板块当日涨幅排序 (↓)</option>
            <option value="zt_count">按板块内涨停家数排序 (↓)</option>
          </select>
        </div>
      </div>
      <div class="table-wrap" style="max-height:360px;overflow-y:auto;">
        <table style="font-size:12px;">
          <thead>
            <tr>
              <th class="center">#</th>
              <th>板块名称 / 类别</th>
              <th class="center">华泰研报看多共振</th>
              <th class="num">板块涨跌幅</th>
              <th class="num">板块主力净流入</th>
              <th class="num">净流入占比</th>
              <th class="center">涨停 / 高占比抢筹</th>
              <th>领涨龙头股</th>
            </tr>
          </thead>
          <tbody id="htSectorTbody"></tbody>
        </table>
      </div>
    </div>

    <div class="panel">
      <div class="panel-title">
        <div>🔢 涨乐特色「神奇九转 × CYQ筹码峰 × 四档大小单」三大实战精选池 <small style="display:block;margin-top:2px;">日K前复权精确复刻涨乐「神奇九转(红1~9/绿1~9)」与「筹码分布(获利盘/90%集中度/单峰密集)」，叠加超大单/大单/中单/小单散户博弈</small></div>
      </div>
      <div id="htCardSortBar" style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:10px;">
        <span style="font-size:11.5px;color:var(--text-muted);font-weight:600;">↕️ 三大池卡片内排序：</span>
        <button type="button" class="mkt-idx-btn active" data-ht-csort="default" style="padding:3px 9px;font-size:11.5px;">默认精选排序</button>
        <button type="button" class="mkt-idx-btn" data-ht-csort="pct_desc" style="padding:3px 9px;font-size:11.5px;">📈 当日涨幅↓</button>
        <button type="button" class="mkt-idx-btn" data-ht-csort="pct_asc" style="padding:3px 9px;font-size:11.5px;">📉 涨幅低位↑</button>
        <button type="button" class="mkt-idx-btn" data-ht-csort="super_desc" style="padding:3px 9px;font-size:11.5px;">🐋 超大单净额↓</button>
        <button type="button" class="mkt-idx-btn" data-ht-csort="chip_tight" style="padding:3px 9px;font-size:11.5px;">⛰️ 筹码集中度↑</button>
      </div>
      <div class="theme-grid grid-3-cards" id="htPoolsGrid"></div>
    </div>

    <div class="panel">
      <div class="panel-title">四档大小单拆分 × 神奇九转 × 筹码峰全景明细表 <small>拆解超大单(机构/大游资) vs 大单 vs 中单 vs 小单(散户)真实筹码交换，点击任意行打开全景诊断弹窗</small></div>
      <div class="filter-bar">
        <input type="text" id="htSearch" placeholder="搜索代码 / 名称 / 行业 / 华泰标签 / 九转 / 筹码形态 / 四档定性..." />
        <select id="htBoardFilter">
          <option value="">全部板块（含双创）</option>
          <option value="main_only">✅ 仅沪深主板（可买卖）</option>
          <option value="no_20cm">排除创业板/科创板</option>
          <option value="创业板">仅创业板 (300/301)</option>
          <option value="科创板">仅科创板 (688/689)</option>
        </select>
        <select id="htPoolFilter">
          <option value="">全部入选高弹性标的</option>
          <option value="super_dom">🐋 仅超大单主导扫货</option>
          <option value="chip_single">⛰️ 仅90%筹码单峰密集 (≤14%)</option>
          <option value="huatai_hit">🏛️ 仅华泰看多 / 调研 / 金股</option>
          <option value="td_green">💎 神奇九转·绿5~绿9超跌企稳</option>
          <option value="td_red">🔥 神奇九转·红7~红9高位预警</option>
          <option value="retail_trap">🚨 主力流出·小单散户接盘警惕</option>
          <option value="non_zt">⚡ 仅非涨停标的</option>
          <optgroup label="📊 公司基本面筛选">
            <option value="fund_top">🌟 仅绩优高增 / 低估绩优</option>
            <option value="fund_good">📈 仅绩优成长 (高增+低估+盈利增长)</option>
            <option value="fund_profit">✅ 仅持续盈利 (剔除亏损/扣非亏/防ST)</option>
            <option value="fund_risk">⚠️ 仅业绩亏损 / 承压 / 微收防ST</option>
            <option value="fund_st_risk">🚨 仅微收亏损·防年报ST红线</option>
          </optgroup>
        </select>
        <select id="htSortSelect">
          <option value="super_net_amount">按超大单净流入从高到低 (↓)</option>
          <option value="pct_chg">按当日涨幅从高到低 (↓)</option>
          <option value="pct_chg_asc">按当日涨幅从低到高·低位优先 (↑)</option>
          <option value="chip_conc_asc">按90%筹码集中度最紧排序 (↑)</option>
          <option value="winner_pct">按CYQ获利盘比例排序 (↓)</option>
          <option value="main_net_amount">按主力(超大+大单)净流入排序 (↓)</option>
          <option value="retail_shakeout">按散户小单净流出最多(主力洗盘吸筹) (↑)</option>
        </select>
        <span id="htFilterCount" style="color:var(--text-muted);font-size:12.5px;"></span>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th class="center">股票</th>
              <th>行业 / 华泰投研标签</th>
              <th class="num">当日涨幅 / 现价</th>
              <th class="center">四档博弈定性</th>
              <th class="num">🐋 超大单净额</th>
              <th class="num">🏦 大单净额</th>
              <th class="num">⚖️ 中单净额</th>
              <th class="num">👥 小单(散户)</th>
              <th class="center">神奇九转</th>
              <th class="num">CYQ获利盘 / 均成本</th>
              <th class="center">90%集中度 / 筹码峰</th>
            </tr>
          </thead>
          <tbody id="htDetailTbody"></tbody>
        </table>
      </div>
    </div>

    <div class="panel" id="htLhbDesksPanel">
      <div class="panel-title">🐉 华泰证券旗下营业部 · 当日龙虎榜席位动向追踪 <small id="htLhbDesksMeta">自动归集华泰证券总部(量化)及各地核心游资营业部当日买卖上榜记录</small></div>
      <div class="theme-grid grid-3-cards" id="htLhbDesksGrid"></div>
    </div>
  </section>

  <!-- TAB 1.4: Weak-Sector Counter-Trend Resisters ('该弱不弱即为强') -->
  <section id="tab-counter-tab" class="hidden">
    <div class="panel">
      <div class="panel-title">🛡️ 近期强势板块「单日偏弱·该弱不弱」逆势活口雷达（仅盯近期走强主线 · 自动剔除持续阴跌板块）<small id="ctMeta">仅保留回调前 5/10/20 日明显走强且跑赢大盘、仅今日单日分歧回调的强势赛道，精准捕捉主线首次分歧日逆势突围或拒绝杀跌的核心活口</small></div>
      <div id="ctWeakSectorStrip" style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px;"></div>
      <div id="ctCardSortBar" style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:10px;">
        <span style="font-size:11.5px;color:var(--text-muted);font-weight:600;">↕️ 卡片内排序：</span>
        <button type="button" class="mkt-idx-btn active" data-ct-csort="resilience_score" style="padding:3px 9px;font-size:11.5px;">默认(强势分↓)</button>
        <button type="button" class="mkt-idx-btn" data-ct-csort="excess_desc" style="padding:3px 9px;font-size:11.5px;">🚀 超额涨幅↓</button>
        <button type="button" class="mkt-idx-btn" data-ct-csort="pct_desc" style="padding:3px 9px;font-size:11.5px;">📈 个股涨幅↓</button>
        <button type="button" class="mkt-idx-btn" data-ct-csort="pct_asc" style="padding:3px 9px;font-size:11.5px;">📉 涨幅低位↑</button>
        <button type="button" class="mkt-idx-btn" data-ct-csort="main_net_desc" style="padding:3px 9px;font-size:11.5px;">💰 主力净入↓</button>
      </div>
      <div class="theme-grid grid-3-cards" id="ctSummaryGrid"></div>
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
          <optgroup label="📊 公司基本面筛选">
            <option value="fund_top">🌟 仅绩优高增 / 低估绩优</option>
            <option value="fund_good">📈 仅绩优成长 (高增+低估+盈利增长)</option>
            <option value="fund_profit">✅ 仅持续盈利 (剔除亏损/扣非亏/防ST)</option>
            <option value="fund_risk">⚠️ 仅业绩亏损 / 承压 / 微收防ST</option>
            <option value="fund_st_risk">🚨 仅微收亏损·防年报ST红线</option>
          </optgroup>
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
              <th class="center">单日回调强势板块 (前10日→今日)</th>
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

  <!-- TAB 1.5: National Policy Radar (Ordered strictly by Capital Impact & Official Authority; Weight-Guard placed at bottom) -->
  <section id="tab-policy-tab" class="hidden">
    <!-- 0. Key Calendar Windows & Live Main-Force Capital Tactics Judgment (Delivery Days / Major Holidays / Key Meetings / Settlement) -->
    <div class="panel" id="calendarTacticsPanel">
      <div class="panel-title">
        <div>🗓️ 关键日期节点 × 主力资金动向实盘研判（期指/期权交割日 · 法定节假日提现/过节博弈 · 重要会议与结账排雷）<small id="calendarTacticsMeta" style="display:block;margin-top:2px;">结合当前交易日所处日历窗口，交叉印证两市分时量能、宽基/行业ETF申赎、高占比暗吸 vs 砸盘比与基本面偏好，预判主力跨节点真实动作</small></div>
        <div id="calendarCatFilterBar" style="display:flex;gap:5px;align-items:center;flex-wrap:wrap;">
          <button type="button" class="mkt-idx-btn active" data-cal-cat="all" style="padding:3px 9px;font-size:11.5px;">全部关键节点</button>
          <button type="button" class="mkt-idx-btn" data-cal-cat="重要节假日" style="padding:3px 9px;font-size:11.5px;">🏮 重要节假日</button>
          <button type="button" class="mkt-idx-btn" data-cal-cat="交割结算" style="padding:3px 9px;font-size:11.5px;">📉 期指/期权交割日</button>
          <button type="button" class="mkt-idx-btn" data-cal-cat="重磅会议" style="padding:3px 9px;font-size:11.5px;">🏛️ 重要会议/宏观</button>
          <button type="button" class="mkt-idx-btn" data-cal-cat="结账排雷" style="padding:3px 9px;font-size:11.5px;">🏦 结账与财报排雷</button>
        </div>
      </div>
      <div id="calHeadlineBox" style="margin-bottom:12px;"></div>
      <div class="theme-grid grid-2-cards" id="calDiagnosisGrid" style="margin-bottom:12px;"></div>
      <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:6px;margin-bottom:8px;padding-top:10px;border-top:1px dashed var(--border);">
        <div style="font-size:13px;font-weight:700;">📅 近期关键日历时间轴与主力博弈推演（含交割日 · 法定节假日提现/过节 · 重磅会议 · 机构结账排雷）</div>
        <span id="calEventCountBadge" style="font-size:11.5px;color:var(--text-muted);"></span>
      </div>
      <div class="theme-grid grid-2-cards" id="calEventsGrid"></div>
    </div>

    <!-- 1. Concrete State Fiscal & Capital Investment (Top Priority, sorted newest date first) -->
    <div class="panel" id="policyFundingPanel">
      <div class="panel-title">
        <div>💰 国家真金白银资金投入重点监测（超长期特别国债 / 专项债 / 财政补贴贴息 / 央行再贷款·互换便利 / 国家大基金与央企产业基金）<small id="policyFundingMeta" style="display:block;margin-top:2px;">直连国务院/中国政府网、财政部、国家发改委、央行、证监会、国资委、统计局及大行公告 ｜ 共捕获 {{ sentiment.policy_funding_count }} 条资金政策（强资金落地 {{ sentiment.policy_strong_funding_count }} 条 ｜ 按最新时间从前到后排列）</small></div>
        <button type="button" class="card-action-btn hidden" id="policyFundingExpandBtn"></button>
      </div>
      <div class="theme-grid" id="policyFundingGrid"></div>
    </div>

    <!-- 2. Authoritative Policy -> A-Share Sector Capital Resonance Matrix -->
    <div class="panel" id="policySignalPanel">
      <div class="panel-title">🎯 权威官方政策 → A股受益板块与涨停资金共振矩阵 <small>优先置顶「含国家真金白银投入 + 当日涨停共振」的核心受益赛道，直击资金与政策合力方向</small></div>
      <div class="theme-grid" id="policySignalGrid"></div>
    </div>

    <!-- 3. Active Big-Money Capital Flows & New/Increased Official Positions -->
    <div class="panel" id="nationalTeamPanel">
      <div class="panel-title">💸 大资金真金白银调仓 · ETF每日净申赎扫货 &amp; 国家队/四大机构新进增仓追踪 <small id="nationalTeamMeta">聚焦增量真金白银：日频追踪宽基/行业 ETF 实际净申购金额，季报优先置顶国家队五大阵营与四大机构「新进 / 增仓」标的</small></div>

      <!-- 3A. Daily ETF Real-Money Creation/Redemption + Huijin/Guoxin Broad-ETF Sweep -->
      <div style="margin-bottom:16px;" id="bmEtfSection">
        <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
          <div style="font-size:13.5px;font-weight:700;">📊 基金与宽基/行业 ETF 每日真金白银申赎调仓（中央汇金/国新宽基扫货 × 行业赛道资金流入）</div>
          <div id="bmEtfDateBadge" style="font-size:12px;color:var(--text-muted);"></div>
        </div>
        <div id="ntBroadEtfBanner" style="margin-bottom:8px;"></div>
        <div id="bmEtfSummaryBar" style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;"></div>
        <div class="grid-2" style="margin-bottom:0;" id="bmEtfGrid"></div>
      </div>

      <!-- 3B. Five National Team Camps Official Holdings (Default sorted by New/Added Active Capital!) -->
      <div style="padding-top:14px;border-top:1px solid var(--border);margin-bottom:16px;" id="ntCampsSection">
        <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
          <div style="font-size:13.5px;font-weight:700;">🧭 国家队五大阵营官方重仓与新进增仓追踪（汇金证金国新 / 国家大基金 / 社保 / 养老金 / 国资险资与鸿鹄基金）</div>
          <div id="ntCampsDateBadge" style="font-size:12px;color:var(--text-muted);"></div>
        </div>
        <div id="ntCampTabs" style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px;"></div>
        <div id="ntCampDesc" style="font-size:12px;color:var(--text-muted);margin-bottom:8px;"></div>
        <div class="filter-bar" style="margin-bottom:8px;">
          <input type="text" id="ntCampSearch" placeholder="搜索股票代码 / 名称 / 所属板块 / 国家队主体或组合名..." />
          <select id="ntCampActFilter">
            <option value="">全部持仓（新进/增仓优先置顶）</option>
            <option value="add">🔥 仅看新进 + 增仓（增量资金）</option>
            <option value="new">🆕 仅看新进建仓</option>
            <option value="cut">📉 仅看减仓</option>
            <optgroup label="📊 公司基本面筛选">
              <option value="fund_top">🌟 仅绩优高增 / 低估绩优</option>
              <option value="fund_good">📈 仅绩优成长 (高增+低估+盈利增长)</option>
              <option value="fund_profit">✅ 仅持续盈利 (剔除亏损/扣非亏)</option>
              <option value="fund_risk">⚠️ 仅业绩亏损 / 承压</option>
            </optgroup>
          </select>
          <select id="ntCampSort">
            <option value="new_first">🔥 按新进 / 增仓优先排序（默认）</option>
            <option value="default">按持仓总市值从高到低 (↓)</option>
            <option value="free_ratio">按占流通股比例排序 (↓)</option>
            <option value="delta_shares">按本季增持股数排序 (↓)</option>
          </select>
          <span id="ntCampCount" style="color:var(--text-muted);font-size:12px;"></span>
          <button type="button" class="card-action-btn" id="ntCampExpandBtn">展开全部行</button>
        </div>
        <div class="table-wrap" id="ntCampTableWrap" style="max-height:480px;overflow-y:auto;">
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

      <!-- 3C. Four Major Institutional Groups Holdings (Default sorted by Added Value!) -->
      <div style="padding-top:14px;border-top:1px solid var(--border);" id="bmInstSection">
        <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
          <div style="font-size:13.5px;font-weight:700;">🏛️ 四大类大资金最新持仓与增持调仓动向（公募基金 / 社保基金 / 险资 / QFII）</div>
          <div id="bmInstDateBadge" style="font-size:12px;color:var(--text-muted);"></div>
        </div>
        <div class="filter-bar" style="margin-bottom:8px;">
          <div id="bmInstTabs" style="display:flex;gap:6px;flex-wrap:wrap;"></div>
          <select id="bmInstActFilter">
            <option value="">全部持仓动作</option>
            <option value="add">🔥 仅增仓 / 新进调仓</option>
            <option value="cut">📉 仅减仓调仓</option>
            <optgroup label="📊 公司基本面筛选">
              <option value="fund_top">🌟 仅绩优高增 / 低估绩优</option>
              <option value="fund_good">📈 仅绩优成长 (高增+低估+盈利增长)</option>
              <option value="fund_profit">✅ 仅持续盈利 (剔除亏损/扣非亏)</option>
              <option value="fund_risk">⚠️ 仅业绩亏损 / 承压</option>
            </optgroup>
          </select>
          <select id="bmInstSort">
            <option value="change_value">🔥 按本季增持市值排序（真金加仓↓）</option>
            <option value="hold_value">按持股市值总额排序 (↓)</option>
            <option value="org_count">按持仓机构家数排序 (↓)</option>
            <option value="free_ratio">按占流通股比例排序 (↓)</option>
          </select>
          <input type="text" id="bmInstSearch" placeholder="搜索代码 / 名称 / 行业 / 概念..." />
          <span id="bmInstCount" style="color:var(--text-muted);font-size:12px;"></span>
          <button type="button" class="card-action-btn" id="bmInstExpandBtn">展开全部行</button>
        </div>
        <div class="table-wrap" id="bmInstTableWrap" style="max-height:460px;overflow-y:auto;">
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

    <!-- 4. Comprehensive Official Policy & Ministry Document Table -->
    <div class="panel" id="policyTablePanel">
      <div class="panel-title">📜 权威官方政策库（国务院 / 发改委 / 财政部 / 央行 / 证监会 / 国资委 / 统计局 / 新闻联播）<small>共 {{ sentiment.policy_count }} 条（S级高层定调 {{ sentiment.policy_s_count }} 条 ｜ 国家资金投入 {{ sentiment.policy_funding_count }} 条 ｜ 默认按资金投入与官方权威优先排序）</small></div>
      <div class="filter-bar">
        <input type="text" id="policySearch" placeholder="搜索政策标题 / 文号 / 摘要 / 资金金额 / 映射板块 / 共振涨停股..." />
        <select id="policyFundingFilter">
          <option value="">全部政策（资金与官方置顶）</option>
          <option value="funding_all">💰 仅含国家真金白银资金投入</option>
          <option value="funding_strong">🔥 仅强资金落地（国债/财政/补贴/再贷款/大基金）</option>
          <option value="official_only">🏛️ 仅官方部委/政府网/联播/法定公告（剔除快讯）</option>
        </select>
        <select id="policyLevelFilter">
          <option value="">全部政策级别</option>
          <option value="S级·高层定调">S级·高层定调</option>
          <option value="A级·部委政策">A级·部委政策</option>
          <option value="B级·产业催化">B级·产业催化</option>
        </select>
        <select id="policySourceFilter">
          <option value="">全部信源</option>
          <optgroup label="🏛️ 中央政府与部委官方一手源">
            <option value="中国政府网">中国政府网 (国务院/中办国办)</option>
            <option value="财政部">财政部官网</option>
            <option value="国家发改委">国家发改委官网</option>
            <option value="中国人民银行">中国人民银行官网 (央行)</option>
            <option value="中国证监会">中国证监会官网</option>
            <option value="国务院国资委">国务院国资委官网</option>
            <option value="国家统计局">国家统计局官网</option>
            <option value="部委政策库">国务院部委政策库</option>
            <option value="新闻联播">央视新闻联播</option>
            <option value="国家队/大行公告">国家队/国有大行法定公告</option>
          </optgroup>
          <optgroup label="📰 市场资讯补充源">
            <option value="财联社电报">财联社电报</option>
            <option value="同花顺快讯">同花顺快讯</option>
            <option value="东财要闻">东财要闻</option>
          </optgroup>
        </select>
        <select id="policySectorFilter"><option value="">全部映射板块</option></select>
        <select id="policySortSelect">
          <option value="date_desc">🕒 最新日期优先 · 同日资金与官方置顶（默认）</option>
          <option value="capital_first">💰 资金投入强度优先（跨日期）</option>
          <option value="official_first">🏛️ 官方一手信源 &amp; 级别优先</option>
          <option value="zt_resonance">🔥 当日共振涨停股最多优先 (↓)</option>
        </select>
        <span id="policyFilterCount" style="color:var(--text-muted);font-size:12.5px;"></span>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th class="center">级别 / 权威来源</th>
              <th class="center">发布日期</th>
              <th>政策标题、资金规模与核心摘要</th>
              <th>映射受益板块</th>
              <th>当日共振涨停股</th>
            </tr>
          </thead>
          <tbody id="policyTbody"></tbody>
        </table>
      </div>
    </div>

    <!-- 5. Heavyweight Guard & Index Contribution Reference (Placed at bottom per user workflow) -->
    <div class="panel" id="bigMoneyRadarPanel" style="opacity:0.96;">
      <div class="panel-title">🛡️ 大权重护盘温度计（国有六大行 / 国资险资 / 中字头护盘阵地 &amp; 沪深300核心权重股参考）<small id="bigMoneyMeta">低弹性大市值权重与指数拉动/拖累参考区（已置于页尾，避免遮挡上方政策资金主线与增量选股视野）</small></div>

      <div class="grid-2" style="margin-bottom:16px;" id="ntGuardGrid"></div>

      <div style="padding-top:14px;border-top:1px solid var(--border);" id="bmHwSection">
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
        <div class="table-wrap" style="max-height:340px;overflow-y:auto;">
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
    </div>
  </section>

  <!-- TAB 2: ZT Table -->
  <section id="tab-zt-table" class="hidden">
    <div class="panel" id="anomalyRadarPanel">
      <div class="panel-title">
        <span>🚦 交易所三级异动触发全清单 &amp; 控异动压线雷达（沪深北官方规则口径）<small id="anomalyRadarMeta">严格区分「单日龙虎榜公开项（不计次数）」·「3日普通异常波动（发异动公告+收盘清零重算）」·「10/30日及同向次数严重异常波动（重点监控）」</small></span>
        <button type="button" class="mkt-idx-btn" id="anomRulesToggleBtn">📖 展开沪深北三级异动官方规则详解</button>
      </div>
      <div id="anomalySummaryBar" style="margin-bottom:10px;"></div>
      <div id="anomRulesMatrixWrap" class="hidden" style="margin-bottom:12px;padding:11px 13px;border-radius:10px;background:var(--surface-2);border:1px solid var(--border);">
        <div style="font-size:12.5px;font-weight:700;margin-bottom:6px;">📐 沪深北证券交易所「三级异动监管」官方判定标准与偏离值计算公式</div>
        <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;line-height:1.55;">
          • <strong>区间累计涨跌幅偏离值法定公式</strong>：<code>累计偏离值 = (个股期末收盘价 ÷ 期初前收盘价 - 1)×100% - (对应基准指数期末点数 ÷ 期初前点数 - 1)×100%</code>（期间除权除息按前复权调整）。<br/>
          • <strong>关键周期重置规则</strong>：① <strong>单日龙虎榜</strong>仅披露当日席位，<strong>不发异动公告、不重置3日周期、不计入严重异动同向次数</strong>；② <strong>3日普通异常波动</strong>无论因正向涨幅、负向跌幅还是主板30倍换手触发，公告后<strong>下一交易日起均以触发日收盘价重新起算3日周期</strong>（已计入上一轮异动的交易日不再重复累计）；③ <strong>严重异常波动</strong>要求连续10日内<strong>同方向</strong>（同为正向或同为负向）累计达4次(主板)/3次(双创)，或10日/30日偏离达标，触发后进入10个交易日重点监控期（限制单分钟大额/高频申报速率，多次触发存停牌核查风险）。
        </div>
        <div class="table-wrap">
          <table style="font-size:11.5px;">
            <thead>
              <tr>
                <th>市场板块</th>
                <th>法定对应基准指数</th>
                <th>第一级：单日龙虎榜公开项<br/><span style="font-weight:400;font-size:10.5px;">（仅披露席位 · 不计入严重异动次数）</span></th>
                <th>第二级：3日普通异常波动<br/><span style="font-weight:400;font-size:10.5px;">（发异动公告 + 3日榜 · 触发后周期清零重算）</span></th>
                <th>第三级：严重异常波动红线<br/><span style="font-weight:400;font-size:10.5px;">（触发10日重点监控 · 限额申报 / 停牌核查）</span></th>
              </tr>
            </thead>
            <tbody>
              <tr style="cursor:default;">
                <td style="font-weight:700;">沪市主板 (60xxxx)<br/><span style="color:var(--text-muted);font-weight:400;">涨跌幅 ±10%</span></td>
                <td><strong>上证A股指数</strong><br/><span style="color:var(--text-muted);">sh000002</span></td>
                <td>日偏离 <strong>±7%</strong>(前5) · 日振幅 <strong>15%</strong>(前5) · 日换手 <strong>20%</strong>(前5)</td>
                <td>连续1~3日累计偏离 <strong>±20%</strong>（ST为±12%）；或连续3日日均换手≥前5日均值 <strong>30倍</strong> 且3日累换≥<strong>20%</strong></td>
                <td>① 连续10日内 <strong>4次</strong> 同向异动；<br/>② 连续10日内偏离 <strong>+100%</strong>（或 <strong>-50%</strong>）；<br/>③ 连续30日内偏离 <strong>+200%</strong>（或 <strong>-70%</strong>）</td>
              </tr>
              <tr style="cursor:default;">
                <td style="font-weight:700;">深市主板 (00xxxx)<br/><span style="color:var(--text-muted);font-weight:400;">涨跌幅 ±10%</span></td>
                <td><strong>深证A股指数</strong><br/><span style="color:var(--text-muted);">sz399107</span></td>
                <td>日偏离 <strong>±7%</strong>(前5) · 日振幅 <strong>15%</strong>(前5) · 日换手 <strong>20%</strong>(前5)</td>
                <td>连续1~3日累计偏离 <strong>±20%</strong>（ST为±12%）；或连续3日日均换手≥前5日均值 <strong>30倍</strong> 且3日累换≥<strong>20%</strong></td>
                <td>① 连续10日内 <strong>4次</strong> 同向异动；<br/>② 连续10日内偏离 <strong>+100%</strong>（或 <strong>-50%</strong>）；<br/>③ 连续30日内偏离 <strong>+200%</strong>（或 <strong>-70%</strong>）</td>
              </tr>
              <tr style="cursor:default;">
                <td style="font-weight:700;">创业板 (300/301)<br/><span style="color:var(--text-muted);font-weight:400;">涨跌幅 ±20%</span></td>
                <td><strong>创业板综合指数</strong><br/><span style="color:var(--text-muted);">sz399102</span></td>
                <td>日收盘涨跌幅 <strong>±15%</strong>(前5，看绝对涨幅) · 日振幅 <strong>30%</strong>(前5) · 日换手 <strong>30%</strong>(前5)</td>
                <td>连续1~3日累计偏离 <strong>±30%</strong>（无涨跌幅限制的新股前5日不纳入）</td>
                <td>① 连续10日内 <strong>3次</strong> 同向异动；<br/>② 连续10日内偏离 <strong>+100%</strong>（或 <strong>-50%</strong>）；<br/>③ 连续30日内偏离 <strong>+200%</strong>（或 <strong>-70%</strong>）</td>
              </tr>
              <tr style="cursor:default;">
                <td style="font-weight:700;">科创板 (688/689)<br/><span style="color:var(--text-muted);font-weight:400;">涨跌幅 ±20%</span></td>
                <td><strong>科创50成份指数</strong><br/><span style="color:var(--text-muted);">sh000688</span></td>
                <td>日收盘涨跌幅 <strong>±15%</strong>(前5，看绝对涨幅) · 日振幅 <strong>30%</strong>(前5) · 日换手 <strong>30%</strong>(前5)</td>
                <td>连续1~3日累计偏离 <strong>±30%</strong>（无涨跌幅限制的新股前5日不纳入）</td>
                <td>① 连续10日内 <strong>3次</strong> 同向异动；<br/>② 连续10日内偏离 <strong>+100%</strong>（或 <strong>-50%</strong>）；<br/>③ 连续30日内偏离 <strong>+200%</strong>（或 <strong>-70%</strong>）</td>
              </tr>
              <tr style="cursor:default;">
                <td style="font-weight:700;">北交所 (8/4/92)<br/><span style="color:var(--text-muted);font-weight:400;">涨跌幅 ±30%</span></td>
                <td><strong>北证50成份指数</strong><br/><span style="color:var(--text-muted);">bj899050</span></td>
                <td>当日涨跌幅 <strong>±20%</strong>(前5) · 当日振幅 <strong>30%</strong>(前5) · 当日换手 <strong>20%</strong>(前5)</td>
                <td>最近1~3个有成交交易日累计偏离 <strong>±40%</strong></td>
                <td>现行规则设重点监控机制，暂未设 100%/200% 定量严重异常波动条款</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
      <div class="theme-grid grid-2-cards" id="anomalyRadarGrid"></div>
    </div>

    <div class="panel">
      <div class="filter-bar">
        <input type="text" id="searchInput" placeholder="搜索代码 / 名称 / 概念 / 行业 / 异动条款 / 涨停过程..." />
        <select id="themeFilter"><option value="">全部题材主线</option></select>
        <select id="industryFilter"><option value="">全部行业</option></select>
        <select id="patternFilter"><option value="">全部封板形态</option></select>
        <select id="boardFilter">
          <option value="">全部板数</option>
          <option value="lianban">仅连板 (≥2板)</option>
          <option value="shouban">仅首板 (1板)</option>
        </select>
        <select id="anomalyFilter">
          <option value="">全部异动与控异动状态</option>
          <option value="any_triggered_today">🔥 今日已触发任一异动（3日异动 + 单日上榜）</option>
          <option value="triggered_3d_today">📢 今日新触发 3 日普通异动（发异动公告）</option>
          <option value="triggered_1d_lhb">📋 今日触发单日龙虎榜公开异动</option>
          <option value="alert_all">🚦 严重异动 + 强控压线 + 高位控异动预警</option>
          <option value="已触严重异动">🚨 已触严重异动（10日重点监控期）</option>
          <option value="强控异动区">🛑 强控异动区（明日涨停必触严重异动）</option>
          <option value="控异动预警">⚠️ 控异动预警（约 1~3 板内触严重异动）</option>
          <option value="普通异动区">普通异动区（近10日有3日异动记录）</option>
          <option value="next_3d">⚡ 明日若涨停预计触发 3 日普通异动</option>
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
        <select id="fundFilter">
          <option value="">全部基本面评级</option>
          <option value="fund_top">🌟 仅绩优高增 / 低估绩优</option>
          <option value="fund_good">📈 仅绩优成长 (高增+低估+盈利增长)</option>
          <option value="fund_profit">✅ 仅持续盈利 (剔除亏损/扣非亏/防ST)</option>
          <option value="fund_risk">⚠️ 仅业绩亏损 / 承压 / 微收防ST</option>
          <option value="fund_st_risk">🚨 仅微收亏损·防年报ST红线</option>
        </select>
        <span id="filterCount" style="color:var(--text-muted);font-size:12.5px;"></span>
      </div>
      <div class="table-wrap">
        <table id="ztTable">
          <thead>
            <tr>
              <th class="center">股票</th>
              <th class="center sortable" data-key="consecutive_boards">连板 / 统计 ↕</th>
              <th class="center sortable" data-key="dev_10d_pct">异动状态 / 偏离与余量 ↕</th>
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
          <optgroup label="📊 公司基本面筛选">
            <option value="fund_top">🌟 仅绩优高增 / 低估绩优</option>
            <option value="fund_good">📈 仅绩优成长 (高增+低估+盈利增长)</option>
            <option value="fund_profit">✅ 仅持续盈利 (剔除亏损/扣非亏/防ST)</option>
            <option value="fund_risk">⚠️ 仅业绩亏损 / 承压 / 微收防ST</option>
            <option value="fund_st_risk">🚨 仅微收亏损·防年报ST红线</option>
          </optgroup>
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

<!-- Mobile Floating Quick-Search & Back-to-Top Buttons -->
<div class="mobile-fab-wrap" id="mobileFabWrap">
  <button type="button" class="mobile-fab-btn primary" id="mobFabSearchBtn" title="全局搜票">🔍<span class="fab-lbl"> 搜票</span></button>
  <button type="button" class="mobile-fab-btn" id="mobFabTopBtn" title="回到顶部">↑<span class="fab-lbl"> 顶部</span></button>
</div>

<!-- Stock Detail Modal -->
<div class="modal-backdrop" id="detailModal">
  <div class="modal">
    <div class="modal-header">
      <div style="min-width:0;flex:1;">
        <h2 id="mTitle" style="margin:0;font-size:19px;"></h2>
      </div>
      <div style="display:flex;align-items:center;gap:6px;flex-shrink:0;">
        <button type="button" class="card-action-btn" id="mGlobalTrackBtn" style="padding:5px 9px;font-size:12px;" title="关闭弹窗并在全站 10 大模块仅锁定追踪该股">🔍 全站追踪</button>
        <button class="modal-close" id="modalCloseBtn">×</button>
      </div>
    </div>
    <div class="modal-meta-strip">
      <div id="mBadges" style="display:flex;flex-wrap:wrap;gap:4px;align-items:center;"></div>
      <div id="mSub" style="font-size:12px;color:var(--text-muted);margin-top:4px;line-height:1.45;"></div>
    </div>
    <div class="summary-box" id="mSummary"></div>
    <div class="detail-kpis" id="mKpis"></div>
    <div id="mFundamentalSection" class="hidden" style="margin-bottom:14px;"></div>
    <div id="mZhangleSection" class="hidden" style="margin-bottom:14px;"></div>
    <div class="chart-box" id="mChartBox">
      <div class="m-chart-head" style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;font-size:12px;color:var(--text-muted);">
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
      <div style="font-size:12px;color:var(--text-muted);font-weight:600;">主营业务 / 多维入选依据</div>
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
const fundByCode = REPORT_DATA.fundamentals_map || {};
const fundToneClass = (tone) => (
  tone === "up" ? "pill-up"
  : (tone === "blue" ? "pill-blue"
  : (tone === "amber" ? "pill-amber"
  : (tone === "down" ? "pill-down" : "pill-gray")))
);
const fundMicroBadge = (code, extraStyle = "") => {
  const f = fundByCode[String(code || "").trim()];
  if (!f || !f.fund_badge || f.fund_grade === "unknown") return "";
  return ` <span class="pill ${fundToneClass(f.fund_tone)}" data-fund-b="1" style="font-size:10px;padding:1px 5px;${extraStyle}" title="${esc(f.fund_summary || f.fund_short || '')}">${esc(f.fund_badge)}</span>`;
};
const fundSubLineHtml = (code) => {
  const f = fundByCode[String(code || "").trim()];
  if (!f || !f.fund_short || f.fund_grade === "unknown") return "";
  const cls = f.st_risk_flag ? "c-down" : (f.is_loss || f.deduct_loss ? "c-amber" : "");
  const per = (f.report_period && f.report_period !== "—") ? `[${f.report_period}] ` : "";
  return `<div class="${cls}" style="font-size:10.5px;${cls ? '' : 'color:var(--text-muted);'}margin-top:2px;line-height:1.35;" title="${esc(f.fund_summary || '')}">${esc(per + f.fund_short)}</div>`;
};
const fundSearchText = (code) => {
  const f = fundByCode[String(code || "").trim()];
  return f ? [f.fund_badge, f.fund_short, f.fund_summary, f.st_risk_note].join(" ") : "";
};
const matchFundFilter = (code, mode) => {
  if (!mode || !String(mode).startsWith("fund_")) return true;
  const f = fundByCode[String(code || "").trim()];
  if (!f || f.fund_grade === "unknown") return false;
  if (mode === "fund_top") return f.fund_grade === "high_growth" || f.fund_grade === "value_quality";
  if (mode === "fund_good") return ["high_growth", "value_quality", "improving"].includes(f.fund_grade);
  if (mode === "fund_profit") return !f.is_loss && !f.st_risk_flag && !f.deduct_loss;
  if (mode === "fund_risk") return Boolean(f.is_loss || f.st_risk_flag || f.deduct_loss || f.fund_grade === "weak");
  if (mode === "fund_st_risk") return Boolean(f.st_risk_flag);
  return true;
};

const renderStockItem = ({ name, code = "", badgesHtml = "", metricHtml = "", sectorHtml = "", subText = "", clickAttr = "", title = "", isStatic = false }) => {
  let resolvedCode = code;
  if (!resolvedCode && !isStatic && clickAttr) {
    const m = String(clickAttr).match(/open(?:LhbOr)?StockModal\('(\d{6})'\)/);
    if (m) resolvedCode = m[1];
  }
  const fObj = resolvedCode ? fundByCode[resolvedCode] : null;
  const finalBadges = (!isStatic && resolvedCode && !String(badgesHtml).includes("data-fund-b"))
    ? `${badgesHtml}${fundMicroBadge(resolvedCode)}`
    : badgesHtml;
  const finalTitle = [title, (fObj && fObj.fund_summary && fObj.fund_grade !== "unknown") ? `【基本面】${fObj.fund_summary}` : ""].filter(Boolean).join(" ｜ ");
  return `
  <div class="stock-item${isStatic ? ' static' : ''}" ${clickAttr}${finalTitle ? ` title="${esc(finalTitle)}"` : ''}>
    <div class="si-row">
      <div class="si-left"><span class="si-name">${esc(name)}</span>${finalBadges}</div>
      ${metricHtml ? `<div class="si-metric">${metricHtml}</div>` : ''}
    </div>
    ${(sectorHtml || subText) ? `<div class="si-row">
      <div class="si-sector">${sectorHtml}</div>
      ${subText ? `<div class="si-sub">${esc(subText)}</div>` : ''}
    </div>` : ''}
  </div>
`;
};
const sectorShortText = (s) => {
  if (!s) return "";
  const i = (s.industry || "").trim();
  const t = (s.primary_theme || "").trim();
  if (t && t !== "独立/公告题材" && t !== "其他/独立题材" && i && i !== t && i !== "其他") return `${i}·${t}`;
  return (i && i !== "其他") ? i : (t || "");
};

// Stock lookup maps across all modules & Global Stock Search state
const stockByCode = {};
REPORT_DATA.zt_stocks.forEach(s => { stockByCode[s.code] = s; });
const lhbByCode = {};
(REPORT_DATA.lhb_stocks || []).forEach(x => { lhbByCode[x.code] = x; });
const ciByCode = {};
(((REPORT_DATA.capital_inflow_radar || {}).items) || []).forEach(x => { if (x.code) ciByCode[x.code] = x; });
const maByCode = {};
(REPORT_DATA.market_ma_align_stocks || []).forEach(x => { if (x.code) maByCode[x.code] = x; });
const ctByCode = {};
(((REPORT_DATA.counter_trend_resisters || {}).items) || []).forEach(x => { if (x.code) ctByCode[x.code] = x; });
const omniByCode = {};
(((REPORT_DATA.omni_picks || {}).items) || []).forEach(x => { if (x.code) omniByCode[x.code] = x; });
const ovByCode = {};
(((REPORT_DATA.omni_verification || {}).items) || []).forEach(x => { if (x.code) ovByCode[x.code] = x; });
const htEnrichedByCode = {};
(((REPORT_DATA.huatai_radar || {}).all_enriched_stocks) || []).forEach(x => { if (x.code) htEnrichedByCode[x.code] = x; });
(((REPORT_DATA.huatai_radar || {}).chip_breakout_pool) || []).forEach(x => { if (x.code && !htEnrichedByCode[x.code]) htEnrichedByCode[x.code] = x; });
(((REPORT_DATA.huatai_radar || {}).td9_green_dip_pool) || []).forEach(x => { if (x.code && !htEnrichedByCode[x.code]) htEnrichedByCode[x.code] = x; });
(((REPORT_DATA.huatai_radar || {}).td9_red_warn_pool) || []).forEach(x => { if (x.code) htEnrichedByCode[x.code] = { ...(htEnrichedByCode[x.code] || {}), ...x }; });
const htFocusByCode = {};
(((REPORT_DATA.huatai_radar || {}).focus_stocks) || []).forEach(x => { if (x.code) htFocusByCode[x.code] = x; });
const zbByCode = {};
(REPORT_DATA.zb_stocks || []).forEach(x => { if (x.code) zbByCode[x.code] = x; });
const dtByCode = {};
(REPORT_DATA.dt_stocks || []).forEach(x => { if (x.code) dtByCode[x.code] = x; });
const prevZtByCode = {};
(REPORT_DATA.prev_zt_stocks || []).forEach(x => { if (x.code) prevZtByCode[x.code] = x; });
const bmHoldingsByCode = {};
(function indexBigMoneyStocks() {
  const bm = REPORT_DATA.big_money_radar || {};
  const ensure = (x) => {
    if (!x || !x.code) return null;
    if (!bmHoldingsByCode[x.code]) {
      bmHoldingsByCode[x.code] = { code: x.code, name: x.name, industry: x.industry || "", concepts: x.concepts || [], notes: [], quote: null };
    }
    if (!bmHoldingsByCode[x.code].industry && x.industry) bmHoldingsByCode[x.code].industry = x.industry;
    if ((!bmHoldingsByCode[x.code].concepts || !bmHoldingsByCode[x.code].concepts.length) && x.concepts && x.concepts.length) {
      bmHoldingsByCode[x.code].concepts = x.concepts;
    }
    return bmHoldingsByCode[x.code];
  };
  (((bm.heavyweights || {}).items) || []).forEach(x => {
    const rec = ensure(x);
    if (rec) {
      rec.quote = x;
      rec.notes.push(`沪深300权重#${x.rank}（权重${Number(x.weight_pct || 0).toFixed(2)}% · 当日${fmtPct(x.pct_chg || 0)} · 主力${fmtYuan(x.main_net_amount || 0)}）`);
    }
  });
  ((((bm.national_team || {}).weight_guard || {}).items) || []).forEach(x => {
    const rec = ensure(x);
    if (rec) {
      if (!rec.quote) rec.quote = x;
      rec.notes.push(`国家队护盘权重阵地[${x.group || '权重'}]（当日${fmtPct(x.pct_chg || 0)} · 主力${fmtYuan(x.main_net_amount || 0)}）`);
    }
  });
  (((bm.national_team || {}).camps) || []).forEach(c => (c.items || []).forEach(x => {
    const rec = ensure(x);
    if (rec) rec.notes.push(`国家队[${c.label}]持仓 ${Number(x.hold_value_yi || 0).toFixed(2)}亿（占流通${Number(x.free_ratio_pct || 0).toFixed(2)}% · ${x.change_action || '持有'}）`);
  }));
  (((bm.institutional_holdings || {}).groups) || []).forEach(g => (g.items || []).forEach(x => {
    const rec = ensure(x);
    if (rec) rec.notes.push(`季报[${g.label}] ${x.org_count || 1}家持仓 ${Number(x.hold_value_yi || 0).toFixed(2)}亿（占流通${Number(x.free_ratio_pct || 0).toFixed(2)}% · ${x.change_action || '持有'}）`);
  }));
})();

(function initTopNavLinks() {
  const prevBtn = document.getElementById("prevReportBtn");
  const pickDateRaw = String(((REPORT_DATA.omni_verification || {}).pick_date) || "").trim();
  const pickYmd = pickDateRaw.replace(/-/g, "");
  if (prevBtn && /^\d{8}$/.test(pickYmd)) {
    prevBtn.href = `zt_report_${pickYmd}.html`;
    prevBtn.textContent = `← 上期(${pickYmd.slice(4, 6)}-${pickYmd.slice(6, 8)})`;
    prevBtn.classList.remove("hidden");
  }
})();

const GLOBAL_Q = { active: false, raw: "", code: "", term: "" };
const ALL_REPORT_STOCKS = new Map();
(function buildGlobalStockIndex() {
  const reg = (code, name, mod) => {
    const c = String(code || "").trim();
    const n = String(name || "").trim();
    if (!c || !n) return;
    if (!ALL_REPORT_STOCKS.has(c)) {
      ALL_REPORT_STOCKS.set(c, { code: c, name: n, normName: n.replace(/Ａ/g, "A").toLowerCase(), mods: new Set() });
    }
    if (mod) ALL_REPORT_STOCKS.get(c).mods.add(mod);
  };
  (REPORT_DATA.zt_stocks || []).forEach(x => reg(x.code, x.name, "涨停"));
  (((REPORT_DATA.capital_inflow_radar || {}).items) || []).forEach(x => reg(x.code, x.name, "高占比资金"));
  (REPORT_DATA.market_ma_align_stocks || []).forEach(x => reg(x.code, x.name, "均线合一"));
  (((REPORT_DATA.counter_trend_resisters || {}).items) || []).forEach(x => reg(x.code, x.name, "逆势抗跌"));
  (REPORT_DATA.lhb_stocks || []).forEach(x => reg(x.code, x.name, "龙虎榜"));
  (REPORT_DATA.zb_stocks || []).forEach(x => reg(x.code, x.name, "炸板"));
  (REPORT_DATA.dt_stocks || []).forEach(x => reg(x.code, x.name, "跌停"));
  (REPORT_DATA.prev_zt_stocks || []).forEach(x => reg(x.code, x.name, "昨涨停"));
  const bm = REPORT_DATA.big_money_radar || {};
  (((bm.heavyweights || {}).items) || []).forEach(x => reg(x.code, x.name, "权重"));
  ((((bm.national_team || {}).weight_guard || {}).items) || []).forEach(x => reg(x.code, x.name, "国家队护盘"));
  (((bm.national_team || {}).camps) || []).forEach(c => (c.items || []).forEach(x => reg(x.code, x.name, c.label)));
  (((bm.institutional_holdings || {}).groups) || []).forEach(g => (g.items || []).forEach(x => reg(x.code, x.name, g.label)));
  (((REPORT_DATA.omni_verification || {}).items) || []).forEach(x => reg(x.code, x.name, "上期严选验证"));
  (((REPORT_DATA.huatai_radar || {}).focus_stocks) || []).forEach(x => reg(x.code, x.name, x.tag || "华泰投研"));
  (((REPORT_DATA.huatai_radar || {}).chip_breakout_pool) || []).forEach(x => reg(x.code, x.name, "筹码单峰突破"));
  (((REPORT_DATA.huatai_radar || {}).td9_green_dip_pool) || []).forEach(x => reg(x.code, x.name, "九转绿吸筹"));
  (((REPORT_DATA.huatai_radar || {}).td9_red_warn_pool) || []).forEach(x => reg(x.code, x.name, "九转红预警"));

  const dl = document.getElementById("globalStockDatalist");
  if (dl) {
    const opts = [];
    ALL_REPORT_STOCKS.forEach(st => {
      const fB = (fundByCode[st.code] || {}).fund_badge;
      const tags = [fB && fB !== "财报待查" ? fB : "", ...Array.from(st.mods).slice(0, 3)].filter(Boolean).join("·");
      opts.push(`<option value="${esc(st.code)} ${esc(st.name)}">${esc(tags)}</option>`);
    });
    dl.innerHTML = opts.join("");
  }
})();

function parseGlobalQuery(rawVal) {
  const s = String(rawVal || "").trim();
  if (!s) return { active: false, raw: "", code: "", term: "" };
  const m = s.match(/^(\d{6})(?:\s+.*)?$/);
  if (m) return { active: true, raw: s, code: m[1], term: m[1] };
  return { active: true, raw: s, code: "", term: s.replace(/Ａ/g, "A").toLowerCase() };
}

function matchGlobalStock(code, name) {
  if (!GLOBAL_Q.active) return true;
  const c = String(code || "").trim();
  if (GLOBAL_Q.code) return c === GLOBAL_Q.code;
  const n = String(name || "").replace(/Ａ/g, "A").toLowerCase();
  return c.toLowerCase().includes(GLOBAL_Q.term) || n.includes(GLOBAL_Q.term);
}

function matchGlobalLeaderName(name) {
  if (!GLOBAL_Q.active) return true;
  const n = String(name || "").replace(/Ａ/g, "A").trim().toLowerCase();
  if (!n) return false;
  if (GLOBAL_Q.code) {
    const st = ALL_REPORT_STOCKS.get(GLOBAL_Q.code);
    return st ? st.normName === n : false;
  }
  return n.includes(GLOBAL_Q.term);
}

function switchReportTab(tabId) {
  const btn = document.querySelector(`.tab-btn[data-tab="${tabId}"]`);
  if (btn) btn.click();
}

// Theme Toggle
const themeBtn = document.getElementById("themeBtn");
themeBtn.addEventListener("click", () => {
  const isDark = document.documentElement.getAttribute("data-theme") === "dark";
  document.documentElement.setAttribute("data-theme", isDark ? "light" : "dark");
  themeBtn.textContent = isDark ? "深色模式" : "浅色模式";
});

// Tab switching (auto-centers active tab pill & resets deep mobile scroll)
document.querySelectorAll(".tab-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    btn.scrollIntoView({ behavior: "smooth", inline: "center", block: "nearest" });
    document.body.classList.toggle("mob-subtab-active", btn.dataset.tab !== "overview");
    if (window.innerWidth <= 768 && btn.dataset.tab !== "overview") {
      const sec = document.getElementById("tab-" + btn.dataset.tab);
      if (sec) sec.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    const target = btn.dataset.tab;
    ["overview", "potential-tab", "cap-inflow-tab", "huatai-tab", "ma-scan-tab", "counter-tab", "policy-tab", "zt-table", "lhb-table", "zbdt-table", "prev-table"].forEach(id => {
      const sec = document.getElementById("tab-" + id);
      if (sec) sec.classList.toggle("hidden", id !== target);
    });
    if (window.innerWidth <= 768 && window.scrollY > 420) {
      const navEl = document.querySelector(".topbar-nav-sticky");
      if (navEl) window.scrollTo({ top: Math.max(0, navEl.offsetTop - 8), behavior: "smooth" });
    }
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

  const isMobileInit = window.innerWidth <= 768;
  wrap.classList.toggle("hidden", isMobileInit);
  if (toggleBtn) {
    toggleBtn.style.display = "inline-flex";
    toggleBtn.textContent = isMobileInit ? "📈 展开趋势放量图" : "📉 收起趋势与放量图";
    toggleBtn.addEventListener("click", () => {
      const hidden = wrap.classList.toggle("hidden");
      toggleBtn.textContent = hidden ? "📈 展开趋势放量图" : "📉 收起趋势与放量图";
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
  const handleMktPointer = (clientX) => {
    const rect = svg.getBoundingClientRect();
    const relX = ((clientX - rect.left) / rect.width) * W;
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
    const px = clientX - rect.left;
    const tipW = Math.min(tooltip.offsetWidth || 280, rect.width - 16);
    tooltip.style.left = Math.max(8, Math.min(rect.width - tipW - 8, px > rect.width * 0.62 ? px - tipW - 10 : px + 10)) + "px";
    tooltip.style.top = "18px";
  };
  svg.addEventListener("mousemove", (evt) => handleMktPointer(evt.clientX));
  svg.addEventListener("touchstart", (evt) => {
    if (evt.touches && evt.touches[0]) handleMktPointer(evt.touches[0].clientX);
  }, { passive: true });
  svg.addEventListener("touchmove", (evt) => {
    if (evt.touches && evt.touches[0]) handleMktPointer(evt.touches[0].clientX);
  }, { passive: true });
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

const OFFICIAL_POLICY_SOURCES = new Set([
  "中国政府网", "财政部", "国家发改委", "中国人民银行", "中国证监会",
  "国务院国资委", "国家统计局", "部委政策库", "新闻联播", "国家队/大行公告"
]);

function policySourceBadge(src) {
  const s = String(src || "").trim();
  if (OFFICIAL_POLICY_SOURCES.has(s)) {
    return `<span class="pill pill-blue" style="font-size:10.5px;padding:1px 6px;" title="中央政府与部委官方一手权威信源">🏛️${esc(s)}</span>`;
  }
  return `<span style="font-size:11px;color:var(--text-muted);">${esc(s)}</span>`;
}

let policyFundingExpanded = false;

function policyDayKey(pubDate) {
  return String(pubDate || "").trim().slice(0, 10);
}

let activeCalendarCat = "all";
(function bindCalendarCatFilter() {
  const bar = document.getElementById("calendarCatFilterBar");
  if (!bar) return;
  bar.querySelectorAll("[data-cal-cat]").forEach(btn => {
    btn.addEventListener("click", () => {
      activeCalendarCat = btn.dataset.calCat || "all";
      bar.querySelectorAll("[data-cal-cat]").forEach(b => b.classList.toggle("active", b === btn));
      renderCalendarTacticsRadar();
    });
  });
})();

function calCategoryPill(cat) {
  if (cat === "重要节假日") return `<span class="pill pill-up">🏮重要节假日</span>`;
  if (cat === "交割结算") return `<span class="pill pill-purple">📉交割与调样</span>`;
  if (cat === "重磅会议") return `<span class="pill pill-blue">🏛️重磅会议/宏观</span>`;
  if (cat === "结账排雷") return `<span class="pill pill-amber">🏦结账与排雷</span>`;
  return `<span class="pill pill-gray">${esc(cat)}</span>`;
}

function calStatusPill(status, label) {
  if (status === "today") return `<span class="pill pill-up" style="font-weight:700;">${esc(label)}</span>`;
  if (status === "imminent") return `<span class="pill pill-amber" style="font-weight:700;">${esc(label)}</span>`;
  if (status === "upcoming") return `<span class="pill pill-blue">${esc(label)}</span>`;
  return `<span class="pill pill-gray">${esc(label)}</span>`;
}

function renderCalendarTacticsRadar() {
  const panel = document.getElementById("calendarTacticsPanel");
  const headEl = document.getElementById("calHeadlineBox");
  const diagEl = document.getElementById("calDiagnosisGrid");
  const evGrid = document.getElementById("calEventsGrid");
  const cntEl = document.getElementById("calEventCountBadge");
  const bar = document.getElementById("calendarCatFilterBar");
  if (!panel || !evGrid) return;

  const cal = REPORT_DATA.calendar_radar || {};
  const allEvents = cal.events || [];
  if (!cal.enabled || !allEvents.length) {
    panel.classList.add("hidden");
    return;
  }
  panel.classList.remove("hidden");

  // Update category filter button counts
  if (bar) {
    const cc = cal.category_counts || {};
    const labelMap = {
      all: `全部关键节点 (${allEvents.length})`,
      "重要节假日": `🏮 重要节假日 (${cc["重要节假日"] || 0})`,
      "交割结算": `📉 期指/期权交割日 (${cc["交割结算"] || 0})`,
      "重磅会议": `🏛️ 重要会议/宏观 (${cc["重磅会议"] || 0})`,
      "结账排雷": `🏦 结账与财报排雷 (${cc["结账排雷"] || 0})`,
    };
    bar.querySelectorAll("[data-cal-cat]").forEach(btn => {
      const k = btn.dataset.calCat || "all";
      if (labelMap[k]) btn.textContent = labelMap[k];
    });
  }

  if (headEl) {
    const phasePills = (cal.active_phase_tags || []).map(t =>
      `<span class="pill ${t.startsWith('🔥') ? 'pill-up' : 'pill-amber'}" style="font-size:11px;">${esc(t)}</span>`
    ).join(" ");
    const pickList = (cal.tactical_picks || []).filter(p => matchGlobalStock(p.code, p.name));
    const pickPills = pickList.map(p =>
      `<span class="pill pill-blue" style="cursor:pointer;font-size:11px;padding:2px 8px;" onclick="openLhbOrStockModal('${esc(p.code)}')"><strong>${esc(p.name)}</strong> ${fmtPct(p.pct_chg)} <span style="opacity:.85;">(${esc(p.tag)})</span>${fundMicroBadge(p.code)}</span>`
    ).join(" ");
    headEl.innerHTML = `
      <div class="summary-box" style="margin-bottom:0;background:var(--surface-2);border:1px solid var(--border);border-left:4px solid var(--up);">
        <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:6px;margin-bottom:6px;">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <strong style="font-size:13.5px;">🧭 当前日历坐标与主力动向总定性（${esc(cal.trade_date || REPORT_DATA.trade_date)}）：</strong>
            ${phasePills}
          </div>
        </div>
        <div style="font-size:12.5px;line-height:1.55;color:var(--text);font-weight:600;">${esc(cal.headline_verdict || "")}</div>
        ${pickPills ? `<div style="margin-top:7px;padding-top:6px;border-top:1px dashed var(--border);display:flex;align-items:center;gap:5px;flex-wrap:wrap;"><span style="font-size:11.5px;color:var(--text-muted);font-weight:600;">🎯 契合当前节点先手特征代表股（绩优+高潜真建仓）：</span>${pickPills}</div>` : ""}
      </div>
    `;
  }

  if (diagEl) {
    if (GLOBAL_Q.active) {
      diagEl.innerHTML = "";
      diagEl.style.marginBottom = "0";
    } else {
      diagEl.style.marginBottom = "12px";
      diagEl.innerHTML = (cal.diagnosis_cards || []).map(c => {
        const bCls = c.tone === "up" ? "pill-up" : (c.tone === "amber" ? "pill-amber" : "pill-blue");
        return `<div class="theme-card" style="background:var(--surface);padding:11px 13px;">
          <div class="theme-head" style="margin-bottom:5px;">
            <div class="theme-name" style="font-size:13px;">${esc(c.title)}</div>
            <span class="pill ${bCls}" style="font-size:10.5px;">${esc(c.badge || "")}</span>
          </div>
          <div style="font-size:12px;line-height:1.52;color:var(--text-muted);">${esc(c.detail || "")}</div>
        </div>`;
      }).join("");
    }
  }

  let evs = allEvents.filter(e => activeCalendarCat === "all" || e.category === activeCalendarCat);
  if (GLOBAL_Q.active) {
    const hitEvs = evs.filter(e => (e.sample_stocks || []).some(s => matchGlobalStock(s.code, s.name)));
    if (hitEvs.length) evs = hitEvs;
  }
  if (cntEl) {
    const immCnt = evs.filter(e => e.status === "today" || e.status === "imminent").length;
    cntEl.textContent = `共展示 ${evs.length} 个关键日历节点（当前正处 / 3日内临近 ${immCnt} 个）`;
  }

  evGrid.innerHTML = evs.map(e => {
    const isHot = e.status === "today" || e.status === "imminent";
    const borderSty = e.status === "today"
      ? "border-color:rgba(220,38,38,0.42);background:var(--surface);"
      : (e.status === "imminent" ? "border-color:rgba(217,119,6,0.38);background:var(--surface);" : "");
    const secPills = (e.focus_sectors || []).map(s => `<span class="pill pill-blue" style="font-size:10px;padding:1px 5px;">${esc(s)}</span>`).join(" ");
    const sampleList = (e.sample_stocks || []).filter(s => !GLOBAL_Q.active || matchGlobalStock(s.code, s.name));
    const stPills = sampleList.map(s =>
      `<span class="pill ${s.pct_chg >= 9.5 ? 'pill-up' : 'pill-gray'}" style="cursor:pointer;font-size:10.5px;" onclick="openLhbOrStockModal('${esc(s.code)}')"><strong>${esc(s.name)}</strong> ${fmtPct(s.pct_chg)}${fundMicroBadge(s.code)}</span>`
    ).join(" ");
    return `<div class="theme-card" style="${borderSty}">
      <div class="theme-head" style="margin-bottom:6px;">
        <div style="display:flex;gap:5px;align-items:center;flex-wrap:wrap;">
          ${calStatusPill(e.status, e.offset_label)}
          ${calCategoryPill(e.category)}
          ${policyLevelPill(e.impact_level)}
        </div>
        <span class="pill pill-gray" style="font-size:10.5px;">📅 ${esc(e.date_display)}</span>
      </div>
      <div style="font-weight:700;font-size:13.5px;margin-bottom:5px;color:var(--text);">${esc(e.title)}</div>
      <div style="font-size:11.5px;color:var(--text-muted);line-height:1.48;margin-bottom:6px;"><strong>📖 历年主力规律：</strong>${esc(e.main_force_rule || "")}</div>
      <div class="ci-dual-note" style="${isHot ? 'border-left:3px solid var(--up);' : ''}"><strong>💡 实盘主力动向判断：</strong>${esc(e.live_action_note || "")}</div>
      ${(secPills || stPills) ? `<div style="margin-top:7px;display:flex;gap:4px;flex-wrap:wrap;align-items:center;">
        ${secPills ? `<span style="font-size:11px;color:var(--text-muted);">敏感方向:</span> ${secPills}` : ""}
        ${stPills ? `<span style="font-size:11px;color:var(--text-muted);margin-left:4px;">先手代表:</span> ${stPills}` : ""}
      </div>` : ""}
    </div>`;
  }).join("") || `<div class="theme-card" style="grid-column:1/-1;"><div style="font-size:12px;color:var(--text-muted);">当前类别筛选下暂无关键日期节点。</div></div>`;
}
renderCalendarTacticsRadar();

function renderPolicyFundingCards() {
  const grid = document.getElementById("policyFundingGrid");
  const expBtn = document.getElementById("policyFundingExpandBtn");
  if (!grid) return;
  let fItems = (REPORT_DATA.policy_items || []).filter(p => p.has_state_funding);
  // Sort strictly by latest date (YYYY-MM-DD) first so older dates always stay behind;
  // within the same date, prioritize strong funding -> official .gov.cn source -> scale -> ZT resonance -> exact timestamp
  fItems.sort((a, b) => {
    const da = policyDayKey(a.pub_date);
    const db = policyDayKey(b.pub_date);
    if (db !== da) return db.localeCompare(da);
    const fa = a.funding_level === "💰强资金落地" ? 0 : 1;
    const fb = b.funding_level === "💰强资金落地" ? 0 : 1;
    if (fa !== fb) return fa - fb;
    const oa = OFFICIAL_POLICY_SOURCES.has(a.source) ? 0 : 1;
    const ob = OFFICIAL_POLICY_SOURCES.has(b.source) ? 0 : 1;
    if (oa !== ob) return oa - ob;
    const aa = Number(a.funding_amount_max_yi || 0);
    const ab = Number(b.funding_amount_max_yi || 0);
    if (ab !== aa) return ab - aa;
    return ((b.matched_zt_codes || []).length - (a.matched_zt_codes || []).length) || String(b.pub_date || "").localeCompare(String(a.pub_date || ""));
  });
  if (GLOBAL_Q.active) {
    fItems = fItems.filter(p =>
      (p.matched_zt_codes || []).some(c => matchGlobalStock(c, (stockByCode[c] || {}).name || "")) ||
      (p.matched_zt_names || []).some(nm => matchGlobalStock("", nm))
    );
  }
  if (!fItems.length) {
    if (expBtn) expBtn.classList.add("hidden");
    grid.innerHTML = `<div class="theme-card" style="grid-column:1/-1;"><div style="font-size:12px;color:var(--text-muted);">${GLOBAL_Q.active ? '当前检索股票暂无关联的国家资金投入政策条目。' : '当期政策以方向定调与行业监管为主，暂未监测到新增明确财政拨款/特别国债/国资基金等大额国家资金投入公告。'}</div></div>`;
    return;
  }
  const defaultLimit = 12;
  if (expBtn) {
    if (!GLOBAL_Q.active && fItems.length > defaultLimit) {
      expBtn.classList.remove("hidden");
      expBtn.textContent = policyFundingExpanded ? `收起早期条目（仅看最新 ${defaultLimit} 条）` : `展开全部 ${fItems.length} 条资金政策（按时间先后）`;
      expBtn.onclick = () => {
        policyFundingExpanded = !policyFundingExpanded;
        renderPolicyFundingCards();
      };
    } else {
      expBtn.classList.add("hidden");
    }
  }
  const showFItems = (GLOBAL_Q.active || policyFundingExpanded) ? fItems : fItems.slice(0, defaultLimit);
  grid.innerHTML = showFItems.map(p => {
    const titleHtml = p.url
      ? `<a href="${esc(p.url)}" target="_blank" rel="noopener" style="color:var(--blue);font-weight:700;text-decoration:none;font-size:13px;">${esc(p.title)} ↗</a>`
      : `<strong style="font-size:13px;">${esc(p.title)}</strong>`;
    const typePills = (p.funding_types || []).map(t => `<span class="pill pill-amber" style="font-size:10.5px;">${esc(t)}</span>`).join(" ");
    const amtPills = (p.funding_amounts || []).map(a => `<span class="pill pill-up" style="font-size:10.5px;">规模:${esc(a)}</span>`).join(" ");
    const secPills = (p.mapped_sectors || []).map(s => `<span class="pill pill-blue" style="font-size:10.5px;">${esc(s)}</span>`).join(" ");
    const matchedCodes = (p.matched_zt_codes || []).filter(code => matchGlobalStock(code, (stockByCode[code] || {}).name || ""));
    const ztChips = (GLOBAL_Q.active ? matchedCodes : matchedCodes.slice(0, 4)).map(code => {
      const s = stockByCode[code];
      if (!s) return "";
      const secTxt = sectorShortText(s);
      const fObj = fundByCode[s.code];
      const fLbl = fObj && fObj.fund_badge && fObj.fund_grade !== "unknown" ? ` · ${fObj.fund_badge}` : "";
      const tipTxt = [secTxt, fObj && fObj.fund_summary ? fObj.fund_summary : ""].filter(Boolean).join(" ｜ ");
      return `<span class="pill pill-up" style="cursor:pointer;font-size:10.5px;" onclick="openStockModal('${s.code}')" title="${esc(tipTxt)}">${esc(s.name)}${secTxt ? '<span style="opacity:0.78;font-weight:400;">·' + esc(s.industry || s.primary_theme) + esc(fLbl) + '</span>' : esc(fLbl)}</span>`;
    }).join(" ");
    return `<div class="theme-card" style="${p.funding_level === '💰强资金落地' ? 'border-color:rgba(220,38,38,0.35);' : ''}">
      <div class="theme-head" style="margin-bottom:6px;">
        <div style="display:flex;gap:4px;flex-wrap:wrap;align-items:center;">${policyFundingPill(p.funding_level)} ${policyLevelPill(p.level)}</div>
        <div style="display:flex;gap:4px;align-items:center;flex-wrap:wrap;">
          <span class="pill pill-gray" style="font-size:10.5px;">📅 ${esc(p.pub_date || REPORT_DATA.trade_date)}</span>
          ${policySourceBadge(p.source)}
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
    if (!s || !matchGlobalStock(s.code, s.name)) return "";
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
    const srcTag = it.source && OFFICIAL_POLICY_SOURCES.has(it.source)
      ? `<span class="pill pill-blue" style="font-size:10px;padding:0 4px;margin-right:4px;">🏛️${esc(it.source)}</span>`
      : (it.source ? `<span class="pill pill-gray" style="font-size:10px;padding:0 4px;margin-right:4px;">${esc(it.source)}</span>` : "");
    return `<div style="font-size:12px;color:var(--text-muted);margin-bottom:4px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${esc((dtTxt ? '[' + dtTxt + '] ' : '') + (it.source ? '【' + it.source + '】' : '') + it.title)}">
      ${dtTxt ? `<span class="pill pill-gray" style="font-size:10px;padding:0 4px;margin-right:4px;">${esc(dtTxt.slice(5))}</span>` : ''}${srcTag}${esc(it.title)}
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
    <div class="stock-list" style="margin-top:8px;max-height:240px;overflow-y:auto;">
      ${chips || '<span style="font-size:11.5px;color:var(--text-muted);">当日暂无直接共振涨停股（可关注后续发酵）</span>'}
    </div>
  </div>`;
}

renderPolicyFundingCards();

const policySignals = REPORT_DATA.policy_signals || [];
function renderPolicySignalGrids() {
  const filteredSigs = GLOBAL_Q.active
    ? policySignals.filter(sig => (sig.matched_zt_codes || []).some(c => matchGlobalStock(c, (stockByCode[c] || {}).name || "")))
    : policySignals;
  const ovEl = document.getElementById("overviewPolicyGrid");
  if (ovEl) {
    ovEl.innerHTML = filteredSigs.length
      ? (GLOBAL_Q.active ? filteredSigs : filteredSigs.slice(0, 6)).map(renderPolicySignalCard).join("")
      : `<div style="color:var(--text-muted);font-size:12.5px;">${GLOBAL_Q.active ? '当前检索股票暂无直接共振的国家政策板块' : '暂无国家政策数据'}</div>`;
  }
  const pgEl = document.getElementById("policySignalGrid");
  if (pgEl) {
    pgEl.innerHTML = filteredSigs.length
      ? filteredSigs.map(renderPolicySignalCard).join("")
      : `<div style="color:var(--text-muted);font-size:12.5px;">${GLOBAL_Q.active ? '当前检索股票暂无直接共振的国家政策板块' : '暂无国家政策共振信号'}</div>`;
  }
}
renderPolicySignalGrids();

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
  const sk = (document.getElementById("policySortSelect") || {}).value || "date_desc";
  const rows = (REPORT_DATA.policy_items || []).filter(p => {
    if (GLOBAL_Q.active) {
      const hitPolicy = (p.matched_zt_codes || []).some(c => matchGlobalStock(c, (stockByCode[c] || {}).name || "")) ||
        (p.matched_zt_names || []).some(nm => matchGlobalStock("", nm));
      if (!hitPolicy) return false;
    }
    if (ff === "funding_all" && !p.has_state_funding) return false;
    if (ff === "funding_strong" && p.funding_level !== "💰强资金落地") return false;
    if (ff === "official_only" && !OFFICIAL_POLICY_SOURCES.has(p.source)) return false;
    if (lv && p.level !== lv) return false;
    if (src && p.source !== src) return false;
    if (sec && !(p.mapped_sectors || []).includes(sec)) return false;
    if (q) {
      const hay = [p.title, p.summary, p.source, p.funding_level, ...(p.funding_types||[]), ...(p.funding_amounts||[]), ...(p.mapped_sectors||[]), ...(p.matched_zt_names||[])].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
  const lvlRank = { "S级·高层定调": 0, "A级·部委政策": 1, "B级·产业催化": 2 };
  rows.sort((a, b) => {
    const oa = OFFICIAL_POLICY_SOURCES.has(a.source) ? 0 : 1;
    const ob = OFFICIAL_POLICY_SOURCES.has(b.source) ? 0 : 1;
    const fa = a.funding_level === "💰强资金落地" ? 0 : (a.has_state_funding ? 1 : 2);
    const fb = b.funding_level === "💰强资金落地" ? 0 : (b.has_state_funding ? 1 : 2);
    const da = policyDayKey(a.pub_date);
    const db = policyDayKey(b.pub_date);
    if (sk === "date_desc") {
      return db.localeCompare(da) || (fa - fb) || (oa - ob) || ((lvlRank[a.level] ?? 9) - (lvlRank[b.level] ?? 9)) || String(b.pub_date || "").localeCompare(String(a.pub_date || ""));
    }
    if (sk === "zt_resonance") {
      return ((b.matched_zt_codes || []).length - (a.matched_zt_codes || []).length) || db.localeCompare(da) || (fa - fb) || (oa - ob);
    }
    if (sk === "official_first") {
      return (oa - ob) || db.localeCompare(da) || ((lvlRank[a.level] ?? 9) - (lvlRank[b.level] ?? 9)) || (fa - fb);
    }
    // capital_first (concrete state funding -> latest date -> official authoritative source -> level -> scale)
    return (fa - fb) || db.localeCompare(da) || (oa - ob) || ((lvlRank[a.level] ?? 9) - (lvlRank[b.level] ?? 9)) || (Number(b.funding_amount_max_yi || 0) - Number(a.funding_amount_max_yi || 0));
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
    const ztHtml = (p.matched_zt_codes || []).filter(code => matchGlobalStock(code, (stockByCode[code] || {}).name || "")).map(code => {
      const s = stockByCode[code];
      if (!s) return "";
      const secLbl = s.industry && s.industry !== "其他" ? s.industry : s.primary_theme;
      const fObj = fundByCode[s.code];
      const fLbl = fObj && fObj.fund_badge && fObj.fund_grade !== "unknown" ? `·${fObj.fund_badge}` : "";
      const tipTxt = [sectorShortText(s), fObj && fObj.fund_summary ? fObj.fund_summary : ""].filter(Boolean).join(" ｜ ");
      return `<span class="pill pill-up" style="cursor:pointer;margin:2px;" onclick="openStockModal('${s.code}')" title="${esc(tipTxt)}">${esc(s.name)}${secLbl ? '<span style="opacity:0.78;font-weight:400;">(' + esc(secLbl) + esc(fLbl) + ')</span>' : esc(fLbl)}</span>`;
    }).join("") || `<span style="color:var(--text-muted);font-size:11.5px;">—</span>`;
    return `<tr style="cursor:default;">
      <td class="center">
        <div>${policyLevelPill(p.level)}</div>
        ${p.has_state_funding ? `<div style="margin-top:3px;">${policyFundingPill(p.funding_level)}</div>` : ''}
        <div style="margin-top:4px;">${policySourceBadge(p.source)}</div>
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
["policySearch", "policyFundingFilter", "policyLevelFilter", "policySourceFilter", "policySectorFilter", "policySortSelect"].forEach(id => {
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

  const guardItems = (wg.items || []).filter(x => matchGlobalStock(x.code, x.name));
  const guardCardsHtml = guardItems.map(x => {
    const grpCls = x.group === "国有大行" ? "pill-blue" : (x.group.includes("险资") ? "pill-purple" : "pill-gray");
    const sigShort = x.signal_tag.includes("护盘") ? "🛡️护盘" : (x.signal_tag.includes("托底") ? "📈托底" : (x.signal_tag.includes("承压") ? "📉承压" : ""));
    return renderStockItem({
      name: x.name,
      badgesHtml: `<span class="pill ${grpCls}" style="font-size:10px;padding:1px 5px;">${esc(x.group)}</span>${sigShort ? `<span class="pill ${x.pct_chg >= 0 ? 'pill-up' : 'pill-amber'}" style="font-size:10px;padding:1px 5px;">${sigShort}</span>` : ''}`,
      metricHtml: `<span class="${x.pct_chg >= 0 ? 'c-up' : 'c-down'}">${fmtPct(x.pct_chg)}</span>`,
      sectorHtml: "",
      subText: `主力${fmtYuan(x.main_net_amount)} · 5日${fmtYuan(x.main_net_5d)}`,
      clickAttr: `onclick="openLhbOrStockModal('${esc(x.code)}')"`,
    });
  }).join("");

  // 1A. Huijin/Guoxin broad-ETF real-money sweep banner inside top ETF section (#ntBroadEtfBanner)
  const broadBanner = document.getElementById("ntBroadEtfBanner");
  if (broadBanner) {
    if (GLOBAL_Q.active || !eg.enabled) {
      broadBanner.innerHTML = "";
    } else {
      const topBroadChips = (eg.core_inflows || []).slice(0, 4).map(x =>
        `<span class="pill pill-up" style="font-size:11px;">${esc(x.name)} ${fmtFlow(x.net_inflow_yi)} (${fmtPct(x.pct_chg)})</span>`
      ).join(" ");
      broadBanner.innerHTML = `<div style="padding:8px 12px;border-radius:8px;background:var(--surface-2);border:1px solid var(--border);display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;">
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
          <strong style="font-size:12.5px;">🛡️ 中央汇金 / 国新 · 宽基与央企ETF扫货信号：</strong>
          <span class="pill ${etfSigCls}">${esc(eg.signal_label || '宽基申赎监测')}</span>
          <span class="pill ${eg.broad_net_yi >= 0 ? 'pill-up' : 'pill-amber'}" style="font-size:11px;">宽基ETF合计净申赎 ${fmtFlow(eg.broad_net_yi)}</span>
          ${etfSummaryPills}
        </div>
        <div style="display:flex;gap:4px;flex-wrap:wrap;">${topBroadChips}</div>
      </div>`;
    }
  }

  // 1B. Bottom Heavyweight Guard cards (#ntGuardGrid inside bottom #bigMoneyRadarPanel)
  const guardGrid = document.getElementById("ntGuardGrid");
  if (guardGrid) {
    guardGrid.innerHTML = `
      <div class="theme-card" style="grid-column:1/-1;">
        <div class="theme-head">
          <div class="theme-name">🏦 国有六大行 / 国资险资 / 中字头 · 大权重护盘阵地（14只核心护盘篮子）</div>
          <span class="pill ${wSigCls}">${esc(wg.signal_label || '权重阵地监测')}</span>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-bottom:8px;">
          <span class="pill pill-blue" style="font-size:11px;">📅 ${esc(wg.trade_date || nt.trade_date)}</span>
          <span class="pill ${wg.avg_pct >= 0 ? 'pill-up' : 'pill-gray'}" style="font-size:11px;">14权重涨${wg.up_count||0}/${wg.total_count||14} · 均涨${fmtPct(wg.avg_pct||0)}</span>
          <span class="pill ${wg.bank_avg_pct >= 0 ? 'pill-up' : 'pill-gray'}" style="font-size:11px;">六大行均涨${fmtPct(wg.bank_avg_pct||0)} · 主力${fmtFlow(wg.bank_main_yi||0)}</span>
          <span class="pill ${wg.main_net_yi >= 0 ? 'pill-up' : 'pill-amber'}" style="font-size:11px;">全组主力${fmtFlow(wg.main_net_yi||0)}</span>
        </div>
        <div class="stock-grid stock-list" style="display:grid;max-height:260px;overflow-y:auto;">${guardCardsHtml || '<span style="font-size:12px;color:var(--text-muted);">当前检索股票不在 14 只国家队核心权重护盘篮子中</span>'}</div>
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
  if (descEl) descEl.textContent = GLOBAL_Q.active ? "全局搜票模式：已跨全部五大国家队阵营联合检索该股持仓" : (camp.desc || "");
  const q = ((document.getElementById("ntCampSearch") || {}).value || "").trim().toLowerCase();
  const af = (document.getElementById("ntCampActFilter") || {}).value || "";
  const sk = (document.getElementById("ntCampSort") || {}).value || "default";
  const sourceItems = GLOBAL_Q.active
    ? camps.flatMap(c => (c.items || []).map(it => ({ ...it, _campLabel: c.label })))
    : (camp.items || []);
  const rows = sourceItems.filter(x => {
    if (!matchGlobalStock(x.code, x.name)) return false;
    if (af.startsWith("fund_") && !matchFundFilter(x.code, af)) return false;
    if (af === "add" && !["新进", "增仓"].includes(x.change_action)) return false;
    if (af === "new" && x.change_action !== "新进") return false;
    if (af === "cut" && x.change_action !== "减仓") return false;
    if (q) {
      const hay = [x.code, x.name, x.industry, ...(x.concepts || []), x.holders_text, x.change_action, fundSearchText(x.code)].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
  if (sk !== "default") {
    const actRank = { "新进": 0, "增仓": 1, "不变": 2, "减仓": 3 };
    rows.sort((a, b) => {
      if (sk === "free_ratio") return (Number(b.free_ratio_pct || 0) - Number(a.free_ratio_pct || 0)) || (Number(b.hold_value_yi || 0) - Number(a.hold_value_yi || 0));
      if (sk === "new_first") return ((actRank[a.change_action] ?? 2) - (actRank[b.change_action] ?? 2)) || (Number(b.hold_value_yi || 0) - Number(a.hold_value_yi || 0));
      if (sk === "delta_shares") return (Number(b.delta_shares_wan || 0) - Number(a.delta_shares_wan || 0)) || (Number(b.hold_value_yi || 0) - Number(a.hold_value_yi || 0));
      return Number(b.hold_value_yi || 0) - Number(a.hold_value_yi || 0);
    });
  }
  const cntEl = document.getElementById("ntCampCount");
  if (cntEl) cntEl.textContent = GLOBAL_Q.active ? `全局匹配 ${rows.length} 条国家队持仓` : `显示 ${rows.length} / ${(camp.items || []).length} 只（${camp.label}）`;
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
    return `<tr onclick="openLhbOrStockModal('${esc(x.code)}')">
      <td class="center">${idx + 1}</td>
      <td><div><strong>${esc(x.name)}</strong> <span style="color:var(--text-muted);font-size:11px;">${esc(x.code)}</span>${fundMicroBadge(x.code)}${x._campLabel ? ` <span class="pill pill-purple" style="font-size:10px;padding:1px 4px;">${esc(x._campLabel)}</span>` : ''}</div>${fundSubLineHtml(x.code)}</td>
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

["ntCampSearch", "ntCampActFilter", "ntCampSort"].forEach(id => {
  const el = document.getElementById(id);
  if (el) { el.addEventListener("input", renderNationalTeamCampTable); el.addEventListener("change", renderNationalTeamCampTable); }
});
(function bindNtCampExpandBtn() {
  const btn = document.getElementById("ntCampExpandBtn");
  const wrap = document.getElementById("ntCampTableWrap");
  if (!btn || !wrap) return;
  let expanded = false;
  btn.addEventListener("click", () => {
    expanded = !expanded;
    wrap.style.maxHeight = expanded ? "none" : "480px";
    btn.textContent = expanded ? "收起滚动窗口" : "展开全部行";
  });
})();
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
  if (etfSec) etfSec.classList.toggle("hidden", !ef.enabled || GLOBAL_Q.active);
  if (ef.enabled && !GLOBAL_Q.active) {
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
    const buildHwChips = (arr, isUp) => (arr || []).filter(x => matchGlobalStock(x.code, x.name)).map(x => renderStockItem({
      name: x.name,
      badgesHtml: `<span class="pill pill-gray" style="font-size:10px;padding:1px 5px;">权重${Number(x.weight_pct).toFixed(2)}%</span>`,
      metricHtml: `<span class="${isUp ? 'c-up' : 'c-down'}">${fmtPct(x.pct_chg)}</span>`,
      sectorHtml: sectorMicroTag(x.industry, (x.concepts || [])[0] || ""),
      subText: `主力${fmtYuan(x.main_net_amount)} · 贡献${x.index_impact_bps >= 0 ? '+' : ''}${Number(x.index_impact_bps).toFixed(2)}`,
      clickAttr: `onclick="openLhbOrStockModal('${esc(x.code)}')"`,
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
    if (!matchGlobalStock(x.code, x.name)) return false;
    if (!q) return true;
    const hay = [x.code, x.name, x.industry, ...(x.concepts||[]), x.signal_tag, fundSearchText(x.code)].join(" ").toLowerCase();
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
    return `<tr onclick="openLhbOrStockModal('${esc(x.code)}')">
      <td class="center"><strong>#${x.rank}</strong></td>
      <td><div><strong>${esc(x.name)}</strong> <span style="color:var(--text-muted);font-size:11px;">${esc(x.code)}</span>${fundMicroBadge(x.code)}</div>${fundSubLineHtml(x.code)}</td>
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
  const groups = ih.groups || [];
  const grp = groups.find(g => g.key === activeInstGroupKey) || groups[0];
  if (!grp) return;
  const q = ((document.getElementById("bmInstSearch") || {}).value || "").trim().toLowerCase();
  const af = (document.getElementById("bmInstActFilter") || {}).value || "";
  const sk = (document.getElementById("bmInstSort") || {}).value || "hold_value";
  const sourceItems = GLOBAL_Q.active
    ? groups.flatMap(g => (g.items || []).map(it => ({ ...it, _grpLabel: g.label })))
    : (grp.items || []);
  const rows = sourceItems.filter(x => {
    if (!matchGlobalStock(x.code, x.name)) return false;
    if (af.startsWith("fund_") && !matchFundFilter(x.code, af)) return false;
    if (af === "add" && !["增仓", "新进"].includes(x.change_action)) return false;
    if (af === "cut" && x.change_action !== "减仓") return false;
    if (q) {
      const hay = [x.code, x.name, x.industry, ...(x.concepts||[]), x.change_action, fundSearchText(x.code)].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
  rows.sort((a, b) => {
    if (sk === "org_count") return (Number(b.org_count || 0) - Number(a.org_count || 0)) || (Number(b.hold_value_yi || 0) - Number(a.hold_value_yi || 0));
    if (sk === "change_value") return (Number(b.change_value_yi || 0) - Number(a.change_value_yi || 0)) || (Number(b.hold_value_yi || 0) - Number(a.hold_value_yi || 0));
    if (sk === "free_ratio") return (Number(b.free_ratio_pct || 0) - Number(a.free_ratio_pct || 0)) || (Number(b.hold_value_yi || 0) - Number(a.hold_value_yi || 0));
    return (Number(b.hold_value_yi || 0) - Number(a.hold_value_yi || 0)) || (Number(b.org_count || 0) - Number(a.org_count || 0));
  });
  const cntEl = document.getElementById("bmInstCount");
  if (cntEl) cntEl.textContent = GLOBAL_Q.active ? `全局匹配 ${rows.length} 条机构重仓记录` : `显示 ${rows.length} / ${(grp.items||[]).length} 只（${grp.label}）`;
  const tbody = document.getElementById("bmInstTbody");
  if (!tbody) return;
  tbody.innerHTML = rows.map((x, idx) => {
    const cPills = (x.concepts || []).slice(0, 2).map(c =>
      `<span class="pill pill-blue" style="font-size:10px;padding:1px 4px;margin:1px 2px 0 0;">${esc(c)}</span>`
    ).join("");
    const actCls = x.change_action === "新进" ? "pill-up" : (x.change_action === "增仓" ? "pill-blue" : (x.change_action === "减仓" ? "pill-amber" : "pill-gray"));
    return `<tr onclick="openLhbOrStockModal('${esc(x.code)}')">
      <td class="center">${idx + 1}</td>
      <td><div><strong>${esc(x.name)}</strong> <span style="color:var(--text-muted);font-size:11px;">${esc(x.code)}</span>${fundMicroBadge(x.code)}${x._grpLabel ? ` <span class="pill pill-purple" style="font-size:10px;padding:1px 4px;">${esc(x._grpLabel)}</span>` : ''}</div>${fundSubLineHtml(x.code)}</td>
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
["bmInstSearch", "bmInstActFilter", "bmInstSort"].forEach(id => {
  const el = document.getElementById(id);
  if (el) { el.addEventListener("input", renderInstTable); el.addEventListener("change", renderInstTable); }
});
(function bindBmInstExpandBtn() {
  const btn = document.getElementById("bmInstExpandBtn");
  const wrap = document.getElementById("bmInstTableWrap");
  if (!btn || !wrap) return;
  let expanded = false;
  btn.addEventListener("click", () => {
    expanded = !expanded;
    wrap.style.maxHeight = expanded ? "none" : "460px";
    btn.textContent = expanded ? "收起滚动窗口" : "展开全部行";
  });
})();
renderBigMoneyRadar();

// Render Ladder
function renderLadder() {
  const ladderBox = document.getElementById("ladderBox");
  if (!ladderBox) return;
  const rowsHtml = Object.entries(REPORT_DATA.ladder).map(([bucket, codes]) => {
    const matchedCodes = codes.filter(code => {
      const s = stockByCode[code];
      return s && matchGlobalStock(s.code, s.name);
    });
    if (GLOBAL_Q.active && !matchedCodes.length) return "";
    const cls = bucket.includes("连板") ? "" : (bucket.includes("反包") ? "secondary" : "neutral");
    const chips = matchedCodes.map(code => {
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
      <div class="ladder-badge ${cls}">${esc(bucket)} (${matchedCodes.length})</div>
      <div class="stock-grid">${chips}</div>
    </div>`;
  }).filter(Boolean).join("");
  ladderBox.innerHTML = rowsHtml || `<div style="font-size:12.5px;color:var(--text-muted);">当前检索股票不在当日涨停连板梯队中</div>`;
}
renderLadder();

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

  const inflowSource = (snap.top_inflow_concepts || []).filter(b => {
    if (!GLOBAL_Q.active) return true;
    const ztHit = byName[(b.leader || "").replace(/Ａ/g, "A").trim()];
    return ztHit ? matchGlobalStock(ztHit.code, ztHit.name) : matchGlobalLeaderName(b.leader);
  });
  const inflowRows = inflowSource.map(b => {
    const ztHit = byName[(b.leader || "").replace(/Ａ/g, "A").trim()];
    const ztFund = ztHit ? fundByCode[ztHit.code] : null;
    const leaderHtml = ztHit
      ? `<span class="pill pill-up" style="cursor:pointer;" onclick="openStockModal('${ztHit.code}')" title="${esc(ztFund && ztFund.fund_summary ? ztFund.fund_summary : '')}">${esc(b.leader)} (涨停${ztHit.industry ? '·' + esc(ztHit.industry) : ''}${ztFund && ztFund.fund_badge ? '·' + esc(ztFund.fund_badge) : ''})</span>`
      : `<span>${esc(b.leader || '-')}</span>`;
    return `<tr style="cursor:default;">
      <td style="font-weight:600;">${esc(b.name)}</td>
      <td class="num ${b.net_yi >= 0 ? 'c-up' : 'c-down'}" style="font-weight:700;">${b.net_yi >= 0 ? '+' : ''}${Number(b.net_yi).toFixed(1)}亿</td>
      <td class="num ${b.pct_chg >= 0 ? 'c-up' : 'c-down'}">${fmtPct(b.pct_chg)}</td>
      <td class="center">${leaderHtml}</td>
    </tr>`;
  }).join("") || `<tr><td colspan="4" class="center" style="color:var(--text-muted);">当前检索股票未位列同花顺 Top8 概念官方领涨股</td></tr>`;

  const ledStocks = REPORT_DATA.zt_stocks.filter(s => (s.ths_led_boards || []).length > 0 && matchGlobalStock(s.code, s.name));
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
function renderThemeClusters() {
  const themeGrid = document.getElementById("themeGrid");
  if (!themeGrid) return;
  const html = REPORT_DATA.theme_clusters.map(cl => {
    const matchedCodes = cl.codes.filter(code => {
      const s = stockByCode[code];
      return s && matchGlobalStock(s.code, s.name);
    });
    if (GLOBAL_Q.active && !matchedCodes.length) return "";
    const chips = matchedCodes.map(code => {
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
        <div class="theme-name">${esc(cl.theme)} <span class="pill pill-blue">全组${cl.count}只${GLOBAL_Q.active ? ' · 命中' + matchedCodes.length : ''}</span></div>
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
  }).filter(Boolean).join("");
  themeGrid.innerHTML = html || `<div style="font-size:12.5px;color:var(--text-muted);">当前检索股票未归入当日涨停题材主线</div>`;
}
renderThemeClusters();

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
  if (st === "已触严重异动") {
    const lbl = s.severe_direction === "down" ? "严重异动(超跌监控)" : "严重异动";
    return ` <span class="pill pill-up" style="font-size:10px;padding:1px 5px;" title="${esc(s.anomaly_control_note||'')}">${lbl}</span>`;
  }
  if (st === "强控异动区") return ` <span class="pill pill-up" style="font-size:10px;padding:1px 5px;" title="${esc(s.anomaly_control_note||'')}">强控压线</span>`;
  if (st === "控异动预警") return ` <span class="pill pill-amber" style="font-size:10px;padding:1px 5px;" title="${esc(s.anomaly_control_note||'')}">控异动预警</span>`;
  if (s.triggered_3d_today) return ` <span class="pill pill-blue" style="font-size:10px;padding:1px 5px;" title="${esc(s.trigger_3d_clause||s.anomaly_control_note||'')}">📢触3日异动</span>`;
  return "";
}

function filterZtByAnomaly(val) {
  const sel = document.getElementById("anomalyFilter");
  const inp = document.getElementById("searchInput");
  if (sel) sel.value = val;
  if (inp) inp.value = "";
  renderZtTable();
  const tbl = document.getElementById("ztTable");
  if (tbl) tbl.closest(".panel")?.scrollIntoView({ behavior: "smooth", block: "start" });
}

function formatZtAnomalyCell(s) {
  const st = s.anomaly_control_stage || "安全区间";
  const lim = Number(s.normal_anomaly_10d_limit || 0);
  const cnt = Number(s.normal_anomaly_10d_count || 0);
  const cntStr = lim > 0 ? `${cnt}/${lim}次` : `${cnt}次`;
  const pills = [];
  if (st === "已触严重异动") {
    pills.push(s.severe_direction === "down"
      ? `<span class="pill pill-amber" title="${esc(s.anomaly_control_note||'')}">📉负向严重异动监控</span>`
      : `<span class="pill pill-up" title="${esc(s.anomaly_control_note||'')}">🚨已触严重异动</span>`);
  } else if (st === "强控异动区") {
    const cap = (s.next_day_safe_gain_pct !== null && s.next_day_safe_gain_pct !== undefined)
      ? `≤${fmtPct(s.next_day_safe_gain_pct)}`
      : "压异动";
    pills.push(`<span class="pill pill-up" title="${esc(s.anomaly_control_note||'')}">🛑明日压线${cap}</span>`);
  } else if (st === "控异动预警") {
    const bd = s.est_boards_to_severe ? `·约剩${Number(s.est_boards_to_severe).toFixed(1)}板` : "";
    pills.push(`<span class="pill pill-amber" title="${esc(s.anomaly_control_note||'')}">⚠️控异动预警${bd}</span>`);
  }
  if (s.triggered_3d_today) {
    pills.push(`<span class="pill pill-blue" style="font-size:10px;padding:1px 5px;" title="${esc(s.trigger_3d_clause||'')}">📢今触3日异动</span>`);
  } else if (s.triggered_1d_lhb_today && (s.lhb_1d_clauses || []).length) {
    pills.push(`<span class="pill pill-gray" style="font-size:10px;padding:1px 5px;" title="单日龙虎榜公开项(不计入严重异动次数)：${esc((s.lhb_1d_clauses||[]).join('、'))}">📋${esc(s.lhb_1d_clauses[0])}</span>`);
  } else if (!pills.length) {
    if (cnt >= 1) {
      pills.push(`<span class="pill pill-blue" style="font-size:10px;padding:1px 5px;">近10日${cntStr}</span>`);
    } else {
      pills.push(`<span style="font-size:11px;color:var(--text-muted);">安全区间</span>`);
    }
  }
  const d3 = Number(s.dev_3d_pct || 0);
  const d10 = Number(s.dev_10d_pct || 0);
  const sub = `${s.dev_3d_days || 3}日${fmtPct(d3)} · 10日${fmtPct(d10)}${cnt > 0 ? `(${cntStr})` : ""}`;
  return `<div style="display:flex;gap:3px;justify-content:center;flex-wrap:wrap;">${pills.join("")}</div>
    <div style="font-size:10.5px;color:var(--text-muted);margin-top:2px;white-space:nowrap;" title="对应基准指数：${esc(s.anomaly_benchmark||'-')}">${esc(sub)}</div>`;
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
  const fundF = (document.getElementById("fundFilter") || {}).value || "";

  let rows = REPORT_DATA.zt_stocks.filter(s => {
    if (!matchGlobalStock(s.code, s.name)) return false;
    if (fundF && !matchFundFilter(s.code, fundF)) return false;
    if (tf && s.primary_theme !== tf) return false;
    if (indf && s.industry !== indf) return false;
    if (pf && s.seal_pattern !== pf) return false;
    if (bf === "lianban" && s.consecutive_boards < 2) return false;
    if (bf === "shouban" && s.consecutive_boards >= 2) return false;
    if (af === "any_triggered_today" && !(s.triggered_3d_today || s.triggered_1d_lhb_today || s.triggered_severe_today)) return false;
    if (af === "triggered_3d_today" && !s.triggered_3d_today) return false;
    if (af === "triggered_1d_lhb" && !s.triggered_1d_lhb_today) return false;
    if (af === "next_3d" && !s.next_zt_triggers_3d) return false;
    if (af === "alert_all" && !["已触严重异动", "强控异动区", "控异动预警"].includes(s.anomaly_control_stage)) return false;
    if (af && !["any_triggered_today", "triggered_3d_today", "triggered_1d_lhb", "next_3d", "alert_all"].includes(af) && s.anomaly_control_stage !== af) return false;
    if (mf === "all_hits" && (!s.ma_align_stage || s.ma_align_stage === "未粘合")) return false;
    if (mf === "all_4" && !(s.ma_align_stage || "").startsWith("四线")) return false;
    if (mf === "all_3" && !(s.ma_align_stage || "").startsWith("三线")) return false;
    if (mf && !["all_hits", "all_4", "all_3"].includes(mf) && s.ma_align_stage !== mf) return false;
    if (stf === "add" && !["🔥持续加单", "🔄回封加码"].includes(s.seal_trend_tag)) return false;
    if (stf === "steady" && s.seal_trend_tag !== "🔒稳固锁板") return false;
    if (stf === "drop" && s.seal_trend_tag !== "⚠️大幅撤单") return false;
    if (q) {
      const hay = [
        s.code, s.name, s.primary_theme, s.industry, s.seal_pattern, s.seal_trend_tag, s.seal_change_note,
        s.process_summary, s.anomaly_control_stage, s.anomaly_control_note, s.trigger_3d_clause,
        ...(s.lhb_1d_clauses || []), s.tightest_severe_rule, s.ma_align_stage, s.ma_align_note, ...(s.concepts||[]),
        fundSearchText(s.code),
      ].join(" ").toLowerCase();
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
        <div style="font-weight:700;">${esc(s.name)}${fundMicroBadge(s.code)}${s.fuyao_hot_rank > 0 ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 5px;">🔥热#' + s.fuyao_hot_rank + '</span>' : ''}${maAlignMicroBadge(s)}${anomalyMicroBadge(s)}${(s.ths_led_boards && s.ths_led_boards.length) ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 5px;" title="同花顺领涨:' + esc(s.ths_led_boards.join('、')) + '">同花顺领涨</span>' : ''}${s.on_lhb ? ' <span class="pill pill-amber" style="font-size:10px;padding:1px 5px;">榜</span>' : ''}${s.breakout_250d ? ' <span class="pill pill-blue" style="font-size:10px;padding:1px 4px;">新高</span>' : ''}${s.unlock_warning ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 5px;">解禁</span>' : ''}${s.reduce_warning ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 5px;">减持</span>' : ''}</div>
        <div style="font-size:11px;color:var(--text-muted);">${esc(s.code)} · ${esc(s.board_type)}${s.industry ? ' · ' + esc(s.industry) : ''}${s.ma_status ? ' · ' + esc(s.ma_status) : ''}</div>
        ${fundSubLineHtml(s.code)}
      </td>
      <td class="center">
        <span class="pill ${s.consecutive_boards >= 2 ? 'pill-up' : 'pill-gray'}">${esc(s.zt_stats_label)}</span>
        <div style="font-size:11px;color:var(--text-muted);margin-top:2px;">+${s.pct_chg.toFixed(2)}%</div>
      </td>
      <td class="center">${formatZtAnomalyCell(s)}</td>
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

["searchInput", "themeFilter", "industryFilter", "patternFilter", "boardFilter", "anomalyFilter", "maAlignFilter", "sealTrendFilter", "fundFilter"].forEach(id => {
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

(function bindAnomRulesToggle() {
  const btn = document.getElementById("anomRulesToggleBtn");
  const wrap = document.getElementById("anomRulesMatrixWrap");
  if (!btn || !wrap) return;
  btn.addEventListener("click", () => {
    const hidden = wrap.classList.toggle("hidden");
    btn.textContent = hidden ? "📖 展开沪深北三级异动官方规则详解" : "🔼 收起三级异动官方规则详解";
  });
})();

function renderAnomalyRadar() {
  const grid = document.getElementById("anomalyRadarGrid");
  const sumBar = document.getElementById("anomalySummaryBar");
  if (!grid) return;
  const ztPool = REPORT_DATA.zt_stocks.filter(s => matchGlobalStock(s.code, s.name));
  if (GLOBAL_Q.active && !ztPool.length) {
    if (sumBar) sumBar.innerHTML = "";
    grid.innerHTML = `<div class="theme-card" style="grid-column:1/-1;"><div style="font-size:12px;color:var(--text-muted);">当前检索股票不在当日涨停股池中，暂无涨停异动与控异动记录。</div></div>`;
    return;
  }

  const severeList = ztPool
    .filter(s => s.anomaly_control_stage === "已触严重异动")
    .sort((a, b) => (a.severe_direction === "down" ? 1 : 0) - (b.severe_direction === "down" ? 1 : 0) || (b.dev_10d_pct - a.dev_10d_pct));
  const hardCtrlList = ztPool
    .filter(s => s.anomaly_control_stage === "强控异动区")
    .sort((a, b) => (Number(a.next_day_safe_gain_pct ?? 99) - Number(b.next_day_safe_gain_pct ?? 99)) || (b.dev_10d_pct - a.dev_10d_pct));
  const warnCtrlList = ztPool
    .filter(s => s.anomaly_control_stage === "控异动预警")
    .sort((a, b) => (Number(a.est_boards_to_severe ?? 99) - Number(b.est_boards_to_severe ?? 99)) || (b.dev_10d_pct - a.dev_10d_pct));
  const trig3dTodayList = ztPool
    .filter(s => Boolean(s.triggered_3d_today))
    .sort((a, b) => (b.consecutive_boards - a.consecutive_boards) || (b.dev_3d_pct - a.dev_3d_pct));
  const trig1dLhbList = ztPool
    .filter(s => Boolean(s.triggered_1d_lhb_today))
    .sort((a, b) => (b.consecutive_boards - a.consecutive_boards) || (b.pct_chg - a.pct_chg));
  const priorOrNear3dList = ztPool
    .filter(s => !s.triggered_3d_today && ((Number(s.normal_anomaly_10d_count || 0) >= 1) || (Number(s.dev_3d_pct || 0) >= 18.0)))
    .sort((a, b) => (b.normal_anomaly_10d_count - a.normal_anomaly_10d_count) || (b.dev_3d_pct - a.dev_3d_pct));
  const next3dCount = ztPool.filter(s => Boolean(s.next_zt_triggers_3d)).length;

  if (sumBar) {
    sumBar.innerHTML = `
      <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
        <span style="font-size:11.5px;color:var(--text-muted);font-weight:600;">点击联动筛选下表：</span>
        <span class="pill pill-up" style="cursor:pointer;" onclick="filterZtByAnomaly('已触严重异动')">🚨 已触严重异动/监控期 ${severeList.length} 只</span>
        <span class="pill pill-up" style="cursor:pointer;" onclick="filterZtByAnomaly('强控异动区')">🛑 明日强控压异动 ${hardCtrlList.length} 只</span>
        <span class="pill pill-amber" style="cursor:pointer;" onclick="filterZtByAnomaly('控异动预警')">⚠️ 高位控异动预警(≤3板) ${warnCtrlList.length} 只</span>
        <span class="pill pill-blue" style="cursor:pointer;" onclick="filterZtByAnomaly('triggered_3d_today')">📢 今日触发3日普通异动 ${trig3dTodayList.length} 只</span>
        <span class="pill pill-gray" style="cursor:pointer;" onclick="filterZtByAnomaly('triggered_1d_lhb')">📋 今日单日龙虎榜公开项 ${trig1dLhbList.length} 只</span>
        <span class="pill pill-purple" style="cursor:pointer;" onclick="filterZtByAnomaly('next_3d')">⚡ 明日涨停预计触3日异动 ${next3dCount} 只</span>
        <button type="button" class="card-action-btn" onclick="filterZtByAnomaly('')">显示全部 (${ztPool.length})</button>
      </div>
    `;
  }

  // Card 1: 已触严重异动监控期 + 明日强控压异动临界
  const c1Items = [...hardCtrlList, ...severeList];
  const c1Html = c1Items.map(s => {
    const isHard = s.anomaly_control_stage === "强控异动区";
    const isDownSev = !isHard && s.severe_direction === "down";
    const tagPill = isHard
      ? `<span class="pill pill-up">🛑明日压线 ≤${fmtPct(s.next_day_safe_gain_pct)}</span>`
      : (isDownSev
          ? `<span class="pill pill-amber">📉负向-50%严重异动监控期</span>`
          : `<span class="pill pill-up">🚨正向严重异动监控期</span>`);
    const limTxt = s.normal_anomaly_10d_limit > 0 ? `${s.normal_anomaly_10d_count}/${s.normal_anomaly_10d_limit}次` : `${s.normal_anomaly_10d_count}次`;
    return `<div class="stock-item" onclick="openStockModal('${s.code}')">
      <div class="si-row">
        <div class="si-left">
          <span class="si-name">${esc(s.name)}</span>
          <span style="font-size:11px;color:var(--text-muted);">${esc(s.code)}</span>
          ${boardPermMicroBadge(s.board_type)}${fundMicroBadge(s.code)}
          <span class="pill pill-gray" style="font-size:10px;padding:1px 5px;">${esc(s.zt_stats_label)}</span>
        </div>
        <div class="si-metric">${tagPill}</div>
      </div>
      <div class="si-row">
        <div class="si-sector">${sectorMicroTag(s.industry, s.primary_theme)}</div>
        <div class="si-sub">基准:${esc(s.anomaly_benchmark)} · 10日${fmtPct(s.dev_10d_pct)} / 30日${fmtPct(s.dev_30d_pct)} · 正向${limTxt}</div>
      </div>
      <div class="ci-dual-note">${esc(s.anomaly_control_note || "")}</div>
    </div>`;
  }).join("");

  // Card 2: 高位控异动预警（预计 1.1~3.0 板内触及严重异动红线）
  const c2Html = warnCtrlList.map(s => {
    const bdTxt = s.est_boards_to_severe
      ? `约剩 ${Number(s.est_boards_to_severe).toFixed(1)} 板触【${s.tightest_severe_rule || '严重异动'}】`
      : `逼近【${s.tightest_severe_rule || '严重异动'}】`;
    const limTxt = s.normal_anomaly_10d_limit > 0 ? `${s.normal_anomaly_10d_count}/${s.normal_anomaly_10d_limit}次` : `${s.normal_anomaly_10d_count}次`;
    const posHist = (s.recent_normal_triggers || []).filter(r => r.direction === "up").map(r => `${r.date.slice(5)}(${fmtPct(r.dev_pct)})`).join("、");
    return `<div class="stock-item" onclick="openStockModal('${s.code}')">
      <div class="si-row">
        <div class="si-left">
          <span class="si-name">${esc(s.name)}</span>
          <span style="font-size:11px;color:var(--text-muted);">${esc(s.code)}</span>
          ${boardPermMicroBadge(s.board_type)}${fundMicroBadge(s.code)}
          <span class="pill ${s.consecutive_boards >= 2 ? 'pill-up' : 'pill-gray'}" style="font-size:10px;padding:1px 5px;">${esc(s.zt_stats_label)}</span>
          ${s.triggered_3d_today ? '<span class="pill pill-blue" style="font-size:10px;padding:1px 5px;">📢今触3日异动</span>' : ''}
        </div>
        <div class="si-metric"><span class="pill pill-amber">${esc(bdTxt)}</span></div>
      </div>
      <div class="si-row">
        <div class="si-sector">${sectorMicroTag(s.industry, s.primary_theme)}</div>
        <div class="si-sub">10日<strong>${fmtPct(s.dev_10d_pct)}</strong> · 30日${fmtPct(s.dev_30d_pct)} · 10日同正向<strong>${limTxt}</strong></div>
      </div>
      <div class="ci-dual-note">明日若涨停尚不触严重异动；${posHist ? `近10日已触发正向3日异动日：<strong>${esc(posHist)}</strong>` : `累计偏离已进入高位预警区（基准:${esc(s.anomaly_benchmark)}）`}</div>
    </div>`;
  }).join("");

  // Card 3: 今日正式触发「3日普通异常波动」全清单（发异动公告 + 3日龙虎榜 · 今日重置周期）
  const c3Html = trig3dTodayList.map(s => {
    const limTxt = s.normal_anomaly_10d_limit > 0 ? `10日第 ${s.normal_anomaly_10d_count}/${s.normal_anomaly_10d_limit} 次` : `10日第 ${s.normal_anomaly_10d_count} 次`;
    const onLhb3d = (s.lhb_reasons || []).some(r => r.includes("连续三") || r.includes("连续3"));
    return `<div class="stock-item" onclick="openStockModal('${s.code}')">
      <div class="si-row">
        <div class="si-left">
          <span class="si-name">${esc(s.name)}</span>
          <span style="font-size:11px;color:var(--text-muted);">${esc(s.code)}</span>
          ${boardPermMicroBadge(s.board_type)}${fundMicroBadge(s.code)}
          <span class="pill ${s.consecutive_boards >= 2 ? 'pill-up' : 'pill-gray'}" style="font-size:10px;padding:1px 5px;">${esc(s.zt_stats_label)}</span>
          ${onLhb3d ? '<span class="pill pill-blue" style="font-size:10px;padding:1px 5px;">✅3日龙虎榜已披露</span>' : ''}
        </div>
        <div class="si-metric"><span class="pill pill-blue">${s.dev_3d_days || 3}日偏离 ${fmtPct(s.dev_3d_pct)}</span></div>
      </div>
      <div class="si-row">
        <div class="si-sector">${sectorMicroTag(s.industry, s.primary_theme)} <span class="pill pill-gray" style="font-size:10px;padding:1px 5px;">${esc(limTxt)}</span></div>
        <div class="si-sub">10日${fmtPct(s.dev_10d_pct)}${s.est_boards_to_severe ? ` · 距严重异动约${Number(s.est_boards_to_severe).toFixed(1)}板` : ""}</div>
      </div>
      <div class="ci-dual-note">📢 <strong>触发条款：</strong>${esc(s.trigger_3d_clause || `连续3日涨幅偏离${fmtPct(s.dev_3d_pct)}`)}（今日收盘后3日周期清零重新起算）</div>
    </div>`;
  }).join("");
  const c3Expand = trig3dTodayList.length > 6
    ? `<button type="button" class="card-action-btn" onclick="toggleMaCardExpand('anomCard3List', this)">展开全部 ${trig3dTodayList.length} 只</button>`
    : "";

  // Card 4: 今日触发「单日龙虎榜公开异动」& 前期异动未清零/逼近3日阈值清单
  const c4CombinedMap = new Map();
  priorOrNear3dList.forEach(s => c4CombinedMap.set(s.code, { s, kind: "near3d" }));
  trig1dLhbList.forEach(s => {
    if (c4CombinedMap.has(s.code)) c4CombinedMap.get(s.code).also1d = true;
    else if (!s.triggered_3d_today) c4CombinedMap.set(s.code, { s, kind: "lhb1d", also1d: true });
  });
  // Also include stocks that triggered BOTH 3d and 1d LHB today at the end with dual tag so 0 single-day LHB items are missed
  trig1dLhbList.forEach(s => {
    if (s.triggered_3d_today && !c4CombinedMap.has(s.code)) {
      c4CombinedMap.set(s.code, { s, kind: "both1d3d", also1d: true });
    }
  });
  const c4Entries = Array.from(c4CombinedMap.values());
  const c4Html = c4Entries.map(({ s, kind }) => {
    const c1dPills = (s.lhb_1d_clauses || []).map(c =>
      `<span class="pill pill-amber" style="font-size:10px;padding:1px 5px;">📋${esc(c)}</span>`
    ).join(" ");
    const limTxt = s.normal_anomaly_10d_limit > 0 ? `${s.normal_anomaly_10d_count}/${s.normal_anomaly_10d_limit}次` : `${s.normal_anomaly_10d_count}次`;
    let detailLine = "";
    if (kind === "near3d") {
      const posHist = (s.recent_normal_triggers || []).filter(r => r.direction === "up").map(r => `${r.date.slice(5)}(${fmtPct(r.dev_pct)})`).join("、");
      const nxtTxt = s.next_zt_triggers_3d ? `明日若涨停预计累计偏离 <strong>${fmtPct(s.next_zt_dev_3d_pct)}</strong> 将触发新一轮3日普通异动` : "";
      detailLine = [posHist ? `前期已触3日异动(${posHist}，累计${limTxt})` : `当前${s.dev_3d_days || 3}日累计偏离 ${fmtPct(s.dev_3d_pct)} 逼近3日阈值`, nxtTxt].filter(Boolean).join("；");
    } else if (kind === "both1d3d") {
      detailLine = `今日同时触发【3日普通异动】与单日龙虎榜条款（${(s.lhb_1d_clauses || []).join("、")}）`;
    } else {
      detailLine = `今日触发单日龙虎榜公开披露条款（不发异动公告、不计入10日严重异动同向次数）${s.next_zt_triggers_3d ? `；明日若连板预计3日偏离达${fmtPct(s.next_zt_dev_3d_pct)}将触发3日普通异动` : ""}`;
    }
    return `<div class="stock-item" onclick="openStockModal('${s.code}')">
      <div class="si-row">
        <div class="si-left">
          <span class="si-name">${esc(s.name)}</span>
          <span style="font-size:11px;color:var(--text-muted);">${esc(s.code)}</span>
          ${boardPermMicroBadge(s.board_type)}${fundMicroBadge(s.code)}
          <span class="pill ${s.consecutive_boards >= 2 ? 'pill-up' : 'pill-gray'}" style="font-size:10px;padding:1px 5px;">${esc(s.zt_stats_label)}</span>
          ${c1dPills}
        </div>
        <div class="si-metric"><span style="font-size:12px;" class="${s.dev_3d_pct >= 18 ? 'c-up' : 'c-blue'}">${s.dev_3d_days || 3}日 ${fmtPct(s.dev_3d_pct)}</span></div>
      </div>
      <div class="si-row">
        <div class="si-sector">${sectorMicroTag(s.industry, s.primary_theme)}</div>
        <div class="si-sub">10日${fmtPct(s.dev_10d_pct)}${s.normal_anomaly_10d_count > 0 ? ` · 近10日${limTxt}` : ""}</div>
      </div>
      <div class="ci-dual-note">${detailLine}</div>
    </div>`;
  }).join("");
  const c4Expand = c4Entries.length > 6
    ? `<button type="button" class="card-action-btn" onclick="toggleMaCardExpand('anomCard4List', this)">展开全部 ${c4Entries.length} 只</button>`
    : "";

  grid.innerHTML = `
    <div class="theme-card">
      <div class="theme-head">
        <div class="theme-name"><span class="pill pill-up">🚨 已触严重异动监控 &amp; 🛑 明日强控压线</span> <span class="pill pill-gray">${c1Items.length} 只</span></div>
        ${c1Items.length ? `<button type="button" class="card-action-btn" onclick="filterZtByAnomaly('${hardCtrlList.length ? '强控异动区' : '已触严重异动'}')">下表筛选</button>` : ""}
      </div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;">已触及 10日+100%(-50%) / 30日+200%(-70%) / 10日同向4次(双创3次)进入重点监控期，或明日继续涨停将直接触发严重异动需精准控收盘涨幅</div>
      <div class="stock-list">${c1Html || '<span style="font-size:11.5px;color:var(--text-muted);">当日涨停池无已触严重异动或明日单日必触严重异动标的</span>'}</div>
    </div>

    <div class="theme-card">
      <div class="theme-head">
        <div class="theme-name"><span class="pill pill-amber">⚠️ 高位控异动预警（预计 1~3 板内触严重异动）</span> <span class="pill pill-gray">${warnCtrlList.length} 只</span></div>
        ${warnCtrlList.length ? `<button type="button" class="card-action-btn" onclick="filterZtByAnomaly('控异动预警')">下表筛选</button>` : ""}
      </div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;">明日单板尚不触严重异动，但 10日偏离 ≥60% / 30日 ≥140% / 近10日已累计 ≥2 次同正向异动，后续 1~3 连板将面临压异动大考</div>
      <div class="stock-list">${c2Html || '<span style="font-size:11.5px;color:var(--text-muted);">当日暂无 1~3 板内逼近严重异动红线的预警标的</span>'}</div>
    </div>

    <div class="theme-card">
      <div class="theme-head">
        <div class="theme-name"><span class="pill pill-blue">📢 今日正式触发「3日普通异常波动」清单</span> <span class="pill pill-gray">${trig3dTodayList.length} 只</span></div>
        <div style="display:flex;gap:5px;align-items:center;">
          ${c3Expand}
          ${trig3dTodayList.length ? `<button type="button" class="card-action-btn" onclick="filterZtByAnomaly('triggered_3d_today')">下表筛选</button>` : ""}
        </div>
      </div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;">今日收盘累计偏离已达主板 ±20%（或30倍换手）/ 双创 ±30% / 北交 ±40%：须发《股票交易异常波动公告》+ 披露3日龙虎榜，今日收盘后3日周期清零重算</div>
      <div id="anomCard3List" class="stock-list${trig3dTodayList.length > 6 ? ' scrollable' : ''}">${c3Html || '<span style="font-size:11.5px;color:var(--text-muted);">当日无触发 3 日普通异常波动的涨停股</span>'}</div>
    </div>

    <div class="theme-card">
      <div class="theme-head">
        <div class="theme-name"><span class="pill pill-purple">📋 今日单日龙虎榜异动 &amp; 前期异动滚算清单</span> <span class="pill pill-gray">${c4Entries.length} 只</span></div>
        <div style="display:flex;gap:5px;align-items:center;">
          ${c4Expand}
          ${trig1dLhbList.length ? `<button type="button" class="card-action-btn" onclick="filterZtByAnomaly('triggered_1d_lhb')">下表看单日榜</button>` : ""}
        </div>
      </div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;">列举今日触发单日龙虎榜公开项（日偏离≥7% / 双创日涨幅≥15% / 振幅≥15%·30% / 换手≥20%·30%，不计入严重异动次数）及近10日已有异动记录或紧贴3日阈值标的</div>
      <div id="anomCard4List" class="stock-list${c4Entries.length > 6 ? ' scrollable' : ''}">${c4Html || '<span style="font-size:11.5px;color:var(--text-muted);">当日暂无单日龙虎榜公开异动标的</span>'}</div>
    </div>
  `;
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
  const ztMaPool = REPORT_DATA.zt_stocks.filter(s => matchGlobalStock(s.code, s.name));
  const anyHit = ztMaPool.some(s => s.ma_align_stage && s.ma_align_stage !== "未粘合");
  if (!anyHit) {
    grid.innerHTML = `<div class="theme-card" style="grid-column:1/-1;">
      <div class="theme-head"><div class="theme-name"><span class="pill pill-gray">${GLOBAL_Q.active ? '当前检索股票在涨停池中未命中四线/三线合一' : '当日涨停池暂无四线/三线合一标的'}</span></div></div>
      <div style="font-size:12px;color:var(--text-muted);">${GLOBAL_Q.active ? '若该股为非涨停均线合一标的，可切换至「🧲 全市场四线/三线合一」页签查看。' : '当日涨停股均处于均线发散或超跌反抽结构，暂无 MA5/10/20/60 或 MA5/10/20 高度粘合突破标的。'}</div>
    </div>`;
    return;
  }
  grid.innerHTML = groups.map(([stage, desc]) => {
    const is4 = stage.startsWith("四线");
    const items = ztMaPool
      .filter(s => s.ma_align_stage === stage)
      .sort((a, b) => (is4 ? (a.ma4_spread_pct - b.ma4_spread_pct) : (a.ma3_spread_pct - b.ma3_spread_pct)));
    if (GLOBAL_Q.active && !items.length) return "";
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
  }).filter(Boolean).join("");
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
  const cardsHtml = tiers.map(([tierName, desc]) => {
    const items = REPORT_DATA.zt_stocks
      .filter(s => s.potential_tier === tierName && matchGlobalStock(s.code, s.name))
      .sort((a, b) => (b.potential_score - a.potential_score) || (b.main_net_amount - a.main_net_amount));
    if (GLOBAL_Q.active && !items.length) return "";
    const showList = GLOBAL_Q.active ? items : items.slice(0, 8);
    const chips = showList.map(s => renderStockItem({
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
  }).filter(Boolean).join("");
  grid.innerHTML = cardsHtml || `<div class="theme-card" style="grid-column:1/-1;"><div style="font-size:12px;color:var(--text-muted);">当前检索股票不在今日涨停潜力观察池中。</div></div>`;
}

function renderPotentialTable() {
  const q = (document.getElementById("potSearch").value || "").trim().toLowerCase();
  const tf = document.getElementById("potTierFilter").value;
  const fundF = (document.getElementById("potFundFilter") || {}).value || "";
  const sk = document.getElementById("potSortSelect").value;
  let rows = REPORT_DATA.zt_stocks.filter(s => {
    if (!matchGlobalStock(s.code, s.name)) return false;
    if (fundF && !matchFundFilter(s.code, fundF)) return false;
    if (tf && s.potential_tier !== tf) return false;
    if (q) {
      const hay = [s.code, s.name, s.primary_theme, s.industry, ...(s.concepts||[]), s.potential_tier, ...(s.potential_highlights||[]), ...(s.potential_risks||[]), fundSearchText(s.code)].join(" ").toLowerCase();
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
        <div style="font-weight:700;">${esc(s.name)}${fundMicroBadge(s.code)}${boardPermMicroBadge(s.board_type)}${maAlignMicroBadge(s)}${anomalyMicroBadge(s)}${s.on_lhb ? ' <span class="pill pill-amber" style="font-size:10px;padding:1px 4px;">榜</span>' : ''}${s.breakout_250d ? ' <span class="pill pill-blue" style="font-size:10px;padding:1px 4px;">新高</span>' : ''}${s.unlock_warning ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 4px;">解禁</span>' : ''}${s.reduce_warning ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 4px;">减持</span>' : ''}</div>
        <div style="font-size:11px;color:var(--text-muted);">${esc(s.code)}${s.industry ? ' · <strong>' + esc(s.industry) + '</strong>' : ''}${s.real_free_mv ? ' · 实流' + fmtYuan(s.real_free_mv) : ''}${s.ma_status ? ' · ' + esc(s.ma_status) : ''}</div>
        ${fundSubLineHtml(s.code)}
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
["potSearch", "potTierFilter", "potFundFilter", "potSortSelect"].forEach(id => {
  const el = document.getElementById(id);
  if (el) { el.addEventListener("input", renderPotentialTable); el.addEventListener("change", renderPotentialTable); }
});
renderAnomalyRadar();
renderMaAlignRadar();
renderPotentialTierCards();
renderPotentialTable();

// Blue-chip / slow-moving mega-cap classifier for Full-Market MA scan & Capital Inflow
const MA_BLUECHIP_CORE_IND = new Set([
  "银行", "煤炭", "煤炭行业", "石油石化", "石油行业", "采掘行业",
  "钢铁", "钢铁行业", "公用事业", "电力", "电力行业", "燃气", "水务",
  "交通运输", "航运港口", "铁路公路", "航空机场", "证券", "保险"
]);
function isBlueChipMaStock(x) {
  const ind = (x.industry || "").trim();
  const sub = (x.sub_industry || "").trim();
  const mvYi = Number(x.circulating_mv || 0) / 1e8;
  if (MA_BLUECHIP_CORE_IND.has(ind)) return true;
  if (ind === "非银金融" && (/保险|证券|信托/.test(sub) || mvYi >= 200)) return true;
  if ((ind === "建筑装饰" || ind === "工程建设") && mvYi >= 150) return true;
  if ((ind === "房地产" || ind === "房地产开发" || ind === "房地产服务") && mvYi >= 300) return true;
  if (mvYi >= 800) return true;
  return false;
}

function maStageShortPill(stage) {
  if (stage === "四线合一·刚突破") return `<span class="pill pill-up" style="font-size:10px;padding:1px 5px;">四线突破</span>`;
  if (stage === "四线合一·紧密粘合") return `<span class="pill pill-purple" style="font-size:10px;padding:1px 5px;">四线粘合</span>`;
  if (stage === "三线合一·刚突破") return `<span class="pill pill-blue" style="font-size:10px;padding:1px 5px;">三线突破</span>`;
  if (stage === "三线合一·紧密粘合") return `<span class="pill pill-amber" style="font-size:10px;padding:1px 5px;">三线粘合</span>`;
  return "";
}

function zhangleMicroBadges(x) {
  if (!x) return "";
  let h = "";
  if (x.huatai_tag) {
    h += ` <span class="pill pill-amber" style="font-size:10px;padding:1px 5px;" title="华泰研究所看多方向 / 实地调研 / 金股覆盖">${esc(x.huatai_tag)}</span>`;
  }
  if (x.order_split_tag === "🐋超大单主导扫货") {
    h += ` <span class="pill pill-up" style="font-size:10px;padding:1px 5px;" title="超大单(机构/大游资)主导大比例净买入">🐋超大单</span>`;
  } else if (x.order_split_tag === "🚨主力出·小单散户接") {
    h += ` <span class="pill pill-amber" style="font-size:10px;padding:1px 5px;" title="主力资金净流出，小单散户净买入接盘">🚨散户接</span>`;
  }
  if (x.chip_peak_tag === "单峰密集突破") {
    h += ` <span class="pill pill-blue" style="font-size:10px;padding:1px 5px;" title="CYQ 90%筹码单峰密集且获利盘突破">⛰️单峰突破</span>`;
  } else if (x.chip_peak_tag === "单峰极度锁仓") {
    h += ` <span class="pill pill-purple" style="font-size:10px;padding:1px 5px;" title="CYQ 90%筹码极度集中锁仓">🔒单峰锁仓</span>`;
  }
  const tdc = Number(x.td9_count || 0);
  if (tdc >= 8) {
    h += ` <span class="pill pill-amber" style="font-size:10px;padding:1px 5px;" title="神奇九转高位预警(${esc(x.td9_label)})">🔥九转${esc(x.td9_label)}</span>`;
  } else if (tdc <= -6) {
    h += ` <span class="pill pill-blue" style="font-size:10px;padding:1px 5px;" title="神奇九转下跌衰竭企稳观察(${esc(x.td9_label)})">💎九转${esc(x.td9_label)}</span>`;
  }
  return h;
}

let maCardSortMode = "quality_score";
(function bindMaCardSortBar() {
  const bar = document.getElementById("maCardSortBar");
  if (!bar) return;
  bar.querySelectorAll("[data-ma-csort]").forEach(btn => {
    btn.addEventListener("click", () => {
      maCardSortMode = btn.dataset.maCsort || "quality_score";
      bar.querySelectorAll("[data-ma-csort]").forEach(b => b.classList.toggle("active", b === btn));
      renderMarketMaScanSummary();
    });
  });
})();

function sortMaCardItems(arr) {
  const copy = [...arr];
  copy.sort((a, b) => {
    if (maCardSortMode === "pct_desc") return (Number(b.pct_chg || 0) - Number(a.pct_chg || 0)) || (Number(b.quality_score || 0) - Number(a.quality_score || 0));
    if (maCardSortMode === "pct_asc") return (Number(a.pct_chg || 0) - Number(b.pct_chg || 0)) || (Number(b.quality_score || 0) - Number(a.quality_score || 0));
    if (maCardSortMode === "tightest") {
      const sa = (a.ma_align_stage || "").startsWith("四线") ? Number(a.ma4_spread_pct || 999) : Number(a.ma3_spread_pct || 999);
      const sb = (b.ma_align_stage || "").startsWith("四线") ? Number(b.ma4_spread_pct || 999) : Number(b.ma3_spread_pct || 999);
      return (sa - sb) || (Number(b.quality_score || 0) - Number(a.quality_score || 0));
    }
    if (maCardSortMode === "vol_desc") return (Number(b.vol_ratio_5d || 0) - Number(a.vol_ratio_5d || 0)) || (Number(b.pct_chg || 0) - Number(a.pct_chg || 0));
    return (Number(b.quality_score || 0) - Number(a.quality_score || 0)) || (Number(b.pct_chg || 0) - Number(a.pct_chg || 0));
  });
  return copy;
}

// Render Full-Market 四线合一 / 三线合一 Tab
function renderMarketMaScanSummary() {
  const meta = REPORT_DATA.market_ma_scan_meta || {};
  const rawList = REPORT_DATA.market_ma_align_stocks || [];
  const list = rawList.filter(x => matchGlobalStock(x.code, x.name));
  const metaEl = document.getElementById("maScanMeta");
  const grid = document.getElementById("marketMaSummaryGrid");
  if (!grid) return;
  if (!meta.enabled && !rawList.length) {
    grid.innerHTML = `<div class="theme-card" style="grid-column:1/-1;"><div style="font-size:12.5px;color:var(--text-muted);">本次运行未开启全市场四线/三线合一扫描（去掉 --no-market-ma-scan 即可启用）。</div></div>`;
    return;
  }
  if (GLOBAL_Q.active && !list.length) {
    grid.innerHTML = `<div class="theme-card" style="grid-column:1/-1;"><div style="font-size:12.5px;color:var(--text-muted);">当前检索股票未命中全市场四线合一 / 三线合一形态。</div></div>`;
    return;
  }
  const sc = meta.stage_counts || {};
  const allBlueChips = list.filter(isBlueChipMaStock);
  const allElastic = list.filter(x => !isBlueChipMaStock(x));
  if (metaEl) {
    metaEl.textContent = `全市场共扫描 ${meta.scanned_count || 0} 只非 ST A 股 ｜ 总命中 ${meta.total_hits || list.length} 只（高弹性 ${allElastic.length} 只 · 蓝筹单列 ${allBlueChips.length} 只，其中明显放量 ${meta.volume_surge_count || 0} 只）`;
  }
  const groups = [
    ["四线合一·刚突破", "MA5/10/20/60 粘合后放量阳线突破（含非涨停启动 + 涨停起爆）"],
    ["四线合一·紧密粘合", "MA5/10/20/60 离散度 ≤ 2.5% 极度粘合蓄势（待变盘潜伏池）"],
    ["三线合一·刚突破", "MA5/10/20 粘合后放量阳线突破（短中期启动信号）"],
    ["三线合一·紧密粘合", "MA5/10/20 离散度 ≤ 1.8% 极度粘合蓄势（短线变盘观察池）"],
  ];
  const renderCardItem = (x, showStageBadge = false) => {
    const is4 = (x.ma_align_stage || "").startsWith("四线");
    const sp = is4 ? x.ma4_spread_pct : x.ma3_spread_pct;
    const mvYi = x.circulating_mv ? ` · 流${Math.round(x.circulating_mv / 1e8)}亿` : "";
    const clickAttr = `onclick="openLhbOrStockModal('${esc(x.code)}')"`;
    const badges = `${showStageBadge ? maStageShortPill(x.ma_align_stage) : ''}${boardPermMicroBadge(x.board_type)}${volSurgeMicroBadge(x.volume_surge_tag)}${x.is_zt_today ? '<span class="pill pill-up" style="font-size:10px;padding:1px 5px;">涨停</span>' : ''}${x.fuyao_hot_rank > 0 ? '<span class="pill pill-up" style="font-size:10px;padding:1px 5px;">🔥热#' + x.fuyao_hot_rank + '</span>' : ''}${zhangleMicroBadges(x)}`;
    return renderStockItem({
      name: x.name,
      badgesHtml: badges,
      metricHtml: `<span class="${x.pct_chg >= 0 ? 'c-up' : 'c-down'}">${fmtPct(x.pct_chg)}</span>`,
      sectorHtml: sectorMicroTag(x.industry, (x.concepts || [])[0] || x.sub_industry || ""),
      subText: `离散${Number(sp).toFixed(1)}% · 量${Number(x.vol_ratio_5d || 1).toFixed(1)}x · 额${fmtYuan(x.turnover_amount)}${mvYi}`,
      clickAttr,
      title: x.ma_align_note || "",
    });
  };

  const mainCardsHtml = groups.map(([stage, desc], idx) => {
    const stageAll = list.filter(x => x.ma_align_stage === stage);
    const items = sortMaCardItems(stageAll.filter(x => !isBlueChipMaStock(x)));
    if (GLOBAL_Q.active && !items.length) return "";
    const bcCnt = stageAll.length - items.length;
    const totalCnt = GLOBAL_Q.active ? stageAll.length : Math.max(sc[stage] !== undefined ? sc[stage] : 0, stageAll.length);
    const listId = `maCardList_${idx}`;
    const bcPill = bcCnt > 0 ? `<span class="pill pill-gray" style="font-weight:500;">蓝筹已单列 ${bcCnt} 只</span>` : "";
    const countLabel = stageAll.length < totalCnt
      ? `弹性 ${items.length} 只（全市场 ${totalCnt}）`
      : `弹性 ${items.length} 只`;
    const chips = items.map(x => renderCardItem(x, false)).join("");
    const expandBtn = items.length > 8
      ? `<button type="button" class="card-action-btn" onclick="toggleMaCardExpand('${listId}', this)">展开全部 ${items.length} 只</button>`
      : "";
    const filterBtn = items.length > 0
      ? `<button type="button" class="card-action-btn" onclick="filterMaTableByStage('${esc(stage)}', 'no_bluechip')">下表筛选</button>`
      : "";
    return `<div class="theme-card">
      <div class="theme-head">
        <div class="theme-name">${maAlignPill(stage)} <span class="pill pill-gray">${countLabel}</span> ${bcPill}</div>
        <div style="display:flex;gap:5px;align-items:center;">${expandBtn}${filterBtn}</div>
      </div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;">${esc(desc)}</div>
      <div id="${listId}" class="stock-list${items.length > 8 ? ' scrollable' : ''}">${chips || '<span style="font-size:11.5px;color:var(--text-muted);">当日无高弹性标的（蓝筹权重已单列至下方）</span>'}</div>
    </div>`;
  }).filter(Boolean).join("");

  let blueChipCardHtml = "";
  if (allBlueChips.length > 0) {
    const stageOrder = { "四线合一·刚突破": 0, "四线合一·紧密粘合": 1, "三线合一·刚突破": 2, "三线合一·紧密粘合": 3 };
    const sortedBc = maCardSortMode === "quality_score"
      ? [...allBlueChips].sort((a, b) =>
          ((stageOrder[a.ma_align_stage] ?? 9) - (stageOrder[b.ma_align_stage] ?? 9)) ||
          (b.quality_score - a.quality_score) ||
          (b.pct_chg - a.pct_chg)
        )
      : sortMaCardItems(allBlueChips);
    const bcChips = sortedBc.map(x => renderCardItem(x, true)).join("");
    const bcExpandBtn = sortedBc.length > 10
      ? `<button type="button" class="card-action-btn" onclick="toggleMaCardExpand('maCardList_bluechip', this)">展开全部 ${sortedBc.length} 只</button>`
      : "";
    blueChipCardHtml = `<div class="theme-card" style="grid-column:1/-1;opacity:.95;">
      <div class="theme-head">
        <div class="theme-name">
          <span class="pill pill-gray" style="background:var(--surface);color:var(--text);font-weight:700;">🏛️ 蓝筹板块 / 权重股单列池</span>
          <span class="pill pill-gray">共 ${sortedBc.length} 只</span>
        </div>
        <div style="display:flex;gap:5px;align-items:center;">
          ${bcExpandBtn}
          <button type="button" class="card-action-btn" onclick="filterMaTableByStage('', 'bluechip_only')">下表仅看蓝筹</button>
        </div>
      </div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;">已自动单列银行、保险/券商、煤炭、石油石化、钢铁、公用事业、交通运输、大基建、大市值地产(≥300亿)及流通市值 ≥ 800 亿大盘权重蓝筹（短线偏慢，避免挤占上方弹性标的视野）</div>
      <div id="maCardList_bluechip" class="stock-grid stock-list${sortedBc.length > 10 ? ' scrollable' : ''}" style="display:grid;">${bcChips}</div>
    </div>`;
  }

  grid.innerHTML = mainCardsHtml + blueChipCardHtml;
}

function toggleMaCardExpand(listId, btn) {
  const el = document.getElementById(listId);
  if (!el) return;
  const expanded = el.classList.toggle("expanded");
  const cnt = el.querySelectorAll(".stock-item").length;
  btn.textContent = expanded ? "收起滚动" : `展开全部 ${cnt} 只`;
}

function filterMaTableByStage(stage, typeFilter = "") {
  const sel = document.getElementById("maScanStageFilter");
  const tfSel = document.getElementById("maScanTypeFilter");
  const search = document.getElementById("maScanSearch");
  if (sel) sel.value = stage;
  if (tfSel) tfSel.value = typeFilter;
  if (search) search.value = "";
  renderMarketMaScanTable();
  const tbody = document.getElementById("maScanTbody");
  if (tbody) tbody.closest(".panel")?.scrollIntoView({ behavior: "smooth", block: "start" });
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
    if (!matchGlobalStock(x.code, x.name)) return false;
    if (sf === "all_4" && !(x.ma_align_stage || "").startsWith("四线")) return false;
    if (sf === "all_3" && !(x.ma_align_stage || "").startsWith("三线")) return false;
    if (sf && sf !== "all_4" && sf !== "all_3" && x.ma_align_stage !== sf) return false;
    if (indf && x.industry !== indf) return false;
    if (bdf === "main_only" && x.board_type !== "主板") return false;
    if (bdf === "no_20cm" && (x.board_type === "创业板" || x.board_type === "科创板")) return false;
    if (bdf === "restricted_20cm" && x.board_type !== "创业板" && x.board_type !== "科创板") return false;
    if (bdf && !["main_only", "no_20cm", "restricted_20cm"].includes(bdf) && x.board_type !== bdf) return false;
    if (tf.startsWith("fund_") && !matchFundFilter(x.code, tf)) return false;
    if (tf === "no_bluechip" && isBlueChipMaStock(x)) return false;
    if (tf === "bluechip_only" && !isBlueChipMaStock(x)) return false;
    if (tf === "vol_surge" && !x.volume_surge_tag) return false;
    if (tf === "vol_heavy" && !["巨量起爆", "倍量放量"].includes(x.volume_surge_tag)) return false;
    if (tf === "non_zt_vol" && (x.is_zt_today || !x.volume_surge_tag)) return false;
    if (tf === "non_zt" && x.is_zt_today) return false;
    if (tf === "zt_only" && !x.is_zt_today) return false;
    if (tf === "pierce" && !x.pierce_lines) return false;
    if (tf === "hot" && !(x.fuyao_hot_rank > 0)) return false;
    if (q) {
      const hay = [x.code, x.name, x.board_type, x.industry, x.sub_industry, x.volume_surge_tag, ...(x.concepts||[]), x.ma_align_stage, x.ma_align_note, fundSearchText(x.code)].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
  rows.sort((a, b) => {
    const bcDiff = (isBlueChipMaStock(a) ? 1 : 0) - (isBlueChipMaStock(b) ? 1 : 0);
    if (bcDiff !== 0) return bcDiff;
    if (sk === "pct_chg_asc") {
      return (Number(a.pct_chg || 0) - Number(b.pct_chg || 0)) || (b.quality_score - a.quality_score);
    }
    if (sk === "tightest") {
      const sa = (a.ma_align_stage || "").startsWith("四线") ? a.ma4_spread_pct : a.ma3_spread_pct;
      const sb = (b.ma_align_stage || "").startsWith("四线") ? b.ma4_spread_pct : b.ma3_spread_pct;
      return sa - sb;
    }
    return (b[sk] - a[sk]) || (b.quality_score - a.quality_score);
  });
  const bcShown = rows.filter(isBlueChipMaStock).length;
  document.getElementById("maScanFilterCount").textContent = `显示 ${rows.length} / ${all.length} 只${bcShown > 0 && bcShown < rows.length ? `（弹性 ${rows.length - bcShown} · 蓝筹置底 ${bcShown}）` : ''}`;
  document.getElementById("maScanTbody").innerHTML = rows.map(x => {
    const is4 = (x.ma_align_stage || "").startsWith("四线");
    const isBc = isBlueChipMaStock(x);
    const curSp = is4 ? x.ma4_spread_pct : x.ma3_spread_pct;
    const trAttr = `onclick="openLhbOrStockModal('${esc(x.code)}')"${isBc ? ' style="opacity:.82;"' : ''}`;
    const indLabel = x.industry ? (x.sub_industry ? `${x.industry} · ${x.sub_industry}` : x.industry) : "—";
    const cPills = (x.concepts || []).slice(0, 3).map(c =>
      `<span class="pill pill-blue" style="font-size:10px;padding:1px 5px;margin:1px 2px 0 0;cursor:pointer;" onclick="event.stopPropagation();document.getElementById('maScanSearch').value='${esc(c)}';renderMarketMaScanTable();">${esc(c)}</span>`
    ).join("");
    return `<tr ${trAttr}>
      <td class="center"><strong style="font-size:14.5px;" class="${x.quality_score >= 75 ? 'c-up' : 'c-blue'}">${Number(x.quality_score||0).toFixed(0)}</strong></td>
      <td class="center">${maAlignPill(x.ma_align_stage)}</td>
      <td class="center">
        <div style="font-weight:700;">${esc(x.name)}${fundMicroBadge(x.code)}${isBc ? ' <span class="pill pill-gray" style="font-size:10px;padding:1px 4px;">蓝筹</span>' : ''}${boardPermMicroBadge(x.board_type)}${volSurgeMicroBadge(x.volume_surge_tag)}${x.is_zt_today ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 4px;">涨停</span>' : ''}${x.fuyao_hot_rank > 0 ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 4px;">🔥热#' + x.fuyao_hot_rank + '</span>' : ''}${x.pierce_lines ? ' <span class="pill pill-blue" style="font-size:10px;padding:1px 4px;">穿线</span>' : ''}${zhangleMicroBadges(x)}</div>
        <div style="font-size:11px;color:var(--text-muted);">${esc(x.code)} · ${esc(x.board_type)}${(x.board_type === '创业板' || x.board_type === '科创板') ? '(需权限)' : ''}</div>
        ${fundSubLineHtml(x.code)}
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

// Render Full-Market High-Ratio Capital Inflow ('资金高占比抢筹') Tab
function isBlueChipCiStock(x) {
  if (typeof x.is_bluechip === "boolean") return x.is_bluechip;
  return isBlueChipMaStock(x);
}

function ciTierPill(tier) {
  if (tier === "重金扫货·锁仓主升") return `<span class="pill pill-up">🔥重金扫货·主升</span>`;
  if (tier === "未涨停重金抢筹") return `<span class="pill pill-blue">⚡未涨停抢筹</span>`;
  if (tier === "潜伏吸筹·暗中建仓") return `<span class="pill pill-purple">🧲潜伏暗中吸筹</span>`;
  return `<span class="pill pill-gray">${esc(tier || "-")}</span>`;
}

function ciTierShortBadge(tier) {
  if (tier === "重金扫货·锁仓主升") return `<span class="pill pill-up" style="font-size:10px;padding:1px 5px;">主升扫货</span>`;
  if (tier === "未涨停重金抢筹") return `<span class="pill pill-blue" style="font-size:10px;padding:1px 5px;">未板抢筹</span>`;
  if (tier === "潜伏吸筹·暗中建仓") return `<span class="pill pill-purple" style="font-size:10px;padding:1px 5px;">潜伏吸筹</span>`;
  return "";
}

function ciDualVerdictPill(x) {
  if (!x || !x.t1_verdict_code) return `<span class="pill pill-gray">—</span>`;
  const hint = esc(x.t1_action_hint || "");
  if (x.t1_verdict_code === "high_potential") return `<span class="pill pill-up" title="${hint}">🚀次日高潜力</span>`;
  if (x.t1_verdict_code === "high_dump_risk") return `<span class="pill pill-down" title="${hint}">${esc(x.t1_verdict_label || "🚨警惕次日砸盘")}</span>`;
  if (x.t1_verdict_code === "potential_with_caution") return `<span class="pill pill-amber" title="${hint}">⚖️有潜力·防分歧</span>`;
  return `<span class="pill pill-gray" title="${hint}">${esc(x.t1_verdict_label || "🏛️权重稳健")}</span>`;
}

function ciDualMicroBadge(x) {
  if (!x || !x.t1_verdict_code) return "";
  const pot = Number(x.t1_potential_score || 0).toFixed(0);
  const rsk = Number(x.t1_dump_risk_score || 0).toFixed(0);
  if (x.t1_verdict_code === "high_potential") {
    return ` <span class="pill pill-up" style="font-size:10px;padding:1px 5px;" title="次日潜力${pot}分 · 砸盘风险${rsk}分｜${esc(x.t1_potential_summary || '')}">🚀高潜</span>`;
  }
  if (x.t1_verdict_code === "high_dump_risk") {
    return ` <span class="pill pill-down" style="font-size:10px;padding:1px 5px;" title="警惕次日砸盘(风险${rsk}分)｜${esc(x.t1_dump_risk_summary || '')}">🚨防砸盘</span>`;
  }
  if (x.t1_verdict_code === "potential_with_caution") {
    return ` <span class="pill pill-amber" style="font-size:10px;padding:1px 5px;" title="潜力${pot}分 · 分歧风险${rsk}分｜${esc(x.t1_dump_risk_summary || '')}">⚖️防分歧</span>`;
  }
  return "";
}

function filterCiTable(tier = "", typeFilter = "", indFilter = "") {
  const tSel = document.getElementById("ciTierFilter");
  const tfSel = document.getElementById("ciTypeFilter");
  const iSel = document.getElementById("ciIndustryFilter");
  const sInp = document.getElementById("ciSearch");
  if (tSel) tSel.value = tier;
  if (tfSel) tfSel.value = typeFilter;
  if (iSel && indFilter !== null) iSel.value = indFilter;
  if (sInp) sInp.value = "";
  renderCapitalInflowTable();
  const tbody = document.getElementById("ciTbody");
  if (tbody) tbody.closest(".panel")?.scrollIntoView({ behavior: "smooth", block: "start" });
}

let ciCardSortMode = "inflow_score";
(function bindCiCardSortBar() {
  const bar = document.getElementById("ciCardSortBar");
  if (!bar) return;
  bar.querySelectorAll("[data-ci-csort]").forEach(btn => {
    btn.addEventListener("click", () => {
      ciCardSortMode = btn.dataset.ciCsort || "inflow_score";
      bar.querySelectorAll("[data-ci-csort]").forEach(b => b.classList.toggle("active", b === btn));
      renderCapitalInflowSummary();
      const sel = document.getElementById("ciSortSelect");
      if (sel) {
        const mapToTable = {
          inflow_score: "inflow_score",
          potential_desc: "t1_potential_score",
          dump_risk_desc: "t1_dump_risk_score",
          pct_desc: "pct_chg",
          pct_asc: "pct_chg_asc",
          mv_pct_desc: "main_net_mv_pct",
          super_desc: "super_net_amount",
          chip_tight: "chip_conc_asc",
        };
        if (mapToTable[ciCardSortMode]) {
          sel.value = mapToTable[ciCardSortMode];
          renderCapitalInflowTable();
        }
      }
    });
  });
})();

function sortCiCardItems(arr) {
  const copy = [...arr];
  copy.sort((a, b) => {
    if (ciCardSortMode === "potential_desc") return (Number(b.t1_potential_score || 0) - Number(a.t1_potential_score || 0)) || (Number(b.t1_net_edge || 0) - Number(a.t1_net_edge || 0));
    if (ciCardSortMode === "dump_risk_desc") return (Number(b.t1_dump_risk_score || 0) - Number(a.t1_dump_risk_score || 0)) || (Number(b.inflow_score || 0) - Number(a.inflow_score || 0));
    if (ciCardSortMode === "pct_desc") return (Number(b.pct_chg || 0) - Number(a.pct_chg || 0)) || (Number(b.main_net_mv_pct || 0) - Number(a.main_net_mv_pct || 0));
    if (ciCardSortMode === "pct_asc") return (Number(a.pct_chg || 0) - Number(b.pct_chg || 0)) || (Number(b.main_net_mv_pct || 0) - Number(a.main_net_mv_pct || 0));
    if (ciCardSortMode === "mv_pct_desc") return (Number(b.main_net_mv_pct || 0) - Number(a.main_net_mv_pct || 0)) || (Number(b.pct_chg || 0) - Number(a.pct_chg || 0));
    if (ciCardSortMode === "super_desc") return (Number(b.super_net_amount || 0) - Number(a.super_net_amount || 0)) || (Number(b.main_net_mv_pct || 0) - Number(a.main_net_mv_pct || 0));
    if (ciCardSortMode === "chip_tight") {
      const ca = Number(a.chip_conc_90_pct || 0) > 0 ? Number(a.chip_conc_90_pct) : 999;
      const cb = Number(b.chip_conc_90_pct || 0) > 0 ? Number(b.chip_conc_90_pct) : 999;
      return (ca - cb) || (Number(b.inflow_score || 0) - Number(a.inflow_score || 0));
    }
    return (Number(b.inflow_score || 0) - Number(a.inflow_score || 0)) || (Number(b.main_net_mv_pct || 0) - Number(a.main_net_mv_pct || 0));
  });
  return copy;
}

function renderCapitalInflowSummary() {
  const ci = REPORT_DATA.capital_inflow_radar || {};
  const rawList = ci.items || [];
  const list = rawList.filter(x => matchGlobalStock(x.code, x.name));
  const metaEl = document.getElementById("ciMeta");
  const stripEl = document.getElementById("ciIndustryStrip");
  const dualPanelEl = document.getElementById("ciDualOutlookPanel");
  const grid = document.getElementById("ciSummaryGrid");
  if (!grid) return;

  if (!ci.enabled && !rawList.length) {
    if (dualPanelEl) dualPanelEl.innerHTML = "";
    grid.innerHTML = `<div class="theme-card" style="grid-column:1/-1;"><div style="font-size:12.5px;color:var(--text-muted);">本次运行未生成全市场高占比资金抢筹数据（去掉 --no-fund-flow 后运行即可生成）。</div></div>`;
    return;
  }
  if (GLOBAL_Q.active && !list.length) {
    if (dualPanelEl) dualPanelEl.innerHTML = "";
    grid.innerHTML = `<div class="theme-card" style="grid-column:1/-1;"><div style="font-size:12.5px;color:var(--text-muted);">当前检索股票未进入今日高占比资金抢筹榜。</div></div>`;
    return;
  }

  const elasticList = list.filter(x => !isBlueChipCiStock(x));
  const bcList = list.filter(isBlueChipCiStock);
  const nonZtElastic = elasticList.filter(x => !x.is_zt_today).length;
  const highPotList = elasticList.filter(x => x.t1_verdict_code === "high_potential");
  const cautionList = elasticList.filter(x => x.t1_verdict_code === "potential_with_caution");
  const dumpRiskList = list.filter(x => x.t1_verdict_code === "high_dump_risk");

  if (metaEl) {
    const modeLabel = ci.mode === "historical_date_exact" ? "历史交易日精准对齐扫描" : `全市场扫描 ${ci.scanned_count || 0} 只非 ST A 股`;
    const dualTxt = ci.dual_outlook_enabled ? ` ｜ 双面研判：🚀高潜力 ${highPotList.length} 只 · ⚖️防分歧 ${cautionList.length} 只 · 🚨警惕砸盘 ${dumpRiskList.length} 只` : "";
    metaEl.textContent = `${modeLabel} ｜ 入选 ${list.length} 只（高弹性 ${elasticList.length} 只［含未涨停 ${nonZtElastic} 只］· 蓝筹单列 ${bcList.length} 只 ｜ 均吃掉流值 ${Number(ci.avg_mv_ratio_pct || 0).toFixed(2)}% · 均净占比 ${Number(ci.avg_amt_ratio_pct || 0).toFixed(1)}%）${dualTxt}`;
  }

  if (stripEl) {
    const topInds = ci.top_industries || [];
    stripEl.innerHTML = topInds.slice(0, 12).map(([ind, cnt]) =>
      `<span class="pill pill-gray" style="cursor:pointer;" onclick="filterCiTable('', '', '${esc(ind)}')" title="点击筛选该行业">${esc(ind)} <strong class="c-up" style="margin-left:3px;">${cnt}</strong></span>`
    ).join("");
  }

  if (dualPanelEl) {
    if (ci.dual_outlook_enabled || rawList.some(x => x.t1_verdict_code)) {
      const potSorted = ciCardSortMode === "inflow_score"
        ? [...highPotList].sort((a, b) => (Number(b.t1_net_edge || 0) - Number(a.t1_net_edge || 0)) || (Number(b.t1_potential_score || 0) - Number(a.t1_potential_score || 0)))
        : sortCiCardItems(highPotList);
      const riskSorted = ciCardSortMode === "inflow_score"
        ? [...dumpRiskList].sort((a, b) => (Number(b.t1_dump_risk_score || 0) - Number(a.t1_dump_risk_score || 0)) || (Number(b.inflow_score || 0) - Number(a.inflow_score || 0)))
        : sortCiCardItems(dumpRiskList);

      const renderDualItem = (x, side) => {
        const isRisk = side === "risk";
        const pot = Number(x.t1_potential_score || 0).toFixed(0);
        const rsk = Number(x.t1_dump_risk_score || 0).toFixed(0);
        const fBadgeTxt = (fundByCode[x.code] || {}).fund_badge || "";
        const tags = (isRisk ? (x.t1_dump_risk_tags || []) : (x.t1_potential_tags || []))
          .filter(t => t !== fBadgeTxt)
          .slice(0, 3);
        const tagPills = tags.map(t =>
          `<span class="pill ${isRisk ? 'pill-down' : 'pill-up'}" style="font-size:10px;padding:1px 5px;">${esc(t)}</span>`
        ).join(" ");
        const scoreBadge = isRisk
          ? `<span class="pill pill-down" style="font-size:10.5px;padding:1px 6px;">🚨砸盘险 ${rsk}分</span>`
          : `<span class="pill pill-up" style="font-size:10.5px;padding:1px 6px;">🚀潜力 ${pot}分</span> <span class="pill pill-gray" style="font-size:10px;padding:1px 5px;">险${rsk}</span>`;
        const extraK = isRisk && Number(x.upper_shadow_pct || 0) >= 2.2
          ? ` · 上影${Number(x.upper_shadow_pct).toFixed(1)}%`
          : (Number(x.gain_10d_pct || 0) >= 22 ? ` · 10日+${Number(x.gain_10d_pct).toFixed(0)}%` : ` · 5日${x.pos_days_5d || 0}天净入`);
        const summaryTxt = isRisk ? (x.t1_dump_risk_summary || "") : (x.t1_potential_summary || "");
        return `<div class="stock-item" onclick="openLhbOrStockModal('${esc(x.code)}')">
          <div class="si-row">
            <div class="si-left">
              <span class="si-name">${esc(x.name)}</span>
              ${scoreBadge}
              ${fundMicroBadge(x.code)}
              ${boardPermMicroBadge(x.board_type)}
              ${x.is_zt_today ? '<span class="pill pill-up" style="font-size:10px;padding:1px 5px;">涨停</span>' : ''}
            </div>
            <div class="si-metric">
              <span class="c-up">占流${Number(x.main_net_mv_pct || 0).toFixed(2)}%</span>
              <span style="color:var(--border);">|</span>
              <span class="${x.pct_chg >= 0 ? 'c-up' : 'c-down'}">${fmtPct(x.pct_chg)}</span>
            </div>
          </div>
          <div class="si-row">
            <div class="si-sector">${sectorMicroTag(x.industry, (x.concepts || [])[0] || x.sub_industry || "")} ${tagPills}</div>
            <div class="si-sub">主力+${fmtYuan(x.main_net_amount)}${extraK}</div>
          </div>
          <div class="ci-dual-note">${isRisk ? '<strong class="c-down">🚨 次日砸盘隐患：</strong>' : '<strong class="c-up">✅ 次日潜力支撑：</strong>'}${esc(summaryTxt)}</div>
        </div>`;
      };

      const potHtml = potSorted.map(x => renderDualItem(x, "pot")).join("");
      const riskHtml = riskSorted.map(x => renderDualItem(x, "risk")).join("");
      const potExpand = potSorted.length > 6
        ? `<button type="button" class="card-action-btn" onclick="toggleMaCardExpand('ciDualPotList', this)">展开全部 ${potSorted.length} 只</button>`
        : "";
      const riskExpand = riskSorted.length > 6
        ? `<button type="button" class="card-action-btn" onclick="toggleMaCardExpand('ciDualRiskList', this)">展开全部 ${riskSorted.length} 只</button>`
        : "";

      dualPanelEl.innerHTML = `<div class="ci-dual-wrap">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:9px;">
          <div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;">
            <strong style="font-size:13.5px;">⚖️ 资金高占比抢筹 · 次日 T+1「潜力 vs 砸盘风险」双面研判</strong>
            <span class="pill pill-up" style="cursor:pointer;" onclick="filterCiTable('', 'high_potential', '')" title="点击在下方明细表仅看次日高潜力标的">🚀 次日高潜力 ${highPotList.length} 只</span>
            <span class="pill pill-amber" style="cursor:pointer;" onclick="filterCiTable('', 'caution_only', '')" title="点击在下方明细表查看有潜力但需防分歧标的">⚖️ 有潜力·防分歧 ${cautionList.length} 只</span>
            <span class="pill pill-down" style="cursor:pointer;" onclick="filterCiTable('', 'dump_risk_only', '')" title="点击在下方明细表集中排查次日砸盘高危标的">🚨 警惕次日砸盘 ${dumpRiskList.length} 只</span>
          </div>
          <div style="font-size:11.5px;color:var(--text-muted);">当日大资金流入 ≠ 次日必涨：同时对比「真建仓锁仓延续性」与「冲高套人/一日游/诱多兑现抛压」</div>
        </div>
        <div class="theme-grid grid-2-cards">
          <div class="theme-card ci-dual-card pot">
            <div class="theme-head">
              <div class="theme-name"><span class="pill pill-up">🚀 次日高潜力 · 真建仓/强锁仓精选池</span> <span class="pill pill-gray">${potSorted.length} 只</span></div>
              <div style="display:flex;gap:5px;align-items:center;">
                ${potExpand}
                <button type="button" class="card-action-btn" onclick="filterCiTable('', 'high_potential', '')">下表仅看高潜力</button>
              </div>
            </div>
            <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;">优选超大单主导净买、近5日连续建仓、四线/三线或筹码单峰密集突破、早中盘零炸稳封或光头强收且位置未透支标的</div>
            <div id="ciDualPotList" class="stock-list${potSorted.length > 6 ? ' scrollable' : ''}">${potHtml || '<span style="font-size:11.5px;color:var(--text-muted);">当前筛选下暂无次日高潜力标的</span>'}</div>
          </div>
          <div class="theme-card ci-dual-card risk">
            <div class="theme-head">
              <div class="theme-name"><span class="pill pill-down">🚨 警惕次日砸盘 · 诱多/兑现高危预警池</span> <span class="pill pill-gray">${riskSorted.length} 只</span></div>
              <div style="display:flex;gap:5px;align-items:center;">
                ${riskExpand}
                <button type="button" class="card-action-btn" onclick="filterCiTable('', 'dump_risk_only', '')">下表排查砸盘股</button>
              </div>
            </div>
            <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;">重点排雷盘中触板炸板未封、冲高回落长上影套人、龙虎榜一日游/量化做T/拉萨接盘、前4日大出货今日单日诱多、短期暴涨/九转红9及尾盘偷袭烂板</div>
            <div id="ciDualRiskList" class="stock-list${riskSorted.length > 6 ? ' scrollable' : ''}">${riskHtml || '<span style="font-size:11.5px;color:var(--text-muted);">当前筛选下暂无显著砸盘高危标的</span>'}</div>
          </div>
        </div>
      </div>`;
    } else {
      dualPanelEl.innerHTML = "";
    }
  }

  const groups = [
    ["重金扫货·锁仓主升", "涨停或大涨 ≥7%，主力大比例吃进流通盘筹码强势封锁/主升"],
    ["未涨停重金抢筹", "涨幅 +2.5%~+7% 尚未涨停，主力高占流值比 + 高净占比主动抢筹"],
    ["潜伏吸筹·暗中建仓", "涨幅 <+2.5% 横盘或温和波动，股价未大动但资金占盘比显著偏高"],
  ];

  const renderCiCardItem = (x, showTierBadge = false) => {
    const mvYi = x.circulating_mv ? Math.round(x.circulating_mv / 1e8) : 0;
    const clickAttr = `onclick="openLhbOrStockModal('${esc(x.code)}')"`;
    const maShort = x.ma_align_stage && x.ma_align_stage !== "未粘合"
      ? ` <span class="pill pill-purple" style="font-size:10px;padding:1px 5px;">${esc(x.ma_align_stage.slice(0, 4))}</span>`
      : "";
    const badges = `${showTierBadge ? ciTierShortBadge(x.tier) : ''}${ciDualMicroBadge(x)}${boardPermMicroBadge(x.board_type)}${x.is_zt_today ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 5px;">涨停</span>' : ''}${maShort}${x.fuyao_hot_rank > 0 ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 5px;">🔥热#' + x.fuyao_hot_rank + '</span>' : ''}${zhangleMicroBadges(x)}`;
    const chipSub = Number(x.chip_conc_90_pct || 0) > 0 ? ` · 筹${Number(x.chip_conc_90_pct).toFixed(1)}%` : "";
    const riskSub = x.t1_verdict_code === "high_dump_risk" && (x.t1_dump_risk_tags || []).length
      ? ` · ${(x.t1_dump_risk_tags || [])[0]}`
      : "";
    const dualTip = x.t1_verdict_label
      ? `【${x.t1_verdict_label}｜潜${Number(x.t1_potential_score || 0).toFixed(0)}/险${Number(x.t1_dump_risk_score || 0).toFixed(0)}】潜力：${x.t1_potential_summary || ''} ｜ 风险：${x.t1_dump_risk_summary || ''}`
      : (x.inflow_note || "");
    return renderStockItem({
      name: x.name,
      badgesHtml: badges,
      metricHtml: `<span class="c-up" title="主力净流入占流通市值比例">占流${Number(x.main_net_mv_pct || 0).toFixed(2)}%</span> <span style="color:var(--border);">|</span> <span class="${x.pct_chg >= 0 ? 'c-up' : 'c-down'}">${fmtPct(x.pct_chg)}</span>`,
      sectorHtml: sectorMicroTag(x.industry, (x.concepts || [])[0] || x.sub_industry || ""),
      subText: `主力+${fmtYuan(x.main_net_amount)} · 净占${Number(x.main_net_pct || 0).toFixed(1)}% · 流${mvYi}亿${chipSub}${riskSub}`,
      clickAttr,
      title: dualTip,
    });
  };

  const mainCardsHtml = groups.map(([tier, desc], idx) => {
    const tierAll = list.filter(x => x.tier === tier);
    const items = sortCiCardItems(tierAll.filter(x => !isBlueChipCiStock(x)));
    if (GLOBAL_Q.active && !items.length) return "";
    const bcCnt = tierAll.length - items.length;
    const listId = `ciCardList_${idx}`;
    const bcPill = bcCnt > 0 ? `<span class="pill pill-gray" style="font-weight:500;">蓝筹单列 ${bcCnt}</span>` : "";
    const chips = items.map(x => renderCiCardItem(x, false)).join("");
    const expandBtn = items.length > 8
      ? `<button type="button" class="card-action-btn" onclick="toggleMaCardExpand('${listId}', this)">展开全部 ${items.length} 只</button>`
      : "";
    const filterBtn = items.length > 0
      ? `<button type="button" class="card-action-btn" onclick="filterCiTable('${esc(tier)}', 'no_bluechip', '')">下表筛选</button>`
      : "";
    return `<div class="theme-card">
      <div class="theme-head">
        <div class="theme-name">${ciTierPill(tier)} <span class="pill pill-gray">弹性 ${items.length} 只</span> ${bcPill}</div>
        <div style="display:flex;gap:5px;align-items:center;">${expandBtn}${filterBtn}</div>
      </div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;">${esc(desc)}</div>
      <div id="${listId}" class="stock-list${items.length > 8 ? ' scrollable' : ''}">${chips || '<span style="font-size:11.5px;color:var(--text-muted);">当日该分层暂无高弹性标的</span>'}</div>
    </div>`;
  }).filter(Boolean).join("");

  let bcCardHtml = "";
  if (bcList.length > 0) {
    const sortedBc = sortCiCardItems(bcList);
    const bcChips = sortedBc.map(x => renderCiCardItem(x, true)).join("");
    const bcExpandBtn = sortedBc.length > 10
      ? `<button type="button" class="card-action-btn" onclick="toggleMaCardExpand('ciCardList_bluechip', this)">展开全部 ${sortedBc.length} 只</button>`
      : "";
    bcCardHtml = `<div class="theme-card" style="grid-column:1/-1;opacity:.95;">
      <div class="theme-head">
        <div class="theme-name">
          <span class="pill pill-gray" style="background:var(--surface);color:var(--text);font-weight:700;">🏛️ 蓝筹板块 / 权重股高资金流入单列池</span>
          <span class="pill pill-gray">共 ${sortedBc.length} 只</span>
        </div>
        <div style="display:flex;gap:5px;align-items:center;">
          ${bcExpandBtn}
          <button type="button" class="card-action-btn" onclick="filterCiTable('', 'bluechip_only', '')">下表仅看蓝筹</button>
        </div>
      </div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;">已自动单列银行、保险/券商、煤炭、石油石化、钢铁、公用事业、交通运输、大基建、大市值地产(≥300亿)及流通市值 ≥ 800 亿大盘权重股（大资金净入但短线偏稳健慢涨，置于底部不挤占上方高弹性标的）</div>
      <div id="ciCardList_bluechip" class="stock-grid stock-list${sortedBc.length > 10 ? ' scrollable' : ''}" style="display:grid;">${bcChips}</div>
    </div>`;
  }

  grid.innerHTML = mainCardsHtml + bcCardHtml;
}

function renderCapitalInflowTable() {
  const tbody = document.getElementById("ciTbody");
  if (!tbody) return;
  const q = ((document.getElementById("ciSearch") || {}).value || "").trim().toLowerCase();
  const tfTier = ((document.getElementById("ciTierFilter") || {}).value || "");
  const indf = ((document.getElementById("ciIndustryFilter") || {}).value || "");
  const bdf = ((document.getElementById("ciBoardFilter") || {}).value || "");
  const tf = ((document.getElementById("ciTypeFilter") || {}).value || "");
  const sk = ((document.getElementById("ciSortSelect") || {}).value || "inflow_score");

  const all = ((REPORT_DATA.capital_inflow_radar || {}).items) || [];
  let rows = all.filter(x => {
    if (!matchGlobalStock(x.code, x.name)) return false;
    const isBc = isBlueChipCiStock(x);
    if (tfTier && x.tier !== tfTier) return false;
    if (indf && x.industry !== indf) return false;
    if (bdf === "main_only" && x.board_type !== "主板") return false;
    if (bdf === "no_20cm" && (x.board_type === "创业板" || x.board_type === "科创板")) return false;
    if (bdf === "restricted_20cm" && x.board_type !== "创业板" && x.board_type !== "科创板") return false;
    if (bdf && !["main_only", "no_20cm", "restricted_20cm"].includes(bdf) && x.board_type !== bdf) return false;
    if (tf.startsWith("fund_") && !matchFundFilter(x.code, tf)) return false;
    if (tf === "high_potential" && x.t1_verdict_code !== "high_potential") return false;
    if (tf === "safe_no_dump" && (isBc || x.t1_verdict_code === "high_dump_risk")) return false;
    if (tf === "caution_only" && x.t1_verdict_code !== "potential_with_caution") return false;
    if (tf === "dump_risk_only" && x.t1_verdict_code !== "high_dump_risk") return false;
    if (tf === "no_bluechip" && isBc) return false;
    if (tf === "bluechip_only" && !isBc) return false;
    if (tf === "non_zt" && x.is_zt_today) return false;
    if (tf === "zt_only" && !x.is_zt_today) return false;
    if (tf === "mv_high" && !(Number(x.main_net_mv_pct || 0) >= 2.0)) return false;
    if (tf === "amt_high" && !(Number(x.main_net_pct || 0) >= 25.0)) return false;
    if (tf === "multi_5d" && !(Number(x.pos_days_5d || 0) >= 3 && Number(x.main_net_5d || 0) > 0)) return false;
    if (tf === "ma_hit" && (!x.ma_align_stage || x.ma_align_stage === "未粘合")) return false;
    if (q) {
      const hay = [
        x.code, x.name, x.board_type, x.industry, x.sub_industry, ...(x.concepts || []),
        x.tier, x.ma_align_stage, x.order_split_tag, x.chip_peak_tag, x.td9_label, x.huatai_tag,
        x.t1_verdict_label, ...(x.t1_potential_tags || []), ...(x.t1_dump_risk_tags || []),
        x.t1_potential_summary, x.t1_dump_risk_summary, x.inflow_note, fundSearchText(x.code),
      ].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  rows.sort((a, b) => {
    const bcDiff = (isBlueChipCiStock(a) ? 1 : 0) - (isBlueChipCiStock(b) ? 1 : 0);
    if (bcDiff !== 0) return bcDiff;
    if (sk === "pct_chg_asc") {
      return (Number(a.pct_chg || 0) - Number(b.pct_chg || 0)) || (Number(b.inflow_score || 0) - Number(a.inflow_score || 0));
    }
    if (sk === "chip_conc_asc") {
      const ca = Number(a.chip_conc_90_pct || 0) > 0 ? Number(a.chip_conc_90_pct) : 999;
      const cb = Number(b.chip_conc_90_pct || 0) > 0 ? Number(b.chip_conc_90_pct) : 999;
      return (ca - cb) || (Number(b.inflow_score || 0) - Number(a.inflow_score || 0));
    }
    if (sk === "fund_score") {
      const fa = Number((fundByCode[a.code] || {}).fund_score || x_fa(a));
      const fb = Number((fundByCode[b.code] || {}).fund_score || x_fa(b));
      return (fb - fa) || (Number(b.inflow_score || 0) - Number(a.inflow_score || 0));
    }
    return (Number(b[sk] || 0) - Number(a[sk] || 0)) || (Number(b.inflow_score || 0) - Number(a.inflow_score || 0));
  });
  function x_fa(o) { return Number(o.fund_score || 50); }

  const bcShown = rows.filter(isBlueChipCiStock).length;
  const cntEl = document.getElementById("ciFilterCount");
  if (cntEl) {
    cntEl.textContent = `显示 ${rows.length} / ${all.length} 只${bcShown > 0 && bcShown < rows.length ? `（弹性 ${rows.length - bcShown} · 蓝筹置底 ${bcShown}）` : ''}`;
  }

  tbody.innerHTML = rows.map(x => {
    const isBc = isBlueChipCiStock(x);
    const trAttr = `onclick="openLhbOrStockModal('${esc(x.code)}')"${isBc ? ' style="opacity:.82;"' : ''}`;
    const indLabel = x.industry ? (x.sub_industry ? `${x.industry} · ${x.sub_industry}` : x.industry) : "—";
    const cPills = (x.concepts || []).slice(0, 3).map(c =>
      `<span class="pill pill-blue" style="font-size:10px;padding:1px 5px;margin:1px 2px 0 0;cursor:pointer;" onclick="event.stopPropagation();document.getElementById('ciSearch').value='${esc(c)}';renderCapitalInflowTable();">${esc(c)}</span>`
    ).join("");
    const maBadge = x.ma_align_stage && x.ma_align_stage !== "未粘合"
      ? ` <span class="pill pill-purple" style="font-size:10px;padding:1px 4px;">${esc(x.ma_align_stage.slice(0, 4))}</span>`
      : "";
    const mvPct = Number(x.main_net_mv_pct || 0);
    const amtPct = Number(x.main_net_pct || 0);
    const n5MvPct = Number(x.net_5d_mv_pct || 0);
    const potScore = Number(x.t1_potential_score || 0);
    const rskScore = Number(x.t1_dump_risk_score || 0);
    const dualColHtml = x.t1_verdict_code
      ? `${ciDualVerdictPill(x)}<div style="font-size:10.5px;color:var(--text-muted);margin-top:2px;">潜<strong class="c-up">${potScore.toFixed(0)}</strong> · 险<strong class="${rskScore >= 35 ? 'c-down' : 'c-amber'}">${rskScore.toFixed(0)}</strong></div>`
      : `<span style="color:var(--text-muted);font-size:11px;">—</span>`;
    const dualReasonHtml = x.t1_verdict_code
      ? `<div style="color:var(--text);"><strong class="c-up">✅ 潜力：</strong>${esc(x.t1_potential_summary || '')}</div>
         <div style="margin-top:3px;" class="${x.t1_verdict_code === 'high_dump_risk' ? 'c-down' : (x.t1_verdict_code === 'potential_with_caution' ? 'c-amber' : '')}"><strong>${x.t1_verdict_code === 'high_dump_risk' ? '🚨 砸盘风险：' : '🛡️ 风控观察：'}</strong>${esc(x.t1_dump_risk_summary || '')}</div>`
      : esc(x.inflow_note);
    return `<tr ${trAttr}>
      <td class="center"><strong style="font-size:14.5px;" class="${x.inflow_score >= 75 ? 'c-up' : 'c-blue'}">${Number(x.inflow_score || 0).toFixed(0)}</strong></td>
      <td class="center">${ciTierPill(x.tier)}</td>
      <td class="center">${dualColHtml}</td>
      <td class="center">
        <div style="font-weight:700;">${esc(x.name)}${fundMicroBadge(x.code)}${isBc ? ' <span class="pill pill-gray" style="font-size:10px;padding:1px 4px;">蓝筹</span>' : ''}${boardPermMicroBadge(x.board_type)}${x.is_zt_today ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 4px;">涨停</span>' : ''}${maBadge}${x.fuyao_hot_rank > 0 ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 4px;">🔥热#' + x.fuyao_hot_rank + '</span>' : ''}${zhangleMicroBadges(x)}</div>
        <div style="font-size:11px;color:var(--text-muted);">${esc(x.code)} · ${esc(x.board_type)}${(x.board_type === '创业板' || x.board_type === '科创板') ? '(需权限)' : ''}</div>
        ${fundSubLineHtml(x.code)}
      </td>
      <td style="min-width:160px;max-width:220px;">
        <div style="font-weight:600;font-size:12px;">${esc(indLabel)}</div>
        <div style="margin-top:2px;">${cPills}</div>
      </td>
      <td class="num">
        <div class="${x.pct_chg >= 0 ? 'c-up' : 'c-down'}" style="font-weight:700;">${fmtPct(x.pct_chg)}</div>
        <div style="font-size:11px;color:var(--text-muted);">${Number(x.close_price || 0).toFixed(2)}元</div>
      </td>
      <td class="num">
        <div class="${mvPct >= 2.0 ? 'c-up' : 'c-blue'}" style="font-weight:800;font-size:13.5px;">${mvPct.toFixed(2)}%</div>
        <div style="font-size:11px;color:var(--text-muted);">特大占流 ${Number(x.super_net_mv_pct || 0).toFixed(2)}%</div>
      </td>
      <td class="num">
        <div class="${amtPct >= 22.0 ? 'c-up' : ''}" style="font-weight:700;font-size:13px;">${amtPct.toFixed(1)}%</div>
        <div style="font-size:11px;color:var(--text-muted);">主力÷成交</div>
      </td>
      <td class="num">
        <div class="c-up" style="font-weight:700;">+${fmtYuan(x.main_net_amount)}</div>
        <div style="font-size:11px;color:var(--text-muted);">特大 ${x.super_net_amount >= 0 ? '+' : ''}${fmtYuan(x.super_net_amount)}</div>
      </td>
      <td class="num">
        <div class="${x.main_net_5d >= 0 ? 'c-up' : 'c-down'}" style="font-weight:600;">${x.main_net_5d >= 0 ? '+' : ''}${fmtYuan(x.main_net_5d)}</div>
        <div style="font-size:11px;color:var(--text-muted);">${x.pos_days_5d || 0}/5天 · 占流${n5MvPct >= 0 ? '+' : ''}${n5MvPct.toFixed(2)}%</div>
      </td>
      <td class="num">
        <div>${fmtYuan(x.turnover_amount)}</div>
        <div style="font-size:11px;color:var(--text-muted);">${x.turnover_rate ? '换' + Number(x.turnover_rate).toFixed(1) + '% · ' : ''}流${fmtYuan(x.circulating_mv)}</div>
      </td>
      <td class="proc-cell">${dualReasonHtml}</td>
    </tr>`;
  }).join("");
}

const ciIndSel = document.getElementById("ciIndustryFilter");
if (ciIndSel) {
  const ciPairs = ((REPORT_DATA.capital_inflow_radar || {}).top_industries) || [];
  const seenCiInd = new Set();
  ciPairs.forEach(([ind, cnt]) => {
    if (!ind || seenCiInd.has(ind)) return;
    seenCiInd.add(ind);
    const opt = document.createElement("option");
    opt.value = ind; opt.textContent = `${ind} (${cnt}只)`; ciIndSel.appendChild(opt);
  });
  (((REPORT_DATA.capital_inflow_radar || {}).items) || []).forEach(x => {
    if (!x.industry || seenCiInd.has(x.industry)) return;
    seenCiInd.add(x.industry);
    const opt = document.createElement("option");
    opt.value = x.industry; opt.textContent = x.industry; ciIndSel.appendChild(opt);
  });
}
["ciSearch", "ciTierFilter", "ciIndustryFilter", "ciBoardFilter", "ciTypeFilter", "ciSortSelect"].forEach(id => {
  const el = document.getElementById(id);
  if (el) {
    el.addEventListener("input", renderCapitalInflowTable);
    el.addEventListener("change", renderCapitalInflowTable);
  }
});
renderCapitalInflowSummary();
renderCapitalInflowTable();

// Render Huatai Securities & Zhangle Wealth Edition ('华泰/涨乐专版') Tab
let htSectorFilterMode = "all";
let htCardSortMode = "default";

function orderSplitPill(tag) {
  if (!tag) return `<span class="pill pill-gray">—</span>`;
  if (tag.includes("超大单主导")) return `<span class="pill pill-up">${esc(tag)}</span>`;
  if (tag.includes("合力抢筹")) return `<span class="pill pill-up">${esc(tag)}</span>`;
  if (tag.includes("大单主买")) return `<span class="pill pill-blue">${esc(tag)}</span>`;
  if (tag.includes("散户接") || tag.includes("超大单出")) return `<span class="pill pill-amber">${esc(tag)}</span>`;
  if (tag.includes("流出")) return `<span class="pill pill-gray" style="color:var(--down);">${esc(tag)}</span>`;
  return `<span class="pill pill-gray">${esc(tag)}</span>`;
}

function td9BadgeHtml(cnt, lbl) {
  const c = Number(cnt || 0);
  if (!c || !lbl) return `<span style="font-size:11px;color:var(--text-muted);">—</span>`;
  if (c >= 8) return `<span class="pill pill-amber">🔥${esc(lbl)}预警</span>`;
  if (c >= 6) return `<span class="pill pill-up">📈${esc(lbl)}</span>`;
  if (c <= -7) return `<span class="pill pill-blue">💎${esc(lbl)}企稳</span>`;
  if (c <= -5) return `<span class="pill pill-purple">📉${esc(lbl)}</span>`;
  return `<span class="pill pill-gray">${esc(lbl)}</span>`;
}

function chipTagPill(tag) {
  if (!tag) return "";
  if (tag === "单峰密集突破") return `<span class="pill pill-up" style="font-size:10.5px;">⛰️单峰突破</span>`;
  if (tag === "单峰极度锁仓") return `<span class="pill pill-purple" style="font-size:10.5px;">🔒单峰锁仓</span>`;
  if (tag === "低位单峰蓄势") return `<span class="pill pill-blue" style="font-size:10.5px;">🧲低位单峰</span>`;
  if (tag === "筹码温和集中") return `<span class="pill pill-gray" style="font-size:10.5px;">温和集中</span>`;
  return `<span class="pill pill-gray" style="font-size:10.5px;">${esc(tag)}</span>`;
}

function sortHtPoolItems(arr) {
  if (htCardSortMode === "default") return [...arr];
  const copy = [...arr];
  copy.sort((a, b) => {
    if (htCardSortMode === "pct_desc") return Number(b.pct_chg || 0) - Number(a.pct_chg || 0);
    if (htCardSortMode === "pct_asc") return Number(a.pct_chg || 0) - Number(b.pct_chg || 0);
    if (htCardSortMode === "super_desc") return Number(b.super_net_amount || 0) - Number(a.super_net_amount || 0);
    if (htCardSortMode === "chip_tight") {
      const ca = Number(a.chip_conc_90_pct || 0) > 0 ? Number(a.chip_conc_90_pct) : 999;
      const cb = Number(b.chip_conc_90_pct || 0) > 0 ? Number(b.chip_conc_90_pct) : 999;
      return ca - cb;
    }
    return 0;
  });
  return copy;
}

function renderHuataiOverviewAndPools() {
  const hr = REPORT_DATA.huatai_radar || {};
  const metaEl = document.getElementById("htMeta");
  const focusEl = document.getElementById("htFocusStrip");
  const bullGrid = document.getElementById("htBullishGrid");
  const viewsBox = document.getElementById("htViewsBox");
  const poolsGrid = document.getElementById("htPoolsGrid");
  const desksGrid = document.getElementById("htLhbDesksGrid");
  const desksMeta = document.getElementById("htLhbDesksMeta");
  if (!bullGrid || !poolsGrid) return;

  if (!hr.enabled) {
    bullGrid.innerHTML = `<div class="theme-card" style="grid-column:1/-1;"><div style="font-size:12.5px;color:var(--text-muted);">当期报告暂未生成华泰/涨乐专版数据（重新运行 zt-research 即可生成）。</div></div>`;
    poolsGrid.innerHTML = "";
    return;
  }

  const views = hr.research_views || [];
  const bullSectors = hr.bullish_sectors || [];
  const focusStocks = (hr.focus_stocks || []).filter(x => matchGlobalStock(x.code, x.name));
  const chipPool = sortHtPoolItems((hr.chip_breakout_pool || []).filter(x => matchGlobalStock(x.code, x.name)));
  const greenPool = sortHtPoolItems((hr.td9_green_dip_pool || []).filter(x => matchGlobalStock(x.code, x.name)));
  const redPool = sortHtPoolItems((hr.td9_red_warn_pool || []).filter(x => matchGlobalStock(x.code, x.name)));

  if (metaEl) {
    metaEl.textContent = `华泰最新研报策略 ${views.length} 篇 · 看多主线 ${bullSectors.length} 条 · 调研/金股覆盖 ${(hr.focus_stocks || []).length} 只 ｜ 筹码单峰突破 ${chipPool.length} 只 · 九转绿吸筹 ${greenPool.length} 只 · 九转红8/9预警 ${redPool.length} 只`;
  }

  if (focusEl) {
    if (focusStocks.length) {
      const pills = focusStocks.map(f => {
        const liveObj = stockByCode[f.code] || ciByCode[f.code] || maByCode[f.code] || ctByCode[f.code];
        const pctTxt = liveObj && liveObj.pct_chg !== undefined ? ` <strong class="${liveObj.pct_chg >= 0 ? 'c-up' : 'c-down'}">${fmtPct(liveObj.pct_chg)}</strong>` : "";
        const fd = fundByCode[f.code];
        const fdTxt = fd && fd.fund_badge && fd.fund_grade !== "unknown" ? ` <span style="opacity:.9;">[${esc(fd.fund_badge)}]</span>` : "";
        const tipTxt = [f.note || "", fd && fd.fund_summary ? `【基本面】${fd.fund_summary}` : ""].filter(Boolean).join(" ｜ ");
        const clickAttr = (ALL_REPORT_STOCKS.has(f.code) || fd)
          ? `onclick="openLhbOrStockModal('${esc(f.code)}')"`
          : `onclick="document.getElementById('htSearch').value='${esc(f.name)}';renderHuataiDetailTable();"`;
        return `<span class="pill pill-amber" style="cursor:pointer;padding:3px 9px;font-size:11.5px;" ${clickAttr} title="${esc(tipTxt)}">${esc(f.tag || '📑华泰跟踪')} · <strong>${esc(f.name)}</strong>(${esc(f.code)})${pctTxt}${fdTxt}</span>`;
      }).join("");
      focusEl.innerHTML = `<span style="font-size:11.5px;color:var(--text-muted);font-weight:700;align-self:center;">🌟 华泰实地调研 / 金股与研报点名标的：</span>${pills}`;
    } else {
      focusEl.innerHTML = "";
    }
  }

  const filteredBull = bullSectors.filter(bs => {
    if (!GLOBAL_Q.active) return true;
    return (bs.matched_stocks || []).some(ms => matchGlobalStock(ms.code, ms.name));
  });
  bullGrid.innerHTML = (GLOBAL_Q.active ? filteredBull : filteredBull.slice(0, 6)).map(bs => {
    const matched = (bs.matched_stocks || []).filter(ms => matchGlobalStock(ms.code, ms.name));
    const stPills = matched.map(ms => {
      const fd = fundByCode[ms.code];
      const fdLbl = fd && fd.fund_badge && fd.fund_grade !== "unknown" ? ` · ${fd.fund_badge}` : "";
      return `<span class="pill ${ms.pct_chg >= 9.5 ? 'pill-up' : 'pill-blue'}" style="cursor:pointer;font-size:10.5px;" onclick="openLhbOrStockModal('${esc(ms.code)}')" title="${esc(fd && fd.fund_summary ? fd.fund_summary : '')}">${esc(ms.name)} ${fmtPct(ms.pct_chg)} <span style="opacity:.82;">(${esc(ms.badge)}${esc(fdLbl)})</span></span>`;
    }).join(" ");
    const sampleLines = (bs.samples || []).slice(0, 2).map(sp => {
      if (sp && typeof sp === "object") {
        const dt = sp.date ? `<span style="opacity:.75;">[${esc(String(sp.date).slice(5))}]</span> ` : "";
        const txt = sp.title || sp.snippet || "";
        const body = sp.url
          ? `<a href="${esc(sp.url)}" target="_blank" rel="noopener" style="color:var(--text-muted);text-decoration:none;">${esc(txt)} <span style="color:var(--blue);">↗</span></a>`
          : esc(txt);
        return `<div style="font-size:11.5px;color:var(--text-muted);margin-bottom:3px;line-height:1.4;">• ${dt}${body}</div>`;
      }
      return `<div style="font-size:11.5px;color:var(--text-muted);margin-bottom:3px;line-height:1.4;">• ${esc(sp)}</div>`;
    }).join("");
    return `<div class="theme-card" style="border-color:rgba(217,119,6,0.32);">
      <div class="theme-head" style="margin-bottom:6px;">
        <div class="theme-name">🏛️ ${esc(bs.sector)} <span class="pill pill-amber">热度 ${bs.mention_weight}</span></div>
        <span class="pill pill-gray" style="font-size:10.5px;">共振 ${matched.length} 只</span>
      </div>
      ${sampleLines}
      <div style="display:flex;gap:4px;flex-wrap:wrap;margin-top:6px;">
        ${stPills || '<span style="font-size:11px;color:var(--text-muted);">当日涨停/高占比池暂无直接同名标的，可留意板块轮动</span>'}
      </div>
    </div>`;
  }).join("") || (GLOBAL_Q.active ? `<div class="theme-card" style="grid-column:1/-1;"><div style="font-size:12px;color:var(--text-muted);">当前检索股票未直接命中华泰看多主线卡片。</div></div>` : "");

  if (viewsBox) {
    if (GLOBAL_Q.active) {
      viewsBox.innerHTML = "";
    } else {
      const vItems = views.slice(0, 8).map(v => {
        const secTags = (v.sectors || []).map(s => `<span class="pill pill-blue" style="font-size:10px;padding:0 5px;">${esc(s)}</span>`).join(" ");
        const linkHtml = v.url
          ? `<a href="${esc(v.url)}" target="_blank" rel="noopener" style="color:var(--text);font-weight:600;text-decoration:none;">${esc(v.title)} <span style="color:var(--blue);">↗</span></a>`
          : `<strong>${esc(v.title)}</strong>`;
        return `<div style="display:flex;justify-content:space-between;align-items:baseline;gap:8px;flex-wrap:wrap;padding:4px 0;font-size:12px;border-bottom:1px solid var(--surface-2);">
          <div style="min-width:0;flex:1;"><span class="pill pill-gray" style="font-size:10px;padding:0 5px;margin-right:5px;">${esc(v.date)}</span>${linkHtml} ${secTags}</div>
          <span style="font-size:11px;color:var(--text-muted);flex-shrink:0;">${esc(v.category || v.source || '华泰研报')}</span>
        </div>`;
      }).join("");
      viewsBox.innerHTML = vItems
        ? `<div style="font-size:12px;font-weight:700;color:var(--text-muted);margin-bottom:4px;">📑 华泰证券研究所近期核心策略与行业观点摘录：</div>${vItems}`
        : "";
    }
  }

  const renderHtPoolCardItem = (x, mode) => {
    const clickAttr = `onclick="openLhbOrStockModal('${esc(x.code)}')"`;
    const concTxt = Number(x.chip_conc_90_pct || 0) > 0 ? `90%筹码${Number(x.chip_conc_90_pct).toFixed(1)}%` : "";
    const winTxt = Number(x.winner_pct || 0) > 0 ? `获利盘${Number(x.winner_pct).toFixed(0)}%` : "";
    const supTxt = x.super_net_amount ? `超大单${x.super_net_amount >= 0 ? '+' : ''}${fmtYuan(x.super_net_amount)}` : (x.main_net_amount ? `主力${x.main_net_amount >= 0 ? '+' : ''}${fmtYuan(x.main_net_amount)}` : "");
    const badges = `${boardPermMicroBadge(x.board_type)}${x.td9_label ? ' ' + td9BadgeHtml(x.td9_count, x.td9_label) : ''}${x.chip_peak_tag ? ' ' + chipTagPill(x.chip_peak_tag) : ''}${x.huatai_tag ? ' <span class="pill pill-amber" style="font-size:10px;padding:1px 5px;">' + esc(x.huatai_tag) + '</span>' : ''}`;
    const subBits = mode === "red"
      ? (x.td9_warn_note || [supTxt, concTxt, winTxt].filter(Boolean).join(" · "))
      : [supTxt, concTxt, winTxt, x.order_split_tag || ""].filter(Boolean).join(" · ");
    return renderStockItem({
      name: x.name,
      badgesHtml: badges,
      metricHtml: `<span class="${x.pct_chg >= 0 ? 'c-up' : 'c-down'}">${fmtPct(x.pct_chg)}</span>`,
      sectorHtml: sectorMicroTag(x.industry, (x.concepts || [])[0] || ""),
      subText: subBits,
      clickAttr,
      title: x.td9_warn_note || x.inflow_note || "",
    });
  };

  const poolSpecs = [
    ["⛰️ 筹码单峰突破 × 超大单扫货池", "CYQ 90%筹码集中度 ≤14.5% + 获利盘 ≥72% + 超大单/主力重金扫货且未触红9衰竭", chipPool, "chip", "pill-up"],
    ["💎 神奇九转·绿5~9企稳暗吸池", "日K连续回调至九转绿5~绿9空头衰竭窗口，且当日主力资金逆势净买入或强超额承接", greenPool, "green", "pill-blue"],
    ["🔥 神奇九转·红8/9短线高危预警池", "日K连续走强至九转红8/红9多头极值区，重点防范超大单暗出、小单散户高位接盘", redPool, "red", "pill-amber"],
  ];

  poolsGrid.innerHTML = poolSpecs.map(([title, desc, items, mode, pillCls], idx) => {
    if (GLOBAL_Q.active && !items.length) return "";
    const listId = `htPoolList_${idx}`;
    const expandBtn = items.length > 7
      ? `<button type="button" class="card-action-btn" onclick="toggleMaCardExpand('${listId}', this)">展开全部 ${items.length} 只</button>`
      : "";
    return `<div class="theme-card">
      <div class="theme-head">
        <div class="theme-name"><span class="pill ${pillCls}">${esc(title)}</span> <span class="pill pill-gray">${items.length} 只</span></div>
        ${expandBtn}
      </div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;">${esc(desc)}</div>
      <div id="${listId}" class="stock-list${items.length > 7 ? ' scrollable' : ''}">
        ${items.map(x => renderHtPoolCardItem(x, mode)).join("") || '<span style="font-size:11.5px;color:var(--text-muted);">当日无符合条件标的</span>'}
      </div>
    </div>`;
  }).filter(Boolean).join("");

  // Huatai LHB Desks
  if (desksGrid) {
    const desks = (hr.huatai_lhb_desks || []).filter(d => {
      if (!GLOBAL_Q.active) return true;
      return (d.stocks || []).some(s => matchGlobalStock(s.code, s.name));
    });
    if (desksMeta) {
      desksMeta.textContent = `当日共监测到 ${(hr.huatai_lhb_desks || []).length} 家华泰证券旗下营业部现身龙虎榜（含华泰总部 G 量化通道与各地知名游资席位）`;
    }
    desksGrid.innerHTML = desks.map(d => {
      const stChips = (d.stocks || []).filter(s => matchGlobalStock(s.code, s.name)).map(s => {
        const fd = fundByCode[s.code];
        const fdLbl = fd && fd.fund_badge && fd.fund_grade !== "unknown" ? ` · ${fd.fund_badge}` : "";
        return `<span class="pill ${s.net_amount >= 0 ? 'pill-up' : 'pill-gray'}" style="cursor:pointer;font-size:10.5px;${s.net_amount < 0 ? 'color:var(--down);' : ''}" onclick="openLhbOrStockModal('${esc(s.code)}')" title="${esc(fd && fd.fund_summary ? fd.fund_summary : '')}">${esc(s.name)}${esc(fdLbl)} ${s.net_amount >= 0 ? '净买+' : '净卖'}${fmtYuan(s.net_amount)} (${fmtPct(s.pct_chg)})</span>`;
      }).join(" ");
      return `<div class="theme-card">
        <div class="theme-head" style="margin-bottom:6px;">
          <div class="theme-name" style="font-size:13px;">${esc(d.branch)} ${seatRoleBadge(d.role, d.tag, d.style_type)}</div>
          <span class="${d.total_net >= 0 ? 'c-up' : 'c-down'}" style="font-weight:700;font-size:12.5px;">净${d.total_net >= 0 ? '+' : ''}${fmtYuan(d.total_net)}</span>
        </div>
        <div style="font-size:11px;color:var(--text-muted);margin-bottom:6px;">总买 +${fmtYuan(d.total_buy)} ｜ 总卖 -${fmtYuan(d.total_sell)}${d.style_short ? ' ｜ 风格：' + esc(d.style_short) : ''}</div>
        <div style="display:flex;gap:4px;flex-wrap:wrap;">${stChips}</div>
      </div>`;
    }).join("") || `<div class="theme-card" style="grid-column:1/-1;"><div style="font-size:12px;color:var(--text-muted);">${GLOBAL_Q.active ? '当前检索股票今日无华泰证券系龙虎榜席位记录。' : '当日龙虎榜暂无华泰证券系席位上榜。'}</div></div>`;
  }
}

function renderHuataiSectorMatrix() {
  const tbody = document.getElementById("htSectorTbody");
  if (!tbody) return;
  const hr = REPORT_DATA.huatai_radar || {};
  const sk = ((document.getElementById("htSectorSort") || {}).value) || "resonance";
  let rows = (hr.sector_matrix || []).filter(s => {
    if (GLOBAL_Q.active && !matchGlobalStock(s.leader_code, s.leader_name)) return false;
    if (htSectorFilterMode === "huatai" && !s.huatai_bullish_topic) return false;
    if ((htSectorFilterMode === "行业板块" || htSectorFilterMode === "概念板块") && s.kind !== htSectorFilterMode) return false;
    return true;
  });
  rows = [...rows].sort((a, b) => {
    if (sk === "net_yi") return (b.net_yi - a.net_yi) || (b.pct_chg - a.pct_chg);
    if (sk === "pct_chg") return (b.pct_chg - a.pct_chg) || (b.net_yi - a.net_yi);
    if (sk === "zt_count") return (b.zt_count - a.zt_count) || (b.net_yi - a.net_yi);
    return (b.resonance_level - a.resonance_level) || (b.net_yi - a.net_yi);
  });
  tbody.innerHTML = rows.map((s, i) => {
    const leaderClickable = s.leader_code && (ALL_REPORT_STOCKS.has(s.leader_code) || fundByCode[s.leader_code]);
    const leaderHtml = s.leader_name
      ? `<span style="${leaderClickable ? 'cursor:pointer;text-decoration:underline;' : ''}font-weight:600;" ${leaderClickable ? `onclick="event.stopPropagation();openLhbOrStockModal('${esc(s.leader_code)}')"` : ''}>${esc(s.leader_name)}</span>${s.leader_pct_chg ? ` <span class="${s.leader_pct_chg >= 0 ? 'c-up' : 'c-down'}">${fmtPct(s.leader_pct_chg)}</span>` : ''}${s.leader_code ? fundMicroBadge(s.leader_code) : ''}`
      : "—";
    return `<tr onclick="document.getElementById('htSearch').value='${esc(s.name)}';renderHuataiDetailTable();">
      <td class="center">${i + 1}</td>
      <td><strong>${esc(s.name)}</strong> <span class="pill pill-gray" style="font-size:10px;">${esc(s.kind)}</span></td>
      <td class="center">${s.huatai_bullish_topic ? `<span class="pill pill-amber">🏛️华泰看多:${esc(s.huatai_bullish_topic)}</span>` : '<span style="color:var(--text-muted);font-size:11px;">—</span>'}</td>
      <td class="num ${s.pct_chg >= 0 ? 'c-up' : 'c-down'}" style="font-weight:700;">${fmtPct(s.pct_chg)}</td>
      <td class="num ${s.net_yi >= 0 ? 'c-up' : 'c-down'}" style="font-weight:700;">${s.net_yi >= 0 ? '+' : ''}${Number(s.net_yi).toFixed(2)}亿</td>
      <td class="num ${s.net_ratio_pct >= 0 ? 'c-up' : 'c-down'}">${s.net_ratio_pct ? fmtPct(s.net_ratio_pct) : '—'}</td>
      <td class="center">涨停 <strong class="${s.zt_count > 0 ? 'c-up' : ''}">${s.zt_count}</strong> · 抢筹 <strong>${s.ci_count}</strong></td>
      <td>${leaderHtml}</td>
    </tr>`;
  }).join("") || `<tr><td colspan="8" class="center" style="color:var(--text-muted);padding:16px;">当前筛选条件下暂无匹配板块记录</td></tr>`;
}

function renderHuataiDetailTable() {
  const tbody = document.getElementById("htDetailTbody");
  if (!tbody) return;
  const hr = REPORT_DATA.huatai_radar || {};
  const all = hr.all_enriched_stocks || [];
  const q = ((document.getElementById("htSearch") || {}).value || "").trim().toLowerCase();
  const bdf = ((document.getElementById("htBoardFilter") || {}).value || "");
  const pf = ((document.getElementById("htPoolFilter") || {}).value || "");
  const sk = ((document.getElementById("htSortSelect") || {}).value || "super_net_amount");

  let rows = all.filter(x => {
    if (!matchGlobalStock(x.code, x.name)) return false;
    if (bdf === "main_only" && x.board_type !== "主板") return false;
    if (bdf === "no_20cm" && (x.board_type === "创业板" || x.board_type === "科创板")) return false;
    if (bdf && !["main_only", "no_20cm"].includes(bdf) && x.board_type !== bdf) return false;
    if (pf.startsWith("fund_") && !matchFundFilter(x.code, pf)) return false;
    if (pf === "super_dom" && x.order_split_tag !== "🐋超大单主导扫货") return false;
    if (pf === "chip_single" && !(Number(x.chip_conc_90_pct || 0) > 0 && Number(x.chip_conc_90_pct) <= 14.0)) return false;
    if (pf === "huatai_hit" && !x.huatai_tag) return false;
    if (pf === "td_green" && !(Number(x.td9_count || 0) <= -5)) return false;
    if (pf === "td_red" && !(Number(x.td9_count || 0) >= 7)) return false;
    if (pf === "retail_trap" && x.order_split_tag !== "🚨主力出·小单散户接" && x.order_split_tag !== "⚠️大单护盘·超大单出") return false;
    if (pf === "non_zt" && x.is_zt_today) return false;
    if (q) {
      const hay = [x.code, x.name, x.board_type, x.industry, ...(x.concepts || []), x.huatai_tag, x.order_split_tag, x.td9_label, x.chip_peak_tag, fundSearchText(x.code)].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  rows.sort((a, b) => {
    if (sk === "pct_chg_asc") return Number(a.pct_chg || 0) - Number(b.pct_chg || 0);
    if (sk === "chip_conc_asc") {
      const ca = Number(a.chip_conc_90_pct || 0) > 0 ? Number(a.chip_conc_90_pct) : 999;
      const cb = Number(b.chip_conc_90_pct || 0) > 0 ? Number(b.chip_conc_90_pct) : 999;
      return ca - cb;
    }
    if (sk === "retail_shakeout") {
      return Number(a.small_net_amount || 0) - Number(b.small_net_amount || 0);
    }
    return Number(b[sk] || 0) - Number(a[sk] || 0);
  });

  const cntEl = document.getElementById("htFilterCount");
  if (cntEl) cntEl.textContent = `显示 ${rows.length} / ${all.length} 只`;

  const fmtFlowCell = (val, pct) => {
    if (!val && !pct) return `<span style="color:var(--text-muted);">—</span>`;
    const sign = val >= 0 ? "+" : "";
    return `<div class="${val >= 0 ? 'c-up' : 'c-down'}" style="font-weight:600;">${sign}${fmtYuan(val)}</div>` +
      (pct ? `<div style="font-size:10.5px;color:var(--text-muted);">占额${fmtPct(pct)}</div>` : "");
  };

  tbody.innerHTML = rows.map(x => {
    const conc = Number(x.chip_conc_90_pct || 0);
    const win = Number(x.winner_pct || 0);
    return `<tr onclick="openLhbOrStockModal('${esc(x.code)}')">
      <td class="center">
        <div style="font-weight:700;">${esc(x.name)}${fundMicroBadge(x.code)}${boardPermMicroBadge(x.board_type)}${x.is_zt_today ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 4px;">涨停</span>' : ''}</div>
        <div style="font-size:11px;color:var(--text-muted);">${esc(x.code)} · ${esc(x.board_type || '')}</div>
        ${fundSubLineHtml(x.code)}
      </td>
      <td>
        <div style="font-weight:600;font-size:12px;">${esc(x.industry || '—')}</div>
        <div style="margin-top:2px;">${x.huatai_tag ? `<span class="pill pill-amber" style="font-size:10px;padding:1px 5px;">${esc(x.huatai_tag)}</span>` : ''}${(x.concepts || []).slice(0, 2).map(c => `<span class="pill pill-blue" style="font-size:10px;padding:1px 5px;margin-left:2px;">${esc(c)}</span>`).join('')}</div>
      </td>
      <td class="num">
        <div class="${x.pct_chg >= 0 ? 'c-up' : 'c-down'}" style="font-weight:700;">${fmtPct(x.pct_chg)}</div>
        <div style="font-size:11px;color:var(--text-muted);">${Number(x.close_price || 0).toFixed(2)}元</div>
      </td>
      <td class="center">${orderSplitPill(x.order_split_tag)}</td>
      <td class="num">${fmtFlowCell(Number(x.super_net_amount || 0), Number(x.super_net_pct || 0))}</td>
      <td class="num">${fmtFlowCell(Number(x.large_net_amount || 0), Number(x.large_net_pct || 0))}</td>
      <td class="num">${fmtFlowCell(Number(x.mid_net_amount || 0), Number(x.mid_net_pct || 0))}</td>
      <td class="num">${fmtFlowCell(Number(x.small_net_amount || 0), Number(x.small_net_pct || 0))}</td>
      <td class="center">${td9BadgeHtml(x.td9_count, x.td9_label)}</td>
      <td class="num">
        <div style="font-weight:700;" class="${win >= 80 ? 'c-up' : (win <= 25 ? 'c-blue' : '')}">${conc > 0 ? win.toFixed(1) + '%' : '—'}</div>
        <div style="font-size:10.5px;color:var(--text-muted);">${x.chip_avg_cost ? '均价 ' + Number(x.chip_avg_cost).toFixed(2) : ''}</div>
      </td>
      <td class="center">
        <div style="font-weight:700;">${conc > 0 ? conc.toFixed(1) + '%' : '—'}</div>
        <div style="margin-top:2px;">${chipTagPill(x.chip_peak_tag)}</div>
      </td>
    </tr>`;
  }).join("") || `<tr><td colspan="11" class="center" style="color:var(--text-muted);padding:16px;">当前筛选条件下无匹配股票</td></tr>`;
}

function renderHuataiTab() {
  renderHuataiOverviewAndPools();
  renderHuataiSectorMatrix();
  renderHuataiDetailTable();
}

(function bindHuataiControls() {
  const secBar = document.getElementById("htSectorFilterBar");
  if (secBar) {
    secBar.querySelectorAll("[data-ht-sec]").forEach(btn => {
      btn.addEventListener("click", () => {
        htSectorFilterMode = btn.dataset.htSec || "all";
        secBar.querySelectorAll("[data-ht-sec]").forEach(b => b.classList.toggle("active", b === btn));
        renderHuataiSectorMatrix();
      });
    });
  }
  const secSort = document.getElementById("htSectorSort");
  if (secSort) secSort.addEventListener("change", renderHuataiSectorMatrix);

  const cBar = document.getElementById("htCardSortBar");
  if (cBar) {
    cBar.querySelectorAll("[data-ht-csort]").forEach(btn => {
      btn.addEventListener("click", () => {
        htCardSortMode = btn.dataset.htCsort || "default";
        cBar.querySelectorAll("[data-ht-csort]").forEach(b => b.classList.toggle("active", b === btn));
        renderHuataiOverviewAndPools();
      });
    });
  }

  ["htSearch", "htBoardFilter", "htPoolFilter", "htSortSelect"].forEach(id => {
    const el = document.getElementById(id);
    if (el) {
      el.addEventListener("input", renderHuataiDetailTable);
      el.addEventListener("change", renderHuataiDetailTable);
    }
  });
})();
renderHuataiTab();

// Render Weak-Sector Counter-Trend Resisters ('该弱不弱即为强') Tab
let ctActiveWeakSector = "";
let ctCardSortMode = "resilience_score";

function ctTierPill(tier) {
  if (tier === "逆势大涨·领涨突围") return `<span class="pill pill-up">🔥逆势大涨</span>`;
  if (tier === "逆势收红·抗跌走稳") return `<span class="pill pill-blue">💪逆势收红</span>`;
  if (tier === "横盘抗跌·拒绝杀跌") return `<span class="pill pill-purple">🛡️横盘抗跌</span>`;
  return `<span class="pill pill-gray">${esc(tier)}</span>`;
}

function matchCtWeakSector(x, secName) {
  if (!secName) return true;
  if (x.weak_sector === secName) return true;
  return Array.isArray(x.all_weak_sectors) && x.all_weak_sectors.includes(secName);
}

function selectCtWeakSector(secName, scrollTable = false) {
  ctActiveWeakSector = secName || "";
  const sel = document.getElementById("ctSectorFilter");
  if (sel) sel.value = ctActiveWeakSector;
  renderCounterTrendSummary();
  renderCounterTrendTable();
  if (scrollTable) {
    const tbody = document.getElementById("ctTbody");
    if (tbody) tbody.closest(".panel")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

function filterCtTableByTier(tier) {
  const tSel = document.getElementById("ctTierFilter");
  if (tSel) tSel.value = tier || "";
  renderCounterTrendTable();
  const tbody = document.getElementById("ctTbody");
  if (tbody) tbody.closest(".panel")?.scrollIntoView({ behavior: "smooth", block: "start" });
}

(function bindCtCardSortBar() {
  const bar = document.getElementById("ctCardSortBar");
  if (!bar) return;
  bar.querySelectorAll("[data-ct-csort]").forEach(btn => {
    btn.addEventListener("click", () => {
      ctCardSortMode = btn.dataset.ctCsort || "resilience_score";
      bar.querySelectorAll("[data-ct-csort]").forEach(b => b.classList.toggle("active", b === btn));
      renderCounterTrendSummary();
    });
  });
})();

function sortCtCardItems(arr) {
  const copy = [...arr];
  copy.sort((a, b) => {
    const bcDiff = (a.is_bluechip ? 1 : 0) - (b.is_bluechip ? 1 : 0);
    if (bcDiff !== 0) return bcDiff;
    if (ctCardSortMode === "excess_desc") return (Number(b.excess_pct || 0) - Number(a.excess_pct || 0)) || (Number(b.resilience_score || 0) - Number(a.resilience_score || 0));
    if (ctCardSortMode === "pct_desc") return (Number(b.pct_chg || 0) - Number(a.pct_chg || 0)) || (Number(b.excess_pct || 0) - Number(a.excess_pct || 0));
    if (ctCardSortMode === "pct_asc") return (Number(a.pct_chg || 0) - Number(b.pct_chg || 0)) || (Number(b.resilience_score || 0) - Number(a.resilience_score || 0));
    if (ctCardSortMode === "main_net_desc") return (Number(b.main_net_amount || 0) - Number(a.main_net_amount || 0)) || (Number(b.resilience_score || 0) - Number(a.resilience_score || 0));
    return (Number(b.resilience_score || 0) - Number(a.resilience_score || 0)) || (Number(b.excess_pct || 0) - Number(a.excess_pct || 0));
  });
  return copy;
}

function renderCounterTrendSummary() {
  const ct = REPORT_DATA.counter_trend_resisters || {};
  const rawList = ct.items || [];
  const list = rawList.filter(x => matchGlobalStock(x.code, x.name) && matchCtWeakSector(x, ctActiveWeakSector));
  const metaEl = document.getElementById("ctMeta");
  const stripEl = document.getElementById("ctWeakSectorStrip");
  const grid = document.getElementById("ctSummaryGrid");
  if (!grid) return;

  if (!ct.enabled || !rawList.length) {
    grid.innerHTML = `<div class="theme-card" style="grid-column:1/-1;"><div style="font-size:12.5px;color:var(--text-muted);">${ct.skipped_historical ? '弱势板块实时扫描仅适用于最新收盘交易日，历史回补自动跳过。' : '当日无显著下跌行业/概念板块或暂无满足流动性条件的逆势抗跌标的。'}</div></div>`;
    return;
  }
  if (GLOBAL_Q.active && !rawList.filter(x => matchGlobalStock(x.code, x.name)).length) {
    grid.innerHTML = `<div class="theme-card" style="grid-column:1/-1;"><div style="font-size:12.5px;color:var(--text-muted);">当前检索股票不在今日弱势板块逆势抗跌池中。</div></div>`;
    return;
  }

  const wsList = ct.weak_sectors || [];
  const elimCnt = Number(ct.eliminated_chronic_weak_count || 0);
  if (metaEl) {
    metaEl.textContent = `今日共筛选出「近期强势 + 今日单日回调」赛道 ${wsList.length} 个${elimCnt > 0 ? `（已自动剔除持续阴跌/近期偏弱板块 ${elimCnt} 个）` : ''} ｜ 精选展示 ${rawList.length} 只抗跌活口（主力逆势净流入托盘 ${ct.main_inflow_count || 0} 只）`;
  }

  if (stripEl) {
    const allBtn = `<button type="button" class="mkt-idx-btn ${!ctActiveWeakSector ? 'active' : ''}" onclick="selectCtWeakSector('')">全部单日回调强势板块 (${rawList.length}只)</button>`;
    const pills = wsList.map(ws => {
      const isAct = ctActiveWeakSector === ws.name;
      const fireIcon = (ws.trend_tag || "").startsWith("🔥") ? "🔥" : "📈";
      const pre10 = Number(ws.pre10_pct || 0);
      const pre5 = Number(ws.pre5_pct || 0);
      const preLbl = pre10 >= pre5 ? `前10日${fmtPct(pre10)}` : `前5日${fmtPct(pre5)}`;
      const sty = isAct
        ? ""
        : "border-color:rgba(220,38,38,0.28);";
      return `<button type="button" class="mkt-idx-btn ${isAct ? 'active' : ''}" style="${sty}" onclick="selectCtWeakSector('${esc(ws.name)}')" title="近期强势（调前5日${fmtPct(pre5)} · 调前10日${fmtPct(pre10)} · 调前20日${fmtPct(ws.pre20_pct || 0)}），今日单日回调 ${fmtPct(ws.pct_chg)}">${fireIcon}${esc(ws.name)} <span class="c-up" style="font-size:10.5px;">${esc(preLbl)}</span> <span style="color:var(--text-muted);">→</span> <strong class="c-down">今${fmtPct(ws.pct_chg)}</strong> (${ws.resister_count}只)</button>`;
    }).join("");
    stripEl.innerHTML = `<span style="font-size:11.5px;color:var(--text-muted);align-self:center;font-weight:600;">🔥 近期强势·今日单日偏弱赛道（按近期趋势强弱排序，点击联动筛选）：</span>${allBtn}${pills}`;
  }

  const groups = [
    ["逆势大涨·领涨突围", "所属行业或概念赛道下跌，但个股逆势大涨 ≥+3.2% 且显著跑赢板块（弱市突围真龙）"],
    ["逆势收红·抗跌走稳", "所属行业或概念赛道走弱，个股稳步逆势收红且强于板块 ≥+1.3%（分歧活口强承接）"],
    ["横盘抗跌·拒绝杀跌", "所属板块明显回调，但个股横盘微震拒绝跟跌且成交活跃（该弱不弱蓄势池）"],
  ];
  const tc = ct.tier_counts || {};
  grid.innerHTML = groups.map(([tier, desc], idx) => {
    const items = sortCtCardItems(list.filter(x => x.tier === tier));
    if (GLOBAL_Q.active && !items.length) return "";
    const totalCnt = (GLOBAL_Q.active || ctActiveWeakSector) ? items.length : Math.max(items.length, tc[tier] !== undefined ? tc[tier] : items.length);
    const countTxt = items.length < totalCnt ? `精选 ${items.length} 只（全池 ${totalCnt}）` : `共 ${items.length} 只`;
    const listId = `ctCardList_${idx}`;
    const expandBtn = items.length > 12
      ? `<button type="button" class="card-action-btn" onclick="toggleMaCardExpand('${listId}', this)">展开全部 ${items.length} 只</button>`
      : "";
    const filterBtn = items.length > 0
      ? `<button type="button" class="card-action-btn" onclick="filterCtTableByTier('${esc(tier)}')">下表筛选</button>`
      : "";
    const cards = items.map(x => {
      const clickAttr = `onclick="openLhbOrStockModal('${esc(x.code)}')"`;
      const mnPill = x.flow_source === "sina" && x.main_net_amount >= 1e7
        ? `<span class="pill pill-up" style="font-size:10px;padding:1px 5px;">主力+${fmtYuan(x.main_net_amount)}</span>`
        : "";
      const badges = `${boardPermMicroBadge(x.board_type)}${mnPill}${x.is_zt_today ? '<span class="pill pill-up" style="font-size:10px;padding:1px 5px;">涨停</span>' : ''}${x.ma_align_stage ? '<span class="pill pill-purple" style="font-size:10px;padding:1px 5px;">' + esc(x.ma_align_stage.slice(0, 4)) + '</span>' : ''}${zhangleMicroBadges(x)}`;
      const extraWs = (x.all_weak_sectors || []).filter(w => w !== x.weak_sector).slice(0, 1);
      const extraWsHtml = extraWs.length ? `<span class="si-sec-tag" style="color:var(--down);opacity:.82;">+${esc(extraWs[0])}</span>` : "";
      const preTxt = x.sector_pre10_pct ? `前10日${fmtPct(x.sector_pre10_pct)}→` : "";
      return renderStockItem({
        name: x.name,
        badgesHtml: badges,
        metricHtml: `<span class="${x.pct_chg >= 0 ? 'c-up' : 'c-down'}">${fmtPct(x.pct_chg)}</span>`,
        sectorHtml: `<span class="si-sec-tag">${esc(x.weak_sector)} <span class="c-up">${esc(preTxt)}</span><span class="c-down">今${fmtPct(x.sector_pct_chg)}</span></span>${extraWsHtml}${sectorMicroTag(x.industry !== x.weak_sector ? x.industry : '', (x.concepts || [])[0] || '')}`,
        subText: `超额+${Number(x.excess_pct).toFixed(1)}% · 额${fmtYuan(x.turnover_amount)}`,
        clickAttr,
        title: x.resilience_note || "",
      });
    }).join("");
    return `<div class="theme-card">
      <div class="theme-head">
        <div class="theme-name">${ctTierPill(tier)} <span class="pill pill-gray">${countTxt}</span></div>
        <div style="display:flex;gap:5px;align-items:center;">${expandBtn}${filterBtn}</div>
      </div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:8px;">${esc(desc)}</div>
      <div id="${listId}" class="stock-list${items.length > 12 ? ' scrollable' : ''}" style="${items.length > 12 ? 'max-height:540px;' : ''}">${cards || '<span style="font-size:11.5px;color:var(--text-muted);">当前筛选板块下无该分层标的</span>'}</div>
    </div>`;
  }).filter(Boolean).join("");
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
    if (!matchGlobalStock(x.code, x.name)) return false;
    if (tf && x.tier !== tf) return false;
    if (sf && !matchCtWeakSector(x, sf)) return false;
    if (bf === "main_only" && x.board_type !== "主板") return false;
    if (bf === "no_20cm" && (x.board_type === "创业板" || x.board_type === "科创板")) return false;
    if (bf === "restricted_20cm" && x.board_type !== "创业板" && x.board_type !== "科创板") return false;
    if (bf && !["main_only", "no_20cm", "restricted_20cm"].includes(bf) && x.board_type !== bf) return false;
    if (ff.startsWith("fund_") && !matchFundFilter(x.code, ff)) return false;
    if (ff === "main_in" && !(x.main_net_amount > 0)) return false;
    if (ff === "main_big" && !(x.main_net_amount >= 3e7)) return false;
    if (ff === "non_zt" && x.is_zt_today) return false;
    if (ff === "ma_hit" && !x.ma_align_stage) return false;
    if (q) {
      const hay = [x.code, x.name, x.board_type, x.weak_sector, x.industry, x.sub_industry, ...(x.concepts || []), x.tier, x.resilience_note, fundSearchText(x.code)].join(" ").toLowerCase();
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
    const trClick = `onclick="openLhbOrStockModal('${esc(x.code)}')"`;
    const indLabel = x.industry ? (x.sub_industry ? `${x.industry} · ${x.sub_industry}` : x.industry) : "—";
    const cPills = (x.concepts || []).slice(0, 3).map(c =>
      `<span class="pill pill-blue" style="font-size:10px;padding:1px 5px;margin:1px 2px 0 0;cursor:pointer;" onclick="event.stopPropagation();document.getElementById('ctSearch').value='${esc(c)}';renderCounterTrendTable();">${esc(c)}</span>`
    ).join("");
    return `<tr ${trClick}>
      <td class="center"><strong style="font-size:14.5px;" class="${x.resilience_score >= 70 ? 'c-up' : 'c-blue'}">${Number(x.resilience_score || 0).toFixed(0)}</strong></td>
      <td class="center">${ctTierPill(x.tier)}</td>
      <td class="center">
        <div style="font-weight:700;">${esc(x.name)}${fundMicroBadge(x.code)}${x.is_bluechip ? ' <span class="pill pill-gray" style="font-size:10px;padding:1px 4px;">蓝筹</span>' : ''}${boardPermMicroBadge(x.board_type)}${x.is_zt_today ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 4px;">涨停</span>' : ''}${x.ma_align_stage ? ' <span class="pill pill-purple" style="font-size:10px;padding:1px 4px;">' + esc(x.ma_align_stage.slice(0, 4)) + '</span>' : ''}${x.fuyao_hot_rank > 0 ? ' <span class="pill pill-up" style="font-size:10px;padding:1px 4px;">🔥热#' + x.fuyao_hot_rank + '</span>' : ''}${zhangleMicroBadges(x)}</div>
        <div style="font-size:11px;color:var(--text-muted);">${esc(x.code)} · ${esc(x.board_type)}${(x.board_type === '创业板' || x.board_type === '科创板') ? '(需权限)' : ''}</div>
        ${fundSubLineHtml(x.code)}
      </td>
      <td class="center">
        <div style="font-weight:600;">${esc(x.weak_sector)}</div>
        <div style="font-size:11px;">${x.sector_pre10_pct ? `<span class="c-up">前10日${fmtPct(x.sector_pre10_pct)}</span> → ` : ''}<strong class="c-down">今${fmtPct(x.sector_pct_chg)}</strong></div>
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
    const preLbl = ws.pre10_pct ? `前10日${ws.pre10_pct >= 0 ? '+' : ''}${ws.pre10_pct.toFixed(1)}% → ` : "";
    opt.textContent = `${ws.name} (${preLbl}今${ws.pct_chg.toFixed(2)}% · ${ws.resister_count}只)`;
    ctSecSel.appendChild(opt);
  });
  ctSecSel.addEventListener("change", () => {
    ctActiveWeakSector = ctSecSel.value || "";
    renderCounterTrendSummary();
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

  if (toggleBtn && catWrap && !toggleBtn.dataset.bound) {
    toggleBtn.dataset.bound = "1";
    toggleBtn.addEventListener("click", () => {
      const hidden = catWrap.classList.toggle("hidden");
      toggleBtn.textContent = hidden ? "📖 展开 A 股知名游资风格全图谱" : "📕 收起游资风格全图谱";
    });
  }

  const filteredRadar = GLOBAL_Q.active
    ? radar.filter(d => (d.stocks || []).some(st => matchGlobalStock(st.code, st.name)))
    : radar.slice(0, 12);

  if (metaEl) {
    const hotCnt = radar.filter(d => d.role === "知名游资").length;
    const quantCnt = radar.filter(d => d.role === "量化").length;
    metaEl.textContent = `今日龙虎榜共识别活跃知名游资 ${hotCnt} 家 / 知名量化通道 ${quantCnt} 家（点击任意游资名可在下方明细表精准筛选）`;
  }

  if (grid) {
    if (!filteredRadar.length) {
      grid.innerHTML = `<div class="theme-card" style="grid-column:1/-1;"><div style="font-size:12px;color:var(--text-muted);">${GLOBAL_Q.active ? '当前检索股票未命中今日知名游资/量化席位雷达。' : '当日龙虎榜前五席位中暂未匹配到典型知名游资，可点击右上角查看 A 股知名游资风格全图谱。'}</div></div>`;
    } else {
      grid.innerHTML = filteredRadar.map(d => {
        const netCls = d.total_net >= 0 ? "c-up" : "c-down";
        const stList = GLOBAL_Q.active
          ? (d.stocks || []).filter(st => matchGlobalStock(st.code, st.name))
          : (d.stocks || []).slice(0, 5);
        const stockCards = stList.map(st => renderStockItem({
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
    if (!matchGlobalStock(x.code, x.name)) return false;
    const hps = x.hot_money_profiles || [];
    if (f.startsWith("fund_") && !matchFundFilter(x.code, f)) return false;
    if (f === "zt" && !x.is_zt_today) return false;
    if (f === "inst_buy" && !(x.inst_net_amount > 0)) return false;
    if (f === "top_hot" && !hps.some(h => h.style_type === "顶级格局游资")) return false;
    if (f === "relay_hot" && !hps.some(h => h.style_type === "龙头接力游资")) return false;
    if (f === "oneday_hot" && !hps.some(h => h.style_type === "一日游警惕")) return false;
    if (f === "hot" && !(x.buy_seats || []).some(s => s.role === "知名游资" || s.role === "量化")) return false;
    if (f === "lasa" && !(x.lasa_buy_ratio_pct >= 30)) return false;
    if (q) {
      const seatNames = [...(x.buy_seats||[]), ...(x.sell_seats||[])].map(s => s.name + " " + s.tag + " " + (s.style_short || "") + " " + (s.style_type || "")).join(" ");
      const hay = [x.code, x.name, x.industry, x.primary_theme, ...(x.concepts||[]), x.chip_verdict, x.lhb_summary, ...(x.reasons||[]), ...(x.seat_tags||[]), seatNames, fundSearchText(x.code)].join(" ").toLowerCase();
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
        <div><strong>${esc(x.name)}</strong> <span style="color:var(--text-muted);font-size:11px;">${esc(x.code)}</span>${fundMicroBadge(x.code)}</div>
        ${x.industry ? `<div style="font-size:11px;color:var(--text-muted);">${esc(x.industry)}</div>` : ''}
        ${fundSubLineHtml(x.code)}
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

function renderZbDtAndPrevTables() {
  const zbRows = (REPORT_DATA.zb_stocks || []).filter(z => matchGlobalStock(z.code, z.name));
  const dtRows = (REPORT_DATA.dt_stocks || []).filter(d => matchGlobalStock(d.code, d.name));
  const prevRows = (REPORT_DATA.prev_zt_stocks || []).filter(p => matchGlobalStock(p.code, p.name));

  document.getElementById("zbTbody").innerHTML = zbRows.map(z => {
    const tlTip = (z.seal_timeline || []).map(ev => ev.label).join(" ｜ ");
    const handsTxt = z.initial_seal_hands >= 10000 ? (z.initial_seal_hands / 10000).toFixed(1) + "万手" : (z.initial_seal_hands ? z.initial_seal_hands + "手" : "");
    return `
    <tr onclick="openLhbOrStockModal('${esc(z.code)}')" title="${esc(tlTip)}">
      <td>
        <div><strong>${esc(z.name)}</strong> <span style="color:var(--text-muted);font-size:11px;">${esc(z.code)}</span>${fundMicroBadge(z.code)}</div>
        <div style="font-size:11px;color:var(--text-muted);">首封 ${esc(z.first_seal_time)} · ${esc(z.zt_stats || '0/0')}</div>
        ${fundSubLineHtml(z.code)}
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
  }).join("") || `<tr><td colspan="9" class="center" style="color:var(--text-muted);">无匹配炸板记录</td></tr>`;

  document.getElementById("dtTbody").innerHTML = dtRows.map(d => `
    <tr onclick="openLhbOrStockModal('${esc(d.code)}')">
      <td><div><strong>${esc(d.name)}</strong> <span style="color:var(--text-muted);font-size:11px;">${esc(d.code)}</span>${fundMicroBadge(d.code)}</div>${fundSubLineHtml(d.code)}</td>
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
  `).join("") || `<tr><td colspan="10" class="center" style="color:var(--text-muted);">无匹配跌停记录</td></tr>`;

  document.getElementById("prevTbody").innerHTML = prevRows.map(p => {
    const ztRef = stockByCode[p.code];
    const clickAttr = `onclick="openLhbOrStockModal('${esc(p.code)}')"`;
    return `
    <tr ${clickAttr}>
      <td><div><strong>${esc(p.name)}</strong> <span style="color:var(--text-muted);font-size:11px;">${esc(p.code)}</span>${fundMicroBadge(p.code)}</div>${fundSubLineHtml(p.code)}</td>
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
  }).join("") || `<tr><td colspan="9" class="center" style="color:var(--text-muted);">无匹配昨日涨停记录</td></tr>`;
}
renderZbDtAndPrevTables();

// Render Top-of-Overview Multi-Module Omni-Resonance Picks ('全维多模块共振·核心严选池')
let omniBoardMode = "all"; // "all" | "main"
(function initOmniBoardToggle() {
  const wrap = document.getElementById("omniBoardToggle");
  if (!wrap) return;
  wrap.querySelectorAll("button[data-omni-bd]").forEach(btn => {
    btn.addEventListener("click", () => {
      omniBoardMode = btn.dataset.omniBd || "all";
      wrap.querySelectorAll("button[data-omni-bd]").forEach(b => b.classList.toggle("active", b === btn));
      renderOmniPicksPanel();
    });
  });
})();

function omniTagPill(t) {
  const cls = t.tone === "up" ? "pill-up"
    : (t.tone === "purple" ? "pill-purple"
      : (t.tone === "amber" ? "pill-amber"
        : (t.tone === "gray" ? "pill-gray" : "pill-blue")));
  return `<span class="pill ${cls}" style="font-size:10px;padding:1px 6px;">${esc(t.text)}</span>`;
}

function renderOmniPicksPanel() {
  const panel = document.getElementById("omniPicksPanel");
  const grid = document.getElementById("omniPicksGrid");
  const metaEl = document.getElementById("omniMeta");
  if (!panel || !grid) return;

  const om = REPORT_DATA.omni_picks || {};
  const buckets = om.buckets || [];
  const allItems = om.items || [];
  if (!om.enabled || !buckets.length) {
    panel.classList.add("hidden");
    return;
  }
  panel.classList.remove("hidden");

  // Update header toggle counts
  const wrap = document.getElementById("omniBoardToggle");
  if (wrap) {
    const matchedAll = allItems.filter(x => matchGlobalStock(x.code, x.name));
    const matchedMain = matchedAll.filter(x => x.board_type === "主板" || x.is_main_board);
    const btnAll = wrap.querySelector('button[data-omni-bd="all"]');
    const btnMain = wrap.querySelector('button[data-omni-bd="main"]');
    if (btnAll) btnAll.textContent = `全部严选 (${matchedAll.length})`;
    if (btnMain) btnMain.textContent = `✅ 仅沪深主板 (${matchedMain.length})`;
  }

  if (metaEl) {
    metaEl.textContent = `跨全站 7 大维度（含公司基本面）核验 ${om.total_candidates_checked || 0} 只候选 ｜ 自动排雷剔除 ${om.excluded_risk_count || 0} 只（微收亏损防*ST/解禁/减持/严重异动/拉萨接盘/一日游独食）及慢涨权重蓝筹 ｜ 最终严选 ${om.total_selected || allItems.length} 只高弹性共振标的`;
  }

  const cardsHtml = buckets.map(b => {
    const items = (b.items || []).filter(x => {
      if (!matchGlobalStock(x.code, x.name)) return false;
      if (omniBoardMode === "main" && x.board_type !== "主板" && !x.is_main_board) return false;
      return true;
    });
    if (GLOBAL_Q.active && !items.length) return "";

    const itemCards = items.map(x => {
      const mvYi = x.circulating_mv ? Math.round(x.circulating_mv / 1e8) : 0;
      const clickAttr = `onclick="openLhbOrStockModal('${esc(x.code)}')"`;
      const fObj = fundByCode[x.code];
      const fBadgeTxt = (fObj && fObj.fund_badge) || "";
      const tagHtml = (x.tags || []).filter(t => t.text !== fBadgeTxt).map(omniTagPill).join("");
      const indHtml = x.industry ? `<span class="si-sec-tag">${esc(x.industry)}</span>` : "";
      const conHtml = (x.concepts || [])[0] ? `<span class="si-sec-tag concept">${esc(x.concepts[0])}</span>` : "";
      return `<div class="omni-item" ${clickAttr}>
        <div class="si-row">
          <div class="si-left">
            <span class="si-name">${esc(x.name)}</span>
            <span style="font-size:11px;color:var(--text-muted);">${esc(x.code)}</span>
            ${boardPermMicroBadge(x.board_type)}${fundMicroBadge(x.code)}
            <span class="pill pill-up" style="font-size:10.5px;padding:1px 6px;">${x.dim_count}维共振 · ${Number(x.omni_score || 0).toFixed(0)}分</span>
          </div>
          <div class="si-metric">
            <span class="${x.pct_chg >= 0 ? 'c-up' : 'c-down'}">${fmtPct(x.pct_chg)}</span>
            ${mvYi ? `<span style="font-size:11px;font-weight:500;color:var(--text-muted);margin-left:4px;">流${mvYi}亿</span>` : ''}
          </div>
        </div>
        <div class="omni-tags">${indHtml}${conHtml}${tagHtml}</div>
        <div class="omni-reason">${esc(x.reason_summary || '')}</div>
        ${fObj && fObj.fund_short && fObj.fund_grade !== "unknown" ? `<div style="font-size:11px;color:var(--text-muted);margin-bottom:4px;">📊 基本面(${esc(fObj.report_period || '最新期')})：${esc(fObj.fund_short)}</div>` : ''}
        <div class="omni-foot">
          <span>✓ ${esc(x.safety_note || '已通过多维排雷')}</span>
          <button type="button" class="card-action-btn" style="padding:1px 7px;font-size:10.5px;" onclick="event.stopPropagation();setGlobalStockQuery('${esc(x.code)} ${esc(x.name)}', false);">🔍 全站追踪</button>
        </div>
      </div>`;
    }).join("");

    return `<div class="theme-card" style="background:var(--surface);">
      <div class="theme-head">
        <div class="theme-name">${esc(b.title)} <span class="pill pill-blue">精选 ${items.length} 只</span></div>
        ${b.total_qualified > items.length && !GLOBAL_Q.active && omniBoardMode === "all" ? `<span class="pill pill-gray" style="font-size:10.5px;">入围 ${b.total_qualified}</span>` : ''}
      </div>
      <div style="font-size:11.5px;color:var(--text-muted);margin-bottom:9px;line-height:1.45;">${esc(b.desc)}</div>
      <div class="stock-list${items.length > 5 ? ' scrollable' : ''}" style="${items.length > 5 ? 'max-height:580px;' : ''}">${itemCards || '<span style="font-size:11.5px;color:var(--text-muted);">当前板块筛选下暂无入围标的</span>'}</div>
    </div>`;
  }).filter(Boolean).join("");

  grid.innerHTML = cardsHtml || `<div class="theme-card" style="grid-column:1/-1;background:var(--surface);"><div style="font-size:12px;color:var(--text-muted);">当前检索股票未进入全维多模块共振核心严选池（可能仅命中单一维度或被蓝筹/排雷规则过滤）。</div></div>`;
}
renderOmniPicksPanel();

// Render Next-Day T+1 Verification & Post-Mortem of Previous Omni Picks
let omniVerifyFilter = "all"; // "all" | "diverged" | "partial" | "matched"
(function initOmniVerifyFilter() {
  const wrap = document.getElementById("omniVerifyFilterBar");
  if (!wrap) return;
  wrap.querySelectorAll("button[data-ov-filter]").forEach(btn => {
    btn.addEventListener("click", () => {
      omniVerifyFilter = btn.dataset.ovFilter || "all";
      wrap.querySelectorAll("button[data-ov-filter]").forEach(b => b.classList.toggle("active", b === btn));
      renderOmniVerifyPanel();
    });
  });
})();

function ovVerdictPill(item) {
  if (item.status === "matched") return `<span class="pill pill-up">${esc(item.verdict_label)}</span>`;
  if (item.status === "partial") return `<span class="pill pill-amber">${esc(item.verdict_label)}</span>`;
  return `<span class="pill pill-gray" style="background:var(--down-soft);color:var(--down);border-color:rgba(22,163,74,0.3);font-weight:700;">${esc(item.verdict_label)}</span>`;
}

function renderOmniVerifyPanel() {
  const panel = document.getElementById("omniVerifyPanel");
  const metaEl = document.getElementById("omniVerifyMeta");
  const concEl = document.getElementById("omniVerifyConclusionBox");
  const bGrid = document.getElementById("omniVerifyBucketGrid");
  if (!panel || !bGrid) return;

  const ov = REPORT_DATA.omni_verification || {};
  const rawItems = ov.items || [];
  if (!ov.enabled || !rawItems.length) {
    panel.classList.add("hidden");
    return;
  }

  const globalFiltered = rawItems.filter(x => matchGlobalStock(x.code, x.name));
  if (GLOBAL_Q.active && !globalFiltered.length) {
    panel.classList.add("hidden");
    return;
  }
  panel.classList.remove("hidden");

  if (metaEl) {
    metaEl.textContent = `选股日 ${ov.pick_date} → 验证日 ${ov.verify_date} ｜ 三大池全量核验 ${ov.total_picks} 只：符合预期 ${ov.matched_count} 只（一致率 ${Number(ov.match_rate_pct || 0).toFixed(1)}% · 日内给溢价率 ${Number(ov.profit_opp_rate_pct || 0).toFixed(1)}% · 命中 ${ov.next_zt_count || 0} 只涨停）｜ 分歧整固 ${ov.partial_count} 只 ｜ 走势背离 ${ov.diverged_count} 只`;
  }

  // Update filter button counts
  const wrap = document.getElementById("omniVerifyFilterBar");
  if (wrap) {
    const cntM = globalFiltered.filter(x => x.status === "matched").length;
    const cntP = globalFiltered.filter(x => x.status === "partial").length;
    const cntD = globalFiltered.filter(x => x.status === "diverged").length;
    const setTxt = (k, lbl) => {
      const b = wrap.querySelector(`button[data-ov-filter="${k}"]`);
      if (b) b.textContent = lbl;
    };
    setTxt("all", `全部核验 (${globalFiltered.length})`);
    setTxt("diverged", `❌ 走势不一致·深度归因 (${cntD})`);
    setTxt("partial", `⚠️ 冲高分歧/整固 (${cntP})`);
    setTxt("matched", `✅ 符合预期 (${cntM})`);
  }

  // Overall conclusion & lessons box
  if (concEl) {
    if (GLOBAL_Q.active) {
      concEl.innerHTML = "";
    } else {
      const causePills = (ov.cause_distribution || []).map(c =>
        `<span class="pill pill-amber" style="font-size:11px;">败因：${esc(c.cause)} (${c.count}只)</span>`
      ).join(" ");
      const lessonsHtml = (ov.actionable_lessons || []).map(ls =>
        `<div style="font-size:12px;color:var(--text);line-height:1.5;margin-top:4px;">• ${esc(ls)}</div>`
      ).join("");
      concEl.innerHTML = `
        <div class="summary-box" style="margin-bottom:12px;background:var(--surface);border-left-color:var(--amber);border:1px solid var(--border);border-left-width:4px;">
          <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:6px;margin-bottom:6px;">
            <strong style="font-size:13.5px;">📊 三大池全量实盘回验总评与纪律修正（均收 <span class="${ov.avg_close_pct >= 0 ? 'c-up' : 'c-down'}">${fmtPct(ov.avg_close_pct)}</span> / 盘中均高 <span class="c-up">${fmtPct(ov.avg_high_pct)}</span>）</strong>
            <div style="display:flex;gap:5px;flex-wrap:wrap;">${causePills}</div>
          </div>
          <div style="font-size:12.5px;line-height:1.55;color:var(--text);">${esc(ov.overall_conclusion || "")}</div>
          ${lessonsHtml ? `<div style="margin-top:8px;padding-top:7px;border-top:1px dashed var(--border);">${lessonsHtml}</div>` : ""}
        </div>
      `;
    }
  }

  const renderVerifiedStockCard = (x) => {
    const isDiv = x.status === "diverged";
    const isPart = x.status === "partial";
    const clickAttr = `onclick="openLhbOrStockModal('${esc(x.code)}')"`;
    const causeBadge = x.primary_cause
      ? `<span class="pill ${isDiv ? 'pill-amber' : 'pill-gray'}" style="font-size:10px;padding:1px 5px;">${esc(x.primary_cause)}</span>`
      : "";
    const flowTxt = x.has_next_flow
      ? ` · 今主力<strong class="${x.next_main_net >= 0 ? 'c-up' : 'c-down'}">${x.next_main_net >= 0 ? '+' : ''}${fmtYuan(x.next_main_net)}</strong>`
      : "";
    const secTxt = (x.sector_next_pct !== null && x.sector_next_pct !== undefined)
      ? ` · 板块<span class="${x.sector_next_pct >= 0 ? 'c-up' : 'c-down'}">${fmtPct(x.sector_next_pct)}</span>`
      : "";

    return `<div class="omni-item" ${clickAttr} style="${isDiv ? 'border-color:rgba(22,163,74,0.40);' : ''}">
      <div class="si-row">
        <div class="si-left">
          <span class="si-name">${esc(x.name)}</span>
          <span style="font-size:11px;color:var(--text-muted);">${esc(x.code)}</span>
          ${boardPermMicroBadge(x.board_type)}${fundMicroBadge(x.code)}
          ${ovVerdictPill(x)}
        </div>
        <div class="si-metric">
          <span class="${x.close_pct >= 0 ? 'c-up' : 'c-down'}" style="font-size:13.5px;">收 ${fmtPct(x.close_pct)}</span>
        </div>
      </div>
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:4px;font-size:11px;color:var(--text-muted);">
        <div style="display:flex;gap:4px;align-items:center;flex-wrap:wrap;">
          <span class="si-sec-tag">${esc(x.industry || '其他')}</span>
          <span class="pill pill-gray" style="font-size:10px;padding:1px 5px;">昨${x.pick_dim_count}维·${Number(x.pick_score || 0).toFixed(0)}分(${fmtPct(x.pick_pct_chg)})</span>
          ${causeBadge}
        </div>
        <div>开${fmtPct(x.open_pct)} · 高<span class="${x.high_pct >= 0 ? 'c-up' : 'c-down'}">${fmtPct(x.high_pct)}</span> · 量${Number(x.vol_chg_ratio || 1).toFixed(2)}x${flowTxt}${secTxt}</div>
      </div>
      ${(isDiv || isPart)
        ? `<div class="ov-diag-box${isDiv ? ' diverged' : ''}"><strong>${isDiv ? '🔍 不一致完整归因：' : '💡 分歧整固说明：'}</strong>${esc(x.diagnosis || '')}</div>`
        : `<div style="font-size:11px;color:var(--text-muted);line-height:1.45;">${esc(x.diagnosis || '')}</div>`}
    </div>`;
  };

  // Render 3 mirrored side-by-side verification columns:
  // 1) 🔥 涨停主升·多维共振核心  2) ⚡ 未涨停起爆·突破共振精选  3) 🧲 低位潜伏·暗吸蓄势精选
  const statusRank = { diverged: 0, partial: 1, matched: 2 };
  const colsHtml = (ov.bucket_stats || []).map((bs, idx) => {
    const bucketItems = globalFiltered
      .filter(x => x.bucket === bs.key && (omniVerifyFilter === "all" || x.status === omniVerifyFilter))
      .sort((a, b) => (statusRank[a.status] - statusRank[b.status]) || (a.status === "diverged" ? (a.close_pct - b.close_pct) : (b.close_pct - a.close_pct)));
    if (GLOBAL_Q.active && !bucketItems.length) return "";

    const listId = `ovBucketList_${idx}`;
    const expandBtn = bucketItems.length > 5 && !GLOBAL_Q.active
      ? `<button type="button" class="card-action-btn" onclick="toggleMaCardExpand('${listId}', this)">展开全部 ${bucketItems.length} 只</button>`
      : "";

    return `<div class="theme-card" style="background:var(--surface);">
      <div class="theme-head" style="margin-bottom:6px;">
        <div class="theme-name" style="font-size:13.5px;">
          <span>${esc(bs.title)}·次日验证</span>
          <span class="pill ${bs.match_rate_pct >= 55 ? 'pill-up' : 'pill-blue'}">一致 ${bs.matched_count}/${bs.total} (${Number(bs.match_rate_pct).toFixed(0)}%)</span>
        </div>
        ${expandBtn}
      </div>
      <div style="display:flex;gap:10px;flex-wrap:wrap;font-size:11.5px;margin-bottom:6px;color:var(--text-muted);">
        <span>均收 <strong class="${bs.avg_close_pct >= 0 ? 'c-up' : 'c-down'}">${fmtPct(bs.avg_close_pct)}</strong></span>
        <span>均高 <strong class="c-up">${fmtPct(bs.avg_high_pct)}</strong></span>
        <span>分歧 <strong>${bs.partial_count}</strong> · 背离 <strong class="${bs.diverged_count > 0 ? 'c-down' : ''}">${bs.diverged_count}</strong></span>
      </div>
      ${GLOBAL_Q.active || !bs.bucket_conclusion ? '' : `
        <div style="font-size:11.5px;line-height:1.5;padding:7px 9px;border-radius:8px;background:var(--surface-2);border:1px solid var(--border);margin-bottom:9px;color:var(--text);">
          <strong>📌 本池复盘结论：</strong>${esc(bs.bucket_conclusion)}
        </div>
      `}
      <div id="${listId}" class="stock-list${bucketItems.length > 5 && !GLOBAL_Q.active ? ' scrollable' : ''}" style="${bucketItems.length > 5 && !GLOBAL_Q.active ? 'max-height:580px;' : ''}">
        ${bucketItems.map(renderVerifiedStockCard).join("") || '<div style="font-size:11.5px;color:var(--text-muted);padding:6px 0;">当前筛选状态下本池无记录</div>'}
      </div>
    </div>`;
  }).filter(Boolean).join("");

  bGrid.innerHTML = colsHtml || `<div class="theme-card" style="grid-column:1/-1;background:var(--surface);"><div style="font-size:12px;color:var(--text-muted);">当前筛选条件下无核验记录。</div></div>`;
}
renderOmniVerifyPanel();

// Global Stock Search Controller (filters every module across all 10 tabs)
function computeGlobalTabHits() {
  const ztHits = (REPORT_DATA.zt_stocks || []).filter(s => matchGlobalStock(s.code, s.name)).length;
  const omniHits = (((REPORT_DATA.omni_picks || {}).items) || []).filter(x => matchGlobalStock(x.code, x.name)).length;
  const ovHits = (((REPORT_DATA.omni_verification || {}).items) || []).filter(x => matchGlobalStock(x.code, x.name)).length;
  const themeHits = (REPORT_DATA.theme_clusters || []).filter(cl => cl.codes.some(c => stockByCode[c] && matchGlobalStock(c, stockByCode[c].name))).length;
  const ciHits = (((REPORT_DATA.capital_inflow_radar || {}).items) || []).filter(x => matchGlobalStock(x.code, x.name)).length;
  const hrObj = REPORT_DATA.huatai_radar || {};
  const htCodes = new Set();
  [...(hrObj.focus_stocks || []), ...(hrObj.chip_breakout_pool || []), ...(hrObj.td9_green_dip_pool || []), ...(hrObj.td9_red_warn_pool || []), ...(hrObj.all_enriched_stocks || [])].forEach(x => {
    if (x && x.code && matchGlobalStock(x.code, x.name)) htCodes.add(x.code);
  });
  const htHits = htCodes.size;
  const maHits = (REPORT_DATA.market_ma_align_stocks || []).filter(x => matchGlobalStock(x.code, x.name)).length;
  const ctHits = (((REPORT_DATA.counter_trend_resisters || {}).items) || []).filter(x => matchGlobalStock(x.code, x.name)).length;
  const lhbHits = (REPORT_DATA.lhb_stocks || []).filter(x => matchGlobalStock(x.code, x.name)).length;
  const zbdtHits = (REPORT_DATA.zb_stocks || []).filter(z => matchGlobalStock(z.code, z.name)).length +
                   (REPORT_DATA.dt_stocks || []).filter(d => matchGlobalStock(d.code, d.name)).length;
  const prevHits = (REPORT_DATA.prev_zt_stocks || []).filter(p => matchGlobalStock(p.code, p.name)).length;

  const bm = REPORT_DATA.big_money_radar || {};
  const polItemHits = (REPORT_DATA.policy_items || []).filter(p =>
    (p.matched_zt_codes || []).some(c => matchGlobalStock(c, (stockByCode[c] || {}).name || "")) ||
    (p.matched_zt_names || []).some(nm => matchGlobalStock("", nm))
  ).length;
  const hwHits = (((bm.heavyweights || {}).items) || []).filter(x => matchGlobalStock(x.code, x.name)).length;
  const ntGuardHits = ((((bm.national_team || {}).weight_guard || {}).items) || []).filter(x => matchGlobalStock(x.code, x.name)).length;
  const ntCampHits = (((bm.national_team || {}).camps) || []).reduce((acc, c) => acc + (c.items || []).filter(x => matchGlobalStock(x.code, x.name)).length, 0);
  const instHits = (((bm.institutional_holdings || {}).groups) || []).reduce((acc, g) => acc + (g.items || []).filter(x => matchGlobalStock(x.code, x.name)).length, 0);
  const policyTotalHits = polItemHits + hwHits + ntGuardHits + ntCampHits + instHits;

  return [
    { tab: "overview", label: "总览与严选主线", count: omniHits + ovHits + ztHits + themeHits },
    { tab: "potential-tab", label: "潜力观察榜", count: ztHits },
    { tab: "cap-inflow-tab", label: "💰 资金高占比抢筹", count: ciHits },
    { tab: "huatai-tab", label: "🏛️ 华泰/涨乐专版", count: htHits },
    { tab: "ma-scan-tab", label: "🧲 四线/三线合一", count: maHits },
    { tab: "counter-tab", label: "🛡️ 逆势抗跌", count: ctHits },
    { tab: "policy-tab", label: "政策 / 国家队 / 机构重仓", count: policyTotalHits },
    { tab: "zt-table", label: "涨停明细与过程", count: ztHits },
    { tab: "lhb-table", label: "龙虎榜资金", count: lhbHits },
    { tab: "zbdt-table", label: "炸板/跌停池", count: zbdtHits },
    { tab: "prev-table", label: "昨日涨停溢价", count: prevHits },
  ];
}

function applyGlobalStockFilter(autoJumpIfEmpty = false) {
  const inp = document.getElementById("globalStockInput");
  const clrBtn = document.getElementById("globalStockClearBtn");
  const banner = document.getElementById("globalSearchBanner");
  const parsed = parseGlobalQuery(inp ? inp.value : "");
  Object.assign(GLOBAL_Q, parsed);

  if (clrBtn) clrBtn.classList.toggle("hidden", !GLOBAL_Q.active);
  const distRow = document.getElementById("overviewDistRow");
  const indPanel = document.getElementById("overviewIndustryPanel");
  if (distRow) distRow.classList.toggle("hidden", GLOBAL_Q.active);
  if (indPanel) indPanel.classList.toggle("hidden", GLOBAL_Q.active);

  // Re-render every module across all 10 tabs
  renderOmniPicksPanel();
  renderOmniVerifyPanel();
  renderCalendarTacticsRadar();
  renderPolicyFundingCards();
  renderPolicySignalGrids();
  renderPolicyTable();
  renderNationalTeamRadar();
  renderNationalTeamCampTable();
  renderBigMoneyRadar();
  renderHeavyweightTable();
  renderInstTable();
  renderLadder();
  renderThsCrossPanel();
  renderThemeClusters();
  renderZtTable();
  renderAnomalyRadar();
  renderMaAlignRadar();
  renderPotentialTierCards();
  renderPotentialTable();
  renderMarketMaScanSummary();
  renderMarketMaScanTable();
  renderCapitalInflowSummary();
  renderCapitalInflowTable();
  renderHuataiTab();
  renderCounterTrendSummary();
  renderCounterTrendTable();
  renderHotMoneyRadarAndCatalog();
  renderLhbTable();
  renderZbDtAndPrevTables();

  const tabHits = computeGlobalTabHits();
  const hitByTab = {};
  tabHits.forEach(h => { hitByTab[h.tab] = h.count; });

  document.querySelectorAll(".tab-btn").forEach(btn => {
    const tid = btn.dataset.tab;
    const cnt = hitByTab[tid] || 0;
    btn.classList.toggle("gs-hit", GLOBAL_Q.active && cnt > 0);
    btn.classList.toggle("gs-dim", GLOBAL_Q.active && cnt === 0);
  });

  if (!banner) return;
  if (!GLOBAL_Q.active) {
    banner.classList.add("hidden");
    banner.innerHTML = "";
    return;
  }

  // Find matched unique stocks across index
  const matchedStocks = [];
  ALL_REPORT_STOCKS.forEach(st => {
    if (matchGlobalStock(st.code, st.name)) matchedStocks.push(st);
  });

  const activeTabBtn = document.querySelector(".tab-btn.active");
  const curTab = activeTabBtn ? activeTabBtn.dataset.tab : "overview";
  const firstHitTab = tabHits.find(h => h.count > 0);
  if (autoJumpIfEmpty && firstHitTab && (hitByTab[curTab] || 0) === 0) {
    switchReportTab(firstHitTab.tab);
  }

  const singleSt = matchedStocks.length === 1 ? matchedStocks[0] : null;
  const modalBtnHtml = singleSt
    ? `<button type="button" class="card-action-btn" style="border-color:var(--up);color:var(--up);background:var(--up-soft);" onclick="openLhbOrStockModal('${esc(singleSt.code)}')">📊 打开个股全景诊断弹窗</button>`
    : "";

  const multiPillsHtml = matchedStocks.length > 1
    ? `<div style="display:flex;gap:5px;flex-wrap:wrap;align-items:center;">
        <span style="font-size:11.5px;color:var(--text-muted);">匹配到 ${matchedStocks.length} 只股票（点击精确锁定单只）：</span>
        ${matchedStocks.slice(0, 14).map(st =>
          `<button type="button" class="card-action-btn" onclick="setGlobalStockQuery('${esc(st.code)} ${esc(st.name)}', true)">${esc(st.name)} (${esc(st.code)})</button>`
        ).join("")}
      </div>`
    : "";

  const tabPillsHtml = tabHits.map(h => {
    if (h.count > 0) {
      return `<button type="button" class="pill pill-up" style="border:1px solid rgba(220,38,38,0.28);cursor:pointer;padding:3px 9px;" onclick="switchReportTab('${h.tab}')">✅ ${h.label} (${h.count})</button>`;
    }
    return `<span class="pill pill-gray" style="opacity:0.55;">${h.label} (0)</span>`;
  }).join("");

  const titleTxt = singleSt
    ? `🎯 全局单股锁定：<strong>${esc(singleSt.name)} (${esc(singleSt.code)})</strong> — 各模块已仅展示该股关联信息`
    : (matchedStocks.length > 0
        ? `🔍 全局检索「<strong>${esc(GLOBAL_Q.raw)}</strong>」— 共匹配 <strong>${matchedStocks.length}</strong> 只标的，各模块已同步过滤`
        : `⚠️ 全局检索「<strong>${esc(GLOBAL_Q.raw)}</strong>」— 当期报告各模块中未找到该股票`);

  banner.classList.remove("hidden");
  banner.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
      <div style="font-size:13px;">${titleTxt}</div>
      <div style="display:flex;gap:6px;align-items:center;">
        ${modalBtnHtml}
        <button type="button" class="card-action-btn" onclick="setGlobalStockQuery('', false)">✕ 清空全局检索（恢复全部）</button>
      </div>
    </div>
    ${multiPillsHtml}
    <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
      <span style="font-size:11.5px;color:var(--text-muted);font-weight:600;">跨模块命中直达：</span>
      ${tabPillsHtml}
    </div>
  `;
}

function setGlobalStockQuery(val, autoJump = true) {
  const inp = document.getElementById("globalStockInput");
  if (inp) inp.value = val;
  applyGlobalStockFilter(autoJump);
}

(function bindGlobalStockSearch() {
  const inp = document.getElementById("globalStockInput");
  const clr = document.getElementById("globalStockClearBtn");
  if (!inp) return;
  let timer = null;
  inp.addEventListener("input", () => {
    clearTimeout(timer);
    const isExactPick = /^\d{6}\s+\S+/.test(inp.value.trim());
    timer = setTimeout(() => applyGlobalStockFilter(isExactPick), isExactPick ? 10 : 120);
  });
  inp.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      clearTimeout(timer);
      applyGlobalStockFilter(true);
    } else if (e.key === "Escape" && inp.value) {
      e.stopPropagation();
      setGlobalStockQuery("", false);
      inp.blur();
    }
  });
  if (clr) {
    clr.addEventListener("click", () => {
      setGlobalStockQuery("", false);
      inp.focus();
    });
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes((document.activeElement || {}).tagName)) {
      e.preventDefault();
      inp.focus();
      inp.select();
    }
  });
})();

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

function bindModalTrackBtn(code, name) {
  const btn = document.getElementById("mGlobalTrackBtn");
  if (!btn) return;
  btn.onclick = () => {
    modal.classList.remove("open");
    setGlobalStockQuery(`${code} ${name || ""}`.trim(), true);
  };
}

function fillFundamentalModalSection(code) {
  const sec = document.getElementById("mFundamentalSection");
  if (!sec) return;
  const f = fundByCode[String(code || "").trim()];
  if (!f || f.fund_grade === "unknown") {
    sec.classList.add("hidden");
    sec.innerHTML = "";
    return;
  }
  sec.classList.remove("hidden");

  const fmtSignedYuan = (v) => {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
    const n = Number(v);
    return (n > 0 ? "+" : "") + fmtYuan(n);
  };
  const fmtOptPct = (v) => {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
    const n = Number(v);
    return (n >= 0 ? "+" : "") + n.toFixed(1) + "%";
  };

  let alertHtml = "";
  if (f.st_risk_flag && f.st_risk_note) {
    alertHtml = `<div class="summary-box" style="margin-bottom:8px;background:var(--down-soft);border-left-color:var(--down);color:var(--down);">
      <strong>🚨 退市新规财务类 *ST 红线预警：</strong>${esc(f.st_risk_note)}
    </div>`;
  } else if (f.deduct_loss) {
    alertHtml = `<div class="summary-box" style="margin-bottom:8px;background:var(--amber-soft);border-left-color:var(--amber);color:var(--amber);">
      <strong>⚠️ 扣非实亏提示：</strong>表面归母净利润为正（${fmtSignedYuan(f.net_profit)}），但扣非每股收益 <strong>${f.deduct_eps !== null && f.deduct_eps !== undefined ? Number(f.deduct_eps).toFixed(3) : '—'}元</strong> 为负，主业真实盈利承压。
    </div>`;
  } else if (f.forecast_tag) {
    const isPosFc = /预增|略增|扭亏|续盈/.test(f.forecast_tag);
    alertHtml = `<div class="summary-box" style="margin-bottom:8px;background:${isPosFc ? 'var(--up-soft)' : 'var(--amber-soft)'};border-left-color:${isPosFc ? 'var(--up)' : 'var(--amber)'};">
      <strong>📢 最新业绩预告（${esc(f.forecast_tag)}）：</strong>${esc(f.forecast_content || f.fund_short || '')}
    </div>`;
  }

  const peStr = (f.pe_ttm !== null && f.pe_ttm !== undefined)
    ? (Number(f.pe_ttm) > 0 ? `${Number(f.pe_ttm).toFixed(1)}x` : `亏损(${Number(f.pe_ttm).toFixed(0)})`)
    : "—";
  const pbStr = (f.pb !== null && f.pb !== undefined && Number(f.pb) > 0) ? `${Number(f.pb).toFixed(2)}x` : "—";
  const roeStr = (f.roe_pct !== null && f.roe_pct !== undefined) ? `${Number(f.roe_pct).toFixed(2)}%` : "—";
  const gpmStr = (f.gross_margin_pct !== null && f.gross_margin_pct !== undefined) ? `${Number(f.gross_margin_pct).toFixed(1)}%` : "—";
  const epsStr = `${f.basic_eps !== null && f.basic_eps !== undefined ? Number(f.basic_eps).toFixed(3) : '—'} / ${f.deduct_eps !== null && f.deduct_eps !== undefined ? Number(f.deduct_eps).toFixed(3) : '—'}`;
  const ocfStr = (f.ocf_per_share !== null && f.ocf_per_share !== undefined)
    ? `${Number(f.ocf_per_share) >= 0 ? '+' : ''}${Number(f.ocf_per_share).toFixed(2)}元`
    : "—";
  const totMvStr = (f.total_mv && Number(f.total_mv) > 0) ? fmtYuan(f.total_mv) : "—";

  const kpiRows = [
    [
      "归母净利润 / 同比",
      `${fmtSignedYuan(f.net_profit)} (${fmtOptPct(f.profit_yoy_pct)})`,
      f.is_loss ? "c-amber" : ((f.profit_yoy_pct || 0) >= 25 ? "c-up" : ""),
    ],
    [
      "营业总收入 / 同比",
      `${f.total_revenue ? fmtYuan(f.total_revenue) : '—'} (${fmtOptPct(f.revenue_yoy_pct)})`,
      f.st_risk_flag ? "c-down" : ((f.revenue_yoy_pct || 0) >= 15 ? "c-up" : ""),
    ],
    [
      "动态估值 PE-TTM / PB",
      `${peStr} / ${pbStr}`,
      (f.pe_ttm && f.pe_ttm > 0 && f.pe_ttm <= 25) ? "c-blue" : (f.is_loss ? "c-amber" : ""),
    ],
    [
      "ROE / 销售毛利率",
      `${roeStr} / ${gpmStr}`,
      (f.roe_pct || 0) >= 8 ? "c-up" : ((f.roe_pct || 0) < 0 ? "c-amber" : ""),
    ],
    [
      "基本EPS / 扣非EPS",
      epsStr,
      f.deduct_loss ? "c-amber" : "",
    ],
    [
      "每股经营现金流 / 总市值",
      `${ocfStr} / ${totMvStr}`,
      (f.ocf_per_share || 0) > 0 ? "c-blue" : "",
    ],
  ];

  sec.innerHTML = `
    <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:6px;margin-bottom:6px;">
      <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
        <span style="font-size:13px;font-weight:700;">📊 公司基本面全景画像（财报成长 · 盈利质量 · 估值 · 退市红线）</span>
        <span class="pill ${fundToneClass(f.fund_tone)}">${esc(f.fund_badge)} · 基本面 ${Number(f.fund_score || 50).toFixed(0)}分</span>
      </div>
      <div style="font-size:12px;color:var(--text-muted);">财报期：<strong>${esc(f.report_period || '最新期')}</strong>${f.bps !== null && f.bps !== undefined ? ` ｜ 每股净资产 ${Number(f.bps).toFixed(2)}元` : ''}</div>
    </div>
    ${alertHtml}
    <div class="detail-kpis" style="margin-bottom:0;">
      ${kpiRows.map(([l, v, cls]) => `<div class="dk-box" style="padding:7px 9px;"><div class="l">${l}</div><div class="v ${cls}" style="font-size:13px;">${esc(v)}</div></div>`).join("")}
    </div>
  `;
}

function fillZhangleModalSection(code) {
  const sec = document.getElementById("mZhangleSection");
  if (!sec) return;
  const z = stockByCode[code];
  const ci = ciByCode[code];
  const ma = maByCode[code];
  const ct = ctByCode[code];
  const ht = htEnrichedByCode[code];
  const hf = htFocusByCode[code];
  const src = Object.assign({}, ct || {}, ma || {}, ht || {}, ci || {}, z || {});
  if (ht) {
    ["mid_net_amount", "small_net_amount", "large_net_pct", "mid_net_pct", "small_net_pct", "order_split_tag", "td9_count", "td9_label", "winner_pct", "chip_avg_cost", "chip_conc_90_pct", "chip_peak_price", "chip_peak_tag", "huatai_tag", "td9_warn_note"].forEach(k => {
      if (!src[k] && ht[k]) src[k] = ht[k];
    });
  }
  const hasFlow4 = Boolean(src.super_net_amount || src.large_net_amount || src.mid_net_amount || src.small_net_amount);
  const hasCyq = Number(src.chip_conc_90_pct || 0) > 0 || Boolean(src.td9_label);
  const htTag = src.huatai_tag || (hf && hf.tag) || "";
  if (!hasFlow4 && !hasCyq && !htTag) {
    sec.classList.add("hidden");
    sec.innerHTML = "";
    return;
  }
  sec.classList.remove("hidden");

  let flowHtml = "";
  if (hasFlow4) {
    const sNet = Number(src.super_net_amount || 0);
    const lNet = Number(src.large_net_amount || 0);
    const mNet = Number(src.mid_net_amount || 0);
    const smNet = Number(src.small_net_amount || 0);
    const maxAbs = Math.max(1, Math.abs(sNet), Math.abs(lNet), Math.abs(mNet), Math.abs(smNet));
    const tiers = [
      ["🐋 超大单 (机构/大游资)", sNet, src.super_net_pct],
      ["🏦 大单 (大户/量化)", lNet, src.large_net_pct],
      ["⚖️ 中单 (中户博弈)", mNet, src.mid_net_pct],
      ["👥 小单 (散户筹码)", smNet, src.small_net_pct],
    ];
    const boxes = tiers.map(([lbl, v, pct]) => {
      const w = Math.max(4, Math.round((Math.abs(v) / maxAbs) * 100));
      const clr = v >= 0 ? "var(--up)" : "var(--down)";
      return `<div class="dk-box" style="padding:7px 9px;">
        <div class="l">${lbl}</div>
        <div class="v ${v >= 0 ? 'c-up' : 'c-down'}" style="font-size:13.5px;">${v >= 0 ? '+' : ''}${fmtYuan(v)}${pct ? ` <span style="font-size:10.5px;font-weight:500;">(${fmtPct(pct)})</span>` : ''}</div>
        <div style="height:4px;background:var(--surface-2);border-radius:3px;margin-top:4px;overflow:hidden;"><div style="width:${w}%;height:100%;background:${clr};border-radius:3px;"></div></div>
      </div>`;
    }).join("");
    flowHtml = `<div style="margin-bottom:${hasCyq || htTag ? '8px' : '0'};">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;margin-bottom:5px;">
        <span style="font-size:12.5px;font-weight:700;">📊 涨乐四档大小单深度拆解（主力 vs 散户筹码交换）</span>
        ${src.order_split_tag ? orderSplitPill(src.order_split_tag) : ''}
      </div>
      <div class="detail-kpis" style="margin-bottom:0;">${boxes}</div>
    </div>`;
  }

  let cyqHtml = "";
  if (hasCyq || htTag) {
    const win = Number(src.winner_pct || 0);
    const conc = Number(src.chip_conc_90_pct || 0);
    cyqHtml = `<div class="summary-box" style="margin-bottom:0;background:var(--surface);border:1px solid var(--border);border-left:3.5px solid var(--blue);">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;">
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
          <strong style="font-size:12.5px;">⛰️ 神奇九转 &amp; CYQ筹码峰诊断：</strong>
          ${src.td9_label ? td9BadgeHtml(src.td9_count, src.td9_label) : ''}
          ${src.chip_peak_tag ? chipTagPill(src.chip_peak_tag) : ''}
          ${htTag ? `<span class="pill pill-amber">${esc(htTag)}</span>` : ''}
        </div>
        ${conc > 0 ? `<div style="font-size:12px;">获利盘 <strong class="${win >= 75 ? 'c-up' : 'c-blue'}">${win.toFixed(1)}%</strong> ｜ 平均成本 <strong>${Number(src.chip_avg_cost || 0).toFixed(2)}元</strong> ｜ 主筹峰 <strong>${Number(src.chip_peak_price || 0).toFixed(2)}元</strong> ｜ 90%集中度 <strong>${conc.toFixed(1)}%</strong></div>` : ''}
      </div>
      ${conc > 0 ? `<div style="height:6px;background:var(--surface-2);border-radius:4px;margin-top:6px;overflow:hidden;" title="当前收盘价下方获利盘筹码占比 ${win.toFixed(1)}%"><div style="width:${Math.min(100, Math.max(2, win))}%;height:100%;background:linear-gradient(90deg, var(--blue), var(--up));"></div></div>` : ''}
      ${src.td9_warn_note ? `<div style="font-size:11.5px;color:var(--amber);margin-top:5px;">⚠️ ${esc(src.td9_warn_note)}</div>` : ''}
      ${hf && hf.note ? `<div style="font-size:11.5px;color:var(--text-muted);margin-top:4px;">📑 华泰投研记录：${esc(hf.note)}</div>` : ''}
    </div>`;
  }

  sec.innerHTML = flowHtml + cyqHtml;
}

function openLhbOrStockModal(code) {
  if (stockByCode[code]) { openStockModal(code); return; }
  const lhb = lhbByCode[code];
  const ci = ciByCode[code];
  const ma = maByCode[code];
  const ct = ctByCode[code];
  const om = omniByCode[code];
  const ov = ovByCode[code];
  const zb = zbByCode[code];
  const dt = dtByCode[code];
  const pz = prevZtByCode[code];
  const bmRec = bmHoldingsByCode[code];
  const bmQuote = bmRec ? bmRec.quote : null;
  const htRec = htEnrichedByCode[code];
  const hfRec = htFocusByCode[code];
  const idxSt = ALL_REPORT_STOCKS.get(code);

  if (!lhb && !ci && !ma && !ct && !om && !ov && !zb && !dt && !pz && !bmRec && !htRec && !hfRec && !idxSt) return;

  const name = (om && om.name) || (ci && ci.name) || (ma && ma.name) || (ct && ct.name)
    || (lhb && lhb.name) || (zb && zb.name) || (dt && dt.name) || (pz && pz.name)
    || (bmRec && bmRec.name) || (idxSt && idxSt.name) || code;
  const boardType = (om && om.board_type) || (ci && ci.board_type) || (ma && ma.board_type)
    || (ct && ct.board_type) || (ov && ov.board_type) || "";
  const industry = (om && om.industry) || (ci && ci.industry) || (ma && ma.industry)
    || (ct && ct.industry) || (lhb && lhb.industry) || (zb && zb.industry)
    || (dt && dt.industry) || (pz && pz.industry) || (ov && ov.industry) || (bmRec && bmRec.industry) || "";
  const subIndustry = (om && om.sub_industry) || (ci && ci.sub_industry) || (ma && ma.sub_industry) || (ct && ct.sub_industry) || "";

  const firstNum = (...vals) => {
    for (const v of vals) {
      if (v !== undefined && v !== null && !Number.isNaN(Number(v)) && Number(v) !== 0) return Number(v);
    }
    return null;
  };
  const firstPct = (...vals) => {
    for (const v of vals) {
      if (v !== undefined && v !== null && !Number.isNaN(Number(v))) return Number(v);
    }
    return null;
  };

  const closePrice = firstNum(
    ci && ci.close_price, ma && ma.close_price, ct && ct.close_price, om && om.close_price,
    lhb && lhb.close_price, zb && zb.close_price, dt && dt.close_price, ov && ov.next_close, bmQuote && bmQuote.close_price
  );
  const pctChg = firstPct(
    ci ? ci.pct_chg : null, ma ? ma.pct_chg : null, ct ? ct.pct_chg : null, om ? om.pct_chg : null,
    lhb ? lhb.pct_chg : null, zb ? zb.pct_chg : null, dt ? dt.pct_chg : null, pz ? pz.pct_chg : null,
    ov ? ov.close_pct : null, bmQuote ? bmQuote.pct_chg : null
  );
  const turnoverAmt = firstNum(
    ci && ci.turnover_amount, ma && ma.turnover_amount, ct && ct.turnover_amount, om && om.turnover_amount,
    zb && zb.turnover_amount, dt && dt.turnover_amount, pz && pz.turnover_amount, ov && ov.next_turnover_amount, bmQuote && bmQuote.turnover_amount
  );
  const turnoverRate = firstNum(
    ci && ci.turnover_rate, ma && ma.turnover_rate, ct && ct.turnover_rate, om && om.turnover_rate,
    lhb && lhb.turnover_rate, zb && zb.turnover_rate, dt && dt.turnover_rate, pz && pz.turnover_rate, ov && ov.next_turnover_rate
  );
  const circMv = firstNum(ci && ci.circulating_mv, ma && ma.circulating_mv, ct && ct.circulating_mv, om && om.circulating_mv);

  const conceptsSet = new Set();
  [om, ci, ma, ct, lhb, bmRec].forEach(obj => {
    ((obj && obj.concepts) || []).forEach(c => { if (c) conceptsSet.add(c); });
  });
  const concepts = Array.from(conceptsSet);

  document.getElementById("mTitle").textContent = `${name}（${code}）`;
  bindModalTrackBtn(code, name);

  const badges = [];
  if (boardType) badges.push(boardPermMicroBadge(boardType) || `<span class="pill pill-gray">${esc(boardType)}</span>`);
  if (fundByCode[code] && fundByCode[code].fund_badge && fundByCode[code].fund_grade !== "unknown") {
    badges.push(`<span class="pill ${fundToneClass(fundByCode[code].fund_tone)}">${esc(fundByCode[code].fund_badge)}</span>`);
  }
  if (industry) badges.push(`<span class="pill pill-gray">${esc(industry)}</span>`);
  if (om) badges.push(`<span class="pill pill-up">🎯核心严选 ${om.dim_count}维·${Number(om.omni_score || 0).toFixed(0)}分</span>`);
  if (ci) {
    badges.push(ciTierPill(ci.tier));
    if (ci.t1_verdict_code) badges.push(ciDualVerdictPill(ci));
  }
  if (ma) badges.push(maAlignPill(ma.ma_align_stage));
  if (ct) badges.push(ctTierPill(ct.tier));
  if (lhb) badges.push(`<span class="pill pill-amber">龙虎榜</span> ${verdictPill(lhb.chip_verdict)}`);
  if (zb) badges.push(`<span class="pill pill-amber">曾触涨停·炸${zb.break_count}次</span>`);
  if (dt) badges.push(`<span class="pill pill-gray" style="color:var(--down);">跌停(${dt.consecutive_dt}板)</span>`);
  if (pz && !pz.promoted_today) badges.push(`<span class="pill pill-blue">昨${pz.yesterday_boards}板断板</span>`);
  if (ov) badges.push(ovVerdictPill(ov));
  document.getElementById("mBadges").innerHTML = badges.join(" ");

  const subParts = [];
  if (boardType) subParts.push(boardType);
  if (industry) subParts.push(`所属行业：${industry}${subIndustry ? "·" + subIndustry : ""}`);
  if (closePrice !== null) subParts.push(`收盘 ${closePrice.toFixed(2)}元${pctChg !== null ? "（" + fmtPct(pctChg) + "）" : ""}`);
  else if (pctChg !== null) subParts.push(`当日涨跌 ${fmtPct(pctChg)}`);
  if (circMv !== null) subParts.push(`流通市值 ${fmtYuan(circMv)}`);
  if (lhb && lhb.em_explain) subParts.push(`东财解读：${lhb.em_explain}`);
  document.getElementById("mSub").textContent = subParts.join(" ｜ ");

  const summaryLines = [];
  if (om) {
    summaryLines.push(`<div><strong>🎯 核心严选多维共振（${esc(om.bucket_title || om.bucket || "综合严选")}）：</strong>${esc(om.reason_summary || "")} <span style="color:var(--text-muted);">［${esc(om.safety_note || "")}］</span></div>`);
  }
  if (ci) {
    summaryLines.push(`<div style="margin-top:${summaryLines.length ? 5 : 0}px;"><strong>💰 高占比资金抢筹（${Number(ci.inflow_score || 0).toFixed(0)}分）：</strong>主力净流入 <strong class="c-up">+${fmtYuan(ci.main_net_amount)}</strong>（单日吃掉流通盘 <strong>${Number(ci.main_net_mv_pct || 0).toFixed(2)}%</strong> · 占成交额 <strong>${Number(ci.main_net_pct || 0).toFixed(1)}%</strong>），近5日 ${ci.pos_days_5d || 0}/5 天净入（${ci.main_net_5d >= 0 ? "+" : ""}${fmtYuan(ci.main_net_5d)}）。</div>`);
    if (ci.t1_verdict_code) {
      summaryLines.push(`<div style="margin-top:4px;"><strong>⚖️ 次日 T+1 双面研判（${esc(ci.t1_verdict_label)} · 潜${Number(ci.t1_potential_score || 0).toFixed(0)} / 险${Number(ci.t1_dump_risk_score || 0).toFixed(0)}）：</strong><strong class="c-up">✅ 潜力：</strong>${esc(ci.t1_potential_summary || "")} ｜ <strong class="${ci.t1_verdict_code === 'high_dump_risk' ? 'c-down' : 'c-amber'}">${ci.t1_verdict_code === 'high_dump_risk' ? '🚨 砸盘风险：' : '🛡️ 风控观察：'}</strong>${esc(ci.t1_dump_risk_summary || "")}${ci.t1_action_hint ? `（应对：${esc(ci.t1_action_hint)}）` : ""}</div>`);
    }
  }
  if (ma) {
    summaryLines.push(`<div style="margin-top:${summaryLines.length ? 5 : 0}px;"><strong>🧲 均线合一形态（${Number(ma.quality_score || 0).toFixed(0)}分）：</strong>${esc(ma.ma_align_note || ma.ma_align_stage)}（MA5/10/20/60 = ${ma.ma5}/${ma.ma10}/${ma.ma20}/${ma.ma60 || "-"}）。</div>`);
  }
  if (ct) {
    summaryLines.push(`<div style="margin-top:${summaryLines.length ? 5 : 0}px;"><strong>🛡️ 弱势板块逆势抗跌（${Number(ct.resilience_score || 0).toFixed(0)}分）：</strong>在下跌板块「${esc(ct.weak_sector)}（${fmtPct(ct.sector_pct_chg)}）」中逆势跑赢 <strong class="c-up">+${Number(ct.excess_pct || 0).toFixed(2)}%</strong> — ${esc(ct.resilience_note || "")}</div>`);
  }
  if (lhb) {
    summaryLines.push(`<div style="margin-top:${summaryLines.length ? 5 : 0}px;"><strong>🐉 龙虎榜资金摘要：</strong>${esc(lhb.lhb_summary)}</div>`);
  }
  if (zb) {
    summaryLines.push(`<div style="margin-top:${summaryLines.length ? 5 : 0}px;"><strong>💥 炸板封单轨迹：</strong>首封 ${esc(zb.first_seal_time)} · ${esc(zb.seal_decay_tag || "开板分歧")}（初始封单 ${zb.initial_seal_amount > 0 ? fmtYuan(zb.initial_seal_amount) : "-"} · ${esc(zb.seal_trajectory || "")}）</div>`);
  }
  if (dt) {
    summaryLines.push(`<div style="margin-top:${summaryLines.length ? 5 : 0}px;"><strong>📉 跌停盘口记录：</strong>${dt.consecutive_dt}连跌停 · 最后封死 ${esc(dt.last_seal_time)} · 跌停封单 ${fmtYuan(dt.seal_amount)}（开板 ${dt.open_count} 次）</div>`);
  }
  if (pz) {
    summaryLines.push(`<div style="margin-top:${summaryLines.length ? 5 : 0}px;"><strong>⏮️ 昨日涨停今日溢价：</strong>昨日 ${pz.yesterday_boards} 板（首封 ${esc(pz.yesterday_seal_time)}）→ 今日 ${fmtPct(pz.pct_chg)}（${pz.promoted_today ? "晋级成功" : "断板分歧"}）</div>`);
  }
  if (ov) {
    const ovPickDate = ov.pick_date || ((REPORT_DATA.omni_verification || {}).pick_date) || "上期";
    summaryLines.push(`<div style="margin-top:${summaryLines.length ? 5 : 0}px;"><strong>📋 上期(${esc(ovPickDate)})严选今日实盘回验：</strong>开${fmtPct(ov.open_pct)} · 最高${fmtPct(ov.high_pct)} · 收盘${fmtPct(ov.close_pct)} — ${esc(ov.diagnosis || "")}</div>`);
  }
  if (bmRec && bmRec.notes.length) {
    summaryLines.push(`<div style="margin-top:${summaryLines.length ? 5 : 0}px;"><strong>🏦 国家队 / 机构重仓与权重跟踪：</strong>${esc(bmRec.notes.join("；"))}</div>`);
  }
  if (!summaryLines.length && idxSt) {
    summaryLines.push(`<div><strong>📌 全站模块命中：</strong>${esc(Array.from(idxSt.mods).join(" · "))}</div>`);
  }
  document.getElementById("mSummary").innerHTML = summaryLines.join("");

  const mainNetVal = ci ? ci.main_net_amount : (ct && ct.flow_source === "sina" ? ct.main_net_amount : (bmQuote ? bmQuote.main_net_amount : (ov && ov.has_next_flow ? ov.next_main_net : null)));
  const mainNet5d = ci ? ci.main_net_5d : (ct && ct.flow_source === "sina" ? ct.main_net_5d : (bmQuote ? bmQuote.main_net_5d : null));
  const posDays5d = ci ? ci.pos_days_5d : (ct && ct.flow_source === "sina" ? ct.pos_days_5d : (bmQuote ? bmQuote.pos_days_5d : null));

  const kpis = [
    ["当日涨跌幅", pctChg !== null ? fmtPct(pctChg) : "-", pctChg !== null ? (pctChg >= 0 ? "c-up" : "c-down") : ""],
    ["收盘价 / 流通市值", `${closePrice !== null ? closePrice.toFixed(2) + "元" : "-"} / ${circMv !== null ? fmtYuan(circMv) : "-"}`, ""],
    ["成交额 / 换手率", `${turnoverAmt !== null ? fmtYuan(turnoverAmt) : "-"}${turnoverRate !== null ? " (" + turnoverRate.toFixed(1) + "%)" : ""}`, ""],
    [
      mainNetVal !== null ? "主力净流入" : (lhb ? "龙虎榜净买" : "主力净流入"),
      mainNetVal !== null ? `${mainNetVal >= 0 ? "+" : ""}${fmtYuan(mainNetVal)}` : (lhb ? fmtYuan(lhb.lhb_net_amount) : "-"),
      mainNetVal !== null ? (mainNetVal >= 0 ? "c-up" : "c-down") : (lhb ? (lhb.lhb_net_amount >= 0 ? "c-up" : "c-down") : ""),
    ],
    [
      ci ? "占流通盘 / 占成交比" : (lhb ? "机构 / 北向净买" : "占流通盘 / 占成交比"),
      ci ? `${Number(ci.main_net_mv_pct || 0).toFixed(2)}% / ${Number(ci.main_net_pct || 0).toFixed(1)}%`
         : (lhb ? `${fmtYuan(lhb.inst_net_amount)} / ${fmtYuan(lhb.north_net_amount)}` : (ct && ct.flow_source === "sina" ? `净占 ${fmtPct(ct.main_net_pct)}` : "-")),
      ci ? "c-up" : (lhb && lhb.inst_net_amount > 0 ? "c-up" : "c-blue"),
    ],
    [
      "近5日主力累计",
      mainNet5d !== null ? `${mainNet5d >= 0 ? "+" : ""}${fmtYuan(mainNet5d)}${posDays5d !== null ? " (" + posDays5d + "/5天)" : ""}` : "-",
      mainNet5d !== null ? (mainNet5d >= 0 ? "c-up" : "c-down") : "",
    ],
    [
      "四线 / 三线离散度",
      ma ? `${ma.ma4_spread_pct < 500 ? Number(ma.ma4_spread_pct).toFixed(1) + "%" : "-"} / ${ma.ma3_spread_pct < 500 ? Number(ma.ma3_spread_pct).toFixed(1) + "%" : "-"}` : "未进粘合池",
      ma ? "c-up" : "",
    ],
    [
      ma ? "5日量比 / 放量状态" : (lhb ? "龙虎榜成交占比" : "量能 / 板块对比"),
      ma ? `${Number(ma.vol_ratio_5d || 1).toFixed(1)}x (${ma.volume_surge_tag || "平量"})`
         : (lhb ? `${lhb.lhb_deal_ratio_pct.toFixed(1)}% (买${fmtYuan(lhb.lhb_buy_amount)})`
         : (ct ? `跑赢${ct.weak_sector} +${Number(ct.excess_pct || 0).toFixed(1)}%`
         : (ov ? `较昨量 ${Number(ov.vol_chg_ratio || 1).toFixed(2)}x` : "-"))),
      ma && ma.vol_ratio_5d >= 1.8 ? "c-up" : "c-blue",
    ],
  ];
  document.getElementById("mKpis").innerHTML = kpis.map(([l, v, cls]) =>
    `<div class="dk-box"><div class="l">${l}</div><div class="v ${cls}">${esc(v)}</div></div>`
  ).join("");
  fillFundamentalModalSection(code);
  fillZhangleModalSection(code);

  const chartBox = document.getElementById("mChartBox");
  if (chartBox) chartBox.classList.add("hidden");
  fillLhbModalSection(lhb);
  document.getElementById("mShareholderSection").classList.add("hidden");
  document.getElementById("mTechFinSection").classList.add("hidden");
  document.getElementById("mConcepts").innerHTML = concepts.length
    ? concepts.map(c => `<span class="concept-tag" onclick="filterByConcept('${esc(c)}')">${esc(c)}</span>`).join("")
    : `<span style="color:var(--text-muted);font-size:12px;">—</span>`;
  document.getElementById("mBiz").textContent =
    (lhb && (lhb.reasons || []).length ? "龙虎榜上榜原因：" + lhb.reasons.join("；") : "")
    || (om && om.reason_summary)
    || (ci && ci.inflow_note)
    || (ma && ma.ma_align_note)
    || (ct && ct.resilience_note)
    || (bmRec && bmRec.notes.join("；"))
    || "跨模块量化筛选入选标的（点击右上角「🔍 全站追踪」可在全站 10 大页签锁定查看该股全部关联记录）";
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
    const isDownSev = s.anomaly_control_stage === "已触严重异动" && s.severe_direction === "down";
    const isRed = (s.anomaly_control_stage === "已触严重异动" && !isDownSev) || s.anomaly_control_stage === "强控异动区";
    const isAmb = s.anomaly_control_stage === "控异动预警" || isDownSev;
    anomBox.style.background = isRed ? "var(--up-soft)" : (isAmb ? "var(--amber-soft)" : "var(--blue-soft)");
    anomBox.style.borderLeftColor = isRed ? "var(--up)" : (isAmb ? "var(--amber)" : "var(--blue)");
    const capHtml = (s.next_day_safe_gain_pct !== null && s.next_day_safe_gain_pct !== undefined)
      ? ` ｜ <strong>明日压异动收盘上限：${fmtPct(s.next_day_safe_gain_pct)}</strong>（明日若再涨停必触严重异动）`
      : (s.est_boards_to_severe && s.anomaly_control_stage !== "已触严重异动"
          ? ` ｜ <strong>距【${esc(s.tightest_severe_rule || '严重异动')}】预计剩余约 ${Number(s.est_boards_to_severe).toFixed(1)} 板</strong>`
          : "");
    const trigClauses = [];
    if (s.triggered_3d_today && s.trigger_3d_clause) trigClauses.push(`📢 今日3日异动：${s.trigger_3d_clause}`);
    if (s.triggered_1d_lhb_today && (s.lhb_1d_clauses || []).length) trigClauses.push(`📋 单日龙虎榜公开项：${s.lhb_1d_clauses.join("、")}`);
    anomBox.innerHTML = `<strong>🚦 异动与控异动状态：${esc(s.anomaly_control_stage)}${isDownSev ? '（前期暴跌负向触发监控）' : ''}</strong>${capHtml}<div style="margin-top:3px;font-size:12px;">${esc(s.anomaly_control_note || '')}</div>${trigClauses.length ? `<div style="margin-top:3px;font-size:11.5px;color:var(--blue);">${esc(trigClauses.join(" ｜ "))}</div>` : ''}`;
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
  const headTxt = (s.next_day_safe_gain_pct !== null && s.next_day_safe_gain_pct !== undefined)
    ? `压线≤${fmtPct(s.next_day_safe_gain_pct)}`
    : (s.est_boards_to_severe ? `约剩${Number(s.est_boards_to_severe).toFixed(1)}板` : "余量充裕");
  const limDenom = s.normal_anomaly_10d_limit > 0 ? `/${s.normal_anomaly_10d_limit}` : "";
  const kpis = [
    ["3日 / 10日 / 30日偏离", `${fmtPct(s.dev_3d_pct||0)} / ${fmtPct(s.dev_10d_pct||0)} / ${fmtPct(s.dev_30d_pct||0)}`, anomColor],
    ["10日同正向 / 连板余量", `${s.normal_anomaly_10d_count||0}${limDenom}次 · ${headTxt}`, anomColor],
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
  const om = omniByCode[code];
  const ov = ovByCode[code];
  const ci = ciByCode[code];
  document.getElementById("mTitle").textContent = `${s.name}（${s.code}）`;
  bindModalTrackBtn(s.code, s.name);
  document.getElementById("mBadges").innerHTML = `
    <span class="pill pill-up">${esc(s.zt_stats_label)}</span>
    <span class="pill pill-blue">${esc(s.primary_theme)}</span>
    ${fundMicroBadge(s.code, "font-size:11px;padding:2px 7px;")}
    ${om ? `<span class="pill pill-up">🎯核心严选 ${om.dim_count}维·${Number(om.omni_score || 0).toFixed(0)}分</span>` : ''}
    ${ci && ci.t1_verdict_code ? ciDualVerdictPill(ci) : ''}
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
  const ciDualModalHtml = (ci && ci.t1_verdict_code)
    ? `<div style="margin-top:4px;font-size:12px;"><strong>⚖️ 资金抢筹次日双面研判（${esc(ci.t1_verdict_label)} · 潜${Number(ci.t1_potential_score || 0).toFixed(0)} / 险${Number(ci.t1_dump_risk_score || 0).toFixed(0)}）：</strong><strong class="c-up">✅ 潜力：</strong>${esc(ci.t1_potential_summary || "")} ｜ <strong class="${ci.t1_verdict_code === 'high_dump_risk' ? 'c-down' : 'c-amber'}">${ci.t1_verdict_code === 'high_dump_risk' ? '🚨 砸盘风险：' : '🛡️ 风控观察：'}</strong>${esc(ci.t1_dump_risk_summary || "")}${ci.t1_action_hint ? `（应对：${esc(ci.t1_action_hint)}）` : ""}</div>`
    : "";
  document.getElementById("mSummary").innerHTML =
    `<strong>涨停过程复盘：</strong>${esc(s.process_summary)}` +
    (om ? `<div style="margin-top:4px;font-size:12px;"><strong>🎯 核心严选多维共振：</strong>${esc(om.reason_summary)} <span style="color:var(--text-muted);">［${esc(om.safety_note)}］</span></div>` : "") +
    ciDualModalHtml +
    (ov ? `<div style="margin-top:4px;font-size:12px;"><strong>📋 上期(${esc(ov.pick_date || ((REPORT_DATA.omni_verification || {}).pick_date) || '上期')})严选连板延续回验：</strong>${esc(ov.verdict_label)} — ${esc(ov.diagnosis)}</div>` : "") +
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
  fillFundamentalModalSection(code);
  fillZhangleModalSection(code);

  const chartBox = document.getElementById("mChartBox");
  if (chartBox) chartBox.classList.remove("hidden");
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
  const activeTab = (document.querySelector(".tab-btn.active") || {}).dataset?.tab || "overview";
  const tabSearchMap = {
    "cap-inflow-tab": ["ciSearch", renderCapitalInflowTable],
    "huatai-tab": ["htSearch", renderHuataiDetailTable],
    "ma-scan-tab": ["maScanSearch", renderMarketMaScanTable],
    "counter-tab": ["ctSearch", renderCounterTrendTable],
    "lhb-table": ["lhbSearch", renderLhbTable],
    "potential-tab": ["potSearch", renderPotentialTable],
  };
  if (tabSearchMap[activeTab]) {
    const [inpId, fn] = tabSearchMap[activeTab];
    const inp = document.getElementById(inpId);
    if (inp) {
      inp.value = concept;
      fn();
      inp.closest(".panel")?.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
  }
  document.querySelector('.tab-btn[data-tab="zt-table"]').click();
  document.getElementById("themeFilter").value = "";
  document.getElementById("industryFilter").value = "";
  document.getElementById("patternFilter").value = "";
  document.getElementById("boardFilter").value = "";
  document.getElementById("anomalyFilter").value = "";
  document.getElementById("maAlignFilter").value = "";
  if (document.getElementById("fundFilter")) document.getElementById("fundFilter").value = "";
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
  const handleDetailPointer = (clientX) => {
    const rect = svg.getBoundingClientRect();
    const relX = ((clientX - rect.left) / rect.width) * W;
    if (relX < pL || relX > W - pR) { tooltip.style.display = "none"; crossX.style.display = "none"; return; }
    const idx = Math.min(bars.length - 1, Math.max(0, Math.round(((relX - pL) / plotW) * (bars.length - 1))));
    const b = bars[idx];
    const cx = xAt(idx);
    crossX.setAttribute("x1", cx); crossX.setAttribute("x2", cx); crossX.style.display = "block";
    tooltip.innerHTML = `<strong>${b.time}</strong> ｜ 价 ${b.close.toFixed(2)}（${fmtPct(b.pct_chg)}）｜ 均 ${(b.avg_price||b.close).toFixed(2)} ｜ 额 ${fmtYuan(b.amount)}`;
    tooltip.style.display = "block";
    const px = (clientX - rect.left);
    const tipW = Math.min(tooltip.offsetWidth || 240, rect.width - 16);
    tooltip.style.left = Math.max(8, Math.min(rect.width - tipW - 8, px > rect.width * 0.6 ? px - tipW - 10 : px + 10)) + "px";
    tooltip.style.top = "36px";
  };
  svg.addEventListener("mousemove", (evt) => handleDetailPointer(evt.clientX));
  svg.addEventListener("touchstart", (evt) => {
    if (evt.touches && evt.touches[0]) handleDetailPointer(evt.touches[0].clientX);
  }, { passive: true });
  svg.addEventListener("touchmove", (evt) => {
    if (evt.touches && evt.touches[0]) handleDetailPointer(evt.touches[0].clientX);
  }, { passive: true });
  svg.addEventListener("mouseleave", () => { tooltip.style.display = "none"; crossX.style.display = "none"; });
}

// Mobile UX Enhancements: Sticky Stock Columns, Collapsible Filter Bars & Floating Actions
(function initMobileEnhancements() {
  // 1. Auto-detect stock-name column in every data table for pure-CSS mobile sticky first column
  document.querySelectorAll(".table-wrap table").forEach(tbl => {
    const ths = Array.from(tbl.querySelectorAll("thead th"));
    const idx = ths.findIndex(th => {
      const t = (th.textContent || "").trim();
      return t.startsWith("股票") || t.startsWith("代码") || t.startsWith("ETF名称");
    });
    if (idx >= 0 && idx <= 3) {
      tbl.dataset.stockCol = String(idx + 1);
    }
  });

  // 2. Inject collapsible filter/sort toggle button into multi-select filter bars on mobile
  document.querySelectorAll(".filter-bar").forEach(bar => {
    const selects = Array.from(bar.querySelectorAll("select"));
    const inp = bar.querySelector("input[type='text']");
    if (selects.length < 2 || !inp) return;
    bar.classList.add("has-mob-toggle");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "mob-filter-toggle";
    const updateLabel = () => {
      const activeCnt = selects.filter(s => s.selectedIndex > 0).length;
      const expanded = bar.classList.contains("mob-expanded");
      btn.classList.toggle("active", activeCnt > 0 || expanded);
      btn.textContent = expanded
        ? `🔼 收起筛选${activeCnt ? ' (' + activeCnt + ')' : ''}`
        : `⚙️ 筛选/排序${activeCnt ? ' (' + activeCnt + ')' : ''}`;
    };
    updateLabel();
    btn.addEventListener("click", () => {
      bar.classList.toggle("mob-expanded");
      updateLabel();
    });
    selects.forEach(s => s.addEventListener("change", updateLabel));
    inp.insertAdjacentElement("afterend", btn);
  });

  // 3. Mobile floating Back-to-Top & Quick-Search FAB
  const fabWrap = document.getElementById("mobileFabWrap");
  const fabTop = document.getElementById("mobFabTopBtn");
  const fabSearch = document.getElementById("mobFabSearchBtn");
  if (fabWrap) {
    window.addEventListener("scroll", () => {
      fabWrap.classList.toggle("visible", window.scrollY > 360);
    }, { passive: true });
  }
  if (fabTop) {
    fabTop.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
  }
  if (fabSearch) {
    fabSearch.addEventListener("click", () => {
      window.scrollTo({ top: 0, behavior: "smooth" });
      setTimeout(() => {
        const inp = document.getElementById("globalStockInput");
        if (inp) { inp.focus(); inp.select(); }
      }, 220);
    });
  }
})();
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
        "capital_inflow_radar": report.capital_inflow_radar,
        "huatai_radar": report.huatai_radar,
        "omni_picks": report.omni_picks,
        "omni_verification": report.omni_verification,
        "fundamentals_map": report.fundamentals_map,
        "calendar_radar": report.calendar_radar,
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
        capital_inflow_count=len((report.capital_inflow_radar or {}).get("items") or []),
        huatai_pool_count=len(
            {
                str(x.get("code") or "")
                for k in ("focus_stocks", "chip_breakout_pool", "td9_green_dip_pool", "td9_red_warn_pool")
                for x in ((report.huatai_radar or {}).get(k) or [])
                if x.get("code")
            }
        ),
        payload_json=payload_json,
    )
    out.write_text(html, encoding="utf-8")
    return out
