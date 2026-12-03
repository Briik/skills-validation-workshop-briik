"""Generate a consistent synthetic corpus for the yard leaf accumulation RAG use-case.

Two stages, so every document agrees on every number:

1. **Facts (code, no AI).** Model the 120 ft x 70 ft yard as 84 grid cells of
   10 ft x 10 ft. Each tree drops leaves in proportion to its distance from the
   cell; a north-west wind adds drift. From each cell's depth and species mix we
   compute volume and dry/wet weight. These facts are the single source of truth.
2. **Prose (Gemini).** Gemini writes each reference document from those facts.
   The tables are rendered by code and inserted verbatim, so they can't drift.

Output: data/*.md (five reference documents), data/cells/cell_<ID>.md (one short
record per cell, so search can find any single cell) and data/yard_facts.json.
setup_datastore.sh uploads the Markdown files to Cloud Storage for Vertex AI Search.

Run:  uv run python generate_corpus.py               (facts, cell records and Gemini prose)
      uv run python generate_corpus.py --cells-only  (facts and cell records only)
"""

import json
import math
import sys
import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

PROJECT = os.getenv("GOOGLE_CLOUD_PROJECT")
LOCATION = os.getenv("GOOGLE_CLOUD_LOCATION", "global")
# A Pro model writes the prose; the agents themselves use GEMINI_MODEL.
CORPUS_MODEL = os.getenv("CORPUS_MODEL", "gemini-3.1-pro-preview")
DATA_DIR = Path(__file__).parent / "data"
SURVEY_DATE = "November 2, 2026"

# ---------------------------------------------------------------------------
# 1. The yard model
# ---------------------------------------------------------------------------
ROWS = "ABCDEFG"  # North (A, y 0-10 ft) to South (G, y 60-70 ft)
COLS = range(1, 13)  # West (1, x 0-10 ft) to East (12, x 110-120 ft)
CELL_SQFT = 100

# Bulk density of loose leaves, lbs per cubic foot.
DENSITY = {
    "Northern Red Oak": {"dry": 2.0, "wet": 5.5},
    "Sugar Maple": {"dry": 1.8, "wet": 6.0},
    "River Birch": {"dry": 1.6, "wet": 5.0},
    "Eastern White Pine": {"dry": 2.5, "wet": 7.0},
}

# Each tree: trunk position (ft), canopy radius (ft), peak leaf depth at the trunk (in).
TREES = [
    {"species": "Northern Red Oak", "cell": "C5", "x": 45, "y": 25, "radius": 30, "peak_in": 5.5,
     "drop": "late October to early December (holds some leaves into winter)"},
    {"species": "Sugar Maple", "cell": "B10", "x": 95, "y": 15, "radius": 22, "peak_in": 4.5,
     "drop": "mid to late October"},
    {"species": "River Birch", "cell": "F2", "x": 15, "y": 55, "radius": 14, "peak_in": 3.0,
     "drop": "early to mid October"},
    {"species": "Eastern White Pine", "cell": "F10", "x": 95, "y": 55, "radius": 15, "peak_in": 2.0,
     "drop": "year-round needle drop, heaviest in September"},
]

# Seven non-overlapping zones that tile all 84 cells.
ZONES = [
    {"zone": 1, "name": "Northwest Lawn", "rows": "ABC", "cols": range(1, 4), "surface": "Kentucky bluegrass turf"},
    {"zone": 2, "name": "North Oak Canopy", "rows": "ABC", "cols": range(4, 8), "surface": "Kentucky bluegrass turf"},
    {"zone": 3, "name": "Northeast Maple Grove", "rows": "ABC", "cols": range(8, 13), "surface": "Turf with cedar mulch beds"},
    {"zone": 4, "name": "Southwest Birch Corner & Patio", "rows": "DEFG", "cols": range(1, 4),
     "surface": "Paver stone patio (D1, D2, E1, E2) and turf"},
    {"zone": 5, "name": "Central Turf & Walkway", "rows": "DEFG", "cols": range(4, 9),
     "surface": "Turf with a pea gravel path along row E"},
    {"zone": 6, "name": "South Pine & Perimeter Hedge", "rows": "DEFG", "cols": range(9, 12),
     "surface": "Cedar mulch beds and turf"},
    {"zone": 7, "name": "East Strip & Compost Area", "rows": "DEFG", "cols": range(12, 13),
     "surface": "Pea gravel staging pad; compost bins in G12"},
]

