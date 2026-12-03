# Google GenAI Dev Lab

Workspace for a 2-day hands-on lab on Generative AI with Google Cloud Platform (GCP). It holds multiple **independent demo projects**, each showcasing one GCP GenAI capability (Gemini via Vertex AI, ADK agents, RAG, Agent Engine, Cloud Run deployment, etc.).

Audience: lab participants learning GCP. Optimise every project for **teachability** — a participant should be able to read it top to bottom, run it in minutes, and see the capability clearly.

## Layout

- `projects/NN-short-name/` — one self-contained demo per folder, numbered in lab order (`01-gemini-basics`, `02-rag-search`, …).
- Root holds only shared docs and config. Cross-project code stays duplicated rather than shared, so each project runs on its own.

## Each project contains

- `README.md` — what GCP capability it demonstrates, the GCP APIs/services it needs, setup, run command, expected output, and cleanup.
- `pyproject.toml` managed by `uv` (run with `uv run …`), its own `.venv`.
- `.env.example` listing every env var the project reads; real values live in an uncommitted `.env`.

## Conventions

- **Python + `uv`** by default. Use another stack only when the capability calls for it, and say why in that project's README.
- **Google Gen AI SDK** (`google-genai`) for Gemini calls, targeting Vertex AI: `GOOGLE_GENAI_USE_VERTEXAI=true`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`. Auth via Application Default Credentials (`gcloud auth application-default login`); keep API keys and service-account JSON out of the repo.
- **ADK** (Agent Development Kit) for agent projects — follow the `google-agents-cli-*` skills for scaffolding, code, eval, and deploy.
- **Model IDs**: confirm the current Gemini model name against Vertex AI docs before writing it, and read it from an env var (`GEMINI_MODEL`) with a sensible default.
- **Demo-grade code**: clear, linear, well-commented; favour readability over abstraction. Every created cloud resource has a matching cleanup step in the README.
- **Cost awareness**: prefer the smallest resource/region that demonstrates the point; note anything billable in the README.

## Adding a new project

1. Create `projects/NN-short-name/` with the next number.
2. `uv init` inside it and add dependencies with `uv add`.
3. Write the README sections listed above and a `.env.example`.
4. Run it end to end against GCP; it's done when the README's run command produces the documented output from a fresh clone.
5. Add a row to the project index in the root `README.md`.
