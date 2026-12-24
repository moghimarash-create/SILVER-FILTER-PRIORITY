"""
100% Database-Driven Raw-Sum WEEKLY Enrichment & Aggregation Pipeline (94 Columns A..CP).

Golden Rules:
  1. Zero External Coupling & Zero Linear/Astronomical Formulas:
     Computes all 94 columns of WEEKLY rows strictly from the existing sheet WEEKLY cells
     and the raw sum (NO 5/4 holiday multipliers) of that week's actual trading days (MONDAY..FRIDAY).
  2. Group 1 Preservation (Cols A..S / 1..19):
     Every non-empty cell already present in the sheet's WEEKLY row is preserved verbatim.
     Only empty Group 1 cells (such as DATE_B or GEO-FIG 4-bit parity of weekly ELE-PRIM-1..4) are filled.
  3. Calendar & Ruler (Cols T..AB / 20..28):
     - `Date` (Col U / 21) = `week_end_date` (`YYYY-MM-DD`, typically Friday) to enforce strict Walk-Forward `Week_End_Date < Target`.
     - `Weekday` (Col V / 22) = `'WEEKLY'`.
     - `Is_Same_Weekday` (Col W / 23) = `f"{trading_days_count}D"` (e.g. `'5D'`, `'4D'`, `'3D'`).
     - `Ruler_Sync` (Col AB / 28) = exact integer count of `'SAME_POLE'` days in that week (`'0'..'5'`).
     - Ruler columns (`X..AA`), if empty in sheet, inherit from the week's settlement day (last trading day of the week).
  4. Groups 3..6 Raw Sums & Derived Regimes (Cols AC..CI / 29..87):
     - Pure integer raw sums for all `*_Count` columns (no decimals, no holiday scaling).
     - Pure algebraic raw sums for all `*_Score`, `*_Weight`, `Fast5_*`, `Outer5_Net`, `Astro_Power_Raw`.
     - Exact derived labels matching daily sheet conventions (`Dom_Elem_1/2`, `Elem_Pair`, `Polarity_Lock`,
       `Channel_B/C/D_Sign`, `BCD_Phase`, `Spread_C_vs_B`, `Spread_Regime`, `Same/Friend/Opposite_Pct`,
       `Harmony_Ratio`, `Interaction_Regime`, `Hard_Aspect_Pct`, `Hard_Soft_Regime`, `Fast5/Outer5_Polarity`,
       `Fast_Outer_Sync`, `Sun_Pol..Mars_Pol`, `Velocity_Regime`, leak-free expanding `Astro_Power_Pct`, `Astro_Power_Tier`).
  5. Group 7 Friday 17:00 ET Settlement (Cols CJ..CP / 88..94 — Aligned with Kalshi `KXSILVERW`):
     - A week is settled (`UP` or `DOWN`) IF AND ONLY IF every trading day of that week up to the last day is settled.
     - If any day in the week is `PENDING` (e.g. an in-progress week Mon..Wed settled, Thu..Fri `PENDING`),
       the week is strictly marked `PENDING`, while `Open_Price` (`Week_Open_Price`) is populated from the
       first trading day's `Open_Price` if already known (> 0)!
"""
from __future__ import annotations

import datetime
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pyarrow.parquet as pq

from .asset_config import PRICE_DECIMALS, validate_silver_price
from .schema import COLUMNS_94, clean_numeric_value, normalize_date_str


def _fmt_num(val: float, decimals: int = 4) -> str:
    """Format float cleanly without trailing zeros or `-0`, matching Excel/Parquet string conventions."""
    if math.isnan(val) or math.isinf(val):
        return "0"
    rounded = round(val, decimals)
    if abs(rounded) < 1e-12:
        return "0"
    if float(rounded).is_integer():
        return str(int(round(rounded)))
    s = f"{rounded:.{decimals}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _fmt_price(val: float) -> str:
    """Unconditionally format Silver USD prices/changes to exact PRICE_DECIMALS (2) across all price levels."""
    if math.isnan(val) or math.isinf(val):
        return f"{0.0:.{PRICE_DECIMALS}f}"
    rounded = round(float(val), PRICE_DECIMALS)
    if abs(rounded) < 1e-12:
        rounded = 0.0
    return f"{rounded:.{PRICE_DECIMALS}f}"


def _iso_week_key(iso_date: str) -> Tuple[int, int]:
    dt = datetime.date.fromisoformat(iso_date)
    iso_y, iso_w, _ = dt.isocalendar()
    return (iso_y, iso_w)