PATIO = {"D1", "D2", "E1", "E2"}  # Swept hardscape: wind clears most leaves.
COMPOST = "G12"
COMPOST_CAPACITY_CU_FT = 81  # three 1-cubic-yard bins
BAG_CU_FT = 4.0  # loose leaves in a 30-gallon paper yard bag
BAG_LIMIT_LBS = 50
SHRED_RATIO = 10  # mulching vacuum reduces volume 10:1
TURF_RISK_IN = 3.0  # depth that smothers turf within about 7 days


def cell_center(row: str, col: int) -> tuple[float, float]:
    return (col - 1) * 10 + 5, ROWS.index(row) * 10 + 5


def model_cell(row: str, col: int) -> dict:
    """Leaf depth and species mix for one cell."""
    cell = f"{row}{col}"
    x, y = cell_center(row, col)
    contributions = {}
    for tree in TREES:
        distance = math.hypot(x - tree["x"], y - tree["y"])
        reach = tree["radius"] * 1.4  # leaves land a bit beyond the drip line
        if distance < reach:
            contributions[tree["species"]] = tree["peak_in"] * (1 - distance / reach) ** 1.5
    # North-west wind piles oak leaves up toward the south-east.
    drift = 0.4 * (x / 120) * (y / 70)
    contributions["Northern Red Oak"] = contributions.get("Northern Red Oak", 0) + drift

    depth = sum(contributions.values())
    if cell in PATIO:
        depth *= 0.15
    if cell == COMPOST:
        depth = 0.0
    depth = round(depth * 4) / 4  # surveyors measure to the nearest quarter inch

    shares = {s: v / sum(contributions.values()) for s, v in contributions.items() if v > 0}
    shares = {s: round(f, 2) for s, f in sorted(shares.items(), key=lambda kv: -kv[1]) if f >= 0.05}
    total = sum(shares.values())
    shares = {s: f / total for s, f in shares.items()}

    volume = CELL_SQFT * depth / 12
    dry = volume * sum(f * DENSITY[s]["dry"] for s, f in shares.items())
    wet = volume * sum(f * DENSITY[s]["wet"] for s, f in shares.items())
    zone = next(z for z in ZONES if row in z["rows"] and col in z["cols"])
    return {
        "cell": cell,
        "zone": zone["zone"],
        "x_ft": f"{(col - 1) * 10}-{col * 10}",
        "y_ft": f"{ROWS.index(row) * 10}-{(ROWS.index(row) + 1) * 10}",
        "depth_in": depth,
        "species_mix": {s: round(f * 100) for s, f in shares.items()},
        "volume_cu_ft": round(volume, 1),
        "dry_lbs": round(dry, 1),
        "wet_lbs": round(wet, 1),
    }


