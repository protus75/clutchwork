## Outcome

ok

## Surprises / judgment calls

Exception outcomes count attempts recorded in StateDB, so a failure before the first handoff reports zero recorded attempts.

## Dead ends

Removing failed tasks alone would leave their tickets confirmed and eligible for redispatch, so the fix also routes exceptions through the existing terminal-state persistence path.

## Second problems filed

none

## Resolved engine/model

- provider: codex
- model: gpt-6.3-astra
- spec: implement 2.30

## Predicted vs actual

The retry completed within the 20-minute expected budget.

