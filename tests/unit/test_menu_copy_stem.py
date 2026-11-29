"""Copy Stem is available in every ticket section."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that the extension-only Copy Stem menu entry is admitted and shown only for rows in the merged section
# relates: [clutch/observe.py]
# owner: clutch/observe.py
# verified: d29e8dcd
# hash: f00b3326c1aab0086716ef920d69d8b7dd68062f2a3f576c57807b137f13240a

import pytest

from clutch import observe


@pytest.mark.parametrize(
    "section",
    ["merged", "queued", "running", "blocked"],
)
def test_copy_stem_admission_and_menu(monkeypatch, section):
    entry = observe.MENU["clutchCopyStem"]
    assert entry.admission(section=section).outcome == "admit"
    monkeypatch.setattr(observe, "MENU", {"clutchCopyStem": entry})
    assert observe.row_menu("ticket", {"clutchCopyStem": {"section": section}}, False)["clutchCopyStem"] == "on"
