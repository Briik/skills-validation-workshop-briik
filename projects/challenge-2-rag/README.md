# Challenge 2 · RAG: Yard Leaves Advisor

A multi-agent ADK system with **two grounding tools**:

- a private **RAG data store** in **Vertex AI Search** (AI Applications), holding survey records for a 120 ft x 70 ft yard: leaf depth, volume and weight on a 10 ft grid;
- **Google Search**, for live or general information the records don't have, such as weather, pickup rules and equipment.

A root agent reads each question and routes it to the right sub-agent, or to both.

## What it demonstrates

| Requirement | Where it lives |
|---|---|
| Create a RAG data store | [`setup_datastore.sh`](setup_datastore.sh): a Cloud Storage bucket plus a Vertex AI Search data store, imported from the bucket |
| Sub-agent for private search | `yard_records_agent` in [`yard_leaves/agent.py`](yard_leaves/agent.py), using `VertexAiSearchTool` on the data store |
| Sub-agent for Google Search | `web_search_agent`, using `google_search` |
| Root agent routes questions | `root_agent` (`yard_leaves`) calls the sub-agents through `AgentTool`, following the routing rules in its instruction. If the records can't answer, it falls back to Google Search |

```mermaid
flowchart LR
    U[User question] --> R[yard_leaves<br/>root agent]
    R -- "about this yard" --> Y[yard_records_agent]
    R -- "live / general" --> W[web_search_agent]
    Y --> VS[(Vertex AI Search<br/>data store)]
    W --> GS[(Google Search)]
    VS -.-> B[(GCS bucket<br/>data/*.md)]
```

**Why `AgentTool` and not `sub_agents`?** Built-in grounding tools (`VertexAiSearchTool` and `google_search`) must be the only tool on their agent. Wrapping each one in its own agent and exposing it to the root as a tool means the root keeps control. It can call one sub-agent, call both, and combine the answers.

## The corpus

[`generate_corpus.py`](generate_corpus.py) builds the documents in [`data/`](data/) in two stages, so every document agrees on every number:

1. **Facts, computed in code.** The yard is 84 cells of 10 ft x 10 ft: rows A (north) to G (south), columns 1 (west) to 12 (east). Each tree drops leaves according to its distance from the cell, and a north-west wind drifts them south-east. Volume is `100 sq ft x depth in / 12`, and dry and wet weight use per-species densities. Everything is saved to `data/yard_facts.json`.
2. **Prose, written by Gemini.** Gemini (`CORPUS_MODEL`) writes five reference documents from those facts: a grid spec, the survey, a density handbook, a clearing plan and an FAQ. Code inserts the zone and cell tables verbatim.
3. **One record per cell.** Code writes 84 short files in `data/cells/`, one per cell. Search returns short excerpts from long documents, so one row of an 84-row table is easy to miss, while a small record titled "Cell F10" is found directly. This is a common RAG lesson: shape documents around the questions people will ask.

The documents are already generated. Re-run `uv run python generate_corpus.py` only if you change the yard model.

## GCP services used

- **Vertex AI Search** (`discoveryengine.googleapis.com`): the data store. Billable for storage and per query.
- **Cloud Storage**: the bucket the data store imports from.
- **Vertex AI Gemini API** (`aiplatform.googleapis.com`) with **Grounding with Google Search**: billable per token and per grounded request.

## Setup

```bash
gcloud auth application-default login
cd projects/challenge-2-rag
cp .env.example .env      # then set GOOGLE_CLOUD_PROJECT
uv sync
./setup_datastore.sh      # bucket + data store + import (indexing takes ~5-15 min)
```

The script can be re-run safely: it syncs `data/` to the bucket and re-imports with `reconciliationMode: FULL`, so the data store mirrors the folder. There is no `gcloud` command for Vertex AI Search data stores, so the script calls the Discovery Engine REST API with `curl`.

**Console check (optional):** go to **AI Applications → Data Stores → Yard leaves corpus → Documents**. You should see 89 documents: 5 reference documents and 84 cell records.

## Run

```bash
uv run adk web .
```

Open http://127.0.0.1:8000 and pick `yard_leaves`. In the Events tab, watch which sub-agent the root calls.

Questions to try:

| Question | Expected route |
|---|---|
| How much do the wet leaves in cell C5 weigh compared to dry? | `yard_records_agent` |
| How many bags do I need for Zone 2? | `yard_records_agent` |
| What's the best time of day to rake leaves to avoid them blowing around? | `web_search_agent` |
| What is the depth in cell F10, and is it worth renting a lawn sweeper for that pine area or is a rake fine? | both |
| How many leaves does my neighbor's yard have? | `yard_records_agent` says NOT IN YARD RECORDS, so the root falls back to `web_search_agent` |

### Expected output

The wording varies between runs. The figures come straight from the records:

```
Q: How much do the wet leaves in cell C5 weigh compared to dry?
  -> routes to yard_records_agent
In cell C5, the wet leaves weigh 252.1 lbs, compared to a dry weight of 91.7 lbs ...
Sources: yard records

Q: How many bags do I need to clear Zone 2?
  -> routes to yard_records_agent
To clear Zone 2 (North Oak Canopy, covering cells A4-C7), you will need:
* 70 bags if bagged loose (averaging 21.8 wet lbs per loose bag)
* 7 bags if shredded
Sources: yard records

Q: What is the depth in cell F10, and is it worth renting a lawn sweeper ...?
  -> routes to yard_records_agent
  -> routes to web_search_agent
Accumulation depth: 2.25 in ... 89% Eastern White Pine needles and 11% Northern Red Oak ...
A rake (or a blower) is fine - renting a lawn sweeper is not worth it for this area ...
Sources: yard records + Google Search
```

## Cleanup

```bash
./teardown_datastore.sh
```

This deletes the data store and the bucket. The APIs stay enabled, which costs nothing.
