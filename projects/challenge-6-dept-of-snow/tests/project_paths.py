"""Paths the tests share. (A uniquely named module: evals/ has its own conftest.py.)"""

from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
SERVERS_DIR = PROJECT_DIR / "dept_of_snow" / "mcp_servers"
