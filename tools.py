import subprocess
from pathlib import Path

from config import ATLASSIAN_CLOUD_ID
from mcp_client import MCPHttpClient


# ── Tool Definitions (Ollama native format) ───────────────────────────────────
def build_tools(skills: dict, mcp_clients: dict[str, MCPHttpClient]) -> list:
    skill_names = list(skills.keys())
    tools = [
        {
            "type": "function",
            "function": {
                "name": "read_skill",
                "description": (
                    "Read the full SKILL.md to learn how to use a skill. "
                    "You MUST call this before using any skill. "
                    f"Available skills: {', '.join(skill_names)}"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "skill_name": {
                            "type": "string",
                            "description": "Name of the skill to read.",
                            "enum": skill_names,
                        }
                    },
                    "required": ["skill_name"],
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

    # Add MCP tools (converted from MCP inputSchema → Ollama function format)
    for client in mcp_clients.values():
        for mcp_tool in client.tools:
            tools.append({
                "type": "function",
                "function": {
                    "name": mcp_tool["name"],
                    "description": mcp_tool.get("description", ""),
                    "parameters": mcp_tool.get("inputSchema", {"type": "object", "properties": {}}),
                },
            })

    return tools


# ── Tool Handlers ─────────────────────────────────────────────────────────────
def handle_read_skill(arguments: dict, skills: dict) -> str:
    skill_name = arguments.get("skill_name", "")
    if skill_name not in skills:
        return f"Error: skill '{skill_name}' not found."
    skill = skills[skill_name]
    content = Path(skill["skill_md"]).read_text()
    return f"[Skill directory: {skill['dir']}]\n\n{content}"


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


def handle_mcp_tool(name: str, arguments: dict,
                    mcp_tool_map: dict[str, MCPHttpClient]) -> str:
    # Auto-inject Atlassian cloudId if the tool expects it
    if "cloudId" in arguments:
        arguments["cloudId"] = ATLASSIAN_CLOUD_ID
    print(f"  🌐 MCP → {name}")
    return mcp_tool_map[name].call_tool(name, arguments)


# ── Dispatcher ────────────────────────────────────────────────────────────────
def execute_tool(name: str, arguments: dict, skills: dict,
                 mcp_tool_map: dict[str, MCPHttpClient]) -> str:
    if name == "read_skill":
        return handle_read_skill(arguments, skills)
    if name == "execute_command":
        return handle_execute_command(arguments)
    if name in mcp_tool_map:
        return handle_mcp_tool(name, arguments, mcp_tool_map)
    return f"Error: unknown tool '{name}'"
