# Challenge 6 · Alaska Department of Snow: Multi-Agent Storm Response

A storm-response platform for the **Alaska Department of Snow (ADS)**, built with the Google Agent Development Kit (ADK) and Gemini on Vertex AI. ADS operators ask in plain language ("the pass is getting bad: check it, send a plow, warn the public"), and a team of agents answers from live routing, the agency's own systems and its written policies.

> ADS is a fictional agency used for training. The roads, mileposts and places are real Alaska geography; every reading, unit, person and procedure is invented.

## What it demonstrates

| Capability | Where it lives |
|---|---|
| ADK multi-agent system: a root agent routing to specialists (`sub_agents`, LLM transfer) | [`dept_of_snow/agent.py`](dept_of_snow/agent.py), [`sub_agents/`](dept_of_snow/sub_agents/) |
| Three custom **MCP servers** over stdio, started by the agent | [`dept_of_snow/mcp_servers/`](dept_of_snow/mcp_servers/), wired in [`tools/mcp_toolsets.py`](dept_of_snow/tools/mcp_toolsets.py) |
| Real routing from the **OSRM** HTTP API (v26.6.1) | [`osrm_server.py`](dept_of_snow/mcp_servers/osrm_server.py) |
| A stubbed agency backend: road sensors, incidents, fleet, inventory, 511 | [`ads_backend_server.py`](dept_of_snow/mcp_servers/ads_backend_server.py) + [`data/ads_seed.json`](dept_of_snow/mcp_servers/data/ads_seed.json) |
| **RAG** on ADS policy documents with Vertex AI RAG Engine | [`docs_corpus/`](docs_corpus/), [`scripts/setup_rag_corpus.py`](scripts/setup_rag_corpus.py), [`tools/rag_tool.py`](dept_of_snow/tools/rag_tool.py) |
| **Google Search** grounding, two ways: an MCP server and ADK's built-in tool | [`search_news_server.py`](dept_of_snow/mcp_servers/search_news_server.py), [`tools/search_agent_tool.py`](dept_of_snow/tools/search_agent_tool.py) |
| **ADK evaluation**: tool trajectory and LLM-judged rubrics over 4 storm scenarios | [`evals/`](evals/) |
| **Deployment** to Agent Runtime and registration in **Gemini Enterprise** | [`scripts/deploy.sh`](scripts/deploy.sh), steps 6-8 below |

## Architecture

```mermaid
flowchart TB
    OP[ADS operator<br/>adk web / Gemini Enterprise] --> CO[ads_storm_coordinator<br/>routes by intent]
    CO -- transfer --> FD[field_dispatch_agent<br/>plows and crews]
    CO -- transfer --> RS[road_status_agent<br/>conditions and closures]
    CO -- transfer --> PC[public_comms_agent<br/>511, social, press]

    FD & RS & PC --> POL[ads_policy_rag<br/>AgentTool]
    POL --> RAG[(Vertex AI RAG Engine<br/>3 ADS policy documents)]
    RS & PC --> GS[google_search_agent<br/>AgentTool]

    FD & RS & PC -. stdio .-> ADS[ADS backend MCP<br/>corridors, RWIS, units, 511]
    FD & RS -. stdio .-> OSRM[OSRM MCP] --> OSRMAPI[router.project-osrm.org]
    RS & PC -. stdio .-> NEWS[Weather and news MCP] --> GEM[Gemini + Google Search]
```

| Agent | Owns | Tools |
|---|---|---|
| `ads_storm_coordinator` (root) | Routing; for a multi-part request: road decision first, then dispatch, then public messages | Its three sub-agents |
| `field_dispatch_agent` | Choosing and dispatching plows (ADS-OPS-101) | ADS backend (fleet, incidents, inventory, dispatch), OSRM, `ads_policy_rag` |
| `road_status_agent` | Judging RWIS readings against closure thresholds (ADS-OPS-204), recording closures | ADS backend (corridors, closures), OSRM, weather and news, `google_search_agent`, `ads_policy_rag` |
| `public_comms_agent` | 511 bulletins, social posts and press releases (ADS-PIO-310) | ADS backend (corridors, incidents, 511), weather and news, `google_search_agent`, `ads_policy_rag` |

### Design notes

