# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests that check every observe MENU command has a help entry and that the removed ask menu actions are gone.
# relates: [clutch/help.py, clutch/observe.py]
# owner: engine
# verified: 7610a88a
# hash: f6bba3476ff3c17b8ce1aa872e5e47e6f24492fd809d49718c97f1f968909156
from clutch.help import COMMANDS
from clutch.observe import MENU


def test_every_menu_command_has_help():
    assert {entry.command for entry in MENU.values()} <= COMMANDS.keys()


def test_removed_ask_actions_are_absent():
    assert {"clutchAskDiagnose", "clutchAskDrafts", "clutchAskReview"}.isdisjoint(MENU)
