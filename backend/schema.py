"""Authoritative 94-Column Schema (A=1 to CP=94) and value normalizers for SILVER-FILTER-PRIORITY."""
from __future__ import annotations

import datetime
import math
import re
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional

from .asset_config import (
    ASSET_CODE,
    ASSET_NAME_FA,
    MAX_VALID_PRICE_USD,
    MIN_VALID_PRICE_USD,
    PRICE_DECIMALS,
    validate_silver_price,
)


def index_to_excel_letter(idx_1based: int) -> str:
    """Convert 1-based column index (1..94) to Excel column letter (A..CP)."""
    result = ""
    n = idx_1based
    while n > 0:
        n, rem = divmod(n - 1, 26)
        result = chr(65 + rem) + result
    return result


@dataclass(frozen=True)
class ColumnSpec:
    index: int               # 1..94
    excel_letter: str        # A..CP
    col_key: str             # Unique API key (e.g. 'DAY', 'DATE_B', 'Date', 'GEO-FIG', ...)
    name: str                # Exact canonical column name ('DAY', 'DATE', ..., 'Twin_Result')
    persian_label: str       # Concise Persian subtitle for RTL UI
    group_id: int            # 1..7 (7 canonical schema groups)
    group_title: str         # Group Persian title
    drawer_id: int           # 1..6 (6 modular workbench drawers)
    drawer_title: str        # Drawer Persian title
    kind: str                # 'categorical' | 'numeric' | 'discrete_numeric' | 'date' | 'blank'
    has_numeric: bool        # Whether n{index:02d} numeric companion column is populated
    is_outcome: bool         # True for Group 7 settlement/price columns (CJ..CP)
    scanner_eligible: bool   # Eligible for 80%+ Auto-Rule Scanner
    collinear_group: Optional[str] = None  # Prevents trivial collinear duplicates in Auto-Rule Scanner

    @property
    def str_col(self) -> str:
        return f"s{self.index:02d}"

    @property
    def num_col(self) -> str:
        return f"n{self.index:02d}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["str_col"] = self.str_col
        d["num_col"] = self.num_col if self.has_numeric else None
        return d


GROUP_TITLES: Dict[int, str] = {
    1: "گروه ۱: شیت اول Narrow Daily و رمل (A–S)",
    2: "گروه ۲: تقویم و حاکمان ۱۷:۰۰ نیویورک (T–AB)",
    3: "گروه ۳: عناصر غالب و قفل قطبیت ۵×۵ (AC–AQ)",
    4: "گروه ۴: فاز سه‌کاناله B/C/D و اسپرد دلار/نقره (AR–AZ)",
    5: "گروه ۵: ماتریس برهم‌کنش ۴حالته و زوایا (BA–BQ)",
    6: "گروه ۶: سیارات سریع/بیرونی و قدرت نجومی (BR–CI)",
    7: "گروه ۷: خروجی، قیمت و نتیجه تسویه ۱۷:۰۰ NY (CJ–CP)",
}

DRAWER_TITLES: Dict[int, str] = {
    1: "کشوی ۱ · Narrow Daily، عناصر پایه و شکل رمل (A تا S)",
    2: "کشوی ۲ · تقویم و حاکمان ساعت ۱۷:۰۰ نیویورک (T تا AB)",
    3: "کشوی ۳ · امتیاز عناصر غالب و قفل قطبیت ۵×۵ (AC تا AQ)",
    4: "کشوی ۴ · فاز سه‌کاناله B/C/D و رژیم اسپرد دلار/نقره (AR تا AZ)",
    5: "کشوی ۵ · ماتریس برهم‌کنش ۴حالته و زوایای سخت/نرم (BA تا BQ)",
    6: "کشوی ۶ · سیارات سریع/بیرونی، قدرت نجومی و قیمت تسویه (BR تا CP)",
}

