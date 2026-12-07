# HOOKLOG r6b SEC report

- **Reviewer:** SEC lens, r6b verification
- **Harness and model:** Claude Code subagent, Claude Sonnet 5.5 (claude-sonnet-5-5)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no (copy under `%TEMP%\HOOKLOG-r6b-SEC` only; the one new file is this report)
- **Independence:** `same model, fresh context`

Scope: fix round 6 delta `0ad64df..ed0bbc1`, `bridge.py` only (`request_json` `timeout` keyword, `_upload_timeout`, the upload POST call). HEAD is `cc6d461`; `git diff --name-only ed0bbc1..HEAD` lists only the two r6b review files, so the frozen head holds.

Source under test: copy from `git archive ed0bbc1`, run with `python -I -B` and the copy on `sys.path`. Probe output: `loaded from C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r6b-SEC\observability\agentscope_importer\bridge.py`.

Probe server: my own Python stub on `127.0.0.1:18882` (hang / trickle / 20 MiB body / 503 / 400 routes). No real AgentScope server started. For the slow probes I passed `timeout=1` straight to `request_json` (same code path as the scaled value) instead of waiting minutes. Formula values below are computed, not waited out.

## Verification of table rows

None owned by SEC in this verification (CON-6-1 is CON, TST-6-1 is TST). Settled SEC rows were not re-probed beyond the delta.

## Findings

### 1. Retry loop multiplies the scaled upload timeout and resends the whole upload

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/agentscope_importer/bridge.py:1617-1655` (retry loop) with `:1606-1614` (`_upload_timeout`) and `:1764-1768`, at `ed0bbc1`
- **Failing scenario:** a loopback server that accepts the upload and never answers. `request_json` keeps `attempts=3` and retries a transport failure, so a 16 MiB upload waits 3 x 286 s = 858 s (3 x 600 s = 1800 s at the cap, reachable only by a body of 19 MiB or more, which the 16 MiB input cap should prevent) and sends the full body three times. Before the fix the same server held the CLI 15 s.
- **Probe:** formula and a never-answering route with `timeout=1`, `attempts=3`.
- **Output:**

  ```
  formula: {0: 30.0, 65536: 31.0, 1048576: 46.0, 16777216: 286.0, 104857600: 600, 1073741824: 600}
  worst case 3 attempts at 16MiB: 858.0 s; at cap: 1800 s; before fix: 15 s
  hang timeout=1 attempts=3          3.0s hits=3 -> BridgeError 'AgentScope transport failed'
  ```

- **Fix suggestion:** pass `attempts=1` to the upload POST (a retry after a timeout cannot help and the F-4 follow-up already covers checking the predicted import id), or divide the budget across attempts. The server is user-chosen and loopback, so this is a bounded local stall, not a remote exposure.

### 2. The timeout is per socket operation, not a deadline: a slow-drip server holds the call indefinitely

- **Severity:** Low. **Blocking:** no
- **Where:** `bridge.py:1639-1643` (`opener.open(..., timeout=timeout)`, then `response.read(MAX_RESPONSE_BYTES + 1)`), at `ed0bbc1`
- **Failing scenario:** a server that answers 200 and then sends one byte just under each timeout. Each `recv` resets the clock, so the read lasts up to 16 MiB x (timeout - e). The idle window the attacker may use per byte grew from 5 s to 30-600 s for the upload response. The behaviour existed before (5 s per op); the delta enlarges it.
- **Probe:** trickle route sends a byte every 0.4 s for 16 s, `timeout=1`.
- **Output:**

  ```
  trickle timeout=1 (16s total drip)   16.2s hits=1 -> returned '(200, [])'
  ```

  (16.2 s total with a 1 s timeout: the timeout did not bound the call.)
- **Fix suggestion:** track a monotonic deadline across `read` chunks, or read in bounded chunks and compare elapsed time. Fine to leave as a follow-up since the endpoint is loopback and operator-chosen.

### 3. `timeout=1e308` or an int above float range escapes as an uncaught `OverflowError`

- **Severity:** Info. **Blocking:** no
- **Where:** `bridge.py:1620-1624` (validation accepts any finite positive number), at `ed0bbc1`
- **Failing scenario:** `request_json(url, timeout=1e308)` raises `OverflowError` out of `opener.open` (not an `OSError`, so not mapped to `BridgeError`). Not reachable: the only caller passes `min(600, ...)`, and no CLI flag or config sets the keyword.
- **Probe:** loop over bad values with `attempts=1`.
- **Output:**

  ```
  timeout=1e+308 UNCAUGHT OverflowError: timestamp out of range for platform time_t
  timeout=10000...0 UNCAUGHT OverflowError: timestamp too large to convert to C _PyTime_t
  timeout=0 / -1 / True / False / nan / inf / '5' / None -> BridgeError request timeout must be a positive number of seconds
  ```

- **Fix suggestion:** none needed now; cap the validated value (for example `<= 3600`) if a caller ever takes it from input.

## Attack results with no finding

- **Huge response body:** a 20 MiB 200 reply is refused by the existing cap: `AgentScope response exceeds the configured limit` in 0.1 s. Unchanged by the delta.
- **Retry on 5xx:** `/503` returned `AgentScope server is unavailable` after 3 tries (route hit counter reached 4 including one earlier tiny-timeout probe); unchanged, short.
- **Error text echo:** a 400 whose body carries a marker returned `AgentScope rejected the request (HTTP 400)`; the marker did not appear. The new validation message is a constant string; no input, token or URL is echoed. No new error text in the delta echoes input.
- **Token handling:** the new keyword does not touch header or token code; the `\r`/`\n` token check and no-proxy, no-redirect opener are unchanged.
- **Dangerous patterns:** the `bridge.py` delta contains no `eval`, `exec`, deserialization, secret-shaped literal, new URL or string-built SQL (read of the full diff, 20 added lines).
- **Bypass:** the scaled timeout is applied to the one POST only; readback GETs stay at 5 s (probe of the call sites at `bridge.py:1689, 1730, 1770, 1776` shows no `timeout=` argument).

## Mutation probes on touched controls

Each in my copy, running only `tests.test_agentscope_bridge` (baseline: `OK (skipped=2)`):

| Mutant | Result |
|---|---|
| drop the positive / infinity check | FAILED (6): `test_request_json_refuses_a_bad_timeout_before_any_request` (timeout=0, -1, -0.5, nan, ...) |
| cap `min(600, ...)` to `min(60000, ...)` | FAILED (1): `test_upload_timeout_formula_floor_scale_and_cap` |
| upload POST given a fixed `10**6` instead of `_upload_timeout(body)` | FAILED (2): `test_upload_post_gets_the_floor_timeout_for_a_small_body_and_gets_stay_at_5`, `test_upload_post_timeout_scales_with_a_large_body` |
| allow `bool` as a timeout | FAILED (2): `test_request_json_refuses_a_bad_timeout_before_any_request` (timeout=True) |

All four killed; the file was restored and diffed identical to the original afterward.

## Not checked

- A real AgentScope server was not started; the stalls above use a stub, so the actual server's behaviour on a 16 MiB upload was not exercised (CON owns that).
- An end-to-end `_deliver_document` run against the stub: the call-site timeout is shown by the mutation tests and source read, not by delivering a full document.
- The full 286 s / 858 s waits were not run; values are computed from the formula and the per-attempt behaviour was shown with `timeout=1`.
- Windows socket behaviour for timeouts above about 2^31 ms: unreachable under the 600 s cap.

## Verdict

`CLEAN`

Blocking 0, Medium 0, Low 2, Info 1.
