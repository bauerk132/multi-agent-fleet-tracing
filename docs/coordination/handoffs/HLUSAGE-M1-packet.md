# HLUSAGE M1 packet: transcript reader and usage sidecar

**Goal.** Build `observability/claude_transcript_usage/` exactly as `reviews/claude-usage/SPEC.md` rev 2 (approved by Kyle 2026-12-06) specifies for M1: the only code in the repo allowed to open a Claude Code transcript, writing the `claude-usage/1` sidecar. No pricing (`cost_micro_usd` always null). Gate after the build: G3.

**Trailhead.** Repo `C:\Users\kbaue\multi-agent-fleet-tracing\.claude\worktrees\charming-golick-cc29d3`, branch `claude/charming-golick-cc29d3`, base commit `bc687a4` (SPEC rev 2 + plan). Clean tree at start.

**Authority.** The SPEC is the source of truth: §3 allow-list, §3.4 projection, §3.5 paths and caps, §4 dedupe, §5.1-5.2 reader-side `prompt_id`, §6 sidecar and §6.1 refusal codes, §11 tests, §13 M1 row. If the SPEC is silent or self-contradictory, stop and report the gap; do not invent a rule.

## Allowed scope (SPEC §13 M1)

Create or change only (paths under `observability/`):

- `claude_transcript_usage/__init__.py`, `__main__.py`, `_vocab.py`, `reader.py`, `sidecar.py`, `cli.py`, `README.md`
- `tests/test_claude_transcript_usage.py`
- `tests/claude_transcript_fixtures.py` (generator)
- `tests/fixtures/claude_transcript_synthetic/*` (including `ids.json` and the golden sidecar)
- one line in `observability/README.md` (layout list)

Never: other files, `observability/Python/`, git commands (the coordinator commits), push, real transcripts under `C:\Users\kbaue\.claude\projects`, anything under `C:\Users\kbaue\job-search`. No real data in any file: every value is made up.

## Slice A: fixtures (Haiku, high) — runs first

Files: `tests/claude_transcript_fixtures.py`, `tests/fixtures/claude_transcript_synthetic/*`.

Interface slice B relies on (keep these names exactly):

| Name in `tests/claude_transcript_fixtures.py` | Meaning |
|---|---|
| `FIXTURE_DIR` | `Path` of `tests/fixtures/claude_transcript_synthetic/` |
| `SESSION_ID` | the fixture session UUID (also in `ids.json`) |
| `CANARY` | the string `"CANARY"` |
| `canary(path: str) -> str` | returns `"CANARY/" + path` |
| `build_tree(dest: Path) -> dict` | writes the whole fixture tree under `dest` (main file `<SESSION_ID>.jsonl`, `<SESSION_ID>/subagents/agent-<id>.jsonl`, `<SESSION_ID>/subagents/workflows/<run>/agent-<id>.jsonl`, the ignored names and the deeper nested dir) and returns `{"main": Path, "subagents_dir": Path, "files": [Path, ...]}`. Deterministic: same bytes every call |
| `write_oversize_line(dest: Path, size: int) -> Path` | writes a one-line transcript whose single record has a content string of `size` bytes, built at test time, never committed |
| `EXPECTED` | dict keyed by fixture `message.id` (or `requestId` for rows without a message id) → hand-computed expected row values after SPEC §4 dedupe and §5.1 rules: the six token ints (or `None`), `model`, `agent_id`, `prompt_id`, `prompt_id_basis`; plus `EXPECTED["_dropped"]` listing ids that must not appear (synthetic, foreign session, no id) and `EXPECTED["_notes"]` one line per scenario explaining the hand computation |
| `main()` | `python -m tests.claude_transcript_fixtures --write` (run from `observability/`) regenerates the committed copy in `FIXTURE_DIR` from `build_tree` |

Content: every scenario in SPEC §11.1, and canary markers in every non-allow-listed field at every depth in every record type (§11.1 "Canary markers"). `ids.json` holds the shared ids (session, prompt ids, tool_use ids, agent ids, workflow run name) for M2's hook-log fixture. Use only made-up UUIDs and ids. Shape records like the real schema facts in SPEC §2 and §3.1 (field names, nesting, `apiBlockIndex`, `promptId` on user records only, `requestedModel` top-level, `usage.speed`).

Done check A: `python -c "import tests.claude_transcript_fixtures as f, tempfile, pathlib; d=pathlib.Path(tempfile.mkdtemp()); r=f.build_tree(d); print(len(r['files']))"` runs from `observability/`; `--write` then a second `build_tree` into a temp dir gives byte-identical files to `FIXTURE_DIR`; every §11.1 bullet is covered (list them in the done note with the record that covers each).

## Slice B: reader, sidecar, CLI, tests (Sonnet, high) — after A

Files: the `claude_transcript_usage/*` modules, `tests/test_claude_transcript_usage.py`, the golden sidecar `tests/fixtures/claude_transcript_synthetic/expected_sidecar.json`, the README line.

Build to SPEC §3-§6 and §6.1. Tests cover §11.2 (canary suite, projection property test, pins, AST tests) and every §11.4 mutation row that is M1 scope (reader side), plus the §13 M1 acceptance list. If a value in slice A's `EXPECTED` disagrees with the SPEC, the SPEC wins: fix `EXPECTED` and list each change in the done note with the SPEC section.

## Acceptance (SPEC §13 M1, run from `observability/`)

1. `python -m unittest tests.test_claude_transcript_usage -v` passes; 0 skipped except the symlink/junction test and the long-path test, each skipping only with a printed reason naming the OS limit.
2. Canary suite: zero `CANARY` hits in sidecar bytes, stdout, stderr (success and every refusal) and forced exception text.
3. Bytes identical when files are processed in reverse order and lines of each response group are permuted; a fixture with only `tool_result`-basis rows is identical under a full line shuffle.
4. `python -m claude_transcript_usage extract --session <fixture uuid> --transcript <fixture main> --subagents-dir <fixture dir> --out <tmp>` exits 0 and the output equals the golden sidecar.
5. Twice-written and three-line fixtures give hand-computed totals. Each cap tested at the cap and one over. Workflow depth and name rules tested.
6. Full suite (`python scripts/run_offline_tests.py` and `python -m agentscope_importer verify`, 15 checks): no new failures against the baseline the coordinator recorded at `bc687a4`.

## Done note

Each slice writes `C:\Users\kbaue\AppData\Local\Claude-Data\claude_pzs8sxrjxfjjc\side-session-notes\local_be8b9c62-239d-449f-8002-82f09d05f7dd\HLUSAGE-M1-<A|B>-done.md`: files created, test command and its last summary line, scenarios covered, SPEC gaps found, deviations with reasons. No real data in the note.
