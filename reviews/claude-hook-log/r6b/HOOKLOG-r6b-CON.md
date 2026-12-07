# HOOKLOG r6b CON report

- **Reviewer:** CON lens subagent (HOOKLOG r6b verification)
- **Harness and model:** Claude Code subagent, Claude Sonnet 5.5 (claude-sonnet-5-5)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no (one new file, this report; probes ran in `%TEMP%\HOOKLOG-r6b-CON`)
- **Independence:** `same model, fresh context`

Setup facts. Copy from `git archive ed0bbc1`. Repo HEAD was `cc6d461`; `git diff --name-only ed0bbc1..HEAD` listed only `docs/coordination/handoffs/HOOKLOG-r6b-checks.md` and `...-verify-packet.md`, so I continued. `PYTHONPATH` pointed at the copy's `observability`; loaded modules:

```
...\Temp\HOOKLOG-r6b-CON\observability\agentscope_importer\bridge.py
...\Temp\HOOKLOG-r6b-CON\observability\claude_hook_log\__init__.py
```

Own AgentScope server on 127.0.0.1:18881, data dir inside the copy, token only via `AGENTSCOPE_TOKEN` (never printed). Synthetic sessions generated at runtime (n Bash Pre/Post pairs, one turn per 50 calls); no real logs touched. Delivery command for every run: `python -m agentscope_importer deliver <file> --live --producer claude-code --data-dir <fresh> --server http://127.0.0.1:18881`. Packet facts checked: delta is exactly the 5 listed files; 6 new test defs in the delta (matches the checks file's 770 to 776).

## Verification of table rows

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-CON-6-1` | VERIFIED | See below. |

**Probe 1, head, three sizes** (all `verified: true`, `failures: []`, exit 0, `outcome: partial`, `quality: partial`; partial is the settled clean-delivery shape for a synthetic session with no model spans):

```
small   11 spans    upload  7,069 B      wall 1.0 s
5k      4,998 spans upload 2,971,045 B   wall 16.5 s, 15 s, 11 s (three runs); POST timeout=75.3, POST took 6.0 s and 3.4 s
10k     10,000 spans upload 5,950,210 B  wall 36.4 s, 37 s, 26 s (three runs); POST timeout=120.8, POST took 11.4 s and 7.0 s
```

Per-request timeouts from a wrapper around `request_json` (head): POST `timeout=75.33735656738281` (5k) and `120.79580688476562` (10k); every GET `timeout=5`. 9,803 tool pairs gave exactly 10,000 spans, the cap, and was accepted.

**Probe 2, what AgentScope holds** (independent GETs with the server token, not the bridge):

```
10k: import stats spans=10000, run status ok / quality partial, spans held: 10000
5k (old-timeout run below): stats spans=4998, run ok, spans held: 4998
small: stats spans=11, run ok, spans held: 11
```

**Probe 3, the original failure reproduced, then re-delivery.** Same 4,998-span file, forcing the upload timeout back to 5 s (wrapper override on POST only):

```
exit=1 wall=19s
"outcome": "server_unavailable", "reason": "AgentScope transport failed", "upload_bytes": 2971045
POST 18881/api/v1/imports timeout=5 took=15.1s     (3 attempts x 5 s)
```

Server state afterwards: 4,998 spans held, run ok (the report's claim "the import may have completed" is true). Then the same file at head:

```
exit=0 wall=9.9s  "outcome": "already_imported", "already_imported": true, "span_count": 4998, verified
```

Same for the 10k file after its first delivery: `exit=0 wall=27.7s "outcome": "already_imported" ... "verified": true`. The 30 s floor cleared every run; the 5 s timeout was the failure.

**Docs claims against the head** (grep of CONTRACT §9 "Upload timeout" and the README paragraph):

| Claim | Check | Result |
|---|---|---|
| Formula `min(600, 30 + len(body)/65536)` | `_upload_timeout` at `bridge.py:1606`; call at `:1767`; values 0 B = 30.0, 65,536 B = 31.0, 16 MiB = 286.0 | true |
| "16 MiB input cap gives about 286 s" | `validate_artifact` caps the canonical upload at `MAX_BYTES_PER_IMPORT` (16 MiB) | true |
| Readback GETs keep 5 s | all GET timeouts printed `5` | true |
| 5,001 spans = 3.0 MB; 10,000 = 6.1 MB | measured 2.97 MB (4,998) and 5.95 MB (10,000) | true |
| "answered after roughly 15 to 20 s" / "30 to 40 s" | POST alone took 3.4 to 6.0 s and 7.0 to 11.4 s; whole delivery 11 to 16.5 s and 26 to 37 s | imprecise, finding 1 |
| `server_unavailable` can mean the import completed | probe 3 | true |
| upload is retried | probe 3: 15.1 s = 3 x 5 s; hung stub below | true |
| redelivery reports `already_imported`, safe | probe 3 and 10k repeat | true |

## Findings

### 1. The timing sentence in CONTRACT §9 attributes whole-delivery time to the upload

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/agentscope_importer/CONTRACT.md:374-376` at `ed0bbc1`
- **Failing scenario:** the text says a live delivery of 5,001 spans "answered after roughly 15 to 20 s" and 10,000 spans "after roughly 30 to 40 s", in a paragraph about how long the upload POST waits. On this machine the upload POST answered in 3.4 to 6.0 s (5k) and 7.0 to 11.4 s (10k). The 15 to 20 s and 30 to 40 s figures match the whole `deliver` wall time, which also includes local validation, the local ledger write and about 30 readback requests. A reader sizing the timeout from "the server takes 15 to 20 s" over-estimates the server by about 3x. It also hides that at 5k the old 5 s limit fails only when the POST lands above 5 s: one run's POST took 3.4 s, under the old limit.
- **Probe:** `probe.py` wrapper printing each `request_json` call's timeout, start offset and elapsed time (runs above).
- **Output:**

  ```
  n=4900: start+3.3s POST ... POST 18881/api/v1/imports timeout=75.3 took=3.4s   wall=11s
  n=9803: start+7.7s POST ... POST 18881/api/v1/imports timeout=120.8 took=7.0s  wall=26s
  ```

- **Fix suggestion:** say "the whole delivery took roughly X; the upload answer itself took Y" or drop the per-size seconds.

### 2. Docs give the per-attempt wait but not the retry multiple; a hung server now costs 3 x the scaled wait

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/agentscope_importer/CONTRACT.md:370` and `README.md:107` at `ed0bbc1`; `bridge.py:1636` (`attempts=3` default, unchanged)
- **Failing scenario:** "waits `min(600, 30 + ...)` seconds for the answer" reads as the total. A loopback server that accepts and never answers makes a 7 KB delivery take 91 s (was about 15 s with the fixed 5 s). By the same arithmetic a 16 MiB upload against a hung server blocks for 3 x 286 = 858 s (arithmetic, not probed). The retries are documented elsewhere in the paragraph ("The upload is retried") but not tied to the wait.
- **Probe:** a stub that accepts and holds connections, small file, `--live --producer claude-code`.
- **Output:**

  ```
  accepted at +1.7s
  accepted at +31.9s
  accepted at +62.0s
  exit=1 wall=91s   "outcome": "server_unavailable", "reason": "AgentScope transport failed", "upload_bytes": 7069
  ```

- **Fix suggestion:** add "per attempt, up to three attempts" to both paragraphs.

### 3. `request_json` accepts finite timeouts the socket layer cannot take

- **Severity:** Info. **Blocking:** no
- **Where:** `bridge.py:1620-1624` at `ed0bbc1`
- **Failing scenario:** the validation (positive number, not bool, not infinite) passes `1e7`, and `socket.settimeout` raises `OverflowError`, which is not a `BridgeError` and is not caught by the `OSError` handler. Not reachable from the CLI: the only caller passes `_upload_timeout(body)`, at most 600.
- **Probe and output:**

  ```
  1e+300 OverflowError timestamp out of range for platform time_t
  3000000000.0 OverflowError timeout doesn't fit into C timeval
  10000000.0 OverflowError timeout doesn't fit into C timeval
  ```

  Accepted and attempted: `1e-09`, `5`, `5.5`. Rejected with the new message: `0, -1, 0.0, True, False, inf, nan, "5", None, [5]`.
- **Fix suggestion:** none needed; if the keyword is ever exposed, also cap it.

### 4. The 600 s cap cannot be reached

- **Severity:** Info. **Blocking:** no
- **Where:** `bridge.py:1613`, CONTRACT §9
- **Failing scenario:** the cap binds at 37,355,520 bytes, but the upload is held to 16 MiB, so the cap is dead code and the real maximum is about 286 s. The docs state both numbers correctly, so nothing in them is false.
- **Output:** `_upload_timeout(len=16777216)=286.0`, `len=37355520` gives `600`.
- **Fix suggestion:** none.

## Not checked

- Builder done note accuracy: the packet's blindness rule bars reading builder done notes, so the "done-note accuracy" probe was not run.
- Upload larger than 10,000 spans or near 16 MiB: the converter caps at 10,000 spans (about 6 MB), so a 286 s case cannot be produced; 858 s is arithmetic only.
- Timings are from one ARM Windows machine under variable load (POST times varied about 2x between identical runs); the docs' "on one machine" framing is acceptable but not reproducible to the second.
- The full test suite was not re-run (checks file: 776 tests OK).
- A slow-but-answering server (answer between 30 s and the scaled timeout) was not built; the retry and timeout behaviour was shown by the 5 s forced-timeout probe and the hung stub.
- Mid-upload server death and concurrent-retry races (retry POSTs overlapping a still-running first import): in the 5 s probe three overlapping POSTs left one run with 4,998 spans, but I did not test other interleavings.

## Verdict

`CLEAN`. Blocking 0, Medium 0, Low 2, Info 2.