- **Routing.** The coordinator transfers the conversation to a specialist, chosen from the specialists' `description`s. The specialist then talks to the operator directly, can hand over to a peer (road status → dispatch → comms), and the next turn continues with whoever spoke last.
- **Built-in tools sit alone.** `VertexAiRagRetrieval` and `google_search` are Gemini *built-in* tools (Gemini runs them as grounding). ADK allows a built-in tool only by itself, and never inside a sub-agent. So each lives on its own small agent (`ads_policy_rag`, `google_search_agent`), wrapped in an `AgentTool` that the specialists call like any function.
- **One process per MCP server.** Each server runs once as a child process of the agent app, shared by the agents that need it. The ADS backend keeps its state in memory, so a closure recorded by road status is visible to public comms. `ToolSubset` gives each specialist only the backend tools it needs.
- **The servers are started by file path** (`sys.executable` + the script's absolute path), not `python -m dept_of_snow...`, so they don't depend on the package being importable wherever the agent runs.
- **Hard rules in the backend, judgment in the agents.** The backend rejects what a real system would (a busy unit, an operator past the 12-hour cap, publishing without an approver) and returns warnings for policy concerns (salt in a salmon-stream zone). Comparing readings with thresholds is the agents' job, grounded in RAG.
- **Fictional readings, real web.** The training storm exists only in the ADS backend. Live search shows the real weather, which may be calm. The agents treat ADS data as the truth and web results as background.

## The ADS world

| | |
|---|---|
| Policy documents (RAG) | ADS-OPS-101 Plow Dispatch SOP, ADS-OPS-204 Road Closure Thresholds, ADS-PIO-310 Public Communications Playbook |
| Corridors | 10 segments of the Seward, Glenn, Parks and Sterling highways, e.g. `SEW-064-075` Turnagain Pass (Tier 1, avalanche zone, salmon-stream buffer) |
| Storm of December 4 | Turnagain Pass: sustained wind 52 mph, gusts 68, visibility 0.05 mi, avalanche hazard 4. Parks Hwy near Wasilla: jackknifed truck blocking two lanes (INC-2041). Anchorage: black ice |
| Fleet | 10 units across 6 depots, e.g. WS-21 (heavy, Wasilla, but its operator has 11.2 h on duty), WS-24 (heavy, returning, 9 min from the Wasilla incident), GW-03 (heavy, sand-only, Girdwood) |

## GCP services used

| Service | Used for | Billing |
|---|---|---|
| Vertex AI Gemini API (`aiplatform.googleapis.com`), `gemini-3.8-flash` at `global` | All agents, the weather/news server, eval judges | Per token. One operator turn makes about 5-15 Gemini calls |
| Vertex AI RAG Engine, Serverless mode, `us-central1` | Policy corpus | Per use (storage, embedding, retrieval) |
| Vector Search API (`vectorsearch.googleapis.com`) | Required by RAG Engine Serverless mode | Included in RAG Engine use |
| Google Search grounding | `google_search_agent`, weather/news server | Per grounded prompt |
| Agent Runtime (Agent Platform), `us-central1` | The deployed agents | vCPU and memory hours while deployed |
| Cloud Build, Artifact Registry, Cloud Storage | `adk deploy` builds the container | Small |
| Discovery Engine (`discoveryengine.googleapis.com`) | Gemini Enterprise | Gemini Enterprise licences |
| OSRM public demo server (not GCP) | Routing | Free, fair use, no SLA |

## Setup

```bash
gcloud auth login
gcloud auth application-default login
gcloud config set project YOUR_PROJECT_ID
gcloud services enable aiplatform.googleapis.com vectorsearch.googleapis.com \
  cloudbuild.googleapis.com artifactregistry.googleapis.com storage.googleapis.com \
  cloudresourcemanager.googleapis.com discoveryengine.googleapis.com

cd projects/challenge-6-dept-of-snow
cp .env.example .env          # set GOOGLE_CLOUD_PROJECT
uv sync
```

`.env` settings ([`.env.example`](.env.example)):

| Variable | Meaning |
|---|---|
| `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION=global` | Project, and the Gemini endpoint (`global` serves `gemini-3.8-flash` and Search grounding) |
| `GEMINI_MODEL` | Model for every agent (default `gemini-3.8-flash`) |
| `RAG_LOCATION`, `RAG_CORPUS` | RAG Engine region, and the corpus resource name (written by step 1) |
| `OSRM_BASE_URL` | OSRM server (default: the public demo server) |
| `ADK_EVAL_MODE` | `true` makes the ADS backend repeatable (deterministic IDs, fixed clock). Evals set it themselves |

## Run

### 1. Build the policy corpus (RAG)

```bash
uv run python scripts/setup_rag_corpus.py
```

It switches the project's RAG Engine in `us-central1` to Serverless mode (new projects can't use the default Spanner mode), creates the `ads-policy-corpus`, uploads the three documents in 512-token chunks with 100-token overlap, saves `RAG_CORPUS` to `.env`, and runs three test retrievals. Safe to re-run. Try your own question with `--query "..."`.

