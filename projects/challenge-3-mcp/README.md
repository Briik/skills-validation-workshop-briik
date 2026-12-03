# Challenge 3 · MCP: Birthday & Tarot Guide

A multi-agent ADK system whose tools come from **two MCP servers**:

- a **custom MCP server** written in this project, [`birthday_mcp/server.py`](birthday_mcp/server.py), which exposes three standard-library Python functions as tools;
- the existing, hosted **Tarot Birth Card Calculator** MCP server at `https://tarotbirthcardcalculator.com/mcp`.

A root agent reads each question and routes it to one sub-agent or both, in order.

## What it demonstrates

| Requirement | Where it lives |
|---|---|
| Custom MCP server built from Python functions | [`birthday_mcp/server.py`](birthday_mcp/server.py): `generate_birthday`, `calculate_birthday` and `validate_birthday`, registered with `@mcp.tool()` |
| Sub-agent that uses the custom server | `birthday_agent` in [`birthday_tarot/agent.py`](birthday_tarot/agent.py). Its `McpToolset` starts the server as a child process (stdio) |
| Sub-agent that uses an existing MCP server | `tarot_agent`. Its `McpToolset` connects to the hosted server over streamable HTTP |
| Root agent routes questions | `root_agent` (`birthday_tarot`) calls both sub-agents through `AgentTool`, following the routing rules in its instruction |

> **Note on the challenge brief:** the brief asks for an MCP server *provided by Google*. This project uses the third-party Tarot Birth Card Calculator server instead, by choice. Its publisher isn't named on its site. Connecting to a Google-managed remote MCP server works the same way: an `McpToolset` with `StreamableHTTPConnectionParams` and that server's URL and auth headers.

```mermaid
flowchart LR
    U[User question] --> R[birthday_tarot<br/>root agent]
    R -- "dates" --> B[birthday_agent]
    R -- "tarot" --> T[tarot_agent]
    B -- "MCP over stdio" --> BS[birthday_mcp/server.py<br/>child process]
    T -- "MCP over HTTPS" --> TS[(tarotbirthcardcalculator.com/mcp)]
```

## How MCP fits in

An MCP server publishes a list of tools, each with a name, a description and a JSON input schema. Any MCP client can call them. Here the client is ADK's `McpToolset`:

1. When an agent first needs its tools, `McpToolset` connects to the server and asks for the list (`tools/list`).
2. ADK hands those tools to Gemini like any Python function tool.
3. When Gemini calls one, ADK sends a `tools/call` request to the server and returns the result to the model.

The two servers show the two common transports:

| | Custom birthday server | Tarot server |
|---|---|---|
| Transport | **stdio**: ADK launches `python birthday_mcp/server.py` and talks over stdin/stdout | **streamable HTTP**: ADK sends HTTPS requests to a URL |
| Who runs it | ADK starts it on first use and stops it on exit | Its publisher hosts it |
| Connection class | `StdioConnectionParams` + `StdioServerParameters` | `StreamableHTTPConnectionParams` |

**Why `AgentTool`?** The root calls each sub-agent as a tool and gets its answer back, so it can chain them in one turn. For "a random birthday and its birth cards", it asks `birthday_agent` for a date, then passes that date to `tarot_agent`. With `sub_agents`, control would transfer to one sub-agent and stay there.

### The custom server's tools

The date work uses only the standard library (`datetime`, `random`). The `mcp` package builds each tool's schema from the function's type hints and docstring.

| Tool | Input | Returns |
|---|---|---|
| `generate_birthday` | `seed` (optional; the same seed gives the same date) | A random date from 0001-01-01 to today, plus its weekday, day of the year, leap year and years ago |
| `calculate_birthday` | `birthday` (YYYY-MM-DD), `days` (negative goes back) | The resulting date and its weekday, or an error if it falls outside years 1–9999 |
| `validate_birthday` | `birthday` (any ISO 8601 date Python reads) | `valid`, a reason (Python's own message when invalid) and the date as YYYY-MM-DD |

Range and calendar: Python's `datetime` covers years 1 to 9999, so random birthdays start at 0001-01-01 rather than 10,000 years ago. Dates use the *proleptic Gregorian* calendar, meaning today's leap-year rules extended back in time. Future dates count as valid.

The `mcp` package here is version 2.x, where `FastMCP` was renamed `MCPServer` (`from mcp.server.mcpserver import MCPServer`). Older examples that import `mcp.server.fastmcp` need `mcp<2`.

### The Tarot server's tools

| Tool | Input | Returns |
|---|---|---|
| `get_tarot_birth_cards` | `birth_date` (YYYY-MM-DD) | The personality and soul cards, a one-line reading, the calculation steps and a link |
| `get_tarot_year_card` | `birth_date`, `year` (1000–9999) | The card for that year, its meaning, the steps and a link |

## GCP services used

- **Vertex AI Gemini API** (`aiplatform.googleapis.com`): billable per token. Nothing else is created in GCP.
- The Tarot server is a free public service outside GCP. The agent sends it only the birth date in each question.

## Setup

```bash
gcloud auth application-default login
gcloud services enable aiplatform.googleapis.com
cd projects/challenge-3-mcp
cp .env.example .env      # then set GOOGLE_CLOUD_PROJECT
uv sync
uv run pytest -q          # 8 unit tests for the birthday tools
```

## Run

```bash
uv run adk web .
```

Open http://127.0.0.1:8000 and pick `birthday_tarot`. You don't need to start the birthday server yourself: ADK launches it the first time `birthday_agent` runs. In the Events tab, watch which sub-agent the root calls.

Questions to try:

| Question | Expected route |
|---|---|
| Is February 29, 2023 a real date? | `birthday_agent` |
| What are my tarot birth cards? I was born on 1990-01-02. | `birthday_agent` (validate) → `tarot_agent` |
| Give me a random birthday and its tarot birth cards. | `birthday_agent` → `tarot_agent` |
| What date is 10,000 days after July 14, 1985, and what is that date's tarot year card for 2027? | `birthday_agent` → `tarot_agent` |
| What's the weather in Paris? | none: the root says what it can help with |

### Expected output

The wording varies between runs, and random dates differ. Dates and cards come straight from the tools:

```
Q: Is February 29, 2023 a real date?
  -> birthday_agent
No, February 29, 2023 is not a real calendar date. 2023 is not a leap year, so
February only has 28 days ...
Tools: birthday

Q: What are my tarot birth cards? I was born on 1990-01-02.
  -> birthday_agent, then tarot_agent
Personality Card: XIII. Death - Endings and new starts
Soul Card: IV. The Emperor - Order and leadership
1 + 2 + 19 + 90 = 112, 11 + 2 = 13, 1 + 3 = 4 ...
https://tarotbirthcardcalculator.com/death-and-the-emperor
Tools: birthday + tarot

Q: What date is 10,000 days after July 14, 1985, and what is that date's tarot year card for 2027?
  -> birthday_agent, then tarot_agent
The date 10,000 days after July 14, 1985 is 2012-11-29.
Year card for 2027: XV. The Devil - Desire and ambition (11 + 29 + 20 + 27 = 87, 8 + 7 = 15) ...
Tools: birthday + tarot
```

To poke at the birthday server without ADK, use the MCP Inspector: `npx @modelcontextprotocol/inspector uv run python birthday_mcp/server.py`.

## Cleanup

Nothing to delete. This project creates no cloud resources. Stop `adk web` with Ctrl+C, which also stops the birthday server it launched.