# Raw tuple definitions:
# (index, col_key, name, persian_label, group_id, drawer_id, kind, has_numeric, is_outcome, scanner_eligible, collinear_group)
_RAW_SPECS = [
    # Group 1: A..S (1..19)
    (1, "DAY", "DAY", "روز هفته / نوع ردیف", 1, 1, "categorical", False, False, True, "weekday_alias"),
    (2, "DATE_B", "DATE", "تاریخ خام شیت اول", 1, 1, "date", False, False, False, None),
    (3, "DAILY PRIC", "DAILY PRIC", "تغییر قیمت روزانه (شیت ۱)", 1, 1, "numeric", True, True, False, None),
    (4, "BLANK_D", "BLANK_D", "جداکننده خالی D", 1, 1, "blank", False, False, False, None),
    (5, "ELE-P-1", "ELE-P-1", "عنصر P-1 (آتش)", 1, 1, "discrete_numeric", True, False, True, None),
    (6, "ELE-P-2", "ELE-P-2", "عنصر P-2 (هوا)", 1, 1, "discrete_numeric", True, False, True, None),
    (7, "ELE-P-3", "ELE-P-3", "عنصر P-3 (آب)", 1, 1, "discrete_numeric", True, False, True, None),
    (8, "ELE-P-4", "ELE-P-4", "عنصر P-4 (خاک)", 1, 1, "discrete_numeric", True, False, True, None),
    (9, "BLANK_I", "BLANK_I", "جداکننده خالی I", 1, 1, "blank", False, False, False, None),
    (10, "ELE-FINAL-1", "ELE-FINAL-1", "عنصر نهایی ۱ (آتش)", 1, 1, "discrete_numeric", True, False, True, None),
    (11, "ELE-FINAL-2", "ELE-FINAL-2", "عنصر نهایی ۲ (هوا)", 1, 1, "discrete_numeric", True, False, True, None),
    (12, "ELE-FINAL-3", "ELE-FINAL-3", "عنصر نهایی ۳ (آب)", 1, 1, "discrete_numeric", True, False, True, None),
    (13, "ELE-FINAL-4", "ELE-FINAL-4", "عنصر نهایی ۴ (خاک)", 1, 1, "discrete_numeric", True, False, True, None),
    (14, "BLANK_N", "BLANK_N", "جداکننده خالی N", 1, 1, "blank", False, False, False, None),
    (15, "ELE-PRIM-1", "ELE-PRIM-1", "عنصر اولیه ۱ (آتش)", 1, 1, "discrete_numeric", True, False, True, None),
    (16, "ELE-PRIM-2", "ELE-PRIM-2", "عنصر اولیه ۲ (هوا)", 1, 1, "discrete_numeric", True, False, True, None),
    (17, "ELE-PRIM-3", "ELE-PRIM-3", "عنصر اولیه ۳ (آب)", 1, 1, "discrete_numeric", True, False, True, None),
    (18, "ELE-PRIM-4", "ELE-PRIM-4", "عنصر اولیه ۴ (خاک)", 1, 1, "discrete_numeric", True, False, True, None),
    (19, "GEO-FIG", "GEO-FIG", "کد ۴رقمی شکل رمل", 1, 1, "categorical", False, False, True, None),

    # Group 2: T..AB (20..28)
    (20, "Row", "Row", "شماره ردیف", 2, 2, "numeric", True, False, False, None),
    (21, "Date", "Date", "تاریخ استاندارد (YYYY-MM-DD)", 2, 2, "date", False, False, False, None),
    (22, "Weekday", "Weekday", "روز هفته (۳حرفی)", 2, 2, "categorical", False, False, True, "weekday_alias"),
    (23, "Is_Same_Weekday", "Is_Same_Weekday", "هم‌نامی روز هفته", 2, 2, "categorical", False, False, False, None),
    (24, "Day_Ruler", "Day_Ruler", "حاکم روز", 2, 2, "categorical", False, False, True, "weekday_alias"),
    (25, "Hour17_Ruler", "Hour17_Ruler", "حاکم ساعت ۱۷:۰۰ NY", 2, 2, "categorical", False, False, True, None),
    (26, "Ruler_Elem", "Ruler_Elem", "عنصر حاکم ساعت", 2, 2, "categorical", False, False, True, None),
    (27, "Ruler_Polarity", "Ruler_Polarity", "قطبیت حاکم", 2, 2, "categorical", False, False, True, None),
    (28, "Ruler_Sync", "Ruler_Sync", "همگامی حاکم روز و ساعت", 2, 2, "categorical", True, False, True, None),

    # Group 3: AC..AQ (29..43)
    (29, "Fire_Score", "Fire_Score", "امتیاز آتش", 3, 3, "numeric", True, False, False, None),
    (30, "Earth_Score", "Earth_Score", "امتیاز خاک", 3, 3, "numeric", True, False, False, None),
    (31, "Air_Score", "Air_Score", "امتیاز هوا", 3, 3, "numeric", True, False, False, None),
    (32, "Water_Score", "Water_Score", "امتیاز آب", 3, 3, "numeric", True, False, False, None),
    (33, "Fire_Count", "Fire_Count", "تعداد آتش", 3, 3, "discrete_numeric", True, False, True, None),
    (34, "Earth_Count", "Earth_Count", "تعداد خاک", 3, 3, "discrete_numeric", True, False, True, None),
    (35, "Air_Count", "Air_Count", "تعداد هوا", 3, 3, "discrete_numeric", True, False, True, None),
    (36, "Water_Count", "Water_Count", "تعداد آب", 3, 3, "discrete_numeric", True, False, True, None),
    (37, "Dom_Elem_1", "Dom_Elem_1", "عنصر غالب اول", 3, 3, "categorical", False, False, True, "dom_elem_pair"),
    (38, "Dom_Elem_2", "Dom_Elem_2", "عنصر غالب دوم", 3, 3, "categorical", False, False, True, "dom_elem_pair"),
    (39, "Elem_Pair", "Elem_Pair", "جفت عنصر غالب", 3, 3, "categorical", False, False, True, "dom_elem_pair"),
    (40, "Yang_Score", "Yang_Score", "امتیاز یانگ (+)", 3, 3, "numeric", True, False, False, None),
    (41, "Yin_Score", "Yin_Score", "امتیاز یین (-)", 3, 3, "numeric", True, False, False, None),
    (42, "Net_Polarity", "Net_Polarity", "خالص قطبیت", 3, 3, "numeric", True, False, False, None),
    (43, "Polarity_Lock", "Polarity_Lock", "وضعیت قفل قطبیت", 3, 3, "categorical", False, False, True, None),

    # Group 4: AR..AZ (44..52)
    (44, "Channel_B_Score", "Channel_B_Score", "امتیاز کانال B", 4, 4, "numeric", True, False, False, None),
    (45, "Channel_B_Sign", "Channel_B_Sign", "علامت کانال B", 4, 4, "categorical", False, False, True, "bcd_sign"),
    (46, "Channel_C_Score", "Channel_C_Score", "امتیاز کانال C", 4, 4, "numeric", True, False, False, None),
    (47, "Channel_C_Sign", "Channel_C_Sign", "علامت کانال C", 4, 4, "categorical", False, False, True, "bcd_sign"),
    (48, "Channel_D_Score", "Channel_D_Score", "امتیاز کانال D", 4, 4, "numeric", True, False, False, None),
    (49, "Channel_D_Sign", "Channel_D_Sign", "علامت کانال D", 4, 4, "categorical", False, False, True, "bcd_sign"),
    (50, "BCD_Phase", "BCD_Phase", "فاز سه‌کاناله BCD", 4, 4, "categorical", False, False, True, "bcd_sign"),
    (51, "Spread_C_vs_B", "Spread_C_vs_B", "اسپرد کانال C به B", 4, 4, "numeric", True, False, False, None),
    (52, "Spread_Regime", "Spread_Regime", "رژیم اسپرد دلار/دارایی", 4, 4, "categorical", False, False, True, None),

    # Group 5: BA..BQ (53..69)
    (53, "Same_Count", "Same_Count", "تعداد هم‌عنصر", 5, 5, "discrete_numeric", True, False, True, None),
    (54, "Friend_Count", "Friend_Count", "تعداد دوست", 5, 5, "discrete_numeric", True, False, True, None),
    (55, "Neutral_Count", "Neutral_Count", "تعداد خنثی", 5, 5, "discrete_numeric", True, False, True, None),
    (56, "Opposite_Count", "Opposite_Count", "تعداد متضاد", 5, 5, "discrete_numeric", True, False, True, None),
    (57, "Same_Weight", "Same_Weight", "وزن هم‌عنصر", 5, 5, "numeric", True, False, False, None),
    (58, "Friend_Weight", "Friend_Weight", "وزن دوست", 5, 5, "numeric", True, False, False, None),
    (59, "Neutral_Weight", "Neutral_Weight", "وزن خنثی", 5, 5, "numeric", True, False, False, None),
    (60, "Opposite_Weight", "Opposite_Weight", "وزن متضاد", 5, 5, "numeric", True, False, False, None),
    (61, "Same_Pct", "Same_Pct", "درصد هم‌عنصر", 5, 5, "numeric", True, False, False, None),
    (62, "Friend_Pct", "Friend_Pct", "درصد دوست", 5, 5, "numeric", True, False, False, None),
    (63, "Opposite_Pct", "Opposite_Pct", "درصد متضاد", 5, 5, "numeric", True, False, False, None),
    (64, "Harmony_Ratio", "Harmony_Ratio", "نسبت هارمونی", 5, 5, "numeric", True, False, False, None),
    (65, "Interaction_Regime", "Interaction_Regime", "رژیم برهم‌کنش", 5, 5, "categorical", False, False, True, None),
    (66, "Hard_Aspect_Count", "Hard_Aspect_Count", "تعداد زوایای سخت", 5, 5, "discrete_numeric", True, False, True, None),
    (67, "Soft_Aspect_Count", "Soft_Aspect_Count", "تعداد زوایای نرم", 5, 5, "discrete_numeric", True, False, True, None),
    (68, "Hard_Aspect_Pct", "Hard_Aspect_Pct", "درصد زوایای سخت", 5, 5, "numeric", True, False, False, None),
    (69, "Hard_Soft_Regime", "Hard_Soft_Regime", "رژیم زوایای سخت/نرم", 5, 5, "categorical", False, False, True, None),

    # Group 6: BR..CI (70..87)
    (70, "Fast5_Yang", "Fast5_Yang", "یانگ ۵ سیاره سریع", 6, 6, "numeric", True, False, False, None),
    (71, "Fast5_Yin", "Fast5_Yin", "یین ۵ سیاره سریع", 6, 6, "numeric", True, False, False, None),
    (72, "Fast5_Net", "Fast5_Net", "خالص ۵ سیاره سریع", 6, 6, "numeric", True, False, False, None),
    (73, "Fast5_Polarity", "Fast5_Polarity", "قطبیت ۵ سیاره سریع", 6, 6, "categorical", False, False, True, None),
    (74, "Fast5_Dom_Elem", "Fast5_Dom_Elem", "عنصر غالب ۵ سیاره سریع", 6, 6, "categorical", False, False, True, None),
    (75, "Outer5_Net", "Outer5_Net", "خالص ۵ سیاره بیرونی", 6, 6, "numeric", True, False, False, None),
    (76, "Outer5_Polarity", "Outer5_Polarity", "قطبیت ۵ سیاره بیرونی", 6, 6, "categorical", False, False, True, None),
    (77, "Fast_Outer_Sync", "Fast_Outer_Sync", "همگامی سریع و بیرونی", 6, 6, "categorical", False, False, True, None),
    (78, "Sun_Pol", "Sun_Pol", "قطبیت خورشید", 6, 6, "categorical", False, False, True, None),
    (79, "Moon_Pol", "Moon_Pol", "قطبیت ماه", 6, 6, "categorical", False, False, True, None),
    (80, "Mercury_Pol", "Mercury_Pol", "قطبیت عطارد", 6, 6, "categorical", False, False, True, None),
    (81, "Venus_Pol", "Venus_Pol", "قطبیت زهره", 6, 6, "categorical", False, False, True, None),
    (82, "Mars_Pol", "Mars_Pol", "قطبیت مریخ", 6, 6, "categorical", False, False, True, None),
    (83, "Retro_Count", "Retro_Count", "تعداد سیارات برگشتی", 6, 6, "discrete_numeric", True, False, True, None),
    (84, "Velocity_Regime", "Velocity_Regime", "رژیم سرعت سیارات", 6, 6, "categorical", False, False, True, None),
    (85, "Astro_Power_Raw", "Astro_Power_Raw", "قدرت نجومی خام", 6, 6, "numeric", True, False, False, None),
    (86, "Astro_Power_Pct", "Astro_Power_Pct", "صدک قدرت نجومی", 6, 6, "numeric", True, False, False, None),
    (87, "Astro_Power_Tier", "Astro_Power_Tier", "سطح قدرت نجومی", 6, 6, "categorical", False, False, True, None),

    # Group 7: CJ..CP (88..94) — placed in Drawer 6 outcome sub-section for full 94-col access
    (88, "Match_Score_Pct", "Match_Score_Pct", "درصد تطابق جفت", 7, 6, "numeric", True, True, False, None),
    (89, "Open_Price", "Open_Price", "قیمت باز شدن (17:00 NY)", 7, 6, "numeric", True, True, False, None),
    (90, "Close_Price", "Close_Price", "قیمت بسته شدن (17:00 NY)", 7, 6, "numeric", True, True, False, None),
    (91, "Price_Change", "Price_Change", "تغییر دلاری قیمت", 7, 6, "numeric", True, True, False, None),
    (92, "Return_Pct", "Return_Pct", "درصد بازده روزانه", 7, 6, "numeric", True, True, False, None),
    (93, "Actual_Dir", "Actual_Dir", "جهت واقعی تسویه", 7, 6, "categorical", False, True, False, None),
    (94, "Twin_Result", "Twin_Result", "نتیجه دوقلو", 7, 6, "categorical", False, True, False, None),
]

