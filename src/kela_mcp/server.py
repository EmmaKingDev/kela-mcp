"""Main MCP server entry point."""

import asyncio
import json
from pathlib import Path

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import (
    Tool,
    TextContent,
    Resource,
    ResourceTemplate,
)

from kela_mcp.db import BenefitDatabase

# Initialize server
server = Server("kela-mcp")

# Database instance (initialized on startup)
db: BenefitDatabase | None = None


def get_data_dir() -> Path:
    """Get the data directory path."""
    # Check for data dir relative to this file (development)
    dev_path = Path(__file__).parent.parent.parent / "data"
    if dev_path.exists():
        return dev_path
    # Fallback to current working directory
    return Path.cwd() / "data"


# --- Tools ---


@server.list_tools()
async def list_tools() -> list[Tool]:
    """List available tools."""
    return [
        Tool(
            name="search_benefits",
            description="Search for Kela benefits matching a query. Use this to find relevant benefits based on a situation or question. Works in Finnish and English.",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search query (e.g., 'student financial aid', 'opiskelijalle tuet', 'housing support')",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of results (default: 5)",
                        "default": 5,
                    },
                },
                "required": ["query"],
            },
        ),
        Tool(
            name="get_benefit_details",
            description="Get detailed information about a specific Kela benefit including eligibility, amounts, and how to apply.",
            inputSchema={
                "type": "object",
                "properties": {
                    "benefit_id": {
                        "type": "string",
                        "description": "Benefit identifier (e.g., 'asumistuki', 'opintotuki', 'sairauspaivaraha')",
                    },
                },
                "required": ["benefit_id"],
            },
        ),
        Tool(
            name="check_eligibility",
            description="Check estimated eligibility for a benefit based on personal circumstances. Returns a non-binding estimate with relevant rules.",
            inputSchema={
                "type": "object",
                "properties": {
                    "benefit_id": {
                        "type": "string",
                        "description": "Benefit to check eligibility for",
                    },
                    "monthly_income": {
                        "type": "number",
                        "description": "Monthly gross income in euros",
                    },
                    "city": {
                        "type": "string",
                        "description": "City of residence (affects some benefits)",
                    },
                    "age": {
                        "type": "integer",
                        "description": "Age in years",
                    },
                    "is_student": {
                        "type": "boolean",
                        "description": "Currently enrolled as a student",
                    },
                    "is_employed": {
                        "type": "boolean",
                        "description": "Currently employed",
                    },
                    "household_size": {
                        "type": "integer",
                        "description": "Number of people in household",
                    },
                },
                "required": ["benefit_id"],
            },
        ),
        Tool(
            name="get_application_steps",
            description="Get step-by-step instructions for applying for a specific benefit, including required documents and forms.",
            inputSchema={
                "type": "object",
                "properties": {
                    "benefit_id": {
                        "type": "string",
                        "description": "Benefit to get application steps for",
                    },
                },
                "required": ["benefit_id"],
            },
        ),
        Tool(
            name="list_all_benefits",
            description="List all available benefits with brief descriptions. Use this to see what benefits exist.",
            inputSchema={
                "type": "object",
                "properties": {},
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    """Handle tool calls."""
    global db
    if db is None:
        return [TextContent(type="text", text="Error: Database not initialized")]

    try:
        if name == "search_benefits":
            results = await db.search_benefits(
                query=arguments["query"],
                limit=arguments.get("limit", 5),
            )
            return [TextContent(type="text", text=format_search_results(results))]

        elif name == "get_benefit_details":
            benefit = await db.get_benefit(arguments["benefit_id"])
            if benefit is None:
                return [TextContent(
                    type="text",
                    text=f"Benefit '{arguments['benefit_id']}' not found. Use list_all_benefits to see available benefits.",
                )]
            return [TextContent(type="text", text=format_benefit_details(benefit))]

        elif name == "check_eligibility":
            result = await db.check_eligibility(
                benefit_id=arguments["benefit_id"],
                monthly_income=arguments.get("monthly_income"),
                city=arguments.get("city"),
                age=arguments.get("age"),
                is_student=arguments.get("is_student"),
                is_employed=arguments.get("is_employed"),
                household_size=arguments.get("household_size"),
            )
            return [TextContent(type="text", text=format_eligibility_result(result))]

        elif name == "get_application_steps":
            benefit = await db.get_benefit(arguments["benefit_id"])
            if benefit is None:
                return [TextContent(
                    type="text",
                    text=f"Benefit '{arguments['benefit_id']}' not found.",
                )]
            return [TextContent(type="text", text=format_application_steps(benefit))]

        elif name == "list_all_benefits":
            benefits = await db.list_all_benefits()
            return [TextContent(type="text", text=format_benefits_list(benefits))]

        else:
            return [TextContent(type="text", text=f"Unknown tool: {name}")]

    except Exception as e:
        return [TextContent(type="text", text=f"Error: {str(e)}")]


# --- Resources ---


@server.list_resources()
async def list_resources() -> list[Resource]:
    """List available resources."""
    return [
        Resource(
            uri="kela://benefits",
            name="All Benefits",
            description="List of all Kela benefits",
            mimeType="application/json",
        ),
    ]


@server.list_resource_templates()
async def list_resource_templates() -> list[ResourceTemplate]:
    """List resource templates."""
    return [
        ResourceTemplate(
            uriTemplate="kela://benefits/{benefit_id}",
            name="Benefit Details",
            description="Detailed information about a specific benefit",
            mimeType="application/json",
        ),
    ]


@server.read_resource()
async def read_resource(uri: str) -> str:
    """Read a resource."""
    global db
    if db is None:
        return json.dumps({"error": "Database not initialized"})

    if uri == "kela://benefits":
        benefits = await db.list_all_benefits()
        return json.dumps(benefits, ensure_ascii=False, indent=2)

    if uri.startswith("kela://benefits/"):
        benefit_id = uri.replace("kela://benefits/", "")
        benefit = await db.get_benefit(benefit_id)
        if benefit is None:
            return json.dumps({"error": f"Benefit '{benefit_id}' not found"})
        return json.dumps(benefit, ensure_ascii=False, indent=2)

    return json.dumps({"error": f"Unknown resource: {uri}"})


# --- Formatting helpers ---


def format_search_results(results: list[dict]) -> str:
    """Format search results for display."""
    if not results:
        return "No benefits found matching your query."

    lines = ["## Search Results\n"]
    for r in results:
        lines.append(f"### {r['name_fi']} ({r['name_en']})")
        lines.append(f"ID: `{r['id']}`")
        lines.append(f"{r['description']}\n")

    lines.append("\n_Use get_benefit_details(benefit_id) for full information._")
    return "\n".join(lines)


def format_benefit_details(benefit: dict) -> str:
    """Format benefit details for display."""
    lines = [
        f"# {benefit['name_fi']}",
        f"**{benefit['name_en']}**\n",
        f"{benefit['description']}\n",
        "## Eligibility Requirements",
    ]

    if "eligibility" in benefit:
        elig = benefit["eligibility"]
        if "requirements" in elig:
            for req in elig["requirements"]:
                lines.append(f"- {req}")

    lines.append("\n## Amounts")
    if "amounts" in benefit:
        amounts = benefit["amounts"]
        if "base" in amounts:
            lines.append(f"- Base amount: €{amounts['base']}/month")
        if "max" in amounts:
            lines.append(f"- Maximum: €{amounts['max']}/month")
        if "calculation_method" in amounts:
            lines.append(f"- Calculation: {amounts['calculation_method']}")

    lines.append("\n## How to Apply")
    if "application" in benefit:
        app = benefit["application"]
        if "where_to_apply" in app:
            lines.append(f"- Apply via: {app['where_to_apply']}")
        if "forms" in app:
            lines.append(f"- Forms: {', '.join(app['forms'])}")
        if "processing_time_days" in app:
            lines.append(f"- Processing time: ~{app['processing_time_days']} days")

    # Disclaimer
    lines.append("\n---")
    lines.append("⚠️ **Disclaimer:** This is informational only, not official Kela guidance.")
    lines.append(f"Last updated: {benefit.get('last_updated', 'Unknown')}")

    if "source_urls" in benefit:
        lines.append("\nSources:")
        for url in benefit["source_urls"]:
            lines.append(f"- {url}")

    return "\n".join(lines)


def format_eligibility_result(result: dict) -> str:
    """Format eligibility check result."""
    lines = [f"# Eligibility Check: {result['benefit_name']}\n"]

    status = result.get("likely_eligible", "unknown")
    if status == True:
        lines.append("✅ **You may be eligible**")
    elif status == False:
        lines.append("❌ **You may not be eligible**")
    else:
        lines.append("❓ **Eligibility unclear** - more information needed")

    lines.append(f"\nConfidence: {result.get('confidence', 'low')}\n")

    if "reasons" in result and result["reasons"]:
        lines.append("## Relevant Rules")
        for reason in result["reasons"]:
            lines.append(f"- {reason}")

    if "estimated_amount" in result:
        lines.append(f"\n## Estimated Amount")
        lines.append(f"€{result['estimated_amount']}/month (approximate)")

    lines.append("\n---")
    lines.append("⚠️ **This is a rough estimate only.** Actual eligibility is determined by Kela.")
    lines.append("Apply to get an official decision.")

    return "\n".join(lines)


def format_application_steps(benefit: dict) -> str:
    """Format application steps."""
    lines = [f"# How to Apply for {benefit['name_fi']}\n"]

    if "application" not in benefit:
        return f"Application information not available for {benefit['name_fi']}."

    app = benefit["application"]

    lines.append("## Required Documents")
    if "documents_needed" in app:
        for doc in app["documents_needed"]:
            lines.append(f"- {doc}")
    else:
        lines.append("- Check kela.fi for required documents")

    lines.append("\n## Steps")
    if "steps" in app:
        for i, step in enumerate(app["steps"], 1):
            lines.append(f"{i}. {step}")
    else:
        lines.append("1. Gather required documents")
        lines.append(f"2. Go to {app.get('where_to_apply', 'OmaKela')}")
        lines.append(f"3. Fill out form {', '.join(app.get('forms', ['(check kela.fi)']))}")
        lines.append("4. Submit and wait for decision")

    if "processing_time_days" in app:
        lines.append(f"\n**Expected processing time:** ~{app['processing_time_days']} days")

    if "tips" in app:
        lines.append("\n## Tips")
        for tip in app["tips"]:
            lines.append(f"- {tip}")

    lines.append("\n---")
    lines.append("⚠️ Always verify current requirements at kela.fi")

    return "\n".join(lines)


def format_benefits_list(benefits: list[dict]) -> str:
    """Format list of all benefits."""
    lines = ["# Available Kela Benefits\n"]

    for b in benefits:
        lines.append(f"- **{b['name_fi']}** (`{b['id']}`) - {b['name_en']}")

    lines.append("\n_Use get_benefit_details(benefit_id) for full information._")
    return "\n".join(lines)


# --- Main ---


async def run_server():
    """Run the MCP server."""
    global db

    # Initialize database
    data_dir = get_data_dir()
    db = BenefitDatabase(data_dir)
    await db.initialize()

    import sys
    print("Kela MCP Server starting...", file=sys.stderr, flush=True)

    # Run with stdio transport
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


def main():
    """Entry point."""
    asyncio.run(run_server())


if __name__ == "__main__":
    main()
