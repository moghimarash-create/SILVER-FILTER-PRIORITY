"""Read-only Google Sheets sync, XLSX/CSV upload parser, and atomic Parquet writer."""
from __future__ import annotations

import base64
import csv
import datetime
import io
import json
import os
import re
import urllib.parse
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import httpx
import openpyxl
import pyarrow as pa
import pyarrow.parquet as pq

from .asset_config import (
    MAX_VALID_PRICE_USD,
    MIN_VALID_PRICE_USD,
    PRICE_DECIMALS,
    validate_silver_price,
)
from .schema import COLUMNS_94, clean_numeric_value, normalize_date_str

READONLY_SHEETS_SCOPE = "https://www.googleapis.com/auth/spreadsheets.readonly"


def parse_spreadsheet_id_and_gid(url_or_id: str, explicit_gid: Optional[str] = None) -> Tuple[str, Optional[str]]:
    """Extract spreadsheet_id and optional gid from a Google Sheets URL or bare ID."""
    raw = (url_or_id or "").strip()
    if not raw:
        raise ValueError("آدرس یا شناسه Google Sheet خالی است.")
    m_id = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", raw)
    spreadsheet_id = m_id.group(1) if m_id else raw.split("/")[0].split("?")[0]

    gid = explicit_gid
    if not gid:
        m_gid = re.search(r"[?#&]gid=(\d+)", raw)
        if m_gid:
            gid = m_gid.group(1)
    return spreadsheet_id, gid


def _load_service_account_dict(raw_env: str) -> dict:
    """Parse GOOGLE_SERVICE_ACCOUNT_JSON from either raw JSON string or Base64 string."""
    txt = raw_env.strip()
    if txt.startswith("{"):
        return json.loads(txt)
    # Try Base64 decoding (handling missing padding safely)
    padded = txt + ("=" * ((4 - len(txt) % 4) % 4))
    decoded = base64.b64decode(padded).decode("utf-8")
    return json.loads(decoded)


def fetch_google_sheet_readonly(
    spreadsheet_url_or_id: str,
    sheet_tab: str,
    gid: Optional[str] = None,
    timeout_sec: float = 45.0,
) -> Tuple[List[List[str]], str]:
    """
    Strictly Read-Only fetch of a Google Sheet tab as 2D list of FORMATTED_STRING values.
    Order of attempts:
      1. GOOGLE_SERVICE_ACCOUNT_JSON (raw JSON or Base64) with spreadsheets.readonly scope
      2. GOOGLE_API_KEY (if set) with valueRenderOption=FORMATTED_STRING
      3. Public read-only CSV export fallback (gviz / export?format=csv)
    Never performs any write/mutation against Google Sheets.
    """
    spreadsheet_id, resolved_gid = parse_spreadsheet_id_and_gid(spreadsheet_url_or_id, gid)
    tab_name = (sheet_tab or "").strip()
    if not tab_name:
        raise ValueError("نام تب شیت (Sheet Tab Name) الزامی است.")

    errors: List[str] = []
    encoded_range = urllib.parse.quote(f"'{tab_name}'!A1:CP", safe="")
    sheets_api_url = (
        f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}/values/"
        f"{encoded_range}?valueRenderOption=FORMATTED_STRING"
    )

    # 1. Service Account Read-Only Auth
    sa_env = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    if sa_env:
        try:
            from google.auth.transport.requests import Request as GoogleAuthRequest
            from google.oauth2 import service_account

            sa_info = _load_service_account_dict(sa_env)
            creds = service_account.Credentials.from_service_account_info(
                sa_info,
                scopes=[READONLY_SHEETS_SCOPE],
            )
            creds.refresh(GoogleAuthRequest())
            with httpx.Client(timeout=timeout_sec) as client:
                resp = client.get(
                    sheets_api_url,
                    headers={"Authorization": f"Bearer {creds.token}"},
                )
            if resp.status_code == 200:
                payload = resp.json()
                values = payload.get("values", [])
                if not values:
                    raise ValueError(f"تب '{tab_name}' در Google Sheet خالی است.")
                return [[str(cell) for cell in row] for row in values], "service_account_readonly"
            errors.append(f"ServiceAccount HTTP {resp.status_code}: {resp.text[:200]}")
        except Exception as exc:
            errors.append(f"ServiceAccount error: {exc}")

    # 2. Optional GOOGLE_API_KEY Read-Only Auth
    api_key = os.environ.get("GOOGLE_API_KEY", "").strip()
    if api_key:
        try:
            with httpx.Client(timeout=timeout_sec) as client:
                resp = client.get(f"{sheets_api_url}&key={urllib.parse.quote(api_key)}")
            if resp.status_code == 200:
                values = resp.json().get("values", [])
                if values:
                    return [[str(cell) for cell in row] for row in values], "api_key_readonly"
            errors.append(f"APIKey HTTP {resp.status_code}")
        except Exception as exc:
            errors.append(f"APIKey error: {exc}")

    # 3. Safe Public Read-Only CSV Fallback (no login redirect accepted)
    csv_urls = [
        f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/gviz/tq?tqx=out:csv&sheet={urllib.parse.quote(tab_name)}",
    ]
    if resolved_gid:
        csv_urls.insert(
            0,
            f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=csv&gid={urllib.parse.quote(str(resolved_gid))}",
        )

    with httpx.Client(timeout=timeout_sec, follow_redirects=True) as client:
        for url in csv_urls:
            try:
                resp = client.get(url)
                ctype = resp.headers.get("content-type", "").lower()
                final_url = str(resp.url)
                body_head = resp.text[:300].lstrip().lower()
                if (
                    resp.status_code == 200
                    and "accounts.google.com" not in final_url
                    and "text/html" not in ctype
                    and not body_head.startswith("<!doctype")
                    and not body_head.startswith("<html")
                ):
                    parsed = parse_csv_text(resp.text)
                    if len(parsed) >= 2:
                        return parsed, "public_csv_readonly"
                else:
                    errors.append(f"Public CSV unavailable (private sheet or redirect, HTTP {resp.status_code})")
            except Exception as exc:
                errors.append(f"Public CSV fallback error: {exc}")

    hint = (
        "شیت منبع خصوصی (Private) است و متغیر محیطی GOOGLE_SERVICE_ACCOUNT_JSON تنظیم نشده یا دسترسی Read-Only به شیت ندارد. "
        "لطفاً GOOGLE_SERVICE_ACCOUNT_JSON را روی سرور تنظیم کنید یا فایل .xlsx شیت را مستقیماً از دکمه «آپلود اکسل» بارگذاری نمایید."
    )
    detail = " | ".join(errors) if errors else "No credentials"
    raise RuntimeError(f"{hint} ({detail})")


