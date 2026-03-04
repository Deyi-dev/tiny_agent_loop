#!/usr/bin/env python3
"""
MVP Agent — Ollama native API + own skill framework

Architecture (spirit of skills):
  Phase 1 (Discovery) — At startup, scan skills/*/SKILL.md frontmatter.
                         Inject name + description into system prompt.
  Phase 2 (Invocation) — LLM calls read_skill → gets full SKILL.md content.
                         LLM reads instructions, then calls execute_command.
"""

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


# ── Tool Definitions (Ollama native format) ───────────────────────────────────
def build_tools(skills: dict) -> list:
    skill_names = list(skills.keys())
    return [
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


# ── Tool Execution ────────────────────────────────────────────────────────────
def execute_tool(name: str, arguments: dict, skills: dict) -> str:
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

IMPORTANT: Never guess how a skill works. Always read_skill first."""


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
def agent_turn(user_input: str, skills: dict):
    tools = build_tools(skills)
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
    skills = discover_skills(SKILLS_DIR)
    if not skills:
        print(f"No skills found in {SKILLS_DIR}.")
        print("Each skill needs: skills/<name>/SKILL.md with YAML frontmatter.")
        sys.exit(1)

    print(f"✓ Discovered {len(skills)} skill(s): {', '.join(skills.keys())}")
    print(f"  Model: {MODEL} via {OLLAMA_URL}")
    print("  Type 'quit' to exit.\n")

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

        answer = agent_turn(user_input, skills)
        print(f"\nAssistant: {answer}\n")


if __name__ == "__main__":
    main()
