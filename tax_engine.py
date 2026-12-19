"""
tax_engine.py  -  Tax calculation engine for the Tax Saving Assistant.

Calculates income tax for an Indian resident individual for FY 2025-26
(AY 2026-27) under BOTH regimes and compares them.

Rules used (verified against ClearTax / Finance Act 2025):
  New regime : standard deduction 75,000, 7 slabs, rebate 87A up to 60,000
               (taxable income <= 12,00,000) with marginal relief.
  Old regime : standard deduction 50,000, 3 slabs (higher exemption for
               seniors), rebate 87A up to 12,500 (taxable income <= 5,00,000).
  Both       : 4% health & education cess, surcharge on very high incomes.

Not covered (keep in mind when reading results): capital gains, business
income, marginal relief on surcharge, AMT, and non-resident rules.
"""

from __future__ import annotations

FINANCIAL_YEAR = "2025-26"
ASSESSMENT_YEAR = "2026-27"

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
CESS_RATE = 0.04

STD_DEDUCTION_NEW = 75_000
STD_DEDUCTION_OLD = 50_000

REBATE_LIMIT_NEW = 12_00_000
REBATE_MAX_NEW = 60_000
REBATE_LIMIT_OLD = 5_00_000
REBATE_MAX_OLD = 12_500

# Slabs: (upper_limit, rate). float("inf") means "no upper limit".
INF = float("inf")
NEW_REGIME_SLABS = [
    (4_00_000, 0.00),
    (8_00_000, 0.05),
    (12_00_000, 0.10),
    (16_00_000, 0.15),
    (20_00_000, 0.20),
    (24_00_000, 0.25),
    (INF, 0.30),
]


def old_regime_slabs(age: int):
    """Old regime slabs depend on age (basic exemption differs)."""
    if age >= 80:        # super senior citizen
        return [(5_00_000, 0.00), (10_00_000, 0.20), (INF, 0.30)]
    if age >= 60:        # senior citizen
        return [(3_00_000, 0.00), (5_00_000, 0.05),
                (10_00_000, 0.20), (INF, 0.30)]
    return [(2_50_000, 0.00), (5_00_000, 0.05),
            (10_00_000, 0.20), (INF, 0.30)]


# Statutory deduction limits (old regime unless stated)
LIMIT_80C = 1_50_000            # 80C + 80CCC + 80CCD(1) combined
LIMIT_80CCD_1B = 50_000         # extra NPS deduction
LIMIT_80D_SELF = 25_000         # 50,000 if self is a senior citizen
LIMIT_80D_SELF_SENIOR = 50_000
LIMIT_80D_PARENTS = 25_000      # 50,000 if parents are senior citizens
LIMIT_80D_PARENTS_SENIOR = 50_000
LIMIT_HOME_LOAN_INTEREST = 2_00_000   # Section 24(b), self-occupied
LIMIT_80TTA = 10_000            # savings interest, below 60
LIMIT_80TTB = 50_000            # interest income, 60 and above
EMPLOYER_NPS_PCT_OLD = 0.10     # 80CCD(2): 10% of basic (old regime)
EMPLOYER_NPS_PCT_NEW = 0.14     # 80CCD(2): 14% of basic (new regime)
RENTAL_STD_DEDUCTION_PCT = 0.30  # 30% standard deduction on house rent income

# Input field names -> (label, kind). kind: "money", "int", "bool"
INPUT_FIELDS = {
    "age": "int",
    "salary": "money",             # gross annual salary
    "basic_salary": "money",       # annual basic (+DA), used for HRA / NPS
    "hra_received": "money",
    "rent_paid": "money",          # annual rent paid
    "metro_city": "bool",          # Delhi, Mumbai, Kolkata, Chennai
    "hra_exemption": "money",      # optional: enter directly instead
    "other_income": "money",
    "interest_income": "money",    # FD / other interest
    "savings_interest": "money",   # savings account interest
    "rental_income": "money",      # annual rent received
    "section_80c": "money",
    "section_80ccd_1b": "money",
    "section_80ccd_2": "money",    # employer NPS contribution
    "section_80d_self": "money",
    "section_80d_parents": "money",
    "parents_senior": "bool",
    "home_loan_interest": "money",
    "section_80e": "money",        # education loan interest (no limit)
}

MAX_AMOUNT = 100_00_00_000  # 100 crore, sanity limit


# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------
def _to_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes", "1", "y", "on")
    return False


def _to_money(name: str, value) -> float:
    if value is None or value == "":
        return 0.0
    if isinstance(value, bool):
        raise ValueError(f"'{name}' must be a number.")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"'{name}' must be a number.")
    if number != number or number in (INF, -INF):   # NaN / infinity
        raise ValueError(f"'{name}' must be a valid number.")
    if number < 0:
        raise ValueError(f"'{name}' cannot be negative.")
    if number > MAX_AMOUNT:
        raise ValueError(f"'{name}' is too large.")
    return number


