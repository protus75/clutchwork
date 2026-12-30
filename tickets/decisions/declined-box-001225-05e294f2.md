---
id: declined-box-001225-05e294f2
kind: declined
link: box-001225-05e294f2
reopen_after_days: 30
---
A note from the retire-host-core-and-file-intake-lift Implement run, which ended ok, says the retro and stats projections still read Check invoices committed to main, so new runs would need some other source for that evidence. On current main both projections already read invoices from the journal's `check_invoice` signal, and Check still writes that signal.

The premise does not match current main. clutch/retro.py:223-229 and clutch/stats.py:206 and 398-402 build invoices only from journal SIGNAL events where signal == "check_invoice". clutch/stages.py:1895 still appends that signal on every Check, so retro and stats get invoice evidence for new runs without any committed file. The only stale part found is the docstring on clutch/stats.py line 1, which still says "committed invoices". That wording does not change runtime behavior. The note also names no failing retro or stats output and no harmed run. Reopen if a retro receipt or stats report is shown to leave out Check data for runs whose journal contains check_invoice signals, or if Check stops journaling that signal.

- clutch/retro.py:223-232 reads invoices from journal check_invoice SIGNAL events via read_invoice(json.dumps(event.body["invoice"]))
- clutch/stats.py:206 and 398-402 read check_invoice SIGNAL bodies from the journal within the window
- clutch/stages.py:1895 still appends the check_invoice signal with the full invoice body
- clutch/stats.py:1 docstring still says 'committed invoices': wording only, no behavior impact
- The message names no failing retro or stats output and no harmed run

Message: box-001225-05e294f2
