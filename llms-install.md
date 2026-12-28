# Installing MuseOn Social Growth Remote MCP Server

This guide explains how an AI coding agent (such as Cline, Cursor, Grok Build, Claude Code, Codex, or VS Code) can configure the hosted **MuseOn Social Growth** remote MCP server in one step—no local server build or runtime required.

- **Official MCP Registry ID:** `ai.museon.api/social-growth`
- **Transport:** Streamable HTTP
- **Endpoint URL:** `https://mcp.museon.ai/mcp?toolset=ugc-ops`
- **Authentication:** OAuth 2.1 (Dynamic Client Registration + PKCE S256), or static `Authorization: Bearer <MUSEON_API_KEY>` header
- **Documentation:** https://www.museon.ai/docs/mcp

## Option 1: OAuth 2.1 (Recommended for Clients Supporting Remote MCP OAuth)

When your client first connects, it discovers OAuth metadata from `https://mcp.museon.ai/.well-known/oauth-protected-resource/mcp`, registers via Dynamic Client Registration (DCR), and opens the MuseOn sign-in and organization consent screen in your browser.

### Cline (`cline_mcp_settings.json`)

```json
{
  "mcpServers": {
    "museon": {
      "type": "streamableHttp",
      "url": "https://mcp.museon.ai/mcp?toolset=ugc-ops"
    }
  }
}
```

### Cursor / Grok Build / Claude Code (`.mcp.json` or `.cursor/mcp.json`)

```json
{
  "mcpServers": {
    "museon": {
      "type": "http",
      "url": "https://mcp.museon.ai/mcp?toolset=ugc-ops"
    }
  }
}
```

### VS Code (`.vscode/mcp.json`)

```json
{
  "servers": {
    "museon": {
      "type": "http",
      "url": "https://mcp.museon.ai/mcp?toolset=ugc-ops"
    }
  }
}
```

## Option 2: Bearer API Key (For Clients Without OAuth Support)

Ask the user for a MuseOn API key (`museon_...`, created in MuseOn **Settings → Developer**) and add the `Authorization` header (use `"type": "streamableHttp"` for Cline, or `"type": "http"` for `.mcp.json` / Cursor / Claude Code):

```json
{
  "mcpServers": {
    "museon": {
      "type": "streamableHttp",
      "url": "https://mcp.museon.ai/mcp?toolset=ugc-ops",
      "headers": {
        "Authorization": "Bearer YOUR_MUSEON_API_KEY"
      }
    }
  }
}
```

## Verification

After saving the configuration and completing sign-in, verify the connection by calling a zero-credit, read-only tool such as `ugc_campaign_list` or `ugc_credits_summary`.
