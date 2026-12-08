"""Tests for claude_transcript_usage (M1: reader, sidecar, CLI). Synthetic fixtures only.

Run from observability/:  python -B -m unittest tests.test_claude_transcript_usage -v

Mutation table (SPEC 11.4, reader side). Each mutation of claude_transcript_usage that
the table names must make the named test fail. The M2 to M4 rows (converter, bridge,
pricing, gate) are out of M1 scope.

| Mutation                                                      | Killed by |
|---------------------------------------------------------------|-----------|
| Add text or input to the allow-list                           | TestPins.test_allowed_key_names_literal; TestCanary.test_canary_absent_from_sidecar_bytes |
| Remove the string-content drop                                | TestProjection.test_string_content_is_dropped_in_stage_one |
| Read a field of a skipped record type                         | TestCanary.test_skipped_types_never_yield_rows; test_canary_absent_from_sidecar_bytes |
| Let an exception message through the CLI                      | TestCanary.test_forced_exception_text_never_leaves |
| max to sum in dedupe                                          | TestRows.test_three_line_group_takes_max |
| max to "last line"                                            | TestRows.test_twice_written_second_copy_zeroed |
| Drop the sessionId filter                                     | TestRows.test_foreign_session_dropped |
| Drop the isSidechain routing                                  | TestRows.test_sidechain_routing |
| Accept bool as a token count                                  | TestRows.test_invalid_token_values_become_absent |
| > to >= at each cap                                           | TestCaps (test_line_cap, test_file_cap, test_total_cap, test_subagent_file_cap, test_row_cap, test_row_cap_inside_one_file, test_output_cap) |
| Allow recursion past the fixed workflow depth                 | TestPaths.test_workflow_depth_is_fixed |
| Position join used when a tool_result anchor exists           | TestRows.test_anchor_beats_position |
| Content type used as a prompt boundary                        | TestRows.test_prompt_boundary_is_prompt_id_change |
| Position derived from the last line of a group                | TestRows.test_position_comes_from_first_line_of_group |
| > to >= at the 32 MiB line cap                                | TestCaps.test_line_cap |
| Keep <synthetic> rows                                         | TestRows.test_synthetic_dropped_before_field_checks |
| Skip cross-file dedupe                                        | TestRows.test_cross_file_group_is_merged |
| Accept an agentId that differs from the file name             | TestRows.test_agent_id_must_match_file_name |
| Take agent_id from the first file                             | TestRows.test_cross_file_owner_conflict |
| Remove the symlink refusal                                    | TestPaths.test_reparse_points_refused |
| Pick one prompt id when two tool results disagree             | TestRows.test_two_prompt_ids_are_a_conflict |
| Bytes depend on file order or line order inside a group       | TestDeterminism |
| Drop the strict UTF-8 decode (lone surrogate bytes)           | TestEdgeRules.test_lone_surrogate_bytes_and_escape |
| Drop the extended-length prefix on Windows                    | TestPaths.test_long_path_opens |
"""

from __future__ import annotations

import ast
import calendar
import contextlib
import hashlib
import io
import json
import os
import random
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from claude_hook_log import convert as hook_convert  # noqa: E402
from claude_transcript_usage import _vocab, cli, reader, sidecar  # noqa: E402
from tests import claude_transcript_fixtures as fx  # noqa: E402

PKG = os.path.join(ROOT, "claude_transcript_usage")
GOLDEN = os.path.join(str(fx.FIXTURE_DIR), "expected_sidecar.json")
SID = fx.SESSION_ID
KEEP_REASON = "reason"

# Hand-derived from the committed fixture (see HLUSAGE-M1-B-done.md for the derivation).
EXPECTED_COUNTERS = {
    "files_ignored_name": 3, "files_read": 3, "files_subagent": 1, "files_workflow": 1,
    "group_zero_copies": 2, "records_agent_mismatch": 2, "records_bad_json": 3,
    "records_foreign_session": 2, "records_oversize": 0, "records_read": 80,
    "records_sidechain_in_main": 1, "records_skipped_ai_title": 1,
    "records_skipped_api_request": 1, "records_skipped_api_request_blob": 1,
    "records_skipped_attachment": 1, "records_skipped_cost_state": 1,
    "records_skipped_derived_from": 1, "records_skipped_file_history": 2,
    "records_skipped_last_prompt": 1, "records_skipped_other": 1,
    "records_skipped_queue_operation": 1, "records_skipped_system": 2,
    "rows_field_invalid": 13, "rows_model_conflict": 0, "rows_no_id": 1,
    "rows_owner_conflict": 1, "rows_prompt_conflict": 1, "rows_prompt_none": 1,
    "rows_prompt_position": 28, "rows_prompt_tool_result": 5, "rows_speed_conflict": 0,
    "rows_synthetic_dropped": 1, "rows_written": 35,
}

_TMP_ROOTS = []


def setUpModule():
    pass


def tearDownModule():
    for path in _TMP_ROOTS:
        shutil.rmtree(_ext(path), ignore_errors=True)


def _ext(path):
    """Extended-length form on Windows, so long test paths can be created and removed."""
    if os.name != "nt":
        return path
    full = os.path.abspath(path)
    return full if full.startswith("\\\\?\\") else "\\\\?\\" + full


def make_tmp(prefix="cu_test_"):
    path = tempfile.mkdtemp(prefix=prefix)
    _TMP_ROOTS.append(path)
    return path


def sha_key(kind, value):
    """The row_key formula, written independently of the reader."""
    return hashlib.sha256(kind.encode("ascii") + b"\x00" + value.encode("ascii")).hexdigest()[:16]


def key_of(fixture_key):
    return sha_key("req" if fixture_key.startswith("req_") else "msg", fixture_key)


_TREE = {}


def fixture_tree():
    """The fixture tree, built once per run into a temp dir whose name carries a canary."""
    if not _TREE:
        root = make_tmp("CANARY_root_")
        _TREE.update(fx.build_tree(root))
        _TREE["root"] = root
    return _TREE


def read_fixture(**kwargs):
    tree = fixture_tree()
    return reader.read_session(SID, str(tree["main"]), str(tree["subagents_dir"]), **kwargs)


def doc_of(result):
    return sidecar.build(result.session_id, result.counters, result.rows)


def bytes_of(result):
    return sidecar.serialize(doc_of(result))


def rows_by_key(result):
    return {row["row_key"]: row for row in result.rows}


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


def run_cli_subprocess(argv):
    proc = subprocess.run([sys.executable, "-B", "-m", "claude_transcript_usage"] + list(argv),
                          cwd=ROOT, capture_output=True)
    return proc.returncode, proc.stdout, proc.stderr


# --- minimal record builders for the small transcripts the tests write ---------------

DEFAULT_TS = "2026-12-05T09:00:01.000Z"
P = ["3f0c2a1e-1b2c-4d3e-8f40-a1b2c3d4e5%02d" % n for n in range(20)]
MODEL = "claude-haiku-5-5"


def usage_block(inp=1, out=1, cache_read=0, cache_write=0, c5=0, c1=0, speed=None):
    usage = {"input_tokens": inp, "output_tokens": out, "cache_read_input_tokens": cache_read,
             "cache_creation_input_tokens": cache_write,
             "cache_creation": {"ephemeral_5m_input_tokens": c5, "ephemeral_1h_input_tokens": c1}}
    if speed is not None:
        usage["speed"] = speed
    return usage


def asst(mid, *, inp=1, out=1, model=MODEL, ts=DEFAULT_TS, tools=(), session=SID,
         sidechain=False, agent=None, rid=None, usage=None, extra=None, msg_extra=None,
         drop_message_id=False):
    message = {"model": model, "usage": usage if usage is not None else usage_block(inp, out),
               "content": [{"type": "tool_use", "id": tool, "name": "CANARY/name"} for tool in tools]}
    if not drop_message_id:
        message["id"] = mid
    if msg_extra:
        message.update(msg_extra)
    rec = {"type": "assistant", "sessionId": session, "isSidechain": sidechain,
           "timestamp": ts, "message": message}
    if rid is not None:
        rec["requestId"] = rid
    if agent is not None:
        rec["agentId"] = agent
    if extra:
        rec.update(extra)
    return rec


def usr(prompt, *, results=(), session=SID, sidechain=False, agent=None, extra=None):
    rec = {"type": "user", "sessionId": session, "isSidechain": sidechain,
           "message": {"content": [{"type": "tool_result", "tool_use_id": tool,
                                    "content": "CANARY/result"} for tool in results]}}
    if prompt is not None:
        rec["promptId"] = prompt
    if agent is not None:
        rec["agentId"] = agent
    if extra:
        rec.update(extra)
    return rec


def jl(*records):
    out = b""
    for record in records:
        out += (record if isinstance(record, bytes) else json.dumps(record, sort_keys=True).encode("ascii")) + b"\n"
    return out


class Mini:
    """A small transcript tree in a temp dir: main file plus optional subagent files."""

    def __init__(self, test, main, flat=None, workflow=None):
        self.root = make_tmp("cu_mini_")
        self.main = os.path.join(self.root, SID + ".jsonl")
        self.sub = os.path.join(self.root, SID, "subagents")
        with open(self.main, "wb") as handle:
            handle.write(main)
        os.makedirs(self.sub)
        for agent, data in (flat or {}).items():
            with open(os.path.join(self.sub, "agent-" + agent + ".jsonl"), "wb") as handle:
                handle.write(data)
        for (run, agent), data in (workflow or {}).items():
            folder = os.path.join(self.sub, "workflows", run)
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, "agent-" + agent + ".jsonl"), "wb") as handle:
                handle.write(data)

    def read(self):
        return reader.read_session(SID, self.main, self.sub)

    def rows(self):
        return self.read().rows


def only_row(result):
    assert len(result.rows) == 1, len(result.rows)
    return result.rows[0]


# =========================================================================================
# Rows, dedupe and the turn join (SPEC 4 and 5.1)
# =========================================================================================


class TestRoutingInvalidAccounting(unittest.TestCase):
    def test_invalid_sidechain_counts_only_on_consulted_rows(self):
        cases = (
            (jl(usr(P[1]), asst("msg_a", extra={"isSidechain": "false"})), 1, P[1], "position"),
            (jl(usr(P[1], extra={"isSidechain": 1}), asst("msg_a")), 1, P[1], "position"),
            (jl(usr(P[1], extra={"isSidechain": "bad"}), usr(P[2]), asst("msg_a")), 0, P[2], "position"),
            (jl(usr(P[1], extra={"isSidechain": []}),
                asst("msg_a", extra={"isSidechain": "bad", "timestamp": "bad"})), 1, P[1], "position"),
            (jl(asst("msg_a", tools=("toolu_1",)),
                usr(P[2], results=("toolu_1",), extra={"isSidechain": "bad"})), 1, P[2], "tool_result"),
        )
        for data, expected, prompt, basis in cases:
            with self.subTest(data=data):
                mini = Mini(self, data)
                out = os.path.join(mini.root, "out.json")
                code, stdout, stderr = run_cli(["extract", "--session", SID,
                    "--transcript", mini.main, "--subagents-dir", mini.sub, "--out", out])
                self.assertEqual((code, stderr), (0, ""))
                with open(out, "rb") as handle:
                    doc = json.load(handle)
                self.assertEqual(json.loads(stdout)["rows_field_invalid"], expected)
                self.assertEqual(doc["counters"]["rows_field_invalid"], expected)
                self.assertEqual(len(doc["rows"]), 1)
                self.assertEqual((doc["rows"][0]["prompt_id"], doc["rows"][0]["prompt_id_basis"]),
                                 (prompt, basis))


