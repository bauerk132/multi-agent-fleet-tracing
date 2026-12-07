"""Tests for the claude_hook_log converter (synthetic fixtures only).

Run from observability/:  python -B -m unittest tests.test_claude_hook_log -v
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import random
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from agentscope_importer import bridge  # noqa: E402
from agentscope_importer.mapper import canonical_bytes, map_spans  # noqa: E402
from claude_hook_log import _vocab, cli, convert  # noqa: E402

FIX1 = os.path.join(HERE, "fixtures", "claude_hook_log_synthetic.jsonl")
FIX2 = os.path.join(HERE, "fixtures", "claude_hook_log_synthetic_day2.jsonl")
A = "11111111-2222-4333-8444-555555555551"
B = "11111111-2222-4333-8444-555555555552"
CANARIES = (
    "CANARY_INPUT_7f3a", "CANARY_ERR_91bd", "CANARY_PATH_c2e8",
    "CANARY_TOOL_5d1e", "CANARY_TYPE_a1b2",
)
NS = 1_000_000_000


def read_lines(*paths):
    lines = []
    for path in paths:
        with open(path, "rb") as handle:
            lines.extend(handle.read().splitlines())
    return lines


def run(lines, session=None):
    return convert.convert_lines(lines, session)


def sid(session, kind, native):
    text = "%s|%s|%s" % (session, kind, native)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def index(spans):
    return {s["spanId"]: s for s in spans}


def tool(spans, session, tuid):
    return index(spans)[sid(session, "tool", tuid)]


def agent(spans, session, aid):
    return index(spans)[sid(session, "agent", aid)]


def turn(spans, session, prompt):
    return index(spans)[sid(session, "turn", prompt)]


def line(event, ts, session=A, prompt="p1", **kw):
    rec = {"ts": ts, "event": event, "session_id": session, "prompt_id": prompt,
           "scope": "main", "agent_id": None, "agent_type": None}
    rec.update(kw)
    return json.dumps(rec).encode()


def t(sec, ms=0):
    return "2026-12-04T23:10:%02d.%03d+00:00" % (sec, ms)


def ns_of(sec, ms=0):
    return (1796425800 + sec) * NS + ms * 1_000_000  # 2026-12-04T23:10:00Z + offset


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lines = read_lines(FIX1, FIX2)
        cls.spans, cls.counters = run(cls.lines)


class FixtureShape(Base):
    def test_counters(self):
        c = self.counters
        self.assertEqual(c["lines_unreadable"], 5)
        self.assertEqual(c["duplicate_lines"], 1)
        self.assertEqual(c["conflicting_duplicates"], 2)
        self.assertEqual(c["null_prompt_lines"], 2)
        self.assertEqual(c["trailing_stops"], 3)
        self.assertEqual(c["parent_inferred"], 4)
        self.assertEqual(c["parent_ambiguous"], 2)
        self.assertEqual(c["parent_unmatched"], 1)
        self.assertEqual(c["role_fallbacks"], 1)
        self.assertEqual(c["tool_name_unsafe"], 1)
        self.assertEqual(c["inputs_not_carried"], 47)
        self.assertEqual((c["lines_read"], c["lines_used"], c["lines_other_sessions"]),
                         (70, 62, 0))
        self.assertEqual((c["durations_ignored"], c["tool_name_missing"],
                          c["tool_use_id_unsafe"]), (0, 0, 0))

    def test_two_traces_ids_and_session_attr(self):
        self.assertEqual({s["traceId"] for s in self.spans},
                         {A.replace("-", ""), B.replace("-", "")})
        for s in self.spans:
            tid = s["traceId"]
            canon = "-".join((tid[:8], tid[8:12], tid[12:16], tid[16:20], tid[20:]))
            self.assertEqual(s["attributes"]["session.id"], canon)
            self.assertEqual(s["attributes"]["agent.name"], "claude-code")
            self.assertEqual(s["attributes"]["observation.source"], "hook-log")

    def test_span_id_formula_and_uppercase_session(self):
        spans, _ = run([line("PreToolUse", t(0), session=A.upper(), tool_name="Bash",
                             tool_use_id="toolu_u")])
        self.assertTrue(all(s["traceId"] == A.replace("-", "") for s in spans))
        self.assertTrue(all(s["attributes"]["session.id"] == A for s in spans))
        self.assertIn(sid(A, "tool", "toolu_u"), {s["spanId"] for s in spans})

    def test_clock_helper(self):
        spans, _ = run([line("PreToolUse", t(0), tool_name="Bash", tool_use_id="toolu_x")])
        self.assertEqual(tool(spans, A, "toolu_x")["startTimeUnixNano"], ns_of(0))

    def test_output_sorted_flat_and_in_vocab(self):
        keys = [(s["traceId"], s["spanId"]) for s in self.spans]
        self.assertEqual(keys, sorted(keys))
        allowed = {"traceId", "spanId", "parentSpanId", "name", "startTimeUnixNano",
                   "endTimeUnixNano", "status", "attributes"}
        for s in self.spans:
            self.assertLessEqual(set(s), allowed)
            self.assertIn(s["name"], _vocab.SPAN_NAMES)
            self.assertLessEqual(set(s["attributes"]), _vocab.OUTPUT_ATTRIBUTE_KEYS)
            for key in ("startTimeUnixNano", "endTimeUnixNano"):
                if key in s:
                    self.assertIsInstance(s[key], int)
            labels = s["attributes"].get("observation.completeness")
            if labels:
                parts = labels.split("+")
                self.assertEqual(parts, sorted(parts))
                self.assertLessEqual(set(parts), _vocab.COMPLETENESS_LABELS)
            self.assertIsInstance(s["attributes"]["turn.id"], str)

    def test_vocab_are_frozensets(self):
        for value in (_vocab.SPAN_NAMES, _vocab.OUTPUT_ATTRIBUTE_KEYS,
                      _vocab.COMPLETENESS_LABELS):
            self.assertIsInstance(value, frozenset)

    def test_roots_are_derived_main_turns(self):
        roots = [s for s in self.spans if "parentSpanId" not in s]
        self.assertTrue(roots)
        for s in roots:
            self.assertEqual(s["attributes"]["agent.role"], "main")
            self.assertEqual(s["attributes"]["observation.completeness"], "derived")


class Pairing(Base):
    def test_out_of_order_post_before_pre(self):
        span = tool(self.spans, A, "toolu_01A009")
        self.assertEqual(span["status"], "ok")
        self.assertEqual(span["endTimeUnixNano"] - span["startTimeUnixNano"], 400_000_000)
        self.assertNotIn("observation.completeness", span["attributes"])

    def test_pre_only(self):
        span = tool(self.spans, A, "toolu_01A007")
        self.assertEqual(span["status"], "unknown")
        self.assertNotIn("endTimeUnixNano", span)
        self.assertEqual(span["attributes"]["observation.completeness"], "end-missing")

    def test_post_only_with_duration(self):
        span = tool(self.spans, A, "toolu_01A008")
        self.assertEqual(span["endTimeUnixNano"] - span["startTimeUnixNano"], 30_000_000)
        self.assertNotIn("observation.completeness", span["attributes"])

    def test_post_only_without_duration(self):
        span = tool(self.spans, A, "toolu_01A010")
        self.assertNotIn("startTimeUnixNano", span)
        self.assertIn("endTimeUnixNano", span)
        self.assertEqual(span["attributes"]["observation.completeness"], "start-missing")

    def test_start_is_post_ts_minus_duration(self):
        span = tool(self.spans, A, "toolu_01A001")  # Post 23:00:01.250, 40 ms
        self.assertEqual(span["endTimeUnixNano"] % NS, 250_000_000)
        self.assertEqual(span["endTimeUnixNano"] - span["startTimeUnixNano"], 40_000_000)

    def test_post_without_duration_uses_pre_ts(self):
        spans, _ = run([
            line("PostToolUse", t(2, 500), tool_name="Glob", tool_use_id="toolu_a"),
            line("PreToolUse", t(2, 100), tool_name="Glob", tool_use_id="toolu_a"),
        ])
        span = tool(spans, A, "toolu_a")
        self.assertEqual(span["startTimeUnixNano"], ns_of(2, 100))
        self.assertEqual(span["endTimeUnixNano"], ns_of(2, 500))

    def test_tool_without_duration_clamps_to_post_and_uses_pre_agent(self):
        spans, _ = run([line("PreToolUse", t(4), tool_name="Bash", tool_use_id="x"),
                        line("PostToolUse", t(2), tool_name="Bash", tool_use_id="x")])
        span = tool(spans, A, "x")
        self.assertEqual((span["startTimeUnixNano"], span["endTimeUnixNano"]), (ns_of(2), ns_of(2)))
        starts = [line("SubagentStart", t(0), scope="subagent", agent_id=aid, agent_type=typ)
                  for aid, typ in (("a", "Explore"), ("b", "Plan"))]
        for pre, post, parent, role in ((dict(scope="subagent", agent_id="a"), dict(scope="subagent", agent_id="b"), sid(A, "agent", "a"), "subagent:Explore"),
                                        (dict(scope="main"), dict(scope="subagent", agent_id="b"), sid(A, "turn", "p1"), "main")):
            spans, _ = run(starts + [line("PreToolUse", t(1), tool_name="Bash", tool_use_id="x", **pre), line("PostToolUse", t(2), tool_name="Bash", tool_use_id="x", **post)])
            span = tool(spans, A, "x")
            self.assertEqual((span["parentSpanId"], span["attributes"]["agent.role"]), (parent, role))

    def test_fractional_duration_rounds_to_nearest_nanosecond(self):
        spans, _ = run([line("PostToolUse", t(2), tool_name="Bash", tool_use_id="x", duration_ms=1.005)])
        span = tool(spans, A, "x")
        self.assertEqual(span["endTimeUnixNano"] - span["startTimeUnixNano"], 1_005_000)

    def test_duration_wins_over_pre_ts(self):
        spans, _ = run([
            line("PreToolUse", t(2, 0), tool_name="Glob", tool_use_id="toolu_a"),
            line("PostToolUse", t(2, 500), tool_name="Glob", tool_use_id="toolu_a", duration_ms=10),
        ])
        self.assertEqual(tool(spans, A, "toolu_a")["startTimeUnixNano"], ns_of(2, 490))

    def test_subagent_tools_under_agent(self):
        ex = agent(self.spans, A, "agent-ex1")
        for tuid in ("toolu_01A003", "toolu_01A004"):
            span = tool(self.spans, A, tuid)
            self.assertEqual(span["parentSpanId"], ex["spanId"])
            self.assertEqual(span["attributes"]["agent.role"], "subagent:Explore")
        self.assertEqual(tool(self.spans, A, "toolu_01A001")["attributes"]["agent.role"], "main")

    def test_mcp_name_kept_and_unsafe_name_dropped(self):
        self.assertEqual(tool(self.spans, B, "toolu_01B002")["attributes"]["gen_ai.tool.name"],
                         "mcp__hivemind__memory_write")
        self.assertNotIn("gen_ai.tool.name", tool(self.spans, A, "toolu_01A019")["attributes"])
        self.assertEqual(tool(self.spans, A, "toolu_01A001")["attributes"]["gen_ai.tool.call.id"],
                         "toolu_01A001")

    def test_long_tool_name_dropped(self):
        spans, c = run([line("PreToolUse", t(1), tool_name="a" * 129, tool_use_id="toolu_l")])
        self.assertNotIn("gen_ai.tool.name", tool(spans, A, "toolu_l")["attributes"])
        self.assertEqual(c["tool_name_unsafe"], 1)

    def test_shuffled_lines_give_identical_bytes(self):
        want = convert.serialize(self.spans)
        for seed in range(12):
            shuffled = list(self.lines)
            random.Random(seed).shuffle(shuffled)
            spans, counters = run(shuffled)
            self.assertEqual(convert.serialize(spans), want, seed)
            self.assertEqual(counters, self.counters, seed)

    def test_multi_file_equals_merged_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            merged = os.path.join(tmp, "merged.jsonl")
            with open(merged, "wb") as handle:
                handle.write(b"\n".join(self.lines) + b"\n")
            outs = [os.path.join(tmp, n) for n in ("a.json", "b.json", "c.json")]
            argvs = [["convert", FIX1, FIX2, "--out", outs[0]],
                     ["convert", merged, "--out", outs[1]],
                     ["convert", FIX2, FIX1, "--out", outs[2]]]
            stdouts = []
            for argv in argvs:
                with contextlib.redirect_stdout(io.StringIO()) as buf:
                    self.assertEqual(cli.main(argv), 0)
                stdouts.append(buf.getvalue())
            raws = []
            for p in outs:
                with open(p, "rb") as handle:
                    raws.append(handle.read())
            self.assertEqual(raws[0], raws[1])
            self.assertEqual(raws[0], raws[2])
            self.assertEqual(stdouts[0], stdouts[1])

    def test_cross_midnight_pairs_across_files(self):
        day1, _ = run(read_lines(FIX1))
        self.assertNotIn("endTimeUnixNano", tool(day1, A, "toolu_01A016"))
        self.assertIn("endTimeUnixNano", tool(self.spans, A, "toolu_01A016"))
        self.assertEqual(agent(day1, A, "agent-xf1")["status"], "unknown")
        self.assertEqual(agent(self.spans, A, "agent-xf1")["status"], "ok")


class Status(Base):
    def test_failure_is_error_without_text(self):
        span = tool(self.spans, A, "toolu_01A005")
        self.assertEqual(span["status"], {"code": 2, "message": "Tool failed; details withheld"})
        self.assertEqual(span["attributes"]["error.type"], "ToolError")
        self.assertEqual(span["endTimeUnixNano"] - span["startTimeUnixNano"], 120_000_000)

    def test_interrupt_is_cancelled(self):
        span = tool(self.spans, A, "toolu_01A006")
        self.assertEqual(span["status"], "cancelled")
        self.assertEqual(span["attributes"]["error.type"], "Cancelled")

    def test_message_matches_claude_code_plugin(self):
        from claude_code_plugin import mapping
        self.assertEqual(convert.TOOL_ERROR_MESSAGE, mapping.SAFE_MSG["tool"])

    def test_turn_rollup_on_fixture(self):
        self.assertEqual(turn(self.spans, A, "prompt-A2")["status"]["code"], 2)
        self.assertEqual(turn(self.spans, A, "prompt-A1")["status"], "ok")
        self.assertEqual(turn(self.spans, A, "prompt-A3")["status"], "unknown")
        self.assertEqual(turn(self.spans, B, "prompt-B2")["status"]["code"], 2)

    def test_rollup_rules(self):
        ok = line("PostToolUse", t(1), tool_name="Bash", tool_use_id="toolu_1", duration_ms=5)
        intr = line("PostToolUseFailure", t(2), tool_name="Bash", tool_use_id="toolu_2",
                    duration_ms=5, is_interrupt=True, error="x")
        err = line("PostToolUseFailure", t(4), tool_name="Bash", tool_use_id="toolu_4",
                   duration_ms=5, is_interrupt=False, error="x")
        pre = line("PreToolUse", t(3), tool_name="Bash", tool_use_id="toolu_3")
        self.assertEqual(turn(run([ok, intr])[0], A, "p1")["status"], "cancelled")
        self.assertEqual(turn(run([ok, intr])[0], A, "p1")["attributes"]["error.type"], "Cancelled")
        self.assertEqual(turn(run([ok, pre])[0], A, "p1")["status"], "unknown")
        self.assertEqual(turn(run([ok])[0], A, "p1")["status"], "ok")
        self.assertEqual(turn(run([ok, intr, err])[0], A, "p1")["status"]["code"], 2)

    def test_turn_ordinals_use_earliest_tool_event_and_prompt_tie_break(self):
        records = [line("PreToolUse", t(1), prompt="pair", tool_name="Bash", tool_use_id="a"),
                   line("PostToolUse", t(4), prompt="pair", tool_name="Bash", tool_use_id="a"),
                   line("PreToolUse", t(2), prompt="other", tool_name="Bash", tool_use_id="b")]
        self.assertEqual(turn(run(records)[0], A, "pair")["attributes"]["turn.id"], "1")
        records = [line("PreToolUse", t(1), prompt="zulu", tool_name="Bash", tool_use_id="z"),
                   line("SubagentStart", t(1), prompt="alpha", scope="subagent", agent_id="a", agent_type="Explore")]
        for order in (records, records[::-1]):
            spans, _ = run(order)
            self.assertEqual(turn(spans, A, "alpha")["attributes"]["turn.id"], "1")
            self.assertEqual(turn(spans, A, "zulu")["attributes"]["turn.id"], "2")

    def test_turn_times_are_min_start_max_end_of_members(self):
        span = turn(self.spans, A, "prompt-A1")
        members = [s for s in self.spans if s.get("parentSpanId") == span["spanId"]]
        self.assertEqual(span["startTimeUnixNano"],
                         min(m["startTimeUnixNano"] for m in members if "startTimeUnixNano" in m))
        self.assertEqual(span["endTimeUnixNano"],
                         max(m["endTimeUnixNano"] for m in members if "endTimeUnixNano" in m))

    def test_turn_with_only_startless_members(self):
        t4 = turn(self.spans, A, "prompt-A4")
        self.assertNotIn("startTimeUnixNano", t4)
        self.assertIn("endTimeUnixNano", t4)
        self.assertEqual(t4["status"], "ok")
        self.assertNotIn("startTimeUnixNano", turn(self.spans, A, "prompt-A5"))

    def test_turn_ordinals(self):
        for p, want in (("prompt-A1", "1"), ("prompt-A2", "2"), ("prompt-A3", "3"),
                        ("prompt-A9", "9")):
            self.assertEqual(turn(self.spans, A, p)["attributes"]["turn.id"], want)

    def test_untyped_trailing_stops_are_ok_and_unlabelled(self):
        for aid, prompt in (("agent-tr1", "prompt-A1"), ("agent-tr2", "prompt-A4"),
                            ("agent-tr3", "prompt-A10")):
            span = agent(self.spans, A, aid)
            self.assertEqual(span["status"], "ok")
            self.assertEqual(span["attributes"]["agent.role"], "subagent")
            self.assertNotIn("startTimeUnixNano", span)
            self.assertIn("endTimeUnixNano", span)
            self.assertEqual(span["attributes"]["observation.completeness"], "start-missing")
            self.assertEqual(span["parentSpanId"], sid(A, "turn", prompt))

    def test_subagent_without_stop_is_unknown(self):
        span = agent(self.spans, A, "agent-pl2")
        self.assertEqual(span["status"], "unknown")
        self.assertNotIn("endTimeUnixNano", span)
        self.assertIn("end-missing", span["attributes"]["observation.completeness"])

    def test_stop_with_next_turn_prompt_uses_start_turn(self):
        span = agent(self.spans, A, "agent-ex1")
        self.assertEqual(span["attributes"]["turn.id"], "1")
        self.assertEqual(span["endTimeUnixNano"] % NS, 0)  # earliest Stop, :05.000
        self.assertEqual(span["startTimeUnixNano"] % NS, 546_000_000)

    def test_agent_known_only_from_tool_lines(self):
        kw = dict(prompt="pA", scope="subagent", agent_id="ag-x", agent_type="Explore",
                  tool_name="Read", tool_use_id="toolu_t1")
        spans, c = run([line("PreToolUse", t(1), **kw),
                        line("PostToolUse", t(2), duration_ms=3, **kw)])
        span = agent(spans, A, "ag-x")
        self.assertEqual(span["attributes"]["agent.role"], "subagent")
        self.assertEqual(span["attributes"]["observation.completeness"],
                         "end-missing+start-missing")
        self.assertEqual(span["status"], "unknown")
        self.assertEqual(span["parentSpanId"], sid(A, "turn", "pA"))
        self.assertEqual(tool(spans, A, "toolu_t1")["parentSpanId"], span["spanId"])
        self.assertEqual(c["parent_unmatched"] + c["parent_inferred"] + c["parent_ambiguous"], 0)


class Matching(unittest.TestCase):
    def match(self, starts, calls, **kw):
        return convert.match_subagent_parents(starts, calls, **kw)

    def S(self, aid, typ, ts):
        return {"agent_id": aid, "agent_type": typ, "ts": ts}

    def C(self, tuid, typ, ts):
        return {"tool_use_id": tuid, "subagent_type": typ, "ts": ts}

    def test_one_candidate_inferred(self):
        r = self.match([self.S("a", "Explore", 100.3)], [self.C("t1", "Explore", 100.0)])
        self.assertEqual(r, {"a": ("t1", "parent-inferred")})

    def test_two_calls_one_start_ambiguous(self):
        r = self.match([self.S("a", "Plan", 100.4)],
                       [self.C("t1", "Plan", 100.0), self.C("t2", "Plan", 100.1)])
        self.assertEqual(r, {"a": (None, "parent-ambiguous")})

    def test_two_starts_one_call_ambiguous(self):
        r = self.match([self.S("a", "Plan", 100.4), self.S("b", "Plan", 100.5)],
                       [self.C("t1", "Plan", 100.0)])
        self.assertEqual(r, {"a": (None, "parent-ambiguous"), "b": (None, "parent-ambiguous")})

    def test_two_by_two_ambiguous(self):
        r = self.match([self.S("a", "Plan", 100.4), self.S("b", "Plan", 100.5)],
                       [self.C("t1", "Plan", 100.0), self.C("t2", "Plan", 100.1)])
        self.assertEqual(set(r.values()), {(None, "parent-ambiguous")})

    def test_unmatched_no_calls(self):
        self.assertEqual(self.match([self.S("a", "Explore", 100.0)], []),
                         {"a": (None, "parent-unmatched")})

    def test_outside_window(self):
        r = self.match([self.S("a", "Explore", 111.0)], [self.C("t1", "Explore", 100.0)])
        self.assertEqual(r["a"], (None, "parent-unmatched"))
        r = self.match([self.S("a", "Explore", 110.0)], [self.C("t1", "Explore", 100.0)])
        self.assertEqual(r["a"], ("t1", "parent-inferred"))

    def test_type_mismatch(self):
        r = self.match([self.S("a", "Plan", 100.3)], [self.C("t1", "Explore", 100.0)])
        self.assertEqual(r["a"], (None, "parent-unmatched"))

    def test_jitter_tolerance(self):
        r = self.match([self.S("a", "Explore", 100.0)], [self.C("t1", "Explore", 100.9)])
        self.assertEqual(r["a"], ("t1", "parent-inferred"))
        r = self.match([self.S("a", "Explore", 100.0)], [self.C("t1", "Explore", 101.5)])
        self.assertEqual(r["a"], (None, "parent-unmatched"))

    def test_no_subagent_type_is_general_purpose(self):
        r = self.match([self.S("a", "general-purpose", 100.3)], [self.C("t1", None, 100.0)])
        self.assertEqual(r["a"], ("t1", "parent-inferred"))
        r = self.match([self.S("a", "Explore", 100.3)], [self.C("t1", None, 100.0)])
        self.assertEqual(r["a"], (None, "parent-unmatched"))

    def test_two_independent_pairs_both_inferred(self):
        r = self.match([self.S("a", "Explore", 100.3), self.S("b", "Plan", 100.4)],
                       [self.C("t1", "Explore", 100.0), self.C("t2", "Plan", 100.1)])
        self.assertEqual(r, {"a": ("t1", "parent-inferred"), "b": ("t2", "parent-inferred")})

    def test_call_made_by_the_start_itself_is_not_a_candidate(self):
        own = dict(self.C("t1", "general-purpose", 100.0), agent_id="a")
        r = self.match([self.S("a", "general-purpose", 100.3)], [own])
        self.assertEqual(r, {"a": (None, "parent-unmatched")})
        other = dict(self.C("t1", "general-purpose", 100.0), agent_id="b")
        r = self.match([self.S("a", "general-purpose", 100.3)], [other])
        self.assertEqual(r, {"a": ("t1", "parent-inferred")})
        main = dict(self.C("t1", "general-purpose", 100.0), agent_id=None)
        r = self.match([self.S("a", "general-purpose", 100.3)], [main])
        self.assertEqual(r, {"a": ("t1", "parent-inferred")})

    def test_own_call_does_not_make_the_start_ambiguous(self):
        own = dict(self.C("t1", "Plan", 100.0), agent_id="a")
        real = dict(self.C("t2", "Plan", 100.1), agent_id=None)
        r = self.match([self.S("a", "Plan", 100.4)], [own, real])
        self.assertEqual(r, {"a": ("t2", "parent-inferred")})

    def test_decision_block_markers_present_once(self):
        with open(convert.__file__, encoding="utf-8") as handle:
            src = handle.read()
        self.assertEqual(src.count("# --- decision block start ---"), 1)
        self.assertEqual(src.count("# --- decision block end ---"), 1)


class MatchingInConvert(Base):
    def test_inferred_parent_is_agent_tool_span(self):
        ex = agent(self.spans, A, "agent-ex1")
        self.assertEqual(ex["parentSpanId"], sid(A, "tool", "toolu_01A002"))
        self.assertEqual(ex["attributes"]["observation.completeness"], "parent-inferred")
        # The background launch: the subagent outlives its Agent tool span.
        self.assertGreater(ex["endTimeUnixNano"],
                           tool(self.spans, A, "toolu_01A002")["endTimeUnixNano"])

    def test_parallel_same_type_ambiguous_parent_is_turn(self):
        for aid in ("agent-pl1", "agent-pl2"):
            span = agent(self.spans, A, aid)
            self.assertEqual(span["parentSpanId"], sid(A, "turn", "prompt-A3"))
            self.assertIn("parent-ambiguous", span["attributes"]["observation.completeness"])

    def test_unmatched_start(self):
        span = agent(self.spans, A, "agent-um1")
        self.assertEqual(span["parentSpanId"], sid(A, "turn", "prompt-A7"))
        self.assertEqual(span["attributes"]["observation.completeness"], "parent-unmatched")

    def test_no_subagent_type_call_matches_general_purpose(self):
        span = agent(self.spans, A, "agent-gp1")
        self.assertEqual(span["parentSpanId"], sid(A, "tool", "toolu_01A013"))
        self.assertEqual(span["attributes"]["agent.role"], "subagent:general-purpose")

    def test_unsafe_agent_type_falls_back_but_still_matches(self):
        span = agent(self.spans, A, "agent-un1")
        self.assertEqual(span["attributes"]["agent.role"], "subagent")
        self.assertEqual(span["parentSpanId"], sid(A, "tool", "toolu_01A014"))
        self.assertEqual(tool(self.spans, A, "toolu_01A018")["attributes"]["agent.role"],
                         "subagent")

    def test_long_agent_type_falls_back(self):
        spans, c = run([line("SubagentStart", t(1), scope="subagent", agent_id="ag",
                             agent_type="T" * 120)])
        self.assertEqual(agent(spans, A, "ag")["attributes"]["agent.role"], "subagent")
        self.assertEqual(c["role_fallbacks"], 1)

    def test_only_agent_named_pre_events_are_candidates(self):
        spans, c = run([
            line("PreToolUse", t(1), tool_name="Task", tool_use_id="toolu_1",
                 input={"subagent_type": "Explore"}),
            line("SubagentStart", t(1, 300), scope="subagent", agent_id="ag",
                 agent_type="Explore"),
        ])
        self.assertEqual(c["parent_unmatched"], 1)


def parent_cycle(spans):
    """True when following parentSpanId from any span loops."""
    parent = {s["spanId"]: s.get("parentSpanId") for s in spans}
    for start in parent:
        seen, cur = set(), start
        while cur in parent and parent[cur] is not None:
            if cur in seen:
                return True
            seen.add(cur)
            cur = parent[cur]
    return False


class ParentCycleGuard(unittest.TestCase):
    """HOOKLOG-CON-1-3: a subagent is never inferred as the child of its own call."""

    def agent_call(self, tuid, ts, caller=None, subagent_type=None):
        kw = dict(tool_name="Agent", tool_use_id=tuid, input={"subagent_type": subagent_type})
        if caller is not None:
            kw.update(scope="subagent", agent_id=caller, agent_type="whatever")
        return line("PreToolUse", ts, **kw)

    def start(self, aid, ts, typ):
        return line("SubagentStart", ts, scope="subagent", agent_id=aid, agent_type=typ)

    def assert_unmatched(self, spans, c, aid, prompt="p1"):
        span = agent(spans, A, aid)
        self.assertEqual(span["parentSpanId"], sid(A, "turn", prompt))
        self.assertEqual(span["attributes"]["observation.completeness"],
                         "end-missing+parent-unmatched")

    def test_subagent_is_not_the_child_of_its_own_agent_call(self):
        spans, c = run([
            self.start("X", t(1), "general-purpose"),
            self.agent_call("toolu_n", t(1, 500), caller="X",
                            subagent_type="general-purpose"),
        ])
        self.assert_unmatched(spans, c, "X")
        self.assertEqual((c["parent_inferred"], c["parent_unmatched"],
                          c["parent_ambiguous"]), (0, 1, 0))
        self.assertFalse(parent_cycle(spans))
        self.assertEqual(tool(spans, A, "toolu_n")["parentSpanId"],
                         sid(A, "agent", "X"))

    def test_subagent_is_not_the_child_of_a_call_made_by_its_own_child(self):
        # X and Y each launch the other's Start window: X -> call by Y, Y -> call by X.
        spans, c = run([
            self.agent_call("toolu_cy", t(1), caller="Y"),
            self.agent_call("toolu_cx", t(1, 100), caller="X"),
            self.start("Y", t(1, 200), "general-purpose"),
            self.start("X", t(1, 500), "general-purpose"),
        ])
        self.assertFalse(parent_cycle(spans))
        for aid in ("X", "Y"):
            self.assert_unmatched(spans, c, aid)
        self.assertEqual((c["parent_inferred"], c["parent_unmatched"],
                          c["parent_ambiguous"]), (0, 2, 0))

    def test_three_deep_cycle_withdraws_every_subagent_in_it(self):
        # Each agent's call launches the next one's type; Z -> X closes the loop.
        spans, c = run([
            self.agent_call("toolu_cx", t(1), caller="X", subagent_type="TY"),
            self.agent_call("toolu_cy", t(1), caller="Y", subagent_type="TZ"),
            self.agent_call("toolu_cz", t(1), caller="Z", subagent_type="TX"),
            self.start("X", t(1, 300), "TX"),
            self.start("Y", t(1, 300), "TY"),
            self.start("Z", t(1, 300), "TZ"),
        ])
        self.assertFalse(parent_cycle(spans))
        for aid in ("X", "Y", "Z"):
            self.assert_unmatched(spans, c, aid)
        self.assertEqual((c["parent_inferred"], c["parent_unmatched"]), (0, 3))

    def test_legitimate_nesting_keeps_its_inferred_edges(self):
        spans, c = run([
            self.agent_call("toolu_m", t(1), subagent_type="TX"),
            self.start("X", t(1, 300), "TX"),
            self.agent_call("toolu_x", t(2), caller="X", subagent_type="TY"),
            self.start("Y", t(2, 300), "TY"),
        ])
        self.assertFalse(parent_cycle(spans))
        self.assertEqual(agent(spans, A, "X")["parentSpanId"], sid(A, "tool", "toolu_m"))
        self.assertEqual(agent(spans, A, "Y")["parentSpanId"], sid(A, "tool", "toolu_x"))
        self.assertEqual((c["parent_inferred"], c["parent_unmatched"]), (2, 0))

    def test_withdrawal_does_not_touch_an_unrelated_inferred_edge(self):
        spans, c = run([
            self.start("X", t(1), "general-purpose"),
            self.agent_call("toolu_n", t(1, 500), caller="X",
                            subagent_type="general-purpose"),
            self.agent_call("toolu_e", t(5), subagent_type="Explore"),
            self.start("E", t(5, 300), "Explore"),
        ])
        self.assertEqual(agent(spans, A, "E")["parentSpanId"], sid(A, "tool", "toolu_e"))
        self.assertEqual(agent(spans, A, "E")["attributes"]["observation.completeness"],
                         "end-missing+parent-inferred")
        self.assertEqual((c["parent_inferred"], c["parent_unmatched"]), (1, 1))

    def test_output_has_no_cycle_for_the_bridge(self):
        spans, _ = run([
            self.start("X", t(1), "general-purpose"),
            self.agent_call("toolu_n", t(1, 500), caller="X",
                            subagent_type="general-purpose"),
        ])
        raw = convert.serialize(spans)
        kind, parsed, docs, _ = bridge._parse_source_snapshot(
            raw, "claude-code", live=False, strict=True)
        bridge._check_live_claude_code_spans(kind, parsed)
        self.assertEqual(len(docs), 1)


class LassoCycle(unittest.TestCase):
    """HOOKLOG-TST-2-4: a chain that leads into a loop it is not part of.

    X was launched by a call made by Y, and Y and Z launch each other. The walk
    from X never returns to X, so only the loop guard ends it. Each run is a
    child process with a timeout, so a regression to an endless loop fails the
    test instead of hanging the suite.
    """

    TIMEOUT_S = 20

    def in_child(self, code, payload):
        proc = subprocess.run(
            [sys.executable, "-B", "-c", code], cwd=ROOT, input=json.dumps(payload),
            capture_output=True, text=True, timeout=self.TIMEOUT_S)
        self.assertEqual(proc.returncode, 0, proc.stderr[-300:])
        return json.loads(proc.stdout)

    def test_withdraw_cyclic_parents_ends_and_withdraws_the_whole_lasso(self):
        matches = {"X": ["t_y2", "parent-inferred"], "Y": ["t_z", "parent-inferred"],
                   "Z": ["t_y", "parent-inferred"], "W": ["t_w", "parent-inferred"],
                   "V": [None, "parent-ambiguous"]}
        call_caller = {"t_y2": "Y", "t_z": "Z", "t_y": "Y", "t_w": None}
        code = ("import json, sys\n"
                "from claude_hook_log import convert\n"
                "d = json.load(sys.stdin)\n"
                "m = {k: tuple(v) for k, v in d['matches'].items()}\n"
                "r = convert.withdraw_cyclic_parents(m, d['call_caller'])\n"
                "print(json.dumps({k: list(v) for k, v in r.items()}))\n")
        got = self.in_child(code, {"matches": matches, "call_caller": call_caller})
        unmatched = [None, "parent-unmatched"]
        self.assertEqual(got["X"], unmatched)
        self.assertEqual(got["Y"], unmatched)
        self.assertEqual(got["Z"], unmatched)
        self.assertEqual(got["W"], ["t_w", "parent-inferred"])      # unrelated, kept
        self.assertEqual(got["V"], [None, "parent-ambiguous"])      # not inferred, kept

    def test_convert_withdraws_every_inference_of_a_lasso(self):
        def call(tuid, caller, wanted):
            return line("PreToolUse", t(1), tool_name="Agent", tool_use_id=tuid,
                        scope="subagent", agent_id=caller, agent_type="x",
                        input={"subagent_type": wanted})

        def start(aid, typ):
            return line("SubagentStart", t(1, 300), scope="subagent", agent_id=aid,
                        agent_type=typ)

        lines = [
            call("t_y2", "Y", "TX"),   # made by Y, launches X
            call("t_z", "Z", "TY"),    # made by Z, launches Y
            call("t_y", "Y", "TZ"),    # made by Y, launches Z
            start("X", "TX"), start("Y", "TY"), start("Z", "TZ"),
        ]
        code = ("import json, sys\n"
                "from claude_hook_log import convert\n"
                "lines = [l.encode() for l in json.load(sys.stdin)]\n"
                "spans, c = convert.convert_lines(lines)\n"
                "print(json.dumps({'c': c, 'spans': spans}))\n")
        got = self.in_child(code, [raw.decode() for raw in lines])
        c = got["c"]
        self.assertEqual((c["parent_inferred"], c["parent_unmatched"], c["parent_ambiguous"]),
                         (0, 3, 0))
        for aid in ("X", "Y", "Z"):
            span = next(s for s in got["spans"] if s["spanId"] == sid(A, "agent", aid))
            self.assertEqual(span["parentSpanId"], sid(A, "turn", "p1"))
            self.assertEqual(span["attributes"]["observation.completeness"],
                             "end-missing+parent-unmatched")


class Duplicates(Base):
    def test_conflicting_duplicate_selects_earlier_timestamp_before_text(self):
        earlier = line("PreToolUse", t(1), tool_name="Zulu", tool_use_id="x")
        later = line("PreToolUse", t(2), tool_name="Alpha", tool_use_id="x")
        self.assertLess(json.dumps(json.loads(later), sort_keys=True), json.dumps(json.loads(earlier), sort_keys=True))
        for records in ([earlier, later], [later, earlier]):
            spans, counters = run(records)
            span = tool(spans, A, "x")
            self.assertEqual(span["startTimeUnixNano"], ns_of(1))
            self.assertEqual(span["attributes"]["gen_ai.tool.name"], "Zulu")
            self.assertEqual(counters["conflicting_duplicates"], 1)

    def test_exact_duplicate_collapses(self):
        one = line("PreToolUse", t(1), tool_name="Bash", tool_use_id="toolu_d")
        spans, c = run([one, one, one])
        self.assertEqual(c["duplicate_lines"], 2)
        self.assertEqual(c["conflicting_duplicates"], 0)
        self.assertEqual(len([s for s in spans if s["name"] == "tool.exec"]), 1)

    def test_conflicting_pre_keeps_earliest(self):
        late = line("PreToolUse", t(5), tool_name="Bash", tool_use_id="toolu_d")
        early = line("PreToolUse", t(2), tool_name="Bash", tool_use_id="toolu_d")
        for order in ([late, early], [early, late]):
            spans, c = run(order)
            self.assertEqual(c["conflicting_duplicates"], 1)
            self.assertEqual(tool(spans, A, "toolu_d")["startTimeUnixNano"], ns_of(2))

    def test_conflicting_post_and_failure_keep_earliest(self):
        ok = line("PostToolUse", t(5), tool_name="Bash", tool_use_id="toolu_d", duration_ms=1)
        bad = line("PostToolUseFailure", t(3), tool_name="Bash", tool_use_id="toolu_d",
                   duration_ms=1, is_interrupt=False, error="x")
        spans, c = run([ok, bad])
        self.assertEqual(c["conflicting_duplicates"], 1)
        self.assertEqual(tool(spans, A, "toolu_d")["status"]["code"], 2)

    def test_same_ts_tie_break_is_content_only(self):
        a = line("PreToolUse", t(2), tool_name="Bash", tool_use_id="toolu_d", prompt="pa")
        b = line("PreToolUse", t(2), tool_name="Bash", tool_use_id="toolu_d", prompt="pb")
        self.assertEqual(convert.serialize(run([a, b])[0]), convert.serialize(run([b, a])[0]))

    def test_conflicting_start_and_stop(self):
        kw = dict(scope="subagent", agent_id="ag", agent_type="Explore")
        spans, c = run([
            line("SubagentStart", t(1), **kw), line("SubagentStart", t(2), **kw),
            line("SubagentStop", t(9), **kw), line("SubagentStop", t(8), **kw),
        ])
        self.assertEqual(c["conflicting_duplicates"], 2)
        span = agent(spans, A, "ag")
        self.assertEqual(span["startTimeUnixNano"], ns_of(1))
        self.assertEqual(span["endTimeUnixNano"], ns_of(8))

    def test_span_id_collision_refused(self):
        with mock.patch.object(convert, "span_id_for", lambda *a: "0" * 16):
            with self.assertRaises(convert.ConvertError) as ctx:
                run(self.lines)
        self.assertEqual(ctx.exception.code, "span_id_collision")

    def test_no_collision_in_fixture(self):
        ids = [s["spanId"] for s in self.spans]
        self.assertEqual(len(ids), len(set(ids)))

    def test_unreadable_lines_counted(self):
        bad = [b"", b"   ", b"{oops", b"[1]", b"7", b'{"event": "PreToolUse"}',
               line("PreToolUse", t(1), session="nope", tool_name="Bash", tool_use_id="x"),
               line("PreToolUse", t(1), tool_name="Bash", tool_use_id=None),
               line("SubagentStart", t(1), agent_id=None),
               b"\xff\xfe"]
        spans, c = run(bad)
        self.assertEqual(spans, [])
        self.assertEqual(c["lines_unreadable"], len(bad))

    def test_unknown_event_is_ignored_not_unreadable(self):
        spans, c = run([line("UserPromptSubmit", t(1))])
        self.assertEqual((spans, c["events_ignored"], c["lines_unreadable"]), ([], 1, 0))

    def test_null_prompt_turn(self):
        span = turn(self.spans, A, "")
        self.assertEqual(span["attributes"]["turn.id"], "0")
        self.assertEqual(tool(self.spans, A, "toolu_01A015")["parentSpanId"], span["spanId"])
        self.assertEqual(self.counters["null_prompt_lines"], 2)

    def test_session_filter(self):
        spans, _ = run(self.lines, session=B.upper())
        self.assertEqual({s["traceId"] for s in spans}, {B.replace("-", "")})


class GuardPins(unittest.TestCase):
    """HOOKLOG-TST-3-6: five guards in convert.py that no other test reached."""

    def test_main_scope_tool_with_agent_id_stays_under_its_turn(self):
        # convert.py: `first["scope"] == "subagent"` in the tool grouping.
        kw = dict(tool_name="Bash", tool_use_id="toolu_m", scope="main", agent_id="ag_main")
        spans, _ = run([line("PreToolUse", t(1), **kw),
                        line("PostToolUse", t(2), duration_ms=500, **kw)])
        self.assertEqual(tool(spans, A, "toolu_m")["parentSpanId"],
                         turn(spans, A, "p1")["spanId"])
        self.assertEqual([s["attributes"]["agent.role"] for s in spans], ["main", "main"])
        with self.assertRaises(KeyError):
            agent(spans, A, "ag_main")

    def test_pre_and_post_with_different_prompt_ids_take_the_pres_turn(self):
        # convert.py: `turn = (p and p["prompt_id"]) or (q and q["prompt_id"])`.
        kw = dict(tool_name="Bash", tool_use_id="toolu_t")
        spans, _ = run([line("PreToolUse", t(1), prompt="p1", **kw),
                        line("PostToolUse", t(2), prompt="p2", duration_ms=500, **kw)])
        self.assertEqual(tool(spans, A, "toolu_t")["parentSpanId"],
                         turn(spans, A, "p1")["spanId"])
        with self.assertRaises(KeyError):
            turn(spans, A, "p2")

    def test_empty_string_prompt_id_is_a_null_prompt(self):
        # convert.py: `isinstance(prompt_id, str) and obj.get("prompt_id")`.
        # An empty prompt_id is counted and joins turn "0", like a null one.
        spans, c = run([
            line("PreToolUse", t(1), prompt="", tool_name="Bash", tool_use_id="toolu_e"),
            line("SubagentStart", t(2), prompt="", scope="subagent",
                 agent_id="ag_e", agent_type="Explore"),
        ])
        self.assertEqual(c["null_prompt_lines"], 2)
        self.assertEqual(turn(spans, A, "")["attributes"]["turn.id"], "0")
        self.assertEqual(agent(spans, A, "ag_e")["attributes"]["turn.id"], "0")
        self.assertEqual(agent(spans, A, "ag_e")["parentSpanId"], turn(spans, A, "")["spanId"])
        self.assertEqual(
            sorted(s["attributes"]["turn.id"] for s in spans if s["name"] == "agent.run"),
            ["0", "0"])

    def test_empty_string_agent_id_is_unreadable_for_start_and_stop(self):
        # convert.py: `isinstance(agent_id, str) and obj.get("agent_id")`.
        # A tool line that names an empty agent_id stays a main-agent tool.
        spans, c = run([
            line("SubagentStart", t(1), scope="subagent", agent_id="", agent_type="Explore"),
            line("SubagentStop", t(2), scope="subagent", agent_id="", agent_type="Explore"),
            line("PreToolUse", t(3), scope="subagent", agent_id="",
                 tool_name="Bash", tool_use_id="toolu_a"),
        ])
        self.assertEqual(c["lines_unreadable"], 2)
        self.assertEqual(c["lines_used"], 1)
        self.assertEqual(len([s for s in spans if s["attributes"]["agent.role"] != "main"]), 0)
        self.assertEqual(tool(spans, A, "toolu_a")["parentSpanId"],
                         turn(spans, A, "p1")["spanId"])

    def test_same_ts_tie_break_ignores_key_order(self):
        # convert.py: `json.dumps(obj, sort_keys=True)` in the record sort key.
        # Two conflicting lines at one instant: the winner is chosen by content
        # (tool_name "A" < "B"), not by how each line happens to order its keys.
        head = [("event", "PreToolUse"), ("session_id", A), ("ts", t(2)),
                ("tool_use_id", "toolu_k"), ("prompt_id", "p1")]
        b_line = json.dumps(dict(head + [("tool_name", "B")])).encode()
        a_line = json.dumps(dict([("tool_name", "A")] + head)).encode()
        self.assertLess(b_line, a_line)  # unsorted dumps would make "B" win
        for order in ([b_line, a_line], [a_line, b_line]):
            spans, c = run(order)
            self.assertEqual(c["conflicting_duplicates"], 1)
            self.assertEqual(tool(spans, A, "toolu_k")["attributes"]["gen_ai.tool.name"], "A")


class SessionFilterCase(unittest.TestCase):
    """HOOKLOG-TST-2-6: --session is case-insensitive.

    The session has letters A-F, so upper() differs from the lowercase
    session_id on the lines; B in the shared tests is all digits and cannot
    tell the difference.
    """

    S = "abcdef12-3456-4abc-8def-0123456789ab"
    OTHER = "fedcba98-7654-4fed-8cba-9876543210ba"

    def lines(self, sid_on_lines):
        return [
            line("PreToolUse", t(1), session=sid_on_lines, tool_name="Bash",
                 tool_use_id="toolu_s"),
            line("PostToolUse", t(2), session=sid_on_lines, tool_name="Bash",
                 tool_use_id="toolu_s", duration_ms=5),
            line("PreToolUse", t(1), session=self.OTHER, tool_name="Bash",
                 tool_use_id="toolu_o"),
        ]

    def test_uppercase_session_matches_lowercase_lines(self):
        self.assertNotEqual(self.S, self.S.upper())
        for wanted in (self.S.upper(), self.S, self.S[:8].upper() + self.S[8:]):
            with self.subTest(wanted=wanted):
                spans, c = run(self.lines(self.S), session=wanted)
                self.assertEqual({s["traceId"] for s in spans}, {self.S.replace("-", "")})
                self.assertEqual(len(spans), 2)

    def test_lowercase_session_matches_uppercase_lines(self):
        spans, c = run(self.lines(self.S.upper()), session=self.S)
        self.assertEqual({s["traceId"] for s in spans}, {self.S.replace("-", "")})
        self.assertEqual(len(spans), 2)

    def test_uppercase_session_through_the_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "in.jsonl")
            out = os.path.join(tmp, "out.json")
            with open(src, "wb") as handle:
                handle.write(b"\n".join(self.lines(self.S)) + b"\n")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = cli.main(["convert", src, "--session", self.S.upper(), "--out", out])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(buf.getvalue())["spans_written"], 2)
            with open(out, encoding="ascii") as handle:
                spans = json.load(handle)
            self.assertEqual({s["traceId"] for s in spans}, {self.S.replace("-", "")})


class MalformedLines(unittest.TestCase):
    """HOOKLOG-SEC-1-1: one malformed line is counted, never a crash."""

    def test_decoder_recursion_is_one_unreadable_converter_line(self):
        good = line("PreToolUse", t(1), tool_name="Bash", tool_use_id="toolu_test")
        real_loads = json.loads
        def decode(value, *args, **kwargs):
            if value in ("sentinel", b"sentinel"):
                raise RecursionError("decoder double")
            return real_loads(value, *args, **kwargs)
        with mock.patch.object(json, "loads", side_effect=decode):
            spans, counters = run([b"sentinel", good])
        self.assertEqual(counters["lines_unreadable"], 1)
        self.assertEqual(counters["lines_used"], 1)
        self.assertNotIn(b"sentinel", convert.serialize(spans))
        with tempfile.TemporaryDirectory() as tmp:
            source = os.path.join(tmp, "input.jsonl")
            output = os.path.join(tmp, "out.json")
            with open(source, "wb") as handle:
                handle.write(b"sentinel\n" + good + b"\n")
            stdout = io.StringIO()
            with mock.patch.object(json, "loads", side_effect=decode), contextlib.redirect_stdout(stdout):
                self.assertEqual(cli.main(["convert", source, "--out", output]), 0)
            result = json.loads(stdout.getvalue())
            self.assertEqual((result["lines_unreadable"], result["lines_used"]), (1, 1))
            with open(output, "rb") as handle:
                self.assertNotIn(b"sentinel", handle.read())

    def test_non_string_event_is_unreadable(self):
        for event in ([], {}, ["a"], {"a": 1}, 7, 1.5, True, None):
            with self.subTest(event=event):
                raw = json.dumps({"ts": t(1), "event": event, "session_id": A,
                                  "prompt_id": "p1", "tool_use_id": "toolu_e",
                                  "agent_id": "ag"}).encode()
                spans, c = run([raw])
                self.assertEqual((spans, c["lines_unreadable"], c["events_ignored"]),
                                 ([], 1, 0))

    BAD_DURATIONS = (1e308, 1.8e302, 1e11, 1e10 + 1, 10 ** 400, -1, -0.5, -1e308,
                     "5", "10", True, False, [1], {"a": 1},
                     float("nan"), float("inf"), float("-inf"))

    def test_bad_duration_is_missing_not_unreadable(self):
        """HOOKLOG-CON-2-1: a Post with no Pre and a bad duration is start-missing."""
        for dur in self.BAD_DURATIONS:
            with self.subTest(duration_ms=dur):
                post = line("PostToolUse", t(2), tool_name="Bash", tool_use_id="toolu_q",
                            duration_ms=dur)
                spans, c = run([post])
                self.assertEqual(c["lines_unreadable"], 0)
                self.assertEqual(c["durations_ignored"], 1)
                tools = [s for s in spans if s["name"] == "tool.exec"]
                self.assertEqual(len(tools), 1)
                self.assertEqual(tools[0]["attributes"]["observation.completeness"],
                                 "start-missing")
                self.assertNotIn("startTimeUnixNano", tools[0])
                self.assertEqual(tools[0]["endTimeUnixNano"], ns_of(2))

    def test_bad_duration_with_a_pre_starts_at_the_pre(self):
        for dur in self.BAD_DURATIONS:
            with self.subTest(duration_ms=dur):
                pre = line("PreToolUse", t(1), tool_name="Bash", tool_use_id="toolu_q")
                post = line("PostToolUse", t(2), tool_name="Bash", tool_use_id="toolu_q",
                            duration_ms=dur)
                for order in ([pre, post], [post, pre]):
                    spans, c = run(order)
                    self.assertEqual((c["lines_unreadable"], c["durations_ignored"]), (0, 1))
                    span = tool(spans, A, "toolu_q")
                    self.assertEqual(span["startTimeUnixNano"], ns_of(1))
                    self.assertEqual(span["endTimeUnixNano"], ns_of(2))
                    self.assertEqual(span["status"], "ok")
                    self.assertNotIn("observation.completeness", span["attributes"])

    def test_bad_duration_on_a_failure_line_keeps_the_error_status(self):
        post = line("PostToolUseFailure", t(2), tool_name="Bash", tool_use_id="toolu_q",
                    duration_ms=-1, is_interrupt=False)
        spans, c = run([post])
        self.assertEqual((c["lines_unreadable"], c["durations_ignored"]), (0, 1))
        self.assertEqual(tool(spans, A, "toolu_q")["status"]["code"], 2)

    def test_bad_duration_is_never_multiplied(self):
        # 1e308 * 1e6 would overflow; the value is ignored before any arithmetic.
        post = line("PostToolUse", t(2), tool_name="Bash", tool_use_id="toolu_q",
                    duration_ms=1e308)
        spans, c = run([post])
        self.assertEqual(c["lines_unreadable"], 0)
        self.assertEqual(len(spans), 2)

    def test_null_and_absent_duration_are_not_counted_as_ignored(self):
        for extra in ({}, {"duration_ms": None}, {"duration_ms": 0}, {"duration_ms": 1e10}):
            with self.subTest(extra=extra):
                _, c = run([line("PostToolUse", t(2), tool_name="Bash",
                                 tool_use_id="toolu_q", **extra)])
                self.assertEqual(c["durations_ignored"], 0)

    def test_bad_duration_on_a_pre_line_is_counted_and_harmless(self):
        spans, c = run([line("PreToolUse", t(1), tool_name="Bash", tool_use_id="toolu_q",
                             duration_ms="x")])
        self.assertEqual((c["lines_unreadable"], c["durations_ignored"]), (0, 1))
        self.assertEqual(tool(spans, A, "toolu_q")["attributes"]["observation.completeness"],
                         "end-missing")

    def test_bad_duration_does_not_rescue_an_otherwise_bad_line(self):
        for extra in ({"tool_use_id": None}, {"session": "nope"}):
            with self.subTest(extra=extra):
                kw = dict(tool_name="Bash", tool_use_id="toolu_q", duration_ms=-1)
                kw.update(extra)
                spans, c = run([line("PostToolUse", t(2), **kw)])
                self.assertEqual((spans, c["lines_unreadable"], c["durations_ignored"]),
                                 ([], 1, 0))

    def test_duration_bounds_are_inclusive_and_absent_is_fine(self):
        for dur in (0, 0.0, 1, 12.5, 1e10, 10 ** 10):
            with self.subTest(duration_ms=dur):
                post = line("PostToolUse", t(2), tool_name="Bash", tool_use_id="toolu_q",
                            duration_ms=dur)
                spans, c = run([post])
                self.assertEqual(c["lines_unreadable"], 0)
                self.assertGreaterEqual(tool(spans, A, "toolu_q")["startTimeUnixNano"], 0)
        for extra in ({}, {"duration_ms": None}):
            with self.subTest(extra=extra):
                post = line("PostToolUse", t(2), tool_name="Bash", tool_use_id="toolu_q",
                            **extra)
                spans, c = run([post])
                self.assertEqual(c["lines_unreadable"], 0)
                self.assertEqual(
                    tool(spans, A, "toolu_q")["attributes"]["observation.completeness"],
                    "start-missing")

    def test_one_bad_line_does_not_spoil_the_others(self):
        good = line("PostToolUse", t(2), tool_name="Bash", tool_use_id="toolu_ok",
                    duration_ms=5)
        bad_event = json.dumps({"ts": t(1), "event": ["x"], "session_id": A}).encode()
        bad_dur = line("PostToolUse", t(3), tool_name="Bash", tool_use_id="toolu_bd",
                       duration_ms=1e308)
        spans, c = run([bad_event, good, bad_dur])
        self.assertEqual((c["lines_unreadable"], c["durations_ignored"]), (1, 1))
        ids = {s["spanId"] for s in spans}
        self.assertIn(sid(A, "tool", "toolu_ok"), ids)
        self.assertIn(sid(A, "tool", "toolu_bd"), ids)


class LoneSurrogates(unittest.TestCase):
    """HOOKLOG-SEC-2-3: a JSON-escaped lone surrogate in a read field is one bad line.

    The surrogates are built at runtime and only ever held in memory: json.dumps
    writes them as ASCII \\udXXX escapes, so no file or stream gets a decoded one.
    """

    LO = json.loads('"\\ud800"')
    HI = json.loads('"\\udfff"')
    MID = json.loads('"\\udc00"')

    def tool_pair(self, tuid, session=A, **kw):
        return [line("PreToolUse", t(1), session=session, tool_name="Bash",
                     tool_use_id=tuid, **kw),
                line("PostToolUse", t(2), session=session, tool_name="Bash",
                     tool_use_id=tuid, duration_ms=5)]

    def test_surrogate_in_a_read_field_is_counted_unreadable_and_the_run_continues(self):
        for sur in (self.LO, self.MID, self.HI):
            cases = {
                "tool_use_id": [line("PreToolUse", t(1), tool_name="Bash",
                                     tool_use_id="bad" + sur)],
                "tool_use_id_post": [line("PostToolUse", t(1), tool_name="Bash",
                                          tool_use_id="bad" + sur, duration_ms=1)],
                "prompt_id": [line("PreToolUse", t(1), tool_name="Bash",
                                   tool_use_id="toolu_bad", prompt="p" + sur)],
                "agent_id_on_tool": [line("PreToolUse", t(1), tool_name="Bash",
                                          tool_use_id="toolu_bad", scope="subagent",
                                          agent_id="ag" + sur)],
                "agent_id_on_start": [line("SubagentStart", t(1), scope="subagent",
                                           agent_id="ag" + sur, agent_type="Explore")],
                "agent_id_on_stop": [line("SubagentStop", t(1), scope="subagent",
                                          agent_id="ag" + sur, agent_type="Explore")],
                "tool_name": [line("PreToolUse", t(1), tool_name="B" + sur,
                                   tool_use_id="toolu_bad")],
                "agent_type_on_start": [line("SubagentStart", t(1), scope="subagent",
                                             agent_id="ag", agent_type="Ex" + sur)],
                "agent_type_on_tool": [line("PreToolUse", t(1), tool_name="Bash",
                                            tool_use_id="toolu_bad", agent_type="x" + sur)],
                "input_subagent_type": [line("PreToolUse", t(1), tool_name="Agent",
                                             tool_use_id="toolu_bad",
                                             input={"subagent_type": "Ex" + sur})],
            }
            for name, bad in cases.items():
                with self.subTest(field=name, code=hex(ord(sur))):
                    # Two sessions: the bad line is in A, B is untouched.
                    lines = bad + self.tool_pair("toolu_ok", session=B)
                    spans, c = run(lines)
                    self.assertEqual(c["lines_unreadable"], 1)
                    self.assertEqual({s["traceId"] for s in spans}, {B.replace("-", "")})
                    self.assertIn(sid(B, "tool", "toolu_ok"), {s["spanId"] for s in spans})

    def test_surrogate_in_a_field_that_is_never_read_is_unaffected(self):
        lines = self.tool_pair("toolu_ok", input={"command": "x" + self.LO, "n": [self.HI]},
                               error="e" + self.MID, cwd="c" + self.LO,
                               agent_transcript_path="p" + self.HI)
        spans, c = run(lines)
        self.assertEqual(c["lines_unreadable"], 0)
        self.assertEqual(len(spans), 2)
        self.assertIn(sid(A, "tool", "toolu_ok"), {s["spanId"] for s in spans})
        raw = convert.serialize(spans)
        self.assertTrue(raw.isascii())

    def test_surrogate_in_an_ignored_event_is_still_ignored(self):
        spans, c = run([line("UserPromptSubmit", t(1), prompt_id="p" + self.LO)])
        self.assertEqual((spans, c["events_ignored"], c["lines_unreadable"]), ([], 1, 0))

    def test_two_session_cli_run_exits_zero_and_writes_the_other_session(self):
        data = b"\n".join(
            [line("PreToolUse", t(1), tool_name="Bash", tool_use_id="bad" + self.LO,
                  prompt="p" + self.HI)]
            + self.tool_pair("toolu_a", session=A) + self.tool_pair("toolu_b", session=B))
        self.assertTrue(data.isascii())
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "in.jsonl")
            out = os.path.join(tmp, "out.json")
            with open(src, "wb") as handle:
                handle.write(data)
            buf, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
                code = cli.main(["convert", src, "--out", out])
            self.assertEqual((code, err.getvalue()), (0, ""))
            result = json.loads(buf.getvalue())
            self.assertEqual(result["lines_unreadable"], 1)
            self.assertEqual(result["spans_written"], 4)
            with open(out, encoding="ascii") as handle:
                spans = json.load(handle)
            self.assertEqual({s["traceId"] for s in spans},
                             {A.replace("-", ""), B.replace("-", "")})


class Privacy(Base):
    def test_canaries_absent_from_output_bytes(self):
        raw = convert.serialize(self.spans)
        for canary in CANARIES:
            self.assertNotIn(canary.encode(), raw)
        for needle in (b"@", b"C:\\\\", b"redacted", b"agent_transcript", b"response_chars"):
            self.assertNotIn(needle, raw)

    def test_canaries_absent_from_cli_streams(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "o.json")
            cmd = [sys.executable, "-B", "-m", "claude_hook_log", "convert", FIX1, FIX2,
                   "--out", out]
            proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0)
            combined = proc.stdout + proc.stderr
            for needle in CANARIES + (tmp, FIX1, "Traceback"):
                self.assertNotIn(needle, combined)
            self.assertIn("spans_written", proc.stdout)
            with open(out, "rb") as handle:
                raw = handle.read()
            for canary in CANARIES:
                self.assertNotIn(canary.encode(), raw)
            self.assertEqual(raw, convert.serialize(self.spans))
            proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(json.loads(proc.stdout), {"error": "output_exists"})
            self.assertNotIn(tmp, proc.stdout + proc.stderr)

    def test_bridge_accepts_every_trace(self):
        counts = {}
        for span in self.spans:
            counts[span["traceId"]] = counts.get(span["traceId"], 0) + 1
        result = map_spans(self.spans, "claude-code")
        self.assertEqual(result["dropped"], [])
        self.assertEqual(result["unreadable"], 0)
        self.assertEqual(len(result["documents"]), len(counts))
        for trace_id, doc in result["documents"]:
            self.assertEqual(len(doc["spans"]), counts[trace_id])
            bridge.validate_artifact(doc, canonical_bytes(doc))
            self.assertEqual(doc["run"]["metadata"]["producer"], "claude-code")

    def test_bridge_accepts_each_session_alone(self):
        for session in (A, B):
            spans, _ = run(self.lines, session=session)
            result = map_spans(spans, "claude-code")
            self.assertEqual(result["dropped"], [])
            for _, doc in result["documents"]:
                bridge.validate_artifact(doc, canonical_bytes(doc))


class BridgePin(Base):
    """Pins the converter vocabulary to the bridge's live hook-log gate.

    Equality, not subset: _vocab.SPAN_NAMES and _vocab.OUTPUT_ATTRIBUTE_KEYS
    are the exact names and keys the converter can emit, and the gate
    (bridge.LIVE_HOOK_LOG_*) must accept exactly that set. A subset would let
    the gate accept names the converter never emits; a converter addition the
    gate lacks would be refused live. Either drift fails here, not silently.
    """

    def test_vocab_pinned_to_live_hook_log_gate(self):
        self.assertEqual(_vocab.SPAN_NAMES, bridge.LIVE_HOOK_LOG_SPAN_NAMES)
        self.assertEqual(_vocab.OUTPUT_ATTRIBUTE_KEYS, bridge.LIVE_HOOK_LOG_ATTRIBUTE_KEYS)
        for s in self.spans:
            with self.subTest(name=s["name"]):
                self.assertIn(s["name"], bridge.LIVE_HOOK_LOG_SPAN_NAMES)
                self.assertLessEqual(set(s["attributes"]), bridge.LIVE_HOOK_LOG_ATTRIBUTE_KEYS)


class CapsMatchContract(unittest.TestCase):
    """HOOKLOG-ZOO-3-10: converter caps copied by value must equal the contract's.

    claude_hook_log imports nothing from agentscope_importer (SPEC §2), so the
    caps are copies. This test, which may import the contract, fails if either
    side moves alone. The converter's input cap (cli.MAX_TOTAL_BYTES, the total
    size of the hook-log files read) has no counterpart in contract.py, which
    bounds what is imported, not what is read, so it is not pinned here.
    """

    def test_max_spans_equals_contract_max_spans_per_import(self):
        from agentscope_importer import contract
        self.assertEqual(convert.MAX_SPANS, contract.MAX_SPANS_PER_IMPORT)

    def test_max_output_bytes_equals_contract_max_bytes_per_import(self):
        # The converter output is the snapshot that deliver_snapshot refuses
        # above max_bytes_per_import (default MAX_BYTES_PER_IMPORT).
        from agentscope_importer import contract
        self.assertEqual(cli.MAX_OUTPUT_BYTES, contract.MAX_BYTES_PER_IMPORT)


class CliRefusals(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.out = os.path.join(self.tmp, "out.json")

    def tearDown(self):
        self._tmp.cleanup()

    def call(self, argv):
        buf, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            code = cli.main(argv)
        return code, buf.getvalue(), err.getvalue()

    def assertRefused(self, argv, name, exit_code=2):
        code, out, err = self.call(argv)
        self.assertEqual(code, exit_code)
        self.assertEqual(json.loads(out), {"error": name})
        self.assertFalse(os.path.exists(self.out))
        self.assertNotIn(self.tmp, out + err)
        self.assertEqual([n for n in os.listdir(self.tmp) if n.endswith(".tmp")], [])

    def write(self, name, data):
        path = os.path.join(self.tmp, name)
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    def test_success_counters(self):
        code, out, _ = self.call(["convert", FIX1, FIX2, "--out", self.out])
        self.assertEqual(code, 0)
        result = json.loads(out)
        self.assertEqual(list(result), sorted(result))
        self.assertTrue(all(isinstance(v, int) for v in result.values()))
        with open(self.out, encoding="ascii") as handle:
            self.assertEqual(result["spans_written"], len(json.load(handle)))

    def test_input_too_large(self):
        with mock.patch.object(cli, "MAX_TOTAL_BYTES", 100):
            self.assertRefused(["convert", FIX1, "--out", self.out], "input_too_large")

    def test_input_too_large_counts_all_files_together(self):
        size = os.path.getsize(FIX1) + os.path.getsize(FIX2) - 1
        with mock.patch.object(cli, "MAX_TOTAL_BYTES", size):
            self.assertRefused(["convert", FIX1, FIX2, "--out", self.out], "input_too_large")

    def test_input_unreadable(self):
        self.assertRefused(["convert", os.path.join(self.tmp, "missing.jsonl"),
                            "--out", self.out], "input_unreadable")

    def test_directory_and_denied_input_are_unreadable(self):
        self.assertRefused(["convert", self.tmp, "--out", self.out], "input_unreadable")
        path = os.path.join(self.tmp, "denied.jsonl")
        real_open = open
        def denied(name, *args, **kwargs):
            if name == path:
                raise PermissionError("denied")
            return real_open(name, *args, **kwargs)
        with mock.patch("builtins.open", side_effect=denied):
            self.assertRefused(["convert", path, "--out", self.out], "input_unreadable")

    def test_output_exists_checked_before_reading(self):
        self.write("out.json", b"keep")
        code, out, _ = self.call(["convert", os.path.join(self.tmp, "missing.jsonl"),
                                  "--out", self.out])
        self.assertEqual((code, json.loads(out)), (2, {"error": "output_exists"}))
        with open(self.out, "rb") as handle:
            self.assertEqual(handle.read(), b"keep")

    def test_dangling_output_path_is_refused_at_both_checks(self):
        for checks in ([True], [False, True]):
            with self.subTest(checks=checks), mock.patch.object(cli.os.path, "lexists", side_effect=checks) as lexists, \
                    mock.patch.object(cli.os.path, "exists", return_value=False), \
                    mock.patch.object(cli.os, "replace") as replace, \
                    mock.patch.object(cli, "_read_inputs", wraps=cli._read_inputs) as read:
                code, out, _ = self.call(["convert", FIX1, "--out", self.out])
                self.assertEqual((code, json.loads(out)), (2, {"error": "output_exists"}))
                self.assertEqual(lexists.call_count, len(checks))
                if len(checks) == 1:
                    read.assert_not_called()
                replace.assert_not_called()
            self.assertFalse(os.path.exists(self.out))
            self.assertFalse(any(name.endswith(".tmp") for name in os.listdir(self.tmp)))

    def test_output_too_large(self):
        with mock.patch.object(cli, "MAX_OUTPUT_BYTES", 10):
            self.assertRefused(["convert", FIX1, "--out", self.out], "output_too_large")

    def test_output_cap_boundary_exactly_at_the_cap_is_written(self):
        # HOOKLOG-TST-3-7: `len(raw) > MAX_OUTPUT_BYTES` refuses only above the cap.
        probe_out = os.path.join(self.tmp, "probe.json")
        code, _, _ = self.call(["convert", FIX1, "--out", probe_out])
        self.assertEqual(code, 0)
        size = os.path.getsize(probe_out)
        os.remove(probe_out)
        with mock.patch.object(cli, "MAX_OUTPUT_BYTES", size):
            code, out, _ = self.call(["convert", FIX1, "--out", self.out])
        self.assertEqual(code, 0)
        self.assertEqual(os.path.getsize(self.out), size)
        self.assertNotIn("error", json.loads(out))

    def test_output_cap_boundary_one_byte_over_the_cap_is_refused(self):
        probe_out = os.path.join(self.tmp, "probe.json")
        code, _, _ = self.call(["convert", FIX1, "--out", probe_out])
        self.assertEqual(code, 0)
        size = os.path.getsize(probe_out)
        os.remove(probe_out)
        with mock.patch.object(cli, "MAX_OUTPUT_BYTES", size - 1):
            self.assertRefused(["convert", FIX1, "--out", self.out], "output_too_large")

    def test_output_unwritable(self):
        out = os.path.join(self.tmp, "no_such_dir", "out.json")
        code, stdout, _ = self.call(["convert", FIX1, "--out", out])
        self.assertEqual((code, json.loads(stdout)), (2, {"error": "output_unwritable"}))

    def test_output_unwritable_on_replace_failure(self):
        with mock.patch.object(cli.os, "replace", side_effect=OSError("x")):
            self.assertRefused(["convert", FIX1, "--out", self.out], "output_unwritable")

    def test_span_id_collision(self):
        with mock.patch.object(convert, "span_id_for", lambda *a: "f" * 16):
            self.assertRefused(["convert", FIX1, "--out", self.out], "span_id_collision")

    def test_too_many_spans(self):
        with mock.patch.object(convert, "MAX_SPANS", 5):
            self.assertRefused(["convert", FIX1, "--out", self.out], "too_many_spans")

    def test_session_invalid(self):
        self.assertRefused(["convert", FIX1, "--session", "CANARY_INPUT_7f3a",
                            "--out", self.out], "session_invalid")

    def test_no_spans_exits_one(self):
        path = self.write("junk.jsonl", b"garbage\n\n{}\n")
        self.assertRefused(["convert", path, "--out", self.out], "no_spans", exit_code=1)

    def test_session_flag_keeps_one_session(self):
        code, _, _ = self.call(["convert", FIX1, FIX2, "--session", B, "--out", self.out])
        self.assertEqual(code, 0)
        with open(self.out, encoding="ascii") as handle:
            spans = json.load(handle)
        self.assertEqual({s["traceId"] for s in spans}, {B.replace("-", "")})

    # ---- HOOKLOG-SEC-1-6: limits and the in-write no-overwrite check ----------
    # The literals below are on purpose: they must fail if a limit constant moves.

    MIB16 = 16 * 1024 * 1024

    def padded(self, total):
        """A valid one-line log padded with blanks to exactly total bytes."""
        head = line("PreToolUse", t(1), tool_name="Bash", tool_use_id="toolu_pad") + b"\n"
        return head + b" " * (total - len(head))

    def test_input_of_exactly_16_mib_is_accepted(self):
        data = self.padded(self.MIB16)
        self.assertEqual(len(data), 16_777_216)
        code, out, _ = self.call(["convert", self.write("a.jsonl", data), "--out", self.out])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["spans_written"], 2)

    def test_input_of_16_mib_plus_one_byte_is_refused(self):
        data = self.padded(self.MIB16 + 1)
        self.assertEqual(len(data), 16_777_217)
        self.assertRefused(["convert", self.write("a.jsonl", data), "--out", self.out],
                           "input_too_large")

    def test_two_inputs_totalling_exactly_16_mib_are_accepted_and_one_more_byte_is_not(self):
        half = self.MIB16 // 2
        first = self.write("a.jsonl", self.padded(half))
        second = self.write("b.jsonl", b" " * half)
        code, _, _ = self.call(["convert", first, second, "--out", self.out])
        self.assertEqual(code, 0)
        os.remove(self.out)
        third = self.write("c.jsonl", b" " * (half + 1))
        self.assertRefused(["convert", first, third, "--out", self.out], "input_too_large")

    def pre_lines(self, count):
        return b"\n".join(
            line("PreToolUse", t(1), tool_name="Bash", tool_use_id="toolu_%05d" % i)
            for i in range(count))

    def test_exactly_10000_spans_succeed(self):
        # N Pre lines of one turn give N tool spans and one turn span.
        spans, _ = run(self.pre_lines(9_999).split(b"\n"))
        self.assertEqual(len(spans), 10_000)
        path = self.write("a.jsonl", self.pre_lines(9_999))
        code, out, _ = self.call(["convert", path, "--out", self.out])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["spans_written"], 10_000)

    def test_10001_spans_are_refused(self):
        with self.assertRaises(convert.ConvertError) as ctx:
            run(self.pre_lines(10_000).split(b"\n"))
        self.assertEqual(ctx.exception.code, "too_many_spans")
        path = self.write("a.jsonl", self.pre_lines(10_000))
        self.assertRefused(["convert", path, "--out", self.out], "too_many_spans")

    def test_output_appearing_during_conversion_is_not_overwritten(self):
        real = convert.convert_lines

        def appear(lines, session=None):
            result = real(lines, session)
            with open(self.out, "wb") as handle:  # created after the pre-check
                handle.write(b"keep")
            return result

        with mock.patch.object(convert, "convert_lines", side_effect=appear):
            code, out, err = self.call(["convert", FIX1, "--out", self.out])
        self.assertEqual((code, json.loads(out)), (2, {"error": "output_exists"}))
        with open(self.out, "rb") as handle:
            self.assertEqual(handle.read(), b"keep")
        self.assertEqual([n for n in os.listdir(self.tmp) if n.endswith(".tmp")], [])
        self.assertNotIn(self.tmp, out + err)

    def test_malformed_lines_are_counted_not_crashes(self):
        data = b"\n".join([
            json.dumps({"ts": t(1), "event": ["x"], "session_id": A}).encode(),
            json.dumps({"ts": t(1), "event": {"x": 1}, "session_id": A}).encode(),
            line("PreToolUse", t(1), tool_name="Bash", tool_use_id="toolu_o"),
            line("PostToolUse", t(2), tool_name="Bash", tool_use_id="toolu_o",
                 duration_ms=1e308),
        ])
        code, out, err = self.call(["convert", self.write("bad.jsonl", data),
                                    "--out", self.out])
        self.assertEqual((code, err), (0, ""))
        result = json.loads(out)
        self.assertEqual(result["lines_unreadable"], 2)
        self.assertEqual(result["durations_ignored"], 1)
        self.assertEqual(result["spans_written"], 2)
        self.assertNotIn("Traceback", out + err)

    def test_unexpected_exception_is_internal_error(self):
        for exc in (RuntimeError("CANARY_INPUT_7f3a"), OverflowError("CANARY_INPUT_7f3a"),
                    RecursionError("CANARY_INPUT_7f3a"), MemoryError("CANARY_INPUT_7f3a")):
            with self.subTest(exc=type(exc).__name__):
                with mock.patch.object(convert, "convert_lines", side_effect=exc):
                    code, out, err = self.call(["convert", FIX1, "--out", self.out])
                self.assertEqual(code, 2)
                self.assertEqual(json.loads(out), {"error": "internal_error"})
                self.assertEqual(err, "")
                self.assertNotIn("CANARY", out + err)
                self.assertNotIn("Traceback", out + err)
                self.assertFalse(os.path.exists(self.out))
                self.assertEqual([n for n in os.listdir(self.tmp) if n.endswith(".tmp")], [])

    def test_unexpected_exception_in_serialize_is_internal_error(self):
        with mock.patch.object(convert, "serialize", side_effect=ValueError("x")):
            self.assertRefused(["convert", FIX1, "--out", self.out], "internal_error")

    def test_internal_error_in_readme_refusal_table(self):
        with open(os.path.join(ROOT, "claude_hook_log", "README.md"), encoding="utf-8") as h:
            self.assertIn("| `internal_error` |", h.read())

    def test_usage_error_is_fixed_text(self):
        # HOOKLOG-TST-2-5: argparse's own messages echo the offending value
        # ("unrecognized arguments: --bad=...", "invalid choice: ..."), so these
        # fail if the _Parser.error override is removed. A missing --out alone
        # echoes nothing and proves nothing.
        marker = "CANARY_ARG_%s" % os.urandom(4).hex()
        cases = {
            "unknown flag with =": ["convert", FIX1, "--out", self.out, "--bad=" + marker],
            "unknown flag, separate value": ["convert", FIX1, "--out", self.out,
                                             "--bad", marker],
            "unknown subcommand": [marker],
            "unknown subcommand with flags": [marker, "--out", self.out],
            "unknown top-level flag": ["--bad=" + marker, "convert", FIX1, "--out", self.out],
        }
        for name, argv in cases.items():
            with self.subTest(case=name):
                code, out, err = self.call(argv)
                self.assertEqual(code, 2)
                self.assertEqual(err, "error: invalid arguments\n")
                self.assertNotIn(marker, out + err)
                self.assertEqual(out, "")
                self.assertFalse(os.path.exists(self.out))

    def test_usage_error_from_the_real_command_line_is_fixed_text(self):
        marker = "CANARY_ARG_%s" % os.urandom(4).hex()
        for argv in (["convert", FIX1, "--out", self.out, "--bad=" + marker], [marker]):
            proc = subprocess.run(
                [sys.executable, "-B", "-m", "claude_hook_log"] + argv, cwd=ROOT,
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(proc.stderr, "error: invalid arguments\n")
            self.assertNotIn(marker, proc.stdout + proc.stderr)


# ---- HOOKLOG-SEC-1-4 / F-2: conversion time is linear-ish, output unchanged -------

STRESS = os.path.join(HERE, "fixtures", "claude_hook_log_stress.jsonl")
GOLDEN_BOTH = os.path.join(HERE, "fixtures", "claude_hook_log_expected_both.json")
GOLDEN_STRESS = os.path.join(HERE, "fixtures", "claude_hook_log_expected_stress.json")


def naive_match(starts, agent_calls, window_s=10.0, jitter_s=1.0):
    """The pre-F-2 O(starts x calls) matcher, copied from c722cf1 as an oracle."""
    candidates_for_start = {}
    starts_for_call = {call["tool_use_id"]: [] for call in agent_calls}
    for s in starts:
        found = []
        for p in agent_calls:
            if p.get("agent_id") is not None and p["agent_id"] == s["agent_id"]:
                continue
            if p["ts"] > s["ts"] + jitter_s or s["ts"] - p["ts"] > window_s:
                continue
            wanted = p.get("subagent_type") or "general-purpose"
            if wanted != s["agent_type"]:
                continue
            found.append(p["tool_use_id"])
        candidates_for_start[s["agent_id"]] = found
        for tuid in found:
            starts_for_call[tuid].append(s["agent_id"])
    result = {}
    for s in starts:
        aid = s["agent_id"]
        cands = candidates_for_start[aid]
        if len(cands) == 1 and len(starts_for_call[cands[0]]) == 1:
            result[aid] = (cands[0], "parent-inferred")
        elif cands:
            result[aid] = (None, "parent-ambiguous")
        else:
            result[aid] = (None, "parent-unmatched")
    return result


class ByteIdenticalOutput(unittest.TestCase):
    """The F-2 rewrite must not change a single output byte.

    The expected files were generated from c722cf1 (before the rewrite) on
    synthetic input only. The stress fixture is a seeded random log with
    nested Agent calls, parallel launches, window-edge Starts and trailing
    Stops across three sessions.
    """

    def expect(self, files, golden):
        spans, _ = run(read_lines(*files))
        with open(golden, "rb") as handle:
            self.assertEqual(convert.serialize(spans), handle.read())

    def test_both_synthetic_fixtures_match_pre_change_bytes(self):
        self.expect([FIX1, FIX2], GOLDEN_BOTH)

    def test_stress_fixture_matches_pre_change_bytes(self):
        self.expect([STRESS], GOLDEN_STRESS)

    def test_stress_fixture_exercises_every_parent_outcome(self):
        _, c = run(read_lines(STRESS))
        for key in ("parent_inferred", "parent_ambiguous", "parent_unmatched",
                    "trailing_stops"):
            self.assertGreater(c[key], 0, key)

    def test_stress_fixture_is_order_independent(self):
        lines = read_lines(STRESS)
        random.Random(5).shuffle(lines)
        spans, _ = run(lines)
        with open(GOLDEN_STRESS, "rb") as handle:
            self.assertEqual(convert.serialize(spans), handle.read())


class MatcherAgainstNaiveOracle(unittest.TestCase):
    def test_random_cases_agree_with_the_naive_matcher(self):
        rng = random.Random(77)
        types = ["Explore", "Plan", "general-purpose"]
        agents = ["m%d" % i for i in range(6)]
        for trial in range(600):
            starts = [{"agent_id": "s%d" % i, "agent_type": rng.choice(types),
                       "ts": 100.0 + rng.randrange(0, 60) * 0.5}
                      for i in range(rng.randint(0, 10))]
            # Start agents may also be call makers (nested launches).
            callers = agents + [s["agent_id"] for s in starts] + [None, None, None]
            calls = [{"tool_use_id": "t%d" % i,
                      "subagent_type": rng.choice(types + [None, ""]),
                      "ts": 100.0 + rng.randrange(0, 60) * 0.5,
                      "agent_id": rng.choice(callers)}
                     for i in range(rng.randint(0, 14))]
            want = naive_match(starts, calls)
            self.assertEqual(convert.match_subagent_parents(starts, calls), want,
                             (trial, starts, calls))

    def test_inclusive_edges_on_the_float_grid_agree(self):
        for base in (100.0, 1796425800.123, 0.1):
            for delta in (-1e-6, 0.0, 1e-6):
                for offset in (1.0, -10.0):  # jitter edge, window edge
                    s = {"agent_id": "a", "agent_type": "Explore", "ts": base}
                    c = {"tool_use_id": "t", "subagent_type": "Explore",
                         "ts": base + offset + delta}
                    self.assertEqual(convert.match_subagent_parents([s], [c]),
                                     naive_match([s], [c]), (base, delta, offset))


def naive_withdraw(matches, call_caller):
    """The pre-F-2 per-agent walk, copied from c722cf1 as an oracle."""
    inferred = {aid: tuid for aid, (tuid, label) in matches.items()
                if label == "parent-inferred"}
    result = dict(matches)
    for aid, tuid in inferred.items():
        seen = set()
        caller = call_caller.get(tuid)
        while caller is not None:
            if caller == aid or caller in seen:
                result[aid] = (None, "parent-unmatched")
                break
            seen.add(caller)
            caller = call_caller.get(inferred.get(caller))
    return result


class WithdrawAgainstNaiveOracle(unittest.TestCase):
    def test_random_graphs_agree_with_the_naive_walk(self):
        rng = random.Random(11)
        for trial in range(1500):
            agents = ["a%d" % i for i in range(rng.randint(1, 9))]
            calls = {}
            matches = {}
            for i, aid in enumerate(agents):
                kind = rng.choice(["inferred", "inferred", "inferred", "ambiguous", "unmatched"])
                if kind == "inferred":
                    tuid = "t%d" % i
                    calls[tuid] = rng.choice(agents + [None, None])
                    matches[aid] = (tuid, "parent-inferred")
                elif kind == "ambiguous":
                    matches[aid] = (None, "parent-ambiguous")
                else:
                    matches[aid] = (None, "parent-unmatched")
            self.assertEqual(convert.withdraw_cyclic_parents(matches, calls),
                             naive_withdraw(matches, calls), (trial, matches, calls))


class WithdrawCyclicParentsTime(unittest.TestCase):
    """HOOKLOG-TST-3-2: withdraw_cyclic_parents walks every chain once.

    Called directly on a leaf-first chain (a0's call is made by a1, a1's by
    a2, ... the last by nobody). Measured on the development machine at
    10,000 agents: about 0.01 s as written (the whole test); 12.2 s with the
    shared verdict lookup removed (`elif node in looping`), and 12.8 s when
    only `looping[aid]` is cached. The bound is 100x the first and a
    twelfth of the others, so it fails only on quadratic work.
    """

    AGENTS = 10_000
    LIMIT_S = 1.0

    def test_leaf_first_chain_is_walked_once(self):
        import time
        n = self.AGENTS
        matches = {"a%d" % i: ("t%d" % i, "parent-inferred") for i in range(n)}
        callers = {"t%d" % i: ("a%d" % (i + 1) if i + 1 < n else None) for i in range(n)}
        started = time.perf_counter()
        result = convert.withdraw_cyclic_parents(matches, callers)
        elapsed = time.perf_counter() - started
        self.assertEqual(result, matches)
        self.assertLess(elapsed, self.LIMIT_S, elapsed)


class LargeInputTime(unittest.TestCase):
    """HOOKLOG-SEC-1-4 / F-2: 16,000 crafted lines were 38 s before the fix.

    The bound is generous (10 s): it only has to fail on quadratic work.
    """

    LIMIT_S = 10.0

    def timed(self, lines):
        import time
        started = time.perf_counter()
        try:
            run(lines)
        except convert.ConvertError as exc:
            self.assertEqual(exc.code, "too_many_spans")
        return time.perf_counter() - started

    def test_16000_lines_distinct_agent_and_agent_call_per_line(self):
        lines = [
            line("PreToolUse", t(0), tool_name="Agent", tool_use_id="toolu_%05d" % i,
                 scope="subagent", agent_id="agent-%05d" % i, agent_type="X",
                 input={"subagent_type": "Explore"})
            for i in range(16_000)]
        elapsed = self.timed(lines)
        self.assertLess(elapsed, self.LIMIT_S, elapsed)

    def test_16000_lines_of_starts_and_calls_with_one_second_spacing(self):
        lines = []
        for i in range(8_000):
            ts = "2026-12-04T%02d:%02d:%02d.000+00:00" % (i // 3600, i // 60 % 60, i % 60)
            lines.append(line("PreToolUse", ts, tool_name="Agent",
                              tool_use_id="toolu_%05d" % i,
                              input={"subagent_type": "Explore"}))
            lines.append(line("SubagentStart", ts, scope="subagent",
                              agent_id="agent-%05d" % i, agent_type="Explore"))
        elapsed = self.timed(lines)
        self.assertLess(elapsed, self.LIMIT_S, elapsed)

    def test_16000_lines_of_starts_and_calls_all_at_one_instant(self):
        # Every Start matches every call: all ambiguous, and no pair list may be built.
        lines = []
        for i in range(8_000):
            lines.append(line("PreToolUse", t(0), tool_name="Agent",
                              tool_use_id="toolu_%05d" % i,
                              input={"subagent_type": "Explore"}))
            lines.append(line("SubagentStart", t(0), scope="subagent",
                              agent_id="agent-%05d" % i, agent_type="Explore"))
        elapsed = self.timed(lines)
        self.assertLess(elapsed, self.LIMIT_S, elapsed)


    def test_16000_lines_nested_one_agent_per_call_chain(self):
        # Agent k's call launches agent k+1 (distinct types, so one-to-one):
        # the longest inferred chain the line cap allows.
        lines = []
        for k in range(8_000):
            ts = "2026-12-04T%02d:%02d:%02d.000+00:00" % (k // 3600, k // 60 % 60, k % 60)
            kw = dict(scope="subagent", agent_id="ag%d" % (k - 1), agent_type="x") if k else {}
            lines.append(line("PreToolUse", ts, tool_name="Agent", tool_use_id="tu%d" % k,
                              input={"subagent_type": "T%d" % k}, **kw))
            lines.append(line("SubagentStart", ts, scope="subagent", agent_id="ag%d" % k,
                              agent_type="T%d" % k))
        elapsed = self.timed(lines)
        self.assertLess(elapsed, self.LIMIT_S, elapsed)


IDENTITY_BUCKETS = ("lines_unreadable", "events_ignored", "duplicate_lines",
                    "conflicting_duplicates", "lines_other_sessions", "lines_used")


class CounterIdentity(unittest.TestCase):
    """F-1: every input line lands in exactly one line-level bucket."""

    def mixed_lines(self):
        sur = json.loads('"\\ud800"')
        pre = line("PreToolUse", t(1), tool_name="Bash", tool_use_id="toolu_1")
        pre_b = line("PreToolUse", t(1), session=B, tool_name="Bash", tool_use_id="toolu_b")
        ag = dict(scope="subagent", agent_id="ag1", agent_type="Explore")
        return [
            b"", b"   ", b"{oops", b"[1]",                              # 4 unreadable
            line("PreToolUse", t(1), tool_name="Bash", tool_use_id="bad" + sur),  # unreadable
            line("UserPromptSubmit", t(0)),                              # ignored
            line("UserPromptSubmit", t(0), session=B),                   # ignored (B)
            pre, pre, pre,                                               # 1 used + 2 duplicates
            line("PreToolUse", t(5), tool_name="Bash", tool_use_id="toolu_1"),  # conflict
            line("PostToolUse", t(2), tool_name="Bash", tool_use_id="toolu_1",
                 duration_ms=-1),                                        # used, duration ignored
            line("PreToolUse", t(3), tool_use_id="toolu_noname"),        # used, name missing
            line("PreToolUse", t(3), tool_name="bad name", tool_use_id="toolu bad"),  # used
            line("SubagentStart", t(1), **ag),                           # used
            line("SubagentStop", t(2), **ag),                            # used
            line("SubagentStop", t(3), **ag),                            # conflict
            line("SubagentStop", t(4), scope="subagent", agent_id="ag2", agent_type=""),  # used
            pre_b, pre_b,                                                # other session x2
            line("PostToolUse", t(2), session=B, tool_name="Bash", tool_use_id="toolu_b"),
            line("PostToolUse", t(9), session=B, tool_name="Bash", tool_use_id="toolu_b"),
        ]

    def check(self, c, lines):
        self.assertEqual(c["lines_read"], len(lines))
        self.assertEqual(sum(c[k] for k in IDENTITY_BUCKETS), c["lines_read"], c)

    def test_every_bucket_is_hit_and_the_identity_holds_without_a_session_filter(self):
        lines = self.mixed_lines()
        spans, c = run(lines)
        self.check(c, lines)
        self.assertEqual(
            {k: c[k] for k in IDENTITY_BUCKETS},
            {"lines_unreadable": 5, "events_ignored": 2, "duplicate_lines": 3,
             "conflicting_duplicates": 3, "lines_other_sessions": 0, "lines_used": 9})
        self.assertEqual(c["lines_read"], 22)

    def test_every_bucket_is_hit_and_the_identity_holds_with_a_session_filter(self):
        lines = self.mixed_lines()
        for wanted in (A, A.upper(), B):
            spans, c = run(lines, session=wanted)
            self.check(c, lines)
        spans, c = run(lines, session=A)
        self.assertEqual(
            {k: c[k] for k in IDENTITY_BUCKETS},
            {"lines_unreadable": 5, "events_ignored": 2, "duplicate_lines": 2,
             "conflicting_duplicates": 2, "lines_other_sessions": 4, "lines_used": 7})
        spans, c = run(lines, session=B)
        self.assertEqual(
            {k: c[k] for k in IDENTITY_BUCKETS},
            {"lines_unreadable": 5, "events_ignored": 2, "duplicate_lines": 1,
             "conflicting_duplicates": 1, "lines_other_sessions": 11, "lines_used": 2})
        self.assertEqual(c["lines_read"], 22)

    def test_a_session_that_matches_nothing_still_accounts_for_every_line(self):
        lines = self.mixed_lines()
        _, c = run(lines, session="99999999-2222-4333-8444-555555555559")
        self.check(c, lines)
        self.assertEqual(c["lines_used"], 0)

    def test_identity_through_the_cli_with_blank_lines_and_both_sessions(self):
        lines = self.mixed_lines()
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "in.jsonl")
            with open(src, "wb") as handle:
                handle.write(b"\n".join(lines) + b"\n")
            for number, extra in enumerate(([], ["--session", A], ["--session", B.upper()])):
                out = os.path.join(tmp, "out%d.json" % number)
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    code = cli.main(["convert", src, "--out", out] + extra)
                self.assertEqual(code, 0)
                c = json.loads(buf.getvalue())
                self.assertEqual(c["lines_read"], len(lines))
                self.assertEqual(sum(c[k] for k in IDENTITY_BUCKETS), len(lines), c)

    def test_identity_on_the_two_fixtures_and_the_stress_file(self):
        for files in ([FIX1, FIX2], [FIX1], [STRESS]):
            lines = read_lines(*files)
            for session in (None, A, B):
                _, c = run(lines, session=session)
                self.check(c, lines)

    def test_identity_survives_shuffling(self):
        lines = self.mixed_lines()
        want = run(lines)[1]
        for seed in range(6):
            random.Random(seed).shuffle(lines)
            self.assertEqual(run(lines)[1], want)

    def test_field_level_counters_are_not_part_of_the_identity(self):
        _, c = run(self.mixed_lines())
        self.assertEqual((c["durations_ignored"], c["tool_name_missing"],
                          c["tool_name_unsafe"], c["tool_use_id_unsafe"]), (1, 1, 1, 1))

    def test_inputs_not_carried_is_exact_and_not_part_of_the_identity(self):
        # HOOKLOG-TST-4-2: the mixed lines carry no `input` key; add three
        # that do (one null) plus a byte-identical repeat that must not count.
        extra = [
            line("PreToolUse", t(20), tool_name="Bash", tool_use_id="toolu_i1",
                 input={"command": "x"}),
            line("PostToolUse", t(21), tool_name="Bash", tool_use_id="toolu_i1",
                 input=None),
            line("SubagentStart", t(22), scope="subagent", agent_id="agi",
                 agent_type="Explore", input={"subagent_type": "Explore"}),
        ]
        lines = self.mixed_lines() + extra + [extra[0]]
        _, c = run(lines)
        self.assertEqual(c["inputs_not_carried"], 3)
        self.check(c, lines)
        _, base = run(self.mixed_lines())
        self.assertEqual(base["inputs_not_carried"], 0)


class PairedAgentTiming(unittest.TestCase):
    def test_subagent_stop_before_start_clamps_span_and_direct_turn(self):
        kw = dict(scope="subagent", agent_id="ag", agent_type="Explore")
        spans, counters = run([line("SubagentStart", t(10), **kw),
                               line("SubagentStop", t(9), **kw)])
        sub, direct = agent(spans, A, "ag"), turn(spans, A, "p1")
        for span in (sub, direct):
            self.assertEqual(span["startTimeUnixNano"], ns_of(10))
            self.assertEqual(span["endTimeUnixNano"], ns_of(10))
        self.assertEqual(sub["parentSpanId"], direct["spanId"])
        self.assertEqual(sub["status"], "ok")
        for key, value in (("lines_used", 2), ("lines_unreadable", 0),
                           ("durations_ignored", 0), ("parent_unmatched", 1)):
            self.assertEqual(counters[key], value)

    def test_ordinary_and_missing_endpoints(self):
        kw = dict(scope="subagent", agent_id="ag", agent_type="Explore")
        spans, _ = run([line("SubagentStart", t(9), **kw), line("SubagentStop", t(10), **kw)])
        self.assertEqual(agent(spans, A, "ag")["startTimeUnixNano"], ns_of(9))
        self.assertEqual(agent(spans, A, "ag")["endTimeUnixNano"], ns_of(10))
        for event, missing in (("SubagentStart", "end-missing"), ("SubagentStop", "start-missing")):
            with self.subTest(event=event):
                spans, _ = run([line(event, t(9), **kw)])
                self.assertIn(missing, agent(spans, A, "ag")["attributes"]["observation.completeness"])


class StopWithoutStartTurn(unittest.TestCase):
    """HOOKLOG-TST-4-1: a stop with no Start joins its earliest tool's turn."""

    def build(self, prefix, count):
        ids = ["%s%02d" % (prefix, i) for i in range(count)]
        sub = dict(scope="subagent", agent_id="agS", agent_type="Explore")
        lines = [
            line("PreToolUse", t(1), prompt="p1", tool_name="Bash", tool_use_id="main_p1"),
            line("PreToolUse", t(30), prompt="p2", tool_name="Bash", tool_use_id="main_p2"),
        ]
        # The earliest subagent tool is on p1; every other one is later, on p2.
        lines.append(line("PreToolUse", t(5), prompt="p1", tool_name="Read",
                          tool_use_id=ids[-1], **sub))
        for number, tuid in enumerate(ids[:-1]):
            lines.append(line("PreToolUse", t(10 + number), prompt="p2",
                              tool_name="Read", tool_use_id=tuid, **sub))
        lines.append(line("SubagentStop", t(50), prompt="p2", **sub))
        return lines

    def test_the_stop_takes_the_turn_of_its_earliest_tool_not_its_own(self):
        # Set iteration order varies with the hash seed and the ids, so try
        # several id sets; the earliest tool is never first by construction.
        for prefix in ("a", "toolu_", "zz", "t-", "Q", "x_y_"):
            with self.subTest(prefix=prefix):
                spans, c = run(self.build(prefix, 16))
                self.assertEqual(c["trailing_stops"], 1)
                got = agent(spans, A, "agS")
                self.assertEqual(got["attributes"]["observation.completeness"],
                                 "start-missing")
                self.assertEqual(got["parentSpanId"], sid(A, "turn", "p1"))
                self.assertIn(sid(A, "turn", "p2"), {s["spanId"] for s in spans})
                self.assertEqual(got["attributes"]["turn.id"],
                                 turn(spans, A, "p1")["attributes"]["turn.id"])

    def test_the_earliest_tool_ties_break_on_tool_use_id(self):
        sub = dict(scope="subagent", agent_id="agS", agent_type="Explore")
        lines = [
            line("PreToolUse", t(1), prompt="p1", tool_name="Bash", tool_use_id="m1"),
            line("PreToolUse", t(2), prompt="p2", tool_name="Bash", tool_use_id="m2"),
            line("PreToolUse", t(5), prompt="p2", tool_name="Read", tool_use_id="b", **sub),
            line("PreToolUse", t(5), prompt="p1", tool_name="Read", tool_use_id="a", **sub),
            line("SubagentStop", t(9), prompt="p2", **sub),
        ]
        for seed in range(4):
            random.Random(seed).shuffle(lines)
            spans, _c = run(lines)
            self.assertEqual(agent(spans, A, "agS")["parentSpanId"], sid(A, "turn", "p1"))

    def test_the_earliest_tool_tie_breaks_for_every_agent_whatever_the_set_order(self):
        # HOOKLOG-TST-4-1 (r5): tool spans are built by iterating a set, so a
        # single tie is broken by hash order half the time and a one-agent
        # test passes under a broken tie-break on some seeds. Many agents each
        # tie two tools at one instant (smaller tool_use_id on p1, larger on
        # p2); a broken tie-break picks wrong for about half of them on any
        # seed, so every agent must still land on p1.
        prefixes = ("a", "toolu_", "zz", "t-", "Q", "x_y_", "m", "K9")
        lines = [
            line("PreToolUse", t(1), prompt="p1", tool_name="Bash", tool_use_id="m1"),
            line("PreToolUse", t(2), prompt="p2", tool_name="Bash", tool_use_id="m2"),
        ]
        agents_seen = []
        for number in range(32):
            aid = "ag%02d" % number
            agents_seen.append(aid)
            stem = prefixes[number % len(prefixes)] + "%02d" % ((number * 7) % 32)
            sub = dict(scope="subagent", agent_id=aid, agent_type="Explore")
            lines.append(line("PreToolUse", t(5), prompt="p2", tool_name="Read",
                              tool_use_id=stem + "_b", **sub))
            lines.append(line("PreToolUse", t(5), prompt="p1", tool_name="Read",
                              tool_use_id=stem + "_a", **sub))
            lines.append(line("SubagentStop", t(9), prompt="p2", **sub))
        spans, c = run(lines)
        self.assertEqual(c["trailing_stops"], 32)
        for aid in agents_seen:
            with self.subTest(agent=aid):
                self.assertEqual(agent(spans, A, aid)["parentSpanId"],
                                 sid(A, "turn", "p1"))

    def test_a_stop_with_no_tools_takes_its_own_prompt_id(self):
        spans, _ = run([
            line("PreToolUse", t(1), prompt="p1", tool_name="Bash", tool_use_id="m1"),
            line("SubagentStop", t(9), prompt="p2", scope="subagent", agent_id="agS",
                 agent_type="Explore"),
        ])
        self.assertEqual(agent(spans, A, "agS")["parentSpanId"], sid(A, "turn", "p2"))


