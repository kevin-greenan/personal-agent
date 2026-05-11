# Basic Notes Example

This small workspace shape is useful for trying `personal-agent` on non-code project work.

```text
basic-notes/
  README.md
  notes/
    project-brief.md
    meeting-notes.md
```

Try these commands from a copy of this folder:

```bash
pa init
pa inspect
pa ask "what is this project about?"
pa doc "Project RFC" --file notes/project-brief.md --format rfc
pa remember style "Keep summaries short" --body "Use concrete bullets and avoid speculative claims."
pa schedule weekly-summary --action summarize --interval weekly
pa schedule-run weekly-summary
```