def validate_input(data) -> dict:
    """Clean the raw JSON dict. Raises ValueError with a friendly message."""
    if not isinstance(data, dict):
        raise ValueError("Input must be a JSON object.")

    clean = {}
    for field, kind in INPUT_FIELDS.items():
        raw = data.get(field)
        if kind == "bool":
            clean[field] = _to_bool(raw)
        elif kind == "int":
            if raw is None or raw == "":
                clean[field] = 30          # default age
            else:
                number = _to_money(field, raw)
                clean[field] = int(number)
        else:
            clean[field] = _to_money(field, raw)

    if not 18 <= clean["age"] <= 120:
        raise ValueError("'age' must be between 18 and 120.")

    total_income = (clean["salary"] + clean["other_income"]
                    + clean["interest_income"] + clean["savings_interest"]
                    + clean["rental_income"])
    if total_income <= 0:
        raise ValueError("Please enter at least one source of income.")
    if clean["basic_salary"] > clean["salary"]:
        raise ValueError("'basic_salary' cannot be more than 'salary'.")
    return clean


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def compute_slab_tax(taxable_income: float, slabs) -> tuple[float, list]:
    """Return (tax, breakdown). breakdown = list of slab rows with tax."""
    tax = 0.0
    breakdown = []
    lower = 0.0
    for upper, rate in slabs:
        if taxable_income <= lower:
            break
        portion = min(taxable_income, upper) - lower
        slab_tax = portion * rate
        tax += slab_tax
        breakdown.append({
            "from": lower,
            "to": None if upper == INF else upper,
            "rate_percent": round(rate * 100, 2),
            "income_in_slab": round(portion, 2),
            "tax": round(slab_tax, 2),
        })
        lower = upper
    return tax, breakdown


def surcharge_rate(taxable_income: float, regime: str) -> float:
    """Surcharge rate on income tax (no marginal relief - simplified)."""
    if taxable_income > 5_00_00_000:
        return 0.25 if regime == "new" else 0.37
    if taxable_income > 2_00_00_000:
        return 0.25
    if taxable_income > 1_00_00_000:
        return 0.15
    if taxable_income > 50_00_000:
        return 0.10
    return 0.0


def calculate_hra_exemption(d: dict) -> float:
    """HRA exemption = least of: HRA received, rent paid - 10% basic,
    50% (metro) / 40% (non-metro) of basic."""
    if d["hra_exemption"] > 0:
        return d["hra_exemption"]
    basic, hra, rent = d["basic_salary"], d["hra_received"], d["rent_paid"]
    if basic <= 0 or hra <= 0 or rent <= 0:
        return 0.0
    pct = 0.50 if d["metro_city"] else 0.40
    return max(0.0, min(hra, rent - 0.10 * basic, pct * basic))


def _income_heads(d: dict) -> dict:
    """Common income calculations used by both regimes."""
    rental_net = d["rental_income"] * (1 - RENTAL_STD_DEDUCTION_PCT)
    other_sources = d["other_income"] + d["interest_income"] + d["savings_interest"]
    return {"rental_net": rental_net, "other_sources": other_sources}


def _finish(regime: str, taxable: float, slabs, gross_total: float,
            deductions: dict, exemptions: dict, d_age: int) -> dict:
    """Apply slabs, rebate 87A, surcharge, cess and build the result."""
    taxable = max(0.0, round(taxable))
    tax, slab_rows = compute_slab_tax(taxable, slabs)
    tax_before_rebate = tax

    rebate = 0.0
    marginal_relief = 0.0
    if regime == "new":
        if taxable <= REBATE_LIMIT_NEW:
            rebate = min(tax, REBATE_MAX_NEW)
        else:
            # marginal relief: tax cannot exceed income above 12 lakh
            excess = taxable - REBATE_LIMIT_NEW
            if tax > excess:
                marginal_relief = tax - excess
    else:
        if taxable <= REBATE_LIMIT_OLD:
            rebate = min(tax, REBATE_MAX_OLD)

    tax_after_rebate = tax - rebate - marginal_relief
    surcharge = tax_after_rebate * surcharge_rate(taxable, regime)
    cess = (tax_after_rebate + surcharge) * CESS_RATE
    total_tax = round(tax_after_rebate + surcharge + cess)

    return {
        "regime": regime,
        "gross_total_income": round(gross_total),
        "exemptions": {k: round(v) for k, v in exemptions.items()},
        "deductions": deductions,
        "total_deductions": round(min(sum(v["allowed"] for v in deductions.values()),
                                       max(0.0, gross_total))),
        "taxable_income": round(taxable),
        "slab_breakdown": slab_rows,
        "tax_before_rebate": round(tax_before_rebate),
        "rebate_87a": round(rebate),
        "marginal_relief": round(marginal_relief),
        "surcharge": round(surcharge),
        "cess": round(cess),
        "total_tax": total_tax,
        "effective_rate_percent": round(
            total_tax / gross_total * 100, 2) if gross_total > 0 else 0.0,
        "monthly_tax": round(total_tax / 12),
    }


