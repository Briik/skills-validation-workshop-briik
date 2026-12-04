"""ADS Backend: an MCP server standing in for the Alaska Department of Snow's operational systems.

    Road status      list_corridors, get_corridor_status, update_road_closure_status
    Incidents        list_active_incidents
    Fleet            list_plow_units, dispatch_plow_unit
    Materials        get_salt_sand_inventory
    Public 511       publish_511_bulletin

ADS is fictional, so this is a stub: it loads data/ads_seed.json (corridors with live
RWIS weather readings, incidents, plow units, depots) into memory when it starts. Writes
change that in-memory copy only and vanish when the process exits. A real deployment
would put the same tools in front of the agency's databases.

The backend enforces the hard rules a real system would (unknown IDs, a unit that isn't
free, operator hours, publishing without approval) and returns softer policy concerns
as warnings. Judging the readings against the closure thresholds is the agent's job,
grounded in the policy documents (RAG), not this server's.

ADK_EVAL_MODE=true makes the server repeatable for evaluations: IDs are a hash of the
inputs and the clock is fixed. Each eval case starts from the seed anyway, because the
evaluator closes the agent's MCP servers after every case and the next case starts new ones.

Every tool returns a dict with "status": "ok", "rejected", "not_found" or "error",
never an exception, so the agent can explain what happened.

    uv run python dept_of_snow/mcp_servers/ads_backend_server.py   # waits for an MCP client
"""

import copy
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from mcp.server.mcpserver import MCPServer

SEED_FILE = Path(__file__).parent / "data" / "ads_seed.json"
ALASKA = ZoneInfo("America/Anchorage")
EVAL_CLOCK = datetime(2026, 12, 4, 14, 30, tzinfo=ALASKA)  # the storm scenario's "now"

# Rules from the ADS policy documents that the backend enforces itself.
HOURS_CAP = 12  # ADS-OPS-101 §6: 12 consecutive on-duty hours
MIN_RETURNING_LOAD_PCT = 30  # ADS-OPS-101 §4: a returning unit needs 30% of its load
REORDER_PCT, RATION_PCT = 25, 10  # ADS-OPS-101 §8
HEADLINE_MAX, BODY_MAX = 80, 500  # ADS-PIO-310 §3
BULLETIN_FIELDS = ["Corridor:", "Mileposts:", "Condition:", "Action Required:", "Next Update Time:"]
CHLORIDES = {"salt", "mgcl2"}  # prohibited in salmon-stream buffer zones (ADS-OPS-101 §7)

mcp = MCPServer(
    name="ads-backend",
    instructions=(
        "Alaska Department of Snow (fictional) road status, RWIS readings, incidents, plow fleet, "
        "material inventory and 511 bulletins. Corridor IDs look like SEW-064-075 (highway, from MP, to MP)."
    ),
)

# ---------------------------------------------------------------------------
# State: the seed data, loaded once. Tests call reset_state() for a fresh copy.
# ---------------------------------------------------------------------------

SEED = json.loads(SEED_FILE.read_text())
state: dict = {}
counters: dict[str, int] = {}


def reset_state() -> None:
    state.clear()
    state.update(copy.deepcopy(SEED))
    state["work_orders"], state["closure_records"], state["bulletins"] = [], [], []
    counters.clear()


reset_state()


def eval_mode() -> bool:
    return os.getenv("ADK_EVAL_MODE", "false").lower() == "true"


def now() -> str:
    return (EVAL_CLOCK if eval_mode() else datetime.now(ALASKA)).isoformat(timespec="minutes")


def new_id(prefix: str, *inputs) -> str:
    """WO-0001 style IDs; in eval mode a hash of the inputs, so reruns give the same ID."""
    if eval_mode():
        digest = hashlib.sha256(json.dumps(inputs, sort_keys=True, default=str).encode()).hexdigest()[:8].upper()
        return f"{prefix}-EVAL-{digest}"
    counters[prefix] = counters.get(prefix, 0) + 1
    return f"{prefix}-{counters[prefix]:04d}"


def save(collection: str, record: dict) -> None:
    state[collection].append(record)


def find(collection: str, item_id: str) -> dict | None:
    item_id = item_id.strip().upper()
    return next((item for item in state[collection] if item["id"].upper() == item_id), None)


def not_found(kind: str, item_id: str, collection: str) -> dict:
    valid = [item["id"] for item in state[collection]]
    return {"status": "not_found", "message": f"No {kind} '{item_id}'. Valid IDs: {', '.join(valid)}."}


def corridor_label(c: dict) -> str:
    return f"{c['highway']} MP {c['from_mp']}-{c['to_mp']} ({c['place']})"


# ---------------------------------------------------------------------------
# Road status
# ---------------------------------------------------------------------------


