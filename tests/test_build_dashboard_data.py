"""Unit tests for dosewatch/src/build_dashboard_data.py.

Every test builds tiny, hand-made inputs, so none of them need the gitignored
datasets/ folder and they all run in CI. Pattern: Arrange -> Act -> Assert.
"""

import pandas as pd
import pytest

from build_dashboard_data import (
    DRIVER_META,
    FLAT_COLS,
    MIN_PENTA1,
    MONTHS,
    TOP_N_DRIVERS,
    assign_band,
    build_district_records,
    build_histogram,
    build_national,
    build_states,
    compute_drivers,
    compute_thresholds,
    enforce_funnel_monotonicity,
    extract_state_from_filename,
    finalize,
    flat_month_columns,
    numericize,
    pivot_codes,
    safe_div,
)


def make_record(**overrides):
    """A minimal district record (the dict shape build_district_records produces).
    Pass keyword arguments to change only the fields a test cares about."""
    record = {
        "district": "Patna", "state": "Bihar",
        "penta1": 1000, "penta3": 800, "children_missed": 200,
        "dropout": 0.2, "band": "ontrack",
        "leak_12": 0.1, "leak_23": 0.1,
        "urban_share": 0.3, "private_share": 0.1,
        "volatility": 0.2, "seasonal_dip": 0.3, "trend": 0.01,
    }
    record.update(overrides)
    return record


def make_district_year(rows):
    """Build the district-year DataFrame that build_district_records expects.
    Each row only needs to give the fields it cares about; the rest get defaults."""
    defaults = {
        "District_clean": "PATNA", "State_clean": "BIHAR", "fiscal_year": "2019-2020",
        "penta1": 1000.0, "penta2": 900.0, "penta3": 750.0,
        "penta1_monthly": [100.0] * 12, "penta1_private": 100.0, "penta1_urban": 300.0,
    }
    return pd.DataFrame([{**defaults, **row} for row in rows])


# 12 months x 5 suffixes + 5 annual columns, plus District/Code/Description/Marker.
def test_flat_month_columns_count():
    assert len(flat_month_columns()) == 65
    assert len(FLAT_COLS) == 69


def test_extract_state_from_filename():
    assert extract_state_from_filename("data/Uttar  Pradesh.xls") == "UTTAR PRADESH"


def test_safe_div_normal():
    assert safe_div(10, 4) == 2.5


# Dividing by zero must return 0.0 instead of crashing.
@pytest.mark.parametrize("a, b", [(5, 0), (0, 0)])
def test_safe_div_by_zero_returns_zero(a, b):
    assert safe_div(a, b) == 0.0



# Numeric text becomes a number, junk becomes 0, text columns are left alone.
def test_numericize_turns_junk_into_zero():
    row = {col: "abc" for col in FLAT_COLS}
    row["District"] = "Patna"
    row["April_Total"] = "12"
    df = pd.DataFrame([row])

    result = numericize(df)

    assert result.loc[0, "April_Total"] == 12.0
    assert result.loc[0, "May_Total"] == 0.0
    assert result.loc[0, "District"] == "Patna"


# Penta2 (9.1.7) is missing from the input, so it should come out as 0 rather than crash.
def test_pivot_codes_maps_codes_and_fills_missing_dose():
    base = {"District_clean": "PATNA", "State_clean": "BIHAR", "fiscal_year": "2019-2020"}
    month_cols = {f"{m}_Total": 10.0 for m in MONTHS}
    grouped = pd.DataFrame([
        {**base, "Code": "9.1.6", **month_cols,
         "Annual_Total": 1000.0, "Annual_Private": 100.0, "Annual_Urban": 300.0},
        {**base, "Code": "9.1.8", **month_cols,
         "Annual_Total": 750.0, "Annual_Private": 0.0, "Annual_Urban": 0.0},
    ])

    result = pivot_codes(grouped)

    assert len(result) == 1
    row = result.iloc[0]
    assert row["penta1"] == 1000.0
    assert row["penta2"] == 0.0
    assert row["penta3"] == 750.0
    assert row["penta1_monthly"] == [10.0] * 12
    assert row["penta1_private"] == 100.0
    assert row["penta1_urban"] == 300.0


