"""Settings shared by every agent: the Gemini model, the retry rule and the RAG corpus."""

import os
from pathlib import Path

from dotenv import load_dotenv
from google.adk.models import Gemini
from google.genai import types

PACKAGE_DIR = Path(__file__).resolve().parent
# adk web / adk run load .env themselves; this covers pytest and plain Python imports.
# On Agent Runtime there is no .env: the deployment sets the variables.
load_dotenv(PACKAGE_DIR.parent / ".env")

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
RAG_CORPUS = os.getenv("RAG_CORPUS", "")

# The lab's retry rule for 429 (quota) errors: up to 11 attempts, backing off 0.01 s,
# 0.02 s, 0.04 s ... capped at 1 s.
RETRY = types.HttpRetryOptions(
    attempts=11, initial_delay=0.01, exp_base=2, max_delay=1.0, jitter=0, http_status_codes=[429]
)

# Low temperature: storm operations want the same decision for the same readings.
GENERATION = types.GenerateContentConfig(temperature=0.2)


def gemini() -> Gemini:
    """A Gemini model with the retry rule. One per agent."""
    return Gemini(model=MODEL, retry_options=RETRY)
