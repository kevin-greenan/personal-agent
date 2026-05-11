from pa.tools.docs import DocsTool, MarkdownTransformRequest


def test_docs_tool_transforms_notes_to_rfc() -> None:
    result = DocsTool().transform(MarkdownTransformRequest(title="Cache RFC", notes="Add local cache."))

    assert result.ok
    assert "# Cache RFC" in result.output
    assert "## Proposal" in result.output
    assert "Add local cache." in result.output


def test_docs_tool_rejects_unknown_format() -> None:
    result = DocsTool().transform(MarkdownTransformRequest(title="Doc", notes="Notes", format="unknown"))

    assert not result.ok
    assert "Unsupported" in result.error
