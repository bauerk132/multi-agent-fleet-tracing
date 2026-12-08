"""Command-line entry point for the Claude Code transcript usage reader.

Usage (run from the observability/ directory):
  python -m claude_transcript_usage extract --session <uuid> --transcript <main.jsonl>
      [--subagents-dir <dir>] --out <usage.json>

Refusals write no output file and leave any existing output file unchanged. Each
prints {"error": "<code>"} and exits 2, except no_rows (exit 1):

  session_invalid     --session is not a UUID
  input_unreadable    an input cannot be opened, listed or read
  input_name_invalid  the transcript base name is not <session>.jsonl
  input_not_regular   an input is a symlink, junction, reparse point, or not the kind of
                      object it should be (the file, or the directory)
  file_too_large      a file is more than MAX_FILE_BYTES
  too_many_files      more than MAX_SUBAGENT_FILES subagent files
  input_too_large     the files together are more than MAX_TOTAL_BYTES
  too_many_rows       more than MAX_ROWS rows
  output_exists       the --out path already exists; checked before any input is read
  output_too_large    the sidecar is more than MAX_OUTPUT_BYTES
  output_unwritable   the temp file cannot be written or moved onto the output path
  internal_error      an unexpected failure; nothing is printed about its cause
  no_rows             zero rows were kept (exit 1)

A success prints the sorted counters (all ints) as one JSON object and exits 0. Nothing
printed contains a path, an input value or a traceback. The write is atomic (temp file
in the output directory, fsync, and no-overwrite publication).

Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile

# Allow `python -m claude_transcript_usage` from the observability directory.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from claude_transcript_usage import _vocab, reader, sidecar  # noqa: E402

# Cap (16 MiB). Read as a module global at call time so tests can patch it.
MAX_OUTPUT_BYTES = 16 * 1024 * 1024

EXIT_OK = 0
EXIT_NO_ROWS = 1
EXIT_REFUSED = 2


class _Refusal(Exception):
    def __init__(self, code, exit_code=EXIT_REFUSED):
        Exception.__init__(self, code)
        self.code = code
        self.exit_code = exit_code


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # Fixed text: argparse would otherwise echo argument values.
        self.exit(EXIT_REFUSED, "error: invalid arguments\n")


def _remove_quietly(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _write_atomic(out_path, raw):
    out_dir = os.path.dirname(os.path.abspath(out_path))
    try:
        fd, temp = tempfile.mkstemp(dir=out_dir, prefix=".cu-extract-", suffix=".tmp")
    except OSError:
        raise _Refusal("output_unwritable")
    try:
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
        except OSError:
            raise _Refusal("output_unwritable")
        if os.path.lexists(out_path):
            raise _Refusal("output_exists")
        try:
            if os.name == "nt":
                os.rename(temp, out_path)
            else:
                os.link(temp, out_path)
        except FileExistsError:
            raise _Refusal("output_exists")
        except OSError:
            raise _Refusal("output_unwritable")
    finally:
        _remove_quietly(temp)


def _extract(session, transcript, subagents_dir, out_path):
    if os.path.lexists(out_path):
        raise _Refusal("output_exists")
    if _vocab.UUID_RE.fullmatch(session) is None:
        raise _Refusal("session_invalid")
    name = os.path.basename(transcript)
    # SPEC 3.5: the base name is <session>.jsonl, compared after lower-casing the UUID only.
    if not name.endswith(".jsonl") or name[:-len(".jsonl")].lower() != session.lower():
        raise _Refusal("input_name_invalid")
    try:
        result = reader.read_session(session, transcript, subagents_dir)
    except reader.ReaderError as refusal:
        if refusal.code not in _vocab.REFUSAL_CODES:
            raise _Refusal("internal_error")
        raise _Refusal(refusal.code)
    if not result.rows:
        raise _Refusal("no_rows", EXIT_NO_ROWS)
    doc = sidecar.build(result.session_id, result.counters, result.rows)
    raw = sidecar.serialize(doc)
    if len(raw) > MAX_OUTPUT_BYTES:
        raise _Refusal("output_too_large")
    _write_atomic(out_path, raw)
    print(json.dumps(result.counters, sort_keys=True))
    return EXIT_OK


def main(argv=None):
    """Run the CLI and return the exit code (0 ok, 1 no rows, 2 refused)."""
    parser = _Parser(prog="claude_transcript_usage")
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    p_extract = sub.add_parser("extract", help="extract token usage from one session's transcripts")
    p_extract.add_argument("--session", required=True)
    p_extract.add_argument("--transcript", required=True)
    p_extract.add_argument("--subagents-dir")
    p_extract.add_argument("--out", required=True)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_REFUSED
    try:
        return _extract(args.session, args.transcript, args.subagents_dir, args.out)
    except _Refusal as refusal:
        print(json.dumps({"error": refusal.code}, sort_keys=True))
        return refusal.exit_code
    except Exception:
        # Defence in depth: any other failure is a fixed code, never a traceback or an
        # echo of input. POSIX temp cleanup after a successful link is best effort.
        print(json.dumps({"error": "internal_error"}, sort_keys=True))
        return EXIT_REFUSED