def _ded(claimed: float, limit: float | None) -> dict:
    """Build one deduction row: claimed amount vs the allowed amount."""
    allowed = claimed if limit is None else min(claimed, limit)
    return {
        "claimed": round(claimed),
        "limit": None if limit is None else round(limit),
        "allowed": round(allowed),
    }


# ---------------------------------------------------------------------------
# New regime
# ---------------------------------------------------------------------------
def calculate_new_regime(data: dict) -> dict:
    d = validate_input(data)
    heads = _income_heads(d)

    std = min(d["salary"], STD_DEDUCTION_NEW) if d["salary"] > 0 else 0
    salary_income = d["salary"] - std
    gross_total = salary_income + heads["rental_net"] + heads["other_sources"]

    # Only employer NPS 80CCD(2) is allowed in the new regime
    base = d["basic_salary"] if d["basic_salary"] > 0 else d["salary"]
    nps_limit = base * EMPLOYER_NPS_PCT_NEW
    deductions = {"80CCD(2) employer NPS": _ded(d["section_80ccd_2"], nps_limit)}

    taxable = gross_total - deductions["80CCD(2) employer NPS"]["allowed"]
    result = _finish("new", taxable, NEW_REGIME_SLABS, gross_total,
                     deductions, {"standard_deduction": std}, d["age"])
    return result


# ---------------------------------------------------------------------------
# Old regime
# ---------------------------------------------------------------------------
def calculate_old_regime(data: dict) -> dict:
    d = validate_input(data)
    heads = _income_heads(d)
    age = d["age"]

    std = min(d["salary"], STD_DEDUCTION_OLD) if d["salary"] > 0 else 0
    hra = calculate_hra_exemption(d)
    hra = min(hra, d["salary"] - std) if d["salary"] > 0 else 0
    salary_income = d["salary"] - std - hra

    # Home loan interest (self-occupied) is a loss under "house property".
    # Rent income and the loss are combined under one head.
    hp_loss = _ded(d["home_loan_interest"], LIMIT_HOME_LOAN_INTEREST)
    house_property = heads["rental_net"] - hp_loss["allowed"]
    # Set-off of house-property loss against other heads is capped at 2 lakh
    if house_property < -LIMIT_HOME_LOAN_INTEREST:
        house_property = -LIMIT_HOME_LOAN_INTEREST

    gross_total = salary_income + house_property + heads["other_sources"]

    # Chapter VI-A deductions
    base = d["basic_salary"] if d["basic_salary"] > 0 else d["salary"]
    self_80d_limit = LIMIT_80D_SELF_SENIOR if age >= 60 else LIMIT_80D_SELF
    parents_80d_limit = (LIMIT_80D_PARENTS_SENIOR if d["parents_senior"]
                         else LIMIT_80D_PARENTS)
    interest_total = d["interest_income"] + d["savings_interest"]
    if age >= 60:
        tt_claim, tt_limit, tt_name = interest_total, LIMIT_80TTB, "80TTB interest (senior)"
    else:
        tt_claim, tt_limit, tt_name = d["savings_interest"], LIMIT_80TTA, "80TTA savings interest"

    deductions = {
        "80C": _ded(d["section_80c"], LIMIT_80C),
        "80CCD(1B) NPS": _ded(d["section_80ccd_1b"], LIMIT_80CCD_1B),
        "80CCD(2) employer NPS": _ded(d["section_80ccd_2"],
                                      base * EMPLOYER_NPS_PCT_OLD),
        "80D self & family": _ded(d["section_80d_self"], self_80d_limit),
        "80D parents": _ded(d["section_80d_parents"], parents_80d_limit),
        "80E education loan interest": _ded(d["section_80e"], None),
        tt_name: _ded(tt_claim, tt_limit),
    }
    # Deductions cannot take taxable income below zero
    total_ded = sum(v["allowed"] for v in deductions.values())
    total_ded = min(total_ded, max(0.0, gross_total))

    taxable = gross_total - total_ded
    exemptions = {"standard_deduction": std, "hra_exemption": hra,
                  "home_loan_interest_24b": hp_loss["allowed"]}
    return _finish("old", taxable, old_regime_slabs(age), gross_total,
                   deductions, exemptions, age)


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------
def compare_regimes(data: dict) -> dict:
    """Calculate both regimes and say which one is cheaper."""
    clean = validate_input(data)
    old = calculate_old_regime(clean)
    new = calculate_new_regime(clean)

    if new["total_tax"] < old["total_tax"]:
        better, saving = "new", old["total_tax"] - new["total_tax"]
    elif old["total_tax"] < new["total_tax"]:
        better, saving = "old", new["total_tax"] - old["total_tax"]
    else:
        better, saving = "either", 0

    if better == "either":
        message = "Both regimes give the same tax. The new regime is simpler."
    else:
        message = (f"The {better} regime is cheaper for you by "
                   f"Rs. {saving:,.0f}.")

    return {
        "financial_year": FINANCIAL_YEAR,
        "assessment_year": ASSESSMENT_YEAR,
        "old_regime": old,
        "new_regime": new,
        "recommended_regime": better,
        "tax_saving": saving,
        "message": message,
    }