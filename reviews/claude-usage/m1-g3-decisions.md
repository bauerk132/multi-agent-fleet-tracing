# HLUSAGE M1 G3: decisions for the SPEC owner

Claude Desktop, 2026-12-07. Evidence is in `m1-g3-triage.md` (same folder). SPEC means frozen rev 2, `reviews/claude-usage/SPEC.md`, unchanged on every candidate pin. Each item gives the options and my recommendation. Kyle answered items (a) to (f) on 2026-12-07 and item (g) on 2026-12-08. His answers are on each **Kyle's decision** line and in the table below.

The recommendations keep the code at `87024cb` and change only SPEC wording. If any choice needs code instead, a new pin and a fresh build round follow.

## Decisions recorded (Kyle, 2026-12-07)

| Item | Decision |
|---|---|
| (a) Line cap | Counts LF/CRLF bytes |
| (b) `rows_field_invalid` | Consulted-source rule |
| (c1) Link check | Checked no-follow handle, not `os.lstat` |
| (c2) Publication | Exclusive no-overwrite (`os.rename` / `os.link`), not `os.replace` |
| (c3) Unmatched link names | Ignored and counted, never opened |
| (c4) Supplied-path ancestors | Checked from the root; users pass resolved paths |
| (d) Oversized line | The one cap that skips and counts; §3.2 order fixed |
| (e) Accepted pin | `87024cb`, plus a docs-only SPEC rev 3 commit |
| (f) D7 reviewers | Keep GPT reviewers (owner override of SPEC §15 plan) |
| (g) D7 and final pin | One clean G3 round satisfies D7; M1 accepted at `8c03851` (Kyle, 2026-12-08) |

Choices (a) to (f) keep the code at `87024cb`; only SPEC and doc wording change. Item (g) moves the accepted pin to `8c03851`, which adds the D7 round-1 fixes.

## (a) Newline-cap accounting (R1-HON-1)

SPEC §3.5 line 150: "the reader calls `readline(MAX_LINE_BYTES + 1)`; a longer line is skipped". It does not say whether the 32 MiB includes the line ending.

- **A. The cap counts physical bytes, including LF or CRLF** (what `87024cb` does). A line of 32 MiB including its terminator is kept; one byte more is skipped and counted. This follows directly from the `readline(MAX + 1)` recipe.
- B. The cap counts the JSON body only. Needs `readline(MAX + 2)` and different CR handling, and adds a code change and a new round.

**Recommendation: A.** Add one sentence to §3.5: "The line cap counts the bytes of the physical line, including its LF or CRLF."

**Kyle's decision:** **A**, count the terminator (Kyle, 2026-12-07).

## (b) Which derived row counts an invalid user-side field (R1-CON-1)

`rows_field_invalid` is "rows with at least one invalid field, counted once per row" (§6 line 236). `promptId` and `tool_result.tool_use_id` sit on user records, but rows are built from assistant records.

- **A. The consulted-source rule** (what `13d898d` onward does). A row counts an invalid user field only if that user record was actually used for the row's prompt link: the position source it consulted (even when that gives a null prompt), or an identifiable matched tool-result source. An invalid value that no row uses is not counted anywhere.
- B. Option A, plus a new counter for invalid user values that no row used. This makes every invalid input visible, but changes the closed counter set of `claude-usage/1` and needs code, tests and a new round.
- C. Only assistant-record fields count. User-side invalid values are dropped silently. This undoes the R1 fix.

**Recommendation: A.** Add to §6: "A row counts in `rows_field_invalid` if a field of its own assistant records, or of the user record consulted for its prompt link, is invalid. An invalid user value that no row consults is not counted." Take B later, in M2, if unused invalid values turn out to matter.

**Kyle's decision:** **A**, consulted-source rule (Kyle, 2026-12-07).

## (c) SPEC §3.5 path and publication wording

Four separate points. The code already does the recommended option in each case.

### (c1) `os.lstat` versus a checked handle (R1-SEC-2, R4 SEC)

Line 149 says "Check: `os.lstat`; refuse if `S_ISLNK` or `FILE_ATTRIBUTE_REPARSE_POINT`". An `lstat` then a later open is exactly the race SEC-2 reported.

- **A. Require the checked handle.** Open each component without following links, relative to its already-checked parent handle; check link, reparse, type and disk status on the opened object; list and read through that same handle. `os.lstat` is not required.
- B. Keep `os.lstat` as well as the handle check. This is a code change and adds no safety.