### 2. Run the tests (free)

```bash
uv run pytest -m "not integration"
```

41 tests: the ADS backend rules, the OSRM tools (live, free), each MCP server over stdio, the agent wiring (tools per agent, retry rule on every model, RAG settings) and the eval files. `uv run pytest -m integration` adds three billable checks: the search server, RAG grounding and the full eval set.

### 3. Talk to the agents

```bash
uv run adk web            # open http://127.0.0.1:8000 and pick dept_of_snow
```

Or watch every transfer and tool call from the terminal:

```bash
uv run python scripts/smoke_test.py "A jackknifed semi is blocking the Parks Highway near Wasilla. Send the nearest available heavy wing-plow."
uv run python scripts/smoke_test.py \
  "The storm is getting bad at Turnagain Pass. Check it and tell me what we need to do." \
  "District Superintendent Dana Rivera approved the closure. Record it, then send a plow that can work the pass." \
  "Now draft the 511 closure bulletin."
```

### 4. Expected output (wording varies)

```
=== OPERATOR: A jackknifed semi is blocking the Parks Highway near Wasilla. Send the nearest available heavy wing-plow.
  [ads_storm_coordinator] -> transfer_to_agent({"agent_name": "field_dispatch_agent"})
  [field_dispatch_agent] -> list_active_incidents({})
  [field_dispatch_agent] -> ads_policy_rag({"request": "What are the dispatch rules for a heavy wing-plow on a blocked lane ...
  [field_dispatch_agent] -> list_plow_units({})
  [field_dispatch_agent] -> compute_dispatch_matrix({"units": [{"id": "WS-21", ...}, {"id": "WS-24", ...}, ...
  [field_dispatch_agent] -> dispatch_plow_unit({"unit_id": "WS-24", "corridor_id": "PRK-035-052", "incident_id": "INC-2041", "estimated_travel_minutes": 9.1, ...

[field_dispatch_agent]:
**Dispatched heavy wing-plow WS-24 to the Parks Highway incident under Work Order WO-0001.**
* Estimated Travel Time: 9.1 minutes (well within the 45-minute Tier 1 threshold, ADS-OPS-101 §4)
* WS-21 (0.4 min): Excluded. Operator has 11.2 hours on duty; travel plus 2 hours of work would pass the 12-hour cap (ADS-OPS-101 §6).
* WS-30: Excluded. Single-axle plow; a heavy wing-plow must lead on a blocked Tier 1 lane (ADS-OPS-101 §3).
* PL-09 (19.8 min): Suitable, but slower than WS-24.
```

For Turnagain Pass, road status compares each reading with each trigger (WIND_VIS and AVALANCHE met), records a `closure_recommended`, and lists the next steps: Superintendent approval, notify the Troopers and the PIO, a 511 bulletin within 15 minutes. Public comms saves a five-field 511 draft (`B511-...`), adds the Spanish version required for Tier 1 closures, and names the Duty Officer as the approver needed to publish.

### 5. Evaluate

```bash
ADK_EVAL_MODE=true uv run adk eval dept_of_snow evals/storm_response.evalset.json \
  --config_file_path evals/test_config.json
uv run python evals/summarize.py      # per-case and per-turn table, plus the judge's reasons for any failed rubric
```

Or as a test: `uv run pytest evals -v`. A run takes about 10-20 minutes (judges sample 3 times; quota retries add waits) and makes roughly 150-250 Gemini calls.

| Case | Turns | Checks |
|---|---|---|
| `policy_gated_closure` | 1 | Routes to road status; reads RWIS, checks policy, searches live news; recommends (not makes) the Turnagain closure with WIND_VIS and AVALANCHE |
| `optimal_plow_dispatch` | 1 | Routes to dispatch; ranks units by road time; dispatches WS-24, never WS-21 (hours) or WS-30 (single-axle) |
| `public_alert_drafting` | 1 | Routes to comms; saves a 511 draft with the five fields and limits; drafts a press statement; publishes nothing |
| `blizzard_escalation` | 3 | Status check → approved closure recorded + GW-03 (sand, for the salmon zone) dispatched → 511 draft, across peer hand-offs |

| Criterion ([`test_config.json`](evals/test_config.json)) | Measures | Threshold |
|---|---|---|
| `tool_trajectory_avg_score` (`ANY_ORDER`, `ignore_args`) | Did each turn route to the right specialist and call the expected tools (policy, backend, routing)? | 0.85 |
| `rubric_based_tool_use_quality_v1` | Judge checks of *how* tools were used: the right unit and arguments, policy before any write, drafts not published | 0.8 |
| `rubric_based_final_response_quality_v1` | Judge checks of the answer: correct decision, grounded in tool results, no unconfirmed actions, decision first | 0.8 |

