import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

# ── Paths & model ─────────────────────────────────────────────────────────────
SKILLS_DIR = Path(__file__).parent / "skills"
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODEL = os.environ.get("MODEL", "qwen3:4b")

# ── MCP server configs ────────────────────────────────────────────────────────
# Public, no-auth Streamable HTTP MCP servers — no personal API token required.
MCP_SERVER_CONFIGS = {
    "deepwiki": {
        "description": "DeepWiki: ask questions about any public GitHub repo (ask_question), or read its auto-generated wiki structure/contents (read_wiki_structure, read_wiki_contents). Use for questions about how a GitHub project works.",
        "transport": "http",
        "url": "https://mcp.deepwiki.com/mcp",
    },
}