class MissingVersusUnsafeNames(unittest.TestCase):
    """HOOKLOG-HON-2-8 and F-1: a missing tool_name is not an unsafe one."""

    def counts(self, lines):
        spans, c = run(lines)
        return spans, (c["tool_name_missing"], c["tool_name_unsafe"])

    def test_missing_null_and_empty_names_are_counted_as_missing(self):
        for extra in ({}, {"tool_name": None}, {"tool_name": ""}, {"tool_name": 7}):
            with self.subTest(extra=extra):
                spans, got = self.counts(
                    [line("PostToolUse", t(2), tool_use_id="toolu_n", **extra)])
                self.assertEqual(got, (1, 0))
                self.assertNotIn("gen_ai.tool.name", tool(spans, A, "toolu_n")["attributes"])

    def test_unsafe_names_are_counted_as_unsafe_not_missing(self):
        for name in ("a b", "x" * 129, "C:\\x", "sk-abc", "a@b.com"):
            with self.subTest(name=name):
                spans, got = self.counts(
                    [line("PostToolUse", t(2), tool_name=name, tool_use_id="toolu_n")])
                self.assertEqual(got, (0, 1))

    def test_a_name_on_either_line_is_not_missing(self):
        for first, second in (("Bash", None), (None, "Bash")):
            with self.subTest(first=first):
                spans, got = self.counts([
                    line("PreToolUse", t(1), tool_name=first, tool_use_id="toolu_n"),
                    line("PostToolUse", t(2), tool_name=second, tool_use_id="toolu_n")])
                self.assertEqual(got, (0, 0))
                self.assertEqual(tool(spans, A, "toolu_n")["attributes"]["gen_ai.tool.name"],
                                 "Bash")

    def test_the_pre_name_wins_over_the_post_name(self):
        # HOOKLOG-TST-4-3: both safe and different; the Pre's is used.
        spans, got = self.counts([
            line("PreToolUse", t(1), tool_name="Bash", tool_use_id="toolu_n"),
            line("PostToolUse", t(2), tool_name="Read", tool_use_id="toolu_n")])
        self.assertEqual(got, (0, 0))
        self.assertEqual(tool(spans, A, "toolu_n")["attributes"]["gen_ai.tool.name"],
                         "Bash")

    def test_unsafe_tool_use_id_is_counted_and_the_call_id_omitted(self):
        for tuid in ("toolu bad", "t" * 257, "-leading", "a\x01b"):
            with self.subTest(tuid=tuid):
                spans, c = run([line("PreToolUse", t(1), tool_name="Bash", tool_use_id=tuid)])
                self.assertEqual(c["tool_use_id_unsafe"], 1)
                tools = [s for s in spans if s["name"] == "tool.exec"]
                self.assertEqual(len(tools), 1)
                self.assertNotIn("gen_ai.tool.call.id", tools[0]["attributes"])
        _, c = run([line("PreToolUse", t(1), tool_name="Bash", tool_use_id="toolu_ok")])
        self.assertEqual(c["tool_use_id_unsafe"], 0)

