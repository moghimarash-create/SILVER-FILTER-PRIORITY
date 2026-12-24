from __future__ import annotations

import datetime
import io
from pathlib import Path
from typing import Any, Dict, List

import openpyxl
import pytest
from fastapi.testclient import TestClient

from backend.asset_config import (
    ASSET_CODE,
    ASSET_NAME_EN,
    ASSET_NAME_FA,
    CLIENT_ORDER_ID_PREFIX,
    DAILY_SERIES_TICKER,
    DEFAULT_ATR_14D_USD,
    DEFAULT_GOOGLE_SHEET_URL,
    DEFAULT_LIVE_IMPLIED_MOVE_USD,
    EXPORT_XLSX_FILENAME,
    MAX_VALID_PRICE_USD,
    MIN_LIVE_IMPLIED_MOVE_USD,
    MIN_VALID_PRICE_USD,
    PRICE_DECIMALS,
    STRIKE_STEP_USD,
    WEEKLY_SERIES_TICKER,
    WEEKLY_STRIKE_STEP_USD,
    assert_silver_ticker_isolation,
    is_silver_series_ticker,
    round_asset_price,
    validate_silver_price,
)
from backend.kalshi_client import (
    KalshiTradingManager,
    build_v2_event_order_payload,
    compute_live_p0_board_metrics,
)
from backend.main import create_app
from backend.schema import COLUMNS_94