COLUMNS_94: List[ColumnSpec] = [
    ColumnSpec(
        index=idx,
        excel_letter=index_to_excel_letter(idx),
        col_key=col_key,
        name=name,
        persian_label=persian_label,
        group_id=group_id,
        group_title=GROUP_TITLES[group_id],
        drawer_id=drawer_id,
        drawer_title=DRAWER_TITLES[drawer_id],
        kind=kind,
        has_numeric=has_numeric,
        is_outcome=is_outcome,
        scanner_eligible=scanner_eligible,
        collinear_group=collinear_group,
    )
    for (
        idx,
        col_key,
        name,
        persian_label,
        group_id,
        drawer_id,
        kind,
        has_numeric,
        is_outcome,
        scanner_eligible,
        collinear_group,
    ) in _RAW_SPECS
]

assert len(COLUMNS_94) == 94, f"Expected 94 columns, got {len(COLUMNS_94)}"
assert COLUMNS_94[0].excel_letter == "A" and COLUMNS_94[-1].excel_letter == "CP"

# Lookup maps: exact col_key, exact name (case-sensitive so 'DATE' -> col 2, 'Date' -> col 21),
# Excel letter ('A'..'CP'), and 's01'..'s94'
BY_INDEX: Dict[int, ColumnSpec] = {c.index: c for c in COLUMNS_94}
BY_KEY: Dict[str, ColumnSpec] = {}
for _c in COLUMNS_94:
    BY_KEY[_c.col_key] = _c
    BY_KEY[_c.name] = _c
    BY_KEY[_c.excel_letter] = _c
    BY_KEY[_c.str_col] = _c
    BY_KEY[f"col_{_c.index}"] = _c