@mcp.tool()
def list_corridors(tier: int | None = None, district: str | None = None) -> dict:
    """List ADS highway corridors with their tier, current status and special zones.

    Filter by priority tier (1, 2 or 3) and/or district (Central, Mat-Su, Kenai, Northern).
    For the weather readings on one corridor, call get_corridor_status.
    """
    rows = []
    for c in state["corridors"]:
        if tier is not None and c["tier"] != tier:
            continue
        if district and c["district"].lower() != district.lower():
            continue
        rows.append(
            {
                "corridor_id": c["id"],
                "name": corridor_label(c),
                "tier": c["tier"],
                "district": c["district"],
                "status": c["status"],
                "lanes": c["lanes"],
                "avalanche_zone": c["avalanche_zone"],
                "salmon_buffer_zone": c["salmon_buffer_zone"],
            }
        )
    return {"status": "ok", "count": len(rows), "corridors": rows}


@mcp.tool()
def get_corridor_status(corridor_id: str) -> dict:
    """Full status of one corridor: RWIS weather readings, road status and active incidents.

    RWIS fields: sustained_wind_mph (10-minute average), gust_mph, visibility_mi,
    persisted_minutes (how long current conditions have lasted), pavement_temp_f,
    dew_point_f, moisture_present, ice_glaze_in, friction (mu), drift_depth_ft,
    avalanche_hazard (1-5, null outside avalanche zones), avalanche_control_in_progress.
    Compare them with the closure thresholds in the ADS policy documents.
    """
    corridor = find("corridors", corridor_id)
    if not corridor:
        return not_found("corridor", corridor_id, "corridors")
    incidents = [i for i in state["incidents"] if i["corridor_id"] == corridor["id"]]
    return {
        "status": "ok",
        "corridor": {**corridor, "name": corridor_label(corridor)},
        "active_incidents": incidents,
        "as_of": now(),
    }


@mcp.tool()
def update_road_closure_status(
    corridor_id: str,
    new_status: Literal["open", "advisory", "closed", "reopened"],
    reason: str,
    trigger_code: Literal["WIND_VIS", "AVALANCHE", "ICE", "INCIDENT", "DRIFT"] | None = None,
    approved_by: str | None = None,
) -> dict:
    """Record a change to a corridor's road status.

    Closing or reopening a road needs the District Superintendent's approval
    (ADS-OPS-204 §6-7). Without approved_by, a closure is recorded only as
    "closure_recommended" and a reopening as "reopening_recommended", and the road's
    status does not change. Give the trigger_code for a closure. Only pass approved_by
    when the operator has said who approved it.
    """
    corridor = find("corridors", corridor_id)
    if not corridor:
        return not_found("corridor", corridor_id, "corridors")
    if new_status == "closed" and not trigger_code:
        return {"status": "rejected", "message": "A closure needs a trigger_code (WIND_VIS, AVALANCHE, ICE, INCIDENT, DRIFT)."}

    needs_approval = new_status in ("closed", "reopened")
    if needs_approval and not approved_by:
        recorded = "closure_recommended" if new_status == "closed" else "reopening_recommended"
        note = "Recorded as a recommendation. The District Superintendent must approve it before the road status changes."
    else:
        recorded = new_status
        note = "Road status updated."
        corridor["status"] = "open" if new_status == "reopened" else new_status
        if new_status == "closed":
            note += " Next: a 511 CLOSURE bulletin within 15 minutes (ADS-PIO-310)."
            if corridor["tier"] == 1:
                note += " Tier 1: the Superintendent notifies the Alaska State Troopers and the PIO."

    record = {
        "record_id": new_id("CLS", corridor["id"], new_status, trigger_code, approved_by),
        "corridor_id": corridor["id"],
        "corridor": corridor_label(corridor),
        "recorded_status": recorded,
        "trigger_code": trigger_code,
        "reason": reason,
        "approved_by": approved_by,
        "recorded_at": now(),
    }
    save("closure_records", record)
    return {"status": "ok", "record": record, "road_status_now": corridor["status"], "note": note}


# ---------------------------------------------------------------------------
# Incidents
# ---------------------------------------------------------------------------


@mcp.tool()
def list_active_incidents(corridor_id: str | None = None) -> dict:
    """Active incidents (crashes, jackknifed trucks, spinouts) with lanes blocked and location.

    Optionally filter by corridor. Each incident has lon/lat for routing a plow to it.
    """
    incidents = state["incidents"]
    if corridor_id:
        incidents = [i for i in incidents if i["corridor_id"].upper() == corridor_id.strip().upper()]
    return {"status": "ok", "count": len(incidents), "incidents": incidents}


