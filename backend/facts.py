"""Facts that code calculates from a claim, for the agent to judge.

Code does the arithmetic and the model does the judgment: no fact decides a claim.
Where the wording needs judgment, such as which electronics Electronics Plus covers
or whether a pair counts as one item, the code gives the numbers and stops there.
"""

from datetime import date, timedelta
from typing import Any

from backend import db

NOTE = (
    "Code calculated these facts from the claim, the policy and the customer's "
    "claims. The arithmetic is correct, but the facts do not decide the claim: "
    "apply the policy wording and the claims manual to them."
)

COMPANY = db.read_json("company.json")


def day(text: str) -> date:
    return date.fromisoformat(text)


def filing(claim: dict[str, Any]) -> dict[str, Any]:
    """The days from the incident to the claim, and whether that is in time."""
    days = (day(claim["submitted_on"]) - day(claim["incident_date"])).days
    window = COMPANY["claim_filing_window_days"]
    return {
        "days_from_incident_to_claim": days,
        f"filed_within_{window}_days": 0 <= days <= window,
    }


def trip_dates(claim: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    """For a cancellation, the days around the incident; else if it's in the trip."""
    incident = day(claim["incident_date"])
    trip = policy["trip"]
    if claim["claim_type"] == "trip_cancellation":
        return {
            "days_from_purchase_to_incident": (
                incident - day(policy["purchased_on"])
            ).days,
            "days_from_incident_to_departure": (
                day(trip["departs_on"]) - incident
            ).days,
        }
    return {
        "incident_within_trip_dates": day(trip["departs_on"])
        <= incident
        <= day(trip["returns_on"])
    }


def items(claim: dict[str, Any], per_item_limit: float) -> dict[str, Any]:
    """The sum of the items, and for belongings the items above the per-item limit."""
    total = round(sum(item["amount"] for item in claim["items"]), 2)
    facts: dict[str, Any] = {
        "items_total": total,
        "items_total_matches_amount_claimed": abs(total - claim["amount_claimed"])
        < 0.005,  # noqa: PLR2004
    }
    if claim["claim_type"] == "baggage":
        facts["plan_per_item_limit"] = per_item_limit
        facts["items_above_plan_per_item_limit"] = [
            item["description"]
            for item in claim["items"]
            if item["amount"] > per_item_limit
        ]
    return facts


def repeat_claims(
    claim: dict[str, Any], earlier: list[dict[str, str]]
) -> dict[str, Any]:
    """The customer's other claims filed in the 12 months up to this one."""
    review = COMPANY["repeat_claim_review"]
    filed = day(claim["submitted_on"])
    start = filed - timedelta(days=365 * review["within_months"] // 12)
    within = sorted(
        other["claim_id"]
        for other in earlier
        if other["claim_id"] != claim["claim_id"]
        and start <= day(other["filed_on"]) <= filed
    )
    return {
        "other_claims_filed_in_the_12_months_before": within,
        "this_claim_is_number_in_12_months": len(within) + 1,
    }


def pre_existing(claim: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    """For a medical claim, the first day of the look-back before the purchase."""
    if claim["claim_type"] != "emergency_medical":
        return {}
    days = COMPANY["pre_existing_look_back_days"]
    start = day(policy["purchased_on"]) - timedelta(days=days)
    return {f"pre_existing_look_back_{days}_days_starts_on": start.isoformat()}


def claim_facts(
    claim: dict[str, Any],
    policy: dict[str, Any],
    per_item_limit: float,
    earlier: list[dict[str, str]],
) -> dict[str, Any]:
    """All the facts for one claim, with the note that they do not decide it.

    earlier holds the customer's other claims, each with claim_id and filed_on.
    """
    return {
        "note": NOTE,
        **filing(claim),
        **trip_dates(claim, policy),
        **items(claim, per_item_limit),
        **repeat_claims(claim, earlier),
        **pre_existing(claim, policy),
    }
