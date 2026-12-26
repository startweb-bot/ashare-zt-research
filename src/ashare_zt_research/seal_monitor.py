"""Intraday seal-order change & broken-board duration detector (封单变化检测与炸板耗时还原)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import akshare as ak

if TYPE_CHECKING:
    from .fetcher import AShareFetcher
    from .models import StockZTDetail, ZhaBanStock


def _fmt_yi(amount: float) -> str:
    if amount >= 1e8:
        return f"{amount / 1e8:.2f}亿"
    if amount >= 1e4:
        return f"{amount / 1e4:.0f}万"
    return f"{amount:.0f}元"


def _to_sec(hhmmss: str) -> int:
    """Convert HH:MM:SS (or HH:MM) to seconds since midnight."""
    s = str(hhmmss or "").strip()
    parts = s.split(":")
    try:
        h = int(parts[0]) if len(parts) > 0 else 0
        m = int(parts[1]) if len(parts) > 1 else 0
        sec = int(parts[2]) if len(parts) > 2 else 0
        return h * 3600 + m * 60 + sec
    except Exception:
        return 0


def trading_seconds_between(t_start: str, t_end: str) -> int:
    """Compute actual A-share trading seconds between t_start and t_end (excluding 11:30-13:00 lunch)."""
    s1 = _to_sec(t_start)
    s2 = _to_sec(t_end)
    if s1 <= 0 or s2 <= 0 or s2 <= s1:
        return 0
    # Clamp call-auction seal (09:25) to continuous trading open (09:30) for hold-duration accuracy
    open_sec = 9 * 3600 + 30 * 60
    if s1 < open_sec and s2 >= open_sec:
        s1 = open_sec
    lunch_start = 11 * 3600 + 30 * 60
    lunch_end = 13 * 3600
    diff = s2 - s1
    if s1 < lunch_start and s2 > lunch_end:
        diff -= (lunch_end - lunch_start)
    elif s1 < lunch_start < s2 <= lunch_end:
        diff = lunch_start - s1
    elif lunch_start <= s1 < lunch_end < s2:
        diff = s2 - lunch_end
    return max(0, diff)


def format_duration_cn(secs: int) -> str:
    """Format trading duration in crisp Chinese (e.g. '12秒', '5分27秒', '1小时12分')."""
    if secs <= 0:
        return "<1秒"
    if secs < 60:
        return f"{secs}秒"
    mins, rem_s = divmod(secs, 60)
    if mins < 60:
        return f"{mins}分{rem_s:02d}秒" if rem_s > 0 else f"{mins}分钟"
    hrs, rem_m = divmod(mins, 60)
    return f"{hrs}小时{rem_m:02d}分" if rem_m > 0 else f"{hrs}小时"


def fetch_seal_order_events(fetcher: AShareFetcher, date_yyyymmdd: str) -> dict[str, dict[str, Any]]:
    """Fetch exact second-by-second 封涨停板 & 打开涨停板 events from Eastmoney changes API.

    Date-guarded: only pulls live daily tape events when date_yyyymmdd matches the latest
    closed trading day, and caches to disk for repeatable re-runs.
    """
    cache_path = fetcher._day_cache_dir(date_yyyymmdd) / "seal_order_events.json"
    cached = fetcher._read_json_cache(cache_path)
    if cached is not None and isinstance(cached, dict) and cached:
        return cached

    try:
        latest_closed = fetcher.resolve_trade_date(None, require_closed=True)
        if date_yyyymmdd != latest_closed:
            return {}
    except Exception:
        pass

    events: dict[str, dict[str, Any]] = {}

    def _ensure(code: str) -> dict[str, Any]:
        if code not in events:
            events[code] = {"seal_events": [], "open_events": []}
        return events[code]

    # 1. 封涨停板 events: 相关信息 = "limit_price,seal_shares,price,pct"
    try:
        df_seal = ak.stock_changes_em(symbol="封涨停板")
        if df_seal is not None and not df_seal.empty:
            for _, row in df_seal.iterrows():
                c = str(row.get("代码", "")).zfill(6)
                t_str = str(row.get("时间", "")).strip()
                info = str(row.get("相关信息", "")).strip()
                parts = info.split(",")
                if not c or not t_str or len(parts) < 2:
                    continue
                try:
                    price = float(parts[0])
                    shares = float(parts[1])
                except Exception:
                    continue
                amt = round(price * shares, 2)
                hands = int(round(shares / 100.0))
                _ensure(c)["seal_events"].append(
                    {
                        "time": t_str,
                        "price": round(price, 3),
                        "shares": int(round(shares)),
                        "hands": hands,
                        "amount": amt,
                    }
                )
    except Exception as exc:
        print(f"[warn] 拉取封涨停板盘口异动失败: {exc}")

    # 2. 打开涨停板 events: 相关信息 = "price,pct"
    try:
        df_open = ak.stock_changes_em(symbol="打开涨停板")
        if df_open is not None and not df_open.empty:
            for _, row in df_open.iterrows():
                c = str(row.get("代码", "")).zfill(6)
                t_str = str(row.get("时间", "")).strip()
                info = str(row.get("相关信息", "")).strip()
                parts = info.split(",")
                if not c or not t_str:
                    continue
                try:
                    price = float(parts[0]) if parts else 0.0
                    pct = round(float(parts[1]) * 100.0, 2) if len(parts) > 1 else 0.0
                except Exception:
                    price, pct = 0.0, 0.0
                _ensure(c)["open_events"].append(
                    {
                        "time": t_str,
                        "price": round(price, 3),
                        "pct": pct,
                    }
                )
    except Exception as exc:
        print(f"[warn] 拉取打开涨停板盘口异动失败: {exc}")

    for item in events.values():
        item["seal_events"].sort(key=lambda x: x["time"])
        item["open_events"].sort(key=lambda x: x["time"])

    if events:
        fetcher._write_json_cache(cache_path, events)
    return events


def _build_paired_timeline(
    seal_events: list[dict[str, Any]],
    open_events: list[dict[str, Any]],
    close_seal_amount: float | None = None,
) -> tuple[list[dict[str, Any]], int, str, int]:
    """Merge seal & open events chronologically and compute first-hold & total-hold trading seconds."""
    raw: list[dict[str, Any]] = []
    for s in seal_events:
        raw.append(
            {
                "type": "seal",
                "time": s["time"],
                "amount": float(s.get("amount") or 0.0),
                "hands": int(s.get("hands") or 0),
            }
        )
    for o in open_events:
        raw.append(
            {
                "type": "open",
                "time": o["time"],
                "amount": 0.0,
                "hands": 0,
                "pct": float(o.get("pct") or 0.0),
            }
        )
    # Sort chronologically; if exact same timestamp, seal comes before open
    raw.sort(key=lambda x: (x["time"], 0 if x["type"] == "seal" else 1))

    timeline: list[dict[str, Any]] = []
    cur_seal_time: str | None = None
    first_hold_sec = 0
    first_break_time = ""
    total_hold_sec = 0

    for ev in raw:
        if ev["type"] == "seal":
            cur_seal_time = ev["time"]
            timeline.append(
                {
                    "type": "seal",
                    "time": ev["time"],
                    "amount": ev["amount"],
                    "hands": ev["hands"],
                    "hold_sec": 0,
                    "label": f"{ev['time']} 封板 {_fmt_yi(ev['amount'])}({ev['hands']}手)",
                }
            )
        else:
            dur = trading_seconds_between(cur_seal_time, ev["time"]) if cur_seal_time else 0
            if not first_break_time:
                first_break_time = ev["time"]
                first_hold_sec = dur
            total_hold_sec += dur
            cur_seal_time = None
            dur_txt = format_duration_cn(dur) if dur > 0 else "瞬间"
            timeline.append(
                {
                    "type": "open",
                    "time": ev["time"],
                    "amount": 0.0,
                    "hands": 0,
                    "hold_sec": dur,
                    "label": f"{ev['time']} 炸板（封住{dur_txt}）",
                }
            )

    if close_seal_amount is not None and close_seal_amount > 0:
        timeline.append(
            {
                "type": "close",
                "time": "15:00:00",
                "amount": close_seal_amount,
                "hands": 0,
                "hold_sec": 0,
                "label": f"15:00 收盘封单 {_fmt_yi(close_seal_amount)}",
            }
        )

    return timeline, first_hold_sec, first_break_time, total_hold_sec


def apply_seal_order_analysis(
    zt_stocks: list[StockZTDetail],
    zb_stocks: list[ZhaBanStock],
    events_map: dict[str, dict[str, Any]],
) -> None:
    """Populate seal-order change detection on all ZT stocks and break-duration metrics on all ZB stocks."""
    if not events_map:
        return

    # 1. Enrich ZT stocks
    for st in zt_stocks:
        ev = events_map.get(st.code)
        if not ev:
            continue
        seals = ev.get("seal_events") or []
        opens = ev.get("open_events") or []
        if not seals:
            continue

        init_amt = float(seals[0].get("amount") or 0.0)
        init_hands = int(seals[0].get("hands") or 0)
        seal_amts = [float(x.get("amount") or 0.0) for x in seals]
        peak_amt = max(
            seal_amts + [float(st.seal_amount or 0.0), float(st.fuyao_max_seal_money or 0.0)]
        )
        close_amt = float(st.seal_amount or 0.0)

        chg_pct = round((close_amt - init_amt) / init_amt * 100.0, 1) if init_amt > 0 else None
        retain_pct = round(close_amt / peak_amt * 100.0, 1) if peak_amt > 0 else None

        timeline, first_hold_sec, first_break_time, _ = _build_paired_timeline(
            seals, opens, close_seal_amount=close_amt
        )

        # Classify seal trend
        if len(seals) >= 2 and float(seals[-1]["amount"]) > init_amt * 1.35 and close_amt >= init_amt * 1.15:
            trend_tag = "🔄回封加码"
        elif chg_pct is not None and chg_pct >= 30.0:
            trend_tag = "🔥持续加单"
        elif retain_pct is not None and retain_pct < 40.0 and peak_amt >= 3e7:
            trend_tag = "⚠️大幅撤单"
        elif chg_pct is not None and chg_pct <= -40.0 and init_amt >= 3e7:
            trend_tag = "⚠️大幅撤单"
        elif retain_pct is not None and retain_pct >= 75.0:
            trend_tag = "🔒稳固锁板"
        else:
            trend_tag = "⚖️温和回落"

        # Concise Chinese summary
        chain_vals = [_fmt_yi(a) for a in seal_amts[:3]]
        if len(seal_amts) > 3:
            chain_vals.append("…")
        chain_vals.append(f"收{_fmt_yi(close_amt)}")
        chain_str = " → ".join(chain_vals)

        hold_lbl = ""
        if first_break_time:
            hold_lbl = f"首封{format_duration_cn(first_hold_sec)}后于{first_break_time[:5]}开板"
        else:
            hold_lbl = "全程锁死未开板"

        chg_txt = f"{chg_pct:+.0f}%" if chg_pct is not None else ""
        note_bits = [f"封单演变: {chain_str}"]
        if chg_txt:
            note_bits.append(f"较初封{chg_txt}")
        if retain_pct is not None and peak_amt > close_amt * 1.25:
            note_bits.append(f"较峰({_fmt_yi(peak_amt)})留存{retain_pct:.0f}%")
        if first_break_time:
            note_bits.append(hold_lbl)

        st.initial_seal_amount = round(init_amt, 2)
        st.initial_seal_hands = init_hands
        st.peak_seal_amount = round(peak_amt, 2)
        st.seal_change_pct = chg_pct
        st.seal_retain_pct = retain_pct
        st.seal_trend_tag = trend_tag
        st.first_break_time = first_break_time
        st.first_hold_sec = first_hold_sec
        st.first_hold_label = hold_lbl
        st.seal_timeline = timeline
        st.seal_change_note = "；".join(note_bits)

    # 2. Enrich ZB (broken-board) stocks
    for zb in zb_stocks:
        ev = events_map.get(zb.code)
        if not ev:
            continue
        seals = ev.get("seal_events") or []
        opens = ev.get("open_events") or []
        if not seals:
            continue

        init_amt = float(seals[0].get("amount") or 0.0)
        init_hands = int(seals[0].get("hands") or 0)
        seal_amts = [float(x.get("amount") or 0.0) for x in seals]
        peak_amt = max(seal_amts)

        timeline, first_hold_sec, first_break_time, total_hold_sec = _build_paired_timeline(
            seals, opens, close_seal_amount=None
        )
        final_break_time = opens[-1]["time"] if opens else first_break_time

        # Classify seal decay / break pattern
        if first_hold_sec <= 60 and len(seals) == 1:
            decay_tag = "⚡秒炸砸穿(<1分)"
        elif final_break_time >= "14:30:00" and first_hold_sec >= 600:
            decay_tag = "⏰尾盘突袭炸板"
        elif len(seal_amts) >= 2 and seal_amts[-1] < init_amt * 0.45 and peak_amt <= init_amt * 1.15:
            decay_tag = "📉阶梯撤单递减"
        elif len(seal_amts) >= 2 and peak_amt > init_amt * 1.25 and seal_amts[-1] < peak_amt * 0.45:
            decay_tag = "🎢冲高断崖衰减"
        elif first_hold_sec <= 60:
            decay_tag = "⚡秒开反复漏单"
        else:
            decay_tag = "🌊板上消耗炸板"

        # Build concise seal trajectory string (e.g. "2.78亿 → 2.44亿 → 1.98亿 → 0")
        if len(seal_amts) <= 4:
            traj_parts = [_fmt_yi(a) for a in seal_amts] + ["0(炸)"]
        else:
            traj_parts = [
                _fmt_yi(seal_amts[0]),
                f"峰{_fmt_yi(peak_amt)}" if peak_amt > seal_amts[0] * 1.1 else _fmt_yi(seal_amts[1]),
                f"末{_fmt_yi(seal_amts[-1])}",
                "0(炸)",
            ]
        traj_str = " → ".join(traj_parts)

        first_lbl = f"{format_duration_cn(first_hold_sec)}即炸" if first_hold_sec <= 60 else format_duration_cn(first_hold_sec)
        total_lbl = format_duration_cn(total_hold_sec) if total_hold_sec > 0 else first_lbl

        zb.initial_seal_amount = round(init_amt, 2)
        zb.initial_seal_hands = init_hands
        zb.peak_seal_amount = round(peak_amt, 2)
        zb.seal_decay_tag = decay_tag
        zb.first_break_time = first_break_time
        zb.final_break_time = final_break_time
        zb.first_hold_sec = first_hold_sec
        zb.first_hold_label = first_lbl
        zb.total_hold_sec = total_hold_sec
        zb.total_hold_label = total_lbl
        zb.seal_trajectory = traj_str
        zb.seal_timeline = timeline
