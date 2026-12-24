"""
Central Asset Configuration for SILVER-FILTER-PRIORITY (XAGUSD / Silver / نقره).

All Kalshi series tickers and strike formats were verified directly against Kalshi Trade API v2:
- Daily Series (`DAILY_SERIES_TICKER`): `KXSILVERD` ("Silver daily", Pyth - Silver 2 decimals,
  $0.25 T-strike step, e.g. `-T42`, `-T42.25`, `-T42.50`, `-T42.75`, `strike_type="greater"`).
- Weekly Series (`WEEKLY_SERIES_TICKER`): `KXSILVERW` ("Silver Weekly Price",
  $1.00 T-strike step, e.g. `-T41.99`, `-T42.99`, `strike_type="greater"`).
"""
from __future__ import annotations

import math
from typing import Iterable, Optional, Tuple

ASSET_CODE: str = "XAGUSD"
ASSET_NAME_FA: str = "نقره"
ASSET_NAME_EN: str = "Silver"

SERVICE_CODE: str = "SILVER-FILTER-PRIORITY"
SERVICE_TITLE: str = "Silver Filter Priority"
SERVICE_SLUG: str = "silver-filter-priority"

DEFAULT_PROFILE_ID: str = "silver"
DEFAULT_PROFILE_NAME: str = "SILVER (XAGUSD · 94 Cols)"

# Verified Official Kalshi Trade API v2 Silver Series Tickers
DAILY_SERIES_TICKER: str = "KXSILVERD"
WEEKLY_SERIES_TICKER: str = "KXSILVERW"
ALLOWED_SERIES_PREFIXES: Tuple[str, ...] = (DAILY_SERIES_TICKER, WEEKLY_SERIES_TICKER)
FORBIDDEN_FOREIGN_SERIES_PREFIXES: Tuple[str, ...] = ("KXGOLD", "KXGOLDD", "KXGOLDW")

# Price & Strike Precision (strictly 2 decimal places; float strikes are NEVER rounded to int)
PRICE_DECIMALS: int = 2
STRIKE_STEP_USD: float = 0.25
WEEKLY_STRIKE_STEP_USD: float = 1.00

# Silver USD Price Sanity Validation Bounds ($0.50 .. $500.00/oz)
MIN_VALID_PRICE_USD: float = 0.50
MAX_VALID_PRICE_USD: float = 500.00

# Silver-Scaled Live Ladder Implied Move ($) & 14-Day ATR Fallback Bounds (2 decimal places)
DEFAULT_LIVE_IMPLIED_MOVE_USD: float = 0.65
MIN_LIVE_IMPLIED_MOVE_USD: float = 0.15
MAX_LIVE_IMPLIED_MOVE_USD: float = 5.00

DEFAULT_ATR_14D_USD: float = 0.65
MIN_ATR_14D_USD: float = 0.15
MAX_ATR_14D_USD: float = 5.00

# Empty Google Sheet URL by default so Gold sheet is never synced accidentally
DEFAULT_GOOGLE_SHEET_URL: str = ""
DEFAULT_SHEET_TAB: str = ""

# Export filenames, Auth cookie, and Kalshi client_order_id namespace
EXPORT_XLSX_FILENAME: str = "silver_filter_priority_export.xlsx"
DAILY_REPORTS_XLSX_PREFIX: str = "silver_daily_position_reports"
AUTH_COOKIE_NAME: str = "silver_fp_auth"
CLIENT_ORDER_ID_PREFIX: str = "sfp"
FORBIDDEN_FOREIGN_CLIENT_ORDER_ID_PREFIXES: Tuple[str, ...] = ("gfp",)


def is_forbidden_foreign_client_order_id(client_order_id: Optional[str]) -> bool:
    """Return True if `client_order_id` belongs to a foreign service (e.g. Gold `gfp` / `gfp-*`)."""
    cid = str(client_order_id or "").strip().lower()
    if not cid:
        return False
    for forbidden in FORBIDDEN_FOREIGN_CLIENT_ORDER_ID_PREFIXES:
        fb = forbidden.lower()
        if cid == fb or cid.startswith(f"{fb}-") or cid.startswith(fb):
            return True
    return False