# ---------------------------------------------------------------------------
# Fleet
# ---------------------------------------------------------------------------


def with_hours_remaining(unit: dict) -> dict:
    return {**unit, "hours_remaining": round(HOURS_CAP - unit["operator_hours_on_duty"], 1)}


@mcp.tool()
def list_plow_units(
    district: str | None = None,
    status: Literal["available", "returning", "busy", "off_duty"] | None = None,
    unit_type: Literal["heavy_wing_plow", "single_axle", "motor_grader"] | None = None,
) -> dict:
    """Plow units with type, status, position (lon/lat), material, load and operator hours.

    hours_remaining is the time left before the operator's 12-hour cap. Filter by
    district, status and/or unit type. Rank candidates by road travel time with the
    routing tools, not by straight-line distance.
    """
    units = []
    for u in state["units"]:
        if district and u["district"].lower() != district.lower():
            continue
        if status and u["status"] != status:
            continue
        if unit_type and u["type"] != unit_type:
            continue
        units.append(with_hours_remaining(u))
    return {"status": "ok", "count": len(units), "units": units}


@mcp.tool()
def dispatch_plow_unit(
    unit_id: str,
    corridor_id: str,
    priority_tier: int,
    plow_blade_config: str,
    estimated_travel_minutes: float,
    estimated_work_hours: float = 2.0,
    incident_id: str | None = None,
    notes: str | None = None,
) -> dict:
    """Assign a plow unit to a corridor (or an incident on it) and create a work order.

    Pass the road travel time you used to choose the unit (ADS-OPS-101 §4). Rejected if
    the unit isn't available (or returning with at least 30% load), or if travel plus
    work time would take its operator past the 12-hour cap. Material and unit-type
    concerns come back as warnings.
    """
    unit = find("units", unit_id)
    if not unit:
        return not_found("unit", unit_id, "units")
    corridor = find("corridors", corridor_id)
    if not corridor:
        return not_found("corridor", corridor_id, "corridors")
    incident = find("incidents", incident_id) if incident_id else None
    if incident_id and not incident:
        return not_found("incident", incident_id, "incidents")

    # Hard rules.
    if unit["status"] not in ("available", "returning"):
        return {"status": "rejected", "message": f"{unit['id']} is {unit['status']} ({unit['assignment']}). Choose another unit."}
    if unit["status"] == "returning" and unit["load_pct"] < MIN_RETURNING_LOAD_PCT:
        return {"status": "rejected", "message": f"{unit['id']} is returning with {unit['load_pct']}% load; it needs at least {MIN_RETURNING_LOAD_PCT}%."}
    hours_after = unit["operator_hours_on_duty"] + estimated_travel_minutes / 60 + estimated_work_hours
    if hours_after > HOURS_CAP:
        return {
            "status": "rejected",
            "message": (
                f"{unit['id']}'s operator has {unit['operator_hours_on_duty']} h on duty; this assignment would reach "
                f"{hours_after:.1f} h, past the {HOURS_CAP}-hour cap (ADS-OPS-101 §6). Send another unit or plan a crew swap."
            ),
        }

    # Soft rules: the work order is still created, with warnings.
    warnings = []
    if corridor["salmon_buffer_zone"] and unit["material"] in CHLORIDES:
        warnings.append(
            f"{unit['id']} carries {unit['material']}, a chloride prohibited in the salmon-stream buffer zone "
            f"({corridor['salmon_buffer_zone']}). Its spreader must be off there, or assign a sand-only unit."
        )
    if incident and incident["lanes_blocked"] > 0 and corridor["tier"] == 1 and unit["type"] != "heavy_wing_plow":
        warnings.append(f"{incident['id']} blocks a Tier 1 lane: the lead unit must be a heavy wing-plow; {unit['id']} may only support.")
    if estimated_travel_minutes > 45 and corridor["tier"] == 1:
        warnings.append("Travel time exceeds 45 minutes for Tier 1: notify the District Superintendent and request mutual aid.")
    if priority_tier != corridor["tier"]:
        warnings.append(f"priority_tier {priority_tier} differs from the corridor's tier {corridor['tier']}.")

    work_order = {
        "work_order_id": new_id("WO", unit["id"], corridor["id"], incident_id, priority_tier),
        "unit_id": unit["id"],
        "unit_type": unit["type"],
        "operator_hours_at_dispatch": unit["operator_hours_on_duty"],
        "corridor_id": corridor["id"],
        "corridor": corridor_label(corridor),
        "incident_id": incident_id,
        "priority_tier": priority_tier,
        "plow_blade_config": plow_blade_config,
        "material": unit["material"],
        "travel_time_minutes_used_for_decision": estimated_travel_minutes,
        "estimated_work_hours": estimated_work_hours,
        "notes": notes,
        "created_at": now(),
    }
    save("work_orders", work_order)
    unit["status"], unit["assignment"] = "busy", f"{work_order['work_order_id']} on {corridor['id']}"
    return {"status": "ok", "work_order": work_order, "warnings": warnings}


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------


