# HLUSAGE M1 G3 triage (rounds 1 to 4)

Claude Desktop, 2026-12-07. Covers handoffs `hof_01M98GJ58PVWG5SAPG` (round 1), `hof_01M98HWQNJFHCES51C` (fix candidate) and `hof_01M98MGB7MM3EJD900` (round 4), plus two six-lens rounds that no handoff names (rounds 2 and 3, found under `C:/Users/kbaue/Documents/Codex/2026-12-07/hof-01m98dwsq3870ypkxy/work/`). Kyle's decisions are in `m1-g3-decisions.md`. Nothing here is committed.

## 1. Pins checked

Checked with read-only `git rev-parse` and `sha256sum`. GitKraken MCP has no tree or rev-parse call, so Bash `git` was used for those reads.

| Object | Claimed | Observed | Match |
|---|---|---|---|
| Round 1 candidate `3424004` | tree `13e98ee0…` | tree `13e98ee0cac08d1dbe2b07fd6a2836c6b4e1d2aa`, parent `bc687a4` | yes |
| Fix candidate `13d898d` | tree `2daa53a4…`, parent `3424004` | same | yes |
| Branch `codex/hlusage-m1-r1-fixes` | tip `13d898d` | `13d898d`; worktree HEAD `13d898d`, only `observability/Python/` untracked | yes |
| Round 3 pin `b4152f0` | parent `189b5d3` | tree `c25659f2f4549e29a8ea31bdb0a07a6ca7c72982`, parent `189b5d3` | yes |
| Round 4 pin `87024cb` | tree `3360e22d…`, parent `b4152f0` | same | yes |
| Branch `codex/hlusage-m1-sec2` | tip `87024cb` | `87024cb`; worktree clean | yes |
| Archive `hlusage-g3.tar` | SHA-256 `b57e283a…549689` | same; equals `git -c core.autocrlf=false archive 87024cb` byte for byte (plain `git archive` with this machine's autocrlf gives a different hash) | yes |
| SPEC `reviews/claude-usage/SPEC.md` | frozen rev 2 | unchanged from `bc687a4` through `87024cb` | yes |

**Lineage.** `3424004` → `13d898d` → `189b5d3` → `b4152f0` → `87024cb`, one line. `b4152f0` is two commits after `13d898d` (`13d898d` is its grandparent), so `87024cb` holds every fix from all rounds. The M1 branch `claude/charming-golick-cc29d3` is at `3ad6918` (`3424004` plus the r1 packet), and neither codex branch contains `3ad6918`.

## 2. Round log for D7

| Round | Pin | Who reviewed | Who wrote the code reviewed | Verdict | Counts toward D7 |
|---|---|---|---|---|---|
| R1 | `3424004` | Six fresh GPT lenses (Luna Extra High; Terra Medium for HON and ZOO) | Claude (Sonnet slices) | NOT CLEAN | no |
| FR | `13d898d` | One Sol Medium synthesis of the fix diff (not a lens round) | GPT (Terra) | NO-GO, SEC-2 open | not a round |
| R2 | `189b5d3` | Six fresh Codex lenses (`hlusage-sec2-g3-*.md`) | GPT | NOT CLEAN | no |
| R3 | `b4152f0` | Six fresh Codex lenses (`hlusage-sec2-final-*.md`) | GPT | NOT CLEAN | no |
| R4 | `87024cb` | Six fresh Terra 6.1 Medium lenses, Sol synthesis | GPT (Terra 6.1) | No new finding; INCOMPLETE (native gaps, SPEC open) | no |

**D7 count: 0 of 2.** R4 is the first round with no new finding, but it is not complete: the SEC-2 platform cases were not run, and R4's own SEC lens had to skip the link test. SPEC §13 (line 451) requires the G3 reviewer to run the symlink/junction test on a machine where it runs.

**Independence note.** From R2 on, the same model family (GPT Terra 6.1) both wrote and reviewed the security-sensitive code, SEC lens included. SPEC §15 (line 560) and Q9 call for fresh Sonnet lenses at high effort with SEC from another vendor. See decision (f).

## 3. Findings

Status key: **Fixed, verified** = a later independent lens or my own run on `87024cb` confirmed it. **Fixed per note, unverified** = only the builder or a synthesis says so. **Open** = not fixed or not proven. IDs carry the round because R2 reused `CON-1`, `TST-1` and `HON-1` for different findings.

Evidence roots: `R1/` = `reviews/claude-usage/m1-r1/`; `FIX/` = `C:/Users/kbaue/Documents/Codex/2026-12-07/hof-01m98dwsq3870ypkxy/outputs/`; `W2/` = `C:/Users/kbaue/Documents/Codex/2026-12-07/hof-01m98dwsq3870ypkxy/work/`; `W4/` = `C:/Users/kbaue/Documents/Codex/2026-12-07/hlusage-m1-sec-2-and-g3/work/`.

| ID | Severity | Raised | Status | Evidence |
|---|---|---|---|---|
| R1-CON-1 Invalid user `promptId` / `tool_use_id` not counted in `rows_field_invalid` | Medium, blocking | R1 | **Fixed, verified by test.** Fixed in `13d898d`; `test_user_invalid_metadata_is_scoped_to_consulted_source` passes in my run on `87024cb`. No later lens re-checked it. Which row owns an invalid user field is not in the SPEC: decision (b). | `R1/CON.md`; `FIX/hlusage-fix-review.md` row CON-1; `reader.py` (pin) consulted-source flags |
| R1-SEC-1 `--out` existence check separate from `os.replace` (overwrite race) | Medium, blocking | R1 | **Fixed; verified on Windows, POSIX unverified.** `cli.py:87-94` publishes with `os.rename` (Windows) or `os.link` (POSIX) and maps `FileExistsError` to `output_exists`. `cli.py` unchanged `13d898d`→`87024cb`. R4 APP reviewed it. SPEC still says `os.replace`: decision (c2). | `R1/SEC.md`; `FIX/hlusage-fix-review.md`; `W4/g3-APP.md` |
| R1-SEC-2 Path checks and later opens are separate operations (TOCTOU) | Medium, blocking | R1 | **Open, platform coverage only.** The design is fixed (`189b5d3`..`87024cb`: handle-relative no-follow traversal, checks on the opened object). R2 and R3 SEC verified it within scope; R4 SEC: "UNVERIFIED as a complete cross-platform release gate". Windows junctions verified natively by G1 and by my run. POSIX, UNC and Windows file symlinks not run (§5). SPEC wording: decisions (c1), (c3), (c4). | `R1/SEC.md`; `W2/hlusage-sec2-g3-SEC.md`; `W2/hlusage-sec2-final-SEC.md`; `W4/g3-SEC.md`; `W4/g3-g1.md` |
| R1-SEC-3 Accepted model and agent labels reach the sidecar | Medium, advisory | R1 | **Contract-conforming, no change.** SPEC §3.1 lines 104 and 108 allow these labels. A test was added and the README states the metadata. Only reopens if Kyle wants a tighter policy. | `R1/SEC.md`; `FIX/hlusage-fix-review.md` row SEC-3 |
| R1-TST-1 No test that `output_exists` is refused before the reader runs | Medium, blocking | R1 | **Fixed, verified.** `test_existing_output_refused_before_reader` added in `13d898d`; passes in my run. It also passes on the parent, as expected for a coverage-only fix. | `R1/TST.md`; `FIX/hlusage-fix-review.md` |
| R1-HON-1 Line of 32 MiB + 1 byte including its newline kept, `records_oversize` = 0 | High, blocking | R1 | **Fixed, verified.** `13d898d` counts physical bytes including LF or CRLF; R3 and R4 HON verified; LF, CRLF and EOF boundary tests pass in my run. SPEC needs decisions (a) and (d). | `R1/HON.md`; `W4/g3-HON.md` |
| R2-CON-1 Valid selections under 2,000 files fail on hosts with a low handle limit | Medium, blocking | R2 | **Fixed, verified.** `b4152f0` uses two passes with at most one selected file open at a time. R3 and R4 CON verified; real 2,000/2,001 file boundary passed in G1 and in R4 APP. | `W2/hlusage-sec2-g3-CON.md`; `W2/hlusage-sec2-final-CON.md`; `W4/g3-CON.md` |
| R2-TST-1 No test that listing and child opens use the same directory handle | Medium, blocking | R2 | **Fixed, verified.** `test_two_pass_handles_and_nested_refusal_cleanup` added in `b4152f0`. R3 and R4 TST verified. | `W2/hlusage-sec2-g3-TST.md`; `W4/g3-TST.md` |
| R2-HON-1 README says every cap refuses, but the line cap skips | Low, advisory | R2 | **Fixed, verified** in the README (lines 47-48, R3 and R4 HON). The same conflict is still in SPEC §3.5 line 150: decision (d). | `W2/hlusage-sec2-g3-HON.md`; `W4/g3-HON.md` |
| R3-ZOO-1 Open directory handles grow with every path component, including `..` detours | Medium, blocking | R3 | **Fixed, verified.** `87024cb` closes each handle after its last planned use. R4 ZOO verified; R4 TST showed all three new lifetime tests fail on `b4152f0` and pass on `87024cb`. The peak still grows with nested returns, as the README says. | `W2/hlusage-sec2-final-ZOO.md`; `W4/g3-ZOO.md`; `W4/g3-TST.md` |
| R3-ZOO-2 Unused `_Input.path` field | Low, advisory | R3 | **Fixed, verified** (R4 ZOO). | `W2/hlusage-sec2-final-ZOO.md`; `W4/g3-ZOO.md` |
| R2-TST-obs The link test passes even when it skips the file-symlink cases | Info (coverage) | R2 | **Open.** My run printed `scenarios exercised: subagent directory, workflows directory, run directory`, with no file-symlink case, and still passed. The native file-symlink check in §5 must show the file cases ran. | `W2/hlusage-sec2-g3-TST.md`; my run (§4) |
| FR-n1 `cli.py:148` comment says the temp file "has already been removed"; on POSIX removal after a successful link is best effort | Info (doc) | FR | **Open, non-blocking.** Comment still present at `87024cb`. | `FIX/hlusage-fix-review.md` "Cleanup" |
| FR-n2 README line 22 says links give `input_not_regular`; a POSIX no-follow failure at final open gives `input_unreadable` | Info (doc) | FR | **Open, non-blocking.** Settle alongside (c1). | `FIX/hlusage-fix-review.md` "README and SPEC lint" |
| FR-n3 SPEC §3.2 and README line 91 list "bad JSON, oversize"; the reader checks oversize first | Info (doc) | FR | **Open, non-blocking.** Settle alongside (d). | `FIX/hlusage-fix-review.md` |

R4 raised no new finding. Its open items are SPEC decisions, not code defects, and map to (c1)-(c4) and (d).

## 4. My own checks (2026-12-07, Claude Desktop)

- Extracted the verified archive to my scratchpad (not a candidate worktree). From `observability/` with a short `TEMP`: `python -B -m unittest tests.test_claude_transcript_usage` → `Ran 120 tests`, `OK`, zero skips, junction scenarios: subagent directory, workflows directory, run directory. Windows 11 ARM64, Python 3.12.10.
- `os.symlink` for a file in this session: `WinError 1314` (privilege not held). I cannot close the file-symlink gap without Kyle (§5).
- Source spot checks on the pin: `cli.py:87-94` (exclusive publish), `reader.py:905,916` (`readline(MAX_LINE_BYTES + 1)`, `> MAX_LINE_BYTES`), README lines 47-48 and 119-137.

## 5. Native checks still missing

All three run on the accepted pin's byte-exact archive, with synthetic fixtures only. Each must show which link scenarios actually ran (see R2-TST-obs).

| Check | What it proves | What Kyle needs to provide | Command once available |
|---|---|---|---|
| **POSIX** (Linux or macOS) | The `O_NOFOLLOW` / `dir_fd` / `fstat` traversal, fd-based listing, `os.link` publication and temp cleanup, the POSIX-only signal test | A POSIX host with Python 3.12. WSL failed to launch in R2. Options: repair WSL (`wsl --install -d Ubuntu`, reboot), a Linux VM, a Mac, or a CI runner (needs a push, which is your call) | `tar -xf hlusage-g3.tar && cd observability && python3 -B -m unittest tests.test_claude_transcript_usage -v`, then the golden check and the 2,000/2,001 file-count script |
| **Windows UNC** | `\\server\share\...` paths and the `\\?\UNC\` long form: share-root anchoring and handle-relative opens over SMB | A synthetic share, for example an elevated `New-SmbShare -Name hlusage-syn -Path C:\hlusage-syn -ReadAccess $env:USERNAME` on this PC, or a NAS share holding only the synthetic fixture. Creating a share is a system change, so you do it or approve it | CLI `extract` with `--transcript \\localhost\hlusage-syn\<uuid>.jsonl --subagents-dir \\localhost\hlusage-syn\subagents`; compare to golden; plus a junction under the share must be refused |
| **Windows file symlink** | `agent-<id>.jsonl` and main-transcript symlinks refused with `input_not_regular` | The symlink privilege: turn on Developer Mode (Settings › System › For developers) or run the suite from an elevated terminal | Focused suite as in §4; `test_reparse_points_refused` must print the file-symlink scenarios as exercised |
