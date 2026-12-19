"""
recommendations.py  -  Intelligent tax deduction optimisation.

Finds unused deduction limits and estimates, using the real tax engine,
how much tax each suggestion would save.
"""

from __future__ import annotations

from tax_engine import (
    EMPLOYER_NPS_PCT_NEW,
    EMPLOYER_NPS_PCT_OLD,
    LIMIT_80C,
    LIMIT_80CCD_1B,
    LIMIT_80D_PARENTS,
    LIMIT_80D_PARENTS_SENIOR,
    LIMIT_80D_SELF,
    LIMIT_80D_SELF_SENIOR,
    LIMIT_HOME_LOAN_INTEREST,
    calculate_new_regime,
    calculate_old_regime,
    compare_regimes,
    validate_input,
)


def _tax(regime: str, data: dict) -> int:
    fn = calculate_old_regime if regime == "old" else calculate_new_regime
    return fn(data)["total_tax"]


def _best_tax(data: dict) -> int:
    return min(_tax("old", data), _tax("new", data))


def _candidates(d: dict) -> list[dict]:
    """List every deduction section with its current use and limit."""
    age = d["age"]
    base = d["basic_salary"] if d["basic_salary"] > 0 else d["salary"]
    self_limit = LIMIT_80D_SELF_SENIOR if age >= 60 else LIMIT_80D_SELF
    parents_limit = (LIMIT_80D_PARENTS_SENIOR if d["parents_senior"]
                     else LIMIT_80D_PARENTS)

    items = [
        {
            "section": "80C", "field": "section_80c",
            "title": "Section 80C investments",
            "limit": LIMIT_80C, "regime": "old",
            "how": "ELSS mutual funds, PPF, EPF, 5-year tax-saver FD, "
                   "life insurance premium or home loan principal",
        },
        {
            "section": "80CCD(1B)", "field": "section_80ccd_1b",
            "title": "Extra NPS contribution",
            "limit": LIMIT_80CCD_1B, "regime": "old",
            "how": "contribute to the National Pension System (NPS) Tier 1",
        },
        {
            "section": "80D (self)", "field": "section_80d_self",
            "title": "Health insurance for self and family",
            "limit": self_limit, "regime": "old",
            "how": "buy or increase a health insurance policy for you and "
                   "your family",
        },
        {
            "section": "80D (parents)", "field": "section_80d_parents",
            "title": "Health insurance for parents",
            "limit": parents_limit, "regime": "old",
            "how": "buy a health insurance policy for your parents",
        },
        {
            "section": "24(b)", "field": "home_loan_interest",
            "title": "Home loan interest",
            "limit": LIMIT_HOME_LOAN_INTEREST, "regime": "old",
            "how": "only if you pay interest on a self-occupied home loan; "
                   "you cannot create this by investing",
            "informational": True,
        },
    ]
    if base > 0:
        items.append({
            "section": "80CCD(2)", "field": "section_80ccd_2",
            "title": "Employer NPS contribution",
            "limit": round(base * EMPLOYER_NPS_PCT_OLD), "regime": "both",
            "limit_new": round(base * EMPLOYER_NPS_PCT_NEW),
            "how": "ask your employer to contribute to your NPS account "
                   "through salary restructuring",
        })
    return items


def get_recommendations(data: dict) -> dict:
    """Return ranked recommendations plus a 'what if you max everything'
    scenario. Never changes the input dict."""
    d = validate_input(data)
    comparison = compare_regimes(d)
    current_old = comparison["old_regime"]["total_tax"]
    current_new = comparison["new_regime"]["total_tax"]
    current_best = min(current_old, current_new)

    recs = []
    for item in _candidates(d):
        used = d[item["field"]]
        limit = item["limit"]
        unused = max(0, limit - used)
        if unused <= 0:
            continue

        trial = dict(d)
        trial[item["field"]] = limit
        saving_old = max(0, current_old - _tax("old", trial))

        saving_new = 0
        if item["regime"] == "both":
            new_trial = dict(d)
            new_trial[item["field"]] = item["limit_new"]
            saving_new = max(0, current_new - _tax("new", new_trial))

        overall_saving = max(0, current_best - _best_tax(trial))
        if item["regime"] == "both":
            overall_saving = max(overall_saving,
                                 current_best - min(
                                     _tax("old", trial),
                                     _tax("new", new_trial)))

        text = (f"You have Rs. {unused:,.0f} of unused limit under "
                f"{item['section']}. You can {item['how']}.")
        if item["section"] == "24(b)":
            text = (f"Home loan interest up to Rs. {limit:,.0f} is "
                    f"deductible in the old regime. Enter your interest "
                    f"paid if you have a self-occupied home loan.")
        elif saving_old > 0:
            text += (f" Using the full limit would save about "
                     f"Rs. {saving_old:,.0f} in the old regime.")

        recs.append({
            "section": item["section"],
            "title": item["title"],
            "current_claimed": round(used),
            "limit": round(limit),
            "unused_limit": round(unused),
            "applies_to": ("both regimes" if item["regime"] == "both"
                           else "old regime only"),
            "suggestion": text,
            "estimated_saving_old_regime": round(saving_old),
            "estimated_saving_new_regime": round(saving_new),
            "overall_tax_saving": round(overall_saving),
            "informational": bool(item.get("informational")),
        })

    # Actionable items first (biggest saving first), informational last
    recs.sort(key=lambda r: (r["informational"],
                             -(r["estimated_saving_old_regime"]
                               + r["estimated_saving_new_regime"])))

    # "Max everything" scenario: fill every unused limit at once
    maxed = dict(d)
    for item in _candidates(d):
        if item.get("informational"):
            continue
        maxed[item["field"]] = max(maxed[item["field"]], item["limit"])
    old_max = _tax("old", maxed)
    new_max = _tax("new", dict(d, section_80ccd_2=max(
        d["section_80ccd_2"],
        round((d["basic_salary"] or d["salary"]) * EMPLOYER_NPS_PCT_NEW))))
    best_max = min(old_max, new_max)

    scenario = {
        "old_regime_tax_if_maxed": old_max,
        "new_regime_tax_if_maxed": new_max,
        "best_tax_if_maxed": best_max,
        "best_regime_if_maxed": "old" if old_max < new_max else
                                ("new" if new_max < old_max else "either"),
        "extra_saving_vs_today": max(0, current_best - best_max),
    }

    if comparison["recommended_regime"] == "new" and not recs:
        headline = ("The new regime is already best for you and you have "
                    "no unused deduction limits to act on.")
    elif scenario["extra_saving_vs_today"] > 0:
        headline = (f"By using your unused limits you could reduce your tax "
                    f"by up to Rs. {scenario['extra_saving_vs_today']:,.0f}.")
    else:
        headline = ("Using the unused limits would not lower your overall "
                    "tax, because the new regime is already cheaper for you.")

    return {
        "headline": headline,
        "recommended_regime_today": comparison["recommended_regime"],
        "current_tax": {"old": current_old, "new": current_new,
                        "best": current_best},
        "recommendations": recs,
        "max_deduction_scenario": scenario,
        "note": ("Estimates assume the extra amount is actually invested "
                 "within the financial year. Please confirm with a tax "
                 "professional before investing."),
    }