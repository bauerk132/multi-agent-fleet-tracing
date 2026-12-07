# HOOKLOG follow-ups (F-3 / F-4 / F-5): independent G1 and scoped review

- **Final verdict: PASS** at `d2d7396e65053cdaecb483002d1a3a18712d3364` (round 2, §7). All four P3 findings are closed.
- **Round 1 verdict: PASS WITH FOLLOW-UPS** at `fad2986`. No blocking findings. Four P3 advisory findings (§5), none of which changes behavior.
- **Candidate:** `codex/hooklog-followups`, local in `C:/Users/kbaue/.codex/worktrees/hooklog-followups/multi-agent-fleet-tracing`
- **Range:** base `229616fcbff169c95459469e6b427e27f483c0a8` .. HEAD `fad2986d5922f99bfb16ee6cb1156680708ab5db`, tree `df042e12356dc7932859c3dd194754c389b02173`
- **Handoff:** `hof_01M98J4EGDYWQYQ6T8` (Codex → claude-desktop). Original: `hof_01M98DWSQ3870YPKXY`.
- **Reviewer:** claude-desktop (Opus 5.5, high effort), 2026-12-07. Builder was Codex (GPT-6.1 Terra Medium per its report), so the reviewer is a different agent.
- **Inputs:** `C:/Users/kbaue/Documents/Codex/2026-12-07/hof-01m98dwsq3870ypkxy/outputs/hooklog-b1-plan.md` (B1 plan) and `.../hooklog-followups-hand-back.md` (Codex report). I treated Codex's test counts as claims to check, not as evidence.

## 1. Pin check

| Check | Result |
|---|---|
| `git rev-parse HEAD` | `fad2986d5922f99bfb16ee6cb1156680708ab5db`, exact match |
| `git rev-parse HEAD^{tree}` | `df042e12356dc7932859c3dd194754c389b02173`, exact match |
| Branch | `codex/hooklog-followups` |
| Base is ancestor; commit count | yes; 24 |
| `git status --porcelain --untracked-files=all` (before and after review) | only `?? observability/Python/_cache/last_welcome.txt` |
| `git diff --check base HEAD` | clean |
| Files changed | 11. Exactly the plan's B2/B3/B4 ownership set (§4 below) |

The review was read-only on the candidate: no edits, commits, rebase, push or merge. All test runs used a `git archive` export of the pinned commit in scratch. The candidate worktree was not used for testing.

Tool note: the commit log was read with GitKraken `git_log_or_diff`. For tree hash, ancestry, `--check`, per-file diffs and `git archive` I fell back to Bash `git`, because the GitKraken tools have no path filter and no rev-parse.

## 2. Independent G1 (native Windows, synthetic loopback only)

Environment: Windows 11 ARM64, Python 3.12.10 (arm64), `-B`, `AGENTSCOPE_SRC=C:/Users/kbaue/Claude Code/agentscope`. The export sat at `%LOCALAPPDATA%\Temp\claude\s\419693148462\scratchpad\g1`, an ordinary Windows path. No sandbox and no port wrapper. I checked the test servers first: every stub binds `127.0.0.1` on port 0 (`tests/test_claude_hook_log_delivery.py:138`). The receiver's `0.0.0.0` cases are refusal tests with the server class patched out (`tests/test_receiver.py:306-320`). No real logs, transcripts or credentials were used, and no external network.

| Run | Command (from `observability/`) | Result |
|---|---|---|
| Targeted (once) | `python -B -m unittest -v tests.test_agentscope_bridge tests.test_agentscope_bridge_live tests.test_claude_hook_log tests.test_claude_hook_log_delivery tests.test_agentscope_bridge_real_exporter` | `Ran 356 tests in 12.542s`, `OK`, exit 0, **no skips** |
| Full (once) | `python -B -m unittest discover -s tests -t .` | `Ran 796 tests in 126.177s`, `OK (skipped=1)`, exit 0 |
| Full, verbose (diagnostic, only to name the skip) | same with `-v` | `OK (skipped=1)`. The skip is `test_fleet_trace.FleetTraceTestCase.test_signal_handlers_flush_on_sigterm` (POSIX-only, pre-existing) |

