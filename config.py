import base64
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

# ── Paths & model ─────────────────────────────────────────────────────────────
SKILLS_DIR = Path(__file__).parent / "skills"
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODEL = os.environ.get("MODEL", "qwen3")

# ── Atlassian / Confluence ────────────────────────────────────────────────────
ATLASSIAN_CLOUD_ID = "cscorp.atlassian.net"

_confluence_email = os.environ.get("CONFLUENCE_EMAIL", "")
_confluence_token = os.environ.get("CONFLUENCE_API_TOKEN", "")
_confluence_basic = (
    base64.b64encode(f"{_confluence_email}:{_confluence_token}".encode()).decode()
    if _confluence_email and _confluence_token else ""
)

# ── MCP server configs ────────────────────────────────────────────────────────
ENABLE_MCP = os.environ.get("ENABLE_MCP", "true").lower() == "true"

MCP_SERVER_CONFIGS = {
    "confluence": {
        "transport": "http",
        "url": "https://mcp.atlassian.com/v1/mcp",
        "headers": {"Authorization": f"Basic {_confluence_basic}"},
    },
}
