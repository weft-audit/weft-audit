# Codex #56316 regression reproduction on 0.180.0

This directory contains a **local, reproducible regression test** for [openai/codex#56316](https://github.com/openai/codex/issues/56316), where a `SessionStart(source="compact")` hook can be lost when `codex app-server` restarts before the next continuation.

## What was actually tested

- Official npm package: `@openai/codex@0.180.0-darwin-arm64`
- CLI output: `codex-cli 0.180.0`
- macOS arm64, disposable `HOME` and `CODEX_HOME`
- Local `127.0.0.1` Responses-compatible fixture only
- No real model, account, API key, network service, or production workspace
- Hook trust was written through the official isolated `config/batchWrite` method and verified with `hooks/list`
- 11 lifecycle scenarios were run once in the isolated environment

The package's npm `dist.integrity` matched the downloaded archive. The extracted binary's macOS `codesign --verify` check reported an invalid signature, so the result should be treated as an integrity-verified package test with a provenance caveat.

## Observed result

The same failure pattern remained in 0.180.0 as in the earlier 0.179.0 reproduction.

| Scenario | First continuation after the relevant lifecycle | Hook marker | Result |
| --- | --- | ---: | --- |
| `same` | after one compaction | 1 | delivered |
| `between` | after restart between compaction and continuation | 0 | **lost** |
| `before` | restart before compaction | 1 | delivered |
| `after` | restart after continuation | 1 | delivered |
| `plain` | no compaction | 0 | not applicable |
| `hot` | same-process rejoin | 1 | delivered |
| `quick` | quick same-process rejoin | 1 | delivered |
| `wait` | delayed same-process rejoin | 1 | delivered |
| `double_restart` | after two compactions and restart | 0 | **lost** |
| `cold` | after unload and later recovery | 0 | **lost on first recovery** |
| `double` | after two compactions | 2 | delivered twice |

The `cold` scenario delivered the marker on its later second compaction, which does not repair the first recovered continuation.

## Reproduce

The harness is intentionally local-only. It starts a local HTTP fixture, runs the official CLI with an isolated home, drives the app-server JSON-RPC lifecycle, and inspects the native rollout after exit.

```sh
TMP_ROOT="$(mktemp -d)"
python3 -I -B -S repro/local_probe.py \
  "$TMP_ROOT" \
  /path/to/codex \
  same between before after plain hot quick wait double_restart cold double
```

The fixture must contain the reviewed hook definition from `repro/example-hook.json` in the disposable `CODEX_HOME` before running the probe. The probe does not call a real model endpoint.

## Interpretation

This is evidence that the issue is still reproducible in the tested 0.180.0 stable package under the stated local fixture. It is not a claim about every client, model, operating system, or production deployment. It is also not a patch. A second independent 0.180.0 run was not performed under the one-time isolated execution authorization, so this artifact does not claim a frequency estimate.