class TestRows(unittest.TestCase):
    def test_expected_rows_match_hand_computed(self):
        result = read_fixture()
        rows = rows_by_key(result)
        names = [k for k in fx.EXPECTED if not k.startswith("_")]
        self.assertEqual(len(rows), len(names))
        for name in names:
            row = rows[key_of(name)]
            expected = fx.EXPECTED[name]
            for field, value in expected.items():
                self.assertEqual(row[field], value, (name, field))

    def test_dropped_ids_never_appear(self):
        rows = rows_by_key(read_fixture())
        for name in fx.EXPECTED["_dropped"]:
            if re.fullmatch(r"(msg|syn)_[A-Za-z0-9_]+", name):
                self.assertNotIn(sha_key("msg", name), rows, name)
        total_output = sum(row["output"] or 0 for row in rows.values())
        self.assertLess(total_output, 7777)

    def test_fixture_counters_are_hand_computed(self):
        result = read_fixture()
        self.assertEqual(result.counters, dict({n: 0 for n in _vocab.COUNTER_NAMES}, **EXPECTED_COUNTERS))
        c = result.counters
        buckets = sum(v for k, v in c.items() if k.startswith("records_") and k != "records_read")
        self.assertEqual(c["records_read"], buckets + result.records_kept)
        self.assertEqual(c["rows_written"], sum(c[k] for k in (
            "rows_prompt_tool_result", "rows_prompt_position", "rows_prompt_none", "rows_prompt_conflict")))

    def test_approved_model_and_agent_labels_are_output_metadata(self):
        label = "novel-model_v2:alpha+1"
        agent = "New_Agent-7"
        data = jl(usr(P[1], sidechain=True, agent=agent),
                  asst("msg_a", model=label, sidechain=True, agent=agent))
        result = Mini(self, b"", flat={agent: data}).read()
        row = only_row(result)
        self.assertEqual((row["model"], row["agent_id"]), (label, agent))
        invalid = Mini(self, jl(usr(P[1]), asst("msg_b", model="Bad label"))).read()
        self.assertIsNone(only_row(invalid)["model"])
        self.assertEqual(invalid.counters["rows_field_invalid"], 1)

    def test_user_invalid_metadata_is_scoped_to_consulted_source(self):
        cases = [
            (jl(usr("bad"), asst("msg_a")), 1),
            (jl(usr(P[1], results=("bad id",)), asst("msg_a")), 1),
            (jl(usr("bad", results=("bad id",)), asst("msg_a")), 1),
            (jl(usr(None), asst("msg_a")), 0),
            (jl(usr("bad"), usr(P[1]), asst("msg_a")), 0),
            (jl(usr(P[1], results=("tool_ok",)), usr("bad"),
                asst("msg_a", tools=("tool_ok",))), 0),
            (jl(usr(P[1], results=("tool_ok", "bad id")), usr(P[2]),
                asst("msg_a", tools=("tool_ok",))), 1),
        ]
        for data, expected in cases:
            with self.subTest(expected=expected, data=data):
                result = Mini(self, data).read()
                self.assertEqual(result.counters["rows_field_invalid"], expected)

    def test_three_line_group_takes_max(self):
        # Hand total: outputs 10, 25, 40 -> 40; input, cache equal on all lines (sum would give 3000).
        row = rows_by_key(read_fixture())[key_of(fx.M_THREE)]
        self.assertEqual((row["input"], row["output"], row["cache_read"], row["cache_write"],
                          row["cache_write_5m"], row["cache_write_1h"]), (1000, 40, 5000, 200, 150, 50))

    def test_position_comes_from_first_line_of_group(self):
        # The orphan tool_result (P3) sits between lines 1 and 2; the first line follows P1.
        row = rows_by_key(read_fixture())[key_of(fx.M_THREE)]
        self.assertEqual((row["prompt_id"], row["prompt_id_basis"]), (fx.P1, "position"))
        self.assertNotEqual(row["prompt_id"], fx.P3)

    def test_twice_written_second_copy_zeroed(self):
        # Copy 1 is 900/300/4000, copy 2 all zero: max keeps the first, last-line gives zeros.
        row = rows_by_key(read_fixture())[key_of(fx.M_TWICE)]
        self.assertEqual((row["input"], row["output"], row["cache_read"]), (900, 300, 4000))
        self.assertEqual((row["cache_write"], row["cache_write_5m"], row["cache_write_1h"]), (0, 0, 0))
        self.assertEqual(read_fixture().counters["group_zero_copies"], 2)

    def test_anchor_beats_position(self):
        # Anchor result is P2; the nearest preceding user record is P3 (the orphan result).
        row = rows_by_key(read_fixture())[key_of(fx.M_MATCH)]
        self.assertEqual((row["prompt_id"], row["prompt_id_basis"]), (fx.P2, "tool_result"))

    def test_prompt_boundary_is_prompt_id_change(self):
        # Rec 07 is a tool_result record that changes promptId to P2; the next row follows it.
        row = rows_by_key(read_fixture())[key_of(fx.M_MISSING)]
        self.assertEqual((row["prompt_id"], row["prompt_id_basis"]), (fx.P2, "position"))
        # And a plain-text user record with no tool result: P6 (meta) is a user record too.
        row = rows_by_key(read_fixture())[key_of(fx.M_NOTOOL)]
        self.assertEqual(row["prompt_id"], fx.P6)

    def test_two_prompt_ids_are_a_conflict(self):
        row = rows_by_key(read_fixture())[key_of(fx.M_CONFLICT)]
        self.assertEqual((row["prompt_id"], row["prompt_id_basis"]), (None, None))
        self.assertEqual(row["tool_use_ids"], sorted([fx.TU_CONFLICT_1, fx.TU_CONFLICT_2]))
        self.assertEqual(read_fixture().counters["rows_prompt_conflict"], 1)

    def test_foreign_session_dropped(self):
        result = read_fixture()
        rows = rows_by_key(result)
        self.assertNotIn(sha_key("msg", fx.M_FOREIGN), rows)
        self.assertEqual(result.counters["records_foreign_session"], 2)
        # The foreign user record's promptId is never used: the next row takes P7 from rec 17.
        self.assertEqual(rows[key_of(fx.M_AFTER_FOREIGN)]["prompt_id"], fx.P7)

    def test_sidechain_routing(self):
        result = read_fixture()
        rows = rows_by_key(result)
        self.assertNotIn(sha_key("msg", fx.M_SIDECHAIN_MAIN), rows)
        self.assertEqual(result.counters["records_sidechain_in_main"], 1)
        # Subagent file: a record with isSidechain false is dropped.
        self.assertNotIn(sha_key("msg", fx.M_SUB_NOT_SIDECHAIN), rows)
        self.assertEqual(result.counters["records_agent_mismatch"], 2)
        main_output = sum(row["output"] or 0 for row in rows.values() if row["agent_id"] is None)
        self.assertLess(main_output, 7777)

    def test_synthetic_dropped_before_field_checks(self):
        result = read_fixture()
        self.assertNotIn(sha_key("msg", fx.M_SYNTH), rows_by_key(result))
        self.assertEqual(result.counters["rows_synthetic_dropped"], 1)
        # A synthetic record with garbage everywhere else still never touches the other counters.
        mini = Mini(self, jl(
            usr(P[1]),
            asst("syn_1", model="<synthetic>", ts="not a time", usage={"input_tokens": True},
                 drop_message_id=True),
            asst("msg_ok", inp=3, out=4)))
        result = mini.read()
        self.assertEqual(result.counters["rows_synthetic_dropped"], 1)
        self.assertEqual(result.counters["rows_no_id"], 0)
        self.assertEqual(result.counters["rows_field_invalid"], 0)
        self.assertEqual(len(result.rows), 1)

    def test_cross_file_group_is_merged(self):
        row = rows_by_key(read_fixture())[key_of(fx.M_CROSS_FILE)]
        self.assertEqual((row["input"], row["output"]), (100, 6))  # max of 5 (main) and 6 (flat)
        # Earliest timestamp over both files: flat file, fifth assistant line.
        self.assertEqual(row["ts_ns"], calendar.timegm((2026, 12, 5, 9, 0, 5)) * 10 ** 9)

    def test_cross_file_owner_conflict(self):
        result = read_fixture()
        row = rows_by_key(result)[key_of(fx.M_CROSS_FILE)]
        self.assertEqual((row["agent_id"], row["prompt_id"], row["prompt_id_basis"]), (None, None, None))
        self.assertEqual(result.counters["rows_owner_conflict"], 1)
        self.assertEqual(result.counters["rows_prompt_none"], 1)

    def test_agent_id_must_match_file_name(self):
        rows = rows_by_key(read_fixture())
        self.assertNotIn(sha_key("msg", fx.M_SUB_MISMATCH), rows)
        flat = rows[key_of(fx.M_SUB_TEXT)]
        self.assertEqual(flat["agent_id"], fx.AGENT_FLAT)
        wf = rows[key_of(fx.M_WF_TEXT)]
        self.assertEqual(wf["agent_id"], fx.AGENT_WORKFLOW)
        # A record with a matching agentId but a different one in the file name is dropped.
        mini = Mini(self, jl(asst("msg_m", ), usr(P[0])),
                    flat={"abc": jl(usr(P[0], sidechain=True, agent="abc"),
                                    asst("msg_a", sidechain=True, agent="abd"),
                                    asst("msg_b", sidechain=True, agent="abc"),
                                    asst("msg_c", sidechain=True))})
        result = mini.read()
        self.assertEqual({r["agent_id"] for r in result.rows}, {None, "abc"})
        self.assertEqual(result.counters["records_agent_mismatch"], 2)

    def test_invalid_token_values_become_absent(self):
        rows = rows_by_key(read_fixture())
        self.assertEqual(rows[key_of(fx.M_TOK_BOOL)]["cache_write"], None)  # True is not a count
        self.assertEqual(rows[key_of(fx.M_TOK_NEG)]["cache_read"], None)
        self.assertEqual(rows[key_of(fx.M_TOK_FLOAT)]["input"], None)
        self.assertEqual(rows[key_of(fx.M_TOK_STRING)]["output"], None)
        self.assertEqual(rows[key_of(fx.M_TOK_OVER)]["input"], None)
        self.assertEqual(rows[key_of(fx.M_TOK_EDGE)]["input"], 10 ** 12)
        self.assertEqual(rows[key_of(fx.M_TOK_MISSING)]["input"], None)
        self.assertEqual(rows[key_of(fx.M_TOK_NULL)]["output"], None)
        # False is also a bool, not a count.
        row = only_row(Mini(self, jl(asst("msg_f", usage=usage_block(inp=False)))).read())
        self.assertIsNone(row["input"])

    def test_merge_rules_model_speed_bracket_ts(self):
        mini = Mini(self, jl(
            usr(P[1]),
            asst("msg_x", model="claude-opus-5-0", ts="2026-12-05T09:00:09.000Z",
                 usage=usage_block(speed="standard")),
            asst("msg_x", model="claude-haiku-5-5", ts="2026-12-05T09:00:03.500Z",
                 usage=usage_block(speed="fast"),
                 extra={"requestedModel": "claude-haiku-5-5[1m]"}),
            asst("msg_y", model="claude-opus-5-0", msg_extra={"model": "Bad Model"})))
        result = mini.read()
        by = rows_by_key(result)
        x = by[sha_key("msg", "msg_x")]
        self.assertIsNone(x["model"])
        self.assertIsNone(x["speed"])
        self.assertTrue(x["model_bracket"])  # logical OR
        self.assertEqual(x["ts_ns"], calendar.timegm((2026, 12, 5, 9, 0, 3)) * 10 ** 9 + 500000000)
        self.assertEqual(result.counters["rows_model_conflict"], 1)
        self.assertEqual(result.counters["rows_speed_conflict"], 1)
        self.assertIsNone(by[sha_key("msg", "msg_y")]["model"])
        self.assertEqual(result.counters["rows_field_invalid"], 1)

    def test_group_zero_copies_needs_a_nonzero_max(self):
        zero = usage_block(0, 0)
        result = Mini(self, jl(asst("msg_z", usage=zero), asst("msg_z", usage=zero))).read()
        self.assertEqual(result.counters["group_zero_copies"], 0)
        result = Mini(self, jl(asst("msg_z", usage=zero), asst("msg_z", inp=5), asst("msg_z", usage=zero))).read()
        self.assertEqual(result.counters["group_zero_copies"], 2)

    def test_tool_use_ids_are_a_sorted_union(self):
        result = Mini(self, jl(asst("msg_t", tools=("toolu_b", "toolu_a")),
                               asst("msg_t", tools=("toolu_c", "toolu_a")))).read()
        self.assertEqual(only_row(result)["tool_use_ids"], ["toolu_a", "toolu_b", "toolu_c"])

    def test_position_uses_nearest_user_record_even_without_a_valid_prompt_id(self):
        # A user record with no valid promptId is still the nearest preceding user record.
        result = Mini(self, jl(usr(P[1]), usr(None), asst("msg_p"))).read()
        row = only_row(result)
        self.assertEqual((row["prompt_id"], row["prompt_id_basis"]), (None, None))
        self.assertEqual(result.counters["rows_prompt_none"], 1)
        row = only_row(Mini(self, jl(asst("msg_p"), usr(P[1]))).read())
        self.assertEqual(row["prompt_id"], None)  # no preceding user record

    def test_tool_result_without_prompt_id_falls_back_to_position(self):
        result = Mini(self, jl(usr(P[1]), asst("msg_p", tools=("toolu_a",)),
                               usr(None, results=("toolu_a",)))).read()
        row = only_row(result)
        self.assertEqual((row["prompt_id"], row["prompt_id_basis"]), (P[1], "position"))

    def test_same_tool_id_with_two_prompt_ids_is_a_conflict(self):
        result = Mini(self, jl(usr(P[1]), asst("msg_p", tools=("toolu_a",)),
                               usr(P[2], results=("toolu_a",)), usr(P[3], results=("toolu_a",)))).read()
        row = only_row(result)
        self.assertEqual((row["prompt_id"], row["prompt_id_basis"]), (None, None))
        self.assertEqual(result.counters["rows_prompt_conflict"], 1)

    def test_prompt_ids_are_lower_cased_and_must_be_uuids(self):
        upper = P[4].upper()
        row = only_row(Mini(self, jl(usr(upper), asst("msg_p"))).read())
        self.assertEqual(row["prompt_id"], P[4])
        row = only_row(Mini(self, jl(usr("not-a-uuid"), asst("msg_p"))).read())
        self.assertIsNone(row["prompt_id"])

    def test_cross_file_prompt_agreement_and_conflict(self):
        both = jl(usr(P[1]), asst("msg_g"))
        sub = lambda prompt: jl(usr(prompt, sidechain=True, agent="aaa"), asst("msg_g", sidechain=True, agent="aaa"))
        # Owners differ, so prompt is nulled by the owner conflict; counted as owner conflict, not prompt conflict.
        result = Mini(self, both, flat={"aaa": sub(P[1])}).read()
        self.assertEqual(result.counters["rows_owner_conflict"], 1)
        self.assertEqual(result.counters["rows_prompt_conflict"], 0)
        # Same owner in two files is impossible; two workflow files with one agent id and different prompts.
        result = Mini(self, jl(usr(P[9])), flat={"aaa": sub(P[1])},
                      workflow={("run1", "aaa"): sub(P[2])}).read()
        row = only_row(result)
        self.assertEqual((row["prompt_id"], row["prompt_id_basis"], row["agent_id"]), (None, None, "aaa"))
        self.assertEqual(result.counters["rows_prompt_conflict"], 1)
        # Agreeing prompts: basis is tool_result when either file gave tool_result.
        pos = jl(usr(P[1], sidechain=True, agent="aaa"), asst("msg_g", sidechain=True, agent="aaa"))
        tr = jl(usr(P[1], sidechain=True, agent="aaa", results=("toolu_q",)),
                asst("msg_g", sidechain=True, agent="aaa", tools=("toolu_q",)))
        result = Mini(self, jl(usr(P[9])), flat={"aaa": pos}, workflow={("run1", "aaa"): tr}).read()
        row = only_row(result)
        self.assertEqual((row["prompt_id"], row["prompt_id_basis"]), (P[1], "tool_result"))

    def test_row_key_formula_and_ordering(self):
        result = read_fixture()
        for row in result.rows:
            self.assertRegex(row["row_key"], r"^[0-9a-f]{16}$")
        doc = doc_of(result)
        keys = [(r["ts_ns"] is None, r["ts_ns"] or 0, r["row_key"]) for r in doc["rows"]]
        self.assertEqual(keys, sorted(keys))
        # nulls last
        rows = Mini(self, jl(asst("msg_n", ts="garbage"), asst("msg_o"))).read().rows
        built = sidecar.build(SID, {n: 0 for n in _vocab.COUNTER_NAMES}, rows)["rows"]
        self.assertEqual([r["ts_ns"] is None for r in built], [False, True])

    def test_row_values_hand_computed_spot_checks(self):
        by = rows_by_key(read_fixture())
        self.assertEqual(by[key_of(fx.M_SUB_TOOL)]["tool_use_ids"], [fx.TU_SUBAGENT])
        self.assertEqual(by[key_of(fx.M_WF_TOOL)]["tool_use_ids"], [fx.TU_WORKFLOW])
        self.assertEqual(by[key_of(fx.M_TWICE)]["tool_use_ids"], [fx.TU_TWICE])
        self.assertEqual(by[key_of(fx.M_SPACED_TOOL)]["tool_use_ids"], [])
        base = calendar.timegm((2026, 12, 5, 9, 0, 0)) * 10 ** 9
        self.assertEqual(by[key_of(fx.M_WF_TEXT)]["ts_ns"], base + 1 * 10 ** 9)
        self.assertEqual(by[key_of(fx.M_SUB_TOOL)]["ts_ns"], base + 2 * 10 ** 9)
        self.assertIsNone(by[key_of(fx.M_TS_INT)]["ts_ns"])
        # Main file: M_THREE is the first assistant line, its earliest line is second 1.
        self.assertEqual(by[key_of(fx.M_THREE)]["ts_ns"], base + 1 * 10 ** 9)
        for row in by.values():
            self.assertIsNone(row["cost_micro_usd"])


