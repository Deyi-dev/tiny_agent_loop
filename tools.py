import subprocess
import sys

from capability import Capability
from mcp_client import MCPHttpClient
from skill import Skill


# ── Tool definitions (Ollama native format) ───────────────────────────────────
def build_tools(capabilities: dict[str, Capability]) -> list:
    names = list(capabilities.keys())
    tools = [
        {
            "type": "function",
            "function": {
                "name": "activate_capability",
                "description": (
                    "Activate a skill or MCP server to access its tools. "
                    "You MUST call this before using any capability. "
                    f"Available: {', '.join(names)}"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "Name of the capability to activate.",
                            "enum": names,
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

    # Each capability reports its own schemas: active MCP servers add their tools,
    # skills and inactive servers add nothing. No special-casing here.
    for cap in capabilities.values():
        tools.extend(cap.tool_schemas())

    return tools


# ── Dispatcher ────────────────────────────────────────────────────────────────
def execute_tool(name: str, arguments: dict,
                 capabilities: dict[str, Capability]) -> str:
    """Execute a tool and return its result text."""
    if name == "activate_capability":
        target = arguments.get("name", "")
        cap = capabilities.get(target)
        if cap is None:
            return f"Error: capability '{target}' not found."
        # Polymorphic: a skill returns its instructions, a server marks itself
        # active. The dispatcher does not care which kind it is.
        return cap.activate()
    if name == "execute_command":
        # Run in the active skill's directory so its scripts resolve by the
        # relative paths SKILL.md uses (e.g. "scripts/sum.py").
        cwd = next((c.directory for c in capabilities.values()
                    if isinstance(c, Skill) and c.active), None)
        return handle_execute_command(arguments, cwd)
    # MCP tools are namespaced "<server>__<tool>"; split to route the call back
    # to the owning server (only MCP servers expose callable tools).
    if "__" in name:
        server_name, _, tool_name = name.partition("__")
        cap = capabilities.get(server_name)
        if isinstance(cap, MCPHttpClient) and tool_name in cap.tools_by_name:
            print(f"  🌐 MCP → {tool_name}")
            return cap.call_tool(tool_name, arguments)
    return f"Error: unknown tool '{name}'"


def _normalize_interpreter(cmd: str) -> str:
    """Route a leading `python`/`python3` to the agent's own interpreter, so skill
    scripts run under the same venv we're in — and so we dodge Windows' Store
    `python3` alias, which is a stub that never actually runs."""
    head, sep, rest = cmd.partition(" ")
    if head in ("python", "python3", "python.exe"):
        return f'"{sys.executable}"{sep}{rest}'
    return cmd


def handle_execute_command(arguments: dict, cwd: str | None = None) -> str:
    cmd = arguments.get("command", "")
    if not cmd:
        return "Error: empty command."
    cmd = _normalize_interpreter(cmd)
    print(f"  ⚙ Running: {cmd}" + (f"  (cwd={cwd})" if cwd else ""))
    try:
        result = subprocess.run(
            cmd, shell=True, capture_output=True, text=True, timeout=30, cwd=cwd,
        )
        out = result.stdout.strip()
        if result.stderr.strip():
            out += f"\nSTDERR: {result.stderr.strip()}"
        if result.returncode != 0:
            out += f"\n(exit code {result.returncode})"
        return out or "(no output)"
    except subprocess.TimeoutExpired:
        return "Error: command timed out (30s)."
