"""Generator for the synthetic Claude Code transcript fixtures (claude_transcript_usage tests).

Every value is made up. Record shapes follow reviews/claude-usage/SPEC.md rev 2, sections 2
and 3.1. Every field outside the section 3.1 allow-list holds canary("<its json path>"), so a
leak shows up as CANARY text in sidecar, stdout, stderr or exception output.

Regenerate the committed copy (run from observability/):

    python -m tests.claude_transcript_fixtures --write

EXPECTED maps each fixture row key (message.id, or requestId for a row with no usable
message.id) to the hand-computed row after SPEC section 4 (dedupe) and section 5.1
(prompt_id). Each row has: input, output, cache_read, cache_write, cache_write_5m,
cache_write_1h (the section 6 names; None when absent or invalid), model, agent_id,
prompt_id, prompt_id_basis, speed, model_bracket. Keys that start with "_" are metadata:
"_dropped" lists ids that must not appear as rows, "_notes" has one line per scenario.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "claude_transcript_synthetic"
CANARY = "CANARY"

SESSION_ID = "5c2e8f10-7a3b-4d6e-9f01-2b3c4d5e6f70"
FOREIGN_SESSION_ID = "0e9d8c7b-6a5f-4e3d-8c2b-1a0f9e8d7c6b"

# promptId values (user records only).
P1 = "3f0c2a1e-1b2c-4d3e-8f40-a1b2c3d4e501"
P2 = "3f0c2a1e-1b2c-4d3e-8f40-a1b2c3d4e502"
P3 = "3f0c2a1e-1b2c-4d3e-8f40-a1b2c3d4e503"
P4 = "3f0c2a1e-1b2c-4d3e-8f40-a1b2c3d4e504"
P5 = "3f0c2a1e-1b2c-4d3e-8f40-a1b2c3d4e505"
P6 = "3f0c2a1e-1b2c-4d3e-8f40-a1b2c3d4e506"
P7 = "3f0c2a1e-1b2c-4d3e-8f40-a1b2c3d4e507"
P_FOREIGN = "9a8b7c6d-5e4f-4a3b-9c2d-0e1f2a3b4c5d"

TU_ORPHAN = "toolu_01ORPHANRESULT0001"
TU_MATCH = "toolu_01MATCHEDCALL00001"
TU_MISSING = "toolu_01NORESULT0000001"
TU_CONFLICT_1 = "toolu_01CONFLICTTWOA0001"
TU_CONFLICT_2 = "toolu_01CONFLICTTWOB0001"
TU_TWO_MODELS = "toolu_01TWOMODELS0000001"
TU_TWICE = "toolu_01TWICEWRITTEN00001"
TU_SUBAGENT = "toolu_01SUBAGENTCALL0001"
TU_WORKFLOW = "toolu_01WORKFLOWCALL0001"
TU_SPACED = "toolu_has space"

AGENT_FLAT = "a3c1f0e2b7d9405c"
AGENT_WORKFLOW = "b7e2d1a0c9f84361"
AGENT_MISMATCH = "a9e8d7c6b5a40321"  # agentId written in the flat file; differs from the file name
AGENT_NESTED = "c0ffee00deadbeef"  # file under a deeper directory; never read
AGENT_LONG = "f" * 65  # over-64 id for a file name; not committed (the path exceeds Windows MAX_PATH)
WORKFLOW_RUN = "wfrun_CANARY_0001"

MODEL_OPUS = "claude-opus-5-0"
MODEL_SONNET = "claude-sonnet-5-0"
MODEL_HAIKU = "claude-haiku-5-5"
MODEL_SYNTHETIC = "<synthetic>"

M_THREE = "msg_01THREELINE00001"
M_MATCH = "msg_01TOOLMATCHED0001"
M_MISSING = "msg_01TOOLNORESULT001"
M_CONFLICT = "msg_01TOOLCONFLICT001"
M_NOTOOL = "msg_01NOTOOLTURN00001"
M_THINK = "msg_01THINKINGONLY0001"
M_POSTCOMPACT = "msg_01POSTCOMPACT0001"
M_SIDECHAIN_MAIN = "msg_01SIDECHAINMAIN01"
M_FOREIGN = "msg_01FOREIGNSESSION01"
M_AFTER_FOREIGN = "msg_01AFTERFOREIGN0001"
M_SYNTH = "syn_err_0001"
M_SPEED_FAST = "msg_01SPEEDFASTBRACKET"
M_SPEED_STD = "msg_01SPEEDSTANDARD001"
M_SPEED_NONE = "msg_01SPEEDABSENT00001"
M_TWO_OPUS = "msg_01TWOMODELSOPUS001"
M_TWO_HAIKU = "msg_01TWOMODELSHAIKU01"
M_TOK_MISSING = "msg_01TOKMISSING00001"
M_TOK_NULL = "msg_01TOKNULL0000001"
M_TOK_NEG = "msg_01TOKNEGATIVE00001"
M_TOK_BOOL = "msg_01TOKBOOLEAN00001"
M_TOK_FLOAT = "msg_01TOKFLOAT000001"
M_TOK_STRING = "msg_01TOKSTRING00001"
M_TOK_OVER = "msg_01TOKOVERRANGE0001"
M_TOK_EDGE = "msg_01TOKEDGECAP00001"
M_TOK_PARTIAL = "msg_01TOKPARTIAL00001"
M_CROSS_FILE = "msg_01CROSSFILEGROUP01"
M_TWICE = "msg_01TWICEWRITTEN00001"
M_MODEL_INT = "msg_01MODELWRONGTYPE01"
M_MODEL_UPPER = "msg_01MODELUPPERCASE01"
M_TS_INT = "msg_01TIMESTAMPWRONGTYP"
M_SIDECHAIN_STR = "msg_01SIDECHAINSTRING1"
M_SPACED_TOOL = "msg_01SPACEDTOOLID0001"
M_ESCAPED = "msg_esc_\ud800"  # escaped lone surrogate; fails the id regex
M_OVERLONG = "msg_" + CANARY + "0" * 120  # 130 characters; fails the 128 limit
M_MALFORMED = "msg_malformed_01"
M_LONE_PLACEHOLDER = "msg_lone_SURROGATE_PLACEHOLDER"  # replaced by raw bytes at build time
M_SUB_TEXT = "msg_01SUBAGENTTEXT0001"
M_SUB_TOOL = "msg_01SUBAGENTTOOL0001"
M_SUB_MISMATCH = "msg_01SUBAGENTMISMATCH"
M_SUB_NOT_SIDECHAIN = "msg_01SUBNOTSIDECHAIN"
M_WF_TEXT = "msg_01WORKFLOWTEXT0001"
M_WF_TOOL = "msg_01WORKFLOWTOOL0001"
M_IGNORED_NAME = "msg_01IGNOREDFILENAME"
M_LONG_AGENT_FILE = "msg_01LONGAGENTFILE01"
M_DEEP_NESTED = "msg_01DEEPNESTEDDIR001"

REQ_ESCAPED = "req_01ESCAPEDSURROGAT"
REQ_OVERLONG = "req_01OVERLONGMSGID01"
REQ_SYNTH = "req_syn_err_0001"

_ABSENT = object()  # the key is omitted from the record
_DEFAULT = object()  # derive the requestId from the message id
_EPOCH = datetime(2026, 12, 5, 9, 0, 0, tzinfo=timezone.utc)


def canary(path: str) -> str:
    return CANARY + "/" + path


def _iso(count: int) -> str:
    moment = _EPOCH + timedelta(seconds=count)
    return moment.strftime("%Y-%m-%dT%H:%M:%S") + ".000Z"


def _dump(record: dict) -> bytes:
    return (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def _deep(path: str) -> dict:
    """A non-allow-listed object: keys and leaves carry canary, three levels down."""
    return {
        canary(f"{path}/key"): {
            canary(f"{path}/key/level2"): {canary(f"{path}/key/level2/level3"): canary(f"{path}/value")}
        }
    }


def _noise(path: str) -> dict:
    """Non-allow-listed top-level fields, plus one unknown key whose name is a canary."""
    return {
        canary(f"{path}/unknown_key"): canary(f"{path}/unknown_key/value"),
        "cwd": canary(f"{path}/cwd"),
        "gitBranch": canary(f"{path}/gitBranch"),
        "parentUuid": canary(f"{path}/parentUuid"),
        "toolUseResult": _deep(f"{path}/toolUseResult"),
        "userType": canary(f"{path}/userType"),
        "uuid": canary(f"{path}/uuid"),
        "version": canary(f"{path}/version"),
    }


def _usage(path, *, input_tokens=0, output_tokens=0, cache_read=0, cache_write=0,
           cache_write_5m=0, cache_write_1h=0, speed=_ABSENT):
    values = {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_read_input_tokens": cache_read,
        "cache_creation_input_tokens": cache_write,
    }
    usage = {key: value for key, value in values.items() if value is not _ABSENT}
    creation = {
        "ephemeral_5m_input_tokens": cache_write_5m,
        "ephemeral_1h_input_tokens": cache_write_1h,
    }
    usage["cache_creation"] = {key: value for key, value in creation.items() if value is not _ABSENT}
    if speed is not _ABSENT:
        usage["speed"] = speed
    usage["service_tier"] = canary(f"{path}/usage/service_tier")
    usage["inference_geo"] = canary(f"{path}/usage/inference_geo")
    usage["iterations"] = [_deep(f"{path}/usage/iterations/0")]
    usage["server_tool_use"] = {"web_search_requests": canary(f"{path}/usage/server_tool_use")}
    usage["output_tokens_details"] = _deep(f"{path}/usage/output_tokens_details")
    return usage


def _make_block(path: str, spec) -> dict:
    if spec == "text":
        return {
            "type": "text",
            "text": canary(f"{path}/message/content/0/text"),
            canary(f"{path}/message/content/0/unknown_key"): canary(f"{path}/message/content/0/unknown_key/value"),
        }
    if spec == "thinking":
        return {
            "type": "thinking",
            "thinking": canary(f"{path}/message/content/0/thinking"),
            "signature": canary(f"{path}/message/content/0/signature"),
        }
    kind, tool_id = spec
    assert kind == "tool_use"
    return {
        "type": "tool_use",
        "id": tool_id,
        "name": canary(f"{path}/message/content/0/name"),
        "input": {"command": canary(f"{path}/message/content/0/input/command"),
                  "nested": _deep(f"{path}/message/content/0/input/nested")},
        "caller": canary(f"{path}/message/content/0/caller"),
    }


def _tool_result(path: str, tool_id: str) -> dict:
    return {
        "type": "tool_result",
        "tool_use_id": tool_id,
        "content": canary(f"{path}/message/content/0/content"),
        "is_error": canary(f"{path}/message/content/0/is_error"),
        canary(f"{path}/message/content/0/unknown_key"): canary(f"{path}/message/content/0/unknown_key/value"),
    }


def _make_content(path: str, spec):
    if spec == "string":
        return canary(f"{path}/message/content")  # string-typed content: dropped by the reader
    kind, tool_id = spec
    assert kind == "result"
    return [_tool_result(path, tool_id)]


def _assistant_record(path, *, block, usage, ts, msg_id, request_id, model, sidechain,
                      agent_id, api_index, requested_model, session, extra):
    message = {
        "role": canary(f"{path}/message/role"),
        "type": canary(f"{path}/message/type"),
        "stop_reason": canary(f"{path}/message/stop_reason"),
        "content": [block],
        "usage": usage,
    }
    if msg_id is not _ABSENT:
        message["id"] = msg_id
    if model is not _ABSENT:
        message["model"] = model
    record = {
        "type": "assistant",
        "sessionId": session,
        "isSidechain": sidechain,
        "timestamp": ts,
        "apiBlockIndex": canary(f"{path}/apiBlockIndex/{api_index}"),
        "message": message,
    }
    if request_id is not _ABSENT:
        record["requestId"] = request_id
    if agent_id is not _ABSENT:
        record["agentId"] = agent_id
    if requested_model is not _ABSENT:
        record["requestedModel"] = requested_model
    record.update(_noise(path))
    if extra:
        record.update(extra)
    return record


def _user_record(path, *, content, prompt, sidechain, agent_id, session, extra):
    record = {
        "type": "user",
        "sessionId": session,
        "isSidechain": sidechain,
        "timestamp": canary(f"{path}/timestamp"),
        "message": {"role": canary(f"{path}/message/role"), "content": content},
    }
    if prompt is not _ABSENT:
        record["promptId"] = prompt
    if agent_id is not _ABSENT:
        record["agentId"] = agent_id
    record.update(_noise(path))
    if extra:
        record.update(extra)
    return record


def _skipped_record(path, record_type, fields) -> dict:
    """A record of a type the reader skips after reading `type`. Every field but type and
    sessionId (allow-listed for all records, section 3.1) is a canary."""
    record = {"type": record_type, "sessionId": SESSION_ID, "isSidechain": False}
    for field in fields:
        record[field] = canary(f"{path}/{field}")
    record["nested"] = _deep(f"{path}/nested")
    record.update(_noise(path))
    return record


def _derived_request(msg_id):
    if isinstance(msg_id, str) and msg_id.startswith("msg_"):
        return "req_" + msg_id[4:]
    return _ABSENT


class _Transcript:
    """One transcript file as byte lines. Timestamps count up within the file."""

    def __init__(self, prefix: str) -> None:
        self._prefix = prefix
        self._lines: list[bytes] = []
        self._count = 0

    def _path(self, label: str, kind: str) -> str:
        return f"{self._prefix}/r{label}/{kind}"

    def _ts(self) -> str:
        self._count += 1
        return _iso(self._count)

    def assistant(self, label, block, *, u=None, msg_id=_ABSENT, request_id=_DEFAULT,
                  model=_ABSENT, sidechain=False, agent_id=_ABSENT, api_index=0,
                  requested_model=_ABSENT, session=SESSION_ID, ts=None, extra=None):
        path = self._path(label, "assistant")
        if request_id is _DEFAULT:
            request_id = _derived_request(msg_id)
        record = _assistant_record(
            path, block=_make_block(path, block), usage=_usage(path, **(u or {})),
            ts=self._ts() if ts is None else ts, msg_id=msg_id, request_id=request_id,
            model=model, sidechain=sidechain, agent_id=agent_id, api_index=api_index,
            requested_model=requested_model, session=session, extra=extra)
        self._lines.append(_dump(record))

    def surrogate_assistant(self, label) -> None:
        """A line whose message.id holds a lone surrogate as raw UTF-8-invalid bytes (no requestId)."""
        path = self._path(label, "assistant")
        record = _assistant_record(
            path, block=_make_block(path, "text"), usage=_usage(path, input_tokens=3, output_tokens=3),
            ts=self._ts(), msg_id=M_LONE_PLACEHOLDER, request_id=_ABSENT, model=MODEL_HAIKU,
            sidechain=False, agent_id=_ABSENT, api_index=0, requested_model=_ABSENT,
            session=SESSION_ID, extra=None)
        data = _dump(record).replace(b"SURROGATE_PLACEHOLDER", b"\xed\xa0\x80")
        self._lines.append(data)

    def user(self, label, content, *, prompt=_ABSENT, sidechain=False, agent_id=_ABSENT,
             session=SESSION_ID, extra=None) -> None:
        path = self._path(label, "user")
        self._lines.append(_dump(_user_record(
            path, content=_make_content(path, content), prompt=prompt, sidechain=sidechain,
            agent_id=agent_id, session=session, extra=extra)))

    def skipped(self, label, record_type, fields) -> None:
        self._lines.append(_dump(_skipped_record(self._path(label, record_type), record_type, fields)))

    def raw(self, data: bytes) -> None:
        self._lines.append(data)

    def data(self) -> bytes:
        return b"".join(self._lines)


def _main_transcript() -> bytes:
    t = _Transcript("main")
    three = dict(input_tokens=1000, output_tokens=10, cache_read=5000, cache_write=200,
                 cache_write_5m=150, cache_write_1h=50, speed="standard")

    # Prompt P1 (string content), a three-line response with a P3 orphan result between lines 1 and 2.
    t.user("01", "string", prompt=P1)
    t.assistant("02", "text", u=three, msg_id=M_THREE, model=MODEL_OPUS, api_index=0)
    t.user("03", ("result", TU_ORPHAN), prompt=P3)
    t.assistant("04", "text", u=dict(three, output_tokens=25), msg_id=M_THREE, model=MODEL_OPUS, api_index=1)
    t.assistant("05", "text", u=dict(three, output_tokens=40), msg_id=M_THREE, model=MODEL_OPUS, api_index=2)

    # Tool call with a matching result (anchor P2, nearest preceding user is P3), missing result,
    # and a tool-id conflict (two promptId values).
    t.assistant("06", ("tool_use", TU_MATCH), u=dict(input_tokens=800, output_tokens=60, cache_read=2000),
                msg_id=M_MATCH, model=MODEL_OPUS)
    t.user("07", ("result", TU_MATCH), prompt=P2)
    t.assistant("08", ("tool_use", TU_MISSING), u=dict(input_tokens=500, output_tokens=30),
                msg_id=M_MISSING, model=MODEL_SONNET)
    t.assistant("09", ("tool_use", TU_CONFLICT_1), u=dict(input_tokens=400, output_tokens=12),
                msg_id=M_CONFLICT, model=MODEL_SONNET)
    t.assistant("10", ("tool_use", TU_CONFLICT_2), u=dict(input_tokens=400, output_tokens=12),
                msg_id=M_CONFLICT, model=MODEL_SONNET)
    t.user("11", ("result", TU_CONFLICT_1), prompt=P4)
    t.user("12", ("result", TU_CONFLICT_2), prompt=P5)

    # Meta user record (counts as a user record), a no-tool turn and a thinking-only reply.
    t.user("13", "string", prompt=P6, extra={"isMeta": canary("main/r13/user/isMeta")})
    t.assistant("14", "text", u=dict(input_tokens=120, output_tokens=44, cache_read=1000),
                msg_id=M_NOTOOL, model=MODEL_HAIKU)
    t.assistant("15", "thinking", u=dict(input_tokens=90, output_tokens=31), msg_id=M_THINK, model=MODEL_HAIKU)

    # Compaction: boundary between records 15 and 17; the compact summary carries P7.
    t.skipped("16", "system", ("subtype", "content", "compactMetadata"))
    t.user("17", "string", prompt=P7, extra={"isCompactSummary": canary("main/r17/user/isCompactSummary")})
    t.assistant("18", "text", u=dict(input_tokens=70, output_tokens=12), msg_id=M_POSTCOMPACT, model=MODEL_OPUS)

    # Sidechain record inside the main file (skipped); foreign-session user and assistant copies.
    t.assistant("19", "text", u=dict(input_tokens=5, output_tokens=5), msg_id=M_SIDECHAIN_MAIN,
                model=MODEL_HAIKU, sidechain=True)
    t.user("20", "string", prompt=P_FOREIGN, session=FOREIGN_SESSION_ID)
    t.assistant("21", "text", u=dict(input_tokens=1, output_tokens=1), msg_id=M_FOREIGN,
                model=MODEL_HAIKU, session=FOREIGN_SESSION_ID)
    t.assistant("22", "text", u=dict(input_tokens=60, output_tokens=7), msg_id=M_AFTER_FOREIGN, model=MODEL_HAIKU)

    # Record types the reader skips after `type`, each with canary content.
    t.skipped("23", "cost-state", ("costUSD", "modelUsage", "totalOutputTokens"))
    t.skipped("24", "api-request", ("requestId", "querySource", "usage", "service_tier"))
    t.skipped("25", "api-request-blob", ("requestId", "blob"))
    t.skipped("26", "attachment", ("attachment", "timestamp"))
    t.skipped("27", "file-history-snapshot", ("messageId", "snapshot"))
    t.skipped("28", "file-history-delta", ("messageId", "delta"))
    t.skipped("29", "queue-operation", ("operation", "content", "timestamp"))
    t.skipped("30", "last-prompt", ("lastPrompt", "promptId"))
    t.skipped("31", "ai-title", ("aiTitle",))
    t.skipped("32", "derived-from", ("source", "messageId"))
    t.skipped("33", "novel-record-kind", ("payload",))
    t.skipped("34", "system", ("subtype", "content"))

    # Synthetic error record (dropped before the id check) and a record with neither id.
    t.assistant("35", "text", msg_id=M_SYNTH, request_id=REQ_SYNTH, model=MODEL_SYNTHETIC,
                extra={"isApiErrorMessage": canary("main/r35/assistant/isApiErrorMessage")})
    t.assistant("36", "text", u=dict(input_tokens=1, output_tokens=7777), msg_id=_ABSENT,
                request_id=_ABSENT, model=MODEL_HAIKU)

    # Speed and bracket requestedModel: fast (other, bracket), standard, absent.
    t.assistant("37", "text", u=dict(input_tokens=300, output_tokens=80, speed="fast"),
                msg_id=M_SPEED_FAST, model=MODEL_OPUS,
                requested_model="claude-opus-5-0[" + canary("main/r37/assistant/requestedModel") + "]")
    t.assistant("38", "text", u=dict(input_tokens=200, output_tokens=30, speed="standard"),
                msg_id=M_SPEED_STD, model=MODEL_SONNET, requested_model="claude-sonnet-5-0")
    t.assistant("39", "text", u=dict(input_tokens=100, output_tokens=9), msg_id=M_SPEED_NONE, model=MODEL_HAIKU)

    # Two models in one turn, both on prompt P7 (the opus row anchors on the result at 42).
    t.assistant("40", ("tool_use", TU_TWO_MODELS), u=dict(input_tokens=150, output_tokens=50),
                msg_id=M_TWO_OPUS, model=MODEL_OPUS)
    t.assistant("41", "text", u=dict(input_tokens=60, output_tokens=20), msg_id=M_TWO_HAIKU, model=MODEL_HAIKU)
    t.user("42", ("result", TU_TWO_MODELS), prompt=P7)

    # One invalid token field per row: missing, null, negative, boolean, float, string, over-range.
    t.assistant("43", "text", u=dict(input_tokens=_ABSENT, output_tokens=15), msg_id=M_TOK_MISSING, model=MODEL_HAIKU)
    t.assistant("44", "text", u=dict(input_tokens=10, output_tokens=None), msg_id=M_TOK_NULL, model=MODEL_HAIKU)
    t.assistant("45", "text", u=dict(input_tokens=10, output_tokens=10, cache_read=-1),
                msg_id=M_TOK_NEG, model=MODEL_HAIKU)
    t.assistant("46", "text", u=dict(input_tokens=10, output_tokens=10, cache_write=True),
                msg_id=M_TOK_BOOL, model=MODEL_HAIKU)
    t.assistant("47", "text", u=dict(input_tokens=12.5, output_tokens=10), msg_id=M_TOK_FLOAT, model=MODEL_HAIKU)
    t.assistant("48", "text", u=dict(input_tokens=10, output_tokens="42"), msg_id=M_TOK_STRING, model=MODEL_HAIKU)
    t.assistant("49", "text", u=dict(input_tokens=1000000000001, output_tokens=10),
                msg_id=M_TOK_OVER, model=MODEL_HAIKU)
    t.assistant("50", "text", u=dict(input_tokens=1000000000000, output_tokens=0),
                msg_id=M_TOK_EDGE, model=MODEL_HAIKU)
    t.assistant("51", "text", u=dict(input_tokens=-5, output_tokens=10), msg_id=M_TOK_PARTIAL,
                model=MODEL_HAIKU, api_index=0)
    t.assistant("52", "text", u=dict(input_tokens=333, output_tokens=10), msg_id=M_TOK_PARTIAL,
                model=MODEL_HAIKU, api_index=1)

    # Cross-file group: this copy is in the main file with no agentId (the flat file copy has one).
    t.assistant("53", "text", u=dict(input_tokens=100, output_tokens=5), msg_id=M_CROSS_FILE, model=MODEL_OPUS)

    # Malformed line, empty line, lone surrogate as raw bytes, escaped lone surrogate, over-long id,
    # tool_use id with a space.
    t.raw(b'{"type":"assistant","sessionId":"' + SESSION_ID.encode("ascii")
          + b'","message":{"id":"' + M_MALFORMED.encode("ascii") + b'","usage":{"input_tokens":5\n')
    t.raw(b"\n")
    t.surrogate_assistant("54")
    t.assistant("55", "text", u=dict(input_tokens=40, output_tokens=4), msg_id=M_ESCAPED,
                request_id=REQ_ESCAPED, model=MODEL_HAIKU)
    t.assistant("56", "text", u=dict(input_tokens=5, output_tokens=5), msg_id=M_OVERLONG,
                request_id=REQ_OVERLONG, model=MODEL_HAIKU)
    t.assistant("57", ("tool_use", TU_SPACED), u=dict(input_tokens=6, output_tokens=6),
                msg_id=M_SPACED_TOOL, model=MODEL_HAIKU)

    # One response written twice; the second copy is all zero (block index 0,1,0,1).
    twice = dict(input_tokens=900, output_tokens=300, cache_read=4000)
    t.assistant("58a", "thinking", u=twice, msg_id=M_TWICE, model=MODEL_OPUS, api_index=0)
    t.assistant("58b", ("tool_use", TU_TWICE), u=twice, msg_id=M_TWICE, model=MODEL_OPUS, api_index=1)
    t.assistant("58c", "thinking", msg_id=M_TWICE, model=MODEL_OPUS, api_index=0)
    t.assistant("58d", ("tool_use", TU_TWICE), msg_id=M_TWICE, model=MODEL_OPUS, api_index=1)
    t.user("59", ("result", TU_TWICE), prompt=P7)

    # Wrong-type allow-listed fields: model int, model with upper case, timestamp int,
    # isSidechain as a string.
    t.assistant("60", "text", u=dict(input_tokens=11, output_tokens=11), msg_id=M_MODEL_INT, model=12345)
    t.assistant("61", "text", u=dict(input_tokens=12, output_tokens=12), msg_id=M_MODEL_UPPER,
                model="Claude-Haiku-Fixture")
    t.assistant("62", "text", u=dict(input_tokens=13, output_tokens=3), msg_id=M_TS_INT,
                model=MODEL_HAIKU, ts=1765000000)
    t.assistant("63", "text", u=dict(input_tokens=4, output_tokens=4), msg_id=M_SIDECHAIN_STR,
                model=MODEL_HAIKU, sidechain="true")
    t.user("64", "string", prompt=12345)  # wrong-type promptId at the end; no rows follow it
    return t.data()


def _flat_transcript() -> bytes:
    t = _Transcript("flat")
    t.user("01", "string", prompt=P7, sidechain=True, agent_id=AGENT_FLAT)
    t.assistant("02", "text", u=dict(input_tokens=150, output_tokens=21, cache_read=300), msg_id=M_SUB_TEXT,
                model=MODEL_HAIKU, sidechain=True, agent_id=AGENT_FLAT)
    t.assistant("03", ("tool_use", TU_SUBAGENT), u=dict(input_tokens=160, output_tokens=14), msg_id=M_SUB_TOOL,
                model=MODEL_HAIKU, sidechain=True, agent_id=AGENT_FLAT)
    t.user("04", ("result", TU_SUBAGENT), prompt=P7, sidechain=True, agent_id=AGENT_FLAT)
    # agentId differs from the file name: dropped. isSidechain is false: dropped.
    t.assistant("05", "text", u=dict(input_tokens=7, output_tokens=999), msg_id=M_SUB_MISMATCH,
                model=MODEL_HAIKU, sidechain=True, agent_id=AGENT_MISMATCH)
    t.assistant("06", "text", u=dict(input_tokens=7, output_tokens=888), msg_id=M_SUB_NOT_SIDECHAIN,
                model=MODEL_HAIKU, sidechain=False, agent_id=AGENT_FLAT)
    # Second copy of the cross-file group (output 6 against 5 in the main file).
    t.assistant("07", "text", u=dict(input_tokens=100, output_tokens=6), msg_id=M_CROSS_FILE,
                model=MODEL_OPUS, sidechain=True, agent_id=AGENT_FLAT)
    return t.data()


def _workflow_transcript() -> bytes:
    t = _Transcript("workflow")
    t.user("01", "string", prompt=P7, sidechain=True, agent_id=AGENT_WORKFLOW)
    t.assistant("02", "text", u=dict(input_tokens=90, output_tokens=16), msg_id=M_WF_TEXT,
                model=MODEL_HAIKU, sidechain=True, agent_id=AGENT_WORKFLOW)
    t.assistant("03", ("tool_use", TU_WORKFLOW), u=dict(input_tokens=95, output_tokens=8), msg_id=M_WF_TOOL,
                model=MODEL_HAIKU, sidechain=True, agent_id=AGENT_WORKFLOW)
    t.user("04", ("result", TU_WORKFLOW), prompt=P7, sidechain=True, agent_id=AGENT_WORKFLOW)
    return t.data()


def _ignored_transcript(prefix: str, msg_id: str, agent_id: str) -> bytes:
    t = _Transcript(prefix)
    t.assistant("01", "text", u=dict(input_tokens=1, output_tokens=2), msg_id=msg_id, model=MODEL_HAIKU,
                sidechain=True, agent_id=agent_id)
    return t.data()


def _workflow_state_json() -> bytes:
    state = {"state": canary("workflow-state/state"), "nested": _deep("workflow-state/nested")}
    return (json.dumps(state, indent=2, sort_keys=True) + "\n").encode("ascii")


def build_tree(dest) -> dict:
    """Write the whole fixture tree under dest. Deterministic: same bytes on every call."""
    root = Path(dest)
    subagents = root / SESSION_ID / "subagents"
    workflow_dir = subagents / "workflows" / WORKFLOW_RUN
    files = {
        root / f"{SESSION_ID}.jsonl": _main_transcript(),
        subagents / f"agent-{AGENT_FLAT}.jsonl": _flat_transcript(),
        workflow_dir / f"agent-{AGENT_WORKFLOW}.jsonl": _workflow_transcript(),
        subagents / "CANARY_transcript-copy.jsonl": _ignored_transcript("ignored-name", M_IGNORED_NAME, AGENT_FLAT),
        workflow_dir / "workflow-state.json": _workflow_state_json(),
        workflow_dir / "CANARY_nested" / f"agent-{AGENT_NESTED}.jsonl": _ignored_transcript(
            "nested", M_DEEP_NESTED, AGENT_NESTED),
    }
    for path, data in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return {"main": root / f"{SESSION_ID}.jsonl", "subagents_dir": subagents, "files": list(files)}


def write_oversize_line(dest, size: int) -> Path:
    """One line, one record whose content string is `size` bytes. Built at test time, never committed."""
    root = Path(dest)
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{SESSION_ID}.jsonl"
    filler = (CANARY + "/oversize/") * (size // 16 + 2)
    path.write_bytes(_dump(_user_record(
        "oversize/r01/user", content=filler[:size], prompt=P1, sidechain=False,
        agent_id=_ABSENT, session=SESSION_ID, extra=None)))
    return path


def _row(tokens, model, agent_id, prompt_id, basis, speed=None, model_bracket=False):
    keys = ("input", "output", "cache_read", "cache_write", "cache_write_5m", "cache_write_1h")
    row = dict(zip(keys, tokens))
    row.update(model=model, agent_id=agent_id, prompt_id=prompt_id, prompt_id_basis=basis,
               speed=speed, model_bracket=model_bracket)
    return row


POS = "position"
TOOL = "tool_result"

EXPECTED = {
    M_THREE: _row((1000, 40, 5000, 200, 150, 50), MODEL_OPUS, None, P1, POS, "standard"),
    M_MATCH: _row((800, 60, 2000, 0, 0, 0), MODEL_OPUS, None, P2, TOOL),
    M_MISSING: _row((500, 30, 0, 0, 0, 0), MODEL_SONNET, None, P2, POS),
    M_CONFLICT: _row((400, 12, 0, 0, 0, 0), MODEL_SONNET, None, None, None),
    M_NOTOOL: _row((120, 44, 1000, 0, 0, 0), MODEL_HAIKU, None, P6, POS),
    M_THINK: _row((90, 31, 0, 0, 0, 0), MODEL_HAIKU, None, P6, POS),
    M_POSTCOMPACT: _row((70, 12, 0, 0, 0, 0), MODEL_OPUS, None, P7, POS),
    M_AFTER_FOREIGN: _row((60, 7, 0, 0, 0, 0), MODEL_HAIKU, None, P7, POS),
    M_SPEED_FAST: _row((300, 80, 0, 0, 0, 0), MODEL_OPUS, None, P7, POS, "other", True),
    M_SPEED_STD: _row((200, 30, 0, 0, 0, 0), MODEL_SONNET, None, P7, POS, "standard", False),
    M_SPEED_NONE: _row((100, 9, 0, 0, 0, 0), MODEL_HAIKU, None, P7, POS, None, False),
    M_TWO_OPUS: _row((150, 50, 0, 0, 0, 0), MODEL_OPUS, None, P7, TOOL),
    M_TWO_HAIKU: _row((60, 20, 0, 0, 0, 0), MODEL_HAIKU, None, P7, POS),
    M_TOK_MISSING: _row((None, 15, 0, 0, 0, 0), MODEL_HAIKU, None, P7, POS),
    M_TOK_NULL: _row((10, None, 0, 0, 0, 0), MODEL_HAIKU, None, P7, POS),
    M_TOK_NEG: _row((10, 10, None, 0, 0, 0), MODEL_HAIKU, None, P7, POS),
    M_TOK_BOOL: _row((10, 10, 0, None, 0, 0), MODEL_HAIKU, None, P7, POS),
    M_TOK_FLOAT: _row((None, 10, 0, 0, 0, 0), MODEL_HAIKU, None, P7, POS),
    M_TOK_STRING: _row((10, None, 0, 0, 0, 0), MODEL_HAIKU, None, P7, POS),
    M_TOK_OVER: _row((None, 10, 0, 0, 0, 0), MODEL_HAIKU, None, P7, POS),
    M_TOK_EDGE: _row((1000000000000, 0, 0, 0, 0, 0), MODEL_HAIKU, None, P7, POS),
    M_TOK_PARTIAL: _row((333, 10, 0, 0, 0, 0), MODEL_HAIKU, None, P7, POS),
    M_CROSS_FILE: _row((100, 6, 0, 0, 0, 0), MODEL_OPUS, None, None, None),
    REQ_ESCAPED: _row((40, 4, 0, 0, 0, 0), MODEL_HAIKU, None, P7, POS),
    REQ_OVERLONG: _row((5, 5, 0, 0, 0, 0), MODEL_HAIKU, None, P7, POS),
    M_SPACED_TOOL: _row((6, 6, 0, 0, 0, 0), MODEL_HAIKU, None, P7, POS),
    M_TWICE: _row((900, 300, 4000, 0, 0, 0), MODEL_OPUS, None, P7, TOOL),
    M_MODEL_INT: _row((11, 11, 0, 0, 0, 0), None, None, P7, POS),
    M_MODEL_UPPER: _row((12, 12, 0, 0, 0, 0), None, None, P7, POS),
    M_TS_INT: _row((13, 3, 0, 0, 0, 0), MODEL_HAIKU, None, P7, POS),
    M_SIDECHAIN_STR: _row((4, 4, 0, 0, 0, 0), MODEL_HAIKU, None, P7, POS),
    M_SUB_TEXT: _row((150, 21, 300, 0, 0, 0), MODEL_HAIKU, AGENT_FLAT, P7, POS),
    M_SUB_TOOL: _row((160, 14, 0, 0, 0, 0), MODEL_HAIKU, AGENT_FLAT, P7, TOOL),
    M_WF_TEXT: _row((90, 16, 0, 0, 0, 0), MODEL_HAIKU, AGENT_WORKFLOW, P7, POS),
    M_WF_TOOL: _row((95, 8, 0, 0, 0, 0), MODEL_HAIKU, AGENT_WORKFLOW, P7, TOOL),
    "_dropped": [
        M_SIDECHAIN_MAIN,
        M_FOREIGN,
        M_SYNTH,
        "no-id record, output_tokens 7777 (must not appear as a row or in any total)",
        M_MALFORMED,
        "msg_lone_ + raw bytes 0xED 0xA0 0x80 (lone surrogate, no requestId)",
        M_SUB_MISMATCH,
        M_SUB_NOT_SIDECHAIN,
        M_IGNORED_NAME,
        M_DEEP_NESTED,
    ],
    "_notes": [
        "three-line M_THREE: outputs 10, 25, 40 -> max 40; input and cache equal on all lines; "
        "first line follows P1 (rec 01); the P3 orphan result (rec 03) sits between lines 1 and 2, "
        "so a last-line rule would give P3; no tool call -> position P1.",
        "tool match M_MATCH: anchor is rec 07 (P2); nearest preceding user is P3 (rec 03), so "
        "position would give P3; anchor wins -> tool_result P2.",
        "missing result M_MISSING: no tool_result for TU_MISSING -> position P2 (rec 07).",
        "two promptIds M_CONFLICT: TU_CONFLICT_1 -> P4, TU_CONFLICT_2 -> P5; distinct -> prompt null, "
        "basis null, rows_prompt_conflict; position is not used.",
        "meta user rec 13 (P6) counts as a user record; M_NOTOOL and M_THINK -> position P6.",
        "compaction: system rec 16 skipped; compact summary rec 17 (P7) precedes M_POSTCOMPACT -> P7.",
        "foreign rec 20 (PF) is dropped before it is used; M_AFTER_FOREIGN takes P7 from rec 17.",
        "sidechain in main M_SIDECHAIN_MAIN (rec 19) is skipped; M_SIDECHAIN_STR (rec 63) has a string "
        "isSidechain, treated as absent, so the row is kept (interpretation of SPEC 3.1).",
        "synthetic M_SYNTH dropped before any field check; no-id record (rec 36) counted rows_no_id.",
        "speed: M_SPEED_FAST speed fast -> other and bracket requestedModel -> model_bracket True; "
        "M_SPEED_STD standard; M_SPEED_NONE speed absent -> None.",
        "two models: M_TWO_OPUS anchors on rec 42 (P7); M_TWO_HAIKU position P7; both P7.",
        "token rows: one invalid field each (missing, null, negative, bool, float, string, over-range); "
        "invalid -> None for that field only; M_TOK_EDGE keeps 10^12 and 0.",
        "M_TOK_PARTIAL: line 1 input -5 invalid, line 2 input 333 -> max over present values = 333.",
        "cross-file M_CROSS_FILE: main copy output 5, flat copy output 6 -> max 6; agentId null vs "
        "AGENT_FLAT -> owner conflict -> agent, prompt and basis null.",
        "requestId-keyed rows: REQ_ESCAPED (escaped lone surrogate in message.id fails the regex) and "
        "REQ_OVERLONG (130-char message.id fails the 128 limit) are keyed by requestId; prompt P7 position.",
        "tool id with a space: M_SPACED_TOOL has no usable tool id -> position P7.",
        "twice-written M_TWICE: copy 1 = 900/300/4000, copy 2 all zero; max gives 900/300/4000 "
        "(last-line gives zeros); cache_write 0 is a real 0; anchor rec 59 (P7).",
        "wrong types: M_MODEL_INT (model 12345) and M_MODEL_UPPER (uppercase) -> model None; "
        "M_TS_INT (timestamp int) -> ts absent, row kept. Wrong-type promptId in rec 64 is last, no rows follow.",
        "flat subagent: M_SUB_TEXT position P7 (rec 01); M_SUB_TOOL anchor rec 04 (P7); agent AGENT_FLAT. "
        "Dropped rows: agentId mismatch (rec 05) and isSidechain false (rec 06).",
        "workflow subagent: M_WF_TEXT position P7; M_WF_TOOL anchor rec 04 (P7); agent AGENT_WORKFLOW, "
        "no hook-log span (ids.json hook_log_span false).",
        "ignored names and depths: subagents/CANARY_transcript-copy.jsonl and "
        "workflows/<run>/CANARY_nested/agent-<id>.jsonl are never read; their rows are in _dropped. "
        "A 65-char agent file name is not committed (path over Windows MAX_PATH); tests build it at test time.",
    ],
}


def _ids() -> dict:
    return {
        "session_id": SESSION_ID,
        "foreign_session_id": FOREIGN_SESSION_ID,
        "prompt_ids": {
            "P1": P1, "P2": P2, "P3": P3, "P4": P4, "P5": P5, "P6": P6, "P7": P7,
            "P_FOREIGN": P_FOREIGN,
        },
        "tool_use_ids": {
            "orphan_result": TU_ORPHAN,
            "match": TU_MATCH,
            "missing": TU_MISSING,
            "conflict_1": TU_CONFLICT_1,
            "conflict_2": TU_CONFLICT_2,
            "two_models": TU_TWO_MODELS,
            "twice_written": TU_TWICE,
            "subagent": TU_SUBAGENT,
            "workflow": TU_WORKFLOW,
        },
        "agent_ids": {
            "flat_subagent": {
                "agent_id": AGENT_FLAT,
                "file": f"{SESSION_ID}/subagents/agent-{AGENT_FLAT}.jsonl",
                "hook_log_span": True,
            },
            "workflow_subagent": {
                "agent_id": AGENT_WORKFLOW,
                "file": f"{SESSION_ID}/subagents/workflows/{WORKFLOW_RUN}/agent-{AGENT_WORKFLOW}.jsonl",
                "hook_log_span": False,
            },
            "mismatch_written_in_flat_file": AGENT_MISMATCH,
        },
        "workflow_run": WORKFLOW_RUN,
    }


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if "--write" not in args:
        print("usage: python -m tests.claude_transcript_fixtures --write", file=sys.stderr)
        return 2
    tree = build_tree(FIXTURE_DIR)
    ids_bytes = (json.dumps(_ids(), indent=2, sort_keys=True) + "\n").encode("ascii")
    (FIXTURE_DIR / "ids.json").write_bytes(ids_bytes)
    print(f"wrote {len(tree['files'])} transcript files and ids.json to {FIXTURE_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
