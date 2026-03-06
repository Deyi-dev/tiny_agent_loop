import httpx

from config import MODEL, OLLAMA_URL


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