# Short aliases matching GOLD-FORMULA-PRIORITY reference labels
for _short, _canonical in [
    ("PRIM-1", "ELE-PRIM-1"),
    ("PRIM-2", "ELE-PRIM-2"),
    ("PRIM-3", "ELE-PRIM-3"),
    ("PRIM-4", "ELE-PRIM-4"),
    ("FINAL-1", "ELE-FINAL-1"),
    ("FINAL-2", "ELE-FINAL-2"),
    ("FINAL-3", "ELE-FINAL-3"),
    ("FINAL-4", "ELE-FINAL-4"),
]:
    BY_KEY[_short] = BY_KEY[_canonical]

CORE_3X3_COLUMNS: List[str] = [
    "ELE-PRIM-1",
    "ELE-PRIM-2",
    "ELE-PRIM-3",
    "ELE-PRIM-4",
    "ELE-FINAL-1",
    "ELE-FINAL-2",
    "ELE-FINAL-3",
    "ELE-FINAL-4",
    "GEO-FIG",
]

# Default key columns shown in compact Excel Grid mode before switching to "All 94 Columns"
KEY_GRID_COLUMNS: List[str] = [
    "DATE_B",
    "Date",
    "DAY",
    "Weekday",
    "Close_Price",
    "Open_Price",
    "Price_Change",
    "Return_Pct",
    "Actual_Dir",
    "ELE-PRIM-1",
    "ELE-PRIM-2",
    "ELE-PRIM-3",
    "ELE-PRIM-4",
    "ELE-FINAL-1",
    "ELE-FINAL-2",
    "ELE-FINAL-3",
    "ELE-FINAL-4",
    "GEO-FIG",
    "BCD_Phase",
    "Elem_Pair",
    "Polarity_Lock",
    "Spread_C_vs_B",
    "Harmony_Ratio",
    "Astro_Power_Pct",
]


