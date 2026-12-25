# Bug: `clutch view status` fails with `ValidationError` on `Invoice` (`reports.*.duration_s` extra_forbidden)

## Observed Failure

Running `uv run clutch view status` in a host repo (`scribe`) crashes with a Pydantic `ValidationError` when `clutch/retro.py:230` validates a saved invoice JSON against `Invoice`:

```
  File ".../clutch/__main__.py", line 1670, in handle_status
    projection = asyncio.run(_status(checkout))
  File ".../clutch/__main__.py", line 2304, in _status
    await production_evidence(window, checkout)
  File ".../clutch/retro.py", line 230, in production_evidence
    invoice = Invoice.model_validate_json(text)
pydantic_core._pydantic_core.ValidationError: 8 validation errors for Invoice
reports.0.duration_s
  Extra inputs are not permitted [type=extra_forbidden, input_value=1.5257974155247211e-05, input_type=float]
...
reports.7.duration_s
  Extra inputs are not permitted [type=extra_forbidden, input_value=165.74691, input_type=float]
```

## Expected Behavior

`clutch view status` (and `production_evidence` in `clutch/retro.py`) should cleanly load existing invoice JSON files containing `reports[*].duration_s` without failing with `extra_forbidden`.

## Likely Root Cause & Fix Direction

- Either `duration_s: float | None = None` was removed/renamed from the `Invoice` report model while older (or newer) invoice artifacts still serialize `duration_s`, OR `Invoice` / its report sub-model uses `extra="forbid"` without accepting the `duration_s` field emitted by the writer.
- Check the `Invoice` and report models and the code that writes `reports[*].duration_s`, align the schema (and/or preserve backwards compatibility for persisted invoice JSON files), and add a unit test covering `Invoice.model_validate_json` with `reports[*].duration_s`.
