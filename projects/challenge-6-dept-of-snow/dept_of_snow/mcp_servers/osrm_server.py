"""OSRM Routing: an MCP server that gives the agents real road travel times in Alaska.

    calculate_plow_route     drive time, distance and main roads between two points
    snap_to_road_network     the nearest drivable road to a point (is this on a highway?)
    compute_dispatch_matrix  drive times from many units to many destinations, ranked

It calls the OSRM HTTP API (Open Source Routing Machine, v26.6.1). By default that is
the free public demo server at https://router.project-osrm.org (no key; fine for a lab,
not for production traffic). Set OSRM_BASE_URL to use your own OSRM instance.

Why road time instead of straight-line distance? The ADS dispatch SOP (ADS-OPS-101 §4)
ranks plows by road travel time: Turnagain Arm and the mountain passes make two points
that look close on a map an hour apart by road.

Two OSRM habits to know:
  - Coordinates are (longitude, latitude), in that order. Alaska longitudes are negative.
  - Times are normal-conditions car times. OSRM knows nothing about storm closures.

Every tool returns a dict. On failure it is {"status": "error", "error_code": ..., "message": ...}
rather than an exception, so the agent can explain the problem to the operator.

The ADK agent starts this file as a child process and talks to it over stdio. To see it
start on its own (it then waits for an MCP client on stdin):

    uv run python dept_of_snow/mcp_servers/osrm_server.py
"""

import os

import httpx
from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, Field

OSRM_BASE_URL = os.getenv("OSRM_BASE_URL", "https://router.project-osrm.org").rstrip("/")
PROFILE = "driving"  # the public server only serves the car profile
TIMEOUT_SECONDS = 15
MAX_MATRIX_COORDINATES = 25  # keep requests polite on the shared demo server

# What OSRM's error codes mean, in words an operator understands.
ERROR_HINTS = {
    "NoRoute": "No road route connects these points (for example, a place reachable only by ferry or air).",
    "NoSegment": "A point is too far from any road. Check the coordinates (longitude first, then latitude).",
    "InvalidQuery": "OSRM could not read the request. Check the coordinates.",
    "InvalidValue": "A coordinate is out of range. Longitude is -180 to 180, latitude -90 to 90.",
    "TooBig": "Too many coordinates in one request.",
    "NoTable": "OSRM could not build the travel-time table.",
}

mcp = MCPServer(
    name="osrm-routing",
    instructions=(
        "Road routing for Alaska from OSRM. Coordinates are longitude, latitude. "
        "Use road travel time, never straight-line distance, to rank plow units."
    ),
)


class Place(BaseModel):
    """A named point: a plow unit's position, a depot, an incident or a corridor."""

    id: str = Field(description="Your label for the point, e.g. a unit ID 'WS-24' or corridor ID 'PRK-035-052'.")
    lon: float = Field(description="Longitude (negative in Alaska), e.g. -149.44.")
    lat: float = Field(description="Latitude, e.g. 61.58.")


def error(code: str, message: str | None = None) -> dict:
    return {"status": "error", "error_code": code, "message": message or ERROR_HINTS.get(code, code)}


def check_coordinate(lon: float, lat: float) -> str | None:
    """A message if (lon, lat) can't be a real point, else None."""
    if not -90 <= lat <= 90:
        return f"Latitude {lat} is out of range. Did you swap longitude and latitude?"
    if not -180 <= lon <= 180:
        return f"Longitude {lon} is out of range (-180 to 180)."
    return None


async def call_osrm(service: str, places: list[tuple[float, float]], params: dict) -> dict:
    """GET {OSRM_BASE_URL}/{service}/v1/driving/{lon,lat;lon,lat...} and return the JSON.

    Returns an error dict for network failures and for any OSRM code other than "Ok".
    """
    coords = ";".join(f"{lon},{lat}" for lon, lat in places)
    url = f"{OSRM_BASE_URL}/{service}/v1/{PROFILE}/{coords}"
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            response = await client.get(url, params=params)
    except httpx.HTTPError as exc:
        return error("NetworkError", f"Could not reach the routing service at {OSRM_BASE_URL}: {exc!r}")
    try:
        data = response.json()
    except ValueError:
        return error(f"HTTP{response.status_code}", f"The routing service returned HTTP {response.status_code}.")
    code = data.get("code", f"HTTP{response.status_code}")
    if code != "Ok":
        return error(code, ERROR_HINTS.get(code) or data.get("message"))
    return data


