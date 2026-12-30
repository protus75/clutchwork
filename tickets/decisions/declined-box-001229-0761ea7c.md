---
id: declined-box-001229-0761ea7c
kind: declined
link: box-001229-0761ea7c
reopen_after_days: 30
---
The lift-retire Implement run, which ended ok, noted that two integration test modules outside its fence, tests/integration/test_provider_cooldown_failover.py and tests/integration/test_daemon_composition.py, still expect harvest artifacts under the main checkout's tickets/<stem>/ directory. Lift-retire stopped writing those files there. Both modules are currently skipped.

This is a test-only staleness note. The two modules are skipped, so they cannot fail a gate or mislead a run, and the message names no engine code path that behaves wrongly at runtime. The runtime side of the same retirement, where `_prior_findings` reads review.md and checks.json from main, is already covered by the open ticket prior-findings-from-journal. Declined record declined-box-001228-53e79898 already declined the matching harness-module note. Reopen if either module is un-skipped and fails for this reason, or if a run shows engine behavior that depends on these tests.

- message: both named test modules are described as skipped and unfenced; outcome ok; no failure or harm cited
- open ticket prior-findings-from-journal covers the runtime reader of retired main-checkout artifacts
- declined-box-001228-53e79898 declined the same class of stale artifact reads in tests/harness/shakeout modules

Message: box-001229-0761ea7c
