## Outcome

ok

## Surprises / judgment calls

collect_stats already preserves every in-window invoice, so no collector change was needed; its behavior is regression-tested. Four existing integration tests remain skipped under repository disk-I/O policy.

## Dead ends

Rejected attempt-minus-implement as gate time because it includes other work; check and merge samples are summed per attempt instead.

## Second problems filed

none

## Resolved engine/model

- provider: codex
- model: gpt-6.1-sol
- spec: implement 2.29

## Predicted vs actual

Within the expected 30-minute budget.

