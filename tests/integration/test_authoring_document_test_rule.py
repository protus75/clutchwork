# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: test authoring document test rule
# relates: []
# owner: engine
# verified: d7b6b045
# hash: 5291a39615709cf49e338bd8759a089a0173c1c0bd68e38468b312d324755824
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_guide_rejects_standing_document_content_tests():
    text = (ROOT / "clutch/docs/host-authoring.md").read_text()
    section = text.split("## Keeping tickets apart\n", 1)[1].split("\n## ", 1)[0]
    # Removing the new bullet must not pass because unrelated sections mention these words.
    bullet = next(b for b in section.split("\n- ") if "standing test" in b)
    assert all(phrase in bullet for phrase in ("standing test", "plan document", "roadmap parses"))
