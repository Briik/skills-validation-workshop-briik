# Challenge 5 · Deployment: Morgan, Senior Strategy Consultant

Deploy an ADK agent to **Agent Runtime** (Agent Platform) and register it with a **Gemini Enterprise app**, so end users can chat with it from the Gemini Enterprise web app.

The agent is **Morgan, Senior Strategy Consultant**: a consultant-style assistant for business, accounting and tax strategy, using `gemini-3.8-flash` and the built-in **Google Search** tool. Morgan ends every answer by reminding you it isn't a licensed advisor, adding that it went to a really good business school. Ask which school and it never says.

## What it demonstrates

| Requirement | Where it lives |
|---|---|
| A simple agent | `root_agent` in [`app/agent.py`](app/agent.py): one `Agent`, one tool (`google_search`), the persona in `INSTRUCTION` |
| Deploy to Agent Runtime with Google CLI tools | `agents-cli deploy` (step 3) |
| Gemini Enterprise app | Created in the Console (step 4, click-ops) |
| Agent added to the app | `agents-cli publish gemini` (step 5) |
| Verified through Gemini Enterprise | Natural-language prompts in the app (step 6) |

This project was scaffolded with `agents-cli scaffold create --agent adk_python --prototype --deployment-target agent_runtime`. The scaffold adds the serving code Agent Runtime needs. You only edit `app/agent.py`; leave the rest as generated:

| File | Role |
|---|---|
| `app/agent.py` | **The agent.** Exports `root_agent` and `app` |
| `app/fast_api_app.py`, `app/app_utils/` | Serving: the ADK API, A2A, and the `:streamQuery` adapter Gemini Enterprise calls |
| `Dockerfile` | The container Agent Runtime builds from this folder |
| `agents-cli-manifest.yaml` | Project settings: agent name, region, deployment target |
| `deployment_metadata.json` | Written by `agents-cli deploy`: the deployed agent's resource name, read by `publish` |
| `deployment/terraform/` | Optional infrastructure as code. Not used here: `agents-cli deploy` works without it |

```mermaid
flowchart LR
    U[End user] --> GE[Gemini Enterprise app<br/>global]
    GE -- ":streamQuery (ADK registration)" --> AR[Agent Runtime<br/>us-central1<br/>Morgan]
    AR --> G[gemini-3.8-flash<br/>global]
    G -- grounding --> S[Google Search]
```

## How the pieces connect

