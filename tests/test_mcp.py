import asyncio

import mcp_server


def test_mcp_server_lists_the_four_tools():
    tools = asyncio.run(mcp_server.mcp.list_tools())
    names = sorted(t.name for t in tools)
    assert names == ["describe_cubes", "find_codes", "query", "search_schema"]


def test_mcp_query_runs_against_the_tables(clean, monkeypatch):
    from pmw import semantic
    monkeypatch.setattr(mcp_server, "_con", semantic.connect(clean))
    out = asyncio.run(mcp_server.mcp.call_tool("query", {"cube": "payer_rates", "measures": ["codes"]}))
    assert "3" in str(out)
