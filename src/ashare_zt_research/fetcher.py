"""Data fetching layer with disk caching, gentle rate limiting, and multi-source fallbacks."""

from __future__ import annotations

import html
import io
import json
import os
import re
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import akshare as ak
import pandas as pd
import requests

from .ma_align import evaluate_ma_alignment, evaluate_market_ma_candidate
from .models import IntradayBar

CST = timezone(timedelta(hours=8))


def now_cst() -> datetime:
    """Return current Beijing time (UTC+8) regardless of host OS timezone."""
    return datetime.now(CST)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Referer": "https://quote.eastmoney.com/",
}


def code_to_market(code: str) -> str:
    """Return SH / SZ / BJ for a 6-digit A-share code."""
    c = str(code).zfill(6)
    if c.startswith(("6", "9")):
        if c.startswith("92"):
            return "BJ"
        return "SH"
    if c.startswith(("0", "3", "2")):
        return "SZ"
    return "BJ"


def code_to_board_type(code: str) -> str:
    """Return board type: 主板 / 创业板 / 科创板 / 北交所."""
    c = str(code).zfill(6)
    if c.startswith("688") or c.startswith("689"):
        return "科创板"
    if c.startswith("300") or c.startswith("301"):
        return "创业板"
    if c.startswith(("4", "8", "92")):
        return "北交所"
    return "主板"


def code_to_em_secid(code: str) -> str:
    """Eastmoney secid: 1.xxxxxx for SH, 0.xxxxxx for SZ/BJ."""
    c = str(code).zfill(6)
    market = code_to_market(c)
    prefix = "1" if market == "SH" else "0"
    return f"{prefix}.{c}"


def format_hhmmss(raw: Any) -> str:
    """Convert Eastmoney '092500' or '92500' into '09:25:00'."""
    s = re.sub(r"\D", "", str(raw or ""))
    if not s:
        return "--:--:--"
    s = s.zfill(6)
    return f"{s[0:2]}:{s[2:4]}:{s[4:6]}"


