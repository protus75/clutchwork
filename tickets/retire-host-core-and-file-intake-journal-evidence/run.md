## Outcome

premise_failed

## Surprises / judgment calls

Final sequential verification produced 7 passed and 96 skipped, then 69 skipped, then 38 passed and 2 failed. Both scorecard duration failures passed on base 277b71777. Nine additional failures in targeted consumer tests also passed on base. The closed-set assertion passed directly, and the signal scan found both new names but reproduced an existing roadmap_gate mismatch on base. Changed-file lint and formatting passed. Mutation checks exposed the intended incorrect implementations and were restored.

## Dead ends

The scorecard processes Check observations and durations only inside its effect-completion branch, so changing retro alone cannot preserve scorecard results from plain signals.

## Second problems filed

- box-001226-942c1f1d: The existing signal vocabulary scan fails on base because roadmap_gate is listed in SIGNAL_NAMES but absent from the engine signal scan.

## Resolved engine/model

- provider: codex
- model: gpt-6.3-astra
- spec: implement 2.30

## Predicted vs actual

Expected 30 minutes. The in-scope implementation and verification finished within budget.

