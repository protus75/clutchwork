---
id: declined-box-001231-c52384af
kind: declined
link: box-001231-c52384af
reopen_after_days: 30
---
The lift-retire Implement run, which ended ok, reports that the provider cooldown failover integration tests would fail at preflight if they ran, because their fixture sets no CODEX_KEY. Those tests are skipped today. The report gives no failure output, names no engine code path and describes no harm to a run.

This is a test-only problem in tests that are currently skipped. It shows no reachable wrong runtime behavior: preflight failing when a required provider key is missing is the intended fail-closed behavior, and the gap is in the fixture setup, not in the engine. Registry record declined-box-001229-0761ea7c already declined a related report from the same run about these skipped cooldown failover tests, and this one adds no runtime harm. Reopen if a ticket re-enables tests/integration/test_provider_cooldown_failover.py and its Check fails at preflight on the missing key, or if a non-test run shows preflight wrongly asking for CODEX_KEY when no configured route uses codex.

- message class suggestion, origin retire-host-core-and-file-intake-lift-retire, stage implement, outcome ok
- message says the affected cooldown tests are skipped
- declined-box-001229-0761ea7c: the same run reported that skipped tests/integration/test_provider_cooldown_failover.py still expects old artifacts; declined
- provider-cooldown-failover and preflight-child-env are merged; no open ticket covers re-enabling these tests
- no failure output, engine code path or harmed run given

Message: box-001231-c52384af