def normalize_and_assert_silver_client_order_id(
    client_order_id: Optional[str],
    fallback_suffix: str,
) -> str:
    """
    Guarantee 100% of Silver Kalshi orders carry the dedicated `sfp` prefix and
    explicitly block any foreign `gfp` / `gfp-*` `client_order_id`.
    """
    raw = str(client_order_id or "").strip()
    if is_forbidden_foreign_client_order_id(raw):
        raise ValueError(
            f"ایزولاسیون اکانت مشترک کالشی: شناسه سفارش '{raw}' متعلق به پیشوند سرویس طلا (gfp) است و در سرویس نقره مسدود شد."
        )
    if not raw:
        return f"{CLIENT_ORDER_ID_PREFIX}-{fallback_suffix}"
    low = raw.lower()
    pref = CLIENT_ORDER_ID_PREFIX.lower()
    if low == pref or low.startswith(f"{pref}-"):
        return raw
    return f"{CLIENT_ORDER_ID_PREFIX}-{raw}"


def round_asset_price(value: float) -> float:
    """Round any Silver price, strike, or settlement projection to 2 decimal places."""
    return round(float(value), PRICE_DECIMALS)


def validate_silver_price(value: Optional[float]) -> Optional[float]:
    """
    Validate that a parsed Silver USD price is finite and lies within Silver scale
    `[MIN_VALID_PRICE_USD, MAX_VALID_PRICE_USD]`, rounded to `PRICE_DECIMALS` (2 decimals).
    Returns `None` when absent or outside valid bounds.
    """
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    if v < MIN_VALID_PRICE_USD or v > MAX_VALID_PRICE_USD:
        return None
    return round(v, PRICE_DECIMALS)


def is_silver_series_ticker(
    ticker: Optional[str],
    extra_allowed_prefixes: Optional[Iterable[str]] = None,
) -> bool:
    """
    Strict shared-Kalshi-account isolation predicate:
    Returns `True` ONLY when `ticker` (series, event, or market ticker) belongs to the Silver
    series (`KXSILVERD` / `KXSILVERW` or an explicitly configured non-Gold Silver series) and
    explicitly rejects `KXGOLDD` / `KXGOLDW` or any other asset in a shared Kalshi account.
    """
    t = str(ticker or "").strip().upper()
    if not t:
        return False
    for forbidden in FORBIDDEN_FOREIGN_SERIES_PREFIXES:
        if t == forbidden or t.startswith(f"{forbidden}-") or t.startswith(forbidden):
            return False

    prefixes = list(ALLOWED_SERIES_PREFIXES)
    if extra_allowed_prefixes:
        for pref in extra_allowed_prefixes:
            clean_p = str(pref or "").strip().upper()
            if clean_p and not any(
                clean_p == fb or clean_p.startswith(f"{fb}-") or clean_p.startswith(fb)
                for fb in FORBIDDEN_FOREIGN_SERIES_PREFIXES
            ):
                if clean_p not in prefixes:
                    prefixes.append(clean_p)

    for pref in prefixes:
        if t == pref or t.startswith(f"{pref}-"):
            return True
    return False


def assert_silver_ticker_isolation(
    ticker: Optional[str],
    extra_allowed_prefixes: Optional[Iterable[str]] = None,
) -> None:
    """
    Raise `ValueError` if an order placement or cancellation targets any non-Silver ticker
    (such as `KXGOLDD` / `KXGOLDW`), guaranteeing 100% zero cross-asset interference on a shared Kalshi account.
    """
    if not is_silver_series_ticker(ticker, extra_allowed_prefixes=extra_allowed_prefixes):
        raise ValueError(
            f"ایزولاسیون اکانت مشترک کالشی: تیکر '{ticker}' متعلق به سری نقره ({DAILY_SERIES_TICKER}/{WEEKLY_SERIES_TICKER}) نیست "
            "و هرگونه عملیات سفارش روی مارکت‌های دیگر (مانند طلا) مطلقاً مسدود است."
        )
