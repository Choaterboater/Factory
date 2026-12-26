"""mcp-pack-check: packaging smoke test for Python MCP servers.

Installs a project into a fresh temporary venv, starts its declared console script over stdio,
and checks the MCP handshake, tool metadata and clean shutdown.
"""

__version__ = "0.1.0"
