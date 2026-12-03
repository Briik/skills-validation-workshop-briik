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
| 01 | [Multi-agent workflow](projects/01-multi-agent-workflow/) | ADK graph workflow: routing, research → validate → refine, shared session state, human-in-the-loop |