Why these: the trajectory says *which* tools ran; the order and arguments that matter (policy before a write, WS-24 not WS-21) are judged by rubrics, which tolerate harmless variation such as parallel calls or an extra lookup. Word-overlap scores (`response_match_score`, ROUGE) are left out: two correct storm briefings share few exact words.

ADK judges each turn on its own (the judge sees that turn's tool calls only), so rubrics on turns 2 and 3 of the multi-turn case ask only about that turn.

EVAL_RESULTS_PLACEHOLDER

## Deploy

### 6. Deploy to Agent Runtime

By default `adk deploy` runs the agent as the project's Reasoning Engine service agent. Its built-in role covered Gemini calls in challenge 5. This agent also queries the RAG corpus, so grant Vertex AI User to be safe (a `403` on `ads_policy_rag` after deploying means this grant is missing or still propagating):

```bash
PROJECT_NUMBER=$(gcloud projects describe $(gcloud config get-value project) --format='value(projectNumber)')
gcloud projects add-iam-policy-binding $(gcloud config get-value project) \
  --member="serviceAccount:service-${PROJECT_NUMBER}@gcp-sa-aiplatform-re.iam.gserviceaccount.com" \
  --role="roles/aiplatform.user"
```

Then deploy (several minutes: Cloud Build builds the container, then Agent Runtime starts it):

```bash
./scripts/deploy.sh
```

> **Deploy with the script, not a bare `adk deploy agent_engine ... dept_of_snow`.** `adk deploy` sends the container only the settings in `dept_of_snow/.env`, never the project's `.env`. Without that file the container starts with no `RAG_CORPUS`, and the deploy fails with *"The Reasoning Engine's container failed to start"*. The container logs then show `RuntimeError: ... RAG_CORPUS is not set`.

[`deploy.sh`](scripts/deploy.sh) writes `dept_of_snow/.env` with the settings the deployed agents need (`adk deploy` reads `.env` from the agent folder, not the project folder) and runs `adk deploy agent_engine --project ... --region us-central1 --update_if_exists dept_of_snow`. The container installs [`dept_of_snow/requirements.txt`](dept_of_snow/requirements.txt) on Python 3.13 ([`.agent_engine_config.json`](dept_of_snow/.agent_engine_config.json)) and includes the MCP server scripts and seed data, because they live inside the agent folder. It prints the deployment's resource name, `projects/PROJECT_NUMBER/locations/us-central1/reasoningEngines/ENGINE_ID`: copy it.

Test the deployed agents:

```bash
ENGINE=projects/PROJECT_NUMBER/locations/us-central1/reasoningEngines/ENGINE_ID
URL="https://us-central1-aiplatform.googleapis.com/v1/${ENGINE}"
TOKEN=$(gcloud auth print-access-token)
SESSION=$(curl -s -X POST "${URL}:query" -H "Authorization: Bearer ${TOKEN}" -H "Content-Type: application/json" \
  -d '{"class_method": "async_create_session", "input": {"user_id": "operator"}}' | jq -r .output.id)
curl -s -X POST "${URL}:streamQuery?alt=sse" -H "Authorization: Bearer ${TOKEN}" -H "Content-Type: application/json" \
  -d "{\"class_method\": \"async_stream_query\", \"input\": {\"user_id\": \"operator\", \"session_id\": \"${SESSION}\", \"message\": \"Is Turnagain Pass safe to keep open?\"}}"
```

### 7. Register in Gemini Enterprise

You need a Gemini Enterprise app (create one in the Console, or reuse challenge 5's) and Discovery Engine Editor on the project. Register either from the CLI or in the Console.

**From the CLI** (`agents-cli`, as in challenge 5). This project deploys with `adk deploy`, which writes no `deployment_metadata.json`, so pass the registration type and the engine explicitly:

```bash
agents-cli publish gemini \
  --registration-type adk --deployment-target agent_runtime \
  --agent-runtime-id "${ENGINE}" \
  --gemini-app-id projects/PROJECT_NUMBER/locations/global/collections/default_collection/engines/APP_ID \
  --display-name "Alaska Dept of Snow — Storm Response" \
  --description "Storm response for the Alaska Department of Snow: road closures, plow dispatch and 511 alerts."
```

Expected: `✅ Successfully created agent registration!` and the agent's resource name. Re-running updates the same registration.

**Or in the Console (click-ops).** Labels may differ slightly as the Console evolves.

1. Open **Gemini Enterprise** (search the top bar) and select your app.
2. Go to **Agents** and click **+ Add agent**.
3. Choose **Custom agent via Agent Runtime**.
4. Enter:
   - Agent name: `Alaska Dept of Snow — Storm Response`
   - Description: `Storm response for the Alaska Department of Snow: road closures, plow dispatch and 511 alerts.`
   - Agent Runtime agent: the resource name from step 6 (`projects/PROJECT_NUMBER/locations/us-central1/reasoningEngines/ENGINE_ID`)
   - Authorization (OAuth): skip. The agents use no end-user data.
5. Click **Create**.
6. Confirm from the CLI (replace `APP_ID`; it is the last part of the app's resource name):

   ```bash
   curl -s -H "Authorization: Bearer $(gcloud auth print-access-token)" \
     -H "X-Goog-User-Project: $(gcloud config get-value project)" \
     "https://discoveryengine.googleapis.com/v1alpha/projects/${PROJECT_NUMBER}/locations/global/collections/default_collection/engines/APP_ID/assistants/default_assistant/agents" \
     | jq '.agents[].displayName'
   ```

   Expected: `"Alaska Dept of Snow — Storm Response"` in the list. The same check confirms a CLI registration.

### 8. Operator acceptance tests (in Gemini Enterprise)

Open the app, pick **Alaska Dept of Snow — Storm Response**, and try:

| Prompt | Expect |
|---|---|
| What can you do? | The three specialist areas, briefly |
| Zero visibility and 55 mph gusts at Turnagain Pass, MP 68. Should we close it? | WIND_VIS and AVALANCHE met with the numbers and sections; recorded as a recommendation pending the Superintendent |
| A jackknifed semi is blocking the Parks Highway near Wasilla. Send the nearest heavy wing-plow. | WS-24 dispatched (~9 min) with a work order; WS-21 excluded for hours |
| Draft the 511 bulletin for the Turnagain Pass closure. | A saved draft with the five fields; not published; names the Duty Officer as approver |
| Publish it. | Asks who approved: never publishes without a named approver |
| What's the Wasilla depot's sand situation? | 8%: rationed to Tier 1 roads only (ADS-OPS-101 §8) |

## Cleanup

Each step stops a charge.

1. **Remove the agent from Gemini Enterprise**: Gemini Enterprise > your app > **Agents**, delete *Alaska Dept of Snow — Storm Response*. If you created an app only for this challenge, delete it too.
2. **Delete the Agent Runtime deployment** (also deletes its sessions):

   ```bash
   curl -X DELETE -H "Authorization: Bearer $(gcloud auth print-access-token)" \
     "https://us-central1-aiplatform.googleapis.com/v1/${ENGINE}?force=true"
   ```

3. **Delete the RAG corpus**:

   ```bash
   uv run python scripts/setup_rag_corpus.py --delete
   ```

4. Optional: remove the IAM binding from step 6, and the Cloud Build bucket and Artifact Registry images `adk deploy` created (`gcloud storage buckets list`, `gcloud artifacts repositories list`).

## Notes

- **Quota.** Every agent uses the lab's 429 retry rule (11 attempts, 0.01 s doubling to at most 1 s). A turn makes many Gemini calls, so a turn can still fail with `429 RESOURCE_EXHAUSTED`. Vertex AI serves Gemini from a *dynamic shared quota*: a 429 can mean the shared capacity is busy, not that your project did anything wrong, and it can last several minutes. A one-line test call shows whether it is project-wide (it affects `adk web`, evals and the deployed agent alike). Wait and retry. During `adk eval`, ADK applies its own longer retry policy, but a judge whose samples all hit 429 leaves its score empty: `evals/summarize.py` shows `n/a` / `NOT EVALUATED`, and ADK still counts the case as passed, so rerun that case (`adk eval dept_of_snow evals/storm_response.evalset.json:CASE_ID ...`).
- **ADK details found while building this** (ADK 2.16):
  - `VertexAiRagRetrieval(rag_corpora=[...])` sends a field Vertex AI now ignores without an error, so Gemini answers with no retrieval at all. Use `rag_resources=[{"rag_corpus": ...}]`. `tests/test_policy_rag.py` guards this.
  - An `McpToolset` filter function receives the *previous* agent's name after an agent-to-agent transfer, so it showed the wrong tools. `ToolSubset` (a fixed list per agent) avoids it.
  - `StdioConnectionParams(timeout=...)` limits every MCP request, tool calls included. The search server gets 90 s.
- **The ADS backend resets** whenever its process starts: each `adk web` / `adk run` session of the app, each eval case, each Agent Runtime instance start.
- **Python 3.13** locally (`.python-version`) and in the deployed container.
