"""Unit tests for the stubbed ADS backend: no network, no cloud."""

import pytest

import ads_backend_server as ads


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    monkeypatch.setenv("ADK_EVAL_MODE", "false")
    ads.reset_state()


def test_list_corridors_filters_by_tier():
    tier1 = ads.list_corridors(tier=1)
    assert tier1["status"] == "ok"
    assert all(c["tier"] == 1 for c in tier1["corridors"])
    assert "PRK-052-060" not in [c["corridor_id"] for c in tier1["corridors"]]  # Tier 2


def test_turnagain_readings_meet_closure_triggers():
    corridor = ads.get_corridor_status("sew-064-075")["corridor"]  # IDs are case-insensitive
    rwis = corridor["rwis"]
    assert rwis["sustained_wind_mph"] > 50 and rwis["visibility_mi"] < 1 / 8 and rwis["persisted_minutes"] >= 30
    assert rwis["avalanche_hazard"] >= 4
    assert corridor["salmon_buffer_zone"]


def test_unknown_corridor_lists_valid_ids():
    result = ads.get_corridor_status("SEW-999-999")
    assert result["status"] == "not_found"
    assert "SEW-064-075" in result["message"]


def test_closure_without_approval_is_only_a_recommendation():
    result = ads.update_road_closure_status("SEW-064-075", "closed", "Wind and avalanche", trigger_code="WIND_VIS")
    assert result["record"]["recorded_status"] == "closure_recommended"
    assert result["road_status_now"] == "open"


def test_closure_with_approval_closes_the_road():
    result = ads.update_road_closure_status(
        "SEW-064-075", "closed", "Wind and avalanche", trigger_code="AVALANCHE", approved_by="Supt. Rivera"
    )
    assert result["road_status_now"] == "closed"
    assert "Troopers" in result["note"]


def test_closure_needs_trigger_code():
    assert ads.update_road_closure_status("SEW-064-075", "closed", "wind")["status"] == "rejected"


def test_units_report_hours_remaining():
    units = {u["id"]: u for u in ads.list_plow_units(district="Mat-Su")["units"]}
    assert units["WS-21"]["hours_remaining"] == pytest.approx(0.8)
    assert set(units) == {"WS-21", "WS-24", "WS-30", "PL-09"}


def test_dispatch_rejects_operator_past_hours_cap():
    result = ads.dispatch_plow_unit("WS-21", "PRK-035-052", 1, "front + wing", estimated_travel_minutes=1)
    assert result["status"] == "rejected"
    assert "12-hour cap" in result["message"]


def test_dispatch_rejects_busy_unit():
    assert ads.dispatch_plow_unit("AK-T07", "GLN-000-025", 1, "front + wing", 5)["status"] == "rejected"


def test_dispatch_returning_unit_creates_work_order_and_marks_it_busy():
    result = ads.dispatch_plow_unit(
        "WS-24", "PRK-035-052", 1, "front reversible + right wing", 9.1, incident_id="INC-2041"
    )
    assert result["status"] == "ok"
    assert result["warnings"] == []
    assert result["work_order"]["work_order_id"] == "WO-0001"
    assert result["work_order"]["travel_time_minutes_used_for_decision"] == 9.1
    assert ads.find("units", "WS-24")["status"] == "busy"


def test_dispatch_warns_single_axle_lead_on_blocked_tier1_lane():
    result = ads.dispatch_plow_unit("WS-30", "PRK-035-052", 1, "front reversible", 1, incident_id="INC-2041")
    assert any("heavy wing-plow" in w for w in result["warnings"])


def test_dispatch_warns_salt_in_salmon_buffer_zone():
    result = ads.dispatch_plow_unit("GW-05", "SEW-064-075", 1, "front reversible", 25)
    assert any("buffer zone" in w for w in result["warnings"])
    sand = ads.dispatch_plow_unit("GW-03", "SEW-064-075", 1, "front + wing", 25)
    assert sand["warnings"] == []


def test_inventory_flags_rationing_and_reorder():
    wasilla = ads.get_salt_sand_inventory("WASILLA")["depots"][0]["materials"]
    assert wasilla["sand"]["level"] == "rationed_tier1_only"  # 8%
    girdwood = ads.get_salt_sand_inventory("GIRDWOOD")["depots"][0]["materials"]
    assert girdwood["mgcl2"]["level"] == "reorder"  # 20%
    assert len(ads.get_salt_sand_inventory()["depots"]) == 6


GOOD_BODY = (
    "Corridor: Seward Highway (AK-1)\nMileposts: MP 64 to MP 75 (Turnagain Pass)\n"
    "Condition: Closed due to high winds and near-zero visibility.\n"
    "Action Required: Do not travel. Delay travel; no alternate route is available.\n"
    "Next Update Time: 3:30 PM AKST"
)


def test_bulletin_defaults_to_draft():
    result = ads.publish_511_bulletin("SEW-064-075", "CLOSURE", "CLOSED: Seward Hwy MP 64-75", GOOD_BODY)
    assert result["bulletin"]["state"] == "DRAFT"
    assert result["problems"] == []
    assert "Spanish" in result["note"]


def test_bulletin_publish_needs_approval():
    result = ads.publish_511_bulletin("SEW-064-075", "CLOSURE", "CLOSED", GOOD_BODY, draft_only=False)
    assert result["bulletin"]["state"] == "DRAFT"
    approved = ads.publish_511_bulletin(
        "SEW-064-075", "CLOSURE", "CLOSED", GOOD_BODY, draft_only=False, approved_by="Duty Officer Chen"
    )
    assert approved["bulletin"]["state"] == "PUBLISHED"


def test_bulletin_flags_missing_fields_and_length():
    result = ads.publish_511_bulletin("SEW-064-075", "ADVISORY", "x" * 81, "Roads are bad. " * 40, draft_only=False, approved_by="DO")
    assert result["bulletin"]["state"] == "DRAFT"
    assert len(result["problems"]) == 3  # headline, body length, missing fields


def test_eval_mode_has_deterministic_ids_and_clock(monkeypatch):
    monkeypatch.setenv("ADK_EVAL_MODE", "true")
    first = ads.dispatch_plow_unit("WS-24", "PRK-035-052", 1, "front + wing", 9.1, incident_id="INC-2041")
    ads.reset_state()  # what a new eval case gets: a fresh server process
    second = ads.dispatch_plow_unit("WS-24", "PRK-035-052", 1, "front + wing", 9.1, incident_id="INC-2041")
    assert first["work_order"]["work_order_id"] == second["work_order"]["work_order_id"]
    assert first["work_order"]["work_order_id"].startswith("WO-EVAL-")
    assert first["work_order"]["created_at"] == "2026-12-04T14:30-09:00"


def test_writes_persist_within_a_session_for_multi_turn_flows(monkeypatch):
    monkeypatch.setenv("ADK_EVAL_MODE", "true")
    ads.update_road_closure_status("SEW-064-075", "closed", "wind", trigger_code="WIND_VIS", approved_by="Supt. Rivera")
    assert ads.get_corridor_status("SEW-064-075")["corridor"]["status"] == "closed"
