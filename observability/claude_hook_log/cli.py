"""Command-line entry point for the Claude Code hook-log converter.

Usage (run from the observability/ directory):
  python -m claude_hook_log convert <in.jsonl> [<in2.jsonl> ...] [--session <uuid>] --out <out.json>

Refusals write no output file and leave any existing output file unchanged.
Each prints {"error": "<code>"} and exits 2, except no_spans (exit 1):

  input_too_large    the inputs together are more than MAX_TOTAL_BYTES bytes
  input_unreadable   an input cannot be opened or read
  internal_error     an unexpected failure during conversion or writing; nothing is
                     printed about its cause
  output_exists      the --out path already exists; checked before any input is read
  output_too_large   the serialized output is more than MAX_OUTPUT_BYTES
  output_unwritable  the temp file cannot be written or moved onto the output path
  session_invalid    --session is not a UUID
  span_id_collision  two distinct spans would share a span id
  too_many_spans     more than 10,000 spans
  no_spans           the conversion kept zero spans (exit 1)

A success prints the sorted counters (all ints) plus spans_written as one JSON
object and exits 0. Nothing printed contains a path, an input value or a
traceback. The write is atomic (temp file in the output directory, fsync,
os.replace), as in claude_code_plugin/cli.py.

Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile

# Allow `python -m claude_hook_log` from the observability directory.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from claude_hook_log import convert as convert_module  # noqa: E402

# Caps copied by value (16 MiB). Read as module globals at call time so tests can patch.
MAX_TOTAL_BYTES = 16 * 1024 * 1024
MAX_OUTPUT_BYTES = 16 * 1024 * 1024

EXIT_OK = 0
EXIT_NO_SPANS = 1
EXIT_REFUSED = 2


class _Refusal(Exception):
    def __init__(self, code, exit_code=EXIT_REFUSED):
        super().__init__(code)
        self.code = code
        self.exit_code = exit_code


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # Fixed text: argparse would otherwise echo argument values.
        self.exit(EXIT_REFUSED, "error: invalid arguments\n")


def _read_inputs(paths, limit):
    chunks = []
    remaining = limit
    for path in paths:
        try:
            with open(path, "rb") as handle:
                data = handle.read(remaining + 1)
        except OSError:
            raise _Refusal("input_unreadable")
        if len(data) > remaining:
            raise _Refusal("input_too_large")
        remaining -= len(data)
        chunks.append(data)
    return chunks


def _remove_quietly(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _write_atomic(out_path, raw):
    out_dir = os.path.dirname(os.path.abspath(out_path))
    try:
        fd, temp = tempfile.mkstemp(dir=out_dir, prefix=".hl-convert-", suffix=".tmp")
    except OSError:
        raise _Refusal("output_unwritable")
    moved = False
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
            os.replace(temp, out_path)
        except OSError:
            raise _Refusal("output_unwritable")
        moved = True
    finally:
        if not moved:
            _remove_quietly(temp)


def _convert(inputs, out_path, session):
    if os.path.lexists(out_path):
        raise _Refusal("output_exists")
    if session is not None and not convert_module.is_uuid(session):
        raise _Refusal("session_invalid")
    chunks = _read_inputs(inputs, MAX_TOTAL_BYTES)
    lines = []
    for chunk in chunks:
        lines.extend(chunk.splitlines())
    try:
        spans, counters = convert_module.convert_lines(lines, session)
    except convert_module.ConvertError as exc:
        raise _Refusal(exc.code)
    if not spans:
        raise _Refusal("no_spans", EXIT_NO_SPANS)
    raw = convert_module.serialize(spans)
    if len(raw) > MAX_OUTPUT_BYTES:
        raise _Refusal("output_too_large")
    _write_atomic(out_path, raw)
    result = dict(counters)
    result["spans_written"] = len(spans)
    print(json.dumps(result, sort_keys=True))
    return EXIT_OK


def main(argv=None):
    """Run the CLI and return the exit code (0 ok, 1 no spans, 2 refused)."""
    parser = _Parser(prog="claude_hook_log")
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    p_convert = sub.add_parser("convert", help="convert hook-log JSONL files to a span array")
    p_convert.add_argument("inputs", nargs="+")
    p_convert.add_argument("--session")
    p_convert.add_argument("--out", required=True)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_REFUSED
    try:
        return _convert(args.inputs, args.out, args.session)
    except _Refusal as refusal:
        print(json.dumps({"error": refusal.code}, sort_keys=True))
        return refusal.exit_code
    except Exception:
        # Defence in depth: any other failure is a fixed code, never a
        # traceback or an echo of input. _write_atomic has already removed
        # its temp file and no output file exists.
        print(json.dumps({"error": "internal_error"}, sort_keys=True))
        return EXIT_REFUSED
