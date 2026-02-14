# Kela MCP Server - Architecture Documentation

This document explains how the Kela MCP server works, focusing on the two main files: `server.py` and `db.py`.

---

## Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                     Claude Desktop / AI Client                  │
└─────────────────────────────────┬───────────────────────────────┘
                                  │
                          MCP Protocol (JSON-RPC over stdio)
                                  │
                                  ▼
┌─────────────────────────────────────────────────────────────────┐
│                         server.py                               │
│  • Defines available tools (search, details, eligibility, etc.) │
│  • Handles incoming requests from AI client                     │
│  • Formats responses for human readability                      │
└─────────────────────────────────┬───────────────────────────────┘
                                  │
                            calls methods
                                  │
                                  ▼
┌─────────────────────────────────────────────────────────────────┐
│                           db.py                                 │
│  • Loads benefit data from JSON files                           │
│  • Implements search logic                                      │
│  • Implements eligibility checking rules                        │
└─────────────────────────────────┬───────────────────────────────┘
                                  │
                              reads from
                                  │
                                  ▼
┌─────────────────────────────────────────────────────────────────┐
│                    data/benefits/*.json                         │
│  • asumistuki.json, opintotuki.json, etc.                       │
│  • Structured data about each benefit                           │
└─────────────────────────────────────────────────────────────────┘
```

---

## server.py - The MCP Server

### What is MCP?

MCP (Model Context Protocol) is a standard that lets AI assistants use external tools. Instead of the AI guessing information, it can call your server to get real data.

The communication happens via **JSON-RPC over stdio**:
- The AI sends JSON requests to your server's stdin
- Your server sends JSON responses to stdout
- This is why we print debug messages to stderr (stdout is reserved for protocol)

### Key Components

#### 1. Server Initialization

```python
from mcp.server import Server
from mcp.server.stdio import stdio_server

server = Server("kela-mcp")
```

This creates an MCP server instance named "kela-mcp". The name appears in client UIs.

#### 2. Tool Definitions (`@server.list_tools()`)

```python
@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="search_benefits",
            description="Search for Kela benefits...",
            inputSchema={...}
        ),
        # ... more tools
    ]
```

This function tells the AI client what tools are available. Each tool has:
- **name**: Identifier the AI uses to call it
- **description**: Helps the AI understand WHEN to use this tool
- **inputSchema**: JSON Schema defining what parameters the tool accepts

The AI reads these descriptions to decide which tool to call based on the user's question.

**Available Tools:**

| Tool | Purpose |
|------|---------|
| `search_benefits` | Find benefits matching a query |
| `get_benefit_details` | Get full info about one benefit |
| `check_eligibility` | Estimate if user qualifies |
| `get_application_steps` | How-to-apply instructions |
| `list_all_benefits` | List all available benefits |

#### 3. Tool Handler (`@server.call_tool()`)

```python
@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    if name == "search_benefits":
        results = await db.search_benefits(
            query=arguments["query"],
            limit=arguments.get("limit", 5),
        )
        return [TextContent(type="text", text=format_search_results(results))]
    # ... handle other tools
```

When the AI calls a tool, this function:
1. Receives the tool name and arguments
2. Calls the appropriate `db.py` method
3. Formats the result as human-readable text
4. Returns it wrapped in `TextContent`

#### 4. Resources (`@server.list_resources()`)

```python
@server.list_resources()
async def list_resources() -> list[Resource]:
    return [
        Resource(
            uri="kela://benefits",
            name="All Benefits",
            description="List of all Kela benefits",
            mimeType="application/json",
        ),
    ]
```

Resources are like "files" the AI can read. Unlike tools (which do something), resources just provide data. The AI can browse `kela://benefits` to see what's available.

#### 5. Formatting Functions

```python
def format_benefit_details(benefit: dict) -> str:
    lines = [
        f"# {benefit['name_fi']}",
        f"**{benefit['name_en']}**\n",
        # ... build markdown output
    ]
    return "\n".join(lines)
```

These functions convert raw data (Python dicts) into formatted Markdown that's easy for users to read. They add:
- Headers and structure
- Bullet points
- Disclaimers ( important for legal reasons)
- Source links

#### 6. Server Entry Point

```python
async def run_server():
    global db

    # Initialize database
    data_dir = get_data_dir()
    db = BenefitDatabase(data_dir)
    await db.initialize()

    # Run with stdio transport
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, ...)

def main():
    asyncio.run(run_server())
```

This starts the server:
1. Finds the data directory
2. Creates and initializes the database (loads JSON files)
3. Opens stdio streams for communication
4. Runs forever, handling requests

---

## db.py - The Data Layer

### Purpose

`db.py` is the "brain" that handles:
- Loading benefit data from JSON files
- Searching through benefits
- Checking eligibility rules

It keeps `server.py` clean by separating data logic from protocol handling.

### Key Components

#### 1. The BenefitDatabase Class

```python
class BenefitDatabase:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.benefits: dict[str, dict] = {}  # benefit_id -> benefit data
```

This is a simple in-memory database. All benefits are loaded into a Python dictionary for fast access.

#### 2. Initialization (`initialize()`)

```python
async def initialize(self):
    benefits_dir = self.data_dir / "benefits"

    for json_file in benefits_dir.glob("*.json"):
        with open(json_file, "r", encoding="utf-8") as f:
            benefit = json.load(f)
            benefit_id = json_file.stem  # filename without .json
            benefit["id"] = benefit_id
            self.benefits[benefit_id] = benefit
```

On startup, this:
1. Finds the `data/benefits/` directory
2. Reads every `.json` file
3. Stores each benefit with its filename as the ID

Example: `asumistuki.json` becomes `self.benefits["asumistuki"] = {...}`

#### 3. Search (`search_benefits()`)

```python
async def search_benefits(self, query: str, limit: int = 5) -> list[dict]:
    query_lower = query.lower()
    results = []

    for benefit_id, benefit in self.benefits.items():
        score = 0

        # Score based on where the match is found
        if query_lower in benefit.get("name_fi", "").lower():
            score += 10  # Name match = high relevance
        if query_lower in benefit.get("description", "").lower():
            score += 5   # Description match = medium
        for keyword in benefit.get("keywords", []):
            if query_lower in keyword.lower():
                score += 3  # Keyword match = some relevance

        if score > 0:
            results.append({"id": benefit_id, ..., "score": score})

    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:limit]
```

This is a simple keyword search:
1. Convert query to lowercase
2. Check each benefit for matches in name, description, keywords
3. Assign a score based on where matches are found
4. Sort by score (best matches first)
5. Return top N results

**Scoring System:**
| Match Location | Points |
|----------------|--------|
| Finnish name | +10 |
| English name | +10 |
| Description | +5 |
| Keyword | +3 |
| Category | +2 |

#### 4. Get Single Benefit (`get_benefit()`)

```python
async def get_benefit(self, benefit_id: str) -> dict | None:
    # Try exact match first
    if benefit_id in self.benefits:
        return self.benefits[benefit_id]

    # Try case-insensitive match
    for bid, benefit in self.benefits.items():
        if bid.lower() == benefit_id.lower():
            return benefit

    return None
```

Simple lookup with case-insensitive fallback. Returns `None` if not found.

#### 5. Eligibility Checking (`check_eligibility()`)

```python
async def check_eligibility(
    self,
    benefit_id: str,
    monthly_income: float | None = None,
    age: int | None = None,
    is_student: bool | None = None,
    # ... more parameters
) -> dict:
```

This is a rule engine that checks if a user might be eligible:

**Step 1: Get the benefit's eligibility rules**
```python
benefit = await self.get_benefit(benefit_id)
eligibility = benefit.get("eligibility", {})
```

**Step 2: Check each rule against user input**
```python
# Age check
if age is not None and "min_age" in eligibility:
    if age < eligibility["min_age"]:
        result["reasons"].append(f"Must be at least {eligibility['min_age']}")
        result["likely_eligible"] = False

# Income check
if monthly_income is not None and "income_limits" in eligibility:
    if monthly_income > eligibility["income_limits"]["max_monthly"]:
        result["reasons"].append("Income too high")
        result["likely_eligible"] = False

# Student requirement check
if is_student is not None and "requires_student" in eligibility:
    if eligibility["requires_student"] and not is_student:
        result["reasons"].append("Must be a student")
        result["likely_eligible"] = False
```

**Step 3: Set confidence based on how many rules were checked**
```python
if rules_checked >= 3:
    result["confidence"] = "medium"
else:
    result["confidence"] = "low"
```

**Step 4: Return result with reasons**
```python
return {
    "benefit_name": "Opintotuki",
    "likely_eligible": True,
    "confidence": "medium",
    "reasons": ["Age requirement met", "Student requirement met"],
    "estimated_amount": 279.38
}
```

---

## Data Flow Example

**User asks:** "Am I eligible for student aid? I'm 22 and a student."

```
1. Claude Desktop receives user message
         │
         ▼
2. AI decides to call check_eligibility tool
   with arguments: {benefit_id: "opintotuki", age: 22, is_student: true}
         │
         ▼
3. server.py receives the call via @server.call_tool()
         │
         ▼
4. server.py calls db.check_eligibility("opintotuki", age=22, is_student=True)
         │
         ▼
5. db.py loads opintotuki data, checks rules:
   - min_age: 17 ✓ (22 >= 17)
   - requires_student: true ✓ (user is student)
         │
         ▼
6. db.py returns: {likely_eligible: True, reasons: [...], confidence: "medium"}
         │
         ▼
7. server.py formats result with format_eligibility_result()
         │
         ▼
8. server.py returns TextContent with formatted markdown
         │
         ▼
9. Claude Desktop shows formatted response to user
```

---

## Why This Architecture?

### Separation of Concerns

| File | Responsibility |
|------|----------------|
| `server.py` | Protocol handling, tool definitions, formatting |
| `db.py` | Data loading, business logic, rules |
| `*.json` | Raw data (easy to edit without code changes) |

### Benefits

1. **Easy to update data**: Edit JSON files, no code changes needed
2. **Easy to add tools**: Add new `@server.call_tool()` handlers
3. **Testable**: Can test `db.py` without MCP protocol
4. **Extensible**: Could swap JSON for SQLite or API calls

---

## Key Files Summary

```
src/kela_mcp/
├── server.py      # MCP protocol layer
│   ├── list_tools()        → Tells AI what tools exist
│   ├── call_tool()         → Handles tool requests
│   ├── list_resources()    → Provides browsable data
│   └── format_*()          → Makes output human-readable
│
└── db.py          # Data and logic layer
    ├── initialize()        → Loads JSON files on startup
    ├── search_benefits()   → Keyword search with scoring
    ├── get_benefit()       → Lookup single benefit
    ├── list_all_benefits() → Get summary of all
    └── check_eligibility() → Rule-based eligibility check
```

---

## Async/Await Note

Both files use `async/await`:
```python
async def search_benefits(self, query: str) -> list[dict]:
    # ...
```

This is because MCP operations are asynchronous (the server handles multiple requests). Even though our current implementation doesn't do actual async I/O (like network calls), we use `async` for:
1. Compatibility with the MCP SDK
2. Future-proofing (could add real async operations later)
3. Non-blocking server operation