def _build_94col_xlsx_bytes(
    *,
    start_price: float = 41.25,
    settled_days: int = 45,
    pending_days: int = 5,
    include_weekly_rows: bool = False,
) -> bytes:
    """Build an in-memory 94-column (A..CP) Excel workbook at the requested price scale."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "SILVER_TAB3_MERGED"
    ws.append([c.name for c in COLUMNS_94])

    weekdays = [
        ("MONDAY", "Mon", "Moon"),
        ("TUESDAY", "Tue", "Mars"),
        ("WEDNESDAY", "Wed", "Mercury"),
        ("THURSDAY", "Thu", "Jupiter"),
        ("FRIDAY", "Fri", "Venus"),
    ]
    elems_prim = ["4 FIRE", "3 AIR", "2 WATER", "5 EARTH"]
    elems_final = ["3 FIRE", "4 AIR", "3 WATER", "2 EARTH"]

    cur_date = datetime.date(2026, 9, 1)
    cur_price = start_price
    row_num = 1
    total_target = settled_days + pending_days
    generated = 0

    while generated < total_target:
        if cur_date.weekday() >= 5:
            cur_date += datetime.timedelta(days=1)
            continue

        day_full, day_short, ruler = weekdays[cur_date.weekday()]
        is_pending = generated >= settled_days
        iso_str = cur_date.isoformat()

        row = [""] * 94
        row[0] = day_full
        row[1] = iso_str
        row[4] = "2"
        row[5] = "1"
        row[6] = "2"
        row[7] = "1"
        for i in range(4):
            row[9 + i] = elems_final[(generated + i) % 4]
            row[14 + i] = elems_prim[(generated + i) % 4]
        row[18] = "1121" if (generated % 2 == 0) else "2112"
        row[19] = str(row_num)
        row[20] = iso_str
        row[21] = day_short
        row[22] = "YES"
        row[23] = ruler
        row[24] = "Sun" if (generated % 2 == 0) else "Venus"
        row[25] = "FIRE" if (generated % 2 == 0) else "EARTH"
        row[26] = "POS" if (generated % 2 == 0) else "NEG"
        row[27] = "1"
        # Populate categorical & numeric middle columns (AC..CI)
        for idx in range(28, 87):
            spec = COLUMNS_94[idx]
            if spec.has_numeric:
                row[idx] = str((generated % 5) + 1)
            else:
                row[idx] = "REGIME_A" if (generated % 2 == 0) else "REGIME_B"

        if not is_pending:
            # Deterministic UP/DOWN Silver move (~ -0.55 .. +0.75 USD)
            delta = 0.48 if (generated % 3 != 1) else -0.36
            open_p = round(cur_price, 2)
            close_p = round(open_p + delta, 2)
            pct = round((delta / open_p) * 100.0, 4)
            actual_dir = "UP" if delta >= 0 else "DOWN"
            row[2] = f"{delta:.2f}"
            row[87] = "92.5"
            row[88] = f"{open_p:.2f}"
            row[89] = f"{close_p:.2f}"
            row[90] = f"{delta:.2f}"
            row[91] = f"{pct:.4f}"
            row[92] = actual_dir
            row[93] = actual_dir
            cur_price = close_p
        else:
            row[88] = ""
            row[89] = ""
            row[90] = ""
            row[91] = ""
            row[92] = "PENDING"
            row[93] = "PENDING"

        ws.append(row)
        generated += 1
        row_num += 1
        if include_weekly_rows and (cur_date.weekday() == 4 or generated == total_target):
            w_row = [""] * 94
            w_row[0] = "WEEKLY"
            w_row[1] = iso_str
            w_row[20] = iso_str
            w_row[21] = "WEEKLY"
            ws.append(w_row)
            row_num += 1
        cur_date += datetime.timedelta(days=1)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_asset_config_and_series_isolation_guards() -> None:
    assert ASSET_CODE == "XAGUSD"
    assert ASSET_NAME_FA == "نقره"
    assert ASSET_NAME_EN == "Silver"
    assert DAILY_SERIES_TICKER == "KXSILVERD"
    assert WEEKLY_SERIES_TICKER == "KXSILVERW"
    assert PRICE_DECIMALS == 2
    assert STRIKE_STEP_USD == 0.25
    assert WEEKLY_STRIKE_STEP_USD == 1.00
    assert DEFAULT_GOOGLE_SHEET_URL == ""
    assert EXPORT_XLSX_FILENAME == "silver_filter_priority_export.xlsx"
    assert CLIENT_ORDER_ID_PREFIX == "sfp"
    assert round_asset_price(42.3456) == 42.35

    # Silver price bounds [0.50, 500.00]
    assert validate_silver_price(42.256) == 42.26
    assert validate_silver_price(MIN_VALID_PRICE_USD) == 0.50
    assert validate_silver_price(MAX_VALID_PRICE_USD) == 500.00
    assert validate_silver_price(0.10) is None
    assert validate_silver_price(2650.00) is None  # Gold price scale rejected!

    # Strict Silver-only series check
    assert is_silver_series_ticker("KXSILVERD") is True
    assert is_silver_series_ticker("KXSILVERD-26DEC2413-T42.25") is True
    assert is_silver_series_ticker("KXSILVERW") is True
    assert is_silver_series_ticker("KXSILVERW-26DEC2413-T41.99") is True

    for forbidden in (
        "KXGOLD",
        "KXGOLDD",
        "KXGOLDW",
        "KXGOLDD-26DEC2417-T2650",
        "KXGOLDW-26DEC2417-T2650",
        "KXBTCD-26DEC2417-T98000",
        "",
    ):
        assert is_silver_series_ticker(forbidden) is False
        with pytest.raises(ValueError):
            assert_silver_ticker_isolation(forbidden)


def test_clean_empty_db_boot_health_and_safe_autopilot_defaults(tmp_path: Path) -> None:
    app = create_app(data_dir=tmp_path / "silver_data")
    with TestClient(app) as client:
        # 1. Health check returns XAGUSD & empty dataset cleanly without seed gold.parquet
        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        h = r_health.json()
        assert h["ok"] is True
        assert h["asset"] == "XAGUSD"
        assert h["title"] == "Silver Filter Priority"
        assert h["daily_series"] == "KXSILVERD"
        assert h["weekly_series"] == "KXSILVERW"
        assert h["active_profile_id"] == "silver"
        assert h["dataset"] is None

        # 2. Default profile has empty spreadsheet_url and KXSILVERD / KXSILVERW
        r_prof = client.get("/api/profiles")
        assert r_prof.status_code == 200
        profs = r_prof.json()["profiles"]
        assert len(profs) == 1
        assert profs[0]["id"] == "silver"
        assert profs[0]["symbol"] == "XAGUSD"
        assert profs[0]["spreadsheet_url"] == ""
        assert profs[0]["has_parquet"] is False
        assert profs[0]["kalshi_daily_series"] == "KXSILVERD"
        assert profs[0]["kalshi_weekly_series"] == "KXSILVERW"

        # Creating a profile pointing to KXGOLDD must be rejected
        r_bad_prof = client.post(
            "/api/profiles",
            json={
                "name": "Bad Gold Series",
                "symbol": "XAUUSD",
                "spreadsheet_url": "",
                "sheet_tab": "TEST",
                "kalshi_daily_series": "KXGOLDD",
                "auto_sync": False,
            },
        )
        assert r_bad_prof.status_code == 400

        # 3. AutoPilot safe initial defaults: DRY_RUN + enabled=False
        r_ap = client.get("/api/autopilot/status")
        assert r_ap.status_code == 200
        ap = r_ap.json()
        assert ap["config"]["enabled"] is False
        assert ap["config"]["execution_mode"] == "DRY_RUN"
        assert ap["config"]["auto_sync_sheets"] is False

        # Running autopilot on empty DB handles missing Silver xlsx gracefully without 500
        r_run = client.post("/api/autopilot/run-now", json={"ignore_time_window": True})
        assert r_run.status_code == 200
        assert r_run.json()["ok"] is True


def test_reject_gold_xlsx_and_ingest_silver_xlsx_with_2_decimal_projections(tmp_path: Path) -> None:
    app = create_app(data_dir=tmp_path / "silver_data")
    with TestClient(app) as client:
        # 1. Uploading Gold-scale xlsx ($2650/oz) must be rejected cleanly with HTTP 400
        gold_bytes = _build_94col_xlsx_bytes(start_price=2650.00, settled_days=15, pending_days=2)
        r_gold = client.post(
            "/api/datasets/silver/upload",
            files={
                "file": (
                    "accidental_gold.xlsx",
                    gold_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert r_gold.status_code == 400

        # 2. Uploading valid Silver-scale xlsx (~$41.25/oz, < $50) succeeds
        silver_bytes = _build_94col_xlsx_bytes(start_price=41.25, settled_days=120, pending_days=5)
        r_up = client.post(
            "/api/datasets/silver/upload",
            files={
                "file": (
                    "silver_xagusd_94cols.xlsx",
                    silver_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert r_up.status_code == 200
        up_data = r_up.json()
        assert up_data["ok"] is True
        audit = up_data["audit"]
        assert audit["settled_rows"] == 120
        assert audit["pending_rows"] == 5
        first_pending = audit["first_pending_date"]
        assert first_pending

        # 3. Auto-Run with ens_ref3_aligned verifies strict 2-decimal rounding even below $50
        r_auto = client.post(
            "/api/auto/run",
            json={
                "profile_id": "silver",
                "timeframe": "daily",
                "target_date": first_pending,
                "chain_id": "ens_ref3_aligned",
                "strike_step": 0.25,
                "custom_base_price": 42.15,
            },
        )
        assert r_auto.status_code == 200
        auto_payload = r_auto.json()
        assert auto_payload["is_ensemble"] is True
        kt = auto_payload["kalshi_targets"]
        assert kt["base_price"] == 42.15
        assert kt["strike_step"] == 0.25
        for lvl_key in ("tp1", "tp2", "tp3"):
            lvl = kt.get(lvl_key)
            if lvl and lvl.get("price") is not None:
                p = lvl["price"]
                assert round(p, 2) == p, f"{lvl_key}.price {p} exceeded 2 decimals!"
        for row in kt["strike_ladder"]:
            assert round(row["strike"], 2) == row["strike"]
            assert round(row["bracket_upper"] - row["strike"], 2) == 0.25

        # 4. Manual Query, Weekly Schedule (Daily & Weekly), Optimizer, and XLSX Export
        r_man = client.post(
            "/api/manual/query",
            json={"profile_id": "silver", "timeframe": "daily", "target_date": first_pending},
        )
        assert r_man.status_code == 200

        r_wk = client.post(
            "/api/weekly/schedule",
            json={"profile_id": "silver", "timeframe": "weekly", "window": "all"},
        )
        assert r_wk.status_code == 200

        r_opt = client.post(
            "/api/optimizer/optimize",
            json={"profile_id": "silver", "timeframe": "daily", "min_samples": 3, "max_steps": 4},
        )
        assert r_opt.status_code == 200

        r_exp = client.get(f"/api/export/xlsx?profile_id=silver&target_date={first_pending}")
        assert r_exp.status_code == 200
        assert EXPORT_XLSX_FILENAME in r_exp.headers.get("content-disposition", "")

        # 5. Verify 14-day ATR on Silver Parquet is in Silver scale [0.15, 5.00] with 2 decimals
        pq_path = app.state.storage.parquet_path("silver")
        atr_val = app.state.autopilot.compute_atr_14d("silver", pq_path)
        assert MIN_LIVE_IMPLIED_MOVE_USD <= atr_val <= 5.00
        assert round(atr_val, 2) == atr_val


def test_fractional_float_strikes_and_live_p0_implied_move_silver_scale() -> None:
    # 1. Fractional $0.25 and $.99 T-strikes must NEVER be truncated to int
    m_frac = KalshiTradingManager._normalize_market_dict(
        {
            "ticker": "KXSILVERD-26DEC2413-T42.25",
            "event_ticker": "KXSILVERD-26DEC2413",
            "strike_type": "greater",
            "floor_strike": 42.25,
            "yes_bid_dollars": "0.5200",
            "yes_ask_dollars": "0.5600",
            "no_bid_dollars": "0.4400",
            "no_ask_dollars": "0.4800",
            "status": "active",
        },
        series_ticker="KXSILVERD",
    )
    assert m_frac["floor_strike"] == 42.25
    assert m_frac["cap_strike"] is None

    # Fallback parser from ticker suffix when floor_strike is omitted
    m_fb = KalshiTradingManager._normalize_market_dict(
        {
            "ticker": "KXSILVERD-26DEC2413-T42.75",
            "event_ticker": "KXSILVERD-26DEC2413",
            "strike_type": "greater",
            "yes_bid": 34,
            "yes_ask": 38,
            "status": "active",
        },
        series_ticker="KXSILVERD",
    )
    assert m_fb["floor_strike"] == 42.75

    m_wk = KalshiTradingManager._normalize_market_dict(
        {
            "ticker": "KXSILVERW-26DEC2413-T41.99",
            "event_ticker": "KXSILVERW-26DEC2413",
            "strike_type": "greater",
            "floor_strike": 41.99,
            "yes_bid": 58,
            "yes_ask": 62,
            "status": "active",
        },
        series_ticker="KXSILVERW",
    )
    assert m_wk["floor_strike"] == 41.99

    # 2. Live P0 board interpolation & Silver implied move bounds [0.15, 5.00]
    ladder = [
        KalshiTradingManager._normalize_market_dict(
            {
                "ticker": "KXSILVERD-26DEC2413-T41.75",
                "event_ticker": "KXSILVERD-26DEC2413",
                "strike_type": "greater",
                "floor_strike": 41.75,
                "yes_bid": 76,
                "yes_ask": 80,
                "status": "active",
            },
            series_ticker="KXSILVERD",
        ),
        KalshiTradingManager._normalize_market_dict(
            {
                "ticker": "KXSILVERD-26DEC2413-T42.00",
                "event_ticker": "KXSILVERD-26DEC2413",
                "strike_type": "greater",
                "floor_strike": 42.00,
                "yes_bid": 62,
                "yes_ask": 66,
                "status": "active",
            },
            series_ticker="KXSILVERD",
        ),
        m_frac,  # 42.25 -> mid 54c
        KalshiTradingManager._normalize_market_dict(
            {
                "ticker": "KXSILVERD-26DEC2413-T42.50",
                "event_ticker": "KXSILVERD-26DEC2413",
                "strike_type": "greater",
                "floor_strike": 42.50,
                "yes_bid": 38,
                "yes_ask": 42,
                "status": "active",
            },
            series_ticker="KXSILVERD",
        ),
        KalshiTradingManager._normalize_market_dict(
            {
                "ticker": "KXSILVERD-26DEC2413-T42.75",
                "event_ticker": "KXSILVERD-26DEC2413",
                "strike_type": "greater",
                "floor_strike": 42.75,
                "yes_bid": 20,
                "yes_ask": 24,
                "status": "active",
            },
            series_ticker="KXSILVERD",
        ),
    ]
    metrics = compute_live_p0_board_metrics(
        markets=ladder,
        anchor_price_p0=42.37,
        predicted_dir="UP",
        fallback_atr_14d=DEFAULT_ATR_14D_USD,
    )
    assert metrics["volatility_source"] == "KALSHI_LIVE_LADDER"
    assert 40.0 <= metrics["p0_implied_cents"] <= 55.0
    assert 0.15 <= metrics["live_implied_move_usd"] <= 5.00
    assert round(metrics["live_implied_move_usd"], 2) == metrics["live_implied_move_usd"]

    # Empty ladder falls back to Silver DEFAULT_LIVE_IMPLIED_MOVE_USD = 0.65 (not Gold 38.0!)
    fb_metrics = compute_live_p0_board_metrics(
        markets=[],
        anchor_price_p0=42.37,
        predicted_dir="UP",
        fallback_atr_14d=None,
    )
    assert fb_metrics["volatility_source"] == "PARQUET_ATR_FALLBACK"
    assert fb_metrics["live_implied_move_usd"] == DEFAULT_LIVE_IMPLIED_MOVE_USD


def test_dual_atm_pullback_v1_on_fractional_silver_strikes(tmp_path: Path) -> None:
    def _mk(suffix: str, strike: float, yes_bid: int, yes_ask: int, strike_type: str = "greater") -> Dict[str, Any]:
        m = KalshiTradingManager._normalize_market_dict(
            {
                "ticker": f"KXSILVERD-26DEC2413-{suffix}",
                "event_ticker": "KXSILVERD-26DEC2413",
                "strike_type": strike_type,
                "floor_strike": strike,
                "cap_strike": round(strike + 0.25, 2) if strike_type == "between" else None,
                "yes_bid": yes_bid,
                "yes_ask": yes_ask,
                "no_bid": 100 - yes_ask,
                "no_ask": 100 - yes_bid,
                "status": "active",
            },
            series_ticker="KXSILVERD",
        )
        m["is_tradable"] = True
        m["sort_strike"] = strike
        m["win_twins"] = 18
        m["total_twins"] = 20
        m["fair_yes_cents"] = 90.0
        m["fair_no_cents"] = 10.0
        return m

    markets = [
        _mk("B42.12", 42.00, 18, 22, strike_type="between"),  # B-bracket -> must be ignored!
        _mk("T41.75", 41.75, 76, 80),
        _mk("T42.00", 42.00, 61, 65),  # 1-bracket safer neighbor for UP
        _mk("T42.25", 42.25, 48, 52),  # ATM ~50c (inside [42, 60]c, spread 4c <= 12c)
        _mk("T42.50", 42.50, 34, 38),  # < 38c YES / 62..66c NO (1-bracket safer neighbor for DOWN)
        _mk("T42.75", 42.75, 10, 28),  # spread 18c > 12c -> must be ignored!
    ]

    # 1. UP direction: Leg 1 = T42.25 YES @52c, Leg 2 = Strict 1-bracket adjacent T42.00 YES
    plan_up = KalshiTradingManager._select_dual_atm_pullback_pair(
        markets=markets,
        predicted_dir="UP",
        bankroll_usd=1000.0,
        max_order_usd=50.0,
        remaining_daily_exposure_usd=200.0,
        consensus_sizing={"tier": "FULL", "vote_ratio_label": "3/3", "effective_multiplier": 1.0},
        signal_win_prob=0.88,
    )
    assert plan_up["available"] is True
    assert plan_up["strategy_id"] == "DUAL_ATM_PULLBACK_V1"
    legs_up = plan_up["legs"]
    assert len(legs_up) == 2
    leg1, leg2 = legs_up[0], legs_up[1]
    assert leg1["role"] == "atm_50"
    assert leg1["ticker"] == "KXSILVERD-26DEC2413-T42.25"
    assert leg1["floor_strike"] == 42.25
    assert leg1["side"] == "YES"
    assert 42 <= leg1["price_cents"] <= 60
    assert leg1["auto_tp_cents"] is None

    assert leg2["role"] == "pullback_limit"
    assert leg2["ticker"] == "KXSILVERD-26DEC2413-T42.00"
    assert leg2["floor_strike"] == 42.00  # Strict 1-bracket adjacent ($42.25 - $0.25)
    # Non-Crossing Guard: clamp(min(45, 61 - 2, 65 - 3), 35, 48) = 45 < bid_2 (61)
    assert leg2["price_cents"] == 45
    assert leg2["price_cents"] < 61
    assert leg2["cancel_after_et"] == "11:30"
    assert leg2["auto_tp_cents"] is None

    # 2A. Fallback [38, 64]c when no strike lies inside primary [42, 60]c
    fb_markets = [
        _mk("T42.00", 42.00, 65, 69),  # > 64c -> not eligible for Leg 1
        _mk("T42.25", 42.25, 36, 40),  # 40c -> inside fallback [38, 64]c!
    ]
    plan_fb = KalshiTradingManager._select_dual_atm_pullback_pair(
        markets=fb_markets,
        predicted_dir="UP",
        bankroll_usd=1000.0,
        max_order_usd=50.0,
        remaining_daily_exposure_usd=200.0,
        consensus_sizing={"tier": "FULL", "vote_ratio_label": "3/3", "effective_multiplier": 1.0},
        signal_win_prob=0.85,
    )
    assert plan_fb["available"] is True
    assert plan_fb["legs"][0]["ticker"] == "KXSILVERD-26DEC2413-T42.25"
    assert plan_fb["legs"][0]["price_cents"] == 40

    # 2B. Non-Crossing Guard when bid_2 = 44, ask_2 = 55 (spread 11 <= 12) -> clamp(min(45, 42, 52), 35, 48) = 42c < 44c
    tight_markets = [
        _mk("T42.00", 42.00, 44, 55),  # Leg 2 neighbor (ask 55 > 49, bid 44 <= 45)
        _mk("T42.25", 42.25, 45, 49),  # Leg 1 ATM (|49-50| = 1)
    ]
    plan_tight = KalshiTradingManager._select_dual_atm_pullback_pair(
        markets=tight_markets,
        predicted_dir="UP",
        bankroll_usd=1000.0,
        max_order_usd=50.0,
        remaining_daily_exposure_usd=200.0,
        consensus_sizing={"tier": "FULL", "vote_ratio_label": "3/3", "effective_multiplier": 1.0},
        signal_win_prob=0.85,
    )
    assert plan_tight["available"] is True
    assert plan_tight["legs"][0]["ticker"] == "KXSILVERD-26DEC2413-T42.25"
    assert plan_tight["legs"][1]["price_cents"] == 42  # strictly < bid_2 (44)

    # 3. Execute Dual Basket in DRY_RUN mode: Leg 1 filled (no TP), Leg 2 RESTING ($0 filled cost, 11:30 ET expiry)
    mgr = KalshiTradingManager(data_dir=tmp_path / "kalshi_dual")
    exec_res = mgr.execute_dual_atm_pullback_basket(
        mode="dry_run",
        legs=[
            {
                "role": leg1["role"],
                "ticker": leg1["ticker"],
                "side": leg1["side"],
                "count": leg1["contracts"],
                "price_cents": leg1["price_cents"],
                "floor_strike": leg1["floor_strike"],
            },
            {
                "role": leg2["role"],
                "ticker": leg2["ticker"],
                "side": leg2["side"],
                "count": leg2["contracts"],
                "price_cents": leg2["price_cents"],
                "floor_strike": leg2["floor_strike"],
            },
        ],
        target_date="2026-12-24",
        predicted_dir="UP",
        sleep_fn=lambda _s: None,
    )
    assert exec_res["legs_executed"] == 2
    out_legs = exec_res["results"]
    assert len(out_legs) == 2
    assert out_legs[0]["auto_tp_cents"] is None
    assert out_legs[1]["order_status"] == "RESTING"
    assert out_legs[1]["cancel_after_et"] == "11:30"
    assert out_legs[1]["total_cost_usd"] == 0.0


def test_shared_kalshi_account_isolation_blocks_gold_orders_and_positions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(data_dir=tmp_path / "silver_iso")
    mgr: KalshiTradingManager = app.state.kalshi_manager

    # Pretend credentials exist so portfolio blotter queries mocked _request_kalshi
    monkeypatch.setattr(
        mgr,
        "_resolve_credentials_and_settings",
        lambda: {
            "has_credentials": True,
            "api_key_id": "test-shared-key-id",
            "private_key_pem": "MOCK",
            "env": "prod",
            "paper_bankroll_usd": 1000.0,
            "max_order_usd": 50.0,
            "max_daily_exposure_usd": 200.0,
        },
    )

    def _mock_request_kalshi(method: str, path: str = "", endpoint_path: str = "", **kwargs: Any) -> Dict[str, Any]:
        ep = path or endpoint_path
        if method == "DELETE":
            raise AssertionError(f"DELETE must never be called for Gold order: {ep}")
        if "/portfolio/balance" in ep:
            return {"balance": 150000, "portfolio_value": 42000}
        if "/portfolio/positions" in ep:
            return {
                "market_positions": [
                    {
                        "ticker": "KXGOLDD-26DEC2417-T2650",
                        "position": 12,
                        "market_exposure_dollars": "6.24",
                    },
                    {
                        "ticker": "KXGOLDW-26DEC2617-T2680",
                        "position": -5,
                        "market_exposure_dollars": "2.40",
                    },
                    {
                        "ticker": "KXSILVERD-26DEC2413-T42.25",
                        "position": 20,
                        "market_exposure_dollars": "10.40",
                    },
                ]
            }
        if ep.endswith("/portfolio/orders/ord-gold-live-1") or ep.endswith("/orders/ord-gold-live-1"):
            return {
                "order": {
                    "order_id": "ord-gold-live-1",
                    "ticker": "KXGOLDD-26DEC2417-T2640",
                    "status": "resting",
                    "remaining_count": 10,
                }
            }
        if "/portfolio/orders" in ep:
            return {
                "orders": [
                    {
                        "order_id": "ord-gold-live-1",
                        "ticker": "KXGOLDD-26DEC2417-T2640",
                        "side": "yes",
                        "action": "buy",
                        "status": "resting",
                        "yes_price": 45,
                        "remaining_count": 10,
                    },
                    {
                        "order_id": "ord-silver-live-1",
                        "ticker": "KXSILVERD-26DEC2413-T42.00",
                        "side": "yes",
                        "action": "buy",
                        "status": "resting",
                        "yes_price": 45,
                        "remaining_count": 15,
                    },
                ]
            }
        raise AssertionError(f"Unexpected Kalshi call: {method} {ep}")

    monkeypatch.setattr(mgr, "_request_kalshi", _mock_request_kalshi)

    # 1. Portfolio blotter ONLY exposes KXSILVERD/KXSILVERW and hides KXGOLDD/KXGOLDW completely
    blotter = mgr.fetch_portfolio_blotter()
    pos_tickers = [p["ticker"] for p in blotter["positions"]]
    ord_tickers = [o["ticker"] for o in blotter["resting_orders"]]
    assert pos_tickers == ["KXSILVERD-26DEC2413-T42.25"]
    assert ord_tickers == ["KXSILVERD-26DEC2413-T42.00"]
    assert blotter["gold_positions_count"] == 1

    # 2. Order payload builder & cancel_order strictly block KXGOLDD / KXGOLDW
    with pytest.raises(ValueError):
        build_v2_event_order_payload(
            ticker="KXGOLDD-26DEC2417-T2650",
            action="buy",
            outcome="YES",
            count=5,
            price_cents=50,
            client_order_id="sfp-should-fail",
        )

    ok_payload = build_v2_event_order_payload(
        ticker="KXSILVERD-26DEC2413-T42.25",
        action="buy",
        outcome="YES",
        count=5,
        price_cents=50,
    )
    assert ok_payload["client_order_id"].startswith("sfp-")

    # Attempting to cancel a Gold resting order is blocked BEFORE any DELETE hits Kalshi!
    with pytest.raises(ValueError):
        mgr.cancel_order("ord-gold-live-1", market_ticker="KXGOLDD-26DEC2417-T2640")
    with pytest.raises(ValueError):
        mgr.cancel_order("ord-gold-live-1")

    # 3. HTTP endpoint /api/kalshi/orderbook/{ticker} blocks KXGOLDD
    with TestClient(app) as client:
        r_ob = client.get("/api/kalshi/orderbook/KXGOLDD-26DEC2417-T2650")
        assert r_ob.status_code == 400


def test_silver_prices_and_fractional_strikes_above_50_usd(tmp_path: Path) -> None:
    """
    Verify that Silver prices, $0.25 fractional Kalshi strikes (e.g. 52.25 and 55.75),
    settlement projections, P0, weekly aggregation, XLSX export, and Live Implied Move
    preserve unconditional 2-decimal precision (`PRICE_DECIMALS = 2`) at prices >= $50.00
    (all the way up to $500.00) without ever rounding fractional strikes to integers.
    """
    assert validate_silver_price(52.25) == 52.25
    assert validate_silver_price(55.75) == 55.75
    assert validate_silver_price(185.75) == 185.75
    assert validate_silver_price(499.75) == 499.75

    from backend.weekly_aggregator import _fmt_price

    assert _fmt_price(52.0) == "52.00"
    assert _fmt_price(52.25) == "52.25"
    assert _fmt_price(55.5) == "55.50"
    assert _fmt_price(55.75) == "55.75"
    assert _fmt_price(185.75) == "185.75"

    app = create_app(data_dir=tmp_path / "silver_over_50")
    with TestClient(app) as client:
        # 1. Ingest 94-column Silver workbook starting at $52.25/oz (advancing past $55.75/oz) with WEEKLY rows
        over50_bytes = _build_94col_xlsx_bytes(
            start_price=52.25,
            settled_days=120,
            pending_days=5,
            include_weekly_rows=True,
        )
        r_up = client.post(
            "/api/datasets/silver/upload",
            files={
                "file": (
                    "silver_over_50_xagusd.xlsx",
                    over50_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert r_up.status_code == 200
        audit = r_up.json()["audit"]
        first_pending = audit["first_pending_date"]
        assert first_pending
        assert audit["weekly_first_pending_date"]

        # Verify weekly aggregated Parquet rows preserve exact 2-decimal strings above $50 (e.g. "52.25")
        r_wk_q = client.post(
            "/api/manual/query",
            json={
                "profile_id": "silver",
                "timeframe": "weekly",
                "target_date": audit["weekly_first_pending_date"],
                "full_columns": True,
            },
        )
        assert r_wk_q.status_code == 200
        wk_rows = [r for r in r_wk_q.json()["rows"] if r.get("actual_dir") in ("UP", "DOWN")]
        assert len(wk_rows) > 0
        for wk_r in wk_rows:
            for col_name in ("Open_Price", "Close_Price", "Price_Change"):
                val_str = wk_r["cells"][col_name]
                assert "." in val_str and len(val_str.split(".")[1]) == 2
                if col_name in ("Open_Price", "Close_Price"):
                    assert float(val_str) >= 50.0

        # 2. Test /api/auto/run at P0 = 52.25, P0 = 55.75, and P0 = 185.75 with $0.25 strike step
        for test_p0 in (52.25, 55.75, 185.75):
            r_auto = client.post(
                "/api/auto/run",
                json={
                    "profile_id": "silver",
                    "timeframe": "daily",
                    "target_date": first_pending,
                    "chain_id": "ens_ref3_aligned",
                    "strike_step": 0.25,
                    "custom_base_price": test_p0,
                },
            )
            assert r_auto.status_code == 200
            kt = r_auto.json()["kalshi_targets"]
            assert kt["base_price"] == test_p0
            assert kt["strike_step"] == 0.25
            assert kt["k_center"] == test_p0  # Exact .25 / .75 center, NEVER rounded to integer!

            ladder_strikes = [row["strike"] for row in kt["strike_ladder"]]
            assert test_p0 in ladder_strikes
            assert round(test_p0 - 0.25, 2) in ladder_strikes
            assert round(test_p0 + 0.25, 2) in ladder_strikes
            # Confirm fractional .25 and .75 strikes exist above $50
            assert any(abs((s * 100) % 100 - 25) < 1e-6 for s in ladder_strikes)
            assert any(abs((s * 100) % 100 - 75) < 1e-6 for s in ladder_strikes)

            for row in kt["strike_ladder"]:
                assert round(row["strike"], PRICE_DECIMALS) == row["strike"]
                assert round(row["bracket_upper"] - row["strike"], PRICE_DECIMALS) == 0.25

            for lvl_key in ("tp1", "tp2", "tp3"):
                lvl = kt.get(lvl_key)
                assert lvl is not None and lvl["price"] is not None
                assert lvl["price"] > 50.0
                assert round(lvl["price"], PRICE_DECIMALS) == lvl["price"]

        # 3. Verify XLSX Export Sheet 4 preserves [55.75, 56.00) fractional strikes above $50
        r_exp = client.post(
            "/api/export/xlsx",
            json={
                "profile_id": "silver",
                "target_date": first_pending,
                "custom_base_price": 55.75,
                "strike_step": 0.25,
            },
        )
        assert r_exp.status_code == 200
        wb_exp = openpyxl.load_workbook(io.BytesIO(r_exp.content), data_only=True)
        ws4 = wb_exp["Kalshi_Targets_Strikes"]
        ws4_values = [cell for row in ws4.iter_rows(values_only=True) for cell in row if cell is not None]
        assert 55.75 in ws4_values
        assert "[55.75, 56.00)" in ws4_values
        assert "[55.50, 55.75)" in ws4_values

    # 4. Kalshi Market Normalization, Live P0 Implied Move & DUAL_ATM_PULLBACK_V1 at $52.25 and $55.75
    def _mk_over50(strike: float, yes_bid: int, yes_ask: int) -> Dict[str, Any]:
        tkr_suffix = f"T{strike:.2f}".rstrip("0").rstrip(".")
        m = KalshiTradingManager._normalize_market_dict(
            {
                "ticker": f"KXSILVERD-26DEC2413-{tkr_suffix}",
                "event_ticker": "KXSILVERD-26DEC2413",
                "strike_type": "greater",
                "floor_strike": strike,
                "yes_bid": yes_bid,
                "yes_ask": yes_ask,
                "no_bid": 100 - yes_ask,
                "no_ask": 100 - yes_bid,
                "status": "active",
            },
            series_ticker="KXSILVERD",
        )
        m["is_tradable"] = True
        return m

    m_5225 = _mk_over50(52.25, 48, 52)
    m_5575 = _mk_over50(55.75, 49, 53)
    assert m_5225["floor_strike"] == 52.25
    assert m_5225["strike_display"] == "> $52.25"
    assert m_5575["floor_strike"] == 55.75
    assert m_5575["strike_display"] == "> $55.75"

    ladder_55 = [
        _mk_over50(55.25, 76, 80),
        _mk_over50(55.50, 62, 66),
        m_5575,  # 55.75 -> mid 51c
        _mk_over50(56.00, 36, 40),
        _mk_over50(56.25, 18, 22),
    ]
    p0_metrics_55 = compute_live_p0_board_metrics(
        markets=ladder_55,
        anchor_price_p0=55.75,
        predicted_dir="UP",
        fallback_atr_14d=DEFAULT_ATR_14D_USD,
    )
    assert p0_metrics_55["volatility_source"] == "KALSHI_LIVE_LADDER"
    assert p0_metrics_55["anchor_price_p0"] == 55.75
    assert p0_metrics_55["anchor_strike_val"] == 55.75
    assert p0_metrics_55["p0_implied_cents"] == 51.0
    assert 0.15 <= p0_metrics_55["live_implied_move_usd"] <= 5.00
    assert round(p0_metrics_55["live_implied_move_usd"], PRICE_DECIMALS) == p0_metrics_55["live_implied_move_usd"]

    # Verify DUAL_ATM_PULLBACK_V1 selects exact $52.25 / $52.00 and $55.75 / $55.50 fractional strikes
    ladder_52 = [
        _mk_over50(52.00, 61, 65),
        m_5225,
        _mk_over50(52.50, 34, 38),
    ]
    plan_52 = KalshiTradingManager._select_dual_atm_pullback_pair(
        markets=ladder_52,
        predicted_dir="UP",
        bankroll_usd=1000.0,
        max_order_usd=50.0,
        remaining_daily_exposure_usd=200.0,
        consensus_sizing={"tier": "FULL", "vote_ratio_label": "3/3", "effective_multiplier": 1.0},
        signal_win_prob=0.88,
    )
    assert plan_52["available"] is True
    assert plan_52["legs"][0]["floor_strike"] == 52.25
    assert plan_52["legs"][1]["floor_strike"] == 52.00

    plan_55 = KalshiTradingManager._select_dual_atm_pullback_pair(
        markets=ladder_55,
        predicted_dir="UP",
        bankroll_usd=1000.0,
        max_order_usd=50.0,
        remaining_daily_exposure_usd=200.0,
        consensus_sizing={"tier": "FULL", "vote_ratio_label": "3/3", "effective_multiplier": 1.0},
        signal_win_prob=0.88,
    )
    assert plan_55["available"] is True
    assert plan_55["legs"][0]["floor_strike"] == 55.75
    assert plan_55["legs"][0]["strike_display"] == "> $55.75"
    assert plan_55["legs"][1]["floor_strike"] == 55.50
    assert plan_55["legs"][1]["strike_display"] == "> $55.50"


def test_locked_silver_base1_daily_weekly_and_discovery_slot_preservation(tmp_path: Path) -> None:
    """
    Verify locked Silver Base 1 chains (Daily & Weekly), initial Discovery 1 & 2 defaults,
    permanent lock protection against overwrite/delete, and 100% preservation of existing
    user-saved discovery slots & Parquet dataset on an existing /app/data volume.
    """
    import json
    from backend.storage import StorageManager

    # 1. Fresh DATA_DIR initializes locked Silver Base 1 + initial Silver Discovery 1 & 2 defaults
    fresh_app = create_app(data_dir=tmp_path / "fresh_silver_chains")
    with TestClient(fresh_app) as client:
        d_res = client.get("/api/chains?timeframe=daily")
        assert d_res.status_code == 200
        d_json = d_res.json()
        d_chains = {c["id"]: c for c in d_json["chains"]}

        base1_d = d_chains["silver-weekly-90plus"]
        assert d_json["active_chain_id"] == "silver-weekly-90plus"
        assert base1_d["locked_builtin"] is True
        assert base1_d["min_samples"] == 5
        assert base1_d["order_mode"] == "priority"
        assert [(s["col_key"], s["mode"], float(s["tolerance"])) for s in base1_d["steps"]] == [
            ("DAY", "exact", 0.0),
            ("Fast5_Yang", "range", 2.8724),
            ("Air_Score", "range", 1.2312),
            ("Opposite_Weight", "range", 5.44),
            ("Opposite_Count", "range", 2.0),
            ("Earth_Count", "range", 1.0),
        ]

        disc1_d = d_chains["daily_discovery_1"]
        assert disc1_d["is_empty"] is False
        assert [(s["col_key"], s["mode"], float(s["tolerance"])) for s in disc1_d["steps"]] == [
            ("DAY", "exact", 0.0),
            ("Fast5_Yang", "range", 2.8724),
            ("Air_Score", "range", 1.2312),
            ("Opposite_Weight", "range", 9.52),
            ("Interaction_Regime", "exact", 0.0),
            ("Retro_Count", "range", 1.0),
        ]

        disc2_d = d_chains["daily_discovery_2"]
        assert disc2_d["is_empty"] is False
        assert [(s["col_key"], s["mode"], float(s["tolerance"])) for s in disc2_d["steps"]] == [
            ("DAY", "exact", 0.0),
            ("Air_Score", "range", 2.4624),
            ("Opposite_Pct", "range", 2.586),
            ("ELE-FINAL-2", "range", 1.0),
            ("ELE-P-4", "range", 1.0),
            ("ELE-FINAL-3", "exact", 0.0),
        ]

        w_res = client.get("/api/chains?timeframe=weekly")
        assert w_res.status_code == 200
        w_json = w_res.json()
        w_chains = {c["id"]: c for c in w_json["chains"]}

        base1_w = w_chains["silver-weekly-raw-default"]
        assert w_json["active_chain_id"] == "silver-weekly-raw-default"
        assert base1_w["locked_builtin"] is True
        assert base1_w["min_samples"] == 5
        assert base1_w["order_mode"] == "priority"
        assert [(s["col_key"], s["mode"], float(s["tolerance"])) for s in base1_w["steps"]] == [
            ("Friend_Weight", "range", 9.36),
            ("Channel_C_Score", "range", 11.19),
            ("ELE-PRIM-2", "range", 2.0),
            ("Yin_Score", "range", 10.5332),
            ("Channel_B_Score", "range", 23.98),
        ]

        disc1_w = w_chains["weekly_discovery_1"]
        assert disc1_w["is_empty"] is False
        assert [(s["col_key"], s["mode"], float(s["tolerance"])) for s in disc1_w["steps"]] == [
            ("ELE-PRIM-2", "exact", 0.0),
            ("ELE-FINAL-3", "exact", 0.0),
            ("ELE-P-4", "exact", 0.0),
            ("Astro_Power_Raw", "range", 70.637),
            ("Spread_C_vs_B", "range", 35.84),
        ]

        disc2_w = w_chains["weekly_discovery_2"]
        assert disc2_w["is_empty"] is False
        assert [(s["col_key"], s["mode"], float(s["tolerance"])) for s in disc2_w["steps"]] == [
            ("ELE-PRIM-2", "exact", 0.0),
            ("ELE-FINAL-3", "exact", 0.0),
            ("ELE-P-4", "exact", 0.0),
            ("Astro_Power_Raw", "range", 70.637),
        ]

        # Locked Base 1 cannot be overwritten or deleted
        r_ow = client.post(
            "/api/chains",
            json={
                "timeframe": "daily",
                "chain_id": "silver-weekly-90plus",
                "steps": [{"col_key": "DAY", "mode": "exact", "tolerance": 0.0, "enabled": True}],
            },
        )
        assert r_ow.status_code == 400
        r_del = client.post(
            "/api/chains",
            json={"timeframe": "daily", "delete_chain_id": "silver-weekly-90plus"},
        )
        assert r_del.status_code == 400

        # Explicit user clear on discovery slot keeps it empty until reset_defaults
        r_clr = client.post(
            "/api/chains",
            json={"timeframe": "daily", "delete_chain_id": "daily_discovery_1"},
        )
        assert r_clr.status_code == 200
        cleared_d1 = next(c for c in r_clr.json()["chains"] if c["id"] == "daily_discovery_1")
        assert cleared_d1["is_empty"] is True

    # 2. Existing /app/data volume migration (schema_version 4 -> 5) preserves user-saved discovery slots 100%
    existing_dir = tmp_path / "existing_app_data"
    (existing_dir / "datasets").mkdir(parents=True, exist_ok=True)
    custom_disc_steps = [{"col_key": "GEO-FIG", "mode": "exact", "tolerance": 0.0, "enabled": True}]
    with open(existing_dir / "priority_chains.json", "w", encoding="utf-8") as f:
        json.dump(
            {
                "schema_version": 4,
                "active_chain_id": "silver-weekly-90plus",
                "active_weekly_chain_id": "silver-weekly-raw-default",
                "chains": [
                    {
                        "id": "daily_discovery_1",
                        "timeframe": "daily",
                        "is_discovery_slot": True,
                        "is_empty": False,
                        "min_samples": 7,
                        "steps": custom_disc_steps,
                    },
                    {
                        "id": "weekly_discovery_2",
                        "timeframe": "weekly",
                        "is_discovery_slot": True,
                        "is_empty": False,
                        "min_samples": 6,
                        "steps": custom_disc_steps,
                    },
                ],
            },
            f,
        )

    st_mig = StorageManager(data_dir=existing_dir)
    d_mig = {c["id"]: c for c in st_mig.load_chains_state("daily")["chains"]}
    w_mig = {c["id"]: c for c in st_mig.load_chains_state("weekly")["chains"]}

    # Locked Base 1 upgraded to native Silver Rank #1
    assert d_mig["silver-weekly-90plus"]["steps"][1]["col_key"] == "Fast5_Yang"
    assert w_mig["silver-weekly-raw-default"]["steps"][0]["col_key"] == "Friend_Weight"
    assert w_mig["silver-weekly-raw-default"]["min_samples"] == 5

    # User's saved discovery slots in /app/data were NOT wiped
    assert d_mig["daily_discovery_1"]["steps"] == custom_disc_steps
    assert d_mig["daily_discovery_1"]["min_samples"] == 7
    assert w_mig["weekly_discovery_2"]["steps"] == custom_disc_steps
    assert w_mig["weekly_discovery_2"]["min_samples"] == 6


def test_series_ticker_discovery_early_holiday_1345_and_sub50_quarter_strikes_and_consensus_multipliers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Verify open event discovery for KXSILVERD / KXSILVERW runs strictly via `series_ticker`
    without assuming a fixed `-17` suffix, accurately parsing early holiday closes (`13:45 EST`
    on `KXSILVERD-26DEC2413`), `< $50` 2-decimal `$0.25` strikes (`38.25`, `38.50`, `38.75`, `39.00`),
    and consensus budget multipliers (`3/3 -> 1.0x`, `2/3 -> 0.50x`).
    """
    from zoneinfo import ZoneInfo
    from backend.smart_narrowing import SmartNarrowingEngine

    c3 = SmartNarrowingEngine.build_consensus_sizing_meta(
        predicted_dir="UP",
        is_ensemble=True,
        ensemble_meta={"agree_count": 3, "total_members": 3},
        consensus_sizing_enabled=True,
    )
    assert c3["multiplier"] == 1.0
    assert c3["effective_multiplier"] == 1.0

    c2 = SmartNarrowingEngine.build_consensus_sizing_meta(
        predicted_dir="UP",
        is_ensemble=True,
        ensemble_meta={"agree_count": 2, "total_members": 3},
        consensus_sizing_enabled=True,
    )
    assert c2["multiplier"] == 0.5
    assert c2["effective_multiplier"] == 0.5

    app = create_app(data_dir=tmp_path / "holiday_series_discovery")
    with TestClient(app) as client:
        # Ingest Silver dataset whose pending dates include an early-close date
        silver_bytes = _build_94col_xlsx_bytes(start_price=38.25, settled_days=30, pending_days=3)
        r_up = client.post(
            "/api/datasets/silver/upload",
            files={
                "file": (
                    "silver_sub50_holiday.xlsx",
                    silver_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert r_up.status_code == 200
        pending_date = r_up.json()["audit"]["first_pending_date"]
        dt_obj = datetime.date.fromisoformat(pending_date)
        mon_abbr = dt_obj.strftime("%b").upper()
        # Non-17 early holiday event ticker suffix `13` settling at 13:45 ET!
        early_ev_ticker = f"KXSILVERD-{str(dt_obj.year)[2:]}{mon_abbr}{dt_obj.day:02d}13"
        close_iso_utc = (
            datetime.datetime(dt_obj.year, dt_obj.month, dt_obj.day, 13, 45, 0, tzinfo=ZoneInfo("America/New_York"))
            .astimezone(datetime.timezone.utc)
            .strftime("%Y-%m-%dT%H:%M:%SZ")
        )

        raw_holiday_markets = [
            {
                "ticker": f"{early_ev_ticker}-T38.25",
                "event_ticker": early_ev_ticker,
                "series_ticker": "KXSILVERD",
                "strike_type": "greater",
                "floor_strike": 38.25,
                "yes_bid": 61,
                "yes_ask": 65,
                "no_bid": 35,
                "no_ask": 39,
                "status": "active",
                "close_time": close_iso_utc,
            },
            {
                "ticker": f"{early_ev_ticker}-T38.50",
                "event_ticker": early_ev_ticker,
                "series_ticker": "KXSILVERD",
                "strike_type": "greater",
                "floor_strike": 38.50,
                "yes_bid": 48,
                "yes_ask": 52,
                "no_bid": 48,
                "no_ask": 52,
                "status": "active",
                "close_time": close_iso_utc,
            },
            {
                "ticker": f"{early_ev_ticker}-T38.75",
                "event_ticker": early_ev_ticker,
                "series_ticker": "KXSILVERD",
                "strike_type": "greater",
                "floor_strike": 38.75,
                "yes_bid": 34,
                "yes_ask": 38,
                "no_bid": 62,
                "no_ask": 66,
                "status": "active",
                "close_time": close_iso_utc,
            },
            {
                "ticker": f"{early_ev_ticker}-T39",
                "event_ticker": early_ev_ticker,
                "series_ticker": "KXSILVERD",
                "strike_type": "greater",
                "floor_strike": 39.00,
                "yes_bid": 20,
                "yes_ask": 24,
                "no_bid": 76,
                "no_ask": 80,
                "status": "active",
                "close_time": close_iso_utc,
            },
        ]

        queried_endpoints: List[tuple[str, Dict[str, Any]]] = []

        def _mock_cached_public_get(
            cache_key: str,
            endpoint_path: str,
            params: Dict[str, Any] | None = None,
            force_refresh: bool = False,
        ) -> Dict[str, Any]:
            p = dict(params or {})
            queried_endpoints.append((endpoint_path, p))
            if endpoint_path == "/markets" and p.get("series_ticker") == "KXSILVERD":
                return {"markets": raw_holiday_markets}
            if endpoint_path == "/markets" and p.get("series_ticker") == "KXSILVERW":
                return {"markets": []}
            if endpoint_path == "/events" and p.get("series_ticker") == "KXSILVERD":
                return {
                    "events": [
                        {
                            "event_ticker": early_ev_ticker,
                            "series_ticker": "KXSILVERD",
                            "title": f"Silver price on {pending_date} at 1:45 PM ET?",
                            "sub_title": f"{pending_date} at 1:45 PM ET",
                            "strike_date": close_iso_utc,
                        }
                    ]
                }
            if endpoint_path == "/events" and p.get("series_ticker") == "KXSILVERW":
                return {"events": []}
            if endpoint_path == f"/events/{early_ev_ticker}":
                return {
                    "event": {
                        "event_ticker": early_ev_ticker,
                        "series_ticker": "KXSILVERD",
                        "title": f"Silver price on {pending_date} at 1:45 PM ET?",
                        "sub_title": f"{pending_date} at 1:45 PM ET",
                        "strike_date": close_iso_utc,
                    },
                    "markets": raw_holiday_markets,
                }
            raise AssertionError(f"Unexpected public endpoint: {endpoint_path} {p}")

        mgr: KalshiTradingManager = app.state.kalshi_manager
        monkeypatch.setattr(mgr, "_cached_public_get", _mock_cached_public_get)

        # 1. Autopilot _discover_open_event_and_pending_target finds early 13:45 ET event via series_ticker
        prof, pq_path = app.state.autopilot._resolve_active_profile_and_parquet()
        open_ev, matched_date, skip_note = app.state.autopilot._discover_open_event_and_pending_target(
            prof=prof,
            pq_path=pq_path,
            timeframe="daily",
            now_utc=datetime.datetime.now(datetime.timezone.utc),
        )
        assert skip_note is None
        assert matched_date == pending_date
        assert open_ev is not None
        assert open_ev["event_ticker"] == early_ev_ticker
        assert "13:45" in str(open_ev["settlement_time_et"])
        assert [m["floor_strike"] for m in open_ev["markets"]] == [38.25, 38.50, 38.75, 39.00]
        assert any(ep == "/markets" and prm.get("series_ticker") == "KXSILVERD" for ep, prm in queried_endpoints)

        # 2. Verify 3/3 (1.0x -> $50.00) vs 2/3 (0.50x -> $25.00) budget sizing on <$50 $0.25 strikes
        plan_3of3 = mgr._select_dual_atm_pullback_pair(
            markets=open_ev["markets"],
            predicted_dir="UP",
            bankroll_usd=1010.0,
            max_order_usd=50.0,
            remaining_daily_exposure_usd=201.0,
            consensus_sizing=c3,
            signal_win_prob=0.90,
        )
        plan_2of3 = mgr._select_dual_atm_pullback_pair(
            markets=open_ev["markets"],
            predicted_dir="UP",
            bankroll_usd=1010.0,
            max_order_usd=50.0,
            remaining_daily_exposure_usd=201.0,
            consensus_sizing=c2,
            signal_win_prob=0.90,
        )
        assert plan_3of3["available"] is True and plan_2of3["available"] is True
        assert plan_3of3["recommended_budget_usd"] == 50.0
        assert plan_2of3["recommended_budget_usd"] == 25.0
        assert plan_3of3["legs"][0]["floor_strike"] == 38.50
        assert plan_3of3["legs"][1]["floor_strike"] == 38.25
        assert plan_3of3["legs"][1]["cancel_after_et"] == "11:30"


def test_autopilot_1130_cancel_and_client_order_id_strictly_isolated_from_gold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Guarantee 100% shared-account isolation between Silver and Gold:
    1. Silver `client_order_id` always starts with `sfp-` and rejects any `gfp` / `gfp-*` ID.
    2. `cancel_order` blocks DELETE even if a Silver `market_ticker` was passed when the live
       order on Kalshi actually belongs to `KXGOLDD`/`KXGOLDW` or carries `client_order_id="gfp-*"`.
    3. Autopilot `11:30 ET` Leg 2 auto-expiration cancels ONLY `KXSILVERD`/`KXSILVERW` (`sfp-*`)
       resting orders and NEVER cancels or touches `KXGOLDD`/`KXGOLDW` (`gfp-*`) orders.
    """
    from zoneinfo import ZoneInfo

    # 1. client_order_id prefix enforcement
    with pytest.raises(ValueError):
        build_v2_event_order_payload(
            ticker="KXSILVERD-26DEC2413-T38.50",
            action="buy",
            outcome="YES",
            count=5,
            price_cents=50,
            client_order_id="gfp-p1-foreign-gold",
        )
    auto_prefixed = build_v2_event_order_payload(
        ticker="KXSILVERD-26DEC2413-T38.50",
        action="buy",
        outcome="YES",
        count=5,
        price_cents=50,
        client_order_id="custom123",
    )
    assert auto_prefixed["client_order_id"] == "sfp-custom123"

    app = create_app(data_dir=tmp_path / "iso_1130_cancel")
    mgr: KalshiTradingManager = app.state.kalshi_manager
    ap = app.state.autopilot

    monkeypatch.setattr(
        mgr,
        "_resolve_credentials_and_settings",
        lambda: {
            "has_credentials": True,
            "api_key_id": "shared-acct-key",
            "private_key_pem": "MOCK",
            "env": "prod",
            "paper_bankroll_usd": 1010.0,
            "max_order_usd": 50.0,
            "max_daily_exposure_usd": 201.0,
        },
    )

    deleted_order_ids: List[str] = []

    def _mock_kalshi_req(method: str, path: str = "", endpoint_path: str = "", **kwargs: Any) -> Dict[str, Any]:
        ep = path or endpoint_path
        if method == "DELETE":
            oid_del = ep.rsplit("/", 1)[-1]
            if "gold" in oid_del:
                raise AssertionError(f"CRITICAL ISOLATION BREACH: attempted DELETE on Gold order {oid_del}!")
            deleted_order_ids.append(oid_del)
            return {
                "order": {
                    "order_id": oid_del,
                    "ticker": "KXSILVERD-26DEC2413-T38.25",
                    "client_order_id": "sfp-pbk-silver2",
                    "status": "canceled",
                    "fill_count": 0,
                    "remaining_count": 0,
                }
            }
        if "/portfolio/balance" in ep:
            return {"balance": 125000, "portfolio_value": 45000}
        if "/portfolio/positions" in ep:
            return {
                "market_positions": [
                    {"ticker": "KXGOLDD-26DEC2417-T2650", "position": 30, "market_exposure_dollars": "15.00"},
                    {"ticker": "KXSILVERD-26DEC2413-T38.50", "position": 40, "market_exposure_dollars": "20.80"},
                ]
            }
        if ep.endswith("/orders/ord-gold-sneaky"):
            return {
                "order": {
                    "order_id": "ord-gold-sneaky",
                    "ticker": "KXGOLDD-26DEC2417-T2640",
                    "client_order_id": "gfp-pbk-gold2",
                    "status": "resting",
                    "fill_count": 0,
                    "remaining_count": 20,
                }
            }
        if ep.endswith("/orders/ord-gfp-cid"):
            return {
                "order": {
                    "order_id": "ord-gfp-cid",
                    "ticker": "KXSILVERD-26DEC2413-T38.25",
                    "client_order_id": "gfp-foreign-id",
                    "status": "resting",
                    "fill_count": 0,
                    "remaining_count": 10,
                }
            }
        if ep.endswith("/orders/ord-silver-pbk-2"):
            st_now = "canceled" if "ord-silver-pbk-2" in deleted_order_ids else "resting"
            rem_now = 0 if "ord-silver-pbk-2" in deleted_order_ids else 24
            return {
                "order": {
                    "order_id": "ord-silver-pbk-2",
                    "ticker": "KXSILVERD-26DEC2413-T38.25",
                    "client_order_id": "sfp-pbk-silver2",
                    "status": st_now,
                    "fill_count": 0,
                    "remaining_count": rem_now,
                }
            }
        if "/portfolio/orders" in ep:
            return {
                "orders": [
                    {
                        "order_id": "ord-gold-sneaky",
                        "client_order_id": "gfp-pbk-gold2",
                        "ticker": "KXGOLDD-26DEC2417-T2640",
                        "side": "yes",
                        "action": "buy",
                        "status": "resting",
                        "yes_price": 45,
                        "remaining_count": 20,
                    },
                    {
                        "order_id": "ord-silver-pbk-2",
                        "client_order_id": "sfp-pbk-silver2",
                        "ticker": "KXSILVERD-26DEC2413-T38.25",
                        "side": "yes",
                        "action": "buy",
                        "status": "resting",
                        "yes_price": 45,
                        "remaining_count": 24,
                    },
                ]
            }
        return {}

    monkeypatch.setattr(mgr, "_request_kalshi", _mock_kalshi_req)
    monkeypatch.setattr(
        mgr,
        "_cached_public_get",
        lambda cache_key, endpoint_path, params=None, force_refresh=False: {
            "market": {
                "ticker": "KXSILVERD-26DEC2413-T38.25",
                "event_ticker": "KXSILVERD-26DEC2413",
                "strike_type": "greater",
                "floor_strike": 38.25,
                "yes_bid": 58,
                "yes_ask": 62,
                "no_bid": 38,
                "no_ask": 42,
                "status": "active",
            }
        },
    )

    # 2. Even if caller passes a Silver market_ticker, cancel_order verifies live order status & blocks Gold/gfp!
    with pytest.raises(ValueError):
        mgr.cancel_order("ord-gold-sneaky", market_ticker="KXSILVERD-26DEC2413-T38.25")
    with pytest.raises(ValueError):
        mgr.cancel_order("ord-gfp-cid", market_ticker="KXSILVERD-26DEC2413-T38.25")
    assert deleted_order_ids == []

    # 3. Seed an OPEN LIVE Silver report AND a corrupted/foreign Gold report, then run 11:30 ET sweep at 11:31 ET
    ap._save_reports(
        [
            {
                "report_id": "rep-foreign-gold-must-ignore",
                "target_date": "2026-12-24",
                "timeframe": "daily",
                "event_ticker": "KXGOLDD-26DEC2417",
                "execution_mode": "LIVE",
                "status": "OPEN",
                "legs": [
                    {
                        "role": "pullback_limit",
                        "ticker": "KXGOLDD-26DEC2417-T2640",
                        "side": "YES",
                        "order_id": "ord-gold-sneaky",
                        "client_order_id": "gfp-pbk-gold2",
                        "requested_contracts": 20,
                        "contracts": 20,
                        "filled_contracts": 0,
                        "remaining_contracts": 20,
                        "entry_price_cents": 45,
                        "cancel_after_et": "11:30",
                        "order_status": "RESTING",
                        "leg_status": "RESTING",
                    }
                ],
            },
            {
                "report_id": "rep-silver-live-20261224",
                "target_date": "2026-12-24",
                "timeframe": "daily",
                "event_ticker": "KXSILVERD-26DEC2413",
                "execution_mode": "LIVE",
                "status": "OPEN",
                "legs": [
                    {
                        "role": "atm_50",
                        "ticker": "KXSILVERD-26DEC2413-T38.50",
                        "side": "YES",
                        "order_id": "ord-silver-p1",
                        "client_order_id": "sfp-p1-silver1",
                        "requested_contracts": 40,
                        "contracts": 40,
                        "filled_contracts": 40,
                        "remaining_contracts": 0,
                        "entry_price_cents": 52,
                        "total_cost_usd": 21.50,
                        "fee_dollars": 0.70,
                        "order_status": "FILLED",
                        "leg_status": "OPEN",
                    },
                    {
                        "role": "pullback_limit",
                        "ticker": "KXSILVERD-26DEC2413-T38.25",
                        "side": "YES",
                        "order_id": "ord-silver-pbk-2",
                        "client_order_id": "sfp-pbk-silver2",
                        "requested_contracts": 24,
                        "contracts": 24,
                        "filled_contracts": 0,
                        "remaining_contracts": 24,
                        "entry_price_cents": 45,
                        "committed_cost_usd": 11.01,
                        "total_cost_usd": 0.0,
                        "cancel_after_et": "11:30",
                        "order_status": "RESTING",
                        "leg_status": "RESTING",
                    },
                ],
            },
        ]
    )

    dt_1131_et = datetime.datetime(2026, 12, 24, 11, 31, 0, tzinfo=ZoneInfo("America/New_York")).astimezone(
        datetime.timezone.utc
    )
    rec_sum = ap.reconcile_open_positions(now_utc=dt_1131_et)
    assert rec_sum["checked_open_reports"] == 1
    assert deleted_order_ids == ["ord-silver-pbk-2"]

    saved_reps = {r["report_id"]: r for r in ap._load_reports()}
    assert saved_reps["rep-foreign-gold-must-ignore"]["legs"][0]["leg_status"] == "RESTING"
    silver_leg2 = saved_reps["rep-silver-live-20261224"]["legs"][1]
    assert silver_leg2["leg_status"] == "CANCELED"
    assert silver_leg2["order_status"] == "CANCELED"
    assert silver_leg2["total_cost_usd"] == 0.0
    assert silver_leg2["committed_cost_usd"] == 0.0