def build_facts() -> dict:
    cells = [model_cell(r, c) for r in ROWS for c in COLS]
    zones = []
    for z in ZONES:
        zc = [c for c in cells if c["zone"] == z["zone"]]
        volume = sum(c["volume_cu_ft"] for c in zc)
        wet = sum(c["wet_lbs"] for c in zc)
        bags = math.ceil(volume / BAG_CU_FT)
        zones.append({
            "zone": z["zone"],
            "name": z["name"],
            "cells": f"{z['rows'][0]}{z['cols'][0]}-{z['rows'][-1]}{z['cols'][-1]}",
            "cell_count": len(zc),
            "surface": z["surface"],
            "avg_depth_in": round(sum(c["depth_in"] for c in zc) / len(zc), 2),
            "volume_cu_ft": round(volume, 1),
            "volume_cu_yd": round(volume / 27, 2),
            "dry_lbs": round(sum(c["dry_lbs"] for c in zc), 1),
            "wet_lbs": round(wet, 1),
            "bags_loose": bags,
            "bags_shredded": math.ceil(volume / SHRED_RATIO / BAG_CU_FT),
            "avg_wet_lbs_per_loose_bag": round(wet / bags, 1) if bags else 0,
        })
    # Whole-yard totals are sums of the zone figures, so the tables always add up
    # (bags are rounded up zone by zone, because each zone is bagged separately).
    volume = sum(z["volume_cu_ft"] for z in zones)
    wet = sum(z["wet_lbs"] for z in zones)
    dry = sum(z["dry_lbs"] for z in zones)
    shredded = volume / SHRED_RATIO
    return {
        "survey_date": SURVEY_DATE,
        "conditions": "0.6 in of rain in the previous 24 hours; leaves are wet. Wet weights are the current weights.",
        "wind": "The prevailing wind is from the north-west. It drifts oak leaves toward the south-east, "
                "so depth tapers off slowly south and east of the Red Oak (rows D-E, columns 4-6) and the "
                "west edge (column 1) stays nearly bare. Wind also clears most leaves off the patio.",
        "yard": {"length_ft_west_to_east": 120, "width_ft_north_to_south": 70, "area_sq_ft": 8400,
                 "cell_size_ft": "10 x 10", "cell_count": 84, "rows": "A (north) to G (south)",
                 "columns": "1 (west) to 12 (east)"},
        "trees": [{k: v for k, v in t.items() if k not in ("x", "y", "peak_in")} for t in TREES],
        "densities_lbs_per_cu_ft": DENSITY,
        "rules": {
            "cell_volume_cu_ft": "100 sq ft x depth_in / 12",
            "cubic_yard": "27 cu ft",
            "bag": f"30-gallon paper bag holds {BAG_CU_FT} cu ft loose; safety limit {BAG_LIMIT_LBS} lbs",
            "shredding": f"mulching vacuum reduces volume {SHRED_RATIO}:1",
            "turf_risk": f"depth of {TURF_RISK_IN} in or more smothers turf within about 7 days",
            "compost_capacity_cu_ft": COMPOST_CAPACITY_CU_FT,
            "compost_location": COMPOST,
            "patio_cells": sorted(PATIO),
        },
        "zones": zones,
        "totals": {
            "volume_cu_ft": round(volume, 1),
            "volume_cu_yd": round(volume / 27, 2),
            "dry_lbs": round(dry, 1),
            "wet_lbs": round(wet, 1),
            "wet_tons": round(wet / 2000, 2),
            "bags_loose": sum(z["bags_loose"] for z in zones),
            "shredded_volume_cu_ft": round(shredded, 1),
            "bags_shredded": sum(z["bags_shredded"] for z in zones),
            "compost_absorbs_cu_ft_shredded": min(COMPOST_CAPACITY_CU_FT, round(shredded, 1)),
        },
        "turf_risk_cells": [c["cell"] for c in cells if c["depth_in"] >= TURF_RISK_IN],
        "top_cells_by_wet_weight": sorted(cells, key=lambda c: -c["wet_lbs"])[:8],
        "cells": cells,
    }


