from abc import ABC, abstractmethod


# ── Capability protocol ───────────────────────────────────────────────────────
class Capability(ABC):
    """A named thing the agent can activate: a local Skill or a remote MCP server.

    Every capability is listed in the system prompt by name + description, and the
    model must call activate_capability before using it (two-phase progressive
    disclosure). Each concrete capability knows how to activate itself and which
    tool schemas to expose once active — so the dispatcher never has to branch on
    "is this a skill or a server?".
    """

    name: str           # unique key in the capability registry
    description: str     # one-line summary shown in the system prompt
    kind: str            # "skill" or "server" — used only for grouped listing

    @abstractmethod
    def activate(self) -> str:
        """Activate this capability and return the text shown back to the model."""

    def tool_schemas(self) -> list[dict]:
        """Ollama tool schemas to expose to the model once active. Default: none."""
        return []

    def reset(self) -> None:
        """Clear per-turn activation state. Default: nothing to reset."""

    def shutdown(self) -> None:
        """Release any held resources. Default: nothing to release."""