**Recommendation: A.** Also fix the README line 22 wording (FR-n2): a POSIX no-follow refusal at final open gives `input_unreadable`. Either document that, or map it to `input_not_regular`, which is a code change.

**Kyle's decision:** **A**, require the checked handle; fix the README line 22 wording (Kyle, 2026-12-07, answered with c2).

### (c2) `os.replace` versus exclusive publication (R1-SEC-1)

Line 151 says "`--out` must not exist; the write is atomic (temp file, fsync, `os.replace`)". But `os.replace` overwrites anything created in between.

- **A. Exclusive publication.** Write a sibling temp file and fsync it, then publish with a call that fails if the destination exists: `os.rename` on Windows, `os.link` then unlink of the temp on POSIX. Destination exists gives `output_exists`. A filesystem without hard links gives `output_unwritable`, failing closed.
- B. Keep `os.replace`. This brings back SEC-1.

**Recommendation: A.** Also fix the `cli.py:148` comment (FR-n1): on POSIX, temp cleanup after a successful link is best effort.

**Kyle's decision:** **A**, exclusive publication; fix the `cli.py:148` comment (Kyle, 2026-12-07, answered with c1).

### (c3) Links at names the reader does not select

Line 148 says other names are "ignored and counted". Line 149 says "a symlink, junction or reparse point is refused". Should a stray link under `--subagents-dir` that does not match `agent-<id>.jsonl`, `workflows` or `<run>` block extraction?

- **A. Refuse links only on selected paths and their ancestors.** Unmatched names, links included, are counted in `files_ignored_name` and never opened (what the code does). The reader never reads through them.
- B. Refuse any link anywhere under `--subagents-dir`. This means type-checking every entry, and one stray link elsewhere blocks the whole session. It needs code, tests and a round.

**Recommendation: A.** Wording: "A link or reparse point on any path the reader opens is refused. Names the reader does not select are not opened and are counted in `files_ignored_name`, whatever their type."

**Kyle's decision:** **A**, ignore and count unmatched names (Kyle, 2026-12-07).

### (c4) Ancestors of the supplied paths

The reader anchors at the drive or share root and checks every component of `--transcript` and `--subagents-dir`, not only `workflows` and `<run>`. A user whose path goes through a junction or symlink, for example a redirected profile folder or a linked `.claude` directory, gets `input_not_regular` and has to pass the real path. Because paths are never printed, the error cannot say which component is the problem.

- **A. Check every component from the root** (what the code does). Strictest, no code change. README must tell users to pass the fully resolved path.
- B. Trust the supplied directory itself: open it once following links, then check everything below it relative to that handle. Just as safe against races below the anchor and easier for linked profiles, but it needs code, tests and a round.

**Recommendation: A for M1.** Add the "pass the resolved path" line to SPEC §3.5 and the README. Revisit with B if real use hits it.

**Kyle's decision:** **A**, check every component from the root; SPEC and README tell users to pass the resolved path (Kyle, 2026-12-07).

## (d) The oversized-line exception (R2-HON-1, R4 HON)

Line 150 says "A breach is a fixed refusal code with no partial output", and in the next sentence that a long line is skipped and counted. The README was fixed in `b4152f0`; the SPEC was not.

- **A. The line cap is the one exception that skips.** Wording: "Every cap except the line cap is a fixed refusal (§6.1) with no partial output. A line over the line cap is skipped to its newline in fixed-size chunks, counted once in `records_oversize`, and reading continues." Also reorder §3.2 to "oversize line, bad JSON, …" to match the reader (FR-n3). Bucket totals do not change.
- B. Make the line cap a refusal. One huge line then drops the whole session. Code change and round.

**Recommendation: A.**

**Kyle's decision:** **A**, the line cap is the one exception that skips; reorder §3.2 (Kyle, 2026-12-07).

## (e) Which pin becomes the accepted candidate

| Pin | State |
|---|---|
| **`87024cb`** (tree `3360e22d…`) | Contains every fix from R1 to R3. R4 found nothing new. Native Windows G1 and my run pass. |
| `b4152f0` | R3-ZOO-1 (blocking) still open. |
| `13d898d` | SEC-2 still open. |