def parse_csv_text(text: str) -> List[List[str]]:
    """Parse CSV text preserving all cell strings verbatim (no float/int coercion)."""
    cleaned = text.lstrip("\ufeff")
    reader = csv.reader(io.StringIO(cleaned))
    return [[cell for cell in row] for row in reader if any(c.strip() for c in row) or len(row) >= 10]


def _format_openpyxl_cell(val: object, col_idx_0based: int, number_format: Optional[str] = None) -> str:
    """Convert an openpyxl cell value to a faithful formatted string preserving 0100, +-+, etc."""
    if val is None:
        return ""
    if isinstance(val, str):
        return val.strip("\r\n")
    if isinstance(val, bool):
        return "TRUE" if val else "FALSE"
    if isinstance(val, (datetime.datetime, datetime.date)):
        if col_idx_0based == 1:  # Column B (DATE M/D/YYYY)
            return f"{val.month}/{val.day}/{val.year}"
        return val.strftime("%Y-%m-%d")
    if isinstance(val, int):
        if col_idx_0based == 18:  # GEO-FIG (S): ensure 4-digit binary code keeps leading zeros
            return f"{val:04d}"
        if number_format and "0000" in number_format:
            return f"{val:04d}"
        return str(val)
    if isinstance(val, float):
        if val.is_integer():
            iv = int(val)
            if col_idx_0based == 18:
                return f"{iv:04d}"
            return str(iv)
        # Preserve clean decimal representation without binary float noise
        formatted = f"{val:.6f}".rstrip("0").rstrip(".")
        return "0" if formatted in ("-0", "") else formatted
    return str(val)