# A later dose can't exceed an earlier one; the clamp must chain, and valid rows stay unchanged.
def test_enforce_funnel_monotonicity_clamps_chain():
    df = pd.DataFrame({"penta1": [100, 100], "penta2": [150, 90], "penta3": [200, 80]})

    result = enforce_funnel_monotonicity(df)

    assert list(result.iloc[0]) == [100, 100, 100]
    assert list(result.iloc[1]) == [100, 90, 80]



# Exactly MIN_PENTA1 (100) is kept and 99 is dropped. Boundaries are where off-by-one bugs live.
@pytest.mark.parametrize("penta1, included", [(MIN_PENTA1, True), (MIN_PENTA1 - 1, False)])
def test_min_penta1_boundary(penta1, included):
    df = make_district_year([{"penta1": penta1, "penta2": penta1, "penta3": penta1}])

    records = build_district_records(df)

    assert (len(records) == 1) == included


# p1=1000, p2=900, p3=750 -> dropout 0.25, leak_12 0.1, leak_23 150/900, 250 children missed.
def test_district_record_maths():
    df = make_district_year([{"District_clean": "PATNA",
                              "penta1": 1000.0, "penta2": 900.0, "penta3": 750.0}])

    r = build_district_records(df)[0]

    assert r["district"] == "Patna"
    assert r["dropout"] == 0.25
    assert r["leak_12"] == 0.1
    assert r["leak_23"] == pytest.approx(0.1667, abs=1e-4)
    assert r["children_missed"] == 250


def test_trend_is_none_with_only_one_year():
    df = make_district_year([{"fiscal_year": "2019-2020"}])

    r = build_district_records(df)[0]

    assert r["trend"] is None
    assert len(r["series"]) == 1


# Dropout goes from 0.10 (2017-18) to 0.25 (2019-20), so the trend is +0.15.
def test_trend_is_last_minus_first_dropout():
    df = make_district_year([
        {"fiscal_year": "2017-2018", "penta1": 1000.0, "penta2": 950.0, "penta3": 900.0},
        {"fiscal_year": "2019-2020", "penta1": 1000.0, "penta2": 900.0, "penta3": 750.0},
    ])

    r = build_district_records(df)[0]

    assert [s["year"] for s in r["series"]] == ["2017-2018", "2019-2020"]
    assert r["trend"] == pytest.approx(0.15)


def test_missing_monthly_falls_back_to_zeros():
    df = make_district_year([{"penta1_monthly": None}])

    r = build_district_records(df)[0]

    assert r["monthly"] == [0] * 12


def test_negative_monthly_counts_are_clamped():
    monthly = [100.0] * 11 + [-50.0]
    df = make_district_year([{"penta1_monthly": monthly}])

    r = build_district_records(df)[0]

    assert min(r["monthly"]) == 0


# 11 latest-year districts with dropout 0.0..1.0 give the 80th/55th percentiles 0.8/0.55.
def test_compute_thresholds_uses_only_latest_year_and_big_districts():
    rows = [{"District_clean": f"D{k}", "fiscal_year": "2019-2020",
             "penta1": 1000.0, "penta2": 1000.0, "penta3": 1000.0 - 100 * k}
            for k in range(11)]
    rows.append({"District_clean": "OLD", "fiscal_year": "2017-2018",
                 "penta1": 1000.0, "penta2": 1000.0, "penta3": 10.0})
    rows.append({"District_clean": "TINY", "fiscal_year": "2019-2020",
                 "penta1": 50.0, "penta2": 50.0, "penta3": 0.0})
    df = make_district_year(rows)

    threshold_high, threshold_watch = compute_thresholds(df)

    assert threshold_high == pytest.approx(0.8)
    assert threshold_watch == pytest.approx(0.55)


# A value exactly on a threshold belongs to the higher band.
@pytest.mark.parametrize("dropout, expected", [
    (0.3, "high"),
    (0.2999, "watch"),
    (0.2, "watch"),
    (0.1999, "ontrack"),
])
def test_assign_band_boundaries(dropout, expected):
    assert assign_band(dropout, threshold_high=0.3, threshold_watch=0.2) == expected