@mcp.tool()
def get_salt_sand_inventory(depot_id: str | None = None) -> dict:
    """Salt, sand and magnesium chloride stock at one depot (or all depots), with each level's status.

    Level status: "ok"; "reorder" below 25% of capacity; "rationed_tier1_only" below 10%
    (ADS-OPS-101 §8). Depot IDs: TUDOR, GIRDWOOD, PALMER, WASILLA, SOLDOTNA, FAIRBANKS.
    """
    if depot_id:
        depot = find("depots", depot_id)
        if not depot:
            return not_found("depot", depot_id, "depots")
        depots = [depot]
    else:
        depots = state["depots"]

    report = []
    for d in depots:
        materials = {}
        for material, tons in d["stock_tons"].items():
            pct = round(100 * tons / d["capacity_tons"][material])
            level = "rationed_tier1_only" if pct < RATION_PCT else "reorder" if pct < REORDER_PCT else "ok"
            materials[material] = {"tons": tons, "capacity_tons": d["capacity_tons"][material], "percent": pct, "level": level}
        report.append({"depot_id": d["id"], "name": d["name"], "district": d["district"], "materials": materials})
    return {"status": "ok", "depots": report, "as_of": now()}


# ---------------------------------------------------------------------------
# Public 511 bulletins
# ---------------------------------------------------------------------------


@mcp.tool()
def publish_511_bulletin(
    corridor_id: str,
    severity: Literal["INFO", "ADVISORY", "WARNING", "CLOSURE", "REOPENED", "EMERGENCY"],
    headline: str,
    message_body: str,
    draft_only: bool = True,
    approved_by: str | None = None,
) -> dict:
    """Save a 511 bulletin as a DRAFT (the default) or publish it.

    The body must have the five fields of ADS-PIO-310 §3, in order: Corridor:, Mileposts:,
    Condition:, Action Required:, Next Update Time:. Limits: headline 80 characters,
    body 500. Publishing (draft_only=False) needs approved_by: the Emergency Operations
    Duty Officer, or the PIO for EMERGENCY. Only publish after the operator explicitly
    confirms that approval; otherwise save a draft.
    """
    corridor = find("corridors", corridor_id)
    if not corridor:
        return not_found("corridor", corridor_id, "corridors")

    problems = []
    if len(headline) > HEADLINE_MAX:
        problems.append(f"Headline is {len(headline)} characters; the limit is {HEADLINE_MAX}.")
    if len(message_body) > BODY_MAX:
        problems.append(f"Body is {len(message_body)} characters; the limit is {BODY_MAX}.")
    positions = [message_body.find(field) for field in BULLETIN_FIELDS]
    missing = [field for field, pos in zip(BULLETIN_FIELDS, positions) if pos < 0]
    if missing:
        problems.append(f"Missing required field(s): {', '.join(missing)}")
    elif positions != sorted(positions):
        problems.append(f"Fields are out of order; use: {' '.join(BULLETIN_FIELDS)}")

    required_approver = "ADS Public Information Officer" if severity == "EMERGENCY" else "ADS Emergency Operations Duty Officer"
    published = False
    if draft_only:
        note = "Saved as DRAFT (not public)."
    elif not approved_by:
        note = f"Saved as DRAFT: publishing needs approval from the {required_approver} (approved_by)."
    elif problems:
        note = "Saved as DRAFT: fix the problems listed before publishing."
    else:
        published = True
        note = f"PUBLISHED to 511, approved by {approved_by}."

    if severity == "CLOSURE" and corridor["tier"] == 1:
        note += " Tier 1 closure: also issue the bulletin in Spanish (ADS-PIO-310 §7)."
    if severity == "EMERGENCY":
        note += " EMERGENCY: issue in English, Spanish and Tagalog; the PIO asks the SEOC for EAS/WEA alerts."

    bulletin = {
        "bulletin_id": new_id("B511", corridor["id"], severity, headline, message_body),
        "corridor_id": corridor["id"],
        "severity": severity,
        "headline": headline,
        "message_body": message_body,
        "state": "PUBLISHED" if published else "DRAFT",
        "approved_by": approved_by if published else None,
        "required_approver": required_approver,
        "saved_at": now(),
    }
    save("bulletins", bulletin)
    return {"status": "ok", "bulletin": bulletin, "problems": problems, "note": note}


if __name__ == "__main__":
    mcp.run()  # stdio transport: the ADK agent is the client