# =========================================================================================
# Edge rules (coordinator rulings and small mechanical choices; listed in the README)
# =========================================================================================


class TestEdgeRules(unittest.TestCase):
    def test_empty_line_is_bad_json(self):  # ruling 3
        result = Mini(self, jl(asst("msg_a")) + b"\n" + b"   \n" + jl(asst("msg_b"))).read()
        self.assertEqual(result.counters["records_bad_json"], 2)
        self.assertEqual(result.counters["records_read"], 4)
        self.assertEqual(len(result.rows), 2)

    def test_lone_surrogate_bytes_and_escape(self):  # ruling 4
        bad = b'{"type":"assistant","sessionId":"' + SID.encode() + b'","message":{"id":"msg_\xed\xa0\x80"}}\n'
        result = Mini(self, bad + jl(asst("msg_ok"))).read()
        self.assertEqual(result.counters["records_bad_json"], 1)
        self.assertEqual(len(result.rows), 1)
        # An escaped lone surrogate decodes: the id field fails its check.
        esc = (b'{"type":"assistant","sessionId":"' + SID.encode()
               + b'","requestId":"req_ok","message":{"id":"msg_\\ud800","model":"claude-haiku-5-5",'
               b'"usage":{"input_tokens":4,"output_tokens":5}}}\n')
        result = Mini(self, esc).read()
        row = only_row(result)
        self.assertEqual(row["row_key"], sha_key("req", "req_ok"))
        self.assertEqual(result.counters["rows_field_invalid"], 1)
        esc_only = esc.replace(b'"requestId":"req_ok",', b"")
        result = Mini(self, esc_only).read()
        self.assertEqual(result.rows, [])
        self.assertEqual(result.counters["rows_no_id"], 1)
        self.assertEqual(result.counters["records_bad_json"], 0)

    def test_sidechain_non_bool_is_absent(self):  # ruling 5
        main = jl(usr(P[1]), asst("msg_s", extra={"isSidechain": "true"}))
        self.assertEqual(len(Mini(self, main).read().rows), 1)
        flat = {"aaa": jl(asst("msg_f", sidechain=True, agent="aaa", extra={"isSidechain": "true"}),
                          asst("msg_g", sidechain=True, agent="aaa", extra={"isSidechain": 1}))}
        result = Mini(self, main, flat=flat).read()
        self.assertEqual(result.counters["records_agent_mismatch"], 2)

    def test_session_id_absent_or_invalid_is_foreign(self):  # ruling 7
        records = [asst("msg_a", session=None), asst("msg_b", session="not-a-uuid"),
                   asst("msg_c", session=123), usr(P[1], session=None), asst("msg_d", session=SID.upper())]
        records[0].pop("sessionId")
        records[3].pop("sessionId")
        result = Mini(self, jl(*records)).read()
        self.assertEqual(result.counters["records_foreign_session"], 4)
        self.assertEqual(len(result.rows), 1)  # the upper-case form of the same UUID is the same session

    def test_tool_id_check_matches_converter_rules(self):  # ruling 6
        spaced = "toolu_has space"
        result = Mini(self, jl(usr(P[1]), asst("msg_a", tools=(spaced,)), usr(P[2], results=(spaced,)))).read()
        row = only_row(result)
        self.assertEqual(row["tool_use_ids"], [])
        self.assertEqual((row["prompt_id"], row["prompt_id_basis"]), (P[1], "position"))
        self.assertEqual(result.counters["rows_field_invalid"], 1)

    def test_null_is_absent_not_invalid(self):
        rec = asst("msg_a", rid=None, usage=dict(usage_block(), speed=None))
        rec["requestId"] = None
        rec["requestedModel"] = None
        rec["message"]["usage"]["output_tokens"] = None
        result = Mini(self, jl(rec)).read()
        self.assertEqual(result.counters["rows_field_invalid"], 0)
        self.assertIsNone(only_row(result)["output"])

    def test_wrong_typed_message_pieces(self):
        for message in (None, "text", [1], 5):
            rec = {"type": "assistant", "sessionId": SID, "isSidechain": False,
                   "requestId": "req_ok", "message": message}
            result = Mini(self, jl(rec)).read()
            row = only_row(result)
            self.assertEqual(row["row_key"], sha_key("req", "req_ok"))
            self.assertIsNone(row["input"])
        rec = asst("msg_a", usage=["not", "a", "dict"])
        result = Mini(self, jl(rec)).read()
        self.assertEqual(result.counters["rows_field_invalid"], 1)
        rec = asst("msg_a")
        rec["message"]["usage"]["cache_creation"] = 7
        result = Mini(self, jl(rec)).read()
        self.assertEqual(result.counters["rows_field_invalid"], 1)
        self.assertIsNone(only_row(result)["cache_write_5m"])

    def test_non_object_and_untyped_lines_are_skipped_other(self):
        data = b"[1,2]\n5\n\"text\"\nnull\n" + jl({"sessionId": SID}, {"type": 7}, {"type": "Assistant"},
                                                  {"type": "x" * 41}, {"type": "system-extra"})
        result = Mini(self, data).read()
        self.assertEqual(result.counters["records_skipped_other"], 9)
        self.assertEqual(result.counters["records_skipped_system"], 0)
        self.assertEqual(result.counters["records_read"], 9)

    def test_skipped_type_counted_before_session_check(self):
        rec = {"type": "system", "sessionId": "not-a-uuid"}
        result = Mini(self, jl(rec)).read()
        self.assertEqual(result.counters["records_skipped_system"], 1)
        self.assertEqual(result.counters["records_foreign_session"], 0)

    def test_timestamp_forms(self):
        cases = {
            "2026-12-05T09:00:01Z": 1796461201 * 10 ** 9,
            "2026-12-05T09:00:01.5Z": 1796461201 * 10 ** 9 + 500000000,
            "2026-12-05T09:00:01.123456789Z": 1796461201 * 10 ** 9 + 123456789,
            "2026-12-05T10:30:01+01:30": 1796461201 * 10 ** 9,
            "2026-12-05T08:00:01-01:00": 1796461201 * 10 ** 9,
            "1970-01-01T00:00:00Z": 0,
            "2026-12-05 09:00:01Z": None,
            "2026-12-05T09:00:01": None,
            "2026-12-05T09:00:01.1234567891Z": None,
            "2026-13-05T09:00:01Z": None,
            "2026-12-05T25:00:01Z": None,
            "1969-12-31T23:59:59Z": None,
            "2026-12-05T09:00:01+24:00": None,
            "": None,
        }
        for text, ns in cases.items():
            self.assertEqual(reader._parse_ts(text), ns, text)
        for value in (5, 1.5, True, None, [], {}):
            self.assertIsNone(reader._parse_ts(value))

    def test_speed_and_bracket_forms(self):
        def one(speed=None, requested=None):
            rec = asst("msg_a", usage=usage_block(speed=speed))
            if requested is not None:
                rec["requestedModel"] = requested
            return only_row(Mini(self, jl(rec)).read())

        self.assertEqual(one("standard")["speed"], "standard")
        self.assertEqual(one("fast")["speed"], "other")
        self.assertEqual(one("")["speed"], "other")
        self.assertIsNone(one(None)["speed"])
        self.assertIsNone(one(5)["speed"])
        self.assertTrue(one(requested="claude-opus-5-0[1m]")["model_bracket"])
        self.assertFalse(one(requested="claude-opus-5-0")["model_bracket"])
        self.assertFalse(one(requested=7)["model_bracket"])
        self.assertFalse(one()["model_bracket"])

    def test_model_regex(self):
        for model, expect in (("claude-opus-5-0", "claude-opus-5-0"), ("claude-opus-5-0[1m]", None),
                              ("Claude", None), ("", None), ("a" * 64, "a" * 64), ("a" * 65, None),
                              ("-x", None), (12, None)):
            row = only_row(Mini(self, jl(asst("msg_a", model=model))).read())
            self.assertEqual(row["model"], expect, model)

    def test_id_regex_limits(self):
        row = only_row(Mini(self, jl(asst("a" * 128))).read())
        self.assertEqual(row["row_key"], sha_key("msg", "a" * 128))
        result = Mini(self, jl(asst("a" * 129))).read()
        self.assertEqual(result.rows, [])
        self.assertEqual(result.counters["rows_no_id"], 1)

    def test_assistant_without_usage_gives_all_none(self):
        rec = asst("msg_a")
        del rec["message"]["usage"]
        row = only_row(Mini(self, jl(rec)).read())
        for name in _vocab.TOKEN_KEYS:
            self.assertIsNone(row[name])

    def test_main_file_ignores_agent_id(self):
        row = only_row(Mini(self, jl(asst("msg_a", agent="whatever"))).read())
        self.assertIsNone(row["agent_id"])

    def test_deep_json_is_bad_json_not_a_crash(self):
        deep = b"[" * 200000 + b"]" * 200000 + b"\n"
        result = Mini(self, deep + jl(asst("msg_ok"))).read()
        self.assertEqual(result.counters["records_bad_json"], 1)
        self.assertEqual(len(result.rows), 1)
        big_number = b'{"type":"assistant","sessionId":"' + SID.encode() + b'","x":' + b"9" * 5000 + b"}\n"
        result = Mini(self, big_number).read()
        self.assertEqual(result.counters["records_bad_json"], 1)

    def test_duplicate_keys_last_wins_and_bom(self):
        dup = (b'{"type":"assistant","type":"user","sessionId":"' + SID.encode() + b'","promptId":"'
               + P[1].encode() + b'","message":{"content":[]}}\n')
        self.assertEqual(len(Mini(self, dup + jl(asst("msg_a"))).read().rows), 1)
        result = Mini(self, b"\xef\xbb\xbf" + jl(asst("msg_a"))).read()
        self.assertEqual(result.counters["records_bad_json"], 1)

    def test_crlf_lines(self):
        data = jl(usr(P[1]), asst("msg_a")).replace(b"\n", b"\r\n")
        row = only_row(Mini(self, data).read())
        self.assertEqual(row["prompt_id"], P[1])

    def test_last_line_without_newline(self):
        data = jl(usr(P[1])) + json.dumps(asst("msg_a")).encode("ascii")
        self.assertEqual(only_row(Mini(self, data).read())["prompt_id"], P[1])

    def test_nothing_after_oversize_line_is_lost(self):
        # See also TestCaps.test_line_cap.
        big = json.dumps(usr(P[1], extra={"junk": "x" * 3000})).encode("ascii") + b"\n"
        with mock.patch.object(reader, "MAX_LINE_BYTES", 1000), mock.patch.object(reader, "_SKIP_CHUNK", 64):
            result = Mini(self, big + jl(usr(P[2]), asst("msg_a"))).read()
        self.assertEqual(result.counters["records_oversize"], 1)
        self.assertEqual(result.counters["records_read"], 3)
        self.assertEqual(only_row(result)["prompt_id"], P[2])

    def test_files_read_counts_main_plus_subagent_files(self):
        result = Mini(self, jl(asst("msg_a")), flat={"a1": jl(), "a2": jl()},
                      workflow={("r1", "w1"): jl(), ("r2", "w2"): jl()}).read()
        c = result.counters
        self.assertEqual((c["files_read"], c["files_subagent"], c["files_workflow"]), (5, 2, 2))


# =========================================================================================
# Canary suite (SPEC 11.2)
# =========================================================================================


REFUSAL_ARGS = {}