# ---------------------------------------------------------------------------
# 2. Tables rendered by code (inserted verbatim into documents)
# ---------------------------------------------------------------------------
def zone_table(facts: dict) -> str:
    lines = [
        "| Zone | Name | Cells | Cell count | Avg depth (in) | Volume (cu ft) | Volume (cu yd) | Dry weight (lbs) | Wet weight (lbs) | Loose bags | Shredded bags |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for z in facts["zones"]:
        lines.append(
            f"| {z['zone']} | {z['name']} | {z['cells']} | {z['cell_count']} | {z['avg_depth_in']} | "
            f"{z['volume_cu_ft']:,} | {z['volume_cu_yd']} | {z['dry_lbs']:,} | {z['wet_lbs']:,} | "
            f"{z['bags_loose']} | {z['bags_shredded']} |"
        )
    t = facts["totals"]
    lines.append(
        f"| **All** | **Whole yard** | A1-G12 | 84 | - | **{t['volume_cu_ft']:,}** | **{t['volume_cu_yd']}** | "
        f"**{t['dry_lbs']:,}** | **{t['wet_lbs']:,}** | **{t['bags_loose']}** | **{t['bags_shredded']}** |"
    )
    return "\n".join(lines)


def cell_table(facts: dict) -> str:
    lines = [
        "| Cell | Zone | X (ft) | Y (ft) | Depth (in) | Species mix | Volume (cu ft) | Dry weight (lbs) | Wet weight (lbs) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for c in facts["cells"]:
        mix = ", ".join(f"{s} {p}%" for s, p in c["species_mix"].items()) or "none"
        lines.append(
            f"| {c['cell']} | {c['zone']} | {c['x_ft']} | {c['y_ft']} | {c['depth_in']} | {mix} | "
            f"{c['volume_cu_ft']} | {c['dry_lbs']} | {c['wet_lbs']} |"
        )
    return "\n".join(lines)


def depth_grid(facts: dict) -> str:
    depth = {c["cell"]: c["depth_in"] for c in facts["cells"]}
    lines = ["| Row \\ Col | " + " | ".join(str(c) for c in COLS) + " |", "|---" * 13 + "|"]
    for r in ROWS:
        lines.append(f"| **{r}** | " + " | ".join(f"{depth[f'{r}{c}']}" for c in COLS) + " |")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 3. Documents: Gemini writes the prose from the facts
# ---------------------------------------------------------------------------
SYSTEM = """You write official reference documents for a private yard's leaf accumulation tracking system.
You are given FACTS as JSON. They are the single source of truth.
- Use only numbers that appear in FACTS, copied exactly. Never compute or estimate new totals.
- If you need a number that is not in FACTS, describe it qualitatively instead.
- Refer to zones by their number and name exactly as given (for example "Zone 2 (North Oak Canopy)").
- Write clean Markdown with a single H1 title. Do not wrap the document in a code fence.
- Where a prompt says {{ZONE_TABLE}}, {{CELL_TABLE}} or {{DEPTH_GRID}}, output that placeholder on its own line; it is replaced with an exact table later."""

DOCS = {
    "yard_grid_specification.md": """Title: '# Yard Layout and Grid Specification (120 ft x 70 ft)'.
Cover: the coordinate system (rows, columns, cell size, x/y ranges, how to name a cell); the seven zones
with their cell ranges, cell counts and ground surfaces; the landmark trees with their trunk cells,
canopy radius and drop periods; the patio and compost locations. Include {{DEPTH_GRID}} under a heading
'Current leaf depth by cell (inches)'.""",
    "leaf_accumulation_survey_current.md": """Title: '# Leaf Accumulation Survey: Peak Autumn Assessment'.
Cover: survey date and conditions; a zone summary heading followed by {{ZONE_TABLE}}; whole-yard totals
(volume in cu ft and cu yd, dry and wet weight in lbs and wet tons); the eight heaviest cells by wet weight
with depth, species mix, volume and weights; the turf-risk cells (depth at or above the threshold) and why
they matter; then a heading 'Cell-by-cell measurements' followed by {{CELL_TABLE}}.""",
    "leaf_density_and_weight_handbook.md": """Title: '# Leaf Density, Moisture and Volume-to-Weight Handbook'.
Cover: why volume alone is misleading and how rain changes weight; the density table for each species
(dry and wet lbs per cu ft from FACTS); the formulas in FACTS.rules for cell volume, cubic yards, weight,
bags and shredding, each with one worked example using a real cell from FACTS.top_cells_by_wet_weight;
how mixed-species cells are weighted by species share.""",
    "yard_clearing_operations.md": """Title: '# Yard Clearing Operations and Disposal Plan'.
Cover: equipment guidance (mulching mower for depths up to 2 in, backpack blower, mulching leaf vacuum
with the 10:1 shredding ratio); bagging per zone using the zone loose and shredded bag counts and the
average wet pounds per loose bag against the 50 lb limit; compost capacity in G12 versus the shredded
total; a prioritised clearing plan that starts with the turf-risk cells and the heaviest zones.""",
    "yard_leaf_faq.md": """Title: '# Yard Leaf Accumulation FAQ'.
Write at least 12 question-and-answer pairs a homeowner would ask, each answered with exact figures from
FACTS: yard size and grid; heaviest zone and cell; total volume and weight; dry versus wet weight of a
specific cell; bags needed for a specific zone; compost capacity; which cells risk turf damage; how wind
affects the distribution; how to find any cell's measurements (point to the survey's cell table).""",
}


def write_cell_records(facts: dict) -> None:
    """One short document per cell, written by code, so search can find any single cell."""
    cells_dir = DATA_DIR / "cells"
    cells_dir.mkdir(exist_ok=True)
    zone_names = {z["zone"]: z["name"] for z in facts["zones"]}
    for c in facts["cells"]:
        mix = ", ".join(f"{s} {p}%" for s, p in c["species_mix"].items()) or "no leaves"
        notes = []
        if c["cell"] in facts["turf_risk_cells"]:
            notes.append("Turf-risk cell: depth is at or above 3.0 in, which smothers turf within about 7 days. Clear first.")
        if c["cell"] in facts["rules"]["patio_cells"]:
            notes.append("Paver stone patio cell; wind clears most leaves.")
        if c["cell"] == facts["rules"]["compost_location"]:
            notes.append("Compost bins (capacity 81 cu ft).")
        (cells_dir / f"cell_{c['cell']}.md").write_text(
            f"# Cell {c['cell']} leaf record\n\n"
            f"Survey of {facts['survey_date']}; leaves are wet after rain.\n\n"
            f"- Cell: {c['cell']} (row {c['cell'][0]}, column {c['cell'][1:]})\n"
            f"- Zone: {c['zone']} ({zone_names[c['zone']]})\n"
            f"- Position: x {c['x_ft']} ft from the west edge, y {c['y_ft']} ft from the north edge\n"
            f"- Leaf depth: {c['depth_in']} in\n"
            f"- Species mix: {mix}\n"
            f"- Volume: {c['volume_cu_ft']} cu ft\n"
            f"- Dry weight: {c['dry_lbs']} lbs\n"
            f"- Current wet weight: {c['wet_lbs']} lbs\n"
            + "".join(f"- Note: {n}\n" for n in notes),
            encoding="utf-8",
        )
    print(f"Wrote {len(facts['cells'])} cell records to {cells_dir}")


def render(doc: str, facts: dict) -> str:
    return (doc.replace("{{ZONE_TABLE}}", zone_table(facts))
               .replace("{{CELL_TABLE}}", cell_table(facts))
               .replace("{{DEPTH_GRID}}", depth_grid(facts)))


def main() -> None:
    facts = build_facts()
    DATA_DIR.mkdir(exist_ok=True)
    (DATA_DIR / "yard_facts.json").write_text(json.dumps(facts, indent=2))
    print(f"Facts: {facts['totals']}")
    write_cell_records(facts)
    if "--cells-only" in sys.argv:
        return

    client = genai.Client(vertexai=True, project=PROJECT, location=LOCATION)
    facts_for_prompt = {k: v for k, v in facts.items() if k != "cells"}  # tables carry the cells
    for filename, task in DOCS.items():
        print(f"--> {filename} ({CORPUS_MODEL})")
        response = client.models.generate_content(
            model=CORPUS_MODEL,
            contents=f"FACTS:\n{json.dumps(facts_for_prompt, indent=1)}\n\nTASK:\n{task}",
            config=types.GenerateContentConfig(system_instruction=SYSTEM, temperature=0.2),
        )
        text = render(response.text.strip(), facts)
        (DATA_DIR / filename).write_text(text + "\n", encoding="utf-8")
        print(f"    saved {len(text):,} chars")


if __name__ == "__main__":
    main()
