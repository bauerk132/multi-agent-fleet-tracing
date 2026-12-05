"""Convert Claude Code hook-log lines to flat fleet v1 spans (SPEC §3-§5).

Every line is read and grouped first; nothing is paired while streaming,
because the async hooks write lines out of order. The output order depends only
on content: spans are sorted by (traceId, spanId).

Never carried: input, error, response_chars, agent_transcript_path,
last_message_chars. input.subagent_type is read only for parent matching.

Stdlib only. Imports nothing from agentscope_importer.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone

from . import _vocab

MAX_SPANS = 10_000
MAX_NAME_CHARS = 128
# duration_ms above this is not a duration (about 115 days); it is ignored.
MAX_DURATION_MS = 1e10

UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\Z"
)

# Copied by value from agentscope_importer/bridge.py (SAFE_METADATA_RE,
# EMAIL_RE, SECRET_VALUE_RE, ABSOLUTE_PATH_RE and _safe_text), so this package
# does not import the bridge. Tests run every output through the bridge.
SAFE_METADATA_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@+-]{0,255}\Z")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
SECRET_VALUE_RE = re.compile(
    r"(?i)(?:"
    r"\b(?:api[_-]?key|secret|password|passwd|token)\s*[:=]"
    r"|\b(?:gh[pousr]_[A-Za-z0-9_]{12,}|github_pat_[A-Za-z0-9_]{12,}"
    r"|glpat-[A-Za-z0-9_-]{12,}|xox[baprs]-[A-Za-z0-9-]{12,}"
    r"|AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16})\b"
    r"|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{8,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----)"
)
ABSOLUTE_PATH_RE = re.compile(r"^(?:[A-Za-z]:[\\/]|[/\\]{1,2})")

# Tool failure message, copied from claude_code_plugin/mapping.py SAFE_MSG["tool"].
TOOL_ERROR_MESSAGE = "Tool failed; details withheld"

EVENTS = frozenset({
    "PreToolUse", "PostToolUse", "PostToolUseFailure",
    "SubagentStart", "SubagentStop",
})
TOOL_EVENTS = frozenset({"PreToolUse", "PostToolUse", "PostToolUseFailure"})

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)

# Line-level counters put every physical input line in exactly one bucket:
#   lines_read == lines_unreadable + events_ignored + duplicate_lines
#                 + conflicting_duplicates + lines_other_sessions + lines_used
# The rest describe a field or a span, not a line, and are outside that sum.
COUNTER_NAMES = (
    "conflicting_duplicates",
    "duplicate_lines",
    "durations_ignored",
    "events_ignored",
    "inputs_not_carried",
    "lines_other_sessions",
    "lines_read",
    "lines_unreadable",
    "lines_used",
    "null_prompt_lines",
    "parent_ambiguous",
    "parent_inferred",
    "parent_unmatched",
    "role_fallbacks",
    "tool_name_missing",
    "tool_name_unsafe",
    "tool_use_id_unsafe",
    "trailing_stops",
)


class ConvertError(Exception):
    """A conversion refusal with a fixed reason code."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def span_id_for(session_id, kind, native):
    """First 16 hex of sha256(session|kind|native). Patchable in tests."""
    text = "%s|%s|%s" % (session_id, kind, native)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def is_uuid(value):
    return isinstance(value, str) and UUID_RE.fullmatch(value) is not None


def safe_text(value, limit=MAX_NAME_CHARS):
    """True when value would pass the bridge's _safe_text (copied rules)."""
    return not (
        not isinstance(value, str)
        or not value
        or len(value) > limit
        or any(ord(c) < 32 or ord(c) == 127 for c in value)
        or any(0xD800 <= ord(c) <= 0xDFFF for c in value)
        or EMAIL_RE.search(value)
        or value.lower().startswith(("bearer ", "sk-"))
        or SECRET_VALUE_RE.search(value)
        or ABSOLUTE_PATH_RE.search(value)
        or not SAFE_METADATA_RE.fullmatch(value)
    )


# A JSON escape such as \ud800 decodes to a lone surrogate, which cannot be
# encoded to UTF-8 (span ids hash their inputs). The pattern is a raw string,
# so no surrogate character is written in this file.
_SURROGATE_RE = re.compile(r"[\ud800-\udfff]")


