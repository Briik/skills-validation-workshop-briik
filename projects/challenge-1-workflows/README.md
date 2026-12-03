# Challenge 1 · Workflows: Cloud Architecture Advisor

A multi-agent system built with **Google ADK 2.x graph workflows** on **Gemini in Vertex AI**. You describe what you want to run on Google Cloud. A team of specialised agents then researches it with Google Search, validates the findings, writes a recommendation, and asks you whether it's adequate.

## What it demonstrates

| Requirement | Where it lives in [`cloud_architect/agent.py`](cloud_architect/agent.py) |
|---|---|
| Multi-agent system of specialised sub-agents | `intake_agent`, `researcher`, `validator`, `refiner`, `quick_answer_agent`, `off_topic_agent` |
| Root agent routes requests to the right sub-agent | `root_agent = Workflow(...)`: `intake_agent` classifies, then `route_request` emits `Event(route=...)` |
| Handoffs between agents in a workflow | The `edges` list: research → validate → refine |
| Data passed via shared session state | Each agent's `output_key` writes to state, and later agents read it with `{request}`, `{research}`, `{validation}`, `{draft?}` |
| **Bonus:** human input | `ask_user` yields `RequestInput`. `review_feedback` finishes on "yes", otherwise stores your feedback in state and loops back to `refiner` |

```mermaid
flowchart LR
    START --> intake[intake_agent<br/>classify request]
    intake --> route{route_request}
    route -- ARCHITECTURE --> research[researcher<br/>Google Search]
    route -- QUICK --> quick[quick_answer_agent]
    route -- OFF_TOPIC --> off[off_topic_agent]
    research --> validate[validator<br/>critique] --> refine[refiner<br/>write answer]
    refine --> ask[/ask_user<br/>RequestInput/] --> review{review_feedback}
    review -- REVISE --> refine
    review -- DONE --> finish
```

**Rate-limit retries:** every agent shares one `Gemini` model object configured with `RETRY_ON_RATE_LIMIT`, a `google.genai` `HttpRetryOptions`. When Vertex AI returns `429 RESOURCE_EXHAUSTED`, the call is retried up to 10 times. The wait starts at 10 ms, doubles each time and is capped at 1 s: 10, 20, 40, 80, 160, 320 and 640 ms, then 1 s for each remaining retry. Only 429 errors are retried.

**Session state keys:** `request` (classification), `research`, `validation`, `draft`, `user_feedback`, `revision_count`.

## GCP services used

- **Vertex AI Gemini API** (`aiplatform.googleapis.com`): the model behind every agent. Billable per token.
- **Grounding with Google Search**, through ADK's `google_search` tool: used by `researcher` and `quick_answer_agent`. Billable per grounded request.

## Setup

```bash
gcloud services enable aiplatform.googleapis.com
gcloud auth application-default login
cd projects/challenge-1-workflows
cp .env.example .env   # then set GOOGLE_CLOUD_PROJECT
uv sync
```

`GOOGLE_CLOUD_LOCATION=global` is the default because the newest Gemini models are served there. To switch models, change `GEMINI_MODEL`.

## Run

**Web UI** (shows each agent's events, the state and the graph):

```bash
uv run adk web .
```

Open http://127.0.0.1:8000 and pick `cloud_architect`.

**Terminal:**

```bash
uv run python demo.py "I run a Django app with Postgres for 5,000 daily users in Europe. How should I host it on Google Cloud cheaply but reliably?"
```

### Expected output

```
--- intake_agent ---
{"category":"ARCHITECTURE","summary":"The user is seeking an architectural recommendation ..."}
--- researcher ---
## Candidate Google Cloud Services ... (notes with cloud.google.com source links)
--- validator ---
{"meets_requirements": true, "issues": [...], "recommendations": [...]}
--- refiner ---
## Summary ... ## Proposed architecture ... ## Sources
--- cloud_architect asks ---
Is this recommendation adequate? Reply 'yes' to finish, or describe what should change.
Your reply> Make it cheaper, a single region is fine.
--- refiner ---
## Summary ... (revised draft)
Your reply> yes
--- cloud_architect ---
Done. Final recommendation delivered after 1 revision(s).
=== Session state keys ===
request / revision_count / user_feedback / research / validation / draft
```

Try the other routes too: `"What is the max request timeout for Cloud Run?"` (QUICK) and `"What's the weather in Paris?"` (OFF_TOPIC).

## Deploy to Cloud Run

[`deploy.sh`](deploy.sh) uses only Google CLIs. It does four things:

1. `gcloud` enables the Cloud Run, Cloud Build, Artifact Registry and Vertex AI APIs.
2. It creates a dedicated runtime service account, `cloud-architect-sa`, with only `roles/aiplatform.user`.
3. `adk deploy cloud_run --with_ui` builds the container and runs `gcloud run deploy`.
4. It prints the service URL.

```bash
./deploy.sh
```

Open the printed URL and pick `cloud_architect`. The ADK Web UI is served at `/dev-ui/`. Deploying takes about 5 minutes. Override the defaults with environment variables: `REGION` (default `us-central1`), `SERVICE_NAME` (default `cloud-architect`), `SA_NAME`.

Deployment choices worth discussing in class:

- **The model location is separate from the Cloud Run region.** The service runs in `us-central1` but calls Gemini on `global`, which is set with `--env GOOGLE_CLOUD_LOCATION=global`.
- **`--max-instances=1`.** Sessions live in memory, so every request must reach the same instance, or the human-review step loses its session. For production, use `--session_service_uri` with a database or Agent Engine sessions.
- **`--allow-unauthenticated`.** The URL is public, so anyone who has it can spend your Gemini and Search quota. Run `./teardown.sh` when you're done.

Billable: Cloud Run (scales to zero), Cloud Build minutes, Artifact Registry storage, and Gemini and Search usage.

## Things to try

- Add a fourth category (for example `COST_REVIEW`) with its own specialist agent and a route.
- Make the validator loop back to `researcher` when `meets_requirements` is false, using a routed back-edge as in `review_feedback`.
- Change `MAX_REVISIONS` and watch `revision_count` in the web UI's State tab.

## Cleanup

Running locally provisions nothing, and sessions disappear when the process stops.

If you ran `deploy.sh`, remove the Cloud Run service, the service account and this service's container images:

```bash
./teardown.sh
```
