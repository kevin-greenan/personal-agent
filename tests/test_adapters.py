import pytest
import json
import urllib.error

from pa.models.base import ModelMessage, ModelRequest
from pa.models.cloud import CloudModelConfig, CloudModelProvider
from pa.tools.research import BrowserResearchAdapter, LocalResearchTool, ResearchRequest


def test_cloud_provider_is_disabled_by_default() -> None:
    provider = CloudModelProvider(CloudModelConfig(provider="openai-compatible", model="example"))
    with pytest.raises(RuntimeError, match="disabled"):
        provider.generate(ModelRequest(messages=[]))


def test_cloud_provider_requires_base_url_when_enabled() -> None:
    provider = CloudModelProvider(CloudModelConfig(provider="openai-compatible", model="example", enabled=True))
    with pytest.raises(RuntimeError, match="base_url"):
        provider.generate(ModelRequest(messages=[]))


def test_cloud_provider_normalizes_openai_compatible_response(monkeypatch) -> None:
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def read(self):
            return json.dumps({"choices": [{"message": {"content": "hello"}}]}).encode("utf-8")

    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: FakeResponse())
    provider = CloudModelProvider(
        CloudModelConfig(
            provider="openai-compatible",
            model="example",
            base_url="http://example.test",
            enabled=True,
        )
    )
    response = provider.generate(ModelRequest(messages=[ModelMessage(role="user", content="hi")]))

    assert response.content == "hello"
    assert response.provider == "openai-compatible"


def test_cloud_provider_reports_auth_errors(monkeypatch) -> None:
    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 401, "unauthorized", hdrs=None, fp=None)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    provider = CloudModelProvider(
        CloudModelConfig(
            provider="openai-compatible",
            model="example",
            base_url="http://example.test",
            enabled=True,
        )
    )
    with pytest.raises(RuntimeError, match="authentication"):
        provider.generate(ModelRequest(messages=[]))


def test_browser_research_adapter_is_disabled_by_default() -> None:
    result = BrowserResearchAdapter().search(ResearchRequest(query="latest notes"))
    assert not result.ok
    assert "disabled" in result.error


def test_enabled_browser_research_requires_url_query() -> None:
    result = BrowserResearchAdapter(enabled=True).search(ResearchRequest(query="latest notes"))
    assert not result.ok
    assert "http" in result.error


def test_local_research_requires_sources() -> None:
    result = LocalResearchTool().synthesize(ResearchRequest(query="summarize"))
    assert not result.ok
    assert "No local sources" in result.error


def test_local_research_tracks_citations(tmp_path) -> None:
    source = tmp_path / "notes.md"
    source.write_text("The local runtime should cite sources.\n", encoding="utf-8")

    result = LocalResearchTool().synthesize(ResearchRequest(query="runtime", sources=[str(source), "Inline source text"]))

    assert result.ok
    assert "[S1]" in result.output
    assert "[S2]" in result.output
    assert result.metadata["citations"][0]["source"] == str(source)
