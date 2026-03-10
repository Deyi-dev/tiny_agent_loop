import json
import logging

import httpx

from config import MCP_SERVER_CONFIGS

logger = logging.getLogger(__name__)


# ── MCP Client (Streamable HTTP) ──────────────────────────────────────────────
class MCPHttpClient:
    """MCP client — Streamable HTTP transport (JSON-RPC over HTTP POST)."""

    def __init__(self, name: str, url: str, headers: dict[str, str] | None = None):
        self.name = name
        self.url = url
        self._headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if headers:
            self._headers.update(headers)
        self._req_id = 0
        self._session_id: str | None = None
        self.tools: list[dict] = []
        self._http = httpx.Client(timeout=60.0, http2=True)

    def _send(self, method: str, params: dict = None) -> dict | None:
        """Send a JSON-RPC request over HTTP and return the parsed response."""
        self._req_id += 1
        request = {"jsonrpc": "2.0", "id": self._req_id, "method": method}
        if params:
            request["params"] = params

        headers = dict(self._headers)
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id

        resp = self._http.post(self.url, json=request, headers=headers)
        resp.raise_for_status()

        # Track session
        if "mcp-session-id" in resp.headers:
            self._session_id = resp.headers["mcp-session-id"]
        logger.debug("%s — status=%s session=%s content-type=%s",
                     method, resp.status_code, self._session_id,
                     resp.headers.get("content-type", ""))
        logger.debug("raw body (first 500): %s", resp.text[:500])

        content_type = resp.headers.get("content-type", "")
        if "text/event-stream" in content_type:
            return self._parse_sse(resp.text, self._req_id)
        return resp.json()

    def _notify(self, method: str):
        msg = {"jsonrpc": "2.0", "method": method}
        headers = dict(self._headers)
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        self._http.post(self.url, json=msg, headers=headers)

    @staticmethod
    def _parse_sse(text: str, req_id: int) -> dict | None:
        """Extract the JSON-RPC response from an SSE stream."""
        for line in text.splitlines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if not data:
                continue
            try:
                msg = json.loads(data)
                if msg.get("id") == req_id:
                    return msg
            except json.JSONDecodeError:
                continue
        return None

    def initialize(self):
        init_resp = self._send("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "cscai-agent", "version": "1.0"},
        })
        logger.debug("initialize response: %s", json.dumps(init_resp, indent=2)[:500])
        self._notify("notifications/initialized")
        resp = self._send("tools/list")
        logger.debug("tools/list response: %s", json.dumps(resp, indent=2)[:500])
        if resp and "result" in resp:
            self.tools = resp["result"].get("tools", [])

    def call_tool(self, tool_name: str, arguments: dict) -> str:
        resp = self._send("tools/call", {"name": tool_name, "arguments": arguments})
        if not resp:
            return "Error: no response from MCP server."
        if "error" in resp:
            return f"Error: {resp['error'].get('message', 'unknown')}"
        content = resp.get("result", {}).get("content", [])
        return "\n".join(c.get("text", "") for c in content)

    def shutdown(self):
        self._http.close()


def build_mcp_tool_map(clients: dict[str, MCPHttpClient]) -> dict[str, MCPHttpClient]:
    """Build a flat lookup: tool_name → MCPClient."""
    return {
        tool["name"]: client
        for client in clients.values()
        for tool in client.tools
    }


def start_mcp_servers() -> dict[str, MCPHttpClient]:
    """Start all configured MCP servers and discover their tools."""
    clients: dict[str, MCPHttpClient] = {}
    for name, config in MCP_SERVER_CONFIGS.items():
        try:
            client = MCPHttpClient(name, config["url"], headers=config.get("headers"))
            client.initialize()
            clients[name] = client
            print(f"  ✓ MCP server '{name}': {len(client.tools)} tool(s)")
        except Exception as e:
            print(f"  ✗ MCP server '{name}' failed: {e}")
    return clients