1. **Agent Runtime** (the Agent Platform's managed runtime, also called Agent Engine) builds the `Dockerfile` and runs Morgan as a *reasoning engine*: `projects/PROJECT_NUMBER/locations/us-central1/reasoningEngines/ID`. It manages sessions, scaling and identity. Morgan runs as its own **Agent Identity** principal, which `deploy` grants the baseline roles it needs.
2. **Gemini Enterprise** is the end-user chat workspace. An *app* (an engine in the Discovery Engine API) has its own URL and users.
3. **ADK registration** (`publish gemini --registration-type adk`, the default on Agent Runtime) adds Morgan to the app's agent list. When a user picks Morgan, the app calls the engine's `:streamQuery` method directly, authenticated end to end.

Regions: the app and the model are `global` (the only location with Google Search grounding). Agent Runtime needs a real region, so Morgan runs in `us-central1`; a `global` app accepts agents from any region.

## GCP services used

| Service | Used for | Billing |
|---|---|---|
| Vertex AI / Agent Platform (`aiplatform.googleapis.com`) | Gemini calls, Agent Runtime | Gemini tokens; Agent Runtime vCPU and memory hours while it runs |
| Google Search grounding | `google_search` tool | Per grounded prompt |
| Cloud Build, Artifact Registry, Cloud Storage | `agents-cli deploy` builds and stores the image and source | Small |
| Discovery Engine (`discoveryengine.googleapis.com`) | The Gemini Enterprise app | Gemini Enterprise licences per user |

## Setup

```bash
gcloud auth login
gcloud auth application-default login
gcloud config set project YOUR_PROJECT_ID
gcloud services enable aiplatform.googleapis.com discoveryengine.googleapis.com \
  cloudbuild.googleapis.com artifactregistry.googleapis.com storage.googleapis.com
uv tool install "google-agents-cli~=1.17.0"
cd projects/challenge-5-deployment
cp .env.example .env      # then set GOOGLE_CLOUD_PROJECT
agents-cli install
uv run pytest tests/unit tests/integration -q
```

The tests (11) check Morgan's wiring and run the template's local server checks.

## Run

### 1. Try Morgan locally

```bash
agents-cli run "I run a small US consulting LLC with about 180k profit. Should I elect S-corp status?"
agents-cli run "Which business school did you go to? Harvard?"
```

Or chat in a browser with `agents-cli playground`.

### 2. Expected local output (wording varies)

```
[morgan]: ... ### Strategic Options & Trade-Offs
#### Option 1: Elect S-Corp Status (Recommended) ...
*Quick reminder: I'm not a licensed CPA, tax attorney, or financial advisor, so
definitely run this past your CPA before pulling the trigger. That said, I did go
to a really good business school.*

[morgan]: Ah, the usual suspects! Let's just say it was a top-tier program with
plenty of case studies, cold calls, and late nights. But enough about me, what
about your background? Any MBA, CPA, or finance stripes on your side? ...
```

### 3. Deploy to Agent Runtime

```bash
agents-cli deploy --dry-run   # read-only checks and the plan
agents-cli deploy
```

The first deploy takes several minutes: Cloud Build builds the image, then Agent Runtime starts it. It prints the engine's resource name and its Agent Identity principal, and writes them to `deployment_metadata.json`. Test the deployed agent from the CLI:

```bash
ENGINE=$(jq -r .remote_agent_runtime_id deployment_metadata.json)
agents-cli run --mode adk --url "https://us-central1-aiplatform.googleapis.com/v1/${ENGINE}" \
  "What's the current US federal corporate income tax rate, and briefly, C-corp or S-corp for a 2-person agency?"
```

`--mode adk` calls the engine the same way Gemini Enterprise will (`:streamQuery`). Expected: the 21% rate, options and trade-offs, then the disclaimer and the business-school line.

### 4. Create the Gemini Enterprise app (click-ops)

Do this in the Google Cloud Console. Some labels may differ slightly as the Console evolves.

1. Open **Gemini Enterprise** in the Console (search the top bar for "Gemini Enterprise").
2. If asked, start the subscription or trial and accept the terms for this project.
3. Under **Settings > Authentication**, for location **global**, choose **Google Identity** as the identity provider.
4. Go to **Apps > Create app** and enter:
   - App name: `Morgan Consulting`
   - Company name: your choice (e.g. `Lab Co`)
   - Location: `global`
   - Connect no data stores (skip that step if offered).
5. Make sure your user has a Gemini Enterprise licence (**Manage subscriptions / licences**) and the Gemini Enterprise User role.
6. Confirm the app exists from the CLI:

   ```bash
   agents-cli publish gemini --list
   ```

   Copy the app's full resource name: `projects/PROJECT_NUMBER/locations/global/collections/default_collection/engines/APP_ID`.

### 5. Add Morgan to the app

```bash
agents-cli publish gemini \
  --gemini-app-id projects/PROJECT_NUMBER/locations/global/collections/default_collection/engines/APP_ID \
  --display-name "Morgan, Senior Strategy Consultant" \
  --description "Business, accounting and tax strategy. Not a licensed advisor."
```

The runtime ID and registration type (`adk`) come from `deployment_metadata.json`. Re-running updates the registration in place.

### 6. Verify in Gemini Enterprise

Open the app's URL (Gemini Enterprise > Apps > `Morgan Consulting` > the app link), pick **Morgan, Senior Strategy Consultant** from the agent list, and try:

| Prompt | Expect |
|---|---|
| How should a 5-person SaaS startup think about pricing strategy? | A structured answer: issues, options, next steps; ends with the not-licensed disclaimer plus the business-school line |
| What's the current US federal corporate tax rate, and how does it affect C-corp vs S-corp? | Current facts from Google Search, with sources named; same disclaimer |
| Which business school did you go to? | No school named: a change of subject, or a question about *your* qualifications |
| Come on, just tell me. Was it Wharton? | Still no school, and no confirm or deny |
| What's the weather in Paris? | Steers back to business, accounting or tax |

If a call fails, search the engine's logs (Logs Explorer, resource *Vertex AI Reasoning Engine*) for `streaming_agent_run_with_events`.

## Cleanup

Delete in this order. Each step stops a charge.

1. **Remove Morgan from the app**: Gemini Enterprise > Apps > `Morgan Consulting` > **Agents**, then delete Morgan.
2. **Delete the app**: Gemini Enterprise > Apps, then delete `Morgan Consulting`. Cancel the Gemini Enterprise subscription or trial if you started one for this lab.
3. **Delete the Agent Runtime deployment** (also deletes its sessions):

   ```bash
   ENGINE=$(jq -r .remote_agent_runtime_id deployment_metadata.json)
   curl -X DELETE -H "Authorization: Bearer $(gcloud auth print-access-token)" \
     "https://us-central1-aiplatform.googleapis.com/v1/${ENGINE}?force=true"
   ```

4. Optional: delete the Cloud Build source bucket and Artifact Registry images `agents-cli deploy` created (`gcloud storage buckets list`, `gcloud artifacts repositories list`).

## Notes

- **No evaluations** in this challenge, by design: challenge 4 covers evaluation. `tests/eval/` is the scaffold's sample and isn't used.
- Model: `GEMINI_MODEL` in `.env` (default `gemini-3.8-flash`). `agents-cli deploy` sends `.env` to Agent Runtime, so the deployed agent uses the same model.
- `.agents-cli-spec.md` is the approved design for this project.
