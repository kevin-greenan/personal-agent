from __future__ import annotations

from pathlib import Path
import urllib.parse
import urllib.request

from pydantic import BaseModel, Field

from pa.tools.base import ToolResult


class ResearchRequest(BaseModel):
    query: str
    sources: list[str] = Field(default_factory=list)


class LocalResearchTool:
    """Local-only research synthesis for notes and workspace sources."""

    def synthesize(self, request: ResearchRequest) -> ToolResult:
        if not request.sources:
            return ToolResult(ok=False, error="No local sources were provided for research synthesis.")
        citations = []
        lines = [f"# Local research: {request.query}", "", "## Synthesis", ""]
        for index, source in enumerate(request.sources, start=1):
            label = f"S{index}"
            text = self._source_text(source)
            citations.append({"id": label, "source": source})
            excerpt = " ".join(text.strip().split())[:300]
            lines.append(f"- [{label}] {excerpt}")
        lines.extend(["", "## Sources", ""])
        lines.extend(f"- [{item['id']}] {item['source']}" for item in citations)
        return ToolResult(ok=True, output="\n".join(lines) + "\n", metadata={"citations": citations})

    def _source_text(self, source: str) -> str:
        path = Path(source)
        if path.exists() and path.is_file():
            return path.read_text(encoding="utf-8")
        return source


class BrowserResearchAdapter:
    """Tiny HTTP research adapter, disabled by default."""

    def __init__(self, enabled: bool = False):
        self.enabled = enabled

    def search(self, request: ResearchRequest) -> ToolResult:
        if not self.enabled:
            return ToolResult(ok=False, error="Browser/research network access is disabled by default.")
        if not request.query.startswith(("http://", "https://")):
            return ToolResult(ok=False, error="Enabled browser research expects an explicit http(s) URL query.")
        try:
            with urllib.request.urlopen(request.query, timeout=20) as response:
                content_type = response.headers.get("content-type", "")
                body = response.read(20000).decode("utf-8", errors="replace")
        except Exception as exc:
            return ToolResult(ok=False, error=str(exc))
        parsed = urllib.parse.urlparse(request.query)
        return ToolResult(
            ok=True,
            output=f"# Fetched {parsed.netloc}\n\n{body}",
            metadata={"content_type": content_type, "url": request.query, "citations": [{"id": "S1", "source": request.query}]},
        )
