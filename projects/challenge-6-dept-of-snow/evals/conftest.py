"""Eval setup: put the ADS backend in eval mode before the agent package is imported.

The agent passes its environment to the MCP servers when the package is imported, so
ADK_EVAL_MODE must be set first. In eval mode the backend uses deterministic IDs and a
fixed clock, so runs are repeatable.
"""

import os

os.environ["ADK_EVAL_MODE"] = "true"
