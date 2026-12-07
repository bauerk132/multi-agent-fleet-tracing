# HOOKLOG verification packet: fix round 7 (r7b)

Written by Claude Code (Opus 5.5, coordinator), 2026-12-06. The worker gets
this packet, its lens brief, the reviewer rules and the checks file, and
nothing else. This is a targeted verification after fix round 7 (past the G3
cap; Kyle chose a fix round for the one Medium row of r6b). It is not a full
round: TST re-verifies its row and reviews only the fix round 7 delta.

## Candidate

- **Task:** HOOKLOG: import Claude Code hook logs into AgentScope. Gate G3, verification after fix round 7.
- **Repo:** `C:\Users\kbaue\multi-agent-fleet-tracing\.claude\worktrees\claude-hook-log-import-2472a4` (read only), branch `claude/claude-hook-log-import-2472a4`
- **Head:** `5de1877` (frozen; full SHA in the checks file). **Fix round 7 delta:** `add03b9..5de1877` (`add03b9` = r6b head `ed0bbc1` plus r6b review files only).
- **Review files committed after the head:** this packet and `docs/coordination/handoffs/HOOKLOG-r7b-checks.md` only.
- **Checks file:** `docs/coordination/handoffs/HOOKLOG-r7b-checks.md`. Do not re-run the full suite.
- **Dependencies:** stdlib only. `AGENTSCOPE_SRC=C:/Users/kbaue/Claude Code/agentscope` (read only) for the bridge test modules. No server is needed. Install nothing.
- **Independence:** `same model, fresh context` if the harness runs a Claude Sonnet model (the builder was Sonnet 5.5); name the model.
- **Lenses not run:** CON, SEC, HON, APP, ZOO. The delta is 9 lines in one test file, no production code, and none of them owns a fix-claimed row.

## What changed (facts)

- `observability/tests/test_agentscope_bridge_live.py`: three new entries in `cases` in `test_the_gate_and_the_parse_agree_on_every_byte_variant`: a hook-log line prefixed with U+00A0, one prefixed with `\x1f`, and a U+00A0-prefixed hook-log line after a line from another source. Each expects `True`.
- No production file changed since `ed0bbc1`.

## Row to verify

Build the input and the mutant yourself, and report VERIFIED / NOT FIXED / REGRESSED with the probe and its real output.

- `HOOKLOG-TST-6b-1` (TST): the per-line `.strip()` in the live gate `_carries_hook_log_source` (`observability/agentscope_importer/bridge.py:1962`) was not pinned. Dropping it let a U+00A0- or `\x1f`-prefixed hook-log line pass the gate while the parse (`_parse_source_snapshot`, `bridge.py:1118`) still read it. Fix `5de1877` (tests). Try these mutants, each on its own: the gate strip removed; the parse strip removed; both removed. Also try one more prefix the new cases do not use that `str.strip()` removes and `json.loads` rejects (for example U+2028, U+3000 or `\x0b`). Say whether that mutant is still caught, and why.

## What TST does

1. Verify TST-6b-1 as above.
2. Review the fix round 7 delta only, in the TST lens:
   - Do the new cases test what their comment says?
   - Does the whole-text `json.loads` really fail on each input, so the per-line path runs?
   - Could any new case pass for the wrong reason?

   Run only `tests.test_agentscope_bridge`, `tests.test_agentscope_bridge_live` and `tests.test_claude_hook_log_delivery`.

## Settled (do not re-report)

Everything in `docs/coordination/handoffs/HOOKLOG-r6-review-packet.md` "Settled rows". Every round 6 and r6b row other than TST-6b-1: they are verified, follow-ups F-3 (test gaps, including TST-6b-2 blank-line `unreadable_lines` and TST-6b-3 non-multiple formula sizes), F-4 (hardening, including SEC-6b-1 retries and SEC-6b-2 per-read timeout), F-5 (docs, including CON-6b-1), or declined.

## Write to

Only one new file, uncommitted: `reviews/claude-hook-log/r7b/HOOKLOG-r7b-TST.md`, using the lens report template.

## Hard limits

- No edits to any other file. No staging, commits, branches, stashes, checkouts, pushes or PRs.
- Work in a copy made with `git archive 5de1877` under `%TEMP%\HOOKLOG-r7b-TST`. Use a fresh copy for each mutant. Delete the copies before you finish.
- Synthetic data only, built at runtime. Never open anything under `C:\Users\kbaue\job-search`, `C:\Users\kbaue\.claude\tool-logs` or `C:\Users\kbaue\.claude\projects`, or any real hook log.
- No network.
- Blindness: do not read anything under `reviews/claude-hook-log/` other than `SPEC.md`, any builder done note, or the notes folder.
