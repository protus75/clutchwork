## Outcome

premise_failed

## Surprises / judgment calls

The existing runner settles an already_satisfied ticket after successful Check without Review or a merge, but the specified PipelineOutcome cannot represent that result. No files were changed or committed.

## Dead ends

Mapping already_satisfied to merged would falsely report a merge, while mapping it to a failure would contradict the existing settlement contract.

## Second problems filed

none

## Resolved engine/model

- provider: codex
- model: gpt-6.3-astra
- spec: implement 2.30

## Predicted vs actual

The contract conflict was identified during initial inspection, within the 20-minute budget.

