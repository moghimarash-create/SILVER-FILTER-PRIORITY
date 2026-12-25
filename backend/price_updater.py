"""
Autonomous Daily 17:00 America/New_York Silver (`SI=F`) Price Sync Engine for SILVER-FILTER-PRIORITY.

100% Mathematical & Structural Parity with ASTRO-DATA-PIPELINE (`price_feed.py` + `resonance/engine.py` + `step4_decan_builder.py`):
- Strictly preserves all 87 non-price columns (`DAY`, `DATE`, `ELE-P`, `ELE-FINAL`, `ELE-PRIM`, 4-digit `GEO-FIG`,
  Chaldean rulers, 74/70/144 gematria `Channel_B/C/D_Score`, `BCD_Phase`, `Astro_Power_*`, etc.) on `/app/data`.
- Keeps `auto_sync_sheets = False` untouched.
- Settles daily `17:00 America/New_York` (`17:05 ET` cutoff) candles where:
    * `Open_Price` = `Close_Price` of the previous settled trading day (`round(..., 4)` formatted cleanly).
    * `Close_Price` = `17:00 America/New_York` session close (or latest close of an early-close holiday session such as Dec 24).
    * `Price_Change` = `DAILY PRIC` = `round(Close_Price - Open_Price, 4)` formatted cleanly without trailing zero noise.
    * `Return_Pct` = `round((Price_Change / abs(Open_Price)) * 100.0, 3)` formatted cleanly.
    * `Actual_Dir` = `'UP'` if `Price_Change >= 0` else `'DOWN'`.
- Handles full market holidays with zero trading candle (such as Dec 25 Christmas Day or Jan 1 New Year's Day)
  strictly AFTER `17:05 America/New_York` passes on that date: prunes the no-candle `PENDING` placeholder row
  (matching historical settled holiday weeks `2025-12-25`, `2026-01-01`, `2026-04-03`, etc.) and updates the
  week's `WEEKLY` row (`4D` rollup + exact `DAILY PRIC` sum across the week's settled trading days).
"""
from __future__ import annotations

import datetime
import json
import math
import os
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq

from .asset_config import validate_silver_price
from .engine import DuckDBEngine
from .ingestion import rows_to_parquet
from .schema import COLUMNS_94, clean_numeric_value, normalize_date_str
from .smart_narrowing import SmartNarrowingEngine
from .storage import StorageManager

NY_TZ = ZoneInfo("America/New_York")
DEFAULT_YAHOO_SYMBOL = "SI=F"
SI_PRICE_DECIMALS = 4
RETURN_PCT_DECIMALS = 3
SCHEDULED_SYNC_SLOTS_ET: Tuple[str, ...] = ("17:05", "17:20", "18:00")

CandleMap = Dict[datetime.date, Dict[str, Any]]
CandleFetcherFn = Callable[[datetime.date, datetime.date, datetime.datetime], Tuple[str, CandleMap]]


def format_price_cell(val: float, decimals: int = SI_PRICE_DECIMALS) -> int | float:
    """Format float identically to ASTRO-DATA-PIPELINE `price_feed.format_price_cell` (no trailing `.0` noise)."""
    rv = round(float(val), decimals)
    if abs(rv) < 1e-12:
        return 0
    return int(rv) if rv == int(rv) else rv


def format_price_str(val: float, decimals: int = SI_PRICE_DECIMALS) -> str:
    return str(format_price_cell(val, decimals))


def resolve_1700_ny_settled_cutoff(
    now_utc: Optional[datetime.datetime] = None,
) -> Tuple[datetime.date, datetime.date]:
    """
    Return `(settled_cutoff_date, active_ny_session_date)` under the `17:00 America/New_York`
    (`17:05 ET` grace) closed-candle rule, 100% verbatim with ASTRO-DATA-PIPELINE.
    """
    now = now_utc or datetime.datetime.now(datetime.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=datetime.timezone.utc)
    ny_now = now.astimezone(NY_TZ)
    if (ny_now.hour, ny_now.minute) >= (17, 5):
        settled_cutoff = ny_now.date()
        active_ny = ny_now.date() + datetime.timedelta(days=1)
    else:
        settled_cutoff = ny_now.date() - datetime.timedelta(days=1)
        active_ny = ny_now.date()
    return settled_cutoff, active_ny


