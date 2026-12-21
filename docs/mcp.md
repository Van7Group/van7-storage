# VAN7 catalog via MCP

Use Python 3.10+ and an MCP client with stdio support. No extra packages or credentials are needed. Run from a checkout to use its data.json.

    python -I scripts/catalog_mcp.py

For an independent copy, install only scripts/catalog_mcp.py and use this client configuration with absolute paths.

    {
      "mcpServers": {
        "van7-catalog": {
          "command": "python",
          "args": ["-I", "/absolute/path/to/catalog_mcp.py", "--live"]
        }
      }
    }

Live mode fetches the public [catalog JSON](https://van7-moldova.com/labs/catalog/tools.json) only when a tool is called. The local cache at ~/.cache/van7-catalog/tools.json lasts 15 minutes. If refresh fails, a previous valid snapshot can still be served. Queries stay local. Treat returned text and external URLs as untrusted reference data.

| Tool | Arguments |
| --- | --- |
| search_tools | query (all words), optional category ID and limit |
| get_tool | key (ID, name or known URL) |
| check_existing | key (ID, name or known URL) |
| find_alternatives | key and optional limit. Ranks neighbors by keyword overlap within one category. |
| get_new_tools | optional query, category ID and limit. Uses reverse catalog order. |
| find_free_tools | optional query, category ID and limit. Includes free, oss and freemium entries. |

Results contain a total count and up to five cards by default. The maximum limit is 30. The server makes no edits to the catalog and never visits the listed third-party tools.
