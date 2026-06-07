import subprocess
from pathlib import Path

from mcp_client import MCPHttpClient


# ── Tool Definitions (Ollama native format) ───────────────────────────────────
def build_tools(skills: dict, mcp_clients: dict[str, MCPHttpClient],
                active_servers: set[str]) -> list:
    capability_names = list(skills.keys()) + list(mcp_clients.keys())
    tools = [
        {
            "type": "function",
            "function": {
                "name": "activate_capability",
                "description": (
                    "Activate a skill or MCP server to access its tools. "
                    "You MUST call this before using any capability. "
                    f"Available: {', '.join(capability_names)}"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "Name of the capability to activate.",
                            "enum": capability_names,
                        }
                    },
                    "required": ["name"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "execute_command",
                "description": (
                    "Execute a shell command and return stdout/stderr. "
                    "Use this to run scripts as instructed by a skill."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {
                            "type": "string",
                            "description": "Shell command to run.",
                        }
                    },
                    "required": ["command"],
                },
            },
        },
    ]

    # Add MCP tools only for activated servers, namespaced as "<server>__<tool>"
    # so the host can route a call back to the owning client by splitting the name.
    for server_name in active_servers:
        client = mcp_clients.get(server_name)
        if client is None:
            continue
        for mcp_tool in client.tools:
            tools.append({
                "type": "function",
                "function": {
                    "name": f"{server_name}__{mcp_tool['name']}",
                    "description": mcp_tool.get("description", ""),
                    "parameters": mcp_tool.get("inputSchema", {"type": "object", "properties": {}}),
                },
            })

    return tools


# ── Dispatcher ────────────────────────────────────────────────────────────
def execute_tool(name: str, arguments: dict, skills: dict,
                 mcp_clients: dict[str, MCPHttpClient],
                 active_servers: set[str]) -> str:
    """Execute a tool and return its result text.

    Activating an MCP server is recorded by mutating `active_servers`
    (see handle_activate_capability), not signalled through the return value."""
    if name == "activate_capability":
        return handle_activate_capability(arguments, skills, mcp_clients, active_servers)
    if name == "execute_command":
        return handle_execute_command(arguments)
    # MCP tools are namespaced "<server>__<tool>"; split to route to the owning
    # client, then call the server with the original (un-prefixed) tool name.
    if "__" in name:
        server_name, _, tool_name = name.partition("__")
        client = mcp_clients.get(server_name)
        if client is not None and tool_name in client.tools_by_name:
            return handle_mcp_tool(client, tool_name, arguments)
    return f"Error: unknown tool '{name}'"

# ── Tool Handlers ─────────────────────────────────────────────────────
def handle_activate_capability(arguments: dict, skills: dict,
                                mcp_clients: dict[str, MCPHttpClient],
                                active_servers: set[str]) -> str:
    name = arguments.get("name", "")

    # Try skill first
    if name in skills:
        skill = skills[name]
        content = Path(skill["skill_md"]).read_text()
        return f"[Skill directory: {skill['dir']}]\n\n{content}"

    # Try MCP server: mark it active so build_tools exposes its tools next round
    if name in mcp_clients:
        active_servers.add(name)
        client = mcp_clients[name]
        tool_names = [t["name"] for t in client.tools]
        msg = f"Activated '{name}' server. {len(tool_names)} tools now available: {', '.join(tool_names[:10])}"
        if len(tool_names) > 10:
            msg += f" (and {len(tool_names) - 10} more)"
        return msg

    return f"Error: capability '{name}' not found."


def handle_execute_command(arguments: dict) -> str:
    cmd = arguments.get("command", "")
    if not cmd:
        return "Error: empty command."
    print(f"  ⚙ Running: {cmd}")
    try:
        result = subprocess.run(
            cmd, shell=True, capture_output=True, text=True, timeout=30,
        )
        out = result.stdout.strip()
        if result.stderr.strip():
            out += f"\nSTDERR: {result.stderr.strip()}"
        if result.returncode != 0:
            out += f"\n(exit code {result.returncode})"
        return out or "(no output)"
    except subprocess.TimeoutExpired:
        return "Error: command timed out (30s)."


def handle_mcp_tool(client: MCPHttpClient, name: str, arguments: dict) -> str:
    print(f"  🌐 MCP → {name}")
    return client.call_tool(name, arguments)



