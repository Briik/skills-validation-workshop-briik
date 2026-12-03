"""Birthday Tools: a custom MCP server that exposes three plain Python functions as tools.

    generate_birthday   a random birthday between 0001-01-01 and today
    calculate_birthday  the date N days after (or before) a birthday
    validate_birthday   is this a real calendar date?

Only the standard library does the date work (datetime, random). The `mcp` package
turns each decorated function into an MCP tool: the function name becomes the tool
name, the docstring its description, and the type hints its input schema.

Run it on its own to see it start (it waits for an MCP client on stdin/stdout):

    uv run python birthday_mcp/server.py

You don't need to: the ADK agent launches it as a child process (stdio transport).
"""

import random
from datetime import date, timedelta

from mcp.server.mcpserver import MCPServer

mcp = MCPServer(
    name="birthday-tools",
    instructions="Generate, shift and validate birthdays. Dates are YYYY-MM-DD.",
)

# Python's datetime covers years 1 to 9999, so "the past 10,000 years" starts at 0001-01-01.
# Dates use the proleptic Gregorian calendar: today's leap-year rules, extended back in time.
EARLIEST = date.min  # 0001-01-01


def describe(d: date) -> dict:
    """The facts every tool returns about a date."""
    return {
        "date": d.isoformat(),  # always YYYY-MM-DD, zero-padded (0476-09-04)
        "weekday": d.strftime("%A"),
        "day_of_year": d.timetuple().tm_yday,
        "is_leap_year": d.year % 4 == 0 and (d.year % 100 != 0 or d.year % 400 == 0),
    }


@mcp.tool()
def generate_birthday(seed: int | None = None) -> dict:
    """Generate a random birthday between 0001-01-01 and today.

    Args:
        seed: Optional number that makes the result repeatable (same seed, same date).
    """
    rng = random.Random(seed)
    today = date.today()
    # Every date has an ordinal (0001-01-01 is 1), so pick a random day number in range.
    d = date.fromordinal(rng.randint(EARLIEST.toordinal(), today.toordinal()))
    return {**describe(d), "years_ago": today.year - d.year}


@mcp.tool()
def calculate_birthday(birthday: str, days: int) -> dict:
    """Find the date a number of days after (positive) or before (negative) a birthday.

    Args:
        birthday: The starting date as YYYY-MM-DD, like 1990-01-02.
        days: Days to add; use a negative number to go back in time.
    """
    check = validate_birthday(birthday)
    if not check["valid"]:
        return {"error": check["reason"], "birthday": birthday}
    start = date.fromisoformat(check["date"])
    try:
        result = start + timedelta(days=days)
    except OverflowError:
        return {
            "error": "The result falls outside 0001-01-01 to 9999-12-31, the range Python dates support.",
            "birthday": check["date"],
            "days": days,
        }
    return {"birthday": check["date"], "days": days, **describe(result)}


@mcp.tool()
def validate_birthday(birthday: str) -> dict:
    """Check that a birthday is a real calendar date, and return it as YYYY-MM-DD.

    Accepts the ISO 8601 date forms Python reads (2024-02-29, 20240229, 2024-W09-4).
    Rejects dates that don't exist, such as 2023-02-29 or 2024-04-31.

    Args:
        birthday: The date to check, ideally YYYY-MM-DD.
    """
    try:
        d = date.fromisoformat(birthday.strip())
    except ValueError as e:
        # datetime's own message says what is wrong, e.g. "day is out of range for month".
        return {"valid": False, "birthday": birthday, "reason": f"Not a valid date: {e}."}
    return {"valid": True, "reason": "A real calendar date.", **describe(d)}


if __name__ == "__main__":
    mcp.run()  # stdio transport by default