def parse_xlsx_bytes(file_bytes: bytes, preferred_sheet: Optional[str] = None) -> Tuple[List[List[str]], str]:
    """Read an uploaded .xlsx workbook into a 2D list of strings, choosing preferred_sheet or widest sheet."""
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=False)
    chosen_name = wb.sheetnames[0]
    if preferred_sheet and preferred_sheet in wb.sheetnames:
        chosen_name = preferred_sheet
    else:
        # Pick the first sheet that has ~94 columns if preferred_sheet isn't present
        best_cols = -1
        for name in wb.sheetnames:
            ws_candidate = wb[name]
            mc = ws_candidate.max_column or 0
            if mc > best_cols:
                best_cols = mc
                chosen_name = name

    ws = wb[chosen_name]
    rows_out: List[List[str]] = []
    for row in ws.iter_rows(values_only=False):
        str_row = [
            _format_openpyxl_cell(cell.value, idx, getattr(cell, "number_format", None))
            for idx, cell in enumerate(row[:94])
        ]
        # Skip completely empty trailing rows
        if not any(c.strip() for c in str_row):
            continue
        rows_out.append(str_row)
    wb.close()
    if len(rows_out) < 2:
        raise ValueError(f"فایل اکسل در تب '{chosen_name}' داده معتبری ندارد.")
    return rows_out, chosen_name