- These counts match Codex's native numbers (356 / 796 with 1 skip). The full suite grew from the 776-test baseline by +20 tests. That equals the new test methods in the diff.
- **WinError 10013 does not reproduce natively.** None of the runs produced any 10013. Codex's archived failures (62 failures and 47 errors in the full suite, 2 in targeted) came from the sandbox socket restriction, not from the candidate.
- stderr carried one `ConnectionResetError: [WinError 10054]` traceback from `observability/receiver.py:178` (`handle_one_request`). It comes from a receiver test that resets its own connection on purpose. `receiver.py` is outside the diff, and the B0 baseline records the same "socket reset diagnostic". This is not a failure.

### Mutation checks I added (disposable scratch copy, restored byte-identical with `cmp`)

Codex reported no production-mutation evidence for two rows. Both mutations are harmless in a scratch copy, so I ran them:

| Row | Mutation | Result |
|---|---|---|
| TST-6-6 (F-3) | `bridge.py:2134` `if live and producer != "claude-code"` → `if producer != "claude-code"`. This is the mutation the plan named. It makes the gate stricter, so the "do not weaken a security control" reason for skipping it does not apply. | Killed: `ERROR test_synthetic_only_accepts_hook_log_with_copilot_producer`, `BridgeError: hook-log spans are accepted only with producer claude-code`. Restored: OK |
| TST-6-8 | `claude_hook_log/cli.py:71` `except OSError:` → `except FileNotFoundError:` (the plan's isolated-copy mutation) | Killed: `FAIL test_directory_and_denied_input_are_unreadable`, `{'error': 'internal_error'} != {'error': 'input_unreadable'}`. Restored: OK |

Both rows now have sensitivity evidence. The only approved proof exception still open is the SEC-6-1 original malformed shape, which was deliberately not reproduced. The classification rule covers it.

## 3. 25-row table (27 entries; TST-6-6 and SEC-6b-1 each have an F-3/F-4 and an F-5 entry)

Status key: **V** = I read the code or doc change against the plan and the owning source, and its tests pass in G1. **V+M** = V plus a mutation kill (mine or Codex's B3 log).

| # | Row | Kind | Commit | Files (under `observability/` unless noted) | Test or doc evidence | Status |
|---|---|---|---|---|---|---|
| 1 | CON-6-5 | F-4 | `1ab4ae1` | `claude_hook_log/convert.py:500`, `tests/test_claude_hook_log.py` | `PairedAgentTiming.test_subagent_stop_before_start_clamps_span_and_direct_turn`, `.test_ordinary_and_missing_endpoints` | V. The clamp is `max(start, stop)` only when both endpoints exist. `ts_ns` is always a non-negative int (`convert.py:164`), so `max` is safe |
| 2 | SEC-6-1 | F-4 | `7db71b0` | `agentscope_importer/bridge.py:2139-2142`, `tests/test_agentscope_bridge_live.py` | `test_unreadable_live_copilot_snapshot_refused_before_ledger_rows` (`import_bytes` and `_deliver_document` not called, every `ledger.counts` value is 0); `test_live_copilot_jsonl_classification_controls` (real parser: unreadable only → rejected with 0 rows; mixed → delivered; metric-only → existing no-document receipt) | V |
| 3 | TST-6-7 | F-4 | `3ef30c4` | `bridge.py:1086,1126`, `importer.py:579,602`, both test files | `test_decoder_recursion_fallback_keeps_other_lines_readable` (whole and line subtests), `test_decoder_recursion_is_one_unreadable_converter_line` | V |
| 4 | TST-6-8 | F-4 (test-only) | `5fd9990` | `tests/test_claude_hook_log.py` | `CliRefusals.test_directory_and_denied_input_are_unreadable` | V+M (mine) |
| 5 | SEC-6b-1 | F-4 | `732251d` | `bridge.py:1835-1862,1873,1891-1892`, `tests/test_agentscope_bridge.py` | `test_upload_transport_failure_checks_predicted_id_without_reposting`, `test_upload_transport_recovery_retains_failure_when_import_is_missing`, `test_recovery_and_definite_http_failure_classifications` (7 scenarios) | V (two P3 test gaps: F1, F2) |
| 6 | SEC-6b-2 | F-4 | `234a396` | `bridge.py:1588-1663,1707-1714`, `tests/test_agentscope_bridge.py` | `test_request_deadline_is_shared_across_response_reads` (fake clock and socket: headers alone, headers plus body, Content-Length and chunked controls, fresh retry budget, socket closed). Real-socket path also exercised by the delivery tests' loopback stubs through `_opener()` | V (P3 nit: F3) |
| 7 | TST-5-2 | F-3 | `89a4748` | `tests/test_claude_hook_log.py` | `Status.test_rollup_rules` + `error.type == "Cancelled"` | V+M (Codex B3) |
| 8 | TST-5-3 | F-3 | `1a37171` | same | `Status.test_turn_ordinals_use_earliest_tool_event_and_prompt_tie_break` | V+M (Codex B3, both mutants) |
| 9 | TST-5-4 | F-3 | `01cda5f` | same | `Pairing.test_tool_without_duration_clamps_to_post_and_uses_pre_agent` | V+M (Codex B3, both mutants) |
| 10 | SEC-5-1 | F-3 | `285f6f1` | same | `CliRefusals.test_dangling_output_path_is_refused_at_both_checks`. Both `lexists` checks observed, no `os.replace`, no `.tmp` left. The temp suffix is really `.tmp` (`cli.py:90`), so the cleanup assertion has teeth | V (in-process double, as approved) |
| 11 | SEC-6-2 | F-3 | `332cbea` | same | `BoundaryCaps.test_agent_type_is_checked_before_composed_role` | V (predicate double, as approved) |
| 12 | TST-6-2 | F-3 | `fc41821` | same | `Pairing.test_fractional_duration_rounds_to_nearest_nanosecond` | V+M (Codex B3) |
| 13 | TST-6-3 | F-3 | `17d9d60` | same | `Duplicates.test_conflicting_duplicate_selects_earlier_timestamp_before_text` (asserts the sort-key precondition) | V+M (Codex B3) |
| 14 | TST-6-6 | F-3 | `92d5026` | `tests/test_claude_hook_log_delivery.py` | `HookLogProducerGate.test_synthetic_only_accepts_hook_log_with_copilot_producer` | V+M (mine) |
| 15 | TST-6b-2 | F-3 | `39123f7` | `tests/test_agentscope_bridge_live.py` | `test_jsonl_blank_lines_are_not_counted_as_unreadable` | V+M (Codex B3) |
| 16 | TST-6b-3 | F-3 | `925e72b` | `tests/test_agentscope_bridge.py` | `_upload_timeout(b"x" * 98304) == 31.5` | V+M (Codex B3, `//` and `int()`) |
| 17 | TST-7b-1 | F-3 | `e48d5f4` | `tests/test_agentscope_bridge_live.py` | NBSP-suffixed parity row + `test_gate_decodes_normalized_suffixed_line` (decoder spy) | V+M (Codex B3, parse mutant) |
| 18 | CON-6-2 | F-5 | `67511e1` | `reviews/claude-hook-log/SPEC.md` | Status line and §5.3 growth notes match the importer's duplicate/conflict branches | V (P3 nit: F4) |
| 19 | CON-6-3 | F-5 | `9af43f6` | `SPEC.md`, `agentscope_importer/CONTRACT.md` | Caller-graph withdrawal wording, including feeding edges | V |
| 20 | CON-6-4 | F-5 | `de098db` | `CONTRACT.md`, `claude_hook_log/README.md` | Reciprocal ambiguity, `general-purpose` default, and self-candidate rule. The last matches `convert.py:253` ("A call made by agent X is never a candidate for X's own Start"). Composed-role fallback at 120–128 chars | V |
| 21 | TST-6-6 | F-5 | `a07892c` | `CONTRACT.md`, `agentscope_importer/README.md` | Live gate requires `--producer claude-code`; synthetic-only may use `copilot` (proved by row 14) | V |
| 22 | APP-6-1 | F-5 | `a07892c` | same | "before any ledger rows are written or any upload", plus the note on CLI schema initialization | V |
| 23 | ZOO-6-1 | F-5 | `82f0d4d` | `CONTRACT.md` | Per-identity notes, none for new spans. The c3b example names the Agent tool, and the 3 changed spans match `reviews/claude-hook-log/r6/HOOKLOG-r6-ZOO.md:35,77` | V |
| 24 | ZOO-6-2 | F-5 | `82f0d4d` | `CONTRACT.md` | c6 two conflicts (tool and turn) and c5 one conflict (subagent → `parent-ambiguous`), matching `HOOKLOG-r6-ZOO.md:91-92` | V |
| 25 | ZOO-6-3 | F-5 | `56996f5` | `claude_hook_log/README.md` | Operator confirmation of session end and settled async logging; defer if unsure; no session-end signal from file dates | V |
| 26 | SEC-6b-1 | F-5 | `fad2986` | `CONTRACT.md`, `agentscope_importer/README.md` | One POST with a multipart-inclusive deadline, one predicted-report GET, `already_imported` only after full verification, separate GET budgets. Matches the code at `bridge.py:1835-1862` | V |
| 27 | CON-6b-1 | F-5 | `fad2986` | `CONTRACT.md` | 4,998 spans / 2.97 MB: POST 3.4–6.0 s, command 11–16.5 s. 10,000 / 5.95 MB: POST 7.0–11.4 s, end to end 26–37 s. Exact match to `reviews/claude-hook-log/r6b/HOOKLOG-r6b-CON.md:29-30`. Labelled "prior measurements on one machine" | V |

All 25 unique rows map to commits whose subjects carry the row IDs. Each commit touches only the files its plan stage owns.

## 4. Boundary behaviors the plan required

**One upload attempt and exact predicted import-state readback (decision 1).**
- `_deliver_document` sends the POST with `attempts=1` (`bridge.py:1841`).
- Only `_TransportFailure` triggers recovery. That is raised solely from the I/O/timeout branch of `request_json` (`bridge.py:1740-1741`). A definite HTTP status goes through the `HTTPError` branch and is never recovered. The test checks this for POST 400 → `rejected` and 500 → `server_unavailable`, each with exactly one call.
- Recovery is a single GET to `/api/v1/imports/{predicted import_id}` (`:1844-1848`, `attempts=1`). The test asserts it is call #2 and that it hits the exact predicted path.
- How the lookup outcomes are classified, from reading `request_json:1721-1734` and `:1849-1852`:
  - 404 → `rejected` → the original `server_unavailable` is re-raised.
  - Transport failure or 5xx → `server_unavailable` → the original is re-raised.
  - 401 → `authentication_failed` propagates.
  - Invalid or oversized JSON → `readback_failed` propagates.
  - A bad persisted identity or span → `readback_failed` from `_validate_report` or `verify_readback`.
- On recovery the persisted report is validated once without the POST-status/replay check (`status=None`, `:1855`). It is then the authoritative report for run, summary and span readback. `verify_readback` gets `persisted_report=None` (`:1873`), so the report is never compared with itself.
- Recovery reports outcome `already_imported`, `already_imported: true`, `verified: true`. Its scope text drops the "POST" claim (`:1891-1892`).

**Bounded response deadline (decision 2).**
- The deadline is set once per attempt, as `time.monotonic() + timeout` (`:1707`).
- That one deadline drives three things:
  - connect: `_DeadlineConnection.connect` sets `self.timeout` to the time remaining.
  - send: `.send` calls `settimeout(remaining)` before `sendall`.
  - every raw response read: `_DeadlineReader.readinto` sets the timeout before each read and checks again after it. This covers stdlib status-line, header and chunk parsing as well as the body.
- After the capped `read`, `request_json` checks the deadline once more (`:1714`). Each GET retry gets a new deadline.
- `build_opener` drops the default `HTTPHandler` because `_DeadlineHTTPHandler` subclasses it. Proxy and redirect handling are unchanged.
- The response byte cap is unchanged (`MAX_RESPONSE_BYTES + 1` read, `:1713`).

**Wholly unreadable live Copilot JSONL rejected before any ledger rows (decision 4).**
- The check at `bridge.py:2139-2142` runs after `_parse_source_snapshot` and before `import_bytes` at `:2160`, which is the bridge's only ledger write.
- It keys on the pre-normalization decoded-record count. `records_total` is incremented by `len(records)` in `_normalize_live_records` (`:700`), so readable metric/log-only and mixed snapshots keep their existing handling.
- `BridgeError` defaults to outcome `rejected` (`:121`).
- Tests assert `ledger.counts` is all zeros for both the parser double and real unreadable text.

**No changes outside the 11 planned files.** Confirmed: `git diff --stat base HEAD` lists exactly the B2/B3/B4 owned set. Nothing under `observability/Python/`, `docs/plans/`, or any Claude worktree.

## 5. Findings

| ID | Sev | Where (fad2986) | Finding | Suggested fix |
|---|---|---|---|---|
| G1-F1 | P3, advisory | `observability/tests/test_agentscope_bridge.py:776-805` | The recovery happy-path test does not assert `import_id`, `run_id`, `upload_sha256` or `upload_bytes`, which plan B2 SEC-6b-1 listed ("existing output IDs/hash/size"). The code builds these from the same expressions as normal delivery (`bridge.py:1880-1887`), so the risk is low. A later change to the recovery branch could still drop them unnoticed. | Add four `assertEqual`s against `ids`, `hashlib.sha256(raw)`, `len(raw)`. |
| G1-F2 | P3, advisory | `observability/tests/test_agentscope_bridge.py:882-889` | No scenario has the recovery GET return invalid or oversized JSON. Decision 1 requires `readback_failed` there. The code is correct (`request_json` raises `readback_failed` at `bridge.py:1716/1720`, and `:1851-1852` re-raises any outcome other than `rejected` or `server_unavailable`), but nothing tests it. `bad_id` covers report-level mismatches only. | Add an `"invalid_json"` scenario whose lookup `Response.read` returns non-JSON bytes, expecting `readback_failed` and 2 calls. |
| G1-F3 | P3, nit | `observability/agentscope_importer/bridge.py:1652` | `_DeadlineHTTPHandler.http_open` reads `request._fleet_deadline` without checking that it exists. Today `request_json` (`:1704`, `:1709`) is the only `_opener()` caller, so nothing breaks. A future caller of `_opener()` would get an `AttributeError`, which is outside `request_json`'s transport except-tuple. | Fail closed with a clear message, e.g. `getattr(request, "_fleet_deadline", None)` → raise `BridgeError` if missing. Or document `_opener()` as private to `request_json`. |
| G1-F4 | P3, nit | `reviews/claude-hook-log/SPEC.md:3-4` | The status sentence is ungrammatical ("approved by Kyle 2026-12-04 for build, was implemented and reviewed at the pinned PR head"). "The pinned PR head" names no PR or commit, so a reader cannot check it. | "Rev 2, approved by Kyle 2026-12-04 for build; implemented and reviewed at PR #1 head `<sha>`." |

Approved behavior changes. These are not defects; I list them so the person promoting the branch knows about them:
- POST 5xx and transport failures are no longer retried (previously up to 3 attempts). There is exactly one POST, and only a transport failure gets the recovery GET (decision 1).
- A live Copilot snapshot with no readable JSONL records now raises `BridgeError` (`rejected`) before import. It used to write a local receipt. The CLI may still create an empty ledger file and schema (decision 4, B1 plan line 139).
- `CONTRACT.md:415` still ends "Import only sessions that are closed." without the new operator criterion. ZOO-6-3 was scoped to the hook-log README only, and that README now has the criterion. Optional consistency tidy-up.

## 6. Verdict

**PASS WITH FOLLOW-UPS** for `fad2986d5922f99bfb16ee6cb1156680708ab5db`.
- All 25 rows are implemented as the B1 plan authorized, and the three boundary behaviors hold in code and tests.
- Independent native G1 is green: targeted 356 OK with no skips, full 796 OK with 1 pre-existing skip.
- The sandbox WinError 10013 does not reproduce natively.
- The four P3 items are advisory. They can be folded into a small follow-up commit or deferred. None blocks promotion, which waits for Kyle.

---

## 7. Re-review of the P3 fixes (round 2): PASS

- **Handoffs:** fixes requested in `hof_01M997Z9M3TQHACGKG` (claude-desktop → Codex, completed). Re-review in `hof_01M99AREX06WAEJ0NC` (Codex → claude-desktop).
- **Candidate:** HEAD `d2d7396e65053cdaecb483002d1a3a18712d3364`, tree `47b1fe795318d010810595319ec1eddcee22c27d`. Both match the handoff exactly. `fad2986` is an ancestor. Branch `codex/hooklog-followups`, still local. The only untracked file is still `observability/Python/_cache/last_welcome.txt`.
- **Reviewer:** claude-desktop (Opus 5.5), 2026-12-07. Read-only on the candidate. Tests ran on a `git archive` export at `scratchpad\g1r`.

### Scope

| Commit | Finding | Files |
|---|---|---|
| `16f4435` | G1-F1 | `observability/tests/test_agentscope_bridge.py` |
| `4a86fbd` | G1-F2 | `observability/tests/test_agentscope_bridge.py` |
| `80f571f` | G1-F3 | `observability/agentscope_importer/bridge.py`, `observability/tests/test_agentscope_bridge.py` |
| `d2d7396` | G1-F4 | `reviews/claude-hook-log/SPEC.md` |

`git diff --stat fad2986 d2d7396`: 3 files, +26/−8. These are exactly the three permitted files. `git diff --check` is clean.

### Findings disposition

| ID | Disposition | Evidence |
|---|---|---|
| G1-F1 | **Closed** | The recovery test now asserts `import_id == ids["import_id"]`, `run_id == run["id"]`, `upload_sha256 == sha256(raw)` and `upload_bytes == len(raw)` (`test_agentscope_bridge.py:807-810`). |
| G1-F2 | **Closed** | New `invalid_json` scenario: the recovery GET (call 2) returns `b"not JSON"`. The test expects `readback_failed`, one POST and 2 calls. The shared fake `Response` now takes raw bytes, and the other routes are wrapped in `json.dumps`, so the existing scenarios are unchanged. |
| G1-F3 | **Closed** | `_DeadlineHTTPHandler.http_open` reads the deadline with `getattr(request, "_fleet_deadline", None)` and raises `BridgeError("HTTP request is missing a deadline")` before `do_open` when it is missing (`bridge.py:1651-1653`). `request_json` always sets the deadline, so normal behavior does not change. New test `test_deadline_handler_refuses_request_without_deadline` asserts the error and `create_connection` not called. **Mutation (mine):** guard changed to `if False:`. Test errors (`TypeError: unsupported operand type(s) for -: 'NoneType' and 'float'`). Restored byte-identical: OK. |
| G1-F4 | **Closed** | `SPEC.md:3-4` now reads "Kyle approved Rev 2 for build on 2026-12-04. The implementation was reviewed at `5de1877…` and merged in PR #1." Checked: `5de18777028476612262b7f34d3930c4d8d2cf03` is the frozen r7b review head (`docs/coordination/handoffs/HOOKLOG-r7b-checks.md:4`), and PR #1 merged as `1d9d7ca` ("Merge pull request #1 from bauerk132/claude/claude-hook-log-import-2472a4"), which is now `origin/staging`. |

### Native G1 (Python 3.12.10 arm64, `-B`, `AGENTSCOPE_SRC=C:/Users/kbaue/Claude Code/agentscope`, loopback `127.0.0.1:0` stubs only)

| Run | Result |
|---|---|
| Targeted (same 5 modules as §2) | `Ran 357 tests in 10.242s`, `OK`, exit 0, 0 skips (356 + 1 new F3 test) |
| Full `discover -s tests -t .` (verbose) | `Ran 797 tests in 113.444s`, `OK (skipped=1)`, exit 0. Skip: `test_signal_handlers_flush_on_sigterm` (POSIX-only). Stderr: the known `receiver.py` WinError 10054 diagnostic only. No WinError 10013. |

These counts match Codex's hand-back (357 / 797 with 1 skip).

### Observation (not a finding)

The four fix commits have no `Co-Authored-By:` trailer naming the builder model. The B1 plan asked for one, and the original 24 commits carry it. My fix handoff did not repeat that requirement, so this is a provenance nit only.

### Round-2 verdict

**PASS** at `d2d7396e65053cdaecb483002d1a3a18712d3364`. All four P3 findings are closed, and no new findings. The approved behavior changes listed in §5 are unchanged. The branch is ready for Kyle's promotion decision. It has not been promoted, pushed or merged.
