# Google GenAI Dev Lab

Hands-on, 2-day lab exploring Generative AI on Google Cloud Platform. Each folder under `projects/` is a standalone demo of one GCP capability.

## Prerequisites

- A GCP project with billing enabled and the Vertex AI API (`aiplatform.googleapis.com`) turned on
- [gcloud CLI](https://cloud.google.com/sdk/docs/install), authenticated:
  ```bash
  gcloud auth login
  gcloud auth application-default login
  gcloud config set project YOUR_PROJECT_ID
  ```
- Python 3.11+ and [uv](https://docs.astral.sh/uv/)

## Shared configuration

Copy `.env.example` to `.env` in each project and fill in your values.

## Projects

| # | Project | Capability |
|---|---------|------------|
| 1 | [Workflows](projects/challenge-1-workflows/) | ADK graph workflow: routing, research → validate → refine, shared session state, human-in-the-loop |
| 2 | [RAG](projects/challenge-2-rag/) | Root agent routing between a Vertex AI Search data store (RAG) and Google Search sub-agents |
| 3 | [MCP](projects/challenge-3-mcp/) | Root agent routing between a custom Python MCP server (stdio) and a hosted Tarot MCP server (streamable HTTP) |
| 4 | [Evaluation](projects/challenge-4-evaluation/) | ADK Agent Evaluation: eval set, judge criteria (accuracy, grounding, rubrics, safety), baseline vs revised prompt |
| 5 | [Deployment](projects/challenge-5-deployment/) | ADK agent with Google Search deployed to Agent Runtime with agents-cli, registered with a Gemini Enterprise app |
| 6 | [Dept of Snow](projects/challenge-6-dept-of-snow/) | ADK multi-agent storm response: coordinator + 3 specialists, 3 stdio MCP servers (OSRM, stub backend, search), RAG Engine policies, Google Search, ADK evals, Agent Runtime + Gemini Enterprise |
