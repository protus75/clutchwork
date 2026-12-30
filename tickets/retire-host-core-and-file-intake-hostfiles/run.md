## Outcome

premise_failed

## Surprises / judgment calls

Both verification commands passed with 61 unit tests and 13 integration tests passing, plus 122 integration tests skipped by existing policy. Another 70 unit tests passed and 419 integration tests were skipped. Ruff lint and formatting passed. Shared fixtures retain plain conduct files where existing tests require them. The unfenced gate-count test passed before the change and failed afterward with 11 == 12.

## Dead ends

Removing only the startup refusal would leave the retired gate and module active, so the implementation removes all managed conduct machinery and updates its consumers.

## Second problems filed

- box-001210-92aece26: docs/mcp-server-notes.md:44 still states that hosts require the managed block from clutch host core and is outside the scope fence.

## Resolved engine/model

- provider: codex
- model: gpt-6.3-astra
- spec: implement 2.30

## Predicted vs actual

The ticket expected 20 minutes. Implementation and targeted verification finished within that budget.

