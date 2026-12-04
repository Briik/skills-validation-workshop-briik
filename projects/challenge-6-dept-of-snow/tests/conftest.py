"""Shared test setup.

The MCP servers run as standalone scripts (the agent launches them by file path), so the
tests import them the same way: from their folder, not through the dept_of_snow package.
"""

import sys

from dotenv import load_dotenv

from project_paths import PROJECT_DIR, SERVERS_DIR

sys.path.insert(0, str(SERVERS_DIR))
load_dotenv(PROJECT_DIR / ".env")
