# HLUSAGE M1 review packet: G3, round 1

Written by Claude Code (Opus 5.5, coordinator), 2026-12-06. Each lens worker gets this packet, its own lens brief, the reviewer rules, and nothing else.

## How to run this round

- One fresh worker per lens: CON, HON, APP, TST, ZOO (Claude Sonnet subagents, started by the coordinator) and SEC (other vendor by Hivemind handoff, SPEC Q9; same-vendor Sonnet fallback if it is not claimed). Each runs in its own fresh context.
- **Blindness:** no worker reads another lens's report, the builder done notes, or the M0 spec review files under `reviews/claude-usage/` before its own report is written.
- **Whole scope, with proof:** every result has a probe that the worker ran and its real output. If a probe cannot run, put it under "Not checked" and mark the row unverified.
- Standing rules: `C:\Users\kbaue\.claude\skills\scoped-lens-review\reviewer-rules.md`. Lens briefs: `C:\Users\kbaue\.claude\skills\scoped-lens-review\lenses.md`. Formats: `C:\Users\kbaue\.claude\skills\scoped-lens-review\templates.md` ("Lens report").
- Reports go to `reviews/claude-usage/m1-r1/<LENS>.md` in your own copy. Do not commit or push. The coordinator collects the reports.
- **No real data.** Use only the synthetic fixture, inputs you build in a temp dir, and `tests/claude_transcript_fixtures.build_tree`. Never open anything under `C:\Users\kbaue\.claude\projects` or `C:\Users\kbaue\job-search`. The M1 gate covers synthetic data only. The real-data check is M5.

## Candidate

- **Task:** HLUSAGE M1. A separate reader `observability/claude_transcript_usage/` turns a Claude Code transcript into the `claude-usage/1` token sidecar. It is the only code in the repo allowed to open a transcript. Complexity High, gate G3, round 1.
- **Repo:** `C:\Users\kbaue\multi-agent-fleet-tracing\.claude\worktrees\charming-golick-cc29d3`, branch `claude/charming-golick-cc29d3`. Read only: work in your own copy (a `git worktree add` at the head, or a copy in a temp dir).
- **Whole change:** base `bc687a48038563518d2072a9326289f3bb090a79` → head `34240040fc0540cbd54d9c6e6541705b6d8c08ff` (frozen). Since the head, only this packet is committed.
- **Authority:** `reviews/claude-usage/SPEC.md` rev 2 (approved by Kyle). Sections §2-§6.1, §11, §13 (M1 row). The coordinator's eight edge rulings are recorded under "Edge rules" in `observability/claude_transcript_usage/README.md`.
- **Builder:** Claude Code subagents: Haiku 5.5 (fixtures) and Sonnet 5.5 (reader, sidecar, CLI, tests). Coordinator: Opus 5.5.
- **Dependencies:** stdlib only. Install nothing. Commands run from `observability/`.
- **Independence:** label your report with the model the harness actually used: `other vendor` for a non-Anthropic model, `same vendor, different model` for a Claude model.

## What changed (facts)

- `claude_transcript_usage/reader.py` reads each line as strict UTF-8 and then `json.loads(..., object_pairs_hook=_project)`. `_project` keeps only allow-listed key names and drops a string `content`. It checks fields and applies the §3.3 counters in order. It dedupes each `message.id` by taking the max of each field. It derives `prompt_id` from user records and the `tool_result` anchor (§5.1-5.2). It enforces the §3.5 path shapes, the caps, and the symlink/junction/reparse-point refusals.
- `sidecar.py` writes canonical `claude-usage/1` bytes. `cli.py` runs `extract`: atomic write, the §6.1 refusal codes as `{"error": "<code>"}`, and on success prints only sorted int counters. `cost_micro_usd` is always null (no pricing in M1).
- `_vocab.py` holds a copy of the rules of `claude_hook_log.convert.safe_text`. A test pins it against the original on a 40-string corpus. `reader.py` does not import `claude_hook_log`.
- Fixtures: a generator `tests/claude_transcript_fixtures.py` (`build_tree`, `EXPECTED` hand-computed rows, `canary()` markers in every non-allow-listed field) and a committed tree plus `expected_sidecar.json` (35 rows).
- Tests: `tests/test_claude_transcript_usage.py`, 106 tests. The builder's mutation table is in that file's header comment. Do not trust it; check it.

## G1 results (coordinator, at the head)