# Worst dropout first, ranks 1..N, bands assigned.
def test_finalize_ranks_and_sorts():
    records = [make_record(district="A", dropout=0.1),
               make_record(district="B", dropout=0.5),
               make_record(district="C", dropout=0.25)]

    result = finalize(records, threshold_high=0.4, threshold_watch=0.2)

    assert [r["rank"] for r in result] == [1, 2, 3]
    assert [r["district"] for r in result] == ["B", "C", "A"]
    assert [r["band"] for r in result] == ["high", "watch", "ontrack"]

# 20 bins need 21 edges, and every district must land in some bin.
def test_histogram_shape():
    h = build_histogram([make_record(dropout=0.1), make_record(dropout=0.3)])

    assert len(h["edges"]) == 21
    assert h["edges"][0] == 0.0
    assert h["edges"][-1] == 0.5
    assert sum(h["counts"]) == 2


def test_histogram_empty_input():
    assert build_histogram([])["counts"] == [0] * 20


# Values past the last edge are clamped into the last bin instead of raising IndexError.
@pytest.mark.parametrize("dropout, expected_bin", [(0.0, 0), (0.5, 19), (1.0, 19)])
def test_histogram_extremes(dropout, expected_bin):
    counts = build_histogram([make_record(dropout=dropout)])["counts"]

    assert counts.index(1) == expected_bin


@pytest.mark.parametrize("dropout", [0.025, 0.05, 0.1])
def test_histogram_value_lands_in_its_own_bin(dropout):
    h = build_histogram([make_record(dropout=dropout)])
    i = h["counts"].index(1)

    assert h["edges"][i] <= dropout < h["edges"][i + 1]


@pytest.mark.xfail(strict=True, reason=(
    "Known bug: floating-point truncation. 0.075 / 0.025 == 2.9999999999999996 "
    "and int() rounds it down to bin 2. Fix build_histogram, then delete this marker."
))
@pytest.mark.parametrize("dropout", [0.075, 0.175])
def test_histogram_value_lands_in_its_own_bin_float_edge(dropout):
    h = build_histogram([make_record(dropout=dropout)])
    i = h["counts"].index(1)

    assert h["edges"][i] <= dropout < h["edges"][i + 1]


# National totals must equal the sum of the districts, and the band counts must add up.
def test_build_national_totals():
    records = [
        make_record(penta1=1000, penta3=600, children_missed=400, band="high"),
        make_record(penta1=2000, penta3=1700, children_missed=300, band="watch"),
        make_record(penta1=500, penta3=480, children_missed=20, band="ontrack"),
    ]

    n = build_national(records, threshold_high=0.3, threshold_watch=0.1)

    assert n["districts"] == 3
    assert n["high"] + n["watch"] + n["ontrack"] == n["districts"]
    assert n["penta1"] == 3500
    assert n["penta3"] == 2780
    assert n["children_missed"] == 720
    assert n["dropout"] == pytest.approx((3500 - 2780) / 3500, abs=1e-4)
    assert (n["threshold_high"], n["threshold_watch"]) == (0.3, 0.1)


# Bihar's two districts combine to dropout (2000 - 1600) / 2000 = 0.2, so it sorts above Goa.
def test_build_states_groups_and_sorts():
    records = [
        make_record(state="Bihar", penta1=1000, penta3=900, children_missed=100, band="watch"),
        make_record(state="Bihar", penta1=1000, penta3=700, children_missed=300, band="high"),
        make_record(state="Goa", penta1=500, penta3=490, children_missed=10, band="ontrack"),
    ]

    states = build_states(records)

    assert [s["state"] for s in states] == ["Bihar", "Goa"]
    bihar = states[0]
    assert bihar["districts"] == 2
    assert bihar["penta1"] == 2000
    assert bihar["high"] == 1
    assert bihar["watch"] == 1
    assert bihar["dropout"] == pytest.approx(0.2)