**Recommendation: `87024cb`**, on these conditions:
1. The SPEC rev 3 wording from (a) to (d) is one docs-only commit, and the G3 rounds review the tree that has both that commit and `87024cb`'s code.
2. Getting the code onto the M1 branch needs your OK. `codex/hlusage-m1-sec2` is local and branches from `3424004`, while `claude/charming-golick-cc29d3` is at `3ad6918` (r1 packet). No merge is done here.
3. If any answer in (a) to (d) picks a code change, the accepted pin moves to the commit that implements it.

**Kyle's decision:** **`87024cb`**, under conditions 1 to 3 above (Kyle, 2026-12-07). Kyle separately approved option A on 2026-12-07: merge `87024cb` into `claude/charming-golick-cc29d3` without a fast-forward or rebase (Hivemind decision `mem_01M99J42N2HAR3MTNM`).

## (f) Who reviews the two D7 rounds

Not in the original list, but it decides whether the next rounds count. From R2 on, GPT Terra 6.1 both wrote and reviewed the traversal and publication code, SEC included. SPEC §15 line 560 plans fresh Sonnet lenses at high effort with SEC from another vendor (Q9).

- **A.** Five fresh Claude Sonnet lenses at high effort, and SEC from a vendor that wrote no M1 code (Antigravity), by Hivemind handoff.
- B. All six lenses fresh Claude Sonnet at high effort. Claude is another vendor relative to the GPT-written security code, but Claude built the rest of M1.
- C. Keep GPT reviewers. Same family as the fix builder.

**Recommendation: A.** Run the three native checks in (triage §5) before round 1 of 2. A round only counts if its SEC lens, or a named native run it relies on, ran the link test with the file-symlink cases.

**Kyle's decision:** **C**, keep GPT reviewers for the D7 rounds (Kyle, 2026-12-07). This departs from the SPEC §15 line 560 plan (Sonnet lenses, SEC from another vendor). Kyle is the SPEC owner, so the next round packet records it as an owner override.

## (g) D7: one clean round, and the final M1 pin

D7 asks for two consecutive clean, complete G3 rounds before M1 is accepted.
- The first D7 round found two Medium blockers, D7-R1-HON-01 and D7-R1-TST-01. `8c03851` fixes both.
- Round 1 was then restarted at `8c03851`, with six fresh GPT-6.2 Sol Medium lenses, per (f). It came back CLEAN, and both blockers were verified closed.
- Windows G1 at the pin: 122/122 focused, 15/15 importer, 890 of 892 full-suite tests passing with 2 skips, and the 13,416-byte golden matching with zero canary hits.
- Native SEC-2 checks covered:
  - Windows file symlinks, long paths and loopback UNC;
  - WSL symlinks, long paths and the 2,000/2,001-file cases.

**Kyle's decision:** one clean round satisfies D7 for `8c03851`. This is an owner exception to the two-round rule, and applies to this pin only. Codex first recorded it in Hivemind `mem_01M99QE9RGT5VXJNDV`.

In the Claude chat on 2026-12-08, Kyle was asked "Did you accept one clean G3 round as satisfying D7 for 8c03851?" He directed the records to be written: "Write a handout for codex to do those things".

Records, all completed on 2026-12-08:
- `hof_01M99QEK589NB4NNM1`: D7 satisfied.
- `hof_01M98MGB7MM3EJD900`: SEC-2 release hold closed.
- `hof_01M97791PHZ4DJFJ58`: M1 build accepted.

**Accepted pin:** `8c038510e4aeb4b6782f288e09af54367979efe4`, tree `0c1247668675ab5fb06d7b26e990a8e2a9365ab1`. The frozen `git archive` has SHA-256 `d2f48b2174ab50be5da37b4d062af5e2ecea109f2d13fe07901998deeda6cdc7`. The round's reports are indexed in `hof_01M99QEK589NB4NNM1`, starting from `d7-retry-r1-summary-and-findings.md`.

**Carried forward**, none blocking:
- Open Lows:
  - D7-R1-ZOO-01: extractor docs, deferred by Kyle.
  - D7-R1-DOC-01.
  - D7-R1-ZOO-03.
  - D7-R1-ZOO-04.
  - D7-R1-TST-02.
  - D7-RETRY-R1-TST-01.
- The fleet SIGTERM flush passed with the installed OpenTelemetry 1.45.2. It is untested with the archive-pinned 1.45.1.