- `python -m unittest tests.test_claude_transcript_usage -v`: 106 tests, OK, 0 skipped. The junction and long-path tests ran on Windows 11.
- `python scripts/run_offline_tests.py`: 876 tests, OK, skipped=8 (baseline at `bc687a4` was 770, skipped=8). One of three runs had 1 error: a socket-based test outside this module raised WinError 10053/10054. This is a pre-existing flake and is not counted against M1.
- `python -m agentscope_importer verify`: 15/15.
- `extract` on the fixture with `--subagents-dir tests/fixtures/claude_transcript_synthetic/<uuid>/subagents`: exit 0, byte-equal to `expected_sidecar.json`. There are 0 `CANARY` hits in the sidecar, stdout and stderr.

## Acceptance bullets

- [CON] Every SPEC claim in §3-§6.1 and §11.2 against the code at the head (list each one checked): allow-list contents and depth, the §3.3 check order and the counter for each drop, §3.4 projection steps, §3.5 path shapes, name rules and caps, §4 dedupe (per-field max, `None` versus 0), §5.1-5.2 `prompt_id` and `prompt_id_basis`, §6 sidecar field order and canonical bytes, §6.1 refusal codes and exit codes. Also check the README "Edge rules" against the code. Hand-compute at least three `EXPECTED` rows from the fixture bytes yourself.
- [SEC] Put runtime markers of your own (not `CANARY`) in every non-allow-listed field at every depth: an e-mail, a fake absolute path, a fake API key, lone surrogates both as a JSON escape and as raw bytes, a 300-char tool id, and control characters. Put the same markers in file names, directory names and `--out`. Trigger every §6.1 refusal and `internal_error` (force an exception). Grep the sidecar, stdout and stderr for every marker. Test symlink, junction and reparse-point inputs at each level (main file, subagents dir, workflows dir, run dir, agent file). Can any allow-listed field carry free text through? Check `model`, ids, `speed`, timestamps and `agent_id`.
- [HON] Every number the CLI prints is true: build a tree that hits every counter at least once and check each one against the input and the README wording. Exit codes against the README table. Are the docstrings and README accurate to the code? Two items the builder flagged: `<uuid>.JSONL` is refused as `input_name_invalid` (only the UUID part is case-folded), and a `--subagents-dir` pointing one level too high exits 0 with the subagent files counted as ignored. Say whether each is a defect against the SPEC, and whether the user can see it.
- [APP] Run the real CLI end to end in your copy: `build_tree` into a temp dir, extract, compare with `EXPECTED`. Reverse the file order and permute the lines of each response group: the output bytes must be identical. Fully shuffle a `tool_result`-only fixture: identical. Test each cap at the limit and one over, with files you build. Check `output_exists` and the atomic write: no partial file on refusal, and an existing `--out` is untouched. Time the extract on a built 20 MB tree.
- [TST] Mutate each guard one at a time in your copy: the allow-list, `_project`'s string-`content` drop, each §3.3 bucket and its order, strict UTF-8, the `isSidechain` routing, the agent-id-to-file-name match, sessionId filter, dedupe max (to sum, first, last), `None` versus 0, `prompt_id` basis, each cap comparison, workflow depth and name regexes, reparse-point checks, `output_exists` before read, no-echo on refusal. Run only `tests.test_claude_transcript_usage`. List survivors and say which are equivalent, with the reason.
- [ZOO] Does M1 give M2 what it needs: a sidecar whose rows can join to hook-log spans by the ids in `ids.json`, without carrying any transcript content? Name the biggest remaining risk and whether the docs state it. Does anything in M1 make M2-M4 harder than the SPEC assumes?

## Settled rows (do not re-report)

- Kyle's decisions Q1-Q12 in SPEC §14.1. In particular: explicit paths only, with no discovery under `~/.claude` (Q6). Workflow files are read only at `workflows/<run>/agent-<id>.jsonl` (Q12). One usage span per owner and model (Q2).
- The eight coordinator edge rulings in the README "Edge rules": an empty line counts as bad JSON; invalid UTF-8 counts as bad JSON; a non-bool `isSidechain` counts as absent; the copied `safe_text` rules; a missing or bad `sessionId` counts as a foreign session; `apiBlockIndex`, `isMeta` and `isCompactSummary` are never read; the long-path test builds its path at test time. Report a ruling only if the code does not do what it says.
- No pricing in M1 (`cost_micro_usd` null). Cost is M4.
- The socket-test flake in the offline suite is outside this change.
