from __future__ import annotations


class EngineFault(Exception):
    """Recoverable engine error mapped to an HTTP response."""

    def __init__(
        self,
        message: str,
        *,
        status: int = 400,
        code: str = "invalid",
        details: dict | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.details = details or {}


class ToolUnavailable(EngineFault):
    def __init__(self, tool: str, hint: str) -> None:
        super().__init__(
            f"{tool} is not available on this machine.",
            status=503,
            code="tool_unavailable",
            details={"tool": tool, "hint": hint},
        )
