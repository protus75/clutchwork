# Review: approve

The diff adds the strict-schema-preserving `read_invoice(text)` tolerant reader next to `read_review` and switches exactly the four persisted `checks.json` readers to it; it also adds unit tests covering nested unknown fields, corruption rejection, strict writes and all four readers, plus a repro speaking the regression protocol and the retargeted `test_mcp_tools.py` monkeypatch, all within the scope fence.

## Findings

none

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "bc00d575dc2a5e01645851412debc9732ddb043d",
  "stem": "invoice-tolerant-reader",
  "reviewed_sha": "bc00d575dc2a5e01645851412debc9732ddb043d",
  "summary": "The diff adds the strict-schema-preserving `read_invoice(text)` tolerant reader next to `read_review` and switches exactly the four persisted `checks.json` readers to it; it also adds unit tests covering nested unknown fields, corruption rejection, strict writes and all four readers, plus a repro speaking the regression protocol and the retargeted `test_mcp_tools.py` monkeypatch, all within the scope fence.",
  "findings": [],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "approve"
}
```
