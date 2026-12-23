"""Tests for labs/claim_facts.py. Run from the repo root with: uv run pytest labs/test_claim_facts.py --no-cov"""

import json
from pathlib import Path

import pytest

from labs.claim_facts import (
    CALCULATIONS,
    FACTS_NOTE,
    PER_ITEM_LIMITS,
    before_departure,
    calculate_facts,
    during_trip,
    filing,
    format_facts,
    items_total,
    per_item_limit,
)

DATA = Path(__file__).parent.parent / "data"


def make_policy(plan="premium", add_ons=(), purchased_on="2026-05-01", departs_on="2026-06-10", returns_on="2026-06-18"):
    return {
        "plan": plan,
        "add_ons": list(add_ons),
        "purchased_on": purchased_on,
        "trip": {"departs_on": departs_on, "returns_on": returns_on, "trip_cost": 3000.0},
    }


def make_claim(claim_type="trip_delay", incident_date="2026-06-12", submitted_on="2026-06-20", items=None, amount_claimed=None):
    items = items if items is not None else [{"description": "Hotel", "category": "accommodation", "amount": 100.0}]
    return {
        "claim_type": claim_type,
        "incident_date": incident_date,
        "submitted_on": submitted_on,
        "items": items,
        "amount_claimed": amount_claimed if amount_claimed is not None else sum(item["amount"] for item in items),
    }


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


# Filing: the 90-day rule


@pytest.mark.parametrize(
    ("submitted_on", "days", "within"),
    [
        ("2026-06-12", 0, True),  # the same day
        ("2026-09-10", 90, True),  # day 90 is still in time
        ("2026-09-11", 91, False),  # day 91 is too late
        ("2026-06-11", -1, False),  # filed before the incident: a data problem, not "in time"
    ],
)
def test_filing_limit_boundaries(submitted_on, days, within):
    facts = filing(make_claim(incident_date="2026-06-12", submitted_on=submitted_on), make_policy())
    assert facts == {"days_from_incident_to_filing": days, "filed_within_90_days": within}


# During the trip: both ends included


@pytest.mark.parametrize(
    ("incident_date", "within"),
    [
        ("2026-06-09", False),  # the day before departure
        ("2026-06-10", True),  # the departure day
        ("2026-06-18", True),  # the return day
        ("2026-06-19", False),  # the day after return
    ],
)
def test_during_trip_boundaries(incident_date, within):
    facts = during_trip(make_claim(incident_date=incident_date), make_policy())
    assert facts == {"incident_within_trip_dates": within}


# Before departure: numbers for a cancellation, not a yes or no


def test_before_departure_gives_days_both_ways():
    policy = make_policy(purchased_on="2026-05-01", departs_on="2026-06-10")
    facts = before_departure(make_claim("trip_cancellation", incident_date="2026-06-01"), policy)
    assert facts == {"days_from_purchase_to_incident": 31, "days_from_incident_to_departure": 9}


def test_before_departure_incident_before_purchase_is_negative():
    policy = make_policy(purchased_on="2026-05-01")
    facts = before_departure(make_claim("trip_cancellation", incident_date="2026-04-28"), policy)
    assert facts["days_from_purchase_to_incident"] == -3


# Items total


def test_items_total_matches():
    items = [{"description": "A", "category": "meals", "amount": 62.0}, {"description": "B", "category": "meals", "amount": 33.0}]
    assert items_total(make_claim(items=items, amount_claimed=95.0), make_policy()) == {
        "items_total": 95.0,
        "items_total_matches_amount_claimed": True,
    }


def test_items_total_mismatch_is_reported():
    items = [{"description": "A", "category": "meals", "amount": 62.0}]
    assert items_total(make_claim(items=items, amount_claimed=95.0), make_policy())["items_total_matches_amount_claimed"] is False


def test_items_total_ignores_float_rounding():
    items = [{"description": "A", "category": "other", "amount": 0.1}, {"description": "B", "category": "other", "amount": 0.2}]
    facts = items_total(make_claim(items=items, amount_claimed=0.3), make_policy())
    assert facts == {"items_total": 0.3, "items_total_matches_amount_claimed": True}


def test_items_total_with_no_items():
    facts = items_total(make_claim(items=[], amount_claimed=0.0), make_policy())
    assert facts == {"items_total": 0.0, "items_total_matches_amount_claimed": True}


# Per-item limit