def rows_to_parquet(
    raw_rows: List[List[str]],
    dest_parquet_path: Path,
    source_label: str = "sync",
) -> Dict[str, object]:
    """
    Validate 94-column table (row 0 = headers, rows 1..N = data) and write atomic Parquet file
    with exact formatted string columns s01..s94, clean numeric columns nXX, norm_date, is_daily,
    and actual_dir_norm.
    """
    if not raw_rows or len(raw_rows) < 2:
        raise ValueError("داده ورودی باید حداقل شامل ۱ ردیف هدر و ۱ ردیف داده باشد.")

    header_row = [str(c).strip() for c in raw_rows[0]]
    while len(header_row) < 94:
        header_row.append("")
    header_row = header_row[:94]

    # Standardize blank separator headers at D (index 3), I (index 8), N (index 13)
    if not header_row[3]:
        header_row[3] = "BLANK_D"
    if not header_row[8]:
        header_row[8] = "BLANK_I"
    if not header_row[13]:
        header_row[13] = "BLANK_N"

    data_rows_raw = raw_rows[1:]
    # Filter out completely blank trailing rows
    data_rows: List[List[str]] = []
    for r in data_rows_raw:
        padded = [str(c).strip() if c is not None else "" for c in r[:94]]
        if len(padded) < 94:
            padded.extend([""] * (94 - len(padded)))
        # Keep row if at least one non-empty cell exists
        if any(cell.strip() for cell in padded):
            # Preserve exact GEO-FIG 4-digit leading zero if digits <= 4 and purely 0/1
            geo_raw = padded[18].strip()
            if geo_raw and len(geo_raw) < 4 and all(ch in ("0", "1") for ch in geo_raw):
                padded[18] = geo_raw.zfill(4)
            data_rows.append(padded)

    num_rows_in = len(data_rows)
    if num_rows_in == 0:
        raise ValueError("هیچ ردیف داده‌ای پس از هدر یافت نشد.")

    from .weekly_aggregator import enrich_rows_with_raw_sum_weekly

    enriched_rows, enriched_meta = enrich_rows_with_raw_sum_weekly(data_rows)
    num_rows = len(enriched_rows)

    row_orders: List[int] = list(range(1, num_rows + 1))
    norm_dates: List[str] = []
    is_daily_list: List[bool] = []
    is_weekly_list: List[bool] = []
    week_start_dates: List[str] = []
    week_end_dates: List[str] = []
    trading_days_counts: List[int] = []
    actual_dir_list: List[str] = []

    str_cols_data: List[List[str]] = [[] for _ in range(94)]
    num_cols_data: Dict[str, List[Optional[float]]] = {
        spec.num_col: [] for spec in COLUMNS_94 if spec.has_numeric
    }

    daily_count = 0
    settled_count = 0
    pending_count = 0
    up_count = 0
    down_count = 0

    weekly_count = 0
    weekly_settled_count = 0
    weekly_pending_count = 0
    weekly_up_count = 0
    weekly_down_count = 0
    valid_price_cells = 0
    out_of_range_price_cells = 0

    for r, meta in zip(enriched_rows, enriched_meta):
        is_daily = bool(meta["is_daily"])
        is_weekly = bool(meta["is_weekly"])
        nd = str(meta["norm_date"] or "")
        act_dir = str(meta["actual_dir_norm"] or "")

        is_daily_list.append(is_daily)
        is_weekly_list.append(is_weekly)
        norm_dates.append(nd)
        week_start_dates.append(str(meta["week_start_date"] or nd))
        week_end_dates.append(str(meta["week_end_date"] or nd))
        trading_days_counts.append(int(meta["trading_days_count"] or (1 if is_daily else 0)))
        actual_dir_list.append(act_dir)

        if is_daily:
            daily_count += 1
            if act_dir == "UP":
                settled_count += 1
                up_count += 1
            elif act_dir == "DOWN":
                settled_count += 1
                down_count += 1
            elif act_dir == "PENDING":
                pending_count += 1
        elif is_weekly:
            weekly_count += 1
            if act_dir == "UP":
                weekly_settled_count += 1
                weekly_up_count += 1
            elif act_dir == "DOWN":
                weekly_settled_count += 1
                weekly_down_count += 1
            elif act_dir == "PENDING":
                weekly_pending_count += 1

        for idx_0, spec in enumerate(COLUMNS_94):
            val_str = r[idx_0]
            str_cols_data[idx_0].append(val_str)
            if spec.has_numeric:
                raw_num = clean_numeric_value(val_str)
                if idx_0 in (88, 89):  # Open_Price (CJ=89), Close_Price (CK=90)
                    if raw_num is None:
                        num_cols_data[spec.num_col].append(None)
                    else:
                        valid_p = validate_silver_price(raw_num)
                        if valid_p is None:
                            out_of_range_price_cells += 1
                            num_cols_data[spec.num_col].append(None)
                        else:
                            valid_price_cells += 1
                            num_cols_data[spec.num_col].append(valid_p)
                elif idx_0 in (2, 90):  # DAILY PRIC (C=3), Price_Change (CL=91)
                    num_cols_data[spec.num_col].append(
                        round(raw_num, PRICE_DECIMALS) if raw_num is not None else None
                    )
                else:
                    num_cols_data[spec.num_col].append(raw_num)

    if out_of_range_price_cells > 0 and valid_price_cells == 0:
        raise ValueError(
            f"مقادیر قیمت باز/بسته شدن خارج از مقیاس معتبر نقره (${MIN_VALID_PRICE_USD:.2f} تا ${MAX_VALID_PRICE_USD:.2f}) هستند؛ "
            "لطفاً اطمینان حاصل کنید که فایل اکسل نقره (XAGUSD) و نه دارایی دیگری بارگذاری شده است."
        )

    arrays: List[pa.Array] = [
        pa.array(row_orders, type=pa.int32()),
        pa.array(norm_dates, type=pa.string()),
        pa.array(is_daily_list, type=pa.bool_()),
        pa.array(is_weekly_list, type=pa.bool_()),
        pa.array(week_start_dates, type=pa.string()),
        pa.array(week_end_dates, type=pa.string()),
        pa.array(trading_days_counts, type=pa.int32()),
        pa.array(actual_dir_list, type=pa.string()),
    ]
    field_names: List[str] = [
        "row_order",
        "norm_date",
        "is_daily",
        "is_weekly",
        "week_start_date",
        "week_end_date",
        "trading_days_count",
        "actual_dir_norm",
    ]

    for idx_0, spec in enumerate(COLUMNS_94):
        field_names.append(spec.str_col)
        arrays.append(pa.array(str_cols_data[idx_0], type=pa.string()))
        if spec.has_numeric:
            field_names.append(spec.num_col)
            arrays.append(pa.array(num_cols_data[spec.num_col], type=pa.float64()))

    table = pa.Table.from_arrays(arrays, names=field_names)

    dest_parquet_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest_parquet_path.with_suffix(".parquet.tmp")
    pq.write_table(table, tmp_path, compression="zstd")
    os.replace(tmp_path, dest_parquet_path)

    valid_dates = [d for d, daily in zip(norm_dates, is_daily_list) if daily and d]
    return {
        "source": source_label,
        "parquet_path": str(dest_parquet_path),
        "total_rows": num_rows,
        "daily_rows": daily_count,
        "weekly_monthly_rows": num_rows - daily_count,
        "weekly_rows": weekly_count,
        "weekly_settled_rows": weekly_settled_count,
        "weekly_up_rows": weekly_up_count,
        "weekly_down_rows": weekly_down_count,
        "weekly_pending_rows": weekly_pending_count,
        "settled_rows": settled_count,
        "up_rows": up_count,
        "down_rows": down_count,
        "pending_rows": pending_count,
        "min_date": min(valid_dates) if valid_dates else None,
        "max_date": max(valid_dates) if valid_dates else None,
        "synced_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
