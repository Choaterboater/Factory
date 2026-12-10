import pytest
from mcp import Client

from {{project_module}}.server import mcp, text_stats


def test_text_stats_function():
    stats = text_stats("hello world\nsecond line")
    assert (stats.characters, stats.words, stats.lines) == (23, 4, 2)


@pytest.mark.anyio
async def test_tool_over_mcp():
    async with Client(mcp) as client:
        tools = await client.list_tools()
        assert "text_stats" in [tool.name for tool in tools.tools]

        result = await client.call_tool("text_stats", {"text": "one two three"})
        assert not result.is_error
        assert result.structured_content == {"characters": 13, "words": 3, "lines": 1}


@pytest.fixture
def anyio_backend():
    return "asyncio"