def resolve_column(identifier: str | int) -> ColumnSpec:
    """Resolve any column reference (col_key, header name, Excel letter A..CP, or 1..94 index)."""
    if isinstance(identifier, int):
        if identifier in BY_INDEX:
            return BY_INDEX[identifier]
        raise KeyError(f"Column index out of range (1..94): {identifier}")
    ident = str(identifier).strip()
    if ident in BY_KEY:
        return BY_KEY[ident]
    if ident.isdigit() and int(ident) in BY_INDEX:
        return BY_INDEX[int(ident)]
    ident_upper = ident.upper()
    if ident_upper == "DATE":
        return BY_INDEX[21]
    if ident_upper in BY_KEY:
        return BY_KEY[ident_upper]
    for c in COLUMNS_94:
        if c.col_key.upper() == ident_upper or c.name.upper() == ident_upper or c.excel_letter == ident_upper:
            return c
    raise KeyError(f"Unknown column identifier: {identifier}")


_CLEAN_NUM_RE = re.compile(r"[\$,%\s\u200c\u00a0]")
_ELEM_WORD_RE = re.compile(r"\b(?:FIRE|AIR|WATER|EARTH)\b", re.IGNORECASE)


def clean_numeric_value(raw: Optional[str]) -> Optional[float]:
    """Parse formatted string into clean float (stripping $, commas, +, %, FIRE/AIR/WATER/EARTH) or None."""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s or s.upper() in ("N/A", "NA", "NULL", "NONE", "-", "—", "#N/A", "#VALUE!", "PENDING"):
        return None
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1]
    s = s.replace("−", "-").replace("–", "-")
    s = _ELEM_WORD_RE.sub("", s)
    s = _CLEAN_NUM_RE.sub("", s)
    if s.startswith("+"):
        s = s[1:]
    if not s or s in ("-", "."):
        return None
    try:
        val = float(s)
        if math.isnan(val) or math.isinf(val):
            return None
        return val
    except ValueError:
        return None