def _has_surrogate(*values):
    return any(isinstance(v, str) and _SURROGATE_RE.search(v) for v in values)


def _is_num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value \
        and value not in (float("inf"), float("-inf"))


def _duration_ok(value):
    """True when value is a finite number with 0 <= value <= MAX_DURATION_MS."""
    return _is_num(value) and 0 <= value <= MAX_DURATION_MS


def _ts_ns(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    try:
        return ((parsed - _EPOCH) // timedelta(microseconds=1)) * 1000
    except OverflowError:
        return None


def _parse_line(raw):
    """Return a normalized record, "ignored" for other events, or None."""
    try:
        obj = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if not isinstance(obj, dict):
        return None
    event = obj.get("event")
    sid = obj.get("session_id")
    ts_ns = _ts_ns(obj.get("ts"))
    if not is_uuid(sid) or ts_ns is None or ts_ns < 0:
        return None
    if not isinstance(event, str):
        return None
    if event not in EVENTS:
        return "ignored"
    inp = obj.get("input")
    sub_type = inp.get("subagent_type") if isinstance(inp, dict) else None
    # Only the fields this converter reads are checked; any other field may
    # hold anything and is never touched.
    if _has_surrogate(obj.get("prompt_id"), obj.get("agent_id"), obj.get("agent_type"),
                      obj.get("tool_use_id"), obj.get("tool_name"), sub_type):
        return None
    rec = {
        "event": event,
        "sid": sid.lower(),
        "ts_ns": ts_ns,
        "prompt_id": obj.get("prompt_id") if isinstance(obj.get("prompt_id"), str)
        and obj.get("prompt_id") else None,
        "agent_id": obj.get("agent_id") if isinstance(obj.get("agent_id"), str)
        and obj.get("agent_id") else None,
        "scope": obj.get("scope"),
        "agent_type": obj.get("agent_type") if isinstance(obj.get("agent_type"), str) else "",
        "has_input": "input" in obj,
        "key": (ts_ns, json.dumps(obj, sort_keys=True)),
    }
    if event in TOOL_EVENTS:
        tuid = obj.get("tool_use_id")
        if not isinstance(tuid, str) or not tuid:
            return None
        rec["tool_use_id"] = tuid
        rec["tool_name"] = obj.get("tool_name") if isinstance(obj.get("tool_name"), str) else None
        # A bad duration_ms is treated as missing: the line stays readable and
        # the value is never used (so it is never multiplied).
        dur = obj.get("duration_ms")
        rec["duration_bad"] = dur is not None and not _duration_ok(dur)
        rec["duration_ms"] = None if rec["duration_bad"] else dur
        rec["is_interrupt"] = obj.get("is_interrupt") is True
        sub = None
        inp = obj.get("input")
        if isinstance(inp, dict) and isinstance(inp.get("subagent_type"), str) \
                and inp["subagent_type"]:
            sub = inp["subagent_type"]
        rec["input_subagent_type"] = sub
    elif rec["agent_id"] is None:
        return None
    return rec


def _first_index(count, predicate):
    """First index in range(count) where predicate is true, or count.

    predicate must be monotone: false for a run of indexes, then true.
    """
    low, high = 0, count
    while low < high:
        mid = (low + high) // 2
        if predicate(mid):
            high = mid
        else:
            low = mid + 1
    return low


def _calls_in_window(call_ts, s_ts, window_s, jitter_s):
    """Slice [lo, hi) of the sorted call times a Start at s_ts can match.

    Same two float tests as SPEC §4, both inclusive: a call is out when
    ts > s_ts + jitter_s or s_ts - ts > window_s.
    """
    hi = _first_index(len(call_ts), lambda i: call_ts[i] > s_ts + jitter_s)
    lo = _first_index(hi, lambda i: not (s_ts - call_ts[i] > window_s))
    return lo, hi


def _starts_in_window(start_ts, c_ts, window_s, jitter_s):
    """Slice [lo, hi) of the sorted Start times that can match a call at c_ts."""
    lo = _first_index(len(start_ts), lambda i: not (c_ts > start_ts[i] + jitter_s))
    hi = _first_index(len(start_ts), lambda i: start_ts[i] - c_ts > window_s)
    return lo, hi


def match_subagent_parents(starts, agent_calls, window_s=10.0, jitter_s=1.0):
    """Infer which Agent tool call launched each SubagentStart (SPEC §4).

    starts: list of {agent_id, agent_type, ts}. agent_calls: list of
    {tool_use_id, subagent_type (str or None), ts, agent_id (optional: the
    agent that made the call, None for the main agent)}. ts is float seconds.
    agent_id values of starts and tool_use_id values of calls are unique.
    A call made by agent X is never a candidate for X's own Start.
    Returns {agent_id: (tool_use_id_or_None, label)}.

    Calls are grouped by the subagent type they ask for and sorted by time,
    so each Start finds its window by binary search. Only the number of
    candidates matters (none, one, several), so candidates are counted, not
    listed: the work stays near n log n even when every call matches every
    Start.
    """
    calls_by_type = {}
    for p in agent_calls:
        calls_by_type.setdefault(p.get("subagent_type") or "general-purpose", []).append(p)
    sorted_calls = {}
    own_ts = {}  # (type, agent making the call) -> sorted call times
    for wanted, group in calls_by_type.items():
        group.sort(key=lambda p: p["ts"])
        sorted_calls[wanted] = (group, [p["ts"] for p in group])
        for p in group:
            if p.get("agent_id") is not None:
                own_ts.setdefault((wanted, p["agent_id"]), []).append(p["ts"])
    starts_by_type = {}
    for s in starts:
        starts_by_type.setdefault(s["agent_type"], []).append(s)
    sorted_starts = {}
    for typ, group in starts_by_type.items():
        group.sort(key=lambda s: s["ts"])
        sorted_starts[typ] = [s["ts"] for s in group]
    start_by_agent = {s["agent_id"]: s for s in starts}

    cand_count = {}
    only_call = {}
    for s in starts:
        aid = s["agent_id"]
        group, call_ts = sorted_calls.get(s["agent_type"], ((), ()))
        lo, hi = _calls_in_window(call_ts, s["ts"], window_s, jitter_s)
        own = own_ts.get((s["agent_type"], aid), ())
        own_lo, own_hi = _calls_in_window(own, s["ts"], window_s, jitter_s)
        count = (hi - lo) - (own_hi - own_lo)
        cand_count[aid] = count
        if count == 1:
            # The range holds this agent's own calls plus the one candidate.
            for p in group[lo:hi]:
                if p.get("agent_id") is None or p["agent_id"] != aid:
                    only_call[aid] = p["tool_use_id"]
                    break

    calls_by_id = {p["tool_use_id"]: p for p in agent_calls}
    starts_for_call = {}

    def starts_matching(tuid):
        if tuid not in starts_for_call:
            p = calls_by_id[tuid]
            wanted = p.get("subagent_type") or "general-purpose"
            start_ts = sorted_starts.get(wanted, ())
            lo, hi = _starts_in_window(start_ts, p["ts"], window_s, jitter_s)
            count = hi - lo
            maker = start_by_agent.get(p.get("agent_id")) if p.get("agent_id") is not None                 else None
            if maker is not None and maker["agent_type"] == wanted:
                # The caller's own Start is not a candidate for this call.
                m_lo, m_hi = _starts_in_window([maker["ts"]], p["ts"], window_s, jitter_s)
                count -= m_hi - m_lo
            starts_for_call[tuid] = count
        return starts_for_call[tuid]

    result = {}
    # --- decision block start ---
    # A parent is inferred only when the match is one-to-one in both
    # directions: this Start has one candidate call, and that call has no
    # other candidate Start. Anything else is never guessed (R-01).
    for s in starts:
        aid = s["agent_id"]
        if cand_count[aid] == 1 and starts_matching(only_call[aid]) == 1:
            result[aid] = (only_call[aid], "parent-inferred")
        elif cand_count[aid]:
            result[aid] = (None, "parent-ambiguous")
        else:
            result[aid] = (None, "parent-unmatched")
    # --- decision block end ---
    return result


def withdraw_cyclic_parents(matches, call_caller):
    """Withdraw inferred parent edges that lead back to their own subagent.

    matches: {agent_id: (tool_use_id_or_None, label)} from match_subagent_parents.
    call_caller: {tool_use_id: agent_id of the agent that made the call, or None}.
    An inferred edge is walked up the caller chain (the call's caller, that
    caller's own inferred parent call, and so on, at any depth). If the walk
    reaches the subagent itself, or loops, the edge is withdrawn:
    (None, "parent-unmatched"). Every walk uses the edges as first inferred,
    so every subagent on a loop is withdrawn. Returns the new dict.
    """
    inferred = {aid: tuid for aid, (tuid, label) in matches.items()
                if label == "parent-inferred"}
    result = dict(matches)
    # Each agent has one next agent: the caller of its inferred call. An edge
    # is withdrawn when that chain never ends (it returns to the agent or
    # enters a loop). Every chain is walked once and the verdict is shared by
    # every agent on it, so a long chain costs one pass, not one pass per agent.
    looping = {}
    for aid in inferred:
        path = []
        on_path = set()
        node = aid
        while True:
            if node is None:
                verdict = False
            elif node in looping:
                verdict = looping[node]
            elif node in on_path:
                verdict = True
            else:
                on_path.add(node)
                path.append(node)
                node = call_caller.get(inferred.get(node))
                continue
            break
        for visited in path:
            looping[visited] = verdict
        if looping[aid]:
            result[aid] = (None, "parent-unmatched")
    return result


def _earliest(records):
    return min(records, key=lambda r: r["key"])


def _status_error():
    return {"code": 2, "message": TOOL_ERROR_MESSAGE}


def _rollup(statuses):
    if "error" in statuses:
        return "error"
    if "cancelled" in statuses:
        return "cancelled"
    if statuses and all(s == "ok" for s in statuses):
        return "ok"
    return "unknown"


def _group(records, counters, keyfn, kinds):
    """Group records, keep the earliest per key, count the rest as conflicts."""
    buckets = {}
    for rec in records:
        if rec["event"] in kinds:
            buckets.setdefault(keyfn(rec), []).append(rec)
    kept = {}
    for key, recs in buckets.items():
        kept[key] = _earliest(recs)
        counters["conflicting_duplicates"] += len(recs) - 1
    return kept


def convert_lines(lines, session=None):
    """Convert hook-log lines (bytes) to (spans, counters). Raises ConvertError."""
    counters = {name: 0 for name in COUNTER_NAMES}
    wanted = session.lower() if session is not None else None
    seen = set()
    by_session = {}
    for raw in lines:
        counters["lines_read"] += 1
        rec = _parse_line(raw)
        if rec is None:
            counters["lines_unreadable"] += 1
            continue
        if rec == "ignored":
            counters["events_ignored"] += 1
            continue
        if wanted is not None and rec["sid"] != wanted:
            counters["lines_other_sessions"] += 1
            continue
        if raw in seen:
            counters["duplicate_lines"] += 1
            continue
        seen.add(raw)
        if rec["prompt_id"] is None:
            counters["null_prompt_lines"] += 1
        if rec["has_input"]:
            counters["inputs_not_carried"] += 1
        if rec.get("duration_bad"):
            counters["durations_ignored"] += 1
        by_session.setdefault(rec["sid"], []).append(rec)

    spans = []
    for sid in sorted(by_session):
        spans.extend(_convert_session(sid, by_session[sid], counters))

    if len(spans) > MAX_SPANS:
        raise ConvertError("too_many_spans")
    owners = {}
    for span in spans:
        if span["spanId"] in owners:
            raise ConvertError("span_id_collision")
        owners[span["spanId"]] = True
    spans.sort(key=lambda s: (s["traceId"], s["spanId"]))
    return spans, counters


def _convert_session(sid, records, counters):
    trace_id = sid.replace("-", "")
    pre = _group(records, counters, lambda r: r["tool_use_id"], {"PreToolUse"})
    post = _group(records, counters, lambda r: r["tool_use_id"],
                  {"PostToolUse", "PostToolUseFailure"})
    start = _group(records, counters, lambda r: r["agent_id"], {"SubagentStart"})
    stop = _group(records, counters, lambda r: r["agent_id"], {"SubagentStop"})
    # Every kept record feeds one span; the rest were counted as conflicts.
    counters["lines_used"] += len(pre) + len(post) + len(start) + len(stop)

    # ---- tools -------------------------------------------------------
    tools = {}
    for tuid in set(pre) | set(post):
        p, q = pre.get(tuid), post.get(tuid)
        first = p or q
        sub_line = first if (first["scope"] == "subagent" and first["agent_id"]) else None
        name = (p and p["tool_name"]) or (q and q["tool_name"]) or None
        turn = (p and p["prompt_id"]) or (q and q["prompt_id"]) or None
        tools[tuid] = {
            "pre": p, "post": q, "agent_id": sub_line["agent_id"] if sub_line else None,
            "name": name, "turn": turn,
            "first_ts": min(r["ts_ns"] for r in (p, q) if r),
            "role_src": first,
        }

    # ---- agents ------------------------------------------------------
    tool_agent_ids = {t["agent_id"] for t in tools.values() if t["agent_id"]}
    # Each agent's earliest tool by (first_ts, tool_use_id), found in one pass.
    first_tool = {}
    for tuid, tl in tools.items():
        if tl["agent_id"]:
            key = (tl["first_ts"], tuid)
            if tl["agent_id"] not in first_tool or key < first_tool[tl["agent_id"]]:
                first_tool[tl["agent_id"]] = key
    agents = {}
    for aid in set(start) | set(stop) | tool_agent_ids:
        s, e = start.get(aid), stop.get(aid)
        own_first = first_tool.get(aid)
        agent = {"start": s, "stop": e, "labels": set(), "role": "subagent"}
        if s is not None:
            atype = s["agent_type"]
            role = "subagent:" + atype
            if atype and safe_text(atype) and safe_text(role) and len(role) <= MAX_NAME_CHARS:
                agent["role"] = role
            else:
                counters["role_fallbacks"] += 1
            agent["turn"] = s["prompt_id"]
            agent["start_ns"] = s["ts_ns"]
            agent["end_ns"] = e["ts_ns"] if e else None
            if e is None:
                agent["labels"].add("end-missing")
        else:
            agent["start_ns"] = None
            agent["labels"].add("start-missing")
            if e is not None:
                counters["trailing_stops"] += 1
            if own_first is not None:
                agent["turn"] = tools[own_first[1]]["turn"]
            else:
                agent["turn"] = e["prompt_id"]
            agent["end_ns"] = e["ts_ns"] if e else None
            if e is None:
                agent["labels"].add("end-missing")
        agent["status"] = "ok" if e is not None else "unknown"
        agent["parent_tool"] = None
        agents[aid] = agent

    # ---- parent edges for agents that have a Start -----------------------
    calls = [
        {"tool_use_id": tuid, "subagent_type": t["pre"]["input_subagent_type"],
         "ts": t["pre"]["ts_ns"] / 1e9, "agent_id": t["agent_id"]}
        for tuid, t in sorted(tools.items())
        if t["pre"] is not None and t["pre"]["tool_name"] == "Agent"
    ]
    start_list = [
        {"agent_id": aid, "agent_type": a["start"]["agent_type"],
         "ts": a["start"]["ts_ns"] / 1e9}
        for aid, a in sorted(agents.items()) if a["start"] is not None
    ]
    matches = match_subagent_parents(start_list, calls)
    matches = withdraw_cyclic_parents(
        matches, {call["tool_use_id"]: call["agent_id"] for call in calls})
    for aid, (tuid, label) in matches.items():
        agents[aid]["labels"].add(label)
        agents[aid]["parent_tool"] = tuid
        counters[label.replace("-", "_")] += 1

    # ---- turns -------------------------------------------------------
    turn_first = {}

    def touch(prompt, ts):
        if prompt not in turn_first or ts < turn_first[prompt]:
            turn_first[prompt] = ts

    for t in tools.values():
        touch(t["turn"], t["first_ts"])
    for a in agents.values():
        if a["start"] is not None:
            touch(a["turn"], a["start"]["ts_ns"])
        elif a["end_ns"] is not None:
            touch(a["turn"], a["end_ns"])
    ordinal = {}
    named = sorted((p for p in turn_first if p is not None), key=lambda p: (turn_first[p], p))
    for index, prompt in enumerate(named, 1):
        ordinal[prompt] = str(index)
    ordinal[None] = "0"

    def native_turn(prompt):
        return prompt if prompt is not None else ""

    def turn_id(prompt):
        return span_id_for(sid, "turn", native_turn(prompt))

    def agent_span_id(aid):
        return span_id_for(sid, "agent", aid)

    def tool_span_id(tuid):
        return span_id_for(sid, "tool", tuid)

    def attrs(role, prompt):
        return {
            "agent.name": _vocab.AGENT_NAME,
            "observation.source": _vocab.OBSERVATION_SOURCE,
            "agent.role": role,
            "session.id": sid,
            "turn.id": ordinal[prompt],
        }

    def finish(span, labels):
        if labels:
            span["attributes"]["observation.completeness"] = "+".join(sorted(labels))
        for key in ("startTimeUnixNano", "endTimeUnixNano"):
            if span.get(key) is None:
                span.pop(key, None)
        return span

    out = []
    members = {}  # prompt -> list of (start_ns, end_ns, status)

    # ---- tool spans ----------------------------------------------------
    for tuid, t in sorted(tools.items()):
        p, q = t["pre"], t["post"]
        labels = set()
        start_ns = end_ns = None
        if q is not None:
            end_ns = q["ts_ns"]
            if q["duration_ms"] is not None:
                start_ns = end_ns - int(round(q["duration_ms"] * 1_000_000))
            elif p is not None:
                start_ns = p["ts_ns"]
            else:
                labels.add("start-missing")
            if start_ns is not None:
                start_ns = max(0, min(start_ns, end_ns))
            if q["event"] == "PostToolUse":
                status, etype = "ok", None
            elif q["is_interrupt"]:
                status, etype = "cancelled", "Cancelled"
            else:
                status, etype = _status_error(), "ToolError"
        else:
            start_ns = p["ts_ns"]
            status, etype = "unknown", None
            labels.add("end-missing")
        agent = agents.get(t["agent_id"]) if t["agent_id"] else None
        role = agent["role"] if agent else "main"
        a = attrs(role, t["turn"])
        if t["name"] is None:
            counters["tool_name_missing"] += 1
        elif safe_text(t["name"]):
            a["gen_ai.tool.name"] = t["name"]
        else:
            counters["tool_name_unsafe"] += 1
        if safe_text(tuid, 256):
            a["gen_ai.tool.call.id"] = tuid
        else:
            counters["tool_use_id_unsafe"] += 1
        if etype:
            a["error.type"] = etype
        span = {
            "traceId": trace_id, "spanId": tool_span_id(tuid),
            "name": "tool.exec", "startTimeUnixNano": start_ns,
            "endTimeUnixNano": end_ns, "status": status, "attributes": a,
        }
        if agent is not None:
            span["parentSpanId"] = agent_span_id(t["agent_id"])
        else:
            span["parentSpanId"] = turn_id(t["turn"])
            members.setdefault(t["turn"], []).append(
                (start_ns, end_ns, "error" if etype == "ToolError" else status))
        out.append(finish(span, labels))

    # ---- subagent spans --------------------------------------------------
    for aid, ag in sorted(agents.items()):
        span = {
            "traceId": trace_id, "spanId": agent_span_id(aid), "name": "agent.run",
            "startTimeUnixNano": ag["start_ns"], "endTimeUnixNano": ag["end_ns"],
            "status": ag["status"], "attributes": attrs(ag["role"], ag["turn"]),
        }
        if ag["parent_tool"] is not None:
            span["parentSpanId"] = tool_span_id(ag["parent_tool"])
        else:
            span["parentSpanId"] = turn_id(ag["turn"])
            members.setdefault(ag["turn"], []).append(
                (ag["start_ns"], ag["end_ns"], ag["status"]))
        out.append(finish(span, ag["labels"]))

    # ---- turn spans ------------------------------------------------------
    for prompt in turn_first:
        mem = members.get(prompt, [])
        starts_ = [m[0] for m in mem if m[0] is not None]
        ends_ = [m[1] for m in mem if m[1] is not None]
        status = _rollup([m[2] for m in mem])
        a = attrs("main", prompt)
        a["observation.completeness"] = "derived"
        if status == "error":
            a["error.type"] = "ToolError"
        elif status == "cancelled":
            a["error.type"] = "Cancelled"
        span = {
            "traceId": trace_id, "spanId": turn_id(prompt), "name": "agent.run",
            "startTimeUnixNano": min(starts_) if starts_ else None,
            "endTimeUnixNano": max(ends_) if ends_ else None,
            "status": _status_error() if status == "error" else status,
            "attributes": a,
        }
        out.append(finish(span, {"derived"}))
    return out


def serialize(spans):
    """Canonical bytes of the span array (same as claude_code_plugin.mapping.serialize)."""
    return json.dumps(
        spans, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
    ).encode("ascii")