class BoundaryCaps(unittest.TestCase):
    """HOOKLOG-TST-2-10: each cap is tested at the limit and one past it."""

    def tool_attrs(self, **kw):
        lines = [line("PreToolUse", t(1), **kw)]
        spans, c = run(lines)
        tools = [s for s in spans if s["name"] == "tool.exec"]
        self.assertEqual(len(tools), 1)
        return tools[0]["attributes"], c

    def test_tool_use_id_256_is_kept_and_257_is_not(self):
        attrs, c = self.tool_attrs(tool_name="Bash", tool_use_id="t" * 256)
        self.assertEqual(attrs["gen_ai.tool.call.id"], "t" * 256)
        self.assertEqual(c["tool_use_id_unsafe"], 0)
        attrs, c = self.tool_attrs(tool_name="Bash", tool_use_id="t" * 257)
        self.assertNotIn("gen_ai.tool.call.id", attrs)
        self.assertEqual(c["tool_use_id_unsafe"], 1)

    def test_unsafe_tool_use_id_keeps_the_span_and_empty_one_drops_the_line(self):
        attrs, c = self.tool_attrs(tool_name="Bash", tool_use_id="has space")
        self.assertNotIn("gen_ai.tool.call.id", attrs)
        self.assertEqual((c["tool_use_id_unsafe"], c["lines_unreadable"]), (1, 0))
        for empty in ("", None):
            with self.subTest(empty=empty):
                spans, c = run([line("PreToolUse", t(1), tool_name="Bash", tool_use_id=empty),
                                line("PreToolUse", t(2), tool_name="Bash", tool_use_id="toolu_ok")])
                self.assertEqual(c["lines_unreadable"], 1)
                self.assertEqual(c["tool_use_id_unsafe"], 0)
                self.assertEqual(len([s for s in spans if s["name"] == "tool.exec"]), 1)

    def test_tool_name_128_is_kept_and_129_is_not(self):
        attrs, c = self.tool_attrs(tool_name="n" * 128, tool_use_id="toolu_a")
        self.assertEqual(attrs["gen_ai.tool.name"], "n" * 128)
        self.assertEqual((c["tool_name_unsafe"], c["tool_name_missing"]), (0, 0))
        attrs, c = self.tool_attrs(tool_name="n" * 129, tool_use_id="toolu_a")
        self.assertNotIn("gen_ai.tool.name", attrs)
        self.assertEqual((c["tool_name_unsafe"], c["tool_name_missing"]), (1, 0))

    def role_of(self, atype):
        lines = [line("SubagentStart", t(1), scope="subagent", agent_id="ag1",
                      agent_type=atype),
                 line("SubagentStop", t(2), scope="subagent", agent_id="ag1",
                      agent_type=atype)]
        spans, c = run(lines)
        span = agent(spans, A, "ag1")
        return span["attributes"]["agent.role"], c["role_fallbacks"]

    def test_agent_type_is_checked_before_composed_role(self):
        original = convert.safe_text
        checked = []
        def predicate(value, *args, **kwargs):
            checked.append(value)
            return False if value == "Explore" else original(value, *args, **kwargs)
        with mock.patch.object(convert, "safe_text", side_effect=predicate):
            role, fallbacks = self.role_of("Explore")
        self.assertIn("Explore", checked)
        self.assertEqual((role, fallbacks), ("subagent", 1))

    def test_agent_type_119_keeps_its_role_and_120_falls_back(self):
        # The composed role is "subagent:" (9 chars) + type, capped at 128.
        role, fallbacks = self.role_of("a" * 119)
        self.assertEqual((role, len(role), fallbacks), ("subagent:" + "a" * 119, 128, 0))
        role, fallbacks = self.role_of("a" * 120)
        self.assertEqual((role, fallbacks), ("subagent", 1))

    def test_typed_trailing_stop_loses_its_type_and_is_counted(self):
        lines = [line("SubagentStop", t(2), scope="subagent", agent_id="ag9",
                      agent_type="Explore")]
        spans, c = run(lines)
        span = agent(spans, A, "ag9")
        self.assertEqual(span["attributes"]["agent.role"], "subagent")
        self.assertEqual(c["trailing_stops"], 1)
        self.assertEqual(c["role_fallbacks"], 0)
        self.assertEqual(span["status"], "ok")

    def test_safe_text_rejects_secret_prefixed_values(self):
        for value in ("Bearer abc123", "bearer abc123", "sk-ant-synthetic",
                      "SK-SYNTH", "ghp_" + "A" * 20, "token=abc", "password:abc",
                      "AKIA" + "0" * 16, "eyJ" + "a" * 12 + "." + "b" * 12 + "." + "c" * 10):
            with self.subTest(value=value):
                self.assertFalse(convert.safe_text(value))
                self.assertFalse(convert.safe_text(value, 256))
                attrs, c = self.tool_attrs(tool_name=value, tool_use_id="toolu_a")
                self.assertNotIn("gen_ai.tool.name", attrs)
                self.assertEqual(c["tool_name_unsafe"], 1)
        self.assertTrue(convert.safe_text("tokenizer-v2"))