class TestCanary(unittest.TestCase):
    def test_canary_absent_from_sidecar_bytes(self):
        raw = bytes_of(read_fixture())
        self.assertNotIn(b"CANARY", raw)
        with open(GOLDEN, "rb") as handle:
            self.assertNotIn(b"CANARY", handle.read())
        # The fixture itself is full of canaries, so the check can fail.
        with open(str(fixture_tree()["main"]), "rb") as handle:
            self.assertGreater(handle.read().count(b"CANARY"), 100)

    def test_canary_absent_from_cli_streams_on_success(self):
        tree = fixture_tree()
        out_dir = make_tmp("CANARY_out_")
        out_path = os.path.join(out_dir, "usage.json")
        argv = ["extract", "--session", SID, "--transcript", str(tree["main"]),
                "--subagents-dir", str(tree["subagents_dir"]), "--out", out_path]
        code, out, err = run_cli(argv)
        self.assertEqual(code, 0)
        self.assertNotIn("CANARY", out + err)
        with open(out_path, "rb") as handle:
            self.assertNotIn(b"CANARY", handle.read())
        os.remove(out_path)
        code, out, err = run_cli_subprocess(argv)
        self.assertEqual(code, 0)
        self.assertNotIn(b"CANARY", out + err)
        self.assertEqual(err, b"")
        self.assertEqual(set(json.loads(out)), set(_vocab.COUNTER_NAMES))
        self.assertTrue(all(isinstance(v, int) for v in json.loads(out).values()))

    def _refusal_cases(self):
        tree = fixture_tree()
        root = make_tmp("CANARY_refusal_")
        main = str(tree["main"])
        sub = str(tree["subagents_dir"])
        out = os.path.join(root, "out.json")
        existing = os.path.join(root, "exists.json")
        with open(existing, "wb") as handle:
            handle.write(b"keep")
        wrong_name = os.path.join(root, "CANARY_wrong.jsonl")
        with open(wrong_name, "wb") as handle:
            handle.write(b"x")
        dir_as_file = os.path.join(root, SID + ".jsonl")
        os.mkdir(dir_as_file)
        only_user = os.path.join(make_tmp("CANARY_nr_"), SID + ".jsonl")
        with open(only_user, "wb") as handle:
            handle.write(jl(usr(P[1])))
        base = ["extract", "--session", SID, "--transcript", main, "--subagents-dir", sub]
        missing = os.path.join(root, "CANARY_missing", SID + ".jsonl")
        main_size = os.path.getsize(main)
        return [
            ("output_exists", 2, base + ["--out", existing], {}),
            ("session_invalid", 2, ["extract", "--session", "CANARY-not-uuid", "--transcript", main, "--out", out], {}),
            ("input_name_invalid", 2, ["extract", "--session", SID, "--transcript", wrong_name, "--out", out], {}),
            ("input_unreadable", 2, ["extract", "--session", SID, "--transcript", missing, "--out", out], {}),
            ("input_not_regular", 2, ["extract", "--session", SID, "--transcript", dir_as_file, "--out", out], {}),
            ("file_too_large", 2, base + ["--out", out], {(reader, "MAX_FILE_BYTES"): main_size - 1}),
            ("too_many_files", 2, base + ["--out", out], {(reader, "MAX_SUBAGENT_FILES"): 1}),
            ("input_too_large", 2, base + ["--out", out], {(reader, "MAX_TOTAL_BYTES"): 100}),
            ("too_many_rows", 2, base + ["--out", out], {(reader, "MAX_ROWS"): 5}),
            ("output_too_large", 2, base + ["--out", out], {(cli, "MAX_OUTPUT_BYTES"): 100}),
            ("output_unwritable", 2, base + ["--out", os.path.join(root, "CANARY_nodir", "out.json")], {}),
            ("no_rows", 1, ["extract", "--session", SID, "--transcript", only_user, "--out", out], {}),
        ]

    def test_canary_absent_from_every_refusal(self):
        seen = set()
        for code_name, exit_code, argv, patches in self._refusal_cases():
            with contextlib.ExitStack() as stack:
                for (module, name), value in patches.items():
                    stack.enter_context(mock.patch.object(module, name, value))
                code, out, err = run_cli(argv)
            self.assertEqual(code, exit_code, code_name)
            self.assertEqual(out, json.dumps({"error": code_name}) + "\n", code_name)
            self.assertEqual(err, "", code_name)
            self.assertNotIn("CANARY", out + err)
            seen.add(code_name)
        self.assertEqual(seen | {"internal_error"}, set(_vocab.REFUSAL_CODES))
        # No refusal leaves an output file behind and the existing file is untouched.
        for code_name, _exit, argv, _patches in self._refusal_cases():
            out_path = argv[argv.index("--out") + 1]
            if code_name == "output_exists":
                with open(out_path, "rb") as handle:
                    self.assertEqual(handle.read(), b"keep")
            else:
                self.assertFalse(os.path.exists(out_path), code_name)

    def test_canary_absent_from_refusals_in_a_subprocess(self):
        for code_name, exit_code, argv, patches in self._refusal_cases():
            if patches:
                continue
            code, out, err = run_cli_subprocess(argv)
            self.assertEqual(code, exit_code, code_name)
            self.assertEqual(out.replace(b"\r\n", b"\n"), (json.dumps({"error": code_name}) + "\n").encode(), code_name)
            self.assertEqual(err, b"")

    def test_bad_arguments_print_fixed_text(self):
        for argv in (["extract", "--bogus", "CANARY_arg"], ["extract"], ["CANARY_cmd"], []):
            code, out, err = run_cli(argv)
            self.assertEqual(code, 2)
            self.assertNotIn("CANARY", out + err)
            self.assertEqual(err, "error: invalid arguments\n")

    def test_forced_exception_text_never_leaves(self):
        tree = fixture_tree()
        out_dir = make_tmp("CANARY_exc_")
        base = ["extract", "--session", SID, "--transcript", str(tree["main"]), "--out", os.path.join(out_dir, "o.json")]
        boom = RuntimeError("CANARY/forced/exception/text")
        for target in ((reader, "read_session"), (sidecar, "serialize"), (sidecar, "build"), (cli, "_write_atomic")):
            with mock.patch.object(target[0], target[1], side_effect=boom):
                code, out, err = run_cli(base)
            self.assertEqual((code, out, err), (2, '{"error": "internal_error"}\n', ""), target)
            self.assertFalse(os.path.exists(base[-1]))
        with mock.patch.object(reader, "ReaderError", side_effect=boom):
            pass
        # A ReaderError with an unknown code (a bug) is also a fixed code.
        with mock.patch.object(reader, "read_session", side_effect=reader.ReaderError("CANARY/code")):
            code, out, err = run_cli(base)
        self.assertEqual((code, out, err), (2, '{"error": "internal_error"}\n', ""))
        # Inside the per-line function: every exception becomes a counter.
        for exc in (ValueError("CANARY/v"), RecursionError("CANARY/r"), MemoryError("CANARY/m"),
                    UnicodeError("CANARY/u"), KeyError("CANARY/k"), json.JSONDecodeError("CANARY/j", "CANARY/doc", 0)):
            with mock.patch.object(json, "loads", side_effect=exc):
                result = read_fixture()
            self.assertEqual(result.counters["records_bad_json"], result.counters["records_read"])
            self.assertEqual(result.rows, [])
            self.assertNotIn(b"CANARY", json.dumps(result.counters).encode())
        with mock.patch.object(reader, "_assistant_event", side_effect=boom):
            result = read_fixture()
        self.assertEqual(result.rows, [])
        self.assertNotIn("CANARY", json.dumps(result.counters))
        # Same through the CLI in a subprocess is covered by the refusal tests; here: stderr stays empty.
        with mock.patch.object(json, "loads", side_effect=boom):
            code, out, err = run_cli(base)
        self.assertEqual((code, out, err), (1, '{"error": "no_rows"}\n', ""))

    def test_skipped_types_never_yield_rows(self):
        # Assistant-shaped records under every skipped type (and a novel one) read nothing.
        shaped = asst("msg_x", inp=9, out=9)
        records = []
        for rtype in list(_vocab.SKIPPED_TYPE_COUNTERS) + ["file-history-snapshot", "novel-kind"]:
            rec = dict(shaped, type=rtype)
            records.append(rec)
        records.append(dict(usr(P[1]), type="attachment"))
        result = Mini(self, jl(*records)).read()
        self.assertEqual(result.rows, [])
        self.assertEqual(result.records_kept, 0)
        self.assertEqual(result.counters["records_skipped_other"], 1)
        self.assertEqual(result.counters["records_read"], len(records))

    def test_new_content_field_appears_nowhere(self):
        # SEC's standing probe: add a new field with a marker everywhere; output must not change.
        tree = fixture_tree()
        baseline = bytes_of(read_fixture())
        copy_root = make_tmp("CANARY_probe_")
        fx.build_tree(copy_root)
        marker = "CANARY/probe/new-field"

        def inject(value, path):
            if isinstance(value, dict):
                out = {k: inject(v, path + "/" + k) for k, v in value.items()}
                out["zz_probe_" + str(len(path))] = marker + path
                out[marker + "/key" + path] = marker
                return out
            if isinstance(value, list):
                return [inject(v, path + "/i") for v in value]
            return value

        for dirpath, _dirs, files in os.walk(copy_root):
            for name in files:
                if not name.endswith(".jsonl"):
                    continue
                full = os.path.join(dirpath, name)
                with open(full, "rb") as handle:
                    lines = handle.read().split(b"\n")
                rebuilt = []
                for line in lines:
                    try:
                        # Strict decode first: json.loads(bytes) would accept surrogate bytes and a BOM.
                        rebuilt.append(json.dumps(inject(json.loads(line.decode("utf-8")), ""),
                                                  sort_keys=True).encode("ascii"))
                    except (ValueError, UnicodeError):
                        rebuilt.append(line)
                with open(full, "wb") as handle:
                    handle.write(b"\n".join(rebuilt))
        main = os.path.join(copy_root, SID + ".jsonl")
        sub = os.path.join(copy_root, SID, "subagents")
        result = reader.read_session(SID, main, sub)
        self.assertEqual(bytes_of(result), baseline)
        self.assertNotIn(b"CANARY", bytes_of(result))

    def test_string_typed_content_never_read(self):
        rec = asst("msg_a", msg_extra={"content": "CANARY/string/content"})
        raw = bytes_of(Mini(self, jl(rec, usr(P[1], extra={"message": {"content": "CANARY/user/string"}}))).read())
        self.assertNotIn(b"CANARY", raw)


# =========================================================================================
# Projection (SPEC 3.4)
# =========================================================================================


def walk_keys(value, found):
    if isinstance(value, dict):
        for key, child in value.items():
            found.add(key)
            walk_keys(child, found)
    elif isinstance(value, list):
        for child in value:
            walk_keys(child, found)


class TestProjection(unittest.TestCase):
    def test_skeleton_keys_are_a_subset_of_the_allow_list(self):
        tree = fixture_tree()
        total = 0
        for path in tree["files"]:
            if not str(path).endswith(".jsonl"):
                continue
            with open(path, "rb") as handle:
                for line in handle:
                    try:
                        skeleton = json.loads(line.decode("utf-8"), object_pairs_hook=reader._project)
                    except ValueError:
                        continue
                    found = set()
                    walk_keys(skeleton, found)
                    self.assertTrue(found <= _vocab.ALLOWED_KEY_NAMES, found - _vocab.ALLOWED_KEY_NAMES)
                    total += 1
        self.assertGreater(total, 70)

    def test_property_random_documents(self):
        rng = random.Random(20261206)
        names = sorted(_vocab.ALLOWED_KEY_NAMES) + ["text", "input", "thinking", "name", "cwd", "uuid",
                                                    "toolUseResult", "CANARY/key", "", "message "]

        def gen(depth):
            if depth > 4 or rng.random() < 0.3:
                return rng.choice([None, True, 5, 1.5, "CANARY/leaf", "", "x" * 30])
            if rng.random() < 0.3:
                return [gen(depth + 1) for _ in range(rng.randrange(4))]
            return {rng.choice(names): gen(depth + 1) for _ in range(rng.randrange(6))}

        for _ in range(400):
            text = json.dumps(gen(0))
            skeleton = json.loads(text, object_pairs_hook=reader._project)
            found = set()
            walk_keys(skeleton, found)
            self.assertTrue(found <= _vocab.ALLOWED_KEY_NAMES)

    def test_projection_inner_objects_first_and_dedups_keys(self):
        text = '{"type":"user","cwd":"CANARY","message":{"content":[{"type":"tool_result","content":"CANARY","x":{"id":"q"}}]}}'
        skeleton = json.loads(text, object_pairs_hook=reader._project)
        self.assertEqual(skeleton, {"type": "user", "message": {"content": [{"type": "tool_result"}]}})

    def test_string_content_is_dropped_in_stage_one(self):
        skeleton = json.loads('{"message":{"content":"CANARY/text","id":"i"},"content":"CANARY"}',
                              object_pairs_hook=reader._project)
        self.assertEqual(skeleton, {"message": {"id": "i"}})
        # A list content stays (stage two reads only type, id and tool_use_id from its blocks).
        skeleton = json.loads('{"message":{"content":[{"type":"text","text":"CANARY"}]}}',
                              object_pairs_hook=reader._project)
        self.assertEqual(skeleton, {"message": {"content": [{"type": "text"}]}})


# =========================================================================================
# Pins
# =========================================================================================

SAFE_CORPUS = [
    "toolu_01ABC", "toolu_01MATCHEDCALL00001", "a", "A1", "x" * 256, "x" * 257, "", " ",
    "toolu_has space", "toolu\tTab", "toolu\nNL", "toolu\x7f", "tool\x00u", "\ud800abc", "abc\udfff",
    "a@b.co", "user@example.com", "toolu_a@b", "Bearer abcdef", "bearer x", "sk-abcdef", "SK-abc",
    "ghp_abcdefghijklmnop12", "AKIAABCDEFGHIJKLMNOP", "api_key=abc", "token: abc", "password=1",
    "/etc/passwd", "C:\\x", "\\\\server\\share", "_leading", "-lead", ".dot", "a.b-c_d:e@f+g",
    "toolu_\u00e9", "toolu_\u65e5\u672c", "eyJhbGciOiJI.eyJzdWIiOiIx.abcdefgh",
    "-----BEGIN PRIVATE KEY-----", "toolu_01" + "Z" * 100, "toolu_01 ",
]


