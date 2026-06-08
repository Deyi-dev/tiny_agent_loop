#!/usr/bin/env python3
"""
Tiny Agent Loop — Ollama native API + own skill framework

"""

import json
import sys

from capability import Capability
from config import MODEL, OLLAMA_URL, SKILLS_DIR
from llm import ollama_chat
from mcp_client import start_mcp_servers
from skill import discover_skills
from tools import build_tools, execute_tool


# ── System prompt ─────────────────────────────────────────────────────────────
def build_system_prompt(capabilities: dict[str, Capability]) -> str:
    def listing(kind: str) -> str:
        items = [f"- {c.name}: {c.description}"
                 for c in capabilities.values() if c.kind == kind]
        return "\n".join(items) if items else "(none)"

    return f"""You are a helpful assistant with access to capabilities.

## Available Capabilities
Skills:
{listing("skill")}

Servers:
{listing("server")}

## How to use capabilities
1. When a user request matches a capability, call activate_capability FIRST.
2. For skills: you'll receive the full instructions. Follow them (use the skill directory path to locate scripts).
3. For servers: the server's tools will become available. Use them to complete the request.
4. Use execute_command to run any scripts a skill requires.
5. Return the result to the user.

IMPORTANT: Never guess how a capability works. Always activate_capability first."""


# ── Agent ──────────────────────────────────────────────────────────────────────
class Agent:
    """Thin wrapper that holds shared state so callers only pass user input."""

    def __init__(self):
        # Build one registry from both sources. A duplicate name (a skill and an
        # MCP server sharing a name) is impossible to resolve, so reject it here.
        self.capabilities: dict[str, Capability] = {}
        for cap in (*discover_skills(SKILLS_DIR).values(), *start_mcp_servers().values()):
            if cap.name in self.capabilities:
                raise ValueError(
                    f"Duplicate capability name '{cap.name}': a skill and an MCP "
                    f"server cannot share a name."
                )
            self.capabilities[cap.name] = cap

        n_skills = sum(c.kind == "skill" for c in self.capabilities.values())
        n_mcp_tools = sum(len(c.tools) for c in self.capabilities.values()
                          if c.kind == "server")
        print(f"  Model: {MODEL} via {OLLAMA_URL}")
        print(f"  {n_skills} skill(s) + {n_mcp_tools} MCP tool(s) ready.")


    def turn(self, user_input: str) -> str:
        """Run one agent turn: send user input, handle tool calls, return final answer."""
        # Activation is per-turn: each turn starts with nothing active.
        for cap in self.capabilities.values():
            cap.reset()
        tools = build_tools(self.capabilities)
        messages = [
            {"role": "system", "content": build_system_prompt(self.capabilities)},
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

                    result = execute_tool(tool_name, tool_args, self.capabilities)
                    messages.append({
                        "role": "tool",
                        "content": result,
                    })

                # A capability may have activated itself this batch; refresh the
                # exposed tools so its schemas reach the next call.
                prev = len(tools)
                tools = build_tools(self.capabilities)
                if len(tools) != prev:
                    print(f"  ↻ Rebuilt tool list ({len(tools)} tools now available)")
                continue

            # Final text response
            return msg.get("content", "(empty response)")

        return "(agent hit max iterations)"

    def shutdown(self):
        for cap in self.capabilities.values():
            cap.shutdown()


# ── CLI REPL ──────────────────────────────────────────────────────────────────
def main():
    # Windows consoles default to cp1252 — force UTF-8 so emoji output doesn't crash.
    sys.stdout.reconfigure(encoding="utf-8")

    agent = Agent()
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

            answer = agent.turn(user_input)
            print(f"\nAssistant: {answer}\n")
    finally:
        agent.shutdown()


if __name__ == "__main__":
    main()
