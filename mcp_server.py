"""The semantic layer as an MCP server (stdio), so any MCP client, Claude Code included, can use the same
tools the agent uses:  claude mcp add margin -- python mcp_server.py"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from pmw import semantic

mcp = MCPServer("provider-margin-workspaces")
_con = None


def con():
    global _con
    _con = _con or semantic.connect()
    return _con


@mcp.tool()
def describe_cubes() -> list[dict]:
    """List the cubes (workspaces) with their grain, dimensions and measures."""
    return semantic.describe_cubes()


@mcp.tool()
def search_schema(text: str) -> list[dict]:
    """Find measures and dimensions by meaning, e.g. 'contracted rate' or 'peer percentile'."""
    return semantic.search_schema(text)


@mcp.tool()
def find_codes(text: str) -> list[dict]:
    """Find CPT codes by description words or service category."""
    return semantic.find_codes(con(), text)


@mcp.tool()
def query(cube: str, measures: list[str], dimensions: list[str] | None = None, filters: list[dict] | None = None,
          order_by: list[dict] | None = None, limit: int = 20) -> dict:
    """Run a question against one cube; the server compiles and runs the SQL and returns rows with lineage."""
    return semantic.run_query(con(), cube, measures, dimensions, filters, order_by, limit)


if __name__ == "__main__":
    mcp.run()
