# HOOKLOG round 5 summary

- **Verdict:** not clean. Lenses run: CON, SEC, HON, APP, TST, ZOO (all six on Antigravity, Gemini 4 Neon (High) / `gemini-4-neon-high`, `other vendor`). Lenses not run: none.
- **Head reviewed:** `98b4d23` (`98b4d238e79d204f91c23ba6cebd5a6eab5443a1`; repo `HEAD` `607746e` adds only the r5 packet and checks files). Gate G3, round 5 of cap 5 (after fix round 4, delta `b239e5c..98b4d23`).
- **Open blocking rows:** none (0 Critical / 0 High across all six lenses; 2 Medium findings in TST — including `HOOKLOG-TST-4-1` NOT FIXED — make TST `NOT CLEAN` under G3's no-Medium rule; coordinator to triage).
- **Contests of blocking rows:** none (triage belongs to coordinator `claude-desktop`).
- **Escalations:** Round 5 reaches the G3 cap of 5 with 5/6 lenses `CLEAN` (`CON`, `SEC`, `HON`, `APP`, `ZOO`) and `TST` `NOT CLEAN` due to two Medium test-strength items (`HOOKLOG-TST-4-1` tie-break hash-seed survival and `bridge.py` shared-decode `errors="ignore"` survival). Coordinator and Kyle to decide whether to (a) authorize one targeted test-only fix pass and focused TST re-verify, (b) accept / file follow-up rows for the two Medium test-strength items and accept `98b4d23`, or (c) hold before merge.
- **Follow-ups and accepted risks added:** none by review lead (coordinator owns the findings table and triage).
- **Next:** Return to coordinator `claude-desktop` for triage of all r5 findings, update of the HOOKLOG findings table, and cap-of-5 decision with Kyle.

## Verdict table

| Lens | Model | Independence | Verdict | Blocking | Medium / Low / Info | Rows verified | Report |
|---|---|---|---|---|---|---|---|
| CON | Antigravity (`gemini-4-neon-high`, Gemini 4 Neon (High)) | `other vendor` | `CLEAN` | 0 | 0 / 0 / 0 | — (none assigned) | `reviews/claude-hook-log/r5/HOOKLOG-r5-CON.md` |
| SEC | Antigravity (`gemini-4-neon-high`, Gemini 4 Neon (High)) | `other vendor` | `CLEAN` | 0 | 0 / 1 / 1 | — (none assigned) | `reviews/claude-hook-log/r5/HOOKLOG-r5-SEC.md` |
| HON | Antigravity (`gemini-4-neon-high`, Gemini 4 Neon (High)) | `other vendor` | `CLEAN` | 0 | 0 / 0 / 1 | `HOOKLOG-HON-3-5` VERIFIED; `HOOKLOG-HON-4-1` VERIFIED | `reviews/claude-hook-log/r5/HOOKLOG-r5-HON.md` |
| APP | Antigravity (`gemini-4-neon-high`, Gemini 4 Neon (High)) | `other vendor` | `CLEAN` | 0 | 0 / 0 / 0 | — (none assigned) | `reviews/claude-hook-log/r5/HOOKLOG-r5-APP.md` |
| TST | Antigravity (`gemini-4-neon-high`, Gemini 4 Neon (High)) | `other vendor` | `NOT CLEAN` | 0 | 2 / 3 / 0 | `HOOKLOG-TST-4-1` NOT FIXED; `HOOKLOG-TST-4-2` VERIFIED; `HOOKLOG-TST-4-3` VERIFIED | `reviews/claude-hook-log/r5/HOOKLOG-r5-TST.md` |
| ZOO | Antigravity (`gemini-4-neon-high`, Gemini 4 Neon (High)) | `other vendor` | `CLEAN` | 0 | 0 / 2 / 1 | — (none assigned) | `reviews/claude-hook-log/r5/HOOKLOG-r5-ZOO.md` |

## Row verification summary

| Row | Owning lens | Result | Key evidence |
|---|---|---|---|
| `HOOKLOG-TST-4-1` | TST | `NOT FIXED` | `convert.py:508-511` and `<` vs `>` / drop-min mutants killed across hash seeds, but dropping the `tool_use_id` tie-break (`key[0] < first_tool[tl["agent_id"]][0]` at `convert.py:484`) survives `PYTHONHASHSEED` in `{1, 6, 8, 10, 42}` and passes all 244 hook-log + bridge-live tests on seed `1`. |
| `HOOKLOG-TST-4-2` | TST | `VERIFIED` | `inputs_not_carried += 2`, `+= 0`, and `has_input` (`is not None`) mutants all killed. |
| `HOOKLOG-TST-4-3` | TST | `VERIFIED` | Flipping Pre-over-Post `tool_name` precedence at `convert.py:469` killed by `test_the_pre_name_wins_over_the_post_name`. |
| `HOOKLOG-HON-3-5` | HON | `VERIFIED` | All span kinds in `README.md:71` (`turn.id="0"` rules), key-order differing JSON (`conflicting_duplicates`), and all 18 counters + line identity probed and matched. |
| `HOOKLOG-HON-4-1` | HON | `VERIFIED` | `role_fallbacks` counts only `SubagentStart` (5 fallbacks); `SubagentStop` without Start (3 `trailing_stops`) and tool-only subagent do not increment `role_fallbacks`. |

## Un-triaged findings raised in r5 (as reported by workers; severities unchanged)

- **TST #1 (Medium, G3 non-clean; `HOOKLOG-TST-4-1` NOT FIXED):** `observability/tests/test_claude_hook_log.py:1820-1832` (`convert.py:484`) — `tool_use_id` tie-break mutant survives ~50% of `PYTHONHASHSEED` values (`{1, 6, 8, 10, 42}`) because `set(pre) | set(post)` iterates in hash order.
- **TST #2 (Medium, G3 non-clean):** `observability/agentscope_importer/bridge.py:1028,1114,1938` — mutating `_parse_source_snapshot` (or `_decode_jsonl_snapshot` / `_carries_hook_log_source`) to `errors="ignore"` survives all 244 hook-log + bridge-live tests and allows a JSONL span with `b"hook-\xfflog"` to bypass the Copilot live gate (`imports=1`).
- **TST #3 (Low):** `observability/claude_hook_log/convert.py:669-670` — cancelled turn span `error.type = "Cancelled"` is unpinned by tests.
- **TST #4 (Low):** `observability/claude_hook_log/convert.py:474,554` — turn-order `first_ts` (`min` vs `max`) and same-timestamp turn ordinal tie-break (`, p`) survive all 244 tests.
- **TST #5 (Low):** `observability/claude_hook_log/convert.py:605,467` — `min(start_ns, end_ns)` tool-span clamp and Pre-over-Post `scope`/`agent_id` precedence (`first = p or q`) survive all 244 tests.
- **SEC #1 (Low):** `observability/claude_hook_log/cli.py:102,115` — mutating both `os.path.lexists` checks to `os.path.exists` survives unit tests (no dangling-symlink test; production code is correct).
- **SEC #2 (Info):** `observability/tests/test_claude_hook_log.py:1960,1976,1980` — three synthetic secret-shaped test strings written verbatim rather than concatenated.
- **HON #1 (Info):** `observability/claude_hook_log/README.md:71` — `null_prompt_lines` turn-attribution wording names "a stop with no Start" and omits tool-only subagents (which share the same `s is None` branch; documented in `SPEC.md` §3 and `CONTRACT.md` §9).
- **ZOO #1 (Low):** `observability/claude_hook_log/README.md:9-20` — Usage section lacks an inline closed-sessions-only warning for the biggest operational risk (re-importing a grown session creates a second AgentScope run; documented in `CONTRACT.md` §9).
- **ZOO #2 (Low):** `observability/claude_hook_log/convert.py:202-207` — redundant `input.subagent_type` dict lookup inside `_parse_line` (already extracted at L170-171).
- **ZOO #3 (Info):** `observability/agentscope_importer/CONTRACT.md:379-381` — grown-session ledger note says `span_conflict` unconditionally, whereas new-turn-only growth emits `duplicate_span`.