def _easter_sunday(year: int) -> datetime.date:
    """Anonymous Gregorian algorithm for Easter Sunday (to identify Good Friday CME full closure)."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l_val = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_val) // 451
    month = (h + l_val - 7 * m + 114) // 31
    day = ((h + l_val - 7 * m + 114) % 31) + 1
    return datetime.date(year, month, day)


def _nth_weekday_of_month(year: int, month: int, weekday: int, n: int) -> datetime.date:
    first = datetime.date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + datetime.timedelta(days=offset + 7 * (n - 1))


def _last_weekday_of_month(year: int, month: int, weekday: int) -> datetime.date:
    if month == 12:
        nxt = datetime.date(year + 1, 1, 1)
    else:
        nxt = datetime.date(year, month + 1, 1)
    last = nxt - datetime.timedelta(days=1)
    offset = (last.weekday() - weekday) % 7
    return last - datetime.timedelta(days=offset)


def _observed_fixed_holiday(year: int, month: int, day: int) -> Set[datetime.date]:
    actual = datetime.date(year, month, day)
    out = {actual}
    if actual.weekday() == 5:  # Saturday -> Friday observed
        out.add(actual - datetime.timedelta(days=1))
    elif actual.weekday() == 6:  # Sunday -> Monday observed
        out.add(actual + datetime.timedelta(days=1))
    return out


def is_us_cme_holiday_candidate(dt: datetime.date) -> bool:
    """
    Return True if `dt` is a standard US / CME holiday date (Christmas, New Year's, Good Friday,
    MLK Day, Presidents Day, Memorial Day, Juneteenth, Independence Day, Labor Day, Thanksgiving).
    Note: A holiday date is ONLY pruned if Yahoo Finance ALSO confirms ZERO `SI=F` trading bars for `dt`!
    (If CME trades an abbreviated Globex session like Thanksgiving 2026-11-26, Yahoo has bars and it settles normally.)
    """
    y = dt.year
    candidates: Set[datetime.date] = set()
    candidates |= _observed_fixed_holiday(y, 1, 1)  # New Year's Day
    if dt.month == 12 and dt.day == 31 and datetime.date(y + 1, 1, 1).weekday() == 5:
        candidates.add(datetime.date(y, 12, 31))
    candidates |= _observed_fixed_holiday(y, 12, 25)  # Christmas Day
    candidates |= _observed_fixed_holiday(y, 6, 19)  # Juneteenth
    candidates |= _observed_fixed_holiday(y, 7, 4)  # Independence Day
    candidates.add(_easter_sunday(y) - datetime.timedelta(days=2))  # Good Friday
    candidates.add(_nth_weekday_of_month(y, 1, 0, 3))  # MLK Jr. Day (3rd Mon Jan)
    candidates.add(_nth_weekday_of_month(y, 2, 0, 3))  # Presidents Day (3rd Mon Feb)
    candidates.add(_last_weekday_of_month(y, 5, 0))  # Memorial Day (Last Mon May)
    candidates.add(_nth_weekday_of_month(y, 9, 0, 1))  # Labor Day (1st Mon Sep)
    candidates.add(_nth_weekday_of_month(y, 11, 3, 4))  # Thanksgiving (4th Thu Nov)
    return dt in candidates


def _iso_week_key(iso_date: str) -> Tuple[int, int]:
    dt = datetime.date.fromisoformat(iso_date)
    iso_y, iso_w, _ = dt.isocalendar()
    return (iso_y, iso_w)


def _atomic_write_json(target_path: Path, data: Any) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_name: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(target_path.parent),
            prefix=f".{target_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tf:
            tmp_name = tf.name
            json.dump(data, tf, ensure_ascii=False, indent=2)
            tf.flush()
            os.fsync(tf.fileno())
        os.replace(tmp_name, target_path)
    except Exception:
        if tmp_name and os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
        raise


def _http_get_yahoo_json(path_and_query: str, timeout: int = 20) -> Any:
    hosts = ("https://query1.finance.yahoo.com", "https://query2.finance.yahoo.com")
    last_exc: Optional[Exception] = None
    for attempt in range(1, 4):
        host = hosts[(attempt - 1) % len(hosts)]
        url = f"{host}{path_and_query}"
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (SILVER-FILTER-PRIORITY/1.0)",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(1.0 * attempt)
                continue
            raise
        except Exception as exc:
            last_exc = exc
            if attempt < 3:
                time.sleep(0.8 * attempt)
                continue
            raise
    if last_exc:
        raise last_exc
    return None


def fetch_yahoo_si_1700_ny_candles(
    start_date: datetime.date,
    end_date: datetime.date,
    now_utc: Optional[datetime.datetime] = None,
    *,
    symbol: str = DEFAULT_YAHOO_SYMBOL,
    decimals: int = SI_PRICE_DECIMALS,
) -> Tuple[str, CandleMap]:
    """
    Fetch `SI=F` daily OHLC + exact `17:00 America/New_York -> 17:00 America/New_York` 1h sessions
    up to `end_date`, 100% matching ASTRO-DATA-PIPELINE `fetch_market_1700_ny_ohlc`.
    """
    if end_date < start_date:
        return f"Yahoo Finance ({symbol} · 17:00 America/New_York Session)", {}

    sym_enc = urllib.request.quote(symbol.strip().upper(), safe="")
    query_start = start_date - datetime.timedelta(days=10)
    p1 = int(
        datetime.datetime(query_start.year, query_start.month, query_start.day, tzinfo=datetime.timezone.utc).timestamp()
    ) - 86400
    p2 = int(
        datetime.datetime(end_date.year, end_date.month, end_date.day, tzinfo=datetime.timezone.utc).timestamp()
    ) + 2 * 86400

    merged: CandleMap = {}

    # 1. Yahoo 1d raw candles with session close-to-close diff (`use_session_close_diff = True` for `SI=F`)
    raw_daily: CandleMap = {}
    try:
        payload_1d = _http_get_yahoo_json(f"/v8/finance/chart/{sym_enc}?period1={p1}&period2={p2}&interval=1d")
        res_1d_list = ((payload_1d or {}).get("chart") or {}).get("result") or []
        if res_1d_list:
            res_1d = res_1d_list[0]
            ts_1d = res_1d.get("timestamp") or []
            q_1d = ((res_1d.get("indicators") or {}).get("quote") or [{}])[0]
            opens_1d = q_1d.get("open") or []
            highs_1d = q_1d.get("high") or []
            lows_1d = q_1d.get("low") or []
            closes_1d = q_1d.get("close") or []
            for idx, ts in enumerate(ts_1d):
                op = opens_1d[idx] if idx < len(opens_1d) else None
                cl = closes_1d[idx] if idx < len(closes_1d) else None
                if op is None or cl is None:
                    continue
                op_f, cl_f = float(op), float(cl)
                if not (math.isfinite(op_f) and math.isfinite(cl_f)):
                    continue
                hi_f = float(highs_1d[idx]) if idx < len(highs_1d) and highs_1d[idx] is not None else max(op_f, cl_f)
                lo_f = float(lows_1d[idx]) if idx < len(lows_1d) and lows_1d[idx] is not None else min(op_f, cl_f)
                dt_c = datetime.datetime.fromtimestamp(int(ts), datetime.timezone.utc).date()
                if query_start <= dt_c <= end_date:
                    raw_daily[dt_c] = {
                        "open": round(op_f, decimals),
                        "high": round(hi_f, decimals),
                        "low": round(lo_f, decimals),
                        "close": round(cl_f, decimals),
                    }

        d_keys = sorted(raw_daily.keys())
        for i, dt_k in enumerate(d_keys):
            if dt_k.weekday() >= 5:
                continue
            cur_b = raw_daily[dt_k]
            prev_cl = float(raw_daily[d_keys[i - 1]]["close"]) if i > 0 else float(cur_b["open"])
            op_v = round(prev_cl, decimals)
            cl_v = round(float(cur_b["close"]), decimals)
            ch_v = round(cl_v - op_v, decimals)
            if start_date - datetime.timedelta(days=7) <= dt_k <= end_date:
                merged[dt_k] = {
                    "isoDate": dt_k.isoformat(),
                    "open": op_v,
                    "high": round(max(float(cur_b["high"]), op_v, cl_v), decimals),
                    "low": round(min(float(cur_b["low"]), op_v, cl_v), decimals),
                    "close": cl_v,
                    "change": ch_v,
                    "source": "yahoo_1d",
                }
    except Exception:
        pass

    # 2. Yahoo 1h candles aggregated into exact `17:00 America/New_York -> 17:00 America/New_York` sessions
    ref_now = now_utc or datetime.datetime.now(datetime.timezone.utc)
    age_days = max(7, min(60, (ref_now.date() - start_date).days + 8))
    payload_1h = _http_get_yahoo_json(f"/v8/finance/chart/{sym_enc}?interval=1h&range={age_days}d")
    res_1h_list = ((payload_1h or {}).get("chart") or {}).get("result") or []
    if res_1h_list:
        res_1h = res_1h_list[0]
        ts_1h = res_1h.get("timestamp") or []
        q_1h = ((res_1h.get("indicators") or {}).get("quote") or [{}])[0]
        opens_1h = q_1h.get("open") or []
        highs_1h = q_1h.get("high") or []
        lows_1h = q_1h.get("low") or []
        closes_1h = q_1h.get("close") or []

        sess_bars: Dict[datetime.date, List[Tuple[float, float, float, float]]] = {}
        for idx, ts in enumerate(ts_1h):
            cl = closes_1h[idx] if idx < len(closes_1h) else None
            if cl is None or not math.isfinite(float(cl)):
                continue
            cl_f = float(cl)
            op_f = (
                float(opens_1h[idx])
                if idx < len(opens_1h) and opens_1h[idx] is not None and math.isfinite(float(opens_1h[idx]))
                else cl_f
            )
            hi_f = (
                float(highs_1h[idx])
                if idx < len(highs_1h) and highs_1h[idx] is not None and math.isfinite(float(highs_1h[idx]))
                else max(op_f, cl_f)
            )
            lo_f = (
                float(lows_1h[idx])
                if idx < len(lows_1h) and lows_1h[idx] is not None and math.isfinite(float(lows_1h[idx]))
                else min(op_f, cl_f)
            )
            dt_ny = datetime.datetime.fromtimestamp(int(ts), tz=datetime.timezone.utc).astimezone(NY_TZ)
            s_date = dt_ny.date() if dt_ny.hour < 17 else (dt_ny.date() + datetime.timedelta(days=1))
            sess_bars.setdefault(s_date, []).append((op_f, hi_f, lo_f, cl_f))

        sdates = sorted(sess_bars.keys())
        for i, sd in enumerate(sdates):
            if sd.weekday() >= 5:
                continue
            bars = sess_bars[sd]
            cl_v = round(bars[-1][3], decimals)
            prev_cl = round(sess_bars[sdates[i - 1]][-1][3], decimals) if i > 0 else round(bars[0][0], decimals)
            hi_v = round(max(b[1] for b in bars), decimals)
            lo_v = round(min(b[2] for b in bars), decimals)
            ch_v = round(cl_v - prev_cl, decimals)
            if start_date - datetime.timedelta(days=7) <= sd <= end_date:
                merged[sd] = {
                    "isoDate": sd.isoformat(),
                    "open": prev_cl,
                    "high": hi_v,
                    "low": lo_v,
                    "close": cl_v,
                    "change": ch_v,
                    "bars_count": len(bars),
                    "source": "yahoo_1h_1700_ny",
                }

    if not merged:
        raise RuntimeError(f"هیچ کندل معتبری از Yahoo Finance برای نماد {symbol} دریافت نشد.")
    return f"Yahoo Finance ({symbol} · 17:00 America/New_York Session)", merged


class SilverPriceUpdater:
    """
    Surgical In-Place Daily `SI=F` 17:00 America/New_York Price Updater for `/app/data/datasets/silver.parquet`.
    Never alters any astronomical, decan, 4-digit `GEO-FIG`, or 74/70/144 gematria columns.
    """

    def __init__(
        self,
        storage: StorageManager,
        engine: DuckDBEngine,
        smart_engine: SmartNarrowingEngine,
        *,
        yahoo_symbol: str = DEFAULT_YAHOO_SYMBOL,
        candle_fetcher: Optional[CandleFetcherFn] = None,
    ) -> None:
        self.storage = storage
        self.engine = engine
        self.smart_engine = smart_engine
        self.yahoo_symbol = yahoo_symbol
        self._candle_fetcher = candle_fetcher
        self.status_file = self.storage.data_dir / "price_sync_status.json"
        self._lock = threading.RLock()
        self._fired_slots: Set[Tuple[str, str]] = set()
        self._last_auto_catchup_ts: float = 0.0

    @staticmethod
    def _format_et(dt_utc: datetime.datetime) -> str:
        ny = dt_utc.astimezone(NY_TZ)
        tz_abbr = ny.tzname() or "ET"
        return f"{ny.strftime('%Y-%m-%d %H:%M:%S')} {tz_abbr}"

    def _load_saved_status(self) -> Dict[str, Any]:
        if not self.status_file.exists():
            return {}
        try:
            with open(self.status_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def get_status(
        self,
        profile_id: Optional[str] = None,
        now_utc: Optional[datetime.datetime] = None,
    ) -> Dict[str, Any]:
        dt_now = now_utc or datetime.datetime.now(datetime.timezone.utc)
        settled_cutoff, active_ny = resolve_1700_ny_settled_cutoff(dt_now)
        saved = self._load_saved_status()

        last_settled_date: Optional[str] = saved.get("last_settled_date")
        first_pending_date: Optional[str] = saved.get("first_pending_date")
        settled_rows: Optional[int] = saved.get("settled_rows")
        pending_rows: Optional[int] = saved.get("pending_rows")
        has_dataset = False

        try:
            state = self.storage.load_profiles_state()
            pid = profile_id or state["active_profile_id"]
            pq_path = self.storage.parquet_path(pid)
            if pq_path.exists():
                has_dataset = True
                audit = self.engine.get_dataset_audit(pid, pq_path)
                last_settled_date = audit.get("last_settled_date") or audit.get("latest_settled_date")
                first_pending_date = audit.get("first_pending_date")
                settled_rows = audit.get("settled_rows")
                pending_rows = audit.get("pending_rows")
        except Exception:
            pass

        needs_settlement = bool(
            has_dataset
            and first_pending_date
            and first_pending_date <= settled_cutoff.isoformat()
        )

        last_err = saved.get("last_error")
        last_sync_et_val = saved.get("last_success_et") or saved.get("last_attempt_et")
        last_sync_utc_val = saved.get("last_success_utc") or saved.get("last_attempt_utc")
        latest_close_val = saved.get("latest_close_price")
        last_status_val = "ERROR" if last_err else ("OK" if last_sync_utc_val else "READY")

        return {
            "ok": True,
            "symbol": self.yahoo_symbol,
            "yahoo_symbol": self.yahoo_symbol,
            "session_close_rule": "17:00 America/New_York",
            "auto_enabled": True,
            "auto_schedule_enabled": True,
            "schedule_et": list(SCHEDULED_SYNC_SLOTS_ET),
            "scheduled_times_et": list(SCHEDULED_SYNC_SLOTS_ET),
            "pre_autopilot_sync": True,
            "pre_autopilot_sync_enabled": True,
            "auto_sync_sheets": False,
            "has_dataset": has_dataset,
            "now_utc": dt_now.isoformat(),
            "now_et": self._format_et(dt_now),
            "settled_cutoff_date": settled_cutoff.isoformat(),
            "active_ny_session_date": active_ny.isoformat(),
            "needs_settlement": needs_settlement,
            "last_settled_date": last_settled_date,
            "last_settled_close": format_price_str(float(latest_close_val)) if latest_close_val is not None else None,
            "first_pending_date": first_pending_date,
            "settled_rows": settled_rows,
            "pending_rows": pending_rows,
            "settled_daily_count": settled_rows,
            "pending_daily_count": pending_rows,
            "latest_open_price": saved.get("latest_open_price"),
            "latest_close_price": latest_close_val,
            "latest_price_change": saved.get("latest_price_change"),
            "latest_actual_dir": saved.get("latest_actual_dir"),
            "last_attempt_utc": saved.get("last_attempt_utc"),
            "last_attempt_et": saved.get("last_attempt_et"),
            "last_success_utc": saved.get("last_success_utc"),
            "last_success_et": saved.get("last_success_et"),
            "last_sync_utc": last_sync_utc_val,
            "last_sync_et": last_sync_et_val,
            "last_trigger": saved.get("last_trigger"),
            "last_feed_source": saved.get("last_feed_source"),
            "last_status": last_status_val,
            "last_message": str(saved.get("last_message") or ""),
            "newly_settled_dates": saved.get("newly_settled_dates") or [],
            "pruned_holiday_dates": saved.get("pruned_holiday_dates") or [],
            "last_newly_settled_dates": saved.get("newly_settled_dates") or [],
            "last_pruned_holiday_dates": saved.get("pruned_holiday_dates") or [],
            "last_error": last_err,
        }

    def sync_prices(
        self,
        *,
        profile_id: Optional[str] = None,
        now_utc: Optional[datetime.datetime] = None,
        trigger: str = "MANUAL",
    ) -> Dict[str, Any]:
        """
        Synchronize settled `17:00 America/New_York` `SI=F` daily & `WEEKLY` price cells in-place
        on `/app/data/datasets/silver.parquet` without touching any non-price column.
        """
        with self._lock:
            dt_now = now_utc or datetime.datetime.now(datetime.timezone.utc)
            if dt_now.tzinfo is None:
                dt_now = dt_now.replace(tzinfo=datetime.timezone.utc)
            ny_now = dt_now.astimezone(NY_TZ)
            now_iso = dt_now.isoformat()
            now_et = self._format_et(dt_now)
            settled_cutoff, _ = resolve_1700_ny_settled_cutoff(dt_now)

            state = self.storage.load_profiles_state()
            pid = profile_id or state["active_profile_id"]
            prof = self.storage.get_profile(pid)
            pq_path = self.storage.parquet_path(prof["id"])

            if not pq_path.exists():
                msg = "دیتابیس نقره هنوز خالی است؛ ابتدا فایل اکسل ۹۴ ستونی نقره (.xlsx) را بارگذاری نمایید."
                return {
                    "ok": True,
                    "synced": False,
                    "updated": False,
                    "reason": "dataset_empty",
                    "message": msg,
                    "newly_settled_dates": [],
                    "pruned_holiday_dates": [],
                    "status": self.get_status(prof["id"], now_utc=dt_now),
                }

            try:
                tbl = pq.read_table(pq_path, columns=[c.str_col for c in COLUMNS_94])
                cols_py = [tbl[c.str_col].to_pylist() for c in COLUMNS_94]
                num_rows = tbl.num_rows
                header_94 = [c.name for c in COLUMNS_94]
                data_rows: List[List[str]] = [
                    [str(cols_py[c_i][r_i] or "") for c_i in range(94)]
                    for r_i in range(num_rows)
                ]

                # Locate unsettled PENDING daily rows <= settled_cutoff and latest prior settled Close_Price
                pending_due_dates: List[datetime.date] = []
                last_settled_close: Optional[float] = None
                last_settled_open: Optional[float] = None
                last_settled_chg: Optional[float] = None
                last_settled_dir: Optional[str] = None
                last_settled_iso: Optional[str] = None

                for row in data_rows:
                    day_tag = row[0].strip().upper()
                    if day_tag in ("WEEKLY", "MONTHLY", ""):
                        continue
                    nd = normalize_date_str(row[20], row[1])
                    if not nd:
                        continue
                    act_dir = row[92].strip().upper()
                    if act_dir in ("UP", "DOWN"):
                        cl_num = clean_numeric_value(row[89])
                        if cl_num is not None and cl_num > 0:
                            last_settled_close = cl_num
                            last_settled_open = clean_numeric_value(row[88])
                            last_settled_chg = clean_numeric_value(row[90])
                            last_settled_dir = act_dir
                            last_settled_iso = nd
                    elif act_dir == "PENDING":
                        try:
                            d_obj = datetime.date.fromisoformat(nd)
                        except ValueError:
                            continue
                        if d_obj <= settled_cutoff:
                            pending_due_dates.append(d_obj)

                # Also check if any already-settled week has an empty WEEKLY `DAILY PRIC` cell
                needs_weekly_daily_pric_fill = False
                cur_wk_days: List[List[str]] = []
                for row in data_rows:
                    tag = row[0].strip().upper()
                    if tag == "WEEKLY":
                        if (
                            cur_wk_days
                            and all(dr[92].strip().upper() in ("UP", "DOWN") for dr in cur_wk_days)
                            and not row[2].strip()
                        ):
                            needs_weekly_daily_pric_fill = True
                        cur_wk_days = []
                    elif tag not in ("", "MONTHLY"):
                        cur_wk_days.append(row)

                if not pending_due_dates and not needs_weekly_daily_pric_fill:
                    noop_msg = (
                        f"تمام کندل‌های نقره تا سقف تسویه ۱۷:۰۰ نیویورک "
                        f"({last_settled_iso or settled_cutoff.isoformat()}) از قبل تسویه و به‌روز هستند."
                    )
                    prev_saved = self._load_saved_status()
                    status_payload = {
                        **prev_saved,
                        "yahoo_symbol": self.yahoo_symbol,
                        "settled_cutoff_date": settled_cutoff.isoformat(),
                        "last_settled_date": last_settled_iso,
                        "latest_open_price": last_settled_open,
                        "latest_close_price": last_settled_close,
                        "latest_price_change": last_settled_chg,
                        "latest_actual_dir": last_settled_dir,
                        "last_attempt_utc": now_iso,
                        "last_attempt_et": now_et,
                        "last_success_utc": now_iso,
                        "last_success_et": now_et,
                        "last_trigger": trigger,
                        "last_message": noop_msg,
                        "last_error": None,
                    }
                    _atomic_write_json(self.status_file, status_payload)
                    audit_now = self.engine.get_dataset_audit(prof["id"], pq_path)
                    return {
                        "ok": True,
                        "synced": True,
                        "updated": False,
                        "profile_id": prof["id"],
                        "symbol": self.yahoo_symbol,
                        "trigger": trigger,
                        "settled_cutoff": settled_cutoff.isoformat(),
                        "newly_settled_count": 0,
                        "newly_settled_dates": [],
                        "newly_settled_rows": [],
                        "newly_settled_candles": [],
                        "pruned_holiday_count": 0,
                        "pruned_holiday_dates": [],
                        "latest_settled_date": last_settled_iso,
                        "latest_settled_close": format_price_str(last_settled_close) if last_settled_close is not None else None,
                        "message": noop_msg,
                        "audit": audit_now,
                        "status": self.get_status(prof["id"], now_utc=dt_now),
                    }

                feed_source = f"Yahoo Finance ({self.yahoo_symbol} · 17:00 America/New_York Session)"
                candles_map: CandleMap = {}
                if pending_due_dates:
                    min_due = min(pending_due_dates)
                    fetcher = self._candle_fetcher or (
                        lambda s_d, e_d, n_u: fetch_yahoo_si_1700_ny_candles(
                            s_d, e_d, n_u, symbol=self.yahoo_symbol, decimals=SI_PRICE_DECIMALS
                        )
                    )
                    feed_source, raw_candles_map = fetcher(min_due, settled_cutoff, dt_now)
                    candles_map = {
                        (datetime.date.fromisoformat(k) if isinstance(k, str) else k): v
                        for k, v in (raw_candles_map or {}).items()
                    }

                newly_settled_dates: List[str] = []
                newly_settled_candles: List[Dict[str, Any]] = []
                pruned_holiday_dates: List[str] = []
                pruned_weeks: Set[Tuple[int, int]] = set()
                touched_weeks: Set[Tuple[int, int]] = set()

                running_settled_close: Optional[float] = None
                filtered_rows: List[List[str]] = []

                for row in data_rows:
                    row_out = list(row)
                    day_tag = row_out[0].strip().upper()
                    if day_tag in ("WEEKLY", "MONTHLY", ""):
                        filtered_rows.append(row_out)
                        continue

                    nd = normalize_date_str(row_out[20], row_out[1])
                    if not nd:
                        filtered_rows.append(row_out)
                        continue

                    act_dir = row_out[92].strip().upper()
                    if act_dir in ("UP", "DOWN"):
                        cl_v_existing = clean_numeric_value(row_out[89])
                        if cl_v_existing is not None and cl_v_existing > 0:
                            running_settled_close = cl_v_existing
                        filtered_rows.append(row_out)
                        continue

                    if act_dir != "PENDING":
                        filtered_rows.append(row_out)
                        continue

                    try:
                        d_obj = datetime.date.fromisoformat(nd)
                    except ValueError:
                        filtered_rows.append(row_out)
                        continue

                    if d_obj > settled_cutoff:
                        filtered_rows.append(row_out)
                        continue

                    candle = candles_map.get(d_obj)
                    if candle is not None and candle.get("close") is not None:
                        cl_raw = round(float(candle["close"]), SI_PRICE_DECIMALS)
                        op_raw = (
                            round(float(running_settled_close), SI_PRICE_DECIMALS)
                            if (running_settled_close is not None and running_settled_close > 0)
                            else round(float(candle.get("open") or cl_raw), SI_PRICE_DECIMALS)
                        )
                        if validate_silver_price(op_raw) is None or validate_silver_price(cl_raw) is None:
                            raise ValueError(
                                f"قیمت دریافتی SI=F برای تاریخ {nd} خارج از بازه معتبر نقره است (Open={op_raw}, Close={cl_raw})."
                            )

                        chg_raw = round(cl_raw - op_raw, SI_PRICE_DECIMALS)
                        chg_cell = format_price_cell(chg_raw, SI_PRICE_DECIMALS)
                        chg_f = float(chg_cell)
                        ret_pct_val = round((chg_f / max(1e-6, abs(op_raw))) * 100.0, RETURN_PCT_DECIMALS)
                        ret_cell = format_price_cell(ret_pct_val, RETURN_PCT_DECIMALS)
                        dir_str = "UP" if chg_f >= 0.0 else "DOWN"

                        # Strictly mutate ONLY the 7 price/outcome cells; all 87 astro/decan/GEO-FIG/gematria cells untouched!
                        row_out[2] = str(chg_cell)
                        row_out[88] = format_price_str(op_raw, SI_PRICE_DECIMALS)
                        row_out[89] = format_price_str(cl_raw, SI_PRICE_DECIMALS)
                        row_out[90] = str(chg_cell)
                        row_out[91] = str(ret_cell)
                        row_out[92] = dir_str
                        if row_out[93].strip().upper() in ("", "PENDING"):
                            row_out[93] = "N/A"

                        running_settled_close = cl_raw
                        last_settled_iso = nd
                        last_settled_open = op_raw
                        last_settled_close = cl_raw
                        last_settled_chg = chg_f
                        last_settled_dir = dir_str

                        newly_settled_dates.append(nd)
                        newly_settled_candles.append(
                            {
                                "date": nd,
                                "open_price": op_raw,
                                "close_price": cl_raw,
                                "price_change": chg_f,
                                "return_pct": float(ret_cell),
                                "actual_dir": dir_str,
                            }
                        )
                        touched_weeks.add(_iso_week_key(nd))
                        filtered_rows.append(row_out)
                    else:
                        # No candle on `d_obj <= settled_cutoff`: verify full market holiday with zero trading bars
                        has_recent_feed_ok = bool(candles_map) and any(
                            0 < abs((d_obj - k).days) <= 10 for k in candles_map.keys()
                        )
                        has_newer_traded_day = any(k > d_obj for k in candles_map.keys())
                        close_1720_ny = datetime.datetime(
                            d_obj.year, d_obj.month, d_obj.day, 17, 20, 0, tzinfo=NY_TZ
                        )
                        is_confirmed_holiday = has_recent_feed_ok and (
                            is_us_cme_holiday_candidate(d_obj)
                            or has_newer_traded_day
                            or ny_now >= close_1720_ny
                        )
                        if is_confirmed_holiday:
                            pruned_holiday_dates.append(nd)
                            wk_k = _iso_week_key(nd)
                            pruned_weeks.add(wk_k)
                            touched_weeks.add(wk_k)
                            # Omit no-candle full-holiday placeholder row (identical to 2025-12-25, 2026-01-01, 2026-04-03)
                            continue
                        filtered_rows.append(row_out)

                # Synchronize `WEEKLY` template rows (`DAILY PRIC` exact sum + 4D rollup when a holiday was pruned)
                week_days_by_key: Dict[Tuple[int, int], List[List[str]]] = {}
                last_wk_seen: Optional[Tuple[int, int]] = None
                weekly_row_And_key: List[Tuple[List[str], Optional[Tuple[int, int]]]] = []

                for r_item in filtered_rows:
                    tag = r_item[0].strip().upper()
                    if tag not in ("WEEKLY", "MONTHLY", ""):
                        nd = normalize_date_str(r_item[20], r_item[1])
                        if nd:
                            wk_k = _iso_week_key(nd)
                            week_days_by_key.setdefault(wk_k, []).append(r_item)
                            last_wk_seen = wk_k
                        weekly_row_And_key.append((r_item, None))
                    elif tag == "WEEKLY":
                        w_nd = normalize_date_str(r_item[20], r_item[1])
                        matched_wk: Optional[Tuple[int, int]] = None
                        if w_nd:
                            cand_wk = _iso_week_key(w_nd)
                            if cand_wk in week_days_by_key:
                                matched_wk = cand_wk
                        if matched_wk is None:
                            matched_wk = last_wk_seen
                        weekly_row_And_key.append((r_item, matched_wk))
                    else:
                        weekly_row_And_key.append((r_item, None))

                weekly_updated = False
                final_data_rows: List[List[str]] = []
                for r_item, matched_wk in weekly_row_And_key:
                    if matched_wk is None:
                        final_data_rows.append(r_item)
                        continue
                    wk_days = week_days_by_key.get(matched_wk) or []
                    if not wk_days:
                        # Entire week had 0 trading days (cannot happen on 5-day calendar, safe guard)
                        continue

                    w_copy = list(r_item)
                    if matched_wk in pruned_weeks:
                        # Clear stale 5-day Group 1/2 template fields so `enrich_rows_with_raw_sum_weekly`
                        # recomputes exact 4D `DATE_B`, `ELE-P`, `ELE-FINAL`, `ELE-PRIM`, 4-bit `GEO-FIG`, and rulers
                        w_copy[1] = ""
                        for idx_clr in (4, 5, 6, 7, 9, 10, 11, 12, 14, 15, 16, 17, 18, 22, 23, 24, 25, 26, 27):
                            w_copy[idx_clr] = ""
                        weekly_updated = True

                    all_wk_settled = all(dr[92].strip().upper() in ("UP", "DOWN") for dr in wk_days)
                    if all_wk_settled:
                        day_changes = [
                            clean_numeric_value(dr[2]) if clean_numeric_value(dr[2]) is not None else (clean_numeric_value(dr[90]) or 0.0)
                            for dr in wk_days
                        ]
                        wk_sum = round(sum(float(x or 0.0) for x in day_changes), 5)
                        expected_wk_str = str(format_price_cell(wk_sum, 5))
                        if (matched_wk in touched_weeks) or (not w_copy[2].strip()):
                            if w_copy[2] != expected_wk_str:
                                w_copy[2] = expected_wk_str
                                weekly_updated = True
                    else:
                        if w_copy[2].strip() != "":
                            w_copy[2] = ""
                            weekly_updated = True

                    final_data_rows.append(w_copy)

                did_update = bool(newly_settled_dates or pruned_holiday_dates or weekly_updated)
                if did_update:
                    rows_to_parquet(
                        [header_94, *final_data_rows],
                        pq_path,
                        source_label=f"auto_price_sync:{self.yahoo_symbol}",
                    )
                    self.storage.update_profile_sync_meta(prof["id"], f"auto_price_sync:{self.yahoo_symbol}")
                    self.engine.invalidate(prof["id"])
                    self.smart_engine.invalidate(prof["id"])

                audit_after = self.engine.get_dataset_audit(prof["id"], pq_path)
                if newly_settled_candles:
                    parts = [
                        f"{c['date']} (Open={format_price_str(c['open_price'])}, Close={format_price_str(c['close_price'])}, "
                        f"Δ={c['price_change']:+.4g}, {c['actual_dir']})"
                        for c in newly_settled_candles
                    ]
                    hol_txt = (
                        f" · حذف روز تعطیل بدون کندل: {', '.join(pruned_holiday_dates)}"
                        if pruned_holiday_dates
                        else ""
                    )
                    msg = f"تسویه خودکار قیمت نقره ({self.yahoo_symbol} · 17:00 NY) انجام شد: {' | '.join(parts)}{hol_txt}."
                elif pruned_holiday_dates:
                    msg = (
                        f"روز تعطیل کامل بازار بدون کندل معاملاتی ({', '.join(pruned_holiday_dates)}) پس از ۱۷:۰۰ نیویورک "
                        "به‌روزرسانی و ردیف هفتگی همگام شد."
                    )
                else:
                    msg = (
                        f"دیتاست نقره ({self.yahoo_symbol}) تا آخرین کندل بسته‌شده ۱۷:۰۰ نیویورک "
                        f"({audit_after.get('last_settled_date') or settled_cutoff.isoformat()}) کاملاً به‌روز است."
                    )

                resolved_latest_date = audit_after.get("last_settled_date") or last_settled_iso
                status_payload = {
                    "yahoo_symbol": self.yahoo_symbol,
                    "settled_cutoff_date": settled_cutoff.isoformat(),
                    "last_settled_date": resolved_latest_date,
                    "first_pending_date": audit_after.get("first_pending_date"),
                    "settled_rows": audit_after.get("settled_rows"),
                    "pending_rows": audit_after.get("pending_rows"),
                    "latest_open_price": last_settled_open,
                    "latest_close_price": last_settled_close,
                    "latest_price_change": last_settled_chg,
                    "latest_actual_dir": last_settled_dir,
                    "last_attempt_utc": now_iso,
                    "last_attempt_et": now_et,
                    "last_success_utc": now_iso,
                    "last_success_et": now_et,
                    "last_trigger": trigger,
                    "last_feed_source": feed_source,
                    "last_message": msg,
                    "newly_settled_dates": newly_settled_dates,
                    "pruned_holiday_dates": pruned_holiday_dates,
                    "last_error": None,
                }
                _atomic_write_json(self.status_file, status_payload)

                return {
                    "ok": True,
                    "synced": True,
                    "updated": did_update,
                    "profile_id": prof["id"],
                    "symbol": self.yahoo_symbol,
                    "trigger": trigger,
                    "settled_cutoff": settled_cutoff.isoformat(),
                    "newly_settled_count": len(newly_settled_dates),
                    "newly_settled_dates": newly_settled_dates,
                    "newly_settled_rows": newly_settled_candles,
                    "newly_settled_candles": newly_settled_candles,
                    "pruned_holiday_count": len(pruned_holiday_dates),
                    "pruned_holiday_dates": pruned_holiday_dates,
                    "latest_settled_date": resolved_latest_date,
                    "latest_settled_close": format_price_str(last_settled_close) if last_settled_close is not None else None,
                    "message": msg,
                    "audit": audit_after,
                    "status": self.get_status(prof["id"], now_utc=dt_now),
                }
            except Exception as exc:
                prev_saved = self._load_saved_status()
                err_payload = {
                    **prev_saved,
                    "yahoo_symbol": self.yahoo_symbol,
                    "settled_cutoff_date": settled_cutoff.isoformat(),
                    "last_attempt_utc": now_iso,
                    "last_attempt_et": now_et,
                    "last_trigger": trigger,
                    "last_error": str(exc),
                }
                try:
                    _atomic_write_json(self.status_file, err_payload)
                except Exception:
                    pass
                raise

    def maybe_run_scheduled_or_pre_autopilot(
        self,
        *,
        now_utc: Optional[datetime.datetime] = None,
        is_pre_autopilot: bool = False,
        min_catchup_interval_sec: float = 300.0,
    ) -> Optional[Dict[str, Any]]:
        """
        Invoked on every background scheduler tick AND right before Autopilot order evaluation:
          1. Fires explicitly at/after each daily post-close ET slot (`17:05`, `17:20`, `18:00 ET`).
          2. Also catches up immediately (on startup or pre-Autopilot) whenever `first_pending_date <= settled_cutoff`,
             throttled to `min_catchup_interval_sec` if Yahoo Finance hasn't published the latest bar yet.
        """
        if os.environ.get("PYTEST_CURRENT_TEST") and self._candle_fetcher is None:
            return None
        dt_now = now_utc or datetime.datetime.now(datetime.timezone.utc)
        if dt_now.tzinfo is None:
            dt_now = dt_now.replace(tzinfo=datetime.timezone.utc)
        ny_now = dt_now.astimezone(NY_TZ)
        et_date_str = ny_now.strftime("%Y-%m-%d")
        now_hm = ny_now.strftime("%H:%M")

        due_slot: Optional[str] = None
        for slot_hm in SCHEDULED_SYNC_SLOTS_ET:
            if now_hm >= slot_hm and (et_date_str, slot_hm) not in self._fired_slots:
                # Only trigger same-day evening slots during evening hours (>= 17:05 ET)
                if ny_now.hour >= 17:
                    due_slot = slot_hm

        st = self.get_status(now_utc=dt_now)
        if not st.get("has_dataset"):
            return None

        now_mono = time.monotonic()
        needs_catchup = bool(st.get("needs_settlement"))

        if due_slot is not None:
            for slot_hm in SCHEDULED_SYNC_SLOTS_ET:
                if now_hm >= slot_hm:
                    self._fired_slots.add((et_date_str, slot_hm))
            self._last_auto_catchup_ts = now_mono
            return self.sync_prices(now_utc=dt_now, trigger=f"SCHEDULED_{due_slot.replace(':', '')}_ET")

        if needs_catchup:
            elapsed = now_mono - self._last_auto_catchup_ts
            if self._last_auto_catchup_ts == 0.0 or elapsed >= min_catchup_interval_sec:
                self._last_auto_catchup_ts = now_mono
                trig = "PRE_AUTOPILOT" if is_pre_autopilot else "AUTO_CATCHUP_1700_ET"
                return self.sync_prices(now_utc=dt_now, trigger=trig)

        return None
