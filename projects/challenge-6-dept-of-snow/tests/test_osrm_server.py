"""OSRM routing tools. Input checks run offline; the rest call the public OSRM demo server.

    uv run pytest -m "not network"   # skip the live calls
"""

import pytest

import osrm_server as osrm

# Points snapped to the road network (lon, lat).
WS24_MEADOW_LAKES = (-149.600726, 61.581399)
PL09_PALMER = (-149.112, 61.598992)
PARKS_WASILLA_INCIDENT = (-149.441495, 61.5785)
TURNAGAIN_INPUT = (-149.1815, 60.7836)


async def test_swapped_coordinates_are_caught_offline():
    result = await osrm.calculate_plow_route(61.58, -149.6, *PARKS_WASILLA_INCIDENT)
    assert result["status"] == "error"
    assert "swap" in result["message"]


async def test_matrix_needs_units_and_destinations():
    result = await osrm.compute_dispatch_matrix([], [osrm.Place(id="X", lon=-149.4, lat=61.5)])
    assert result["error_code"] == "InvalidQuery"


async def test_matrix_caps_coordinates():
    many = [osrm.Place(id=str(i), lon=-149.4, lat=61.5) for i in range(30)]
    result = await osrm.compute_dispatch_matrix(many, many[:1])
    assert result["error_code"] == "TooBig"


async def test_network_failure_returns_error(monkeypatch):
    monkeypatch.setattr(osrm, "OSRM_BASE_URL", "http://127.0.0.1:9")  # nothing listens here
    result = await osrm.snap_to_road_network(*PARKS_WASILLA_INCIDENT)
    assert result["error_code"] == "NetworkError"


@pytest.mark.network
async def test_route_from_meadow_lakes_to_wasilla():
    result = await osrm.calculate_plow_route(*WS24_MEADOW_LAKES, *PARKS_WASILLA_INCIDENT)
    assert result["status"] == "ok"
    assert 5 < result["duration_minutes"] < 20
    assert "Parks Highway" in result["main_roads"]


@pytest.mark.network
async def test_snap_turnagain_pass_onto_seward_highway():
    result = await osrm.snap_to_road_network(*TURNAGAIN_INPUT)
    assert result["road_name"] == "Seward Highway"
    assert result["distance_from_input_m"] > 1000  # the input point is off the road


@pytest.mark.network
async def test_no_route_is_an_error_not_an_exception():
    result = await osrm.calculate_plow_route(-149.6, 61.5, -150.0, 10.0)  # Alaska to mid-Pacific
    assert result["status"] == "error"
    assert result["error_code"] in {"NoRoute", "NoSegment"}


@pytest.mark.network
async def test_matrix_ranks_returning_wasilla_unit_first():
    result = await osrm.compute_dispatch_matrix(
        [osrm.Place(id="PL-09", lon=PL09_PALMER[0], lat=PL09_PALMER[1]),
         osrm.Place(id="WS-24", lon=WS24_MEADOW_LAKES[0], lat=WS24_MEADOW_LAKES[1])],
        [osrm.Place(id="INC-2041", lon=PARKS_WASILLA_INCIDENT[0], lat=PARKS_WASILLA_INCIDENT[1])],
    )
    destination = result["destinations"][0]
    assert destination["fastest_unit"] == "WS-24"
    assert [u["unit_id"] for u in destination["ranked_units"]] == ["WS-24", "PL-09"]