class AShareFetcher:
    """Fetches daily limit-up pools, concept tags, and intraday minute bars with local caching."""

    def __init__(
        self,
        cache_dir: Path | str = "cache",
        use_cache: bool = True,
        max_workers: int = 4,
        request_delay: float = 0.12,
        timeout: int = 12,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.use_cache = use_cache
        self.max_workers = max_workers
        self.request_delay = request_delay
        self.timeout = timeout
        self._session = requests.Session()
        self._session.headers.update(DEFAULT_HEADERS)

    def _day_cache_dir(self, date_yyyymmdd: str) -> Path:
        p = self.cache_dir / date_yyyymmdd
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _read_json_cache(self, path: Path) -> Any | None:
        if self.use_cache and path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                return None
        return None

    def _write_json_cache(self, path: Path, payload: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )

    def fetch_trade_calendar(self) -> list[str]:
        """Fetch sorted list of official A-share trading dates (YYYY-MM-DD), cached daily."""
        today_str = now_cst().strftime("%Y%m%d")
        cache_path = self.cache_dir / f"trade_calendar_{today_str}.json"
        cached = self._read_json_cache(cache_path)
        if cached is not None and isinstance(cached, list) and cached:
            return cached

        try:
            fn = getattr(ak, "calendar_trade_date_hist_sina", None) or getattr(ak, "tool_trade_date_hist_sina", None)
            if fn is not None:
                df = fn()
                if df is not None and not df.empty and "trade_date" in df.columns:
                    dates = sorted(str(d)[:10] for d in df["trade_date"].tolist())
                    self._write_json_cache(cache_path, dates)
                    return dates
        except Exception as exc:
            print(f"[warn] 拉取新浪交易日历失败，将使用工作日回退判定: {exc}")
        return []

    def fetch_em_latest_qdate(self) -> str:
        """Query Eastmoney ZT pool endpoint for its official latest trading date (YYYYMMDD)."""
        today_str = now_cst().strftime("%Y%m%d")
        try:
            r = self._session.get(
                "https://push2ex.eastmoney.com/getTopicZTPool",
                params={
                    "ut": "7eea3edcaed734bea9cbfc24409ed989",
                    "dpt": "wz.ztzt",
                    "Pageindex": "0",
                    "pagesize": "1",
                    "sort": "fbt:asc",
                    "date": today_str,
                },
                timeout=self.timeout,
            )
            r.raise_for_status()
            qdate = str((r.json().get("data") or {}).get("qdate") or "").strip()
            if len(qdate) == 8 and qdate.isdigit():
                return qdate
        except Exception:
            pass
        return ""

    def resolve_trade_date(self, date_str: str | None = None, require_closed: bool = True) -> str:
        """Resolve a valid closed A-share trading date (YYYYMMDD) aligned strictly to Beijing time (UTC+8).

        - If `date_str` is given: validates format and rejects non-trading days (weekends/holidays)
          so Eastmoney's silent fallback can never mislabel a previous trading day as a holiday.
        - If `date_str` is omitted: returns the latest *closed* trading day in Beijing time
          (today only if today is a trading day AND current CST time >= 15:30; otherwise previous trading day).
        """
        cal = self.fetch_trade_calendar()
        cal_set = set(cal)
        now = now_cst()
        today_dash = now.strftime("%Y-%m-%d")
        after_close = (now.hour > 15) or (now.hour == 15 and now.minute >= 30)

        if date_str:
            cleaned = re.sub(r"\D", "", date_str)
            if len(cleaned) != 8:
                raise ValueError(f"日期格式无效: {date_str}，请使用 YYYYMMDD 或 YYYY-MM-DD")
            dash = f"{cleaned[:4]}-{cleaned[4:6]}-{cleaned[6:8]}"
            if cal_set and dash not in cal_set:
                raise ValueError(f"{dash} 为非交易日（周末或法定节假日），已拒绝拉取以避免东财接口错位返回前一日数据。")
            if dash > today_dash or (require_closed and dash == today_dash and not after_close):
                raise ValueError(
                    f"{dash} 尚未收盘（当前北京时间 {now.strftime('%Y-%m-%d %H:%M')}），请待 15:30 收盘后再调研当日数据。"
                )
            return cleaned

        # Auto-resolve latest closed trading day in Beijing time
        if cal:
            candidates = [d for d in cal if (d <= today_dash if after_close else d < today_dash)]
            if candidates:
                resolved = candidates[-1].replace("-", "")
                # Double-check against Eastmoney's qdate if we think today just closed
                if resolved == now.strftime("%Y%m%d"):
                    qdate = self.fetch_em_latest_qdate()
                    if qdate and qdate < resolved:
                        resolved = qdate
                return resolved

        # Fallback if calendar failed: check Eastmoney qdate + weekday gate
        qdate = self.fetch_em_latest_qdate()
        if qdate:
            q_dash = f"{qdate[:4]}-{qdate[4:6]}-{qdate[6:8]}"
            if q_dash < today_dash or after_close:
                return qdate

        cur = now if after_close else (now - timedelta(days=1))
        for offset in range(12):
            dt = cur - timedelta(days=offset)
            if dt.weekday() >= 5:
                continue
            return dt.strftime("%Y%m%d")
        raise RuntimeError("未能自动定位最近一个已收盘的有效交易日，请通过 --date 显式指定日期。")

    def _fetch_pool_with_cache(
        self,
        date_yyyymmdd: str,
        cache_name: str,
        fn: Any,
        allow_empty: bool = False,
    ) -> pd.DataFrame:
        cache_path = self._day_cache_dir(date_yyyymmdd) / f"{cache_name}.json"
        cached = self._read_json_cache(cache_path)
        if cached is not None:
            return pd.DataFrame(cached)

        try:
            df = fn(date=date_yyyymmdd)
        except Exception as exc:
            if allow_empty:
                return pd.DataFrame()
            print(f"[warn] 拉取 {cache_name} ({date_yyyymmdd}) 失败: {exc}")
            return pd.DataFrame()

        if df is None or df.empty:
            return pd.DataFrame()

        records = df.to_dict(orient="records")
        self._write_json_cache(cache_path, records)
        return df

    def fetch_zt_pool(self, date_yyyymmdd: str, allow_empty: bool = False) -> pd.DataFrame:
        return self._fetch_pool_with_cache(
            date_yyyymmdd, "zt_pool", ak.stock_zt_pool_em, allow_empty=allow_empty
        )

    def fetch_zb_pool(self, date_yyyymmdd: str) -> pd.DataFrame:
        return self._fetch_pool_with_cache(
            date_yyyymmdd, "zb_pool", ak.stock_zt_pool_zbgc_em, allow_empty=True
        )

    def fetch_dt_pool(self, date_yyyymmdd: str) -> pd.DataFrame:
        return self._fetch_pool_with_cache(
            date_yyyymmdd, "dt_pool", ak.stock_zt_pool_dtgc_em, allow_empty=True
        )

    def fetch_prev_zt_pool(self, date_yyyymmdd: str) -> pd.DataFrame:
        return self._fetch_pool_with_cache(
            date_yyyymmdd, "prev_zt_pool", ak.stock_zt_pool_previous_em, allow_empty=True
        )

    def fetch_lhb_summary(self, date_yyyymmdd: str) -> pd.DataFrame:
        """Fetch Dragon-Tiger List (龙虎榜) daily summary table with retry & disk cache."""
        cache_path = self._day_cache_dir(date_yyyymmdd) / "lhb_summary.json"
        cached = self._read_json_cache(cache_path)
        if cached is not None:
            return pd.DataFrame(cached)

        for attempt in range(2):
            try:
                df = ak.stock_lhb_detail_em(start_date=date_yyyymmdd, end_date=date_yyyymmdd)
                if df is None or df.empty:
                    return pd.DataFrame()
                records = df.to_dict(orient="records")
                self._write_json_cache(cache_path, records)
                return df
            except Exception as exc:
                if attempt == 0:
                    time.sleep(0.8)
                else:
                    print(f"[warn] 拉取龙虎榜总表 ({date_yyyymmdd}) 失败: {exc}")
        return pd.DataFrame()

    def fetch_lhb_stock_seats(self, code: str, date_yyyymmdd: str) -> dict[str, Any]:
        """Fetch top-5 buy & sell trading seats for a single LHB stock."""
        c = str(code).zfill(6)
        cache_path = self._day_cache_dir(date_yyyymmdd) / "lhb_seats" / f"{c}.json"
        cached = self._read_json_cache(cache_path)
        if cached is not None:
            return cached

        buy_rows: list[dict[str, Any]] = []
        sell_rows: list[dict[str, Any]] = []
        for flag, target in (("买入", "buy"), ("卖出", "sell")):
            for attempt in range(2):
                try:
                    if self.request_delay > 0:
                        time.sleep(self.request_delay)
                    df = ak.stock_lhb_stock_detail_em(symbol=c, date=date_yyyymmdd, flag=flag)
                    if df is not None and not df.empty:
                        recs = df.to_dict(orient="records")
                        if target == "buy":
                            buy_rows = recs
                        else:
                            sell_rows = recs
                    break
                except Exception:
                    if attempt == 0:
                        time.sleep(0.6)

        result = {"code": c, "buy": buy_rows, "sell": sell_rows}
        if buy_rows or sell_rows:
            self._write_json_cache(cache_path, result)
        return result

    def fetch_batch_lhb_seats(self, codes: list[str], date_yyyymmdd: str) -> dict[str, dict[str, Any]]:
        """Concurrently fetch top-5 LHB seats for a list of stock codes."""
        seats_map: dict[str, dict[str, Any]] = {}
        uniq_codes = list(dict.fromkeys(str(c).zfill(6) for c in codes))
        if not uniq_codes:
            return seats_map

        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futures = {pool.submit(self.fetch_lhb_stock_seats, c, date_yyyymmdd): c for c in uniq_codes}
            for fut in as_completed(futures):
                c = futures[fut]
                try:
                    seats_map[c] = fut.result()
                except Exception:
                    seats_map[c] = {"code": c, "buy": [], "sell": []}
        return seats_map

    # ------------------------------------------------------------------
    # National Policy & CCTV Xinwen Lianbo Fetchers
    # ------------------------------------------------------------------
    def fetch_cctv_news(self, date_yyyymmdd: str) -> tuple[str, list[dict[str, Any]]]:
        """Fetch CCTV Xinwen Lianbo text for date_yyyymmdd (fallback to D-1 if before 19:00 broadcast)."""
        cache_path = self._day_cache_dir(date_yyyymmdd) / "cctv_news.json"
        cached = self._read_json_cache(cache_path)
        if cached is not None and isinstance(cached, dict):
            return str(cached.get("cctv_date", "")), list(cached.get("rows", []))

        base_dt = datetime.strptime(date_yyyymmdd, "%Y%m%d")
        for offset in (0, 1):
            cand_dt = base_dt - timedelta(days=offset)
            cand_str = cand_dt.strftime("%Y%m%d")
            cand_dash = cand_dt.strftime("%Y-%m-%d")
            try:
                fn = getattr(ak, "alternative_news_cctv", None) or getattr(ak, "news_cctv", None)
                if fn is None:
                    break
                df = fn(date=cand_str)
                if df is not None and not df.empty:
                    rows = df.to_dict(orient="records")
                    payload = {"cctv_date": cand_dash, "rows": rows}
                    self._write_json_cache(cache_path, payload)
                    return cand_dash, rows
            except Exception as exc:
                if offset == 1:
                    print(f"[warn] 拉取新闻联播 ({cand_str}) 失败: {exc}")
        return "", []

    def fetch_gov_policies(self, date_yyyymmdd: str, lookback_days: int = 14) -> list[dict[str, Any]]:
        """Fetch recent official policies directly from authoritative .gov.cn portals:
        State Council (gov.cn), Ministry Policy Library, NDRC (发改委), MOF (财政部),
        PBOC (央行), CSRC (证监会), SASAC (国资委), and NBS (国家统计局).
        """
        cache_path = self._day_cache_dir(date_yyyymmdd) / "gov_policies_v2.json"
        cached = self._read_json_cache(cache_path)
        if cached is not None and isinstance(cached, list):
            return cached

        end_dt = datetime.strptime(date_yyyymmdd, "%Y%m%d")
        # Include weekend policies if target date is recent (e.g., Friday run on weekend)
        today_dt = now_cst().replace(tzinfo=None)
        upper_dt = end_dt + timedelta(days=2) if (today_dt - end_dt).days <= 3 else end_dt
        start_str = (end_dt - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
        upper_str = upper_dt.strftime("%Y-%m-%d")

        gov_hdrs = {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/json,application/xhtml+xml,*/*;q=0.8",
        }

        results: list[dict[str, Any]] = []
        seen_urls: set[str] = set()

        def _append_item(title: str, summary: str, pub_date: str, url: str, source: str) -> None:
            t_clean = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", str(title or "")))).strip()
            s_clean = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", str(summary or "")))).strip()
            p_clean = str(pub_date or "").strip()[:10].replace("/", "-").replace(".", "-")
            if len(p_clean) == 8 and p_clean.isdigit():
                p_clean = f"{p_clean[:4]}-{p_clean[4:6]}-{p_clean[6:8]}"
            u_clean = str(url or "").strip()
            if not t_clean or len(t_clean) < 6:
                return
            if p_clean and not (start_str <= p_clean <= upper_str):
                return
            dedup_k = u_clean or f"{source}:{t_clean[:28]}"
            if dedup_k in seen_urls:
                return
            seen_urls.add(dedup_k)
            results.append(
                {
                    "title": t_clean,
                    "summary": s_clean,
                    "pub_date": p_clean or upper_str,
                    "url": u_clean,
                    "source": source,
                }
            )

        def _fetch_article_excerpt(art_url: str, max_chars: int = 900) -> str:
            if not art_url or not art_url.startswith("http"):
                return ""
            try:
                ra = self._session.get(art_url, headers=gov_hdrs, timeout=min(self.timeout, 6))
                if ra.status_code != 200:
                    return ""
                ra.encoding = ra.apparent_encoding or "utf-8"
                txt = re.sub(r"<!--.*?-->|<script.*?</script>|<style.*?</style>", " ", ra.text, flags=re.S | re.I)
                # Prefer paragraphs inside TRS_Editor / Custom_UnionStyle / id="zoom" / article body
                m_box = re.search(
                    r'(?:TRS_Editor|Custom_UnionStyle|pages_content|article-content|id=["\']?zoom["\']?)[^>]*>(.*?)</div>',
                    txt,
                    flags=re.S | re.I,
                )
                chunk = m_box.group(1) if m_box else txt
                clean = html.unescape(re.sub(r"<[^>]+>", " ", chunk))
                clean = re.sub(r"\s+", " ", clean).strip()
                if "网站地图" in clean and "当前位置" in clean:
                    clean = clean.split("当前位置", 1)[-1]
                return clean[:max_chars]
            except Exception:
                return ""

        # 1. State Council latest official policies & key economic/ministry headlines (www.gov.cn)
        yaowen_econ_kws = (
            "国务院", "李强", "经济", "财政", "金融", "投资", "消费", "以旧换新", "设备更新", "资金",
            "国债", "专项债", "央行", "证监会", "发改委", "工信部", "国资委", "商务部", "科技", "算力",
            "人工智能", "芯片", "集成电路", "新能源", "电网", "低空", "航天", "央企", "并购", "资本市场",
        )
        for json_url, src_lbl, is_yaowen in (
            ("https://www.gov.cn/zhengce/zuixin/ZUIXINZHENGCE.json", "中国政府网", False),
            ("https://www.gov.cn/yaowen/liebiao/YAOWENLIEBIAO.json", "中国政府网", True),
        ):
            try:
                r = self._session.get(json_url, headers=gov_hdrs, timeout=self.timeout)
                r.raise_for_status()
                items = r.json()
                if isinstance(items, list):
                    for it in items:
                        ttl = str(it.get("TITLE", ""))
                        if is_yaowen and not any(k in ttl for k in yaowen_econ_kws):
                            continue
                        pub = str(it.get("DOCRELPUBTIME", "")).strip()[:10]
                        _append_item(
                            ttl,
                            str(it.get("SUB_TITLE", "")),
                            pub,
                            str(it.get("URL", "")),
                            src_lbl,
                        )
            except Exception as exc:
                print(f"[warn] 拉取 {src_lbl} ({json_url.split('/')[-1]}) 失败: {exc}")

        # 2. State Council & Joint-Ministry Policy Libraries + State-Capital Funding Targeted Queries
        gov_queries: list[tuple[dict[str, str], str]] = [
            ({"t": "zhengcelibrary_gw", "p": "1", "n": "25", "sort": "pubtime", "sortType": "1"}, "中国政府网"),
            ({"t": "zhengcelibrary_bm", "p": "1", "n": "45", "sort": "pubtime", "sortType": "1"}, "部委政策库"),
            ({"t": "zhengcelibrary", "q": "资金", "p": "1", "n": "20", "sort": "pubtime", "sortType": "1"}, "部委政策库"),
            ({"t": "zhengcelibrary", "q": "补贴", "p": "1", "n": "15", "sort": "pubtime", "sortType": "1"}, "部委政策库"),
        ]
        for q_params, src_lbl in gov_queries:
            try:
                r2 = self._session.get(
                    "https://sousuo.www.gov.cn/search-gov/data",
                    params=q_params,
                    headers=gov_hdrs,
                    timeout=self.timeout,
                )
                if r2.status_code != 200:
                    continue
                svo = (r2.json().get("searchVO") or {})
                docs: list[dict[str, Any]] = list(svo.get("listVO") or [])
                for v in (svo.get("catMap") or {}).values():
                    if isinstance(v, dict) and isinstance(v.get("listVO"), list):
                        docs.extend(v["listVO"])
                for doc in docs:
                    pub = str(doc.get("pubtimeStr", "") or doc.get("pcode", "")).strip()[:10].replace(".", "-")
                    _append_item(
                        str(doc.get("title", "")),
                        str(doc.get("summary", "")),
                        pub,
                        str(doc.get("url", "")),
                        src_lbl,
                    )
            except Exception as exc:
                print(f"[warn] 拉取政府政策库 ({q_params.get('t')}/{q_params.get('q', '')}) 失败: {exc}")

        # 3. NDRC Official Portal (国家发改委官网: 政策通知 / 规章令 / 新闻发布)
        for ndrc_base in (
            "https://www.ndrc.gov.cn/xxgk/zcfb/tz/",
            "https://www.ndrc.gov.cn/xxgk/zcfb/fzggwl/",
            "https://www.ndrc.gov.cn/xwdt/xwfb/",
        ):
            try:
                rn = self._session.get(ndrc_base, headers=gov_hdrs, timeout=min(self.timeout, 8))
                if rn.status_code != 200:
                    continue
                rn.encoding = "utf-8"
                fetched_bodies = 0
                for href, ymd, raw_t in re.findall(
                    r'href=["\']([^"\']*t(\d{8})_\d+\.html)["\'][^>]*>(.*?)</a>',
                    rn.text,
                    flags=re.S,
                ):
                    pub_d = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
                    if not (start_str <= pub_d <= upper_str):
                        continue
                    full_u = urllib.parse.urljoin(ndrc_base, href)
                    t_txt = re.sub(r"<[^>]+>", "", raw_t).strip()
                    if not t_txt or "一图读懂" in t_txt:
                        continue
                    excerpt = ""
                    if fetched_bodies < 4:
                        excerpt = _fetch_article_excerpt(full_u)
                        fetched_bodies += 1
                    _append_item(t_txt, excerpt, pub_d, full_u, "国家发改委")
            except Exception as exc:
                print(f"[warn] 拉取国家发改委官网 ({ndrc_base.rstrip('/').split('/')[-1]}) 失败: {exc}")

        # 4. Ministry of Finance Official Portal (财政部官网: 政策发布 / 财政要闻 / 政策公报)
        for mof_base in (
            "https://www.mof.gov.cn/zhengwuxinxi/zhengcefabu/",
            "https://www.mof.gov.cn/zhengwuxinxi/caizhengxinwen/",
            "https://www.mof.gov.cn/gkml/",
        ):
            try:
                rm = self._session.get(mof_base, headers=gov_hdrs, timeout=min(self.timeout, 8))
                if rm.status_code != 200:
                    continue
                rm.encoding = "utf-8"
                fetched_bodies = 0
                for href, ymd, raw_t in re.findall(
                    r'href=["\']([^"\']*t(\d{8})_\d+\.htm[l]?)["\'][^>]*>([^<]{6,})</a>',
                    rm.text,
                ):
                    pub_d = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
                    if not (start_str <= pub_d <= upper_str):
                        continue
                    full_u = urllib.parse.urljoin(mof_base, href)
                    excerpt = ""
                    if fetched_bodies < 4:
                        excerpt = _fetch_article_excerpt(full_u)
                        fetched_bodies += 1
                    _append_item(raw_t, excerpt, pub_d, full_u, "财政部")
            except Exception as exc:
                print(f"[warn] 拉取财政部官网失败: {exc}")

        # 5. People's Bank of China Official Portal (中国人民银行官网: 新闻发布/货币政策例会)
        try:
            pbc_base = "http://www.pbc.gov.cn/goutongjiaoliu/113456/113469/index.html"
            rp = self._session.get(pbc_base, headers=gov_hdrs, timeout=min(self.timeout, 8))
            if rp.status_code == 200:
                rp.encoding = "utf-8"
                fetched_bodies = 0
                for href, raw_t, pub_d in re.findall(
                    r'<a[^>]+href=["\'](/goutongjiaoliu/[^"\']+\d+/index\.html)["\'][^>]*>(.*?)</a>.*?(\d{4}-\d{2}-\d{2})',
                    rp.text,
                    flags=re.S,
                ):
                    if not (start_str <= pub_d <= upper_str):
                        continue
                    full_u = urllib.parse.urljoin("http://www.pbc.gov.cn", href)
                    excerpt = ""
                    if fetched_bodies < 3:
                        excerpt = _fetch_article_excerpt(full_u)
                        fetched_bodies += 1
                    _append_item(raw_t, excerpt, pub_d, full_u, "中国人民银行")
        except Exception as exc:
            print(f"[warn] 拉取中国人民银行官网失败: {exc}")

        # 6. CSRC Official JSON API (中国证监会官网: 证监会要闻 + 证监会公告/令)
        for cid in ("a1a078ee0bc54721ab6b148884c784a8", "625a2f95cc104c1d8b646f98d9f87470"):
            try:
                rc = self._session.get(
                    f"http://www.csrc.gov.cn/searchList/{cid}",
                    params={"_isAgg": "true", "_isJson": "true", "_pageSize": "15", "_template": "index", "page": "1"},
                    headers=gov_hdrs,
                    timeout=min(self.timeout, 8),
                )
                if rc.status_code != 200:
                    continue
                for row in ((rc.json().get("data") or {}).get("results") or []):
                    pub_d = str(row.get("publishedTimeStr") or "")[:10]
                    raw_u = str(row.get("url") or "").strip()
                    full_u = urllib.parse.urljoin("http://www.csrc.gov.cn", raw_u) if raw_u else ""
                    content_txt = str(row.get("content") or row.get("subTitle") or "")
                    _append_item(str(row.get("title") or ""), content_txt, pub_d, full_u, "中国证监会")
            except Exception as exc:
                print(f"[warn] 拉取中国证监会官网失败: {exc}")

        # 7. SASAC Official Portal (国务院国资委官网: 国资要闻 + 政策发布)
        for sasac_base in (
            "http://www.sasac.gov.cn/n2588025/n2588119/index.html",
            "http://www.sasac.gov.cn/n2588035/n2588320/n2588335/index.html",
        ):
            try:
                rs = self._session.get(sasac_base, headers=gov_hdrs, timeout=min(self.timeout, 8))
                if rs.status_code != 200:
                    continue
                rs.encoding = "utf-8"
                for href, raw_t, pub_d in re.findall(
                    r'<a[^>]+href=["\']([^"\']+/c\d+/content\.html)["\'][^>]*>([^<]{6,})</a>.*?(\d{4}-\d{2}-\d{2})',
                    rs.text,
                    flags=re.S,
                ):
                    if not (start_str <= pub_d <= upper_str):
                        continue
                    full_u = urllib.parse.urljoin(sasac_base, href)
                    _append_item(raw_t, "", pub_d, full_u, "国务院国资委")
            except Exception as exc:
                print(f"[warn] 拉取国务院国资委官网失败: {exc}")

        # 8. National Bureau of Statistics Official Portal (国家统计局官网: 权威数据最新发布)
        try:
            st_base = "https://www.stats.gov.cn/sj/zxfb/"
            rst = self._session.get(st_base, headers=gov_hdrs, timeout=min(self.timeout, 8))
            if rst.status_code == 200:
                rst.encoding = "utf-8"
                for href, ymd, raw_t in re.findall(
                    r'href=["\']([^"\']*t(\d{8})_\d+\.html)["\'][^>]*>([^<]{6,})</a>',
                    rst.text,
                ):
                    if "..." in raw_t:
                        continue
                    pub_d = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
                    if not (start_str <= pub_d <= upper_str):
                        continue
                    full_u = urllib.parse.urljoin(st_base, href)
                    _append_item(raw_t, "", pub_d, full_u, "国家统计局")
        except Exception as exc:
            print(f"[warn] 拉取国家统计局官网失败: {exc}")

        if results:
            self._write_json_cache(cache_path, results)
        return results

    def fetch_policy_flash_news(self, date_yyyymmdd: str) -> list[dict[str, Any]]:
        """Fetch CLS key telegraphs & Eastmoney macro/policy flashes near date_yyyymmdd."""
        cache_path = self._day_cache_dir(date_yyyymmdd) / "flash_news.json"
        cached = self._read_json_cache(cache_path)
        if cached is not None and isinstance(cached, list):
            return cached

        end_dt = datetime.strptime(date_yyyymmdd, "%Y%m%d")
        today_dt = now_cst().replace(tzinfo=None)
        upper_dt = end_dt + timedelta(days=2) if (today_dt - end_dt).days <= 3 else end_dt
        start_str = (end_dt - timedelta(days=1)).strftime("%Y-%m-%d")
        upper_str = upper_dt.strftime("%Y-%m-%d")

        results: list[dict[str, Any]] = []

        # 1. CLS key telegraphs
        try:
            cls_fn = getattr(ak, "stock_news_global_cls", None) or getattr(ak, "stock_info_global_cls", None)
            if cls_fn is not None:
                df_cls = cls_fn(symbol="重点")
                if df_cls is not None and not df_cls.empty:
                    for _, row in df_cls.iterrows():
                        d_str = str(row.get("发布日期", "")).strip()[:10]
                        t_str = str(row.get("发布时间", "")).strip()[:5]
                        if d_str and not (start_str <= d_str <= upper_str):
                            continue
                        results.append(
                            {
                                "title": str(row.get("标题", "")).strip(),
                                "content": str(row.get("内容", "")).strip(),
                                "pub_date": f"{d_str} {t_str}".strip(),
                                "url": "",
                                "source": "财联社电报",
                            }
                        )
        except Exception as exc:
            print(f"[warn] 拉取财联社重点电报失败: {exc}")

        # 2. Eastmoney global finance news
        try:
            em_fn = getattr(ak, "stock_news_global_em", None) or getattr(ak, "stock_info_global_em", None)
            if em_fn is not None:
                df_em = em_fn()
                if df_em is not None and not df_em.empty:
                    for _, row in df_em.iterrows():
                        dt_raw = str(row.get("发布时间", "")).strip()
                        d_str = dt_raw[:10]
                        if d_str and not (start_str <= d_str <= upper_str):
                            continue
                        results.append(
                            {
                                "title": str(row.get("标题", "")).strip(),
                                "content": str(row.get("摘要", "")).strip(),
                                "pub_date": dt_raw[:16],
                                "url": str(row.get("链接", "")).strip(),
                                "source": "东财要闻",
                            }
                        )
        except Exception as exc:
            print(f"[warn] 拉取东财全球要闻失败: {exc}")

        # 3. Tonghuashun 7x24 global news flashes (zero-key)
        try:
            ths_news_fn = getattr(ak, "stock_news_global_ths", None)
            if ths_news_fn is not None:
                df_ths = ths_news_fn()
                if df_ths is not None and not df_ths.empty:
                    for _, row in df_ths.iterrows():
                        dt_raw = str(row.get("发布时间", "")).strip()
                        d_str = dt_raw[:10]
                        if d_str and not (start_str <= d_str <= upper_str):
                            continue
                        results.append(
                            {
                                "title": str(row.get("标题", "")).strip(),
                                "content": str(row.get("内容", "")).strip(),
                                "pub_date": dt_raw[:16],
                                "url": str(row.get("链接", "")).strip(),
                                "source": "同花顺快讯",
                            }
                        )
        except Exception as exc:
            print(f"[warn] 拉取同花顺全球快讯失败: {exc}")

        # 4. State-owned big banks, insurers & central SOE major fund/equity investment announcements
        #    (e.g. ICBC/ABC 10B/5B RMB commitments to 100B national cybersecurity/AI funds)
        try:
            state_giants = (
                "601398,601288,601988,601939,601328,601658,"
                "601628,601318,601601,601336,601319,"
                "600941,601728,600050,601857,600028,601088,601985,"
                "601668,601390,601186,601766,600760,601600,600900,600030"
            )
            ann_begin = (end_dt - timedelta(days=8)).strftime("%Y-%m-%d")
            ann_end = upper_str
            ann_list: list[dict[str, Any]] = []
            for p_idx in range(1, 5):
                r_ann = self._session.get(
                    "https://np-anotice-stock.eastmoney.com/api/security/ann",
                    params={
                        "page_size": 50,
                        "page_index": p_idx,
                        "ann_type": "A",
                        "begin_time": ann_begin,
                        "end_time": ann_end,
                        "stock_list": state_giants,
                    },
                    timeout=self.timeout,
                )
                r_ann.raise_for_status()
                batch_items = (r_ann.json().get("data") or {}).get("list") or []
                ann_list.extend(batch_items)
                if len(batch_items) < 50:
                    break
                time.sleep(0.15)
            invest_kws = ("对外投资", "投资基金", "产业基金", "引导基金", "合伙企业", "认缴", "出资", "共同设立", "参与设立", "发起设立", "增资")
            skip_kws = ("募集资金专户", "债券", "理财", "定期存款", "分红", "赎回", "核准", "验资", "发行情况", "法律意见书", "合规性")
            matched_anns = [
                it
                for it in ann_list
                if any(k in str(it.get("title") or "") for k in invest_kws)
                and not any(bad in str(it.get("title") or "") for bad in skip_kws)
            ]
            for it in matched_anns[:8]:
                art_code = str(it.get("art_code") or "").strip()
                raw_title = str(it.get("title") or "").strip()
                disp_time = str(it.get("display_time") or "").strip()
                pub_d = disp_time[:16] if len(disp_time) >= 10 else str(it.get("notice_date") or "")[:10]
                c_obj = (it.get("codes") or [{}])[0]
                scode = str(c_obj.get("stock_code") or "").zfill(6)
                sname = str(c_obj.get("short_name") or "").strip()
                full_body = ""
                if art_code:
                    # Primary: static CDN official PDF (fast, reliable, complete multi-page text)
                    try:
                        from pypdf import PdfReader

                        time.sleep(0.15)
                        r_pdf = self._session.get(
                            f"https://pdf.dfcfw.com/pdf/H2_{art_code}_1.pdf",
                            timeout=max(self.timeout, 15),
                        )
                        if r_pdf.status_code == 200 and r_pdf.content.startswith(b"%PDF"):
                            reader = PdfReader(io.BytesIO(r_pdf.content))
                            raw_txt = "\n".join((p.extract_text() or "") for p in reader.pages[:4])
                            full_body = re.sub(r"\s+", " ", raw_txt).strip()
                    except Exception:
                        full_body = ""
                    # Fallback: Eastmoney announcement text API
                    if not full_body:
                        body_parts: list[str] = []
                        for pg in (1, 2):
                            try:
                                time.sleep(0.25)
                                rd = self._session.get(
                                    "https://np-cnotice-stock.eastmoney.com/api/content/ann",
                                    params={"art_code": art_code, "client_source": "web", "page_index": pg},
                                    headers={"Referer": "https://data.eastmoney.com/"},
                                    timeout=self.timeout,
                                )
                                if rd.status_code != 200:
                                    break
                                d_data = rd.json().get("data") or {}
                                txt = re.sub(r"\s+", " ", str(d_data.get("notice_content") or "")).strip()
                                if txt:
                                    body_parts.append(txt)
                                if int(d_data.get("page_size") or 1) <= pg:
                                    break
                            except Exception:
                                break
                        full_body = " ".join(body_parts)

                # Normalize PDF line-wrap spaces inside Chinese prose & numbers
                if full_body:
                    full_body = re.sub(r"[\uf000-\uf8ff]+", "·", full_body)
                    full_body = re.sub(r"(?<=[\u4e00-\u9fff（《“、，。；：])\s+(?=[\u4e00-\u9fff）》”、，。；：])", "", full_body)
                    full_body = re.sub(r"(\d)\s+(万亿|亿|万元|元|家|票)", r"\1\2", full_body)
                    full_body = re.sub(r"(\d),(\d{3})", r"\1\2", full_body)
                    full_body = re.sub(r"证券代码[:：]\s*\d{6}\s*证券简称[:：]\S+\s*公告编号[:：]\S+\s*\d*", " ", full_body)
                    full_body = re.sub(r"\s+", " ", full_body).strip()

                # Strip standard legal boilerplate so summary starts right at "重要内容提示" / core investment terms
                clean_body = full_body
                for marker in ("重要内容提示：", "重要内容提示:", "一、本次投资概述", "一、对外投资概述", "一、投资概述"):
                    idx = clean_body.find(marker)
                    if idx >= 0:
                        clean_body = clean_body[idx:]
                        break
                # Only keep announcements that actually mention 亿元-scale fund/equity investments
                if not full_body or ("基金" not in full_body and "亿元" not in full_body and "投资" not in raw_title):
                    continue
                if "亿元" not in full_body and "万亿" not in full_body:
                    continue
                # Build descriptive title if original title is generic ("关于对外投资的公告")
                disp_title = raw_title
                if "对外投资" in raw_title and sname:
                    m_fund = re.search(r"(?:向|设立|参设|投资|认缴)([^，。；（）]{3,24}(?:基金|合伙企业|有限公司))", clean_body)
                    m_amt = re.search(r"出资\s*(\d+(?:\.\d+)?(?:万亿|亿)元)", clean_body)
                    m_scale = re.search(r"(?:总规模|规模达?)\s*(\d+(?:\.\d+)?(?:万亿|亿)元)", clean_body)
                    if m_fund or m_amt:
                        fund_part = m_fund.group(1) if m_fund else "产业基金"
                        amt_part = f"出资{m_amt.group(1)}" if m_amt else "大额出资"
                        scale_part = f"（基金总规模{m_scale.group(1)}）" if m_scale else f"（{raw_title.split(':')[-1]}）"
                        disp_title = f"{sname}公告：拟向{fund_part}{amt_part}{scale_part}"
                ann_url = f"https://data.eastmoney.com/notices/detail/{scode}/{art_code}.html" if (scode and art_code) else ""
                results.append(
                    {
                        "title": disp_title,
                        "content": clean_body[:1200],
                        "pub_date": pub_d or upper_str,
                        "url": ann_url,
                        "source": "国家队/大行公告",
                    }
                )
        except Exception as exc:
            print(f"[warn] 拉取国有大行/央企大额基金出资公告失败: {exc}")

        if results:
            self._write_json_cache(cache_path, results)
        return results

    def fetch_ths_sector_snapshot(self, date_yyyymmdd: str) -> dict[str, Any]:
        """Fetch zero-key Tonghuashun concept/industry fund flows & concept driver summary.

        Guarded by date alignment: live `即时` snapshots are only pulled when `date_yyyymmdd`
        matches the latest closed trading day, preventing future data leakage on old backfills.
        """
        cache_path = self._day_cache_dir(date_yyyymmdd) / "ths_sector_snapshot.json"
        cached = self._read_json_cache(cache_path)
        if cached is not None and isinstance(cached, dict) and cached.get("concepts"):
            return cached

        # Date-safety guard: only pull live THS snapshot for the latest closed trading day
        try:
            latest_closed = self.resolve_trade_date(None, require_closed=True)
            if date_yyyymmdd != latest_closed:
                return {"concepts": [], "industries": [], "drivers": [], "skipped_historical": True}
        except Exception:
            pass

        def _parse_num(v: Any) -> float:
            s = str(v or "").strip().replace("%", "").replace(",", "")
            if not s or s in ("--", "-", "nan", "None"):
                return 0.0
            try:
                return float(s)
            except Exception:
                return 0.0

        concepts: list[dict[str, Any]] = []
        industries: list[dict[str, Any]] = []
        drivers: list[dict[str, Any]] = []

        try:
            df_c = ak.stock_fund_flow_concept_ths(symbol="即时")
            if df_c is not None and not df_c.empty:
                for _, row in df_c.iterrows():
                    concepts.append(
                        {
                            "name": str(row.get("行业", "")).strip(),
                            "pct_chg": _parse_num(row.get("行业-涨跌幅")),
                            "inflow_yi": _parse_num(row.get("流入资金")),
                            "outflow_yi": _parse_num(row.get("流出资金")),
                            "net_yi": _parse_num(row.get("净额")),
                            "company_count": int(_parse_num(row.get("公司家数"))),
                            "leader": str(row.get("领涨股", "")).strip(),
                            "leader_pct": _parse_num(row.get("领涨股-涨跌幅")),
                        }
                    )
        except Exception as exc:
            print(f"[warn] 拉取同花顺概念资金流失败: {exc}")

        try:
            df_i = ak.stock_fund_flow_industry_ths(symbol="即时")
            if df_i is not None and not df_i.empty:
                for _, row in df_i.iterrows():
                    industries.append(
                        {
                            "name": str(row.get("行业", "")).strip(),
                            "pct_chg": _parse_num(row.get("行业-涨跌幅")),
                            "inflow_yi": _parse_num(row.get("流入资金")),
                            "outflow_yi": _parse_num(row.get("流出资金")),
                            "net_yi": _parse_num(row.get("净额")),
                            "company_count": int(_parse_num(row.get("公司家数"))),
                            "leader": str(row.get("领涨股", "")).strip(),
                            "leader_pct": _parse_num(row.get("领涨股-涨跌幅")),
                        }
                    )
        except Exception as exc:
            print(f"[warn] 拉取同花顺行业资金流失败: {exc}")

        try:
            df_d = ak.stock_board_concept_summary_ths()
            if df_d is not None and not df_d.empty:
                for _, row in df_d.iterrows():
                    drivers.append(
                        {
                            "date": str(row.get("日期", "")).strip(),
                            "name": str(row.get("概念名称", "")).strip(),
                            "event": str(row.get("驱动事件", "")).strip(),
                        }
                    )
        except Exception as exc:
            print(f"[warn] 拉取同花顺概念驱动事件失败: {exc}")

        res = {"concepts": concepts, "industries": industries, "drivers": drivers}
        if concepts or industries:
            self._write_json_cache(cache_path, res)
        return res

    def fetch_fuyao_enrichment(self, date_yyyymmdd: str) -> dict[str, Any]:
        """Fetch official Tonghuashun Fuyao API enrichment (limit-up reason, hot list, abnormal monitor).

        Requires FUYAO_API_KEY (or THS_API_KEY) in environment. Uses at most 3-4 lightweight GET
        requests per day with polite pacing and disk caching to stay well inside free quotas.
        """
        api_key = (os.environ.get("FUYAO_API_KEY") or os.environ.get("THS_API_KEY") or "").strip()
        if not api_key:
            return {
                "enabled": False,
                "status": "no_key",
                "limit_up_map": {},
                "hot_map": {},
                "monitor_map": {},
                "errors": [],
            }

        cache_path = self._day_cache_dir(date_yyyymmdd) / "fuyao_enrichment.json"
        cached = self._read_json_cache(cache_path)
        if cached is not None and isinstance(cached, dict) and cached.get("status") == "ok":
            return cached

        base = "https://fuyao.aicubes.cn"
        headers = {
            "X-api-key": api_key,
            "Accept": "application/json",
            "User-Agent": DEFAULT_HEADERS["User-Agent"],
        }
        errors: list[str] = []

        def _fuyao_get(path: str, params: dict[str, Any]) -> dict[str, Any] | None:
            for attempt in range(2):
                try:
                    time.sleep(0.35)
                    r = self._session.get(f"{base}{path}", params=params, headers=headers, timeout=self.timeout)
                    body = r.json() if r.content else {}
                    code = body.get("code")
                    if r.status_code == 200 and code == 0:
                        return body.get("data") or {}
                    msg = str(body.get("message") or r.reason or "")
                    if code == 4001 and "rate_limited" in msg and attempt == 0:
                        time.sleep(1.5)
                        continue
                    errors.append(f"{path}: HTTP {r.status_code} code={code} ({msg[:60]})")
                    return None
                except Exception as exc:
                    if attempt == 0:
                        time.sleep(0.8)
                        continue
                    errors.append(f"{path}: {type(exc).__name__}: {str(exc)[:60]}")
                    return None
            return None

        # Compute Asia/Shanghai 00:00:00 Unix ms for date_yyyymmdd
        dt_cst = datetime.strptime(date_yyyymmdd, "%Y%m%d").replace(tzinfo=CST)
        date_ms = int(dt_cst.timestamp() * 1000)

        # 1. Official Limit-Up Pool (with limit_up_reason & max_seal_money)
        limit_up_map: dict[str, dict[str, Any]] = {}
        page = 1
        total_pages = 1
        while page <= total_pages and page <= 3:
            data = _fuyao_get(
                "/api/a-share/special-data/limit-up-pool",
                {
                    "date_ms": date_ms,
                    "page": page,
                    "size": 200,
                    "sort_field": "limit_up_time",
                    "sort_dir": "asc",
                },
            )
            if not data:
                break
            pag = data.get("pagination") or {}
            total_pages = int(pag.get("pages") or 1)
            for it in data.get("item") or []:
                tk = str(it.get("ticker") or "").zfill(6)
                if not tk or tk == "000000":
                    ths_c = str(it.get("thscode") or "")
                    tk = ths_c.split(".")[0].zfill(6) if "." in ths_c else ""
                if not tk:
                    continue
                limit_up_map[tk] = {
                    "reason": str(it.get("limit_up_reason") or "").strip(),
                    "max_seal_money": float(it.get("max_seal_money") or 0.0),
                    "seal_money": float(it.get("seal_money") or 0.0),
                    "continue_day_text": str(it.get("continue_day_text") or "").strip(),
                }
            page += 1

        # 2 & 3. Real-time Hot Stock List & Current Abnormal Monitor List (latest closed day only)
        is_latest_closed = False
        try:
            is_latest_closed = (date_yyyymmdd == self.resolve_trade_date(None, require_closed=True))
        except Exception:
            is_latest_closed = True

        hot_map: dict[str, dict[str, Any]] = {}
        monitor_map: dict[str, dict[str, Any]] = {}

        if is_latest_closed:
            hot_data = _fuyao_get(
                "/api/a-share/special-data/hot-stock-list",
                {"period": "day", "limit": 100},
            )
            if hot_data:
                for it in hot_data.get("item") or []:
                    tk = str(it.get("ticker") or "").zfill(6)
                    if not tk or tk == "000000":
                        ths_c = str(it.get("thscode") or "")
                        tk = ths_c.split(".")[0].zfill(6) if "." in ths_c else ""
                    if not tk:
                        continue
                    rc = it.get("rank_change")
                    hot_map[tk] = {
                        "rank": int(it.get("rank") or 0),
                        "heat": str(it.get("heat") or ""),
                        "rank_change": int(rc) if rc is not None else None,
                        "rank_trend": str(it.get("rank_trend") or ""),
                    }

            mon_data = _fuyao_get(
                "/api/a-share/special-data/abnormal-monitor-list",
                {"state": "current", "page": 1, "size": 30},
            )
            if mon_data:
                for it in mon_data.get("item") or []:
                    ths_c = str(it.get("thscode") or "")
                    tk = ths_c.split(".")[0].zfill(6) if "." in ths_c else ""
                    if not tk:
                        continue
                    s_ms = it.get("start_date_ms")
                    e_ms = it.get("end_date_ms")
                    s_str = datetime.fromtimestamp(s_ms / 1000, CST).strftime("%Y-%m-%d") if s_ms else ""
                    e_str = datetime.fromtimestamp(e_ms / 1000, CST).strftime("%Y-%m-%d") if e_ms else ""
                    monitor_map[tk] = {
                        "label": str(it.get("monitor_label") or "重点监控").strip(),
                        "start_date": s_str,
                        "end_date": e_str,
                        "period": f"{s_str} ~ {e_str}" if (s_str or e_str) else "",
                    }

        ok_any = bool(limit_up_map or hot_map or monitor_map or not errors)
        res = {
            "enabled": True,
            "status": "ok" if ok_any else "error",
            "limit_up_map": limit_up_map,
            "hot_map": hot_map,
            "monitor_map": monitor_map,
            "errors": errors,
        }
        if ok_any:
            self._write_json_cache(cache_path, res)
        return res

    # ------------------------------------------------------------------
    # Individual Stock Capital Flow (Sina MoneyFlow: 特大单/大单/中单/小单 + 5日累计)
    # ------------------------------------------------------------------
    def fetch_stock_fund_flow(self, code: str, date_yyyymmdd: str) -> dict[str, Any]:
        """Fetch historical daily capital flow (特大单/大单/中单/小单) from Sina Finance."""
        c = str(code).zfill(6)
        date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
        cache_path = self._day_cache_dir(date_yyyymmdd) / "fund_flow" / f"{c}.json"
        cached = self._read_json_cache(cache_path)
        if cached is not None and isinstance(cached, dict):
            return cached

        market = code_to_market(c).lower()
        sym = f"{market}{c}"
        url = "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_qsfx_lscjfb"
        headers = {
            "User-Agent": DEFAULT_HEADERS["User-Agent"],
            "Referer": "https://finance.sina.com.cn/",
        }
        empty = {
            "code": c,
            "source": "none",
            "day": None,
            "main_net_5d": 0.0,
            "super_net_5d": 0.0,
            "pos_days_5d": 0,
        }

        for attempt in range(2):
            try:
                if self.request_delay > 0:
                    time.sleep(min(self.request_delay, 0.1))
                r = self._session.get(
                    url,
                    params={"page": "1", "num": "12", "sort": "opendate", "asc": "0", "daima": sym},
                    headers=headers,
                    timeout=self.timeout,
                )
                r.raise_for_status()
                data = r.json()
                if not isinstance(data, list) or not data:
                    return empty

                rows: list[dict[str, Any]] = []
                for it in data:
                    d = str(it.get("opendate", ""))[:10]
                    if not d or d > date_dash:
                        continue
                    r0 = float(it.get("r0") or 0.0)
                    r1 = float(it.get("r1") or 0.0)
                    r2 = float(it.get("r2") or 0.0)
                    r3 = float(it.get("r3") or 0.0)
                    tot = r0 + r1 + r2 + r3
                    r0_net = float(it.get("r0_net") or 0.0)
                    r1_net = float(it.get("r1_net") or 0.0)
                    r2_net = float(it.get("r2_net") or 0.0)
                    r3_net = float(it.get("r3_net") or 0.0)
                    main_net = r0_net + r1_net
                    rows.append(
                        {
                            "date": d,
                            "main_net": round(main_net, 2),
                            "super_net": round(r0_net, 2),
                            "large_net": round(r1_net, 2),
                            "mid_net": round(r2_net, 2),
                            "small_net": round(r3_net, 2),
                            "main_pct": round(main_net / tot * 100.0, 2) if tot > 0 else 0.0,
                            "super_pct": round(r0_net / tot * 100.0, 2) if tot > 0 else 0.0,
                            "large_pct": round(r1_net / tot * 100.0, 2) if tot > 0 else 0.0,
                            "mid_pct": round(r2_net / tot * 100.0, 2) if tot > 0 else 0.0,
                            "small_pct": round(r3_net / tot * 100.0, 2) if tot > 0 else 0.0,
                        }
                    )

                day_row = next((x for x in rows if x["date"] == date_dash), None)
                recent5 = rows[:5]
                res = {
                    "code": c,
                    "source": "sina" if day_row else "none",
                    "day": day_row,
                    "main_net_5d": round(sum(x["main_net"] for x in recent5), 2),
                    "super_net_5d": round(sum(x["super_net"] for x in recent5), 2),
                    "large_net_5d": round(sum(x["large_net"] for x in recent5), 2),
                    "mid_net_5d": round(sum(x["mid_net"] for x in recent5), 2),
                    "small_net_5d": round(sum(x["small_net"] for x in recent5), 2),
                    "pos_days_5d": sum(1 for x in recent5 if x["main_net"] > 0),
                }
                if day_row is not None:
                    self._write_json_cache(cache_path, res)
                return res
            except Exception:
                if attempt == 0:
                    time.sleep(0.5)
        return empty

    def fetch_batch_fund_flow(self, codes: list[str], date_yyyymmdd: str) -> dict[str, dict[str, Any]]:
        """Concurrently fetch Sina daily capital flow for a list of stock codes."""
        flow_map: dict[str, dict[str, Any]] = {}
        uniq_codes = list(dict.fromkeys(str(c).zfill(6) for c in codes))
        if not uniq_codes:
            return flow_map

        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futures = {pool.submit(self.fetch_stock_fund_flow, c, date_yyyymmdd): c for c in uniq_codes}
            for fut in as_completed(futures):
                c = futures[fut]
                try:
                    flow_map[c] = fut.result()
                except Exception:
                    flow_map[c] = {"code": c, "source": "none", "day": None, "main_net_5d": 0.0, "super_net_5d": 0.0, "pos_days_5d": 0}
        return flow_map

    # ------------------------------------------------------------------
    # Shareholder Structure, Chip Concentration & Restricted Share Unlock (F10)
    # ------------------------------------------------------------------
    def fetch_stock_shareholders(self, code: str, date_yyyymmdd: str) -> dict[str, Any]:
        """Fetch top-10 circulating holders, org holdings, holder count, controller & upcoming unlocks."""
        c = str(code).zfill(6)
        cache_path = self._day_cache_dir(date_yyyymmdd) / "shareholders" / f"{c}.json"
        cached = self._read_json_cache(cache_path)
        if cached is not None and isinstance(cached, dict):
            return cached

        market = code_to_market(c)
        em_code = f"{market}{c}"
        url = "https://emweb.securities.eastmoney.com/PC_HSF10/ShareholderResearch/PageAjax"
        empty: dict[str, Any] = {
            "code": c,
            "holder_report_date": "",
            "actual_controller": "",
            "top_holders": [],
            "top10_free_ratio_pct": 0.0,
            "major5_free_ratio_pct": 0.0,
            "inst_total_ratio_pct": 0.0,
            "pro_inst_ratio_pct": 0.0,
            "holder_num": 0,
            "holder_num_chg_pct": 0.0,
            "holder_num_date": "",
            "hold_focus": "",
            "unlocks": [],
        }

        for attempt in range(2):
            try:
                if self.request_delay > 0:
                    time.sleep(min(self.request_delay, 0.1))
                r = self._session.get(url, params={"code": em_code}, timeout=self.timeout)
                r.raise_for_status()
                data = r.json()
                if not isinstance(data, dict):
                    return empty

                # 1. Top 10 circulating shareholders (sdltgd)
                sdltgd = data.get("sdltgd") or []
                report_date = ""
                top_holders: list[dict[str, Any]] = []
                top10_sum = 0.0
                major5_sum = 0.0
                for item in sdltgd[:10]:
                    if not report_date and item.get("END_DATE"):
                        report_date = str(item["END_DATE"])[:10]
                    ratio = float(item.get("FREE_HOLDNUM_RATIO") or 0.0)
                    top10_sum += ratio
                    if ratio >= 5.0:
                        major5_sum += ratio
                    raw_chg = str(item.get("HOLD_NUM_CHANGE") or "").strip()
                    chg_ratio = item.get("CHANGE_RATIO")
                    if raw_chg in ("不变", "新进"):
                        chg_label = raw_chg
                    elif chg_ratio is not None:
                        cr = float(chg_ratio)
                        chg_label = f"{'增持' if cr > 0 else '减持'}{abs(cr):.1f}%"
                    elif raw_chg and raw_chg.lstrip("-").isdigit():
                        num = int(raw_chg)
                        chg_label = f"{'增持' if num > 0 else '减持'}{abs(num) / 1e4:.1f}万股"
                    else:
                        chg_label = raw_chg or "-"
                    top_holders.append(
                        {
                            "rank": int(item.get("HOLDER_RANK") or len(top_holders) + 1),
                            "name": str(item.get("HOLDER_NAME") or "").strip(),
                            "holder_type": str(item.get("HOLDER_TYPE") or "").strip(),
                            "hold_ratio_pct": round(ratio, 2),
                            "change_label": chg_label,
                        }
                    )

                # 2. Institutional holding summary (jgcc)
                jgcc = data.get("jgcc") or []
                inst_total = 0.0
                pro_inst = 0.0
                for item in jgcc:
                    org_t = str(item.get("ORG_TYPE") or "").strip()
                    ratio = float(item.get("TOTAL_SHARES_RATIO") or 0.0)
                    if org_t == "00":
                        inst_total = ratio
                    elif org_t in ("01", "02", "03", "04", "05", "06"):
                        pro_inst += ratio

                # 3. Holder count & chip concentration (gdrs)
                gdrs = data.get("gdrs") or []
                holder_num = 0
                holder_chg = 0.0
                holder_date = ""
                hold_focus = ""
                if gdrs:
                    g0 = gdrs[0]
                    holder_num = int(g0.get("HOLDER_TOTAL_NUM") or 0)
                    holder_chg = round(float(g0.get("TOTAL_NUM_RATIO") or 0.0), 2)
                    holder_date = str(g0.get("END_DATE") or "")[:10]
                    hold_focus = str(g0.get("HOLD_FOCUS") or "").strip()

                # 4. Actual controller (sjkzr)
                sjkzr = data.get("sjkzr") or []
                controllers = [
                    str(x.get("HOLDER_NAME") or "").strip()
                    for x in sjkzr
                    if x.get("HOLDER_NAME")
                ]
                actual_controller = "、".join(dict.fromkeys(controllers)) if controllers else "无实际控制人/未披露"

                # 5. Upcoming restricted share unlocks (xsjj)
                xsjj = data.get("xsjj") or []
                unlocks: list[dict[str, Any]] = []
                for u in xsjj:
                    ld = str(u.get("LIFT_DATE") or "")[:10]
                    if not ld:
                        continue
                    unlocks.append(
                        {
                            "lift_date": ld,
                            "ratio_pct": round(float(u.get("TOTAL_SHARES_RATIO") or 0.0), 2),
                            "lift_type": str(u.get("LIFT_TYPE") or "").strip(),
                        }
                    )

                result = {
                    "code": c,
                    "holder_report_date": report_date,
                    "actual_controller": actual_controller,
                    "top_holders": top_holders,
                    "top10_free_ratio_pct": round(min(top10_sum, 99.5), 2),
                    "major5_free_ratio_pct": round(min(major5_sum, 95.0), 2),
                    "inst_total_ratio_pct": round(min(inst_total, 100.0), 2),
                    "pro_inst_ratio_pct": round(min(pro_inst, 100.0), 2),
                    "holder_num": holder_num,
                    "holder_num_chg_pct": holder_chg,
                    "holder_num_date": holder_date,
                    "hold_focus": hold_focus,
                    "unlocks": unlocks,
                }
                self._write_json_cache(cache_path, result)
                return result
            except Exception:
                if attempt == 0:
                    time.sleep(0.5)
        return empty

    def fetch_batch_shareholders(self, codes: list[str], date_yyyymmdd: str) -> dict[str, dict[str, Any]]:
        """Concurrently fetch F10 shareholder & unlock data for a list of stock codes."""
        sh_map: dict[str, dict[str, Any]] = {}
        uniq_codes = list(dict.fromkeys(str(c).zfill(6) for c in codes))
        if not uniq_codes:
            return sh_map

        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futures = {pool.submit(self.fetch_stock_shareholders, c, date_yyyymmdd): c for c in uniq_codes}
            for fut in as_completed(futures):
                c = futures[fut]
                try:
                    sh_map[c] = fut.result()
                except Exception:
                    sh_map[c] = {"code": c}
        return sh_map

    # ------------------------------------------------------------------
    # 1. Broad Market Overview: Major Indices & SH+SZ Total Turnover (Tencent)
    # ------------------------------------------------------------------
    def _fetch_market_intraday_trend(self, date_dash: str) -> dict[str, Any]:
        """Fetch 5-min intraday trends for 4 major indices + SH+SZ real-time turnover vs prev day."""
        url = "https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData"
        syms = ("sh000001", "sz399106", "sz399001", "sz399006", "sh000688")
        raw_by_sym: dict[str, list[dict[str, Any]]] = {}

        def _get_one(sym: str) -> tuple[str, list[dict[str, Any]]]:
            try:
                r = self._session.get(
                    url,
                    params={"symbol": sym, "scale": "5", "ma": "no", "datalen": "240"},
                    timeout=self.timeout,
                )
                r.raise_for_status()
                data = r.json()
                return sym, data if isinstance(data, list) else []
            except Exception:
                return sym, []

        with ThreadPoolExecutor(max_workers=5) as pool:
            for sym, rows in pool.map(_get_one, syms):
                raw_by_sym[sym] = rows

        sh_rows = raw_by_sym.get("sh000001") or []
        if not sh_rows:
            return {"enabled": False}

        dates_avail = sorted({str(x.get("day", ""))[:10] for x in sh_rows if str(x.get("day", ""))[:10] <= date_dash})
        if not dates_avail or dates_avail[-1] != date_dash:
            return {"enabled": False}
        prev_date = dates_avail[-2] if len(dates_avail) >= 2 else ""

        def _index_day_map(sym: str, target_d: str) -> dict[str, dict[str, float]]:
            out: dict[str, dict[str, float]] = {}
            for x in raw_by_sym.get(sym) or []:
                day_s = str(x.get("day", ""))
                if day_s[:10] != target_d:
                    continue
                hhmm = day_s[11:16]
                out[hhmm] = {
                    "open": float(x.get("open") or 0.0),
                    "close": float(x.get("close") or 0.0),
                    "amount": float(x.get("amount") or 0.0),
                }
            return out

        def _prev_close(sym: str, today_map: dict[str, dict[str, float]]) -> float:
            if prev_date:
                pm = _index_day_map(sym, prev_date)
                if pm:
                    last_t = sorted(pm.keys())[-1]
                    if pm[last_t]["close"] > 0:
                        return pm[last_t]["close"]
            if today_map:
                first_t = sorted(today_map.keys())[0]
                return today_map[first_t]["open"] or today_map[first_t]["close"]
            return 0.0

        sh_today = _index_day_map("sh000001", date_dash)
        sz_all_today = _index_day_map("sz399106", date_dash)
        sh_prev = _index_day_map("sh000001", prev_date) if prev_date else {}
        sz_all_prev = _index_day_map("sz399106", prev_date) if prev_date else {}

        times = sorted(sh_today.keys())
        if len(times) < 6:
            return {"enabled": False}

        series: dict[str, list[dict[str, float]]] = {}
        for sym in ("sh000001", "sz399001", "sz399006", "sh000688"):
            tm = _index_day_map(sym, date_dash)
            pc = _prev_close(sym, tm)
            pts: list[dict[str, float]] = []
            last_cl = pc
            for t in times:
                bar = tm.get(t)
                cl = bar["close"] if (bar and bar["close"] > 0) else last_cl
                last_cl = cl
                pct = round((cl - pc) / pc * 100.0, 2) if pc > 0 else 0.0
                pts.append({"close": round(cl, 2), "pct": pct})
            series[sym] = pts

        bars: list[dict[str, Any]] = []
        cum_now = 0.0
        cum_prev = 0.0
        for idx, t in enumerate(times):
            sh_b = sh_today.get(t) or {}
            sz_b = sz_all_today.get(t) or {}
            amt_yi = round((sh_b.get("amount", 0.0) + sz_b.get("amount", 0.0)) / 1e8, 2)
            psh_b = sh_prev.get(t) or {}
            psz_b = sz_all_prev.get(t) or {}
            prev_amt_yi = round((psh_b.get("amount", 0.0) + psz_b.get("amount", 0.0)) / 1e8, 2)
            delta_yi = round(amt_yi - prev_amt_yi, 2) if prev_amt_yi > 0 else 0.0
            cum_now = round(cum_now + amt_yi, 2)
            cum_prev = round(cum_prev + prev_amt_yi, 2)
            cum_delta = round(cum_now - cum_prev, 2) if cum_prev > 0 else 0.0
            cum_delta_pct = round(cum_delta / cum_prev * 100.0, 2) if cum_prev > 0 else 0.0
            surge_ratio = round(amt_yi / prev_amt_yi, 2) if prev_amt_yi > 0 else 1.0
            # Significant volume surge vs yesterday's exact same 5-min slot
            is_surge = bool(prev_amt_yi > 0 and delta_yi >= 15.0 and surge_ratio >= 1.15)
            sh_up = bool(sh_b.get("close", 0.0) >= sh_b.get("open", 0.0))
            bars.append(
                {
                    "time": t,
                    "amt_yi": amt_yi,
                    "prev_amt_yi": prev_amt_yi,
                    "delta_yi": delta_yi,
                    "cum_amt_yi": cum_now,
                    "prev_cum_amt_yi": cum_prev,
                    "cum_delta_yi": cum_delta,
                    "cum_delta_pct": cum_delta_pct,
                    "surge_ratio": surge_ratio,
                    "is_surge": is_surge,
                    "sh_up": sh_up,
                }
            )

        # Volume inflection & session breakdown analysis
        surge_bars = [b for b in bars if b["is_surge"]]
        first_surge_time = surge_bars[0]["time"] if surge_bars else ""
        # Detect cumulative turn from shrink -> expand (or opening expand)
        cum_turn_time = ""
        cum_turn_note = ""
        if prev_date and bars:
            neg_seen = False
            for i, b in enumerate(bars):
                if b["cum_delta_yi"] < -20.0:
                    neg_seen = True
                elif neg_seen and b["cum_delta_yi"] > 0:
                    # Confirm sustained turn (stays positive at least 2 of next 3 bars or close positive)
                    tail = bars[i : i + 3]
                    if sum(1 for tb in tail if tb["cum_delta_yi"] > 0) >= min(2, len(tail)):
                        cum_turn_time = b["time"]
                        cum_turn_note = f"{b['time']} 起累计由缩转放"
                        break
            if not cum_turn_time:
                if bars[0]["delta_yi"] >= 20.0 and bars[-1]["cum_delta_yi"] > 0:
                    cum_turn_time = bars[0]["time"]
                    cum_turn_note = f"开盘({bars[0]['time']})即放量领先"
                elif bars[-1]["cum_delta_yi"] > 0 and first_surge_time:
                    cum_turn_time = first_surge_time
                    cum_turn_note = f"{first_surge_time} 起显著放量"
                elif bars[-1]["cum_delta_yi"] < 0 and first_surge_time:
                    cum_turn_time = first_surge_time
                    cum_turn_note = f"全天缩量（仅 {first_surge_time} 局部脉冲放量）"
                else:
                    cum_turn_note = "全天温和缩量"

        # Strongest 15-min (3-bar) rolling volume-expansion window vs yesterday
        best_win_delta = -1e9
        best_win_label = ""
        best_win_pct = 0.0
        for i in range(len(bars) - 2):
            w_now = sum(bars[j]["amt_yi"] for j in range(i, i + 3))
            w_prev = sum(bars[j]["prev_amt_yi"] for j in range(i, i + 3))
            w_del = w_now - w_prev
            if w_prev > 0 and w_del > best_win_delta:
                best_win_delta = w_del
                best_win_pct = round(w_del / w_prev * 100.0, 1)
                best_win_label = f"{bars[i]['time']}~{bars[i + 2]['time']}"

        peak_bar = max(bars, key=lambda b: b["amt_yi"])

        # 4 intraday session breakdown
        sess_defs = [
            ("早盘前30分", "09:30", "10:00"),
            ("上午盘", "10:01", "11:30"),
            ("午后盘", "13:00", "14:30"),
            ("尾盘30分", "14:31", "15:00"),
        ]
        sessions: list[dict[str, Any]] = []
        for lbl, t0, t1 in sess_defs:
            sub = [b for b in bars if t0 <= b["time"] <= t1]
            s_now = round(sum(b["amt_yi"] for b in sub), 1)
            s_prev = round(sum(b["prev_amt_yi"] for b in sub), 1)
            s_del = round(s_now - s_prev, 1) if s_prev > 0 else 0.0
            s_pct = round(s_del / s_prev * 100.0, 1) if s_prev > 0 else 0.0
            sessions.append(
                {
                    "label": lbl,
                    "now_yi": s_now,
                    "prev_yi": s_prev,
                    "delta_yi": s_del,
                    "delta_pct": s_pct,
                }
            )

        return {
            "enabled": True,
            "trade_date": date_dash,
            "prev_date": prev_date,
            "bar_interval": "5分钟",
            "times": times,
            "series": series,
            "bars": bars,
            "volume_analysis": {
                "first_surge_time": first_surge_time,
                "surge_bar_count": len(surge_bars),
                "cum_turn_time": cum_turn_time,
                "cum_turn_note": cum_turn_note,
                "strongest_15m_window": best_win_label if best_win_delta > 0 else "",
                "strongest_15m_delta_yi": round(best_win_delta, 1) if best_win_delta > 0 else 0.0,
                "strongest_15m_delta_pct": best_win_pct if best_win_delta > 0 else 0.0,
                "peak_bar_time": peak_bar["time"],
                "peak_bar_yi": peak_bar["amt_yi"],
                "sessions": sessions,
            },
        }

    def fetch_market_overview(self, date_yyyymmdd: str) -> dict[str, Any]:
        """Fetch major A-share indices (SH/SZ/CYB/STAR50), SH+SZ turnover & 5-min intraday trend."""
        cache_path = self._day_cache_dir(date_yyyymmdd) / "market_overview.json"
        cached = self._read_json_cache(cache_path)
        if cached is not None and isinstance(cached, dict) and "intraday_trend" in cached:
            return cached

        date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
        start_dash = (datetime.strptime(date_yyyymmdd, "%Y%m%d") - timedelta(days=30)).strftime("%Y-%m-%d")
        benchmarks = [
            ("sh000001", "上证指数"),
            ("sz399001", "深证成指"),
            ("sz399006", "创业板指"),
            ("sh000688", "科创50"),
        ]
        indices: list[dict[str, Any]] = []
        sh_sz_amt = 0.0
        sh_sz_prev = 0.0

        url = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"
        for sym, name in benchmarks:
            try:
                r = self._session.get(
                    url,
                    params={"param": f"{sym},day,{start_dash},{date_dash},25,"},
                    timeout=self.timeout,
                )
                r.raise_for_status()
                day_rows = ((r.json().get("data") or {}).get(sym) or {}).get("day") or []
                valid = [row for row in day_rows if len(row) >= 6 and str(row[0])[:10] <= date_dash]
                if not valid:
                    continue
                cur = valid[-1]
                prev = valid[-2] if len(valid) >= 2 else None
                close_p = float(cur[2])
                prev_close = float(prev[2]) if prev else float(cur[1])
                pct = round((close_p - prev_close) / prev_close * 100.0, 2) if prev_close > 0 else 0.0
                # Field index 8 is amount in 万元 -> multiply by 1e4 for 元
                amt = float(cur[8]) * 1e4 if len(cur) > 8 and cur[8] else 0.0
                prev_amt = float(prev[8]) * 1e4 if (prev and len(prev) > 8 and prev[8]) else 0.0
                indices.append(
                    {
                        "symbol": sym,
                        "name": name,
                        "close": round(close_p, 2),
                        "pct_chg": pct,
                        "amount": round(amt, 2),
                        "prev_amount": round(prev_amt, 2),
                    }
                )
                if sym in ("sh000001", "sz399001"):
                    sh_sz_amt += amt
                    sh_sz_prev += prev_amt
            except Exception as exc:
                print(f"[warn] 拉取指数 {name} ({sym}) 失败: {exc}")

        delta = sh_sz_amt - sh_sz_prev
        delta_pct = round(delta / sh_sz_prev * 100.0, 2) if sh_sz_prev > 0 else 0.0
        intraday_trend = self._fetch_market_intraday_trend(date_dash)
        result = {
            "indices": indices,
            "total_market_amount": round(sh_sz_amt, 2),
            "prev_market_amount": round(sh_sz_prev, 2),
            "amount_delta": round(delta, 2),
            "amount_delta_pct": delta_pct,
            "intraday_trend": intraday_trend,
        }
        if indices:
            self._write_json_cache(cache_path, result)
        return result

    def fetch_benchmark_series(self, date_yyyymmdd: str) -> dict[str, dict[str, float]]:
        """Fetch 65-day daily close series for official anomaly-deviation benchmark indices."""
        cache_path = self._day_cache_dir(date_yyyymmdd) / "benchmark_series.json"
        cached = self._read_json_cache(cache_path)
        if cached is not None and isinstance(cached, dict) and cached:
            return cached

        date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
        url = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
        symbols = ("sh000002", "sz399107", "sz399102", "sh000688", "bj899050")
        series: dict[str, dict[str, float]] = {}
        for sym in symbols:
            try:
                r = self._session.get(url, params={"param": f"{sym},day,,,65,"}, timeout=self.timeout)
                r.raise_for_status()
                d_obj = (r.json().get("data") or {}).get(sym) or {}
                raw = d_obj.get("day") or d_obj.get("qfqday") or []
                idx_map: dict[str, float] = {}
                for row in raw:
                    if len(row) >= 3:
                        dt = str(row[0])[:10]
                        if dt <= date_dash:
                            idx_map[dt] = float(row[2])
                if idx_map:
                    series[sym] = idx_map
            except Exception as exc:
                print(f"[warn] 拉取异动基准指数 {sym} 失败: {exc}")

        if series:
            self._write_json_cache(cache_path, series)
        return series

    # ------------------------------------------------------------------
    # 2. Daily K-Line Trend, Breakout & 10d/30d Anomaly Redline (Tencent qfq)
    # ------------------------------------------------------------------
    def fetch_stock_kline_metrics(self, code: str, date_yyyymmdd: str) -> dict[str, Any]:
        """Fetch 260-day forward-adjusted daily K-line from Tencent and compute trend/breakout metrics."""
        c = str(code).zfill(6)
        date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
        cache_path = self._day_cache_dir(date_yyyymmdd) / "kline" / f"{c}.json"
        cached = self._read_json_cache(cache_path)
        if (
            cached is not None
            and isinstance(cached, dict)
            and "recent_closes" in cached
            and "ma_align_stage" in cached
            and "td9_count" in cached
        ):
            return cached

        sym = f"{code_to_market(c).lower()}{c}"
        urls = (
            "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get",
            "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get",
        )
        empty: dict[str, Any] = {
            "code": c,
            "ma_status": "",
            "breakout_60d": False,
            "breakout_250d": False,
            "drawdown_250d_pct": 0.0,
            "gain_10d_pct": 0.0,
            "gain_30d_pct": 0.0,
        }

        for attempt in range(2):
            try:
                if self.request_delay > 0:
                    time.sleep(min(self.request_delay, 0.08))
                r = self._session.get(
                    urls[attempt % len(urls)],
                    params={"param": f"{sym},day,,,265,qfq"},
                    timeout=self.timeout,
                )
                r.raise_for_status()
                d_obj = (r.json().get("data") or {}).get(sym) or {}
                raw = d_obj.get("qfqday") or d_obj.get("day") or []
                rows = [row for row in raw if len(row) >= 5 and str(row[0])[:10] <= date_dash]
                if len(rows) < 5:
                    return empty

                closes = [float(row[2]) for row in rows]
                highs = [float(row[3]) for row in rows]
                cur_close = closes[-1]

                ma20 = sum(closes[-20:]) / min(20, len(closes))
                ma60 = sum(closes[-60:]) / min(60, len(closes))
                ma250 = sum(closes[-250:]) / min(250, len(closes))

                if len(closes) >= 60 and cur_close >= ma20 >= ma60 and cur_close >= ma250:
                    ma_status = "多头排列"
                elif cur_close >= ma20 and cur_close >= ma60:
                    ma_status = "站上MA20与MA60"
                elif cur_close >= ma20:
                    ma_status = "站上MA20"
                else:
                    ma_status = "空头反抽"

                prev_60_high = max(highs[-61:-1]) if len(highs) >= 2 else cur_close
                prev_250_high = max(highs[-251:-1]) if len(highs) >= 2 else cur_close
                max_250_high = max(highs[-250:])
                breakout_60d = len(highs) >= 25 and cur_close >= prev_60_high * 0.998
                breakout_250d = len(highs) >= 120 and cur_close >= prev_250_high * 0.998
                dd_250 = round((cur_close - max_250_high) / max_250_high * 100.0, 2) if max_250_high > 0 else 0.0

                base_10 = closes[-11] if len(closes) >= 11 else closes[0]
                base_30 = closes[-31] if len(closes) >= 31 else closes[0]
                gain_10d = round((cur_close - base_10) / base_10 * 100.0, 2) if base_10 > 0 else 0.0
                gain_30d = round((cur_close - base_30) / base_30 * 100.0, 2) if base_30 > 0 else 0.0

                ma_align = evaluate_ma_alignment(rows)
                res = {
                    "code": c,
                    "ma_status": ma_status,
                    "breakout_60d": breakout_60d,
                    "breakout_250d": breakout_250d,
                    "drawdown_250d_pct": dd_250,
                    "gain_10d_pct": gain_10d,
                    "gain_30d_pct": gain_30d,
                    "recent_closes": [[str(row[0])[:10], float(row[2])] for row in rows[-45:]],
                    "recent_volumes": [float(row[5]) if len(row) >= 6 else 0.0 for row in rows[-45:]],
                    **ma_align,
                }
                self._write_json_cache(cache_path, res)
                return res
            except Exception:
                if attempt == 0:
                    time.sleep(0.4)
        return empty

    def fetch_batch_kline_metrics(self, codes: list[str], date_yyyymmdd: str) -> dict[str, dict[str, Any]]:
        """Concurrently fetch daily K-line trend/breakout metrics for a list of stock codes."""
        k_map: dict[str, dict[str, Any]] = {}
        uniq_codes = list(dict.fromkeys(str(c).zfill(6) for c in codes))
        if not uniq_codes:
            return k_map

        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futures = {pool.submit(self.fetch_stock_kline_metrics, c, date_yyyymmdd): c for c in uniq_codes}
            for fut in as_completed(futures):
                c = futures[fut]
                try:
                    k_map[c] = fut.result()
                except Exception:
                    k_map[c] = {"code": c}
        return k_map

    # ------------------------------------------------------------------
    # 2.5 Full-Market A-Share 四线合一 / 三线合一 Scanner (Tencent qfq + qt)
    # ------------------------------------------------------------------
    def fetch_all_a_stock_list(self, date_yyyymmdd: str) -> list[dict[str, str]]:
        """Fetch all non-ST A-share stock codes & names (3-tier cloud-safe fallback).

        Priority:
          1. Local monthly disk cache
          2. Official Fuyao API `/api/meta/tickers/list?asset_type=a-share&limit=10000` (1 call, works on GitHub Actions)
          3. AkShare `stock_info_a_code_name()` (works locally in CN)
          4. Bundled `a_share_codes_fallback.json` snapshot (always-available safety net)
        """
        month_cache = self.cache_dir / f"all_a_stocks_{date_yyyymmdd[:6]}.json"
        cached = self._read_json_cache(month_cache)
        if cached is not None and isinstance(cached, list) and len(cached) > 3000:
            return cached

        stocks: list[dict[str, str]] = []

        # Tier 1: Official Fuyao meta tickers list (1 single GET, works globally on GitHub Actions)
        api_key = (os.environ.get("FUYAO_API_KEY") or os.environ.get("THS_API_KEY") or "").strip()
        if api_key:
            try:
                r = self._session.get(
                    "https://fuyao.aicubes.cn/api/meta/tickers/list",
                    params={"asset_type": "a-share", "limit": 10000, "offset": 0},
                    headers={"X-api-key": api_key, "Accept": "application/json"},
                    timeout=self.timeout,
                )
                body = r.json() if r.content else {}
                if r.status_code == 200 and body.get("code") == 0:
                    for it in (body.get("data") or {}).get("item") or []:
                        code = str(it.get("ticker") or "").zfill(6)
                        name = str(it.get("name") or "").strip()
                        if not code or code == "000000" or not name:
                            continue
                        if "ST" in name.upper() or "退" in name:
                            continue
                        stocks.append({"code": code, "name": name})
            except Exception as exc:
                print(f"[warn] 扶摇拉取全市场 A 股列表失败，切换备用源: {exc}")

        # Tier 2: AkShare exchange list (works locally)
        if len(stocks) < 3000:
            try:
                df = ak.stock_info_a_code_name()
                if df is not None and not df.empty:
                    stocks = []
                    for _, row in df.iterrows():
                        code = str(row.get("code", "")).zfill(6)
                        name = str(row.get("name", "")).strip()
                        if not code or not name:
                            continue
                        if "ST" in name.upper() or "退" in name:
                            continue
                        stocks.append({"code": code, "name": name})
            except Exception as exc:
                print(f"[warn] AkShare 拉取全市场 A 股列表失败，使用内置码表兜底: {exc}")

        # Tier 3: Bundled fallback code list (Stage 1 qt.gtimg.cn refreshes live names/prices/ST status)
        if len(stocks) < 3000:
            fallback_path = Path(__file__).with_name("a_share_codes_fallback.json")
            if fallback_path.exists():
                try:
                    fb = json.loads(fallback_path.read_text(encoding="utf-8"))
                    if isinstance(fb, list) and len(fb) > 3000:
                        stocks = fb
                except Exception:
                    pass

        if len(stocks) > 3000:
            self._write_json_cache(month_cache, stocks)
        return stocks

    def fetch_tencent_batch_quotes(self, codes: list[str]) -> dict[str, dict[str, float]]:
        """Fetch latest turnover_amount, turnover_rate & circulating_mv via qt.gtimg.cn in batches of 80."""
        out: dict[str, dict[str, float]] = {}
        uniq = list(dict.fromkeys(str(c).zfill(6) for c in codes))
        if not uniq:
            return out
        for i in range(0, len(uniq), 80):
            batch = uniq[i : i + 80]
            syms = [f"{code_to_market(c).lower()}{c}" for c in batch]
            try:
                r = self._session.get("https://qt.gtimg.cn/q=" + ",".join(syms), timeout=self.timeout)
                r.raise_for_status()
                for line in r.text.strip().splitlines():
                    if "~" not in line:
                        continue
                    parts = line.split("~")
                    if len(parts) < 46:
                        continue
                    c = str(parts[2]).zfill(6)
                    try:
                        amt = float(parts[37] or 0.0) * 1e4  # 万元 -> 元
                    except Exception:
                        amt = 0.0
                    try:
                        turn = float(parts[38] or 0.0)
                    except Exception:
                        turn = 0.0
                    try:
                        circ_mv = float(parts[44] or 0.0) * 1e8  # 亿元 -> 元
                    except Exception:
                        circ_mv = 0.0
                    out[c] = {
                        "turnover_amount": round(amt, 2),
                        "turnover_rate": round(turn, 2),
                        "circulating_mv": round(circ_mv, 2),
                    }
            except Exception:
                continue
        return out

    def fetch_market_ma_scan(
        self,
        date_yyyymmdd: str,
        scan_workers: int = 6,
    ) -> dict[str, Any]:
        """Two-stage full-market A-share 四线合一 / 三线合一 scanner (~5,300 non-ST stocks in ~20s).

        Stage 1 (0.8s): Batch-fetch live quotes for ALL 5,300+ non-ST A-shares via qt.gtimg.cn (80/req)
                        to filter active breakout & tight-coil candidates without wasting K-line calls.
        Stage 2 (~20s): Fetch 75-day forward-adjusted K-lines via proxy.finance.qq.com (gentle concurrency)
                        and run exact MA5/10/20/60 & MA5/10/20 evaluation.
        """
        cache_path = self._day_cache_dir(date_yyyymmdd) / "market_ma_scan.json"
        cached = self._read_json_cache(cache_path)
        if (
            cached is not None
            and isinstance(cached, dict)
            and cached.get("scanned_count", 0) > 0
            and cached.get("items")
            and "industry" in cached["items"][0]
            and "volume_surge_tag" in cached["items"][0]
            and "td9_count" in cached["items"][0]
        ):
            return cached

        # Date-safety guard: Stage 1 uses live qt.gtimg.cn snapshot, so run only for latest closed trading day
        try:
            latest_closed = self.resolve_trade_date(None, require_closed=True)
            if date_yyyymmdd != latest_closed:
                return {
                    "enabled": False,
                    "skipped_historical": True,
                    "scanned_count": 0,
                    "total_hits": 0,
                    "stage_counts": {},
                    "items": [],
                }
        except Exception:
            pass

        all_stocks = self.fetch_all_a_stock_list(date_yyyymmdd)
        if not all_stocks:
            return {"enabled": False, "scanned_count": 0, "total_hits": 0, "stage_counts": {}, "items": []}

        # Stage 1: Full-market live snapshot via qt.gtimg.cn (~0.8s for all 5,300+ non-ST stocks)
        batches = [all_stocks[i : i + 80] for i in range(0, len(all_stocks), 80)]
        quote_map: dict[str, dict[str, Any]] = {}

        def _fetch_qt_batch(batch: list[dict[str, str]]) -> list[dict[str, Any]]:
            syms = [f"{code_to_market(x['code']).lower()}{x['code']}" for x in batch]
            rows_out: list[dict[str, Any]] = []
            try:
                r = self._session.get("https://qt.gtimg.cn/q=" + ",".join(syms), timeout=self.timeout)
                r.raise_for_status()
                for line in r.text.strip().splitlines():
                    if "~" not in line:
                        continue
                    p = line.split("~")
                    if len(p) < 50:
                        continue
                    c = str(p[2]).zfill(6)
                    nm = str(p[1]).strip()
                    if "ST" in nm.upper() or "退" in nm:
                        continue
                    try:
                        pct = float(p[32] or 0.0)
                        amt = float(p[37] or 0.0) * 1e4  # 万元 -> 元
                        turn = float(p[38] or 0.0)
                        circ_mv = float(p[44] or 0.0) * 1e8  # 亿元 -> 元
                        vr = float(p[49] or 0.0)
                    except Exception:
                        continue
                    if amt <= 0:
                        continue
                    rows_out.append(
                        {
                            "code": c,
                            "name": nm,
                            "pct_chg": pct,
                            "turnover_amount": round(amt, 2),
                            "turnover_rate": round(turn, 2),
                            "circulating_mv": round(circ_mv, 2),
                            "vr_qt": vr,
                        }
                    )
            except Exception:
                pass
            return rows_out

        with ThreadPoolExecutor(max_workers=6) as pool:
            for res_list in pool.map(_fetch_qt_batch, batches):
                for rec in res_list:
                    quote_map[rec["code"]] = rec

        # Pre-filter to stocks that can mathematically satisfy breakout (>=2%, >=5000万) or tight coil (-1.5%~2%, >=1亿)
        candidates: list[dict[str, Any]] = []
        for q in quote_map.values():
            pct = q["pct_chg"]
            amt = q["turnover_amount"]
            vr = q["vr_qt"]
            if pct >= 2.0 and amt >= 5.0e7 and (vr >= 1.05 or pct >= 9.5):
                candidates.append(q)
            elif -1.5 <= pct < 2.0 and amt >= 1.0e8:
                candidates.append(q)

        # Cap Stage 2 at top 900 most active candidates (prioritize breakout gainers & high-turnover coils)
        candidates.sort(key=lambda x: (0 if x["pct_chg"] >= 2.0 else 1, -x["turnover_amount"]))
        candidates = candidates[:900]

        # Stage 2: Fetch 75-day qfq K-lines via proxy.finance.qq.com (gentle concurrency, zero rate limit)
        date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
        kline_url = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"

        scan_sess = requests.Session()
        scan_sess.headers.update(DEFAULT_HEADERS)
        adapter = requests.adapters.HTTPAdapter(pool_connections=12, pool_maxsize=12)
        scan_sess.mount("https://", adapter)

        def _scan_one(item: dict[str, Any]) -> dict[str, Any] | None:
            c = item["code"]
            sym = f"{code_to_market(c).lower()}{c}"
            for attempt in range(2):
                try:
                    time.sleep(0.03)
                    r = scan_sess.get(kline_url, params={"param": f"{sym},day,,,75,qfq"}, timeout=10)
                    if r.status_code != 200 or not r.content:
                        if attempt == 0:
                            time.sleep(0.3)
                            continue
                        return None
                    d_obj = (r.json().get("data") or {}).get(sym) or {}
                    raw = d_obj.get("qfqday") or d_obj.get("day") or []
                    rows = [row for row in raw if len(row) >= 6 and str(row[0])[:10] <= date_dash]
                    cand = evaluate_market_ma_candidate(
                        rows,
                        date_dash,
                        today_turnover_rate=float(item.get("turnover_rate") or 0.0),
                    )
                    if cand is None:
                        return None
                    cand["code"] = c
                    cand["name"] = item["name"]
                    cand["turnover_amount"] = item["turnover_amount"]
                    cand["turnover_rate"] = item["turnover_rate"]
                    cand["circulating_mv"] = item["circulating_mv"]
                    return cand
                except Exception:
                    if attempt == 0:
                        time.sleep(0.3)
                        continue
                    return None
            return None

        hits: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=max(4, min(scan_workers, 8))) as pool:
            for res in pool.map(_scan_one, candidates):
                if res is not None:
                    hits.append(res)
        scan_sess.close()

        stage_counts: dict[str, int] = {
            "四线合一·刚突破": 0,
            "四线合一·紧密粘合": 0,
            "三线合一·刚突破": 0,
            "三线合一·紧密粘合": 0,
        }
        by_stage: dict[str, list[dict[str, Any]]] = {k: [] for k in stage_counts}
        for h in hits:
            st = h["ma_align_stage"]
            if st in stage_counts:
                stage_counts[st] += 1
                by_stage[st].append(h)

        caps = {
            "四线合一·刚突破": 200,
            "四线合一·紧密粘合": 200,
            "三线合一·刚突破": 200,
            "三线合一·紧密粘合": 200,
        }
        selected: list[dict[str, Any]] = []
        for st, limit in caps.items():
            grp = sorted(by_stage[st], key=lambda x: (-x["quality_score"], -x["pct_chg"], -x["turnover_amount"]))
            selected.extend(grp[:limit])

        # Stage 3: Concurrently enrich selected candidates (~140-200) with F10 industry & precise concepts (~3-4s)
        if selected:
            def _enrich_concepts(c: str) -> tuple[str, dict[str, Any]]:
                return c, self.fetch_stock_concepts(c, date_yyyymmdd)

            c_info_map: dict[str, dict[str, Any]] = {}
            with ThreadPoolExecutor(max_workers=8) as pool:
                for c, info in pool.map(lambda it: _enrich_concepts(it["code"]), selected):
                    c_info_map[c] = info
            for x in selected:
                ci = c_info_map.get(x["code"]) or {}
                x["industry"] = str(ci.get("industry") or "")
                x["sub_industry"] = str(ci.get("sub_industry") or "")
                x["concepts"] = list(ci.get("concepts") or [])[:6]

        payload = {
            "enabled": True,
            "scanned_count": len(quote_map) or len(all_stocks),
            "kline_checked_count": len(candidates),
            "total_hits": len(hits),
            "stage_counts": stage_counts,
            "items": selected,
        }
        if hits:
            self._write_json_cache(cache_path, payload)
        return payload

    # ------------------------------------------------------------------
    # 3. Margin Financing (两融明细: Single bulk fetch from Eastmoney datacenter)
    # ------------------------------------------------------------------
    def fetch_margin_financing(self, date_yyyymmdd: str) -> dict[str, dict[str, Any]]:
        """Fetch all margin-eligible stocks' financing balance & net buy for date_yyyymmdd in 1-2 calls."""
        cache_path = self._day_cache_dir(date_yyyymmdd) / "margin_financing.json"
        cached = self._read_json_cache(cache_path)
        if cached is not None and isinstance(cached, dict):
            return cached

        date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
        url = "https://datacenter-web.eastmoney.com/api/data/v1/get"
        margin_map: dict[str, dict[str, Any]] = {}
        try:
            page = 1
            total_pages = 1
            while page <= total_pages and page <= 12:
                r = self._session.get(
                    url,
                    params={
                        "reportName": "RPTA_WEB_RZRQ_GGMX",
                        "columns": "SCODE,DATE,RZYE,RZMRE,RZCHE,RZJME",
                        "filter": f"(DATE='{date_dash}')",
                        "pageNumber": str(page),
                        "pageSize": "500",
                    },
                    timeout=self.timeout,
                )
                r.raise_for_status()
                res_obj = r.json().get("result") or {}
                total_pages = int(res_obj.get("pages") or 1)
                rows = res_obj.get("data") or []
                for row in rows:
                    c = str(row.get("SCODE") or "").zfill(6)
                    if not c:
                        continue
                    margin_map[c] = {
                        "rz_balance": float(row.get("RZYE") or 0.0),
                        "rz_buy": float(row.get("RZMRE") or 0.0),
                        "rz_repay": float(row.get("RZCHE") or 0.0),
                        "rz_net": float(row.get("RZJME") or 0.0),
                    }
                page += 1
            if margin_map:
                self._write_json_cache(cache_path, margin_map)
        except Exception as exc:
            print(f"[warn] 拉取两融明细 ({date_dash}) 失败: {exc}")
        return margin_map

    # ------------------------------------------------------------------
    # 4. Latest Quarterly Financials & Recent 15-Day Key Announcements (F10)
    # ------------------------------------------------------------------
    def fetch_stock_finance_and_ann(self, code: str, date_yyyymmdd: str) -> dict[str, Any]:
        """Fetch latest financial ratios (rev/profit YoY, PE, PB, ROE) & 15-day key announcements."""
        c = str(code).zfill(6)
        date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
        cache_path = self._day_cache_dir(date_yyyymmdd) / "finance_ann" / f"{c}.json"
        cached = self._read_json_cache(cache_path)
        if cached is not None and isinstance(cached, dict):
            return cached

        em_code = f"{code_to_market(c)}{c}"
        url = "https://emweb.securities.eastmoney.com/PC_HSF10/OperationsRequired/PageAjax"
        empty: dict[str, Any] = {
            "code": c,
            "fin_report_type": "",
            "revenue_yoy_pct": None,
            "profit_yoy_pct": None,
            "deduct_profit_yoy_pct": None,
            "net_profit": None,
            "pe_ttm": None,
            "pb": None,
            "roe_pct": None,
            "announcements": [],
        }

        def _opt_float(v: Any) -> float | None:
            if v is None or v == "" or v == "-":
                return None
            try:
                return round(float(v), 2)
            except Exception:
                return None

        for attempt in range(2):
            try:
                if self.request_delay > 0:
                    time.sleep(min(self.request_delay, 0.09))
                r = self._session.get(url, params={"code": em_code}, timeout=self.timeout)
                r.raise_for_status()
                data = r.json()
                if not isinstance(data, dict):
                    return empty

                zxzb_list = data.get("zxzb") or []
                z0 = zxzb_list[0] if zxzb_list else {}
                hq = data.get("zxzbhq") or {}

                # Filter announcements within [trade_date - 15 days, trade_date + 2 days]
                end_dt = datetime.strptime(date_dash, "%Y-%m-%d")
                start_str = (end_dt - timedelta(days=15)).strftime("%Y-%m-%d")
                upper_str = (end_dt + timedelta(days=2)).strftime("%Y-%m-%d")
                anns: list[dict[str, str]] = []
                for a in data.get("zxgg") or []:
                    nd = str(a.get("notice_date") or a.get("display_time") or "")[:10]
                    title = str(a.get("title") or "").strip()
                    if title and (not nd or start_str <= nd <= upper_str):
                        anns.append({"date": nd, "title": title})

                res = {
                    "code": c,
                    "fin_report_type": str(z0.get("REPORT_TYPE") or "").strip(),
                    "revenue_yoy_pct": _opt_float(z0.get("TOTALOPERATEREVETZ")),
                    "profit_yoy_pct": _opt_float(z0.get("PARENTNETPROFITTZ")),
                    "deduct_profit_yoy_pct": _opt_float(z0.get("KCFJCXSYJLRTZ")),
                    "net_profit": _opt_float(z0.get("PARENT_NETPROFIT")),
                    "pe_ttm": _opt_float(hq.get("f164")),
                    "pb": _opt_float(hq.get("f167")),
                    "roe_pct": _opt_float(z0.get("ROEJQ")),
                    "announcements": anns[:12],
                }
                self._write_json_cache(cache_path, res)
                return res
            except Exception:
                if attempt == 0:
                    time.sleep(0.4)
        return empty

    def fetch_batch_finance_and_ann(self, codes: list[str], date_yyyymmdd: str) -> dict[str, dict[str, Any]]:
        """Concurrently fetch latest financials & recent announcements for a list of stock codes."""
        fa_map: dict[str, dict[str, Any]] = {}
        uniq_codes = list(dict.fromkeys(str(c).zfill(6) for c in codes))
        if not uniq_codes:
            return fa_map

        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futures = {pool.submit(self.fetch_stock_finance_and_ann, c, date_yyyymmdd): c for c in uniq_codes}
            for fut in as_completed(futures):
                c = futures[fut]
                try:
                    fa_map[c] = fut.result()
                except Exception:
                    fa_map[c] = {"code": c}
        return fa_map

    def fetch_stock_concepts(self, code: str, date_yyyymmdd: str) -> dict[str, Any]:
        """Fetch precise concept tags, industry hierarchy & main business from Eastmoney F10."""
        c = str(code).zfill(6)
        cache_path = self._day_cache_dir(date_yyyymmdd) / "concepts" / f"{c}.json"
        cached = self._read_json_cache(cache_path)
        if cached is not None and isinstance(cached, dict) and "industry" in cached:
            return cached

        market = code_to_market(c)
        em_code = f"{market}{c}"
        url = "https://emweb.securities.eastmoney.com/PC_HSF10/CoreConception/PageAjax"
        result: dict[str, Any] = {
            "code": c,
            "industry": "",
            "sub_industry": "",
            "concepts": [],
            "all_boards": [],
            "main_business": "",
        }

        for attempt in range(2):
            try:
                if self.request_delay > 0:
                    time.sleep(min(self.request_delay, 0.08))
                r = self._session.get(url, params={"code": em_code}, timeout=self.timeout)
                r.raise_for_status()
                data = r.json()
                ssbk = data.get("ssbk") or []
                precise_concepts: list[str] = []
                all_boards: list[str] = []
                rank_boards: dict[int, str] = {}
                for item in ssbk:
                    name = str(item.get("BOARD_NAME") or "").strip()
                    if not name:
                        continue
                    all_boards.append(name)
                    rk = item.get("BOARD_RANK")
                    if rk in (1, 2, 3) and rk not in rank_boards:
                        rank_boards[int(rk)] = name
                    if str(item.get("IS_PRECISE")) == "1":
                        precise_concepts.append(name)

                ind_l1 = rank_boards.get(1, "")
                ind_sub = rank_boards.get(3) or rank_boards.get(2) or ""
                if ind_sub == ind_l1:
                    ind_sub = ""

                main_biz = ""
                for item in data.get("hxtc") or []:
                    if item.get("KEY_CLASSIF") == "主营业务":
                        kw = str(item.get("KEYWORD") or "").strip()
                        content = str(item.get("MAINPOINT_CONTENT") or "").strip()
                        main_biz = kw if kw and len(kw) >= 12 else content[:120]
                        break
                if not main_biz:
                    for item in data.get("hxtc") or []:
                        content = str(item.get("MAINPOINT_CONTENT") or "").strip()
                        if content:
                            main_biz = content[:120]
                            break

                result = {
                    "code": c,
                    "industry": ind_l1,
                    "sub_industry": ind_sub,
                    "concepts": precise_concepts,
                    "all_boards": all_boards,
                    "main_business": main_biz,
                }
                self._write_json_cache(cache_path, result)
                return result
            except Exception:
                if attempt == 0:
                    time.sleep(0.5)
        return result

    def fetch_stock_intraday(
        self, code: str, date_yyyymmdd: str, fallback_pre_close: float = 0.0
    ) -> dict[str, Any]:
        """Fetch 1-min (or 5-min fallback) intraday bars for one stock on date_yyyymmdd."""
        c = str(code).zfill(6)
        date_dash = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
        cache_path = self._day_cache_dir(date_yyyymmdd) / "intraday" / f"{c}.json"
        cached = self._read_json_cache(cache_path)
        if cached is not None:
            return cached

        # 1. Primary: Eastmoney trends2 (supports last 5 trading days, includes 09:15-09:25 auction)
        res = self._fetch_intraday_eastmoney(c, date_dash)
        if res and res.get("bars"):
            self._write_json_cache(cache_path, res)
            return res

        # 2. Fallback 1: Tencent 1-min minute query (latest trading day)
        res = self._fetch_intraday_tencent(c, date_yyyymmdd, fallback_pre_close)
        if res and res.get("bars"):
            self._write_json_cache(cache_path, res)
            return res

        # 3. Fallback 2: Sina 5-min K-line (covers ~60+ recent trading days)
        res = self._fetch_intraday_sina_5m(c, date_dash, fallback_pre_close)
        if res and res.get("bars"):
            self._write_json_cache(cache_path, res)
            return res

        empty = {"code": c, "source": "none", "pre_close": fallback_pre_close, "bars": []}
        return empty

    def _fetch_intraday_eastmoney(self, code: str, date_dash: str) -> dict[str, Any] | None:
        url = "https://push2his.eastmoney.com/api/qt/stock/trends2/get"
        params = {
            "fields1": "f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11,f12,f13",
            "fields2": "f51,f52,f53,f54,f55,f56,f57,f58",
            "ndays": "5",
            "iscr": "1",
            "secid": code_to_em_secid(code),
        }
        for attempt in range(2):
            try:
                if self.request_delay > 0:
                    time.sleep(self.request_delay)
                r = self._session.get(url, params=params, timeout=self.timeout)
                r.raise_for_status()
                payload = r.json().get("data") or {}
                trends = payload.get("trends") or []
                if not trends:
                    return None

                # Find target day's bars and exact previous day's close if available
                day_rows: list[list[str]] = []
                prev_day_last_close: float | None = None
                for line in trends:
                    parts = line.split(",")
                    if len(parts) < 8:
                        continue
                    dt = parts[0]
                    d = dt[:10]
                    if d < date_dash:
                        prev_day_last_close = float(parts[2])
                    elif d == date_dash:
                        day_rows.append(parts)

                if not day_rows:
                    return None

                # Eastmoney's payload["preClose"] is the preClose of the earliest day in ndays=5!
                # So if date_dash is not the earliest day, prev_day_last_close is the true pre_close.
                pre_close = (
                    prev_day_last_close
                    if prev_day_last_close and prev_day_last_close > 0
                    else float(payload.get("preClose") or 0.0)
                )

                bars: list[dict[str, Any]] = []
                for parts in day_rows:
                    hhmm = parts[0][11:16]
                    o, cl, hi, lo = float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4])
                    vol, amt, avg = float(parts[5]), float(parts[6]), float(parts[7])
                    pct = round((cl - pre_close) / pre_close * 100, 2) if pre_close > 0 else 0.0
                    bars.append(
                        IntradayBar(
                            time=hhmm,
                            open=o,
                            close=cl,
                            high=hi,
                            low=lo,
                            volume=vol,
                            amount=amt,
                            avg_price=avg,
                            pct_chg=pct,
                        ).to_dict()
                    )

                return {
                    "code": code,
                    "source": "eastmoney_1m",
                    "pre_close": round(pre_close, 4),
                    "bars": bars,
                }
            except Exception:
                if attempt == 0:
                    time.sleep(0.6)
        return None

    def _fetch_intraday_tencent(
        self, code: str, date_yyyymmdd: str, fallback_pre_close: float
    ) -> dict[str, Any] | None:
        market = code_to_market(code).lower()
        symbol = f"{market}{code}"
        url = "https://web.ifzq.gtimg.cn/appstock/app/minute/query"
        try:
            r = self._session.get(url, params={"code": symbol}, timeout=self.timeout)
            r.raise_for_status()
            d = (r.json().get("data") or {}).get(symbol) or {}
            mdata = d.get("data") or {}
            if str(mdata.get("date")) != date_yyyymmdd:
                return None

            qt = (d.get("qt") or {}).get(symbol) or []
            pre_close = float(qt[4]) if len(qt) > 4 and qt[4] else fallback_pre_close
            raw_rows = mdata.get("data") or []
            if not raw_rows:
                return None

            bars: list[dict[str, Any]] = []
            prev_cum_vol = 0.0
            prev_cum_amt = 0.0
            for row in raw_rows:
                parts = row.split()
                if len(parts) < 4:
                    continue
                t_raw = parts[0]
                hhmm = f"{t_raw[:2]}:{t_raw[2:4]}"
                price = float(parts[1])
                cum_vol = float(parts[2])
                cum_amt = float(parts[3])
                vol = max(0.0, cum_vol - prev_cum_vol)
                amt = max(0.0, cum_amt - prev_cum_amt)
                prev_cum_vol = cum_vol
                prev_cum_amt = cum_amt
                avg = round(cum_amt / (cum_vol * 100), 3) if cum_vol > 0 else price
                pct = round((price - pre_close) / pre_close * 100, 2) if pre_close > 0 else 0.0
                bars.append(
                    IntradayBar(
                        time=hhmm,
                        open=price,
                        close=price,
                        high=price,
                        low=price,
                        volume=vol,
                        amount=amt,
                        avg_price=avg,
                        pct_chg=pct,
                    ).to_dict()
                )
            return {
                "code": code,
                "source": "tencent_1m",
                "pre_close": round(pre_close, 4),
                "bars": bars,
            }
        except Exception:
            return None

    def _fetch_intraday_sina_5m(
        self, code: str, date_dash: str, fallback_pre_close: float
    ) -> dict[str, Any] | None:
        market = code_to_market(code).lower()
        symbol = f"{market}{code}"
        url = "https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData"
        try:
            r = self._session.get(
                url,
                params={"symbol": symbol, "scale": "5", "ma": "no", "datalen": "1000"},
                timeout=self.timeout,
            )
            r.raise_for_status()
            rows = r.json()
            if not isinstance(rows, list):
                return None

            day_rows = []
            prev_close = fallback_pre_close
            for row in rows:
                d = str(row.get("day", ""))[:10]
                if d < date_dash:
                    prev_close = float(row.get("close") or prev_close)
                elif d == date_dash:
                    day_rows.append(row)

            if not day_rows:
                return None

            bars: list[dict[str, Any]] = []
            cum_vol = 0.0
            cum_amt = 0.0
            for row in day_rows:
                hhmm = str(row["day"])[11:16]
                o, cl = float(row["open"]), float(row["close"])
                hi, lo = float(row["high"]), float(row["low"])
                vol = float(row.get("volume") or 0.0) / 100.0  # shares -> hands
                amt = float(row.get("amount") or (cl * vol * 100))
                cum_vol += vol
                cum_amt += amt
                avg = round(cum_amt / (cum_vol * 100), 3) if cum_vol > 0 else cl
                pct = round((cl - prev_close) / prev_close * 100, 2) if prev_close > 0 else 0.0
                bars.append(
                    IntradayBar(
                        time=hhmm,
                        open=o,
                        close=cl,
                        high=hi,
                        low=lo,
                        volume=vol,
                        amount=amt,
                        avg_price=avg,
                        pct_chg=pct,
                    ).to_dict()
                )
            return {
                "code": code,
                "source": "sina_5m",
                "pre_close": round(prev_close, 4),
                "bars": bars,
            }
        except Exception:
            return None

    def fetch_batch_details(
        self,
        stocks: list[tuple[str, float]],
        date_yyyymmdd: str,
        fetch_intraday: bool = True,
        fetch_concepts: bool = True,
    ) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        """Concurrently fetch concepts and intraday bars for a list of (code, fallback_pre_close)."""
        concepts_map: dict[str, dict[str, Any]] = {}
        intraday_map: dict[str, dict[str, Any]] = {}

        def _worker(item: tuple[str, float]) -> tuple[str, dict[str, Any], dict[str, Any]]:
            code, pre_close = item
            c_data = self.fetch_stock_concepts(code, date_yyyymmdd) if fetch_concepts else {}
            i_data = (
                self.fetch_stock_intraday(code, date_yyyymmdd, pre_close)
                if fetch_intraday
                else {"code": code, "source": "none", "pre_close": pre_close, "bars": []}
            )
            return code, c_data, i_data

        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futures = [pool.submit(_worker, item) for item in stocks]
            for fut in as_completed(futures):
                code, c_data, i_data = fut.result()
                concepts_map[code] = c_data
                intraday_map[code] = i_data

        return concepts_map, intraday_map