def _majority_label(values: List[str], fallback: str, tie_order: Optional[List[str]] = None) -> str:
    counts: Dict[str, int] = {}
    for v in values:
        sv = (v or "").strip()
        if sv:
            counts[sv] = counts.get(sv, 0) + 1
    if not counts:
        return fallback
    max_cnt = max(counts.values())
    top = [k for k, cnt in counts.items() if cnt == max_cnt]
    if len(top) == 1:
        return top[0]
    if fallback and fallback in top:
        return fallback
    if tie_order:
        for pref in tie_order:
            if pref in top:
                return pref
    return sorted(top)[0]


def enrich_rows_with_raw_sum_weekly(
    data_rows: List[List[str]],
    synthesize_missing_weekly: Optional[bool] = None,
) -> Tuple[List[List[str]], List[Dict[str, Any]]]:
    """
    Accepts 94-column string rows (excluding header), leaves every DAILY row 100% untouched,
    pairs each calendar week's trading days (`MONDAY..FRIDAY`) with its `WEEKLY` row
    (or synthesizes a missing `WEEKLY` row if a calendar week had no `WEEKLY` row in a DAILY+WEEKLY sheet),
    and returns `(out_rows, row_meta_list)` where `row_meta_list[i]` contains:
      - `is_daily`: bool
      - `is_weekly`: bool
      - `norm_date`: str (`YYYY-MM-DD`; for `WEEKLY` rows equals `week_end_date`)
      - `week_start_date`: str
      - `week_end_date`: str
      - `trading_days_count`: int
      - `actual_dir_norm`: str (`'UP' | 'DOWN' | 'PENDING' | ''`)
    """
    # Step 1: Parse daily rows & sequential/date-matched WEEKLY rows into week groups
    # Each week group: {"days": List[List[str]], "day_dates": List[str], "weekly_template": Optional[List[str]]}
    week_groups_by_key: Dict[Tuple[int, int], Dict[str, Any]] = {}
    week_key_order: List[Tuple[int, int]] = []
    other_non_daily_rows: List[Tuple[int, List[str]]] = []

    last_seen_week_key: Optional[Tuple[int, int]] = None

    for raw_idx, r in enumerate(data_rows):
        row_copy = list(r[:94])
        if len(row_copy) < 94:
            row_copy.extend([""] * (94 - len(row_copy)))

        day_tag = row_copy[0].strip().upper()
        is_daily = day_tag not in ("WEEKLY", "MONTHLY", "")

        if is_daily:
            nd = normalize_date_str(row_copy[20], row_copy[1])
            if not nd:
                other_non_daily_rows.append((raw_idx, row_copy))
                continue
            if not row_copy[20].strip():
                row_copy[20] = nd
            wk = _iso_week_key(nd)
            if wk not in week_groups_by_key:
                week_groups_by_key[wk] = {
                    "days": [],
                    "day_dates": [],
                    "weekly_template": None,
                }
                week_key_order.append(wk)
            week_groups_by_key[wk]["days"].append(row_copy)
            week_groups_by_key[wk]["day_dates"].append(nd)
            last_seen_week_key = wk
        elif day_tag == "WEEKLY":
            # Match to explicit date on WEEKLY row if present, else the immediately preceding daily week block
            w_nd = normalize_date_str(row_copy[20], row_copy[1])
            matched_wk: Optional[Tuple[int, int]] = None
            if w_nd:
                cand_wk = _iso_week_key(w_nd)
                if cand_wk in week_groups_by_key:
                    matched_wk = cand_wk
            if matched_wk is None and last_seen_week_key is not None:
                matched_wk = last_seen_week_key

            if matched_wk is not None and week_groups_by_key[matched_wk]["weekly_template"] is None:
                week_groups_by_key[matched_wk]["weekly_template"] = row_copy
            else:
                other_non_daily_rows.append((raw_idx, row_copy))
        else:
            other_non_daily_rows.append((raw_idx, row_copy))

    # Sort weeks chronologically by first trading day date
    week_key_order.sort(key=lambda k: min(week_groups_by_key[k]["day_dates"]))

    has_explicit_weekly = any(g["weekly_template"] is not None for g in week_groups_by_key.values())
    should_synthesize_missing = (
        has_explicit_weekly if synthesize_missing_weekly is None else bool(synthesize_missing_weekly)
    )

    # Step 2: Build enriched WEEKLY rows in chronological order (enabling leak-free Astro_Power_Pct)
    historical_weekly_astro_raw: List[float] = []
    out_rows: List[List[str]] = []
    out_meta: List[Dict[str, Any]] = []
    w_seq_idx = 0

    for wk in week_key_order:
        grp = week_groups_by_key[wk]
        # Ensure trading days within the week are sorted chronologically
        paired_days = sorted(zip(grp["day_dates"], grp["days"]), key=lambda x: x[0])
        day_dates = [p[0] for p in paired_days]
        day_rows = [p[1] for p in paired_days]
        k_days = len(day_rows)
        week_start = day_dates[0]
        week_end = day_dates[-1]

        # Emit each DAILY row 100% untouched
        for d_date, d_row in paired_days:
            out_rows.append(d_row)
            out_meta.append(
                {
                    "is_daily": True,
                    "is_weekly": False,
                    "norm_date": d_date,
                    "week_start_date": week_start,
                    "week_end_date": week_end,
                    "trading_days_count": 1,
                    "actual_dir_norm": d_row[92].strip().upper(),
                }
            )

        if grp["weekly_template"] is None and not should_synthesize_missing:
            continue

        w_seq_idx += 1
        # Build or enrich the WEEKLY row (0-based indices 0..93 correspond to Cols 1..94 / A..CP)
        w_row = list(grp["weekly_template"]) if grp["weekly_template"] is not None else ([""] * 94)

        def _sum_col_float(col_1based: int) -> float:
            idx0 = col_1based - 1
            total = 0.0
            for dr in day_rows:
                v = clean_numeric_value(dr[idx0])
                if v is not None:
                    total += v
            return total

        def _sum_col_int(col_1based: int) -> int:
            return int(round(_sum_col_float(col_1based)))

        # ---- Rule A: Group 1 (Cols 1..19 / A..S) — Preserve every populated cell verbatim ----
        w_row[0] = "WEEKLY"
        if not w_row[1].strip():
            # Format Col B (DATE_B) as week range e.g. "2026-12-14..2026-12-18"
            w_row[1] = f"{week_start}..{week_end}"

        # Elemental columns E..H (5..8), J..M (10..13), O..R (15..18): preserve if present, else raw integer sum
        elem_defs = [
            (5, "FIRE"),
            (6, "AIR"),
            (7, "WATER"),
            (8, "EARTH"),
            (10, "FIRE"),
            (11, "AIR"),
            (12, "WATER"),
            (13, "EARTH"),
            (15, "FIRE"),
            (16, "AIR"),
            (17, "WATER"),
            (18, "EARTH"),
        ]
        for col_1b, suffix in elem_defs:
            if not w_row[col_1b - 1].strip():
                w_row[col_1b - 1] = f"{_sum_col_int(col_1b)} {suffix}"

        # Separators D(4), I(9), N(14)
        w_row[3] = w_row[3] if w_row[3].strip() else ""
        w_row[8] = w_row[8] if w_row[8].strip() else ""
        w_row[13] = w_row[13] if w_row[13].strip() else ""

        # Col 19 (S GEO-FIG): preserve if populated in sheet, else 4-bit odd/even parity of weekly ELE-PRIM-1..4 (15..18)
        if not w_row[18].strip():
            p_vals = [clean_numeric_value(w_row[c1b - 1]) for c1b in (15, 16, 17, 18)]
            if all(v is not None for v in p_vals):
                w_row[18] = "".join(str(int(round(v or 0)) % 2) for v in p_vals)

        # ---- Rule B: Group 2 (Cols 20..28 / T..AB) — Calendar & Ruler ----
        if not w_row[19].strip():
            w_row[19] = str(w_seq_idx)
        w_row[20] = week_end  # Col 21 (U Date) = week_end_date (YYYY-MM-DD)
        w_row[21] = "WEEKLY"  # Col 22 (V Weekday) = 'WEEKLY'
        w_row[22] = f"{k_days}D"  # Col 23 (W Is_Same_Weekday) = '5D' / '4D' / '3D'

        last_day = day_rows[-1]
        for ruler_col_1b in (24, 25, 26, 27):  # Day_Ruler, Hour17_Ruler, Ruler_Elem, Ruler_Polarity
            if not w_row[ruler_col_1b - 1].strip():
                w_row[ruler_col_1b - 1] = last_day[ruler_col_1b - 1].strip()

        # Col 28 (AB Ruler_Sync): raw integer count of SAME_POLE days in that week ('0'..'5')
        if not w_row[27].strip():
            same_pole_days = sum(1 for dr in day_rows if dr[27].strip().upper() == "SAME_POLE")
            w_row[27] = str(same_pole_days)

        # ---- Rule C: Groups 3..6 (Cols 29..87 / AC..CI) — Pure Raw Sums (No Holiday Multiplier) ----
        # Group 3: Elements & Polarity (29..43)
        fire_sc = _sum_col_float(29)
        earth_sc = _sum_col_float(30)
        air_sc = _sum_col_float(31)
        water_sc = _sum_col_float(32)

        fire_cnt = _sum_col_int(33)
        earth_cnt = _sum_col_int(34)
        air_cnt = _sum_col_int(35)
        water_cnt = _sum_col_int(36)

        w_row[28] = _fmt_num(fire_sc, 2)
        w_row[29] = _fmt_num(earth_sc, 2)
        w_row[30] = _fmt_num(air_sc, 2)
        w_row[31] = _fmt_num(water_sc, 2)

        w_row[32] = str(fire_cnt)
        w_row[33] = str(earth_cnt)
        w_row[34] = str(air_cnt)
        w_row[35] = str(water_cnt)

        elem_ranked = sorted(
            [
                ("Fire", fire_sc, fire_cnt, 0),
                ("Earth", earth_sc, earth_cnt, 1),
                ("Air", air_sc, air_cnt, 2),
                ("Water", water_sc, water_cnt, 3),
            ],
            key=lambda x: (-round(x[1], 6), -x[2], x[3]),
        )
        dom1 = elem_ranked[0][0]
        dom2 = elem_ranked[1][0]
        w_row[36] = dom1
        w_row[37] = dom2
        w_row[38] = f"{dom1}+{dom2}"

        yang_sc = _sum_col_float(40)
        yin_sc = _sum_col_float(41)
        net_pol = yang_sc - yin_sc
        w_row[39] = _fmt_num(yang_sc, 2)
        w_row[40] = _fmt_num(yin_sc, 2)
        w_row[41] = _fmt_num(net_pol, 2)

        pol_denom = yang_sc + yin_sc
        pol_ratio = (net_pol / pol_denom) if pol_denom > 0 else 0.0
        if pol_ratio > 0.10:
            w_row[42] = "YANG_LOCK"
        elif pol_ratio < -0.10:
            w_row[42] = "YIN_LOCK"
        else:
            w_row[42] = "BALANCED"

        # Group 4: Channels B, C, D & Spread (44..52)
        ch_b = _sum_col_float(44)
        ch_c = _sum_col_float(46)
        ch_d = _sum_col_float(48)

        def _sign_for_channel(val: float, sign_col_1b: int) -> str:
            if val > 1e-12:
                return "+"
            if val < -1e-12:
                return "-"
            return _majority_label([dr[sign_col_1b - 1] for dr in day_rows], "+", ["+", "-"])

        b_sign = _sign_for_channel(ch_b, 45)
        c_sign = _sign_for_channel(ch_c, 47)
        d_sign = _sign_for_channel(ch_d, 49)
        spread_cb = ch_c - ch_b

        w_row[43] = _fmt_num(ch_b, 4)
        w_row[44] = b_sign
        w_row[45] = _fmt_num(ch_c, 4)
        w_row[46] = c_sign
        w_row[47] = _fmt_num(ch_d, 4)
        w_row[48] = d_sign
        w_row[49] = f"{b_sign}{c_sign}{d_sign}"
        w_row[50] = _fmt_num(spread_cb, 4)

        spread_band = 4.0 * max(1, k_days)
        if spread_cb > spread_band:
            w_row[51] = "ASSET_DOMINANT"
        elif spread_cb < -spread_band:
            w_row[51] = "USD_DOMINANT"
        else:
            w_row[51] = "NEUTRAL_SPREAD"

        # Group 5: 4-Mode Interaction Matrix & Hard/Soft Aspects (53..69)
        same_cnt = _sum_col_int(53)
        friend_cnt = _sum_col_int(54)
        neutral_cnt = _sum_col_int(55)
        opp_cnt = _sum_col_int(56)

        same_w = _sum_col_float(57)
        friend_w = _sum_col_float(58)
        neutral_w = _sum_col_float(59)
        opp_w = _sum_col_float(60)

        w_row[52] = str(same_cnt)
        w_row[53] = str(friend_cnt)
        w_row[54] = str(neutral_cnt)
        w_row[55] = str(opp_cnt)

        w_row[56] = _fmt_num(same_w, 2)
        w_row[57] = _fmt_num(friend_w, 2)
        w_row[58] = _fmt_num(neutral_w, 2)
        w_row[59] = _fmt_num(opp_w, 2)

        tot_w = same_w + friend_w + neutral_w + opp_w
        same_pct = round(same_w / tot_w * 100.0, 2) if tot_w > 0 else 0.0
        friend_pct = round(friend_w / tot_w * 100.0, 2) if tot_w > 0 else 0.0
        opp_pct = round(opp_w / tot_w * 100.0, 2) if tot_w > 0 else 0.0
        harm_denom = same_w + friend_w + opp_w
        harmony_ratio = round((same_w + friend_w) / harm_denom, 4) if harm_denom > 0 else 0.5

        w_row[60] = _fmt_num(same_pct, 2)
        w_row[61] = _fmt_num(friend_pct, 2)
        w_row[62] = _fmt_num(opp_pct, 2)
        w_row[63] = _fmt_num(harmony_ratio, 4)

        if harmony_ratio >= 0.62 and opp_pct <= 25.0:
            w_row[64] = "HARMONIC"
        elif opp_pct >= 34.0 or harmony_ratio <= 0.42:
            w_row[64] = "CLASH"
        else:
            w_row[64] = "MIXED"

        hard_cnt = _sum_col_int(66)
        soft_cnt = _sum_col_int(67)
        tot_asp = hard_cnt + soft_cnt
        hard_pct = round(hard_cnt / tot_asp * 100.0, 2) if tot_asp > 0 else 50.0

        w_row[65] = str(hard_cnt)
        w_row[66] = str(soft_cnt)
        w_row[67] = _fmt_num(hard_pct, 2)
        if hard_pct > 58.0:
            w_row[68] = "HARD_DOMINANT"
        elif hard_pct < 42.0:
            w_row[68] = "SOFT_DOMINANT"
        else:
            w_row[68] = "BALANCED"

        # Group 6: Fast5 / Outer5 Planets, Polarities, Retro & Leak-Free Astro Power (70..87)
        f5_yang = _sum_col_float(70)
        f5_yin = _sum_col_float(71)
        f5_net = _sum_col_float(72)
        o5_net = _sum_col_float(75)

        w_row[69] = _fmt_num(f5_yang, 2)
        w_row[70] = _fmt_num(f5_yin, 2)
        w_row[71] = _fmt_num(f5_net, 2)

        f5_band = 2.5 * max(1, k_days)
        if f5_net > f5_band:
            w_row[72] = "YANG"
        elif f5_net < -f5_band:
            w_row[72] = "YIN"
        else:
            w_row[72] = "BALANCED"

        w_row[73] = _majority_label(
            [dr[73] for dr in day_rows],
            dom1,
            [e[0] for e in elem_ranked],
        )

        w_row[74] = _fmt_num(o5_net, 2)
        if o5_net > f5_band:
            w_row[75] = "YANG"
        elif o5_net < -f5_band:
            w_row[75] = "YIN"
        else:
            w_row[75] = "BALANCED"

        w_row[76] = "ALIGNED" if (f5_net * o5_net) > 0 else "DIVERGENT"

        # Sun_Pol..Mars_Pol (Cols 78..82): majority polarity of the week (tie-break by Friday settlement day)
        for p_col_1b in (78, 79, 80, 81, 82):
            w_row[p_col_1b - 1] = _majority_label(
                [dr[p_col_1b - 1] for dr in day_rows],
                last_day[p_col_1b - 1].strip() or "+",
                ["+", "-", "0"],
            )

        retro_sum = _sum_col_int(83)
        w_row[82] = str(retro_sum)

        # Velocity_Regime (Col 84): majority daily regime with weekly Retro_Count tie-break
        avg_retro = retro_sum / max(1, k_days)
        vel_fallback = (
            "RETRO_HEAVY" if avg_retro >= 3.0 else ("FAST_DIRECT" if avg_retro < 1.0 else "NORMAL")
        )
        w_row[83] = _majority_label(
            [dr[83] for dr in day_rows],
            vel_fallback,
            [vel_fallback, "NORMAL", "RETRO_HEAVY", "FAST_DIRECT"],
        )

        astro_raw = _sum_col_float(85)
        w_row[84] = _fmt_num(astro_raw, 2)

        # Leak-free Walk-Forward Astro_Power_Pct strictly among weekly rows <= current week
        historical_weekly_astro_raw.append(astro_raw)
        n_hist_w = len(historical_weekly_astro_raw)
        if n_hist_w <= 1:
            astro_pct = 50.0
        else:
            less_cnt = sum(1 for x in historical_weekly_astro_raw if x < astro_raw - 1e-9)
            eq_cnt = sum(1 for x in historical_weekly_astro_raw if abs(x - astro_raw) <= 1e-9)
            astro_pct = round(((less_cnt + 0.5 * eq_cnt) / n_hist_w) * 100.0, 2)

        w_row[85] = _fmt_num(astro_pct, 2)
        if astro_pct >= 85.0:
            w_row[86] = "EXTREME"
        elif astro_pct >= 60.0:
            w_row[86] = "HIGH"
        elif astro_pct >= 25.0:
            w_row[86] = "MEDIUM"
        else:
            w_row[86] = "LOW"

        # ---- Rule D: Group 7 (Cols 88..94 / CJ..CP) — Friday 17:00 ET Settlement (`KXSILVERW`) ----
        w_row[87] = "N/A"  # Match_Score_Pct
        w_row[93] = "N/A"  # Twin_Result

        first_open_val = validate_silver_price(clean_numeric_value(day_rows[0][88]))
        last_close_val = validate_silver_price(clean_numeric_value(day_rows[-1][89]))
        all_days_settled = all(dr[92].strip().upper() in ("UP", "DOWN") for dr in day_rows)

        if (
            all_days_settled
            and first_open_val is not None
            and first_open_val > 0
            and last_close_val is not None
            and last_close_val > 0
        ):
            w_chg = round(last_close_val - first_open_val, PRICE_DECIMALS)
            w_ret = (w_chg / first_open_val) * 100.0
            w_dir = "UP" if w_chg >= 0 else "DOWN"

            w_row[88] = _fmt_price(first_open_val)
            w_row[89] = _fmt_price(last_close_val)
            w_row[90] = _fmt_price(w_chg)
            w_row[91] = _fmt_num(w_ret, 4)
            w_row[92] = w_dir
            if not w_row[2].strip():
                w_row[2] = _fmt_price(w_chg)
        else:
            # Incomplete in-progress week OR future PENDING week:
            # Strictly PENDING, while preserving known Week_Open_Price from first trading day if available!
            w_dir = "PENDING"
            if first_open_val is not None and first_open_val > 0:
                w_row[88] = _fmt_price(first_open_val)
            else:
                w_row[88] = "PENDING"
            w_row[89] = "PENDING"
            w_row[90] = "PENDING"
            w_row[91] = "PENDING"
            w_row[92] = "PENDING"

        out_rows.append(w_row)
        out_meta.append(
            {
                "is_daily": False,
                "is_weekly": True,
                "norm_date": week_end,
                "week_start_date": week_start,
                "week_end_date": week_end,
                "trading_days_count": k_days,
                "actual_dir_norm": w_dir,
            }
        )

    # Append any rare non-daily/non-weekly rows (e.g. MONTHLY) untouched at the end
    for _, extra_r in other_non_daily_rows:
        nd_ex = normalize_date_str(extra_r[20], extra_r[1])
        out_rows.append(extra_r)
        out_meta.append(
            {
                "is_daily": False,
                "is_weekly": False,
                "norm_date": nd_ex,
                "week_start_date": nd_ex,
                "week_end_date": nd_ex,
                "trading_days_count": 0,
                "actual_dir_norm": extra_r[92].strip().upper(),
            }
        )

    return out_rows, out_meta


def upgrade_parquet_weekly_in_place(parquet_path: Path, source_label: str = "weekly_upgrade") -> Dict[str, Any]:
    """Read an existing 94-column Parquet file (`s01..s94`) and rewrite it atomically with full WEEKLY enrichment."""
    from .ingestion import rows_to_parquet

    tbl = pq.read_table(parquet_path, columns=[c.str_col for c in COLUMNS_94])
    cols_py = [tbl[c.str_col].to_pylist() for c in COLUMNS_94]
    num_rows = tbl.num_rows
    header = [c.name for c in COLUMNS_94]
    raw_rows: List[List[str]] = [header]
    for r_i in range(num_rows):
        raw_rows.append([str(cols_py[c_i][r_i] or "") for c_i in range(94)])
    return rows_to_parquet(raw_rows, parquet_path, source_label=source_label)