class TestPins(unittest.TestCase):
    def test_allowed_key_names_literal(self):
        self.assertEqual(_vocab.ALLOWED_KEY_NAMES, frozenset({
            "type", "sessionId", "isSidechain", "agentId", "timestamp", "promptId", "requestId",
            "requestedModel", "message", "id", "model", "usage", "content", "tool_use_id",
            "input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens",
            "cache_creation", "ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens", "speed"}))
        for forbidden in ("text", "input", "thinking", "signature", "name", "toolUseResult", "cwd",
                          "gitBranch", "version", "userType", "uuid", "parentUuid", "summary",
                          "isMeta", "isCompactSummary", "apiBlockIndex", "service_tier"):
            self.assertNotIn(forbidden, _vocab.ALLOWED_KEY_NAMES)

    def test_counter_names_literal(self):
        self.assertEqual(set(_vocab.COUNTER_NAMES), {
            "files_read", "files_subagent", "files_workflow", "files_ignored_name", "records_read",
            "records_bad_json", "records_oversize", "records_skipped_system", "records_skipped_attachment",
            "records_skipped_cost_state", "records_skipped_api_request", "records_skipped_api_request_blob",
            "records_skipped_derived_from", "records_skipped_ai_title", "records_skipped_queue_operation",
            "records_skipped_last_prompt", "records_skipped_file_history", "records_skipped_other",
            "records_foreign_session", "records_sidechain_in_main", "records_agent_mismatch",
            "rows_synthetic_dropped", "rows_no_id", "rows_field_invalid", "group_zero_copies",
            "rows_written", "rows_prompt_tool_result", "rows_prompt_position", "rows_prompt_none",
            "rows_prompt_conflict", "rows_model_conflict", "rows_speed_conflict", "rows_owner_conflict"})
        self.assertEqual(len(_vocab.COUNTER_NAMES), len(set(_vocab.COUNTER_NAMES)))

    def test_skipped_type_table_literal(self):
        self.assertEqual(_vocab.SKIPPED_TYPE_COUNTERS, {
            "system": "records_skipped_system", "attachment": "records_skipped_attachment",
            "cost-state": "records_skipped_cost_state", "api-request": "records_skipped_api_request",
            "api-request-blob": "records_skipped_api_request_blob",
            "derived-from": "records_skipped_derived_from", "ai-title": "records_skipped_ai_title",
            "queue-operation": "records_skipped_queue_operation", "last-prompt": "records_skipped_last_prompt"})
        self.assertEqual(_vocab.FILE_HISTORY_PREFIX, "file-history-")
        self.assertEqual(_vocab.FILE_HISTORY_COUNTER, "records_skipped_file_history")
        self.assertEqual(_vocab.OTHER_COUNTER, "records_skipped_other")

    def test_sidecar_key_sets_literal(self):
        self.assertEqual(_vocab.HEADER_KEYS, {"schema", "session_id", "price_table", "cost_basis", "counters", "rows"})
        self.assertEqual(_vocab.ROW_KEYS, {
            "row_key", "agent_id", "prompt_id", "prompt_id_basis", "ts_ns", "model", "tool_use_ids", "input",
            "output", "cache_read", "cache_write", "cache_write_5m", "cache_write_1h", "speed",
            "model_bracket", "cost_micro_usd"})
        self.assertEqual(_vocab.SCHEMA, "claude-usage/1")
        self.assertEqual(_vocab.TOKEN_KEYS, ("input", "output", "cache_read", "cache_write",
                                             "cache_write_5m", "cache_write_1h"))
        with open(GOLDEN, "rb") as handle:
            golden = json.loads(handle.read())
        self.assertEqual(set(golden), _vocab.HEADER_KEYS)
        self.assertEqual(set(golden["counters"]), set(_vocab.COUNTER_NAMES))
        for row in golden["rows"]:
            self.assertEqual(set(row), _vocab.ROW_KEYS)

    def test_refusal_codes_literal(self):
        self.assertEqual(set(_vocab.REFUSAL_CODES), {
            "session_invalid", "input_unreadable", "input_name_invalid", "input_not_regular",
            "file_too_large", "too_many_files", "input_too_large", "too_many_rows", "output_exists",
            "output_too_large", "output_unwritable", "internal_error", "no_rows"})

    def test_caps_literal(self):
        self.assertEqual(reader.MAX_FILE_BYTES, 256 * 1024 * 1024)
        self.assertEqual(reader.MAX_LINE_BYTES, 32 * 1024 * 1024)
        self.assertEqual(reader.MAX_SUBAGENT_FILES, 2000)
        self.assertEqual(reader.MAX_TOTAL_BYTES, 1024 ** 3)
        self.assertEqual(reader.MAX_ROWS, 40000)
        self.assertEqual(cli.MAX_OUTPUT_BYTES, 16 * 1024 * 1024)
        self.assertEqual(_vocab.MAX_TOKEN, 10 ** 12)

    def test_regexes_literal(self):
        self.assertEqual(_vocab.TYPE_RE.pattern, "[a-z][a-z0-9_-]{0,39}")
        self.assertEqual(_vocab.ID_RE.pattern, "[A-Za-z0-9_-]{1,128}")
        self.assertEqual(_vocab.AGENT_ID_RE.pattern, "[A-Za-z0-9_-]{1,64}")
        self.assertEqual(_vocab.RUN_RE.pattern, "[A-Za-z0-9_-]{1,64}")
        self.assertEqual(_vocab.MODEL_RE.pattern, "[a-z0-9][a-z0-9._:@+-]{0,63}")
        self.assertEqual(_vocab.AGENT_FILE_RE.pattern, r"agent-([A-Za-z0-9_-]{1,64})\.jsonl")

    def test_safe_text_pin_on_a_forty_string_corpus(self):
        self.assertEqual(len(SAFE_CORPUS), 40)
        verdicts = set()
        for value in SAFE_CORPUS + [5, None, [], b"toolu_x", 1.5, True]:
            mine = bool(_vocab.is_safe_tool_id(value))
            theirs = bool(hook_convert.safe_text(value, 256))
            self.assertEqual(mine, theirs, repr(value))
            verdicts.add(mine)
        self.assertEqual(verdicts, {True, False})
        for name in ("SAFE_METADATA_RE", "EMAIL_RE", "SECRET_VALUE_RE", "ABSOLUTE_PATH_RE"):
            self.assertEqual(getattr(_vocab, name).pattern, getattr(hook_convert, name).pattern, name)
            self.assertEqual(getattr(_vocab, name).flags, getattr(hook_convert, name).flags, name)
        self.assertEqual(_vocab.TOOL_ID_LIMIT, 256)

    def test_sidecar_check_refuses_open_key_sets(self):
        good = doc_of(read_fixture())
        self.assertTrue(sidecar.check(good))
        for mutate in (
            lambda d: d.update(extra=1),
            lambda d: d["counters"].update(extra=1),
            lambda d: d["rows"][0].update(extra=1),
            lambda d: d["rows"][0].update(input=True),
            lambda d: d["rows"][0].update(input=-1),
            lambda d: d["rows"][0].update(input=10 ** 12 + 1),
            lambda d: d["rows"][0].update(model_bracket=1),
            lambda d: d["rows"][0].update(cost_micro_usd=5),
            lambda d: d["rows"][0].update(speed="fast"),
            lambda d: d["rows"][0].update(prompt_id_basis="x"),
            lambda d: d["rows"][0].update(tool_use_ids=["b", "a"]),
            lambda d: d.update(price_table="v1"),
            lambda d: d.update(schema="claude-usage/2"),
            lambda d: d.update(session_id="x"),
        ):
            doc = json.loads(json.dumps(good))
            mutate(doc)
            self.assertFalse(sidecar.check(doc))
            with self.assertRaises(sidecar.SidecarError):
                sidecar.serialize(doc)


# =========================================================================================
# AST structure tests (SPEC 11.2)
# =========================================================================================


def parse(path):
    with open(path, "rb") as handle:
        return ast.parse(handle.read())


