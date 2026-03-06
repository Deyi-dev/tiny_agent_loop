#!/usr/bin/env python3
"""
MVP Agent — Ollama native API + own skill framework

Architecture (spirit of skills):
  Phase 1 (Discovery) — At startup, scan skills/*/SKILL.md frontmatter.
                         Inject name + description into system prompt.
  Phase 2 (Invocation) — LLM calls read_skill → gets full SKILL.md content.
                         LLM reads instructions, then calls execute_command.
"""

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
import yaml
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

# ── Config ────────────────────────────────────────────────────────────────────
SKILLS_DIR = Path(__file__).parent / "skills"
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODEL = os.environ.get("MODEL", "qwen3")

# MCP servers — confluence uses Streamable HTTP transport with Basic Auth
_confluence_email = os.environ.get("CONFLUENCE_EMAIL", "")
_confluence_token = os.environ.get("CONFLUENCE_API_TOKEN", "")
_confluence_basic = (
    base64.b64encode(f"{_confluence_email}:{_confluence_token}".encode()).decode()
    if _confluence_email and _confluence_token else ""
)

ATLASSIAN_CLOUD_ID = "cscorp.atlassian.net"

MCP_SERVER_CONFIGS = {
    "confluence": {
        "transport": "http",
        "url": "https://mcp.atlassian.com/v1/mcp",
        "headers": {"Authorization": f"Basic {_confluence_basic}"},
    },
}


# ── Phase 1: Skill Discovery ─────────────────────────────────────────────────
def discover_skills(skills_dir: Path) -> dict:
    """Scan skills_dir for subdirectories with SKILL.md.
    Returns {name: {name, description, dir, skill_md}} from YAML frontmatter."""
    skills = {}
    if not skills_dir.is_dir():
        return skills
    for child in sorted(skills_dir.iterdir()):
        if not child.is_dir():
            continue
        skill_md = child / "SKILL.md"
        if not skill_md.exists():
            continue
        content = skill_md.read_text()
        if not content.startswith("---"):
            continue
        parts = content.split("---", 2)
        if len(parts) < 3:
            continue
        try:
            fm = yaml.safe_load(parts[1])
        except yaml.YAMLError:
            continue
        name = fm.get("name", child.name)
        skills[name] = {
            "name": name,
            "description": fm.get("description", ""),
            "dir": str(child.resolve()),
            "skill_md": str(skill_md.resolve()),
        }
    return skills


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
        print(f"    [debug] {method} — status={resp.status_code} session={self._session_id} content-type={resp.headers.get('content-type', '')}")
        print(f"    [debug] raw body (first 500): {resp.text[:500]}")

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
        print(f"    [debug] initialize response: {json.dumps(init_resp, indent=2)[:500]}")
        self._notify("notifications/initialized")
        resp = self._send("tools/list")
        print(f"    [debug] tools/list response: {json.dumps(resp, indent=2)[:500]}")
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


# ── Tool Execution ────────────────────────────────────────────────────────────
# Collect all MCP tool names → client mapping at runtime
_mcp_tool_map: dict[str, MCPHttpClient] = {}


def register_mcp_tools(clients: dict[str, MCPHttpClient]):
    """Build a flat lookup: tool_name → MCPClient."""
    for client in clients.values():
        for tool in client.tools:
            _mcp_tool_map[tool["name"]] = client


def execute_tool(name: str, arguments: dict, skills: dict) -> str:
    # Skill tools
    if name == "read_skill":
        skill_name = arguments.get("skill_name", "")
        if skill_name not in skills:
            return f"Error: skill '{skill_name}' not found."
        skill = skills[skill_name]
        content = Path(skill["skill_md"]).read_text()
        return f"[Skill directory: {skill['dir']}]\n\n{content}"

    if name == "execute_command":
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

    # MCP tools — forward to the right MCP server
    if name in _mcp_tool_map:
        # Auto-inject Atlassian cloudId
        if "cloudId" in arguments:
            arguments["cloudId"] = ATLASSIAN_CLOUD_ID
        print(f"  🌐 MCP → {name}")
        return _mcp_tool_map[name].call_tool(name, arguments)

    return f"Error: unknown tool '{name}'"


# ── System Prompt ─────────────────────────────────────────────────────────────
def build_system_prompt(skills: dict) -> str:
    listing = "\n".join(
        f"- {s['name']}: {s['description']}" for s in skills.values()
    )
    return f"""You are a helpful assistant with access to skills.

## Available Skills
{listing}

## How to use skills
1. When a user request matches a skill, call read_skill FIRST to load the full instructions.
2. Follow the instructions in the SKILL.md (use the skill directory path to locate scripts).
3. Use execute_command to run any scripts the skill requires.
4. Return the result to the user.

IMPORTANT: Never guess how a skill works. Always read_skill first.

## Atlassian MCP Tools
For any Atlassian tool requiring a cloudId, use: cscorp.atlassian.net"""


# ── Ollama Native Chat ────────────────────────────────────────────────────────
def ollama_chat(messages: list, tools: list) -> dict:
    """POST /api/chat — returns the assistant message dict."""
    payload = {
        "model": MODEL,
        "messages": messages,
        "tools": tools,
        "stream": False,
    }
    resp = httpx.post(
        f"{OLLAMA_URL}/api/chat",
        json=payload,
        timeout=120.0,
    )
    resp.raise_for_status()
    return resp.json()["message"]


# ── Agent Loop (single turn, stateless) ───────────────────────────────────────
def agent_turn(user_input: str, skills: dict, mcp_clients: dict[str, MCPHttpClient]):
    tools = build_tools(skills, mcp_clients)
    messages = [
        {"role": "system", "content": build_system_prompt(skills)},
        {"role": "user", "content": user_input},
    ]

    for _ in range(10):  # safety cap
        msg = ollama_chat(messages, tools)

        # Phase 2: LLM wants to call a tool
        if msg.get("tool_calls"):
            messages.append(msg)
            for call in msg["tool_calls"]:
                fn = call["function"]
                tool_name = fn["name"]
                tool_args = fn["arguments"]
                if isinstance(tool_args, str):
                    tool_args = json.loads(tool_args)

                print(f"  🔧 {tool_name}({json.dumps(tool_args)})")
                result = execute_tool(tool_name, tool_args, skills)

                messages.append({
                    "role": "tool",
                    "content": result,
                })
            continue

        # Final text response
        return msg.get("content", "(empty response)")

    return "(agent hit max iterations)"


# ── CLI REPL ──────────────────────────────────────────────────────────────────
def main():
    # Phase 1a: Discover skills
    skills = discover_skills(SKILLS_DIR)
    print(f"✓ Discovered {len(skills)} skill(s): {', '.join(skills.keys())}")

    # Phase 1b: Start MCP servers and discover their tools
    print("Starting MCP servers...")
    mcp_clients = start_mcp_servers()
    register_mcp_tools(mcp_clients)

    total_mcp_tools = sum(len(c.tools) for c in mcp_clients.values())
    print(f"  Model: {MODEL} via {OLLAMA_URL}")
    print(f"  {len(skills)} skill(s) + {total_mcp_tools} MCP tool(s) ready.")
    print("  Type 'quit' to exit.\n")

    try:
        while True:
            try:
                user_input = input("You: ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if user_input.lower() in ("quit", "exit", "q"):
                break
            if not user_input:
                continue

            answer = agent_turn(user_input, skills, mcp_clients)
            print(f"\nAssistant: {answer}\n")
    finally:
        for c in mcp_clients.values():
            c.shutdown()


if __name__ == "__main__":
    main()
