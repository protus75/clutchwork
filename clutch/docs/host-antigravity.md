<!-- clutch:meta
schema: clutch.meta/1.0
kind: guide
purpose: Host guide for installing and signing in to the Antigravity CLI (agy), declaring it in config.yaml, probing it and adding it to routing.
relates: [clutch/providers.py, clutch/config.py, clutch/evidence/antigravity.py]
owner: engine
verified: b9709632
hash: cefcfffb108a436d62d741e0a15086a8b84d6e2a2bb933006c42f923bb1d085b
-->
# Antigravity provider setup

Antigravity CLI (`agy`) is a CLI provider using ambient login. Install it with the installer at https://antigravity.google/cli/install.sh; it installs `agy` to `~/.local/bin/agy`. Ensure that directory is on `PATH`, then run `agy` interactively to sign in. Install the plugin with `clutch host antigravity`; it records the installing shell's `PATH` for the MCP server. Re-run `clutch host antigravity` to refresh the recorded `PATH`.

Run `clutch config update` to list available models. Declare the provider in `config.yaml` without a pnpm package:

```yaml
name: antigravity
kind: cli
models_by_tier: {low: gemini-3.8-flash-low, medium: gemini-4-neon-medium, high: gemini-4-neon-high, max: gemini-4-carbon-high}
limits: {concurrency: 1, est_cost_per_call_usd: 0.25}
```

Run `clutch provider probe antigravity` to check the login and models, then add `antigravity` as a routing candidate. `clutch host core` manages the `AGENTS.md` conduct file used by this provider. The stream reports token usage but no cost, so set `est_cost_per_call_usd` to the desired flat estimate and configure concurrency and token limits for your account.
