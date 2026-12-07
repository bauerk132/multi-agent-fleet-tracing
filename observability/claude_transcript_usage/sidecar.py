"""The claude-usage/1 sidecar: build, check and serialize (SPEC rev 2, 6).

Canonical bytes: UTF-8 (ASCII only), sorted keys, compact separators, rows sorted by
(ts_ns, row_key) with nulls last, tool_use_ids sorted, one trailing newline. The same
input gives the same bytes on every run.

M1 has no pricing: price_table and cost_basis are null and every cost_micro_usd is null.
This module never opens a file.
"""

from __future__ import annotations

import json

from . import _vocab


class SidecarError(Exception):
    """The document failed its own closed-key-set check. The message is a fixed code."""

    def __init__(self):
        Exception.__init__(self, "sidecar_invalid")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _row_ok(row):
    if not isinstance(row, dict) or set(row) != _vocab.ROW_KEYS:
        return False
    key = row["row_key"]
    if not isinstance(key, str) or _vocab.HEX16_RE.fullmatch(key) is None:
        return False
    agent = row["agent_id"]
    if agent is not None and not (isinstance(agent, str) and _vocab.AGENT_ID_RE.fullmatch(agent)):
        return False
    prompt = row["prompt_id"]
    if prompt is not None and not (isinstance(prompt, str) and _vocab.UUID_RE.fullmatch(prompt)):
        return False
    basis = row["prompt_id_basis"]
    if basis is not None and basis not in _vocab.PROMPT_BASES:
        return False
    if (prompt is None) != (basis is None):
        return False
    ts_ns = row["ts_ns"]
    if ts_ns is not None and (not _is_int(ts_ns) or ts_ns < 0):
        return False
    model = row["model"]
    if model is not None and not (isinstance(model, str) and _vocab.MODEL_RE.fullmatch(model)):
        return False
    ids = row["tool_use_ids"]
    if not isinstance(ids, list) or ids != sorted(set(ids)):
        return False
    if not all(_vocab.is_safe_tool_id(item) for item in ids):
        return False
    for name in _vocab.TOKEN_KEYS:
        value = row[name]
        if value is not None and not (_is_int(value) and 0 <= value <= _vocab.MAX_TOKEN):
            return False
    speed = row["speed"]
    if speed is not None and speed not in _vocab.SPEEDS:
        return False
    if not isinstance(row["model_bracket"], bool):
        return False
    return row["cost_micro_usd"] is None  # M1: no pricing


def check(doc):
    """True when doc has exactly the closed key set with valid types (SPEC 6)."""
    if not isinstance(doc, dict) or set(doc) != _vocab.HEADER_KEYS:
        return False
    if doc["schema"] != _vocab.SCHEMA:
        return False
    session = doc["session_id"]
    if not (isinstance(session, str) and _vocab.UUID_RE.fullmatch(session)):
        return False
    if doc["price_table"] is not None or doc["cost_basis"] is not None:
        return False
    counters = doc["counters"]
    if not isinstance(counters, dict) or set(counters) != set(_vocab.COUNTER_NAMES):
        return False
    if not all(_is_int(value) and value >= 0 for value in counters.values()):
        return False
    rows = doc["rows"]
    return isinstance(rows, list) and all(_row_ok(row) for row in rows)


def _sort_key(row):
    ts_ns = row["ts_ns"]
    return (ts_ns is None, 0 if ts_ns is None else ts_ns, row["row_key"])


def build(session_id, counters, rows):
    """Assemble the sidecar document with rows in canonical order."""
    return {
        "schema": _vocab.SCHEMA,
        "session_id": session_id,
        "price_table": None,
        "cost_basis": None,
        "counters": dict(counters),
        "rows": sorted(rows, key=_sort_key),
    }


def serialize(doc):
    """Canonical bytes of a checked document. Raises SidecarError when it fails check()."""
    if not check(doc):
        raise SidecarError()
    return (json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("utf-8")
