#!/usr/bin/env python3
"""
CSCAI Agent — Ollama native API + own skill framework

Architecture (spirit of skills):
  Phase 1 (Discovery) — At startup, scan skills/*/SKILL.md frontmatter.
                         Inject name + description into system prompt.
  Phase 2 (Invocation) — LLM calls read_skill → gets full SKILL.md content.
                         LLM reads instructions, then calls execute_command.
"""

import json
import logging

from config import ENABLE_MCP, MODEL, OLLAMA_URL, SKILLS_DIR
from llm import ollama_chat
from mcp_client import MCPHttpClient, start_mcp_servers
from skills import build_system_prompt, discover_skills
from tools import build_tools, execute_tool


# ── MCP tool registry ─────────────────────────────────────────────────────────
def build_mcp_tool_map(clients: dict[str, MCPHttpClient]) -> dict[str, MCPHttpClient]:
    """Build a flat lookup: tool_name → MCPClient."""
    return {
        tool["name"]: client
        for client in clients.values()
        for tool in client.tools
    }


# ── Agent Loop (single turn, stateless) ───────────────────────────────────────
def agent_turn(user_input: str, skills: dict,
               mcp_clients: dict[str, MCPHttpClient],
               mcp_tool_map: dict[str, MCPHttpClient]) -> str:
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
                result = execute_tool(tool_name, tool_args, skills, mcp_tool_map)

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
    logging.basicConfig(
        level=logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    # Only enable debug for our own modules, not httpcore/httpx
    for module in ("mcp_client", "tools", "llm", "skills"):
        logging.getLogger(module).setLevel(logging.DEBUG)

    # Phase 1a: Discover skills
    skills = discover_skills(SKILLS_DIR)
    print(f"✓ Discovered {len(skills)} skill(s): {', '.join(skills.keys())}")

    # Phase 1b: Start MCP servers and discover their tools
    if ENABLE_MCP:
        print("Starting MCP servers...")
        mcp_clients = start_mcp_servers()
        mcp_tool_map = build_mcp_tool_map(mcp_clients)
    else:
        print("MCP disabled (ENABLE_MCP=false)")
        mcp_clients = {}
        mcp_tool_map = {}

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

            answer = agent_turn(user_input, skills, mcp_clients, mcp_tool_map)
            print(f"\nAssistant: {answer}\n")
    finally:
        for c in mcp_clients.values():
            c.shutdown()


if __name__ == "__main__":
    main()
