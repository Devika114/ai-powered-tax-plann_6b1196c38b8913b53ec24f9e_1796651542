"""Accuracy tests for the tax engine (FY 2025-26).
Run with:  python -m pytest -v
"""
import pytest

from recommendations import get_recommendations
from tax_engine import (
    calculate_hra_exemption,
    calculate_new_regime,
    calculate_old_regime,
    compare_regimes,
    validate_input,
)


# ---------- New regime ----------
def test_new_regime_zero_tax_up_to_12_75_lakh():
    """12.75L salary - 75k std deduction = 12L taxable -> rebate -> 0 tax."""
    assert calculate_new_regime({"salary": 12_75_000})["total_tax"] == 0


def test_new_regime_15_lakh_salary():
    """ClearTax example: 15L salary -> Rs. 97,500 (incl. cess)."""
    assert calculate_new_regime({"salary": 15_00_000})["total_tax"] == 97_500


def test_new_regime_marginal_relief_just_above_12_lakh():
    """Taxable 12.25L: slab tax 63,750 is limited to 25,000 (+4% cess)."""
    r = calculate_new_regime({"salary": 13_00_000})
    assert r["marginal_relief"] == 38_750
    assert r["total_tax"] == 26_000


def test_new_regime_ignores_80c():
    a = calculate_new_regime({"salary": 20_00_000})
    b = calculate_new_regime({"salary": 20_00_000, "section_80c": 1_50_000})
    assert a["total_tax"] == b["total_tax"]


def test_new_regime_surcharge_applies_above_50_lakh():
    """60L salary: 13,57,500 tax + 10% surcharge + 4% cess = 15,52,980."""
    assert calculate_new_regime({"salary": 60_00_000})["total_tax"] == 15_52_980


# ---------- Old regime ----------
def test_old_regime_zero_tax_when_taxable_is_5_lakh():
    assert calculate_old_regime({"salary": 5_50_000})["total_tax"] == 0


def test_old_regime_10_lakh_with_80c():
    """Taxable 8L -> 12,500 + 60,000 = 72,500 + 4% cess = 75,400."""
    r = calculate_old_regime({"salary": 10_00_000, "section_80c": 1_50_000})
    assert r["taxable_income"] == 8_00_000
    assert r["total_tax"] == 75_400


def test_old_regime_80c_limit_is_capped():
    r = calculate_old_regime({"salary": 10_00_000, "section_80c": 3_00_000})
    assert r["deductions"]["80C"]["claimed"] == 3_00_000
    assert r["deductions"]["80C"]["allowed"] == 1_50_000


def test_old_regime_senior_citizen_higher_exemption():
    """Age 65, 6L salary: taxable 5.5L -> 20,000 + cess = 20,800."""
    r = calculate_old_regime({"salary": 6_00_000, "age": 65})
    assert r["total_tax"] == 20_800


def test_hra_exemption_formula():
    d = validate_input({"salary": 12_00_000, "basic_salary": 6_00_000,
                        "hra_received": 3_00_000, "rent_paid": 2_40_000,
                        "metro_city": True})
    assert calculate_hra_exemption(d) == 1_80_000   # rent - 10% basic


def test_home_loan_interest_limit():
    r = calculate_old_regime({"salary": 20_00_000, "home_loan_interest": 5_00_000})
    assert r["exemptions"]["home_loan_interest_24b"] == 2_00_000


# ---------- Comparison ----------
def test_clear_tax_example_both_regimes():
    """25L salary, HRA 4L, 80C 1.5L, 80D 25k -> New 3,19,800 / Old 3,90,000."""
    r = compare_regimes({"salary": 25_00_000, "hra_exemption": 4_00_000,
                         "section_80c": 1_50_000, "section_80d_self": 25_000})
    assert r["new_regime"]["total_tax"] == 3_19_800
    assert r["old_regime"]["total_tax"] == 3_90_000
    assert r["recommended_regime"] == "new"
    assert r["tax_saving"] == 70_200


def test_old_regime_wins_with_heavy_deductions():
    r = compare_regimes({
        "salary": 20_00_000, "hra_exemption": 3_00_000,
        "section_80c": 1_50_000, "section_80ccd_1b": 50_000,
        "section_80d_self": 25_000, "section_80d_parents": 25_000,
        "home_loan_interest": 2_00_000})
    assert r["recommended_regime"] == "old"
    assert r["old_regime"]["total_tax"] < r["new_regime"]["total_tax"]


# ---------- Validation ----------
@pytest.mark.parametrize("bad", [
    {"salary": -1},
    {"salary": "abc"},
    {},                                   # no income at all
    {"salary": 10_00_000, "age": 5},
    {"salary": 10_00_000, "section_80c": -500},
    {"salary": 5_00_000, "basic_salary": 9_00_000},
    "not a dict",
])
def test_invalid_input_is_rejected(bad):
    with pytest.raises(ValueError):
        compare_regimes(bad)


# ---------- Recommendations ----------
def test_recommendations_find_unused_80c():
    data = {"salary": 18_00_000, "basic_salary": 9_00_000, "section_80c": 50_000}
    recs = get_recommendations(data)["recommendations"]
    sec_80c = next(r for r in recs if r["section"] == "80C")
    assert sec_80c["unused_limit"] == 1_00_000
    assert sec_80c["estimated_saving_old_regime"] > 0


def test_recommendations_skip_fully_used_limit():
    data = {"salary": 18_00_000, "section_80c": 1_50_000}
    sections = [r["section"] for r in get_recommendations(data)["recommendations"]]
    assert "80C" not in sections


def test_recommendations_do_not_change_input():
    data = {"salary": 18_00_000, "section_80c": 10_000}
    snapshot = dict(data)
    get_recommendations(data)
    assert data == snapshot