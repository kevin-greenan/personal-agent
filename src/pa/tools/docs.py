from __future__ import annotations

from pydantic import BaseModel

from pa.tools.base import ToolResult


class MarkdownTransformRequest(BaseModel):
    title: str
    notes: str
    format: str = "rfc"


class DocsTool:
    def transform(self, request: MarkdownTransformRequest) -> ToolResult:
        if request.format not in {"rfc", "summary", "plan"}:
            return ToolResult(ok=False, error=f"Unsupported document format: {request.format}")
        if request.format == "summary":
            output = self._summary(request)
        elif request.format == "plan":
            output = self._plan(request)
        else:
            output = self._rfc(request)
        return ToolResult(ok=True, output=output)

    def _rfc(self, request: MarkdownTransformRequest) -> str:
        return "\n".join(
            [
                f"# {request.title}",
                "",
                "## Context",
                "",
                request.notes.strip(),
                "",
                "## Proposal",
                "",
                "- Describe the proposed change.",
                "",
                "## Risks",
                "",
                "- Note known risks and mitigations.",
                "",
                "## Verification",
                "",
                "- List checks that would demonstrate success.",
                "",
            ]
        )

    def _summary(self, request: MarkdownTransformRequest) -> str:
        return "\n".join([f"# {request.title}", "", "## Summary", "", request.notes.strip(), ""])

    def _plan(self, request: MarkdownTransformRequest) -> str:
        return "\n".join([f"# {request.title}", "", "## Plan", "", "- " + request.notes.strip().replace("\n", "\n- "), ""])
