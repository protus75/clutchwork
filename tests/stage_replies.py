# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Shared builders for scripted requisition, review and implement LLM replies used by stage tests
# relates: [clutch/requisition.py, clutch/artifacts.py, clutch/stages.py, tests/unit/test_stage_replies.py]
# owner: engine
# verified: 82b501a7
# hash: 4a19d6ac2e719b0cf0dd7d2f469668853ba615fcc7b03436ac854dbec871a5f5
import json


def requisition_reply(verdict, findings=None, dependents=None, reason_code=None):
    result = {"verdict": verdict, "summary": "reviewed", "findings": findings or []}
    if verdict == "rma":
        result["reason_code"] = reason_code or "out-of-scope"
    elif reason_code is not None:
        result["reason_code"] = reason_code
    if dependents is not None:
        result["dependents"] = dependents
    return json.dumps(result)


def review_verdict(verdict="approve", findings=None):
    return json.dumps({"verdict": verdict, "summary": "looked", "findings": findings or []})


def implement_reply(outcome: str = "ok", findings: list | None = None) -> str:
    return (
        "```json\n"
        + json.dumps(
            {
                "outcome": outcome,
                "summary": "wrote ok",
                "surprises": "",
                "dead_ends": "none",
                "predicted_vs_actual": "10m predicted, 2m actual",
                "findings": findings or [],
            }
        )
        + "\n```"
    )


def script(*, requisition=None, implement=None, review=None):
    result = []
    for value, builder in ((requisition, requisition_reply), (implement, implement_reply), (review, review_verdict)):
        if value is not None:
            result.append(builder(value) if isinstance(value, str) else value)
    return result