class SafeTextMatchesBridge(unittest.TestCase):
    """HOOKLOG-ZOO-2-12: the converter's copied rules cannot drift from the bridge."""

    CORPUS = (
        "synth.user@example.test", "sk-ant-SYNTH_SECRET_0001", "Bearer SYNTH_SECRET_0001",
        "ghp_" + "A" * 36, "github_pat_" + "B" * 20, "glpat-" + "c" * 20,
        "xoxb-" + "1" * 20, "AKIA" + "0" * 16, "ASIA" + "0" * 16,
        "eyJ" + "a" * 12 + "." + "b" * 12 + "." + "c" * 10,
        "-----BEGIN RSA PRIVATE KEY-----", "C:\\Users\\synthetic\\x", "C:/x",
        "/home/synthetic/.ssh/id_rsa", "\\\\server\\share", "token=SYNTH", "password: x",
        "api_key=1", "A" * 256, "A" * 257, "\x1b[31m", "\x7f", "a\nb", "", "Bash(rm -rf /)",
        "text with spaces", "[REDACTED]", "-leading", "_leading", ".dot",
        "Read", "Edit", "Bash", "WebFetch", "mcp__github__get_issue",
        "claude-opus-4-1-20250805", "toolu_01ABCdef", "tokenizer-v2", "gen_ai.usage",
        "Task.v2:beta", "fleet@v2", "x+y", "session-42", "v1.2.3", "node:18", "A",
    )
    NON_STRING = (None, 1, 1.5, float("nan"), b"Read", ["Read"], {"a": 1}, object())

    def bridge_accepts(self, value):
        try:
            bridge._safe_text(value, "synthetic", limit=256)
            return True
        except bridge.BridgeError:
            return False

    def test_patterns_and_flags_match_the_bridge(self):
        for name in ("EMAIL_RE", "SECRET_VALUE_RE", "ABSOLUTE_PATH_RE", "SAFE_METADATA_RE"):
            with self.subTest(name=name):
                ours, theirs = getattr(convert, name), getattr(bridge, name)
                self.assertEqual(ours.pattern, theirs.pattern)
                self.assertEqual(ours.flags, theirs.flags)

    def test_safe_text_with_limit_256_matches_the_bridge_on_the_corpus(self):
        surrogate = json.loads('"\\ud800"')       # built at run time, kept in memory
        for value in self.CORPUS + (surrogate, "a" + surrogate):
            with self.subTest(value=repr(value)[:60]):
                self.assertEqual(convert.safe_text(value, 256), self.bridge_accepts(value))

    def test_non_string_inputs_are_rejected_like_the_bridge(self):
        for value in self.NON_STRING:
            with self.subTest(value=repr(value)[:40]):
                self.assertIs(convert.safe_text(value, 256), False)
                self.assertFalse(self.bridge_accepts(value))

    def test_default_limit_is_the_name_cap(self):
        self.assertEqual(convert.MAX_NAME_CHARS, 128)
        self.assertTrue(convert.safe_text("A" * 128))
        self.assertFalse(convert.safe_text("A" * 129))


if __name__ == "__main__":
    unittest.main()