class TestAst(unittest.TestCase):
    def test_reader_imports_only_needed_stdlib(self):
        tree = parse(os.path.join(PKG, "reader.py"))
        imports, froms = set(), set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports |= {alias.name for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                froms.add((node.module, node.level))
        self.assertEqual(imports, {"contextlib", "datetime", "hashlib", "json", "os", "re", "stat", "ctypes", "ctypes.wintypes", "msvcrt", "ntpath"})
        self.assertEqual(froms, {("__future__", 0), (None, 1)})
        names = {alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.level == 1
                 for alias in node.names}
        self.assertEqual(names, {"_vocab"})

    def test_reader_has_no_output_or_record_echo(self):
        tree = parse(os.path.join(PKG, "reader.py"))
        banned_calls = {"print", "repr", "str", "ascii", "format", "eval", "exec", "input", "vars",
                        "locals", "globals", "dir", "breakpoint", "compile", "__import__"}
        banned_names = {"logging", "traceback", "sys", "warnings", "pprint", "inspect"}
        for node in ast.walk(tree):
            self.assertNotIsInstance(node, ast.JoinedStr)  # no f-string at all
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    self.assertNotIn(node.func.id, banned_calls)
                if isinstance(node.func, ast.Attribute):
                    self.assertNotIn(node.func.attr, {"format", "format_map", "exception", "print_exc", "error",
                                                      "warning", "info", "debug", "write", "with_traceback"})
            if isinstance(node, ast.Name):
                self.assertNotIn(node.id, banned_names)
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
                self.assertNotIsInstance(node.left, ast.Constant)  # no "%s" formatting
            if isinstance(node, ast.ExceptHandler):
                self.assertIsNone(node.name)  # an exception object is never bound
            if isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, {"doc", "args", "__traceback__", "__cause__", "__context__", "msg"})
            if isinstance(node, ast.Raise):
                self.assertIsNone(node.cause)

    def test_reader_raises_only_fixed_codes(self):
        tree = parse(os.path.join(PKG, "reader.py"))
        raised = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Raise):
                call = node.exc
                self.assertIsInstance(call, ast.Call)
                self.assertEqual(call.func.id, "ReaderError")
                self.assertEqual(len(call.args), 1)
                self.assertIsInstance(call.args[0], ast.Constant)
                raised.add(call.args[0].value)
        self.assertTrue(raised <= set(_vocab.REFUSAL_CODES))
        self.assertEqual(raised, {"input_unreadable", "input_not_regular", "file_too_large", "too_many_files",
                                  "input_too_large", "too_many_rows", "session_invalid"})

    def test_only_reader_opens_files_named_by_a_transcript(self):
        for name in ("cli.py", "sidecar.py", "_vocab.py", "__init__.py", "__main__.py"):
            tree = parse(os.path.join(PKG, name))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    func = node.func
                    if isinstance(func, ast.Name):
                        self.assertNotIn(func.id, {"open"}, name)
                    if isinstance(func, ast.Attribute):
                        self.assertNotIn(func.attr, {"open", "read_text", "read_bytes", "scandir", "listdir",
                                                     "walk", "iterdir", "glob", "rglob"}, name)
        # claude_hook_log never opens a transcript: convert.py has no file access at all.
        tree = parse(os.path.join(ROOT, "claude_hook_log", "convert.py"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.assertNotEqual(node.func.id, "open")

    def test_import_directions(self):
        for name in sorted(os.listdir(PKG)):
            if not name.endswith(".py"):
                continue
            tree = parse(os.path.join(PKG, name))
            for node in ast.walk(tree):
                mods = []
                if isinstance(node, ast.Import):
                    mods = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    mods = [node.module]
                for mod in mods:
                    self.assertNotIn(mod.split(".")[0], {"claude_hook_log", "agentscope_importer"}, name)
        hook_dir = os.path.join(ROOT, "claude_hook_log")
        for name in sorted(os.listdir(hook_dir)):
            if name.endswith(".py"):
                tree = parse(os.path.join(hook_dir, name))
                for node in ast.walk(tree):
                    mods = []
                    if isinstance(node, ast.Import):
                        mods = [alias.name for alias in node.names]
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        mods = [node.module]
                    for mod in mods:
                        self.assertNotEqual(mod.split(".")[0], "claude_transcript_usage", name)

    def test_cli_and_sidecar_imports(self):
        for name, allowed in (("cli.py", {"argparse", "json", "os", "sys", "tempfile", "claude_transcript_usage",
                                          "__future__"}),
                              ("sidecar.py", {"json", "__future__", None})):
            tree = parse(os.path.join(PKG, name))
            found = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    found |= {alias.name for alias in node.names}
                elif isinstance(node, ast.ImportFrom):
                    found.add(node.module)
            self.assertTrue(found <= allowed, (name, found))


# =========================================================================================
# Determinism (SPEC 4.8) and the golden sidecar
# =========================================================================================


def lines_of(path):
    with open(path, "rb") as handle:
        return handle.read().splitlines(keepends=True)


def permute_groups(lines, rotate):
    """Permute the contents of the slots one response group occupies (the first slot stays)."""
    groups = {}
    for index, line in enumerate(lines):
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and rec.get("type") == "assistant" and rec.get("sessionId") == SID:
            message = rec.get("message") or {}
            if message.get("model") != "<synthetic>" and isinstance(message.get("id"), str):
                groups.setdefault(message["id"], []).append(index)
    out = list(lines)
    changed = 0
    for slots in groups.values():
        if len(slots) > 1:
            contents = [lines[i] for i in slots]
            contents = contents[rotate % len(contents):] + contents[:rotate % len(contents)] if rotate else contents[::-1]
            for slot, content in zip(slots, contents):
                if out[slot] != content:
                    changed += 1
                out[slot] = content
    return b"".join(out), changed


class TestDeterminism(unittest.TestCase):
    def test_same_bytes_twice(self):
        self.assertEqual(bytes_of(read_fixture()), bytes_of(read_fixture()))

    def test_golden_matches_reader_output(self):
        with open(GOLDEN, "rb") as handle:
            self.assertEqual(bytes_of(read_fixture()), handle.read())

    def test_discovery_order_is_main_flat_then_workflows(self):
        visited = []
        original = reader._read_file
        def record(item, *args):
            visited.append(item.kind)
            return original(item, *args)
        with mock.patch.object(reader, "_read_file", side_effect=record):
            read_fixture()
        self.assertEqual(visited, ["main", "subagent", "workflow"])

    def test_lines_of_each_response_group_permuted(self):
        baseline = bytes_of(read_fixture())
        for rotate in (0, 1, 2):
            root = make_tmp("cu_perm_")
            tree = fx.build_tree(root)
            changed = 0
            for path in tree["files"]:
                if str(path).endswith(".jsonl"):
                    data, count = permute_groups(lines_of(path), rotate)
                    changed += count
                    with open(path, "wb") as handle:
                        handle.write(data)
            self.assertGreater(changed, 3)
            result = reader.read_session(SID, str(tree["main"]), str(tree["subagents_dir"]))
            self.assertEqual(bytes_of(result), baseline, rotate)

    def test_tool_result_only_fixture_survives_a_full_shuffle(self):
        records = [usr(P[1]), usr(P[2])]
        for n in range(6):
            tool = "toolu_%02d" % n
            prompt = P[1 + n % 2]
            records.append(asst("msg_%d" % n, inp=10 + n, out=20 + n, tools=(tool,),
                                ts="2026-12-05T09:00:%02d.000Z" % (n + 1)))
            records.append(asst("msg_%d" % n, inp=10 + n, out=30 + n, tools=(tool,),
                                ts="2026-12-05T09:00:%02d.500Z" % (n + 1)))
            records.append(usr(prompt, results=(tool,)))
        records.append({"type": "system", "sessionId": SID})
        records.append(asst("msg_f", session=fx.FOREIGN_SESSION_ID))
        lines = [json.dumps(r, sort_keys=True).encode("ascii") + b"\n" for r in records]
        baseline = bytes_of(Mini(self, b"".join(lines)).read())
        result = Mini(self, b"".join(lines)).read()
        self.assertEqual(result.counters["rows_prompt_tool_result"], 6)
        self.assertEqual(result.counters["rows_prompt_position"], 0)
        rng = random.Random(7)
        for _ in range(25):
            shuffled = list(lines)
            rng.shuffle(shuffled)
            self.assertEqual(bytes_of(Mini(self, b"".join(shuffled)).read()), baseline)

    def test_actual_file_consumption_reverse_has_identical_output(self):
        mini = Mini(self, jl(usr(P[1]), asst("msg_shared", inp=3, out=8)),
                    flat={"aaa": jl(usr(P[1], sidechain=True, agent="aaa"),
                                    asst("msg_shared", inp=7, out=2, sidechain=True, agent="aaa"))},
                    workflow={("run1", "bbb"): jl(usr(P[1], sidechain=True, agent="bbb"),
                                    asst("msg_shared", inp=5, out=6, sidechain=True, agent="bbb"))})
        original = reader._read_file
        orders = []
        def read_with_trace():
            seen = []
            def trace(item, *args):
                seen.append(item.kind)
                return original(item, *args)
            with mock.patch.object(reader, "_read_file", side_effect=trace):
                result = mini.read()
            orders.append(seen)
            return result
        baseline = read_with_trace()
        def reverse(backend, parent, main_name, root, counters, consume):
            with backend.directory(root, "workflows") as workflows:
                with backend.directory(workflows, "run1") as run:
                    consume(run, "agent-bbb.jsonl", "workflow", "bbb")
            consume(root, "agent-aaa.jsonl", "subagent", "aaa")
            consume(parent, main_name, "main", None)
        with mock.patch.object(reader, "_visit_inputs", reverse, create=True):
            reversed_result = read_with_trace()
        self.assertEqual(orders, [["main", "subagent", "workflow"],
                                  ["workflow", "subagent", "main"]])
        self.assertEqual(bytes_of(baseline), bytes_of(reversed_result))
        self.assertEqual(baseline.counters, reversed_result.counters)
        self.assertEqual(baseline.records_kept, 6)
        self.assertEqual(baseline.records_kept, reversed_result.records_kept)
        row = only_row(baseline)
        self.assertEqual((row["input"], row["output"], row["prompt_id"]), (7, 8, None))
        self.assertIsNone(row["agent_id"])
        self.assertEqual(baseline.counters["rows_owner_conflict"], 1)

    def test_directory_listing_order_is_irrelevant(self):
        baseline = bytes_of(read_fixture())
        backend = reader._WindowsPaths if os.name == "nt" else reader._PosixPaths
        real = backend.names

        def reversed_names(*args):
            return list(reversed(real(*args)))

        replacement = reversed_names if os.name == "nt" else staticmethod(reversed_names)
        with mock.patch.object(backend, "names", replacement):
            self.assertEqual(bytes_of(read_fixture()), baseline)



class TestGolden(unittest.TestCase):
    def test_committed_fixture_is_what_the_generator_builds(self):
        root = make_tmp("cu_regen_")
        built = fx.build_tree(root)
        for path in built["files"]:
            rel = os.path.relpath(path, root)
            with open(path, "rb") as a, open(os.path.join(str(fx.FIXTURE_DIR), rel), "rb") as b:
                self.assertEqual(a.read(), b.read(), rel)

    def test_cli_in_a_subprocess_equals_the_golden_sidecar(self):
        out_dir = make_tmp("cu_gold_")
        out_path = os.path.join(out_dir, "usage.json")
        base = str(fx.FIXTURE_DIR)
        code, out, err = run_cli_subprocess([
            "extract", "--session", SID, "--transcript", os.path.join(base, SID + ".jsonl"),
            "--subagents-dir", os.path.join(base, SID, "subagents"), "--out", out_path])
        self.assertEqual((code, err), (0, b""))
        with open(out_path, "rb") as a, open(GOLDEN, "rb") as b:
            self.assertEqual(a.read(), b.read())
        with open(GOLDEN, "rb") as handle:
            self.assertEqual(json.loads(out), json.loads(handle.read())["counters"])

    def test_canonical_bytes(self):
        with open(GOLDEN, "rb") as handle:
            raw = handle.read()
        doc = json.loads(raw)
        self.assertEqual(raw, (json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8"))
        self.assertTrue(raw.endswith(b"}\n"))
        self.assertNotIn(b"\r", raw)
        self.assertNotIn(b" ", raw)
        self.assertEqual(doc["schema"], "claude-usage/1")
        self.assertEqual(doc["session_id"], SID)
        self.assertIsNone(doc["price_table"])
        self.assertIsNone(doc["cost_basis"])
        self.assertEqual(len(doc["rows"]), 35)
        self.assertEqual(doc["counters"], dict({n: 0 for n in _vocab.COUNTER_NAMES}, **EXPECTED_COUNTERS))

    def test_golden_has_no_path_or_raw_id(self):
        with open(GOLDEN, "rb") as handle:
            raw = handle.read().decode("ascii")
        for needle in ("msg_", "req_", "\\\\", ".jsonl", "subagents", "workflows", "wfrun", "C:", "\\"):
            self.assertNotIn(needle, raw, needle)

    def test_written_file_is_atomic_and_exclusive(self):
        out_dir = make_tmp("cu_atomic_")
        out_path = os.path.join(out_dir, "usage.json")
        tree = fixture_tree()
        argv = ["extract", "--session", SID, "--transcript", str(tree["main"]),
                "--subagents-dir", str(tree["subagents_dir"]), "--out", out_path]
        self.assertEqual(run_cli(argv)[0], 0)
        self.assertEqual(os.listdir(out_dir), ["usage.json"])  # no temp file left
        code, out, _err = run_cli(argv)
        self.assertEqual((code, out), (2, '{"error": "output_exists"}\n'))
        # A failure while moving leaves no temp file.
        out_path2 = os.path.join(out_dir, "second.json")
        argv[-1] = out_path2
        with mock.patch.object(cli.os, "rename" if os.name == "nt" else "link", side_effect=OSError("CANARY")):
            code, out, err = run_cli(argv)
        self.assertEqual((code, out, err), (2, '{"error": "output_unwritable"}\n', ""))
        self.assertEqual(os.listdir(out_dir), ["usage.json"])

    def test_publication_refuses_existing_and_maps_errors(self):
        out_dir = make_tmp("cu_publish_")
        path = os.path.join(out_dir, "result.json")
        primitive = "rename" if os.name == "nt" else "link"
        with mock.patch.object(cli.os, primitive, side_effect=FileExistsError()):
            with self.assertRaises(cli._Refusal) as caught:
                cli._write_atomic(path, b"new")
        self.assertEqual(caught.exception.code, "output_exists")
        self.assertEqual(os.listdir(out_dir), [])
        with mock.patch.object(cli.os, primitive, side_effect=OSError("failure")):
            with self.assertRaises(cli._Refusal) as caught:
                cli._write_atomic(path, b"new")
        self.assertEqual(caught.exception.code, "output_unwritable")
        self.assertEqual(os.listdir(out_dir), [])

    def test_cli_accepts_an_upper_case_session(self):
        out_dir = make_tmp("cu_upper_")
        tree = fixture_tree()
        out_path = os.path.join(out_dir, "o.json")
        code, _out, _err = run_cli(["extract", "--session", SID.upper(), "--transcript", str(tree["main"]),
                                    "--subagents-dir", str(tree["subagents_dir"]), "--out", out_path])
        self.assertEqual(code, 0)
        with open(out_path, "rb") as a, open(GOLDEN, "rb") as b:
            self.assertEqual(a.read(), b.read())

    def test_subagents_dir_is_optional(self):
        tree = fixture_tree()
        result = reader.read_session(SID, str(tree["main"]))
        self.assertEqual(result.counters["files_read"], 1)
        self.assertEqual(result.counters["files_ignored_name"], 0)
        self.assertNotIn(key_of(fx.M_SUB_TEXT), rows_by_key(result))


# =========================================================================================
# Caps (SPEC 3.5): at the cap passes, one over refuses
# =========================================================================================


def refusal_code(callable_):
    try:
        callable_()
    except reader.ReaderError as refusal:
        return refusal.code
    return None


class TestCaps(unittest.TestCase):
    def _line(self, size):
        """One user record line of exactly `size` bytes, without the newline."""
        record = usr(P[1], extra={"junk": ""})
        base = len(json.dumps(record, sort_keys=True))
        record["junk"] = "j" * (size - base)
        data = json.dumps(record, sort_keys=True).encode("ascii")
        assert len(data) == size
        return data

    def test_line_cap(self):
        for newline in (b"\n", b"\r\n", b""):
            for size_delta in (0, 1):
                data = self._line(2000 - len(newline) + size_delta) + newline
                with self.subTest(newline=newline, size_delta=size_delta):
                    with mock.patch.object(reader, "MAX_LINE_BYTES", 2000):
                        result = Mini(self, data).read()
                    self.assertEqual(result.counters["records_oversize"], size_delta)
                    self.assertEqual(result.counters["records_read"], 1)
                    self.assertEqual(result.records_kept, 1 - size_delta)

    def test_line_cap_continues_after_the_long_line(self):
        for body_size in (2000, 2200):
            with self.subTest(body_size=body_size):
                data = self._line(body_size) + b"\n" + jl(usr(P[2]), asst("msg_a"))
                with mock.patch.object(reader, "MAX_LINE_BYTES", 2000), mock.patch.object(reader, "_SKIP_CHUNK", 64):
                    result = Mini(self, data).read()
                self.assertEqual(result.counters["records_oversize"], 1)
                self.assertEqual(result.counters["records_read"], 3)
                self.assertEqual(only_row(result)["prompt_id"], P[2])

    def test_existing_output_refused_before_reader(self):
        root = make_tmp("cu_existing_")
        out_path = os.path.join(root, "usage.json")
        with open(out_path, "wb") as handle:
            handle.write(b"keep")
        tree = fixture_tree()
        argv = ["extract", "--session", SID, "--transcript", str(tree["main"]), "--out", out_path]
        with mock.patch.object(reader, "read_session") as read_session:
            code, out, err = run_cli(argv)
        read_session.assert_not_called()
        self.assertEqual((code, out, err), (2, '{"error": "output_exists"}\n', ""))
        with open(out_path, "rb") as handle:
            self.assertEqual(handle.read(), b"keep")

    def test_five_megabyte_line_is_read_under_the_default_cap(self):
        root = make_tmp("CANARY_big_")
        path = fx.write_oversize_line(root, 5 * 1024 * 1024)
        self.assertGreater(os.path.getsize(str(path)), 5 * 1024 * 1024)
        result = reader.read_session(SID, str(path))
        self.assertEqual(result.counters["records_oversize"], 0)
        self.assertEqual(result.counters["records_read"], 1)
        self.assertEqual(result.records_kept, 1)

    def test_file_cap(self):
        mini = Mini(self, jl(asst("msg_a")), flat={"aaa": jl(usr(P[1], sidechain=True, agent="aaa"))})
        biggest = max(os.path.getsize(mini.main), os.path.getsize(os.path.join(mini.sub, "agent-aaa.jsonl")))
        with mock.patch.object(reader, "MAX_FILE_BYTES", biggest):
            self.assertEqual(len(mini.read().rows), 1)
        with mock.patch.object(reader, "MAX_FILE_BYTES", biggest - 1):
            self.assertEqual(refusal_code(mini.read), "file_too_large")
        # The size is also enforced while reading (a file that grew after it was measured).
        size = os.path.getsize(mini.main)
        # A pinned object can grow after its validated size is recorded.
        pinned = SimpleNamespace(size=1, stream=lambda: contextlib.closing(io.BytesIO(jl(asst("msg_grow")))))
        item = reader._Input("main", None, pinned)
        with mock.patch.object(reader, "MAX_FILE_BYTES", 1):
            self.assertEqual(refusal_code(lambda: reader._read_file(item, SID, {}, [0])), "file_too_large")

    def test_total_cap(self):
        tree = fixture_tree()
        read = [tree["main"]] + [p for p in tree["files"] if os.path.basename(str(p)).startswith("agent-")
                                 and "nested" not in str(p)]
        total = sum(os.path.getsize(str(p)) for p in read)
        self.assertEqual(len(read), 3)
        with mock.patch.object(reader, "MAX_TOTAL_BYTES", total):
            self.assertIsNone(refusal_code(read_fixture))
        with mock.patch.object(reader, "MAX_TOTAL_BYTES", total - 1):
            self.assertEqual(refusal_code(read_fixture), "input_too_large")
        # While reading: the pre-check sees small sizes, the bytes read exceed the cap.
        pinned = SimpleNamespace(size=1, stream=lambda: contextlib.closing(io.BytesIO(b"xx\n")))
        item = reader._Input("main", None, pinned)
        with mock.patch.object(reader, "MAX_TOTAL_BYTES", 2):
            self.assertEqual(refusal_code(lambda: reader._read_file(item, SID, {}, [0])), "input_too_large")

    def test_subagent_file_cap(self):
        # Both layouts count together: the fixture has one flat and one workflow file.
        with mock.patch.object(reader, "MAX_SUBAGENT_FILES", 2):
            self.assertIsNone(refusal_code(read_fixture))
        with mock.patch.object(reader, "MAX_SUBAGENT_FILES", 1):
            self.assertEqual(refusal_code(read_fixture), "too_many_files")
        mini = Mini(self, jl(), flat={"a1": jl(), "a2": jl()}, workflow={("r", "w1"): jl()})
        with mock.patch.object(reader, "MAX_SUBAGENT_FILES", 3):
            self.assertIsNone(refusal_code(mini.read))
        with mock.patch.object(reader, "MAX_SUBAGENT_FILES", 2):
            self.assertEqual(refusal_code(mini.read), "too_many_files")

    def test_row_cap(self):
        with mock.patch.object(reader, "MAX_ROWS", 35):
            self.assertIsNone(refusal_code(read_fixture))
        with mock.patch.object(reader, "MAX_ROWS", 34):
            self.assertEqual(refusal_code(read_fixture), "too_many_rows")

    def test_row_cap_inside_one_file(self):
        mini = Mini(self, jl(*[asst("msg_%d" % n) for n in range(5)]))
        with mock.patch.object(reader, "MAX_ROWS", 5):
            self.assertEqual(len(mini.read().rows), 5)
        with mock.patch.object(reader, "MAX_ROWS", 4):
            self.assertEqual(refusal_code(mini.read), "too_many_rows")
        # Lines of the same response are one row.
        mini = Mini(self, jl(*[asst("msg_%d" % (n % 2)) for n in range(6)]))
        with mock.patch.object(reader, "MAX_ROWS", 2):
            self.assertEqual(len(mini.read().rows), 2)

    def test_output_cap(self):
        tree = fixture_tree()
        size = os.path.getsize(GOLDEN)
        out_dir = make_tmp("cu_outcap_")
        argv = ["extract", "--session", SID, "--transcript", str(tree["main"]),
                "--subagents-dir", str(tree["subagents_dir"]), "--out", os.path.join(out_dir, "a.json")]
        with mock.patch.object(cli, "MAX_OUTPUT_BYTES", size):
            self.assertEqual(run_cli(argv)[0], 0)
        argv[-1] = os.path.join(out_dir, "b.json")
        with mock.patch.object(cli, "MAX_OUTPUT_BYTES", size - 1):
            code, out, _err = run_cli(argv)
        self.assertEqual((code, out), (2, '{"error": "output_too_large"}\n'))
        self.assertFalse(os.path.exists(argv[-1]))

    def test_caps_are_read_at_call_time(self):
        # The constants are module globals looked up when used, not copied into defaults.
        with open(os.path.join(PKG, "reader.py"), encoding="utf-8") as handle:
            source = handle.read()
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                for default in node.args.defaults + node.args.kw_defaults:
                    if isinstance(default, ast.Name):
                        self.assertFalse(default.id.startswith("MAX_"))


# =========================================================================================
# Paths and names (SPEC 3.5)
# =========================================================================================


def make_link(link, target, directory):
    """Create a symlink, or on Windows a junction for a directory. Returns the kind or None."""
    try:
        os.symlink(target, link, target_is_directory=directory)
        return "symlink"
    except (OSError, NotImplementedError):
        pass
    if os.name == "nt" and directory:
        proc = subprocess.run(["cmd", "/c", "mklink", "/J", link, target], capture_output=True)
        if proc.returncode == 0 and os.path.isdir(link):
            return "junction"
    return None


class TestPaths(unittest.TestCase):
    def test_reparse_points_refused(self):
        root = make_tmp("cu_links_")
        real_main = os.path.join(root, "real")
        os.makedirs(real_main)
        target_dir = os.path.join(root, "target_dir")
        os.makedirs(target_dir)
        target_file = os.path.join(root, "target.jsonl")
        with open(target_file, "wb") as handle:
            handle.write(jl(usr(P[1]), asst("msg_a")))
        kinds = []
        scenarios = []

        # 1. main transcript is a symlink
        link_main = os.path.join(root, SID + ".jsonl")
        kind = make_link(link_main, target_file, False)
        if kind:
            kinds.append(kind)
            scenarios.append("main file")
            self.assertEqual(refusal_code(lambda: reader.read_session(SID, link_main)), "input_not_regular")

        # 2. an agent file is a symlink
        sub = os.path.join(root, "sub")
        os.makedirs(sub)
        real_main_file = os.path.join(root, "main_real", SID + ".jsonl")
        os.makedirs(os.path.dirname(real_main_file))
        with open(real_main_file, "wb") as handle:
            handle.write(jl(usr(P[1]), asst("msg_a")))
        kind = make_link(os.path.join(sub, "agent-aaa.jsonl"), target_file, False)
        if kind:
            kinds.append(kind)
            scenarios.append("agent file")
            self.assertEqual(refusal_code(lambda: reader.read_session(SID, real_main_file, sub)), "input_not_regular")

        # 3. the --subagents-dir itself, 4. workflows, 5. a run directory (symlink or junction)
        link_sub = os.path.join(root, "linked_sub")
        kind = make_link(link_sub, target_dir, True)
        if kind:
            kinds.append(kind)
            scenarios.append("subagent directory")
            self.assertEqual(refusal_code(lambda: reader.read_session(SID, real_main_file, link_sub)), "input_not_regular")
        sub2 = os.path.join(root, "sub2")
        os.makedirs(sub2)
        kind = make_link(os.path.join(sub2, "workflows"), target_dir, True)
        if kind:
            kinds.append(kind)
            scenarios.append("workflows directory")
            self.assertEqual(refusal_code(lambda: reader.read_session(SID, real_main_file, sub2)), "input_not_regular")
        sub3 = os.path.join(root, "sub3")
        os.makedirs(os.path.join(sub3, "workflows"))
        kind = make_link(os.path.join(sub3, "workflows", "run1"), target_dir, True)
        if kind:
            kinds.append(kind)
            scenarios.append("run directory")
            self.assertEqual(refusal_code(lambda: reader.read_session(SID, real_main_file, sub3)), "input_not_regular")
        # A link with an ignored name is never followed and is only counted.
        sub4 = os.path.join(root, "sub4")
        os.makedirs(sub4)
        kind = make_link(os.path.join(sub4, "CANARY_link"), target_dir, True)
        if kind:
            result = reader.read_session(SID, real_main_file, sub4)
            self.assertEqual(result.counters["files_ignored_name"], 1)

        print("test_reparse_points_refused scenarios exercised: " +
              (", ".join(scenarios) if scenarios else "none"), file=sys.stderr, flush=True)
        if not kinds:
            reason = ("cannot create a symlink or junction here (Windows needs Developer Mode or an elevated "
                      "token for symlinks, and mklink /J failed); OS limit, not a product limit")
            print("SKIP test_reparse_points_refused: " + reason, file=sys.stderr, flush=True)
            self.skipTest(reason)
        print("test_reparse_points_refused exercised: " + ", ".join(sorted(set(kinds))), file=sys.stderr, flush=True)

    def test_workflow_depth_is_fixed(self):
        result = read_fixture()
        rows = rows_by_key(result)
        self.assertEqual(result.counters["files_workflow"], 1)
        self.assertEqual(result.counters["files_subagent"], 1)
        self.assertEqual(result.counters["files_ignored_name"], 3)  # non-agent name x2, deeper dir x1
        self.assertNotIn(sha_key("msg", fx.M_DEEP_NESTED), rows)
        self.assertNotIn(sha_key("msg", fx.M_IGNORED_NAME), rows)
        self.assertIn(key_of(fx.M_WF_TEXT), rows)
        # More shapes under one root: only the two accepted shapes are read.
        mini = Mini(self, jl(), flat={"flat1": jl(asst("msg_flat", sidechain=True, agent="flat1"))},
                    workflow={("run1", "wf1"): jl(asst("msg_wf", sidechain=True, agent="wf1"))})
        extra_files = [
            ("workflows", "run1", "sub", "agent-deep.jsonl"),
            ("workflows", "run1", "workflows", "run2", "agent-deeper.jsonl"),
            ("other", "agent-other.jsonl"),
            ("workflows", "agent-direct.jsonl"),
            ("workflows", "run.dot", "agent-dot.jsonl"),
            ("workflows", "run " + "x", "agent-space.jsonl"),
            ("workflows", "r" * 65, "agent-longrun.jsonl"),
        ]
        for parts in extra_files:
            folder = os.path.join(mini.sub, *parts[:-1])
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, parts[-1]), "wb") as handle:
                handle.write(jl(asst("msg_" + parts[-1][6:-6], sidechain=True, agent=parts[-1][6:-6])))
        result = mini.read()
        self.assertEqual({row["row_key"] for row in result.rows},
                         {sha_key("msg", "msg_flat"), sha_key("msg", "msg_wf")})
        self.assertEqual((result.counters["files_subagent"], result.counters["files_workflow"]), (1, 1))
        # ignored: other/, workflows/agent-direct.jsonl, run.dot, "run x", r*65, run1/sub, run1/workflows
        self.assertEqual(result.counters["files_ignored_name"], 7)

    def test_name_rules(self):
        mini = Mini(self, jl())

        def put(rel, record_agent):
            full = os.path.join(mini.sub, *rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as handle:
                handle.write(jl(asst("msg_" + record_agent[:20], sidechain=True, agent=record_agent)))

        put(("agent-" + "a" * 64 + ".jsonl",), "a" * 64)  # 64 chars: read
        put(("agent-" + "b" * 65 + ".jsonl",), "b" * 65)  # 65 chars: ignored
        put(("agent-.jsonl",), "x")  # empty id: ignored
        put(("agent-c.JSONL",), "c")  # extension case: ignored
        put(("agent-d.jsonl.bak",), "d")  # ignored
        put(("agent-e f.jsonl",), "e f")  # space: ignored
        put(("xagent-g.jsonl",), "g")  # ignored
        put(("agent-h-_Z9.jsonl",), "h-_Z9")  # allowed characters: read
        put(("workflows", "r" * 64, "agent-wf.jsonl"), "wf")  # 64-char run: read
        put(("workflows", "run_A-1", "agent-" + "w" * 64 + ".jsonl"), "w" * 64)
        put(("workflows", "run_A-1", "agent-" + "v" * 65 + ".jsonl"), "v" * 65)  # ignored
        put(("workflows", "run_A-1", "notes.txt"), "n")  # ignored
        result = mini.read()
        agents = {row["agent_id"] for row in result.rows}
        self.assertEqual(agents, {"a" * 64, "h-_Z9", "wf", "w" * 64})
        self.assertEqual(result.counters["files_ignored_name"], 8)
        self.assertEqual((result.counters["files_subagent"], result.counters["files_workflow"]), (2, 2))

    def test_a_file_named_workflows_or_a_dir_named_like_an_agent_file(self):
        mini = Mini(self, jl())
        with open(os.path.join(mini.sub, "workflows"), "wb") as handle:
            handle.write(b"x")
        self.assertEqual(mini.read().counters["files_ignored_name"], 1)
        os.mkdir(os.path.join(mini.sub, "agent-dir.jsonl"))
        self.assertEqual(refusal_code(mini.read), "input_not_regular")

    def test_main_file_name_and_kind(self):
        root = make_tmp("cu_names_")
        good = os.path.join(root, SID + ".jsonl")
        with open(good, "wb") as handle:
            handle.write(jl(asst("msg_a")))
        self.assertEqual(len(reader.read_session(SID, good).rows), 1)
        self.assertEqual(refusal_code(lambda: reader.read_session("x", good)), "session_invalid")
        self.assertEqual(refusal_code(lambda: reader.read_session(SID, os.path.join(root, "missing.jsonl"))),
                         "input_unreadable")
        self.assertEqual(refusal_code(lambda: reader.read_session(SID, root)), "input_not_regular")
        self.assertEqual(refusal_code(lambda: reader.read_session(SID, good, os.path.join(root, "nodir"))),
                         "input_unreadable")
        self.assertEqual(refusal_code(lambda: reader.read_session(SID, good, good)), "input_not_regular")
        # Base name is compared after lower-casing the UUID (cli).
        upper = os.path.join(root, SID.upper() + ".jsonl")
        shutil.copyfile(good, upper + ".tmp")
        os.replace(upper + ".tmp", upper)
        out = os.path.join(root, "o.json")
        shutil.rmtree(out, ignore_errors=True)
        code, _o, _e = run_cli(["extract", "--session", SID, "--transcript", upper, "--out", out])
        self.assertEqual(code, 0)
        for bad in (SID + ".json", SID + ".JSONL", "x" + SID + ".jsonl", SID):
            path = os.path.join(root, bad)
            code, out_text, _e = run_cli(["extract", "--session", SID, "--transcript", path,
                                          "--out", os.path.join(root, "o2.json")])
            self.assertEqual((code, out_text), (2, '{"error": "input_name_invalid"}\n'), bad)

    def test_long_path_opens(self):
        # A path longer than the Windows MAX_PATH (260) is opened through the extended-length prefix.
        root = make_tmp("cu_long_")
        deep = root
        while len(os.path.join(deep, SID + ".jsonl")) < 300:
            deep = os.path.join(deep, "d" * 60)
        try:
            os.makedirs(_ext(deep))
            full = os.path.join(deep, SID + ".jsonl")
            with open(_ext(full), "wb") as handle:
                handle.write(jl(usr(P[1]), asst("msg_long", inp=11, out=22)))
        except OSError:
            reason = ("cannot create a path longer than 260 characters here (Windows MAX_PATH; "
                      "needs long-path support in the filesystem); OS limit, not a product limit")
            print("SKIP test_long_path_opens: " + reason, file=sys.stderr, flush=True)
            self.skipTest(reason)
        self.assertGreater(len(full), 260)
        row = only_row(reader.read_session(SID, full))
        self.assertEqual((row["input"], row["output"], row["prompt_id"]), (11, 22, P[1]))
        # Subagent file with a 64-character id under a long directory, through the CLI.
        sub = os.path.join(deep, "sub")
        agent = "q" * 64
        os.makedirs(_ext(os.path.join(sub, "workflows", "run1")))
        with open(_ext(os.path.join(sub, "agent-" + agent + ".jsonl")), "wb") as handle:
            handle.write(jl(asst("msg_sub", sidechain=True, agent=agent)))
        with open(_ext(os.path.join(sub, "workflows", "run1", "agent-" + agent + ".jsonl")), "wb") as handle:
            handle.write(jl(asst("msg_wf", sidechain=True, agent=agent)))
        out_dir = make_tmp("cu_long_out_")
        out = os.path.join(out_dir, "o.json")
        code, stdout, stderr = run_cli(["extract", "--session", SID, "--transcript", full,
                                        "--subagents-dir", sub, "--out", out])
        self.assertEqual((code, stderr), (0, ""))
        self.assertNotIn("dddddddddd", stdout)
        with open(out, encoding="utf-8") as handle:
            self.assertEqual(len(json.load(handle)["rows"]), 3)

    def test_paths_are_never_printed(self):
        root = make_tmp("CANARY_secretdir_")
        out = os.path.join(root, "o.json")
        for argv in (["extract", "--session", SID, "--transcript", os.path.join(root, SID + ".jsonl"), "--out", out],
                     ["extract", "--session", SID, "--transcript", os.path.join(root, "x.jsonl"), "--out", out]):
            code, text, err = run_cli(argv)
            self.assertNotIn("CANARY", text + err)
            self.assertNotIn(os.path.basename(root), text + err)


class TestSafeFinalOpen(unittest.TestCase):
    def test_stream_uses_pinned_object_and_closes(self):
        events = []

        @contextlib.contextmanager
        def stream():
            events.append("stream")
            try:
                yield io.BytesIO(b"synthetic\n")
            finally:
                events.append("closed")

        item = reader._Input("main", None,
                             SimpleNamespace(size=10, stream=stream))
        counters = {name: 0 for name in _vocab.COUNTER_NAMES}
        reader._read_file(item, SID, counters, [0])
        self.assertEqual(events, ["stream", "closed"])

    def test_invalid_backend_names_fail_closed(self):
        for name in ("", ".", "..", "a/b", "a\x00b") + (("a\\b",) if os.name == "nt" else ()):
            self.assertEqual(refusal_code(lambda: reader._child_name(name)), "input_unreadable")

    def test_two_pass_handles_and_nested_refusal_cleanup(self):
        for fail in (False, True):
            with self.subTest(later_refusal=fail):
                main_parent, root, workflows, run = (object() for _ in range(4))
                events = []
                run_visits = [0]
                class Backend:
                    @staticmethod
                    def anchor(path):
                        handle = main_parent if path == "main" else root
                        return contextlib.nullcontext(handle), (() if path == "sub" else ("main",))
                    @staticmethod
                    def names(handle):
                        events.append(("names", handle))
                        if handle is root:
                            return ["workflows", "agent-flat.jsonl"]
                        if handle is workflows:
                            return ["run1"]
                        if handle is run:
                            run_visits[0] += 1
                            if fail and run_visits[0] == 2:
                                raise reader.ReaderError("input_unreadable")
                            return ["agent-nested.jsonl"]
                        raise AssertionError("unexpected listed object")
                    @staticmethod
                    @contextlib.contextmanager
                    def directory(parent, name, *, optional=False):
                        events.append(("directory", parent, name))
                        handle = {(root, "workflows"): workflows, (workflows, "run1"): run}[(parent, name)]
                        try:
                            yield handle
                        finally:
                            events.append(("directory-close", handle))
                    @staticmethod
                    @contextlib.contextmanager
                    def file(parent, name):
                        self.assertIn((parent, name), ((main_parent, "main"), (root, "agent-flat.jsonl"),
                                                      (run, "agent-nested.jsonl")))
                        token = object()
                        events.append(("file", parent, name, token))
                        @contextlib.contextmanager
                        def stream():
                            events.append(("stream", token))
                            try:
                                yield io.BytesIO(b"synthetic\n")
                            finally:
                                events.append(("stream-close", token))
                        try:
                            yield SimpleNamespace(size=10, stream=stream)
                        finally:
                            events.append(("file-close", token))
                backend_name = "_WindowsPaths" if os.name == "nt" else "_PosixPaths"
                with mock.patch.object(reader, backend_name, Backend, create=True):
                    if fail:
                        self.assertEqual(refusal_code(lambda: reader.read_session(SID, "main", "sub")), "input_unreadable")
                    else:
                        reader.read_session(SID, "main", "sub")
                opens = [e for e in events if e[0] == "file"]
                expected = [(main_parent, "main"), (root, "agent-flat.jsonl"),
                            (run, "agent-nested.jsonl"), (main_parent, "main"),
                            (root, "agent-flat.jsonl")]
                if not fail:
                    expected.append((run, "agent-nested.jsonl"))
                self.assertEqual([(e[1], e[2]) for e in opens], expected)
                self.assertGreaterEqual(events.count(("names", root)), 2)
                self.assertIn(("names", workflows), events)
                self.assertIn(("names", run), events)
                self.assertIn(("directory", root, "workflows"), events)
                self.assertIn(("directory", workflows, "run1"), events)
                self.assertEqual(events.count(("directory-close", run)), 2)
                self.assertEqual(events.count(("directory-close", workflows)), 2)
                for index, event in enumerate(opens):
                    token = event[3]
                    self.assertEqual(events.count(("file-close", token)), 1)
                    streamed = index >= 3
                    self.assertEqual(events.count(("stream", token)), int(streamed))
                    self.assertEqual(events.count(("stream-close", token)), int(streamed))
                    if streamed:
                        self.assertLess(events.index(("stream-close", token)), events.index(("file-close", token)))

    def test_two_thousand_candidates_bound_open_files_and_preflight_cap(self):
        for over_cap in (False, True):
            with self.subTest(over_cap=over_cap):
                main_parent, root = object(), object()
                names = ["agent-%04d.jsonl" % i for i in range(2000)]
                active = peak = streams = 0
                class Backend:
                    @staticmethod
                    def anchor(path):
                        return contextlib.nullcontext(main_parent if path == "main" else root), (() if path == "sub" else ("main",))
                    @staticmethod
                    def names(handle):
                        self.assertIs(handle, root)
                        return names
                    @staticmethod
                    @contextlib.contextmanager
                    def file(parent, name):
                        nonlocal active, peak, streams
                        self.assertIs(parent, main_parent if name == "main" else root)
                        active += 1
                        peak = max(peak, active)
                        @contextlib.contextmanager
                        def stream():
                            nonlocal streams
                            streams += 1
                            yield io.BytesIO(b"")
                        try:
                            yield SimpleNamespace(size=1, stream=stream)
                        finally:
                            active -= 1
                backend_name = "_WindowsPaths" if os.name == "nt" else "_PosixPaths"
                with mock.patch.object(reader, backend_name, Backend, create=True):
                    if over_cap:
                        with mock.patch.object(reader, "MAX_TOTAL_BYTES", 2000):
                            self.assertEqual(refusal_code(lambda: reader.read_session(SID, "main", "sub")), "input_too_large")
                    else:
                        reader.read_session(SID, "main", "sub")
                self.assertEqual(peak, 1)
                self.assertEqual(active, 0)
                self.assertEqual(streams, 0 if over_cap else 2001)

    def test_native_backend_checks_exact_directory_and_file_kinds(self):
        root = make_tmp("kind_")
        os.mkdir(os.path.join(root, "directory"))
        with open(os.path.join(root, "file"), "wb") as handle:
            handle.write(b"benign\n")
        backend = reader._WindowsPaths() if os.name == "nt" else reader._PosixPaths
        with contextlib.ExitStack() as stack:
            parent, _ = reader._open_parent(backend, root, stack, directory=True)
            with backend.directory(parent, "directory") as directory:
                self.assertIsNotNone(directory)
            with backend.file(parent, "file") as file:
                self.assertEqual(file.size, 7)
                with file.stream() as stream:
                    self.assertEqual(stream.read(), b"benign\n")
            with self.assertRaises(reader.ReaderError) as wrong_file:
                with backend.file(parent, "directory"):
                    pass
            self.assertEqual(wrong_file.exception.code, "input_not_regular")
            with self.assertRaises(reader.ReaderError) as wrong_directory:
                with backend.directory(parent, "file"):
                    pass
            self.assertEqual(wrong_directory.exception.code, "input_not_regular")
            with backend.directory(parent, "file", optional=True) as absent:
                self.assertIsNone(absent)

    def test_dot_components_walk_open_parents(self):
        events = []

        class Backend:
            @staticmethod
            def anchor(path):
                return contextlib.nullcontext("root"), ("a", ".", "b", "..", "c", "main")

            @staticmethod
            @contextlib.contextmanager
            def directory(parent, name, *, optional=False):
                events.append((parent, name))
                yield parent + "/" + name

        with contextlib.ExitStack() as stack:
            parent, parts = reader._open_parent(Backend, "synthetic", stack)
            self.assertEqual(parent, "root/a/c")
            self.assertEqual(parts[-1], "main")
        self.assertEqual(events, [("root", "a"), ("root/a", "b"), ("root/a", "c")])

    def _record_directory_walk(self, parts, fail_at=None):
        events, active, peak = [], set(), [0]

        class Backend:
            @staticmethod
            def anchor(path):
                return opened("root", None), tuple(parts)

            @staticmethod
            def directory(parent, name, *, optional=False):
                self.assertIn(parent, active)
                events.append(("open", parent, name))
                if name == fail_at:
                    raise OSError("synthetic failure")
                return opened(parent + "/" + name, parent)

        @contextlib.contextmanager
        def opened(handle, parent):
            self.assertNotIn(handle, active)
            active.add(handle)
            peak[0] = max(peak[0], len(active))
            try:
                yield handle
            finally:
                active.remove(handle)
                events.append(("close", handle))

        return Backend, events, active, peak

    def test_walk_repeated_returns_close_each_directory_promptly(self):
        backend, events, active, peak = self._record_directory_walk(
            [part for _ in range(24) for part in ("a", "..")] + ["main"])
        with contextlib.ExitStack() as stack:
            parent, _ = reader._open_parent(backend, "synthetic", stack)
            self.assertEqual(parent, "root")
            self.assertEqual(peak[0], 2)
            self.assertEqual(events, [(event, *args) for _ in range(24)
                                      for event, args in (("open", ("root", "a")),
                                                          ("close", ("root/a",)))])
        self.assertEqual(events[-1], ("close", "root"))
        self.assertFalse(active)

    def test_walk_discards_obsolete_ancestors_before_later_return(self):
        prefix = ["d%d" % n for n in range(12)]
        backend, events, active, peak = self._record_directory_walk(
            prefix + [".."] * 11 + ["branch", "main"])
        with contextlib.ExitStack() as stack:
            parent, _ = reader._open_parent(backend, "synthetic", stack)
            self.assertEqual(parent, "root/d0/branch")
            self.assertLessEqual(peak[0], 3)
            self.assertEqual(active, {parent})
            opened = [(e[1], e[2]) for e in events if e[0] == "open"]
            expected = []
            current = "root"
            for name in prefix:
                expected.append((current, name))
                current += "/" + name
            expected.append(("root/d0", "branch"))
            self.assertEqual(opened, expected)
        self.assertFalse(active)

    def test_walk_open_failure_closes_all_remaining_contexts(self):
        backend, events, active, _ = self._record_directory_walk(
            ["a", "b", "..", "fail", "main"], fail_at="fail")
        with contextlib.ExitStack() as stack:
            with self.assertRaises(OSError):
                reader._open_parent(backend, "synthetic", stack)
            self.assertFalse(active)
        closes = [event[1] for event in events if event[0] == "close"]
        self.assertCountEqual(closes, ["root/a/b", "root/a", "root"])
        self.assertLess(events.index(("close", "root/a/b")),
                        events.index(("open", "root/a", "fail")))

    def test_ordinary_dot_and_trailing_separator_paths(self):
        mini = Mini(self, jl())
        parent = os.path.dirname(mini.main)
        name = os.path.basename(mini.main)
        dotted = os.path.join(parent, ".", name)
        self.assertIsNone(refusal_code(lambda: reader.read_session(SID, dotted)))
        os.mkdir(os.path.join(parent, "ordinary"))
        parent_path = os.path.join(parent, "ordinary", "..", name)
        self.assertIsNone(refusal_code(lambda: reader.read_session(SID, parent_path)))
        self.assertEqual(refusal_code(lambda: reader.read_session(SID, mini.main + os.sep)),
                         "input_not_regular")
        self.assertEqual(refusal_code(lambda: reader.read_session(SID, "")), "input_unreadable")
        self.assertIsNone(refusal_code(lambda: reader.read_session(SID, mini.main, mini.sub + os.sep)))

    def test_backend_exhaustion_maps_to_fixed_refusal(self):
        backend = reader._WindowsPaths if os.name == "nt" else reader._PosixPaths
        with mock.patch.object(backend, "anchor", side_effect=OSError):
            self.assertEqual(refusal_code(lambda: reader.read_session(SID, "synthetic")),
                             "input_unreadable")


if __name__ == "__main__":
    unittest.main()
