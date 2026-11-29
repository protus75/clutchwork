# Review: approve

All six app-only tools now return a short "ok" in content[0].text, structuredContent still carries the full payload, and model-visible tools and error responses are unchanged; the new unit tests and regression probe cover each acceptance criterion within the fence, and no existing test checks app-only text.

## Findings

none

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "e38a20af4b967ffdc948b03714057f135580875f",
  "stem": "mcp-app-dedup-payload",
  "reviewed_sha": "e38a20af4b967ffdc948b03714057f135580875f",
  "summary": "All six app-only tools now return a short \"ok\" in content[0].text, structuredContent still carries the full payload, and model-visible tools and error responses are unchanged; the new unit tests and regression probe cover each acceptance criterion within the fence, and no existing test checks app-only text.",
  "findings": [],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "approve"
}
```
