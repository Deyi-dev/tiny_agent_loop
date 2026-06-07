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
    "weather": {
        "description": "Weather: US forecasts by lat/lon (get_forecast) and active weather alerts by state (get_alerts), via the National Weather Service",
        "transport": "http",
        "url": "https://getgather-weather.fly.dev/mcp",
    },
}