@pytest.mark.parametrize(("plan", "limit"), [("economy", 150), ("premium", 300), ("first", 500)])
def test_per_item_limit_by_plan_and_its_boundary(plan, limit):
    items = [
        {"description": "At the limit", "category": "clothing", "amount": float(limit)},
        {"description": "One cent over", "category": "clothing", "amount": limit + 0.01},
    ]
    facts = per_item_limit(make_claim("baggage", items=items), make_policy(plan=plan))
    assert facts == {"base_per_item_limit": limit, "items_above_base_per_item_limit": ["One cent over"]}


def test_electronics_plus_does_not_change_the_base_limit():
    """Electronics Plus covers some electronics only, so the code leaves it to the model (see CLM-1021)."""
    items = [
        {"description": "Noise-canceling headphones", "category": "electronics", "amount": 429.0},
        {"description": "E-reader", "category": "electronics", "amount": 180.0},
    ]
    facts = per_item_limit(make_claim("baggage", items=items), make_policy(add_ons=["electronics_plus"]))
    assert facts == {"base_per_item_limit": 300, "items_above_base_per_item_limit": ["Noise-canceling headphones"]}


# The calculations each claim type gets


def test_cancellation_gets_before_departure_not_during_trip():
    facts = calculate_facts(make_claim("trip_cancellation", incident_date="2026-06-01"), make_policy())
    assert "days_from_incident_to_departure" in facts
    assert "incident_within_trip_dates" not in facts


def test_baggage_gets_the_per_item_limit():
    facts = calculate_facts(make_claim("baggage"), make_policy())
    assert "base_per_item_limit" in facts
    assert "incident_within_trip_dates" in facts


@pytest.mark.parametrize("claim_type", ["trip_interruption", "trip_delay", "baggage_delay", "passport", "emergency_medical"])
def test_other_types_get_the_common_facts_and_during_trip_only(claim_type):
    facts = calculate_facts(make_claim(claim_type), make_policy())
    assert set(facts) == {"days_from_incident_to_filing", "filed_within_90_days", "items_total", "items_total_matches_amount_claimed", "incident_within_trip_dates"}


def test_calculations_passed_as_a_parameter_replace_the_claim_types():
    facts = calculate_facts(make_claim("baggage"), make_policy(), calculations=["filing"])
    assert set(facts) == {"days_from_incident_to_filing", "filed_within_90_days"}


def test_unknown_calculation_is_refused():
    with pytest.raises(ValueError, match="Unknown calculations"):
        calculate_facts(make_claim(), make_policy(), calculations=["filing", "payout"])


def test_unknown_claim_type_is_refused():
    with pytest.raises(ValueError, match="No calculations"):
        calculate_facts(make_claim("pet_care"), make_policy())


# The prompt section


def test_format_facts_has_the_note_and_the_facts():
    text = format_facts({"filed_within_90_days": True})
    assert text.startswith("# Facts calculated by code")
    assert FACTS_NOTE in text
    assert '{"filed_within_90_days": true}' in text


# Against UnderCover's own data


def test_per_item_limits_match_the_wording_file():
    wording = (DATA / "policy_wording_short.md").read_text(encoding="utf-8")
    row = next(line for line in wording.splitlines() if line.startswith("| Per-item limit"))
    values = [int(cell.strip().replace(",", "")) for cell in row.strip("|").split("|")[1:]]
    assert values == [PER_ITEM_LIMITS["economy"], PER_ITEM_LIMITS["premium"], PER_ITEM_LIMITS["first"]]


def test_every_claim_type_in_the_data_has_calculations():
    claim_types = {claim["claim_type"] for claim in load("claims.json") + load("evals/held_out_claims.json")}
    assert claim_types <= set(CALCULATIONS)


def test_every_real_claim_gets_its_facts():
    policies = {policy["policy_id"]: policy for policy in load("policies.json")}
    for claim in load("claims.json"):
        facts = calculate_facts(claim, policies[claim["policy_id"]])
        assert facts["items_total_matches_amount_claimed"], claim["claim_id"]


def test_real_claim_clm_1001():
    policies = {policy["policy_id"]: policy for policy in load("policies.json")}
    claim = next(claim for claim in load("claims.json") if claim["claim_id"] == "CLM-1001")
    facts = calculate_facts(claim, policies[claim["policy_id"]])
    assert facts == {
        "days_from_incident_to_filing": 6,
        "filed_within_90_days": True,
        "items_total": 420.0,
        "items_total_matches_amount_claimed": True,
        "incident_within_trip_dates": True,
    }
