<!-- clutch:meta
schema: clutch.meta/1.0
kind: guide
purpose: Host guide to training data: turning capture on, fixed exclusions, `training export` kinds and flags, how `training eval` scores agreement, provider terms and privacy
relates: [clutch/config.py, clutch/docs/host-contract.md, clutch/docs/host-running.md, clutch/training.py]
owner: engine
verified: 24f6b5f6
hash: 02c8e780c835898de171775b8557513c914e6d166e06258798115c88894c57ce
-->
# Training data export and evaluation

## Retrieval first

Past tickets, decisions in `run.md`, and review findings are the cheapest win. Use the project index for retrieval first; tune a model only after retrieval stops being enough.

## Enable it

Set `training_data: {enabled: true, exclude: [...]}` in `config.yaml`, replacing the example list with paths to exclude. Only attempts after enabling it carry a diff. When disabled, `clutch training export` and `clutch training eval` refuse and tell you to set `training_data.enabled: true`; only later attempts carry a diff. See the [host contract](host-contract.md) for the field inventory.

## What is excluded

The fixed always-excluded globs are `.env*`, `*.pem`, `*.key`, and `id_*`; `exclude` only adds to them. The canonical list is `_TRAINING_EXCLUDE` in [config.py](../config.py). Export drops a record that fails its scrub instead of partly writing it, and counts the drop.

## Export

Run `clutch training export --out DIR`. The kinds are `implement`, `preference`, `review`, `diagnosis`, `ticket`, `conflict`, and `triage`. Use `--require-records` to exit 2 after writing the report and files if any requested kind has no records. Use `--since` to filter by date, `--holdout PCT` to split by ticket and write the held-out stems, and `--no-trajectory` to omit implement trajectories. Run `clutch index build` first to add `file_purposes` to implement records for indexed changed files; a missing or stale index may omit the field. Triage labels reflect operator overrides. For an `author` verdict resolved as `ticket`, export follows the resolution link in the project's `state.duckdb` records. A merged ticket gets `merged`, a rejected ticket gets `negative`, and all other states get `neutral`. If the state is unavailable, the label is `neutral` unless first-parent Git history shows the ticket merged. Ticket records carry `authored_by` (`human` or `author`) so you can filter them. See the [host run guide](host-running.md) for the verb row.

## Evaluate a review route

Run `clutch training eval --route medium/review --holdout FILE` or `clutch training eval --route medium/triage --holdout FILE` with the `holdout.txt` from export. Both routes accept tiers `low`, `medium`, `high` and `max`. Eval rebuilds records for the held-out stems and sends each eligible prompt to the selected route.

- **Review** labels logic, acceptance, scope or leak findings as negative and other records as neutral. A `snag` agrees with a negative label. An `approve` or `rma` agrees with a neutral label.
- **Triage** requires the stem `triage` in the holdout file. Eval reads Box resolutions and project ticket states as export does. It skips `neutral` records and invalid recorded verdicts. A reply of `author`, `tombstone` or `declined` agrees when it matches the recorded verdict on a `merged` label or differs on a `negative` label.

Eval prints total, agree, disagree, unparsed and agreement to stdout. Agreement divides agreements by all replayed prompts, including replies without a valid JSON verdict. With no prompts, agreement is zero. Eval exits 2 if no held-out record received a valid verdict. It writes no journal, evidence records, engine log or `state.duckdb` changes.

## Google Drive backup

1. Run `clutch backup install` to install rclone-bin and print its version.
2. Run `clutch backup setup` in a terminal. Enter your Google Cloud Desktop OAuth client ID and secret and finish sign-in in the browser. The secret and token belong only in the private rclone config (mode 0600), outside the checkout. The default is `$XDG_CONFIG_HOME/clutch/rclone.conf` or `~/.config/clutch/rclone.conf`.
3. Run `clutch backup probe` to check the version, config and folder access. Both setup and probe accept `--remote` and `--rclone-config`. Set `backup.remote` (default `gdrive:clutch-training`) and `backup.rclone_config` in the host config for persistent overrides.
4. With training enabled, preview all seven scrubbed record kinds with `clutch backup run --dry-run`. This reads the index without uploading or saving backup state. Run `clutch backup run` to append new records. The data directory defaults to `$XDG_DATA_HOME/clutch` or `~/.local/share/clutch`. Use `--data-dir PATH` to select another directory containing `evidence/`.

Under the remote root, the project folder defaults to the checkout name plus an eight-character origin hash. Without an origin it uses the registered slug and ID prefix when available, otherwise the checkout name. Set `backup.project` to choose a shared folder. Each clone appends JSONL batches to `<project>/clones/<clone-id>/records/` before writing matching key lists to `index/`. Re-exporting with extra fields leaves existing keys unchanged.

The `drive.file` scope limits visibility to files created by the OAuth client. Changing clients requires a full re-upload. After switching clients or destinations, remove the affected local `index-cache.txt` under `<data-dir>/backup/<project>/clones/<checkout-hash>/` to rebuild it from the new remote.

Add `--evidence` only if the entire selected store can be shared. This copies stored blobs to `<project>/evidence/blobs/<sha256>` and call files to `<project>/evidence/clones/<clone-id>/calls/`. Existing files are skipped. Text blobs receive configured secret redaction at capture. Raw evidence bypasses export exclusions and may contain sensitive data.

## Provider terms

Model outputs come from third-party providers whose terms may restrict training other models on them. Check each provider's terms before training. Export prints the [provider-terms notice](../training.py) every run; clutch does not decide for the host.

## Privacy

Exports go to the directory you choose. Only an explicit backup run uploads training data. Clutch does not train a model. Redaction beyond configured secrets is best effort. If you handle regulated data, keep `enabled: false` or exclude those paths.