def snapped(waypoint: dict) -> dict:
    """The useful part of an OSRM waypoint: where the point landed on the road network."""
    return {
        "road_name": waypoint.get("name") or "(unnamed road)",
        "snapped_lon": waypoint["location"][0],
        "snapped_lat": waypoint["location"][1],
        "distance_from_input_m": round(waypoint.get("distance", 0)),
    }


@mcp.tool()
async def calculate_plow_route(origin_lon: float, origin_lat: float, dest_lon: float, dest_lat: float) -> dict:
    """Road distance, drive time and the main roads from an origin to a destination.

    Use it for one unit to one place, e.g. a plow's position to an incident. For several
    units at once, use compute_dispatch_matrix instead. Coordinates are longitude, latitude.
    Drive times assume normal road conditions.
    """
    for lon, lat in [(origin_lon, origin_lat), (dest_lon, dest_lat)]:
        if problem := check_coordinate(lon, lat):
            return error("InvalidValue", problem)

    # steps=true is needed for the leg summary (the main road names); overview=false skips the geometry.
    data = await call_osrm(
        "route", [(origin_lon, origin_lat), (dest_lon, dest_lat)], {"overview": "false", "steps": "true"}
    )
    if data.get("status") == "error":
        return data

    route = data["routes"][0]
    summary = route["legs"][0].get("summary", "")
    return {
        "status": "ok",
        "duration_minutes": round(route["duration"] / 60, 1),
        "distance_km": round(route["distance"] / 1000, 1),
        "distance_miles": round(route["distance"] / 1609.344, 1),
        "main_roads": [road for road in summary.split(", ") if road],
        "origin": snapped(data["waypoints"][0]),
        "destination": snapped(data["waypoints"][1]),
        "source": "OSRM, normal-conditions car times",
    }


@mcp.tool()
async def snap_to_road_network(lon: float, lat: float) -> dict:
    """The nearest drivable road to a point: its name, the snapped point and how far away it is.

    Use it to check that a reported location is on a road (e.g. on the Seward Highway)
    before routing to it. A large distance_from_input_m means the point is off-road.
    """
    if problem := check_coordinate(lon, lat):
        return error("InvalidValue", problem)
    data = await call_osrm("nearest", [(lon, lat)], {"number": 1})
    if data.get("status") == "error":
        return data
    return {"status": "ok", **snapped(data["waypoints"][0])}


@mcp.tool()
async def compute_dispatch_matrix(units: list[Place], destinations: list[Place]) -> dict:
    """Road drive times from every unit to every destination, fastest unit first.

    Use it to choose which plow to send: pass the candidate units' positions and the
    incident or corridor point(s). For each destination it returns the units ranked by
    road travel time, plus any unit that has no road route there. At most 25 points in total.
    """
    if not units or not destinations:
        return error("InvalidQuery", "Give at least one unit and one destination.")
    if len(units) + len(destinations) > MAX_MATRIX_COORDINATES:
        return error("TooBig", f"At most {MAX_MATRIX_COORDINATES} units and destinations in total; split the request.")
    for place in [*units, *destinations]:
        if problem := check_coordinate(place.lon, place.lat):
            return error("InvalidValue", f"{place.id}: {problem}")

    # One table request: units are the sources, destinations come after them in the list.
    places = [(p.lon, p.lat) for p in [*units, *destinations]]
    n = len(units)
    data = await call_osrm(
        "table",
        places,
        {
            "sources": ";".join(str(i) for i in range(n)),
            "destinations": ";".join(str(n + j) for j in range(len(destinations))),
            "annotations": "duration,distance",
        },
    )
    if data.get("status") == "error":
        return data

    results = []
    for j, dest in enumerate(destinations):
        reachable, unreachable = [], []
        for i, unit in enumerate(units):
            seconds, meters = data["durations"][i][j], data["distances"][i][j]
            if seconds is None:  # OSRM uses null when there is no road route
                unreachable.append(unit.id)
            else:
                reachable.append(
                    {
                        "unit_id": unit.id,
                        "duration_minutes": round(seconds / 60, 1),
                        "distance_km": round(meters / 1000, 1),
                    }
                )
        reachable.sort(key=lambda r: r["duration_minutes"])
        results.append(
            {
                "destination_id": dest.id,
                "ranked_units": reachable,
                "fastest_unit": reachable[0]["unit_id"] if reachable else None,
                "unreachable_units": unreachable,
            }
        )
    return {"status": "ok", "destinations": results, "source": "OSRM, normal-conditions car times"}


if __name__ == "__main__":
    mcp.run()  # stdio transport: the ADK agent is the client
