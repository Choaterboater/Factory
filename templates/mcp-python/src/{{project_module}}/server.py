"""MCP server for {{project_title}} ({{customer}}).

Run over stdio (what Claude Desktop, Copilot and Codex expect)::

    {{project_name}}
"""

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel

mcp = MCPServer("{{project_name}}", instructions="{{description}}")


class TextStats(BaseModel):
    characters: int
    words: int
    lines: int


@mcp.tool(title="Text statistics")
def text_stats(text: str) -> TextStats:
    """Count characters, words and lines in a piece of text."""
    return TextStats(
        characters=len(text),
        words=len(text.split()),
        lines=len(text.splitlines()) if text else 0,
    )


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