def normalize_date_str(col_u_val: Optional[str], col_b_val: Optional[str]) -> str:
    """Normalize primary Date (col U, YYYY-MM-DD) with fallback to col B (M/D/YYYY or similar)."""
    for candidate in (col_u_val, col_b_val):
        if not candidate:
            continue
        s = str(candidate).strip()
        if not s or s.upper() in ("N/A", "NA", "WEEKLY", "MONTHLY"):
            continue
        # Already YYYY-MM-DD
        if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
            return s
        # YYYY/M/D or YYYY-M-D
        m_iso = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})", s)
        if m_iso:
            y, mo, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
            return f"{y:04d}-{mo:02d}-{d:02d}"
        # M/D/YYYY or M-D-YYYY
        m_us = re.match(r"^(\d{1,2})[-/](\d{1,2})[-/](\d{4})", s)
        if m_us:
            mo, d, y = int(m_us.group(1)), int(m_us.group(2)), int(m_us.group(3))
            if 1 <= mo <= 12 and 1 <= d <= 31:
                return f"{y:04d}-{mo:02d}-{d:02d}"
            elif 1 <= d <= 12 and 1 <= mo <= 31:
                return f"{y:04d}-{d:02d}-{mo:02d}"
        # ISO datetime fallback
        try:
            dt = datetime.datetime.fromisoformat(s.split(" ")[0])
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""
