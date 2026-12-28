from fastapi.testclient import TestClient

from backend import facts
from backend.main import app

client = TestClient(app)


def get_facts(claim_id: str) -> dict:
    return client.get(f"/api/claims/{claim_id}/facts").json()


def test_list_the_sections():
    listed = client.get("/api/documents").json()
    wording, manual = listed["wording"]["sections"], listed["manual"]["sections"]
    assert [s["number"] for s in wording] == list(range(1, 13))
    assert [s["number"] for s in manual] == list(range(1, 15))
    assert wording[8] == {"number": 9, "title": "General exclusions"}
    assert listed["manual"]["title"] == "UnderCover Claims Handling Manual"


def test_read_one_section():
    section = client.get("/api/documents/manual/sections/9").json()
    assert section["title"] == "Repeat claims"
    assert section["text"].startswith("## 9. Repeat claims")
    assert "third claim within any 12 month period" in section["text"]
    assert "## 10." not in section["text"]
    last = client.get("/api/documents/wording/sections/12").json()
    assert "Traveling companion" in last["text"]


def test_unknown_documents_and_sections():
    assert client.get("/api/documents/evals/sections/1").status_code == 404
    assert client.get("/api/documents/manual/sections/15").status_code == 404


def test_facts_for_a_baggage_claim():
    found = get_facts("CLM-1002")
    assert found["note"] == facts.NOTE
    assert found["days_from_incident_to_claim"] == 29
    assert found["filed_within_90_days"] is True
    assert found["incident_within_trip_dates"] is True
    assert found["plan_per_item_limit"] == 300
    assert "Wool suit" in found["items_above_plan_per_item_limit"]
    assert "Hard-shell suitcase" not in found["items_above_plan_per_item_limit"]
    assert found["items_total_matches_amount_claimed"] is True


def test_facts_for_a_cancellation():
    found = get_facts("CLM-1008")
    assert found["days_from_purchase_to_incident"] == 58
    assert found["days_from_incident_to_departure"] == 6
    assert "incident_within_trip_dates" not in found
    assert "plan_per_item_limit" not in found


def test_facts_count_the_customers_claims_in_12_months():
    later = get_facts("CLM-1006")
    assert later["other_claims_filed_in_the_12_months_before"] == ["CLM-1005"]
    assert later["this_claim_is_number_in_12_months"] == 2
    assert get_facts("CLM-1005")["this_claim_is_number_in_12_months"] == 1


def test_an_old_claim_is_outside_the_12_months():
    # CUS-3001's earlier claim, CLM-0412, was filed in 2024.
    assert get_facts("CLM-1001")["other_claims_filed_in_the_12_months_before"] == []


def test_facts_for_a_medical_claim():
    found = get_facts("CLM-1003")
    assert found["pre_existing_look_back_60_days_starts_on"] == "2026-03-05"
    assert client.get("/api/claims/CLM-0000/facts").status_code == 404


def test_two_sets_of_instructions():
    instructions = client.get("/api/instructions").json()
    assert set(instructions) == {"queue", "claim"}
    assert "work_claim" in instructions["queue"]
    for name in ("read_section", "get_claim_facts", "| why:"):
        assert name in instructions["claim"]
