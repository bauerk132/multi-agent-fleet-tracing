"""The only code in the repo allowed to open a Claude Code transcript (SPEC rev 2, 3 to 5).

Reads explicit paths only, one binary line at a time. Each line is decoded with
json.loads(..., object_pairs_hook=_project): every JSON object is cut down to the
allow-listed key names as it closes, innermost first, so message text, tool input,
tool output, thinking text and every other field are discarded while the line is being
decoded. Stage two (_classify) reads exact paths from that skeleton and applies the
checks of SPEC 3.1.

What leaves this module is counters (ints), hashes (row_key) and short checked values
(UUIDs, model, tool ids, token ints, timestamp ns). Nothing derived from content, no
path and no exception text ever leaves it:

  * no print, logging, traceback, repr, format or f-string appears here;
  * no exception object is ever bound (no "except ... as"), so none can be echoed;
  * every exception inside the per-line function becomes the records_bad_json counter;
  * a refusal is ReaderError with a fixed code from _vocab.REFUSAL_CODES.

Stdlib only. tests/test_claude_transcript_usage.py checks these rules with the ast module.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import stat

from . import _vocab

# Caps (SPEC 3.5). Module-level constants read at call time, so tests patch them.
MAX_FILE_BYTES = 256 * 1024 * 1024
MAX_LINE_BYTES = 32 * 1024 * 1024
MAX_SUBAGENT_FILES = 2000
MAX_TOTAL_BYTES = 1024 * 1024 * 1024
MAX_ROWS = 40000

_SKIP_CHUNK = 1024 * 1024
_FILE_ATTRIBUTE_REPARSE_POINT = 0x400
_EPOCH = datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)
_ONE_SECOND = datetime.timedelta(seconds=1)
_TS_RE = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})"
    r"(?:\.([0-9]{1,9}))?(?:Z|([+-])([0-9]{2}):([0-9]{2}))"
)

_USAGE_TOP = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
_USAGE_CREATION = ("ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens")
_ALLOWED = _vocab.ALLOWED_KEY_NAMES

_BAD_JSON = "records_bad_json"
_OVERSIZE = "records_oversize"
_FOREIGN = "records_foreign_session"
_SIDECHAIN_MAIN = "records_sidechain_in_main"
_AGENT_MISMATCH = "records_agent_mismatch"

_CONFLICT = object()


class ReaderError(Exception):
    """A refusal with a fixed code (SPEC 6.1). The code is the whole message."""

    def __init__(self, code):
        Exception.__init__(self, code)
        self.code = code


class ReadResult:
    """Counters, rows and the number of kept assistant and user records."""

    def __init__(self, session_id, counters, rows, records_kept):
        self.session_id = session_id
        self.counters = counters
        self.rows = rows
        self.records_kept = records_kept


# --- decode-time projection (SPEC 3.4) ----------------------------------------


def _project(pairs):
    """object_pairs_hook: keep allow-listed key names only. A string `content` is dropped."""
    out = {}
    for key, value in pairs:
        if key in _ALLOWED:
            if key == "content" and isinstance(value, str):
                continue
            out[key] = value
    return out


# --- field checks (SPEC 3.1) --------------------------------------------------


def _valid_uuid(value):
    if isinstance(value, str) and _vocab.UUID_RE.fullmatch(value) is not None:
        return value.lower()
    return None


def _token(value):
    """Return (checked int or None, invalid flag). Null counts as absent."""
    if value is None:
        return None, False
    if isinstance(value, bool) or not isinstance(value, int):
        return None, True
    if value < 0 or value > _vocab.MAX_TOKEN:
        return None, True
    return value, False


def _parse_ts(value):
    """ISO time to integer ns, or None when it is not a valid time from 1970 on."""
    if not isinstance(value, str):
        return None
    match = _TS_RE.fullmatch(value)
    if match is None:
        return None
    try:
        moment = datetime.datetime(
            int(match.group(1)), int(match.group(2)), int(match.group(3)),
            int(match.group(4)), int(match.group(5)), int(match.group(6)),
            tzinfo=datetime.timezone.utc)
    except ValueError:
        return None
    seconds = (moment - _EPOCH) // _ONE_SECOND
    if match.group(8) is not None:
        hours = int(match.group(9))
        minutes = int(match.group(10))
        if hours > 23 or minutes > 59:
            return None
        shift = hours * 3600 + minutes * 60
        if match.group(8) == "+":
            seconds -= shift
        else:
            seconds += shift
    if seconds < 0:
        return None
    fraction = (match.group(7) or "").ljust(9, "0")
    return seconds * 1000000000 + int(fraction)


def _row_key(kind, value):
    """16 hex of sha256(kind NUL id). The id is ASCII (it passed _vocab.ID_RE)."""
    return hashlib.sha256(kind + b"\x00" + value.encode("ascii")).hexdigest()[:16]


# --- the per-line function (SPEC 3.3, 3.4) ------------------------------------


def _classify(raw, kind, file_agent_id, session):
    """Decode and classify one line. Returns (bucket, event).

    bucket is a counter name for a dropped record, or None for a kept one. A kept
    record's event is ("user", prompt, tool_result_ids), ("assistant", fields),
    ("synthetic",) or ("noid",).
    """
    text = raw.decode("utf-8")
    rec = json.loads(text, object_pairs_hook=_project)
    if not isinstance(rec, dict):
        return _vocab.OTHER_COUNTER, None
    rtype = rec.get("type")
    if not isinstance(rtype, str) or _vocab.TYPE_RE.fullmatch(rtype) is None:
        return _vocab.OTHER_COUNTER, None
    skipped = _vocab.SKIPPED_TYPE_COUNTERS.get(rtype)
    if skipped is not None:
        return skipped, None
    if rtype.startswith(_vocab.FILE_HISTORY_PREFIX):
        return _vocab.FILE_HISTORY_COUNTER, None
    if rtype != "assistant" and rtype != "user":
        return _vocab.OTHER_COUNTER, None
    sid = _valid_uuid(rec.get("sessionId"))
    if sid is None or sid != session:
        return _FOREIGN, None
    sidechain = rec.get("isSidechain") is True
    if kind == "main":
        if sidechain:
            return _SIDECHAIN_MAIN, None
    else:
        if not sidechain:
            return _AGENT_MISMATCH, None
        agent = rec.get("agentId")
        if (not isinstance(agent, str) or _vocab.AGENT_ID_RE.fullmatch(agent) is None
                or agent != file_agent_id):
            return _AGENT_MISMATCH, None
    if rtype == "user":
        return None, _user_event(rec)
    return None, _assistant_event(rec)


def _user_event(rec):
    prompt = _valid_uuid(rec.get("promptId"))
    invalid = rec.get("promptId") is not None and prompt is None
    results = []
    message = rec.get("message")
    if isinstance(message, dict):
        content = message.get("content")
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    tool_id = block.get("tool_use_id")
                    if _vocab.is_safe_tool_id(tool_id):
                        results.append(tool_id)
                    elif tool_id is not None:
                        invalid = True
    return ("user", prompt, tuple(results), invalid)


def _assistant_event(rec):
    message = rec.get("message")
    if not isinstance(message, dict):
        message = {}
    model_raw = message.get("model")
    if isinstance(model_raw, str) and model_raw == "<synthetic>":
        return ("synthetic",)
    invalid = False

    message_id = message.get("id")
    request_id = rec.get("requestId")
    message_ok = isinstance(message_id, str) and _vocab.ID_RE.fullmatch(message_id) is not None
    request_ok = isinstance(request_id, str) and _vocab.ID_RE.fullmatch(request_id) is not None
    if message_id is not None and not message_ok:
        invalid = True
    if request_id is not None and not request_ok:
        invalid = True
    if message_ok:
        key = _row_key(b"msg", message_id)
    elif request_ok:
        key = _row_key(b"req", request_id)
    else:
        return ("noid",)

    ts_ns = None
    if rec.get("timestamp") is not None:
        ts_ns = _parse_ts(rec.get("timestamp"))
        if ts_ns is None:
            invalid = True

    model = None
    if model_raw is not None:
        if isinstance(model_raw, str) and _vocab.MODEL_RE.fullmatch(model_raw) is not None:
            model = model_raw
        else:
            invalid = True

    bracket = False
    requested = rec.get("requestedModel")
    if requested is not None:
        if isinstance(requested, str):
            bracket = requested.endswith("]") and "[" in requested
        else:
            invalid = True

    values = [None] * 6
    speed = None
    usage = message.get("usage")
    if usage is not None:
        if isinstance(usage, dict):
            for index in range(4):
                values[index], bad = _token(usage.get(_USAGE_TOP[index]))
                invalid = invalid or bad
            creation = usage.get("cache_creation")
            if creation is not None:
                if isinstance(creation, dict):
                    for index in range(2):
                        values[4 + index], bad = _token(creation.get(_USAGE_CREATION[index]))
                        invalid = invalid or bad
                else:
                    invalid = True
            raw_speed = usage.get("speed")
            if raw_speed is not None:
                if isinstance(raw_speed, str):
                    speed = "standard" if raw_speed == "standard" else "other"
                else:
                    invalid = True
        else:
            invalid = True

    tool_ids = []
    content = message.get("content")
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                tool_id = block.get("id")
                if tool_id is None:
                    continue
                if _vocab.is_safe_tool_id(tool_id):
                    tool_ids.append(tool_id)
                else:
                    invalid = True
    return ("assistant", (key, ts_ns, model, speed, bracket, tuple(tool_ids), tuple(values), invalid))


def _process_line(raw, kind, file_agent_id, session):
    """Never raises. Any exception while decoding or classifying is records_bad_json."""
    try:
        return _classify(raw, kind, file_agent_id, session)
    except Exception:
        return _BAD_JSON, None


# --- groups (SPEC 4) ------------------------------------------------------------


class _Group:
    """One response (message.id, else requestId): per-field max over its lines."""

    __slots__ = ("ts_ns", "models", "speeds", "bracket", "tool_ids", "maxes", "invalid",
                 "zero_lines", "agent_ids", "derived", "position_prompt", "position_invalid")

    def __init__(self):
        self.ts_ns = None
        self.models = set()
        self.speeds = set()
        self.bracket = False
        self.tool_ids = set()
        self.maxes = [None] * 6
        self.invalid = False
        self.zero_lines = 0
        self.agent_ids = set()
        self.derived = []
        self.position_prompt = None
        self.position_invalid = False

    def add_line(self, fields):
        _key, ts_ns, model, speed, bracket, tool_ids, values, invalid = fields
        if ts_ns is not None and (self.ts_ns is None or ts_ns < self.ts_ns):
            self.ts_ns = ts_ns
        if model is not None:
            self.models.add(model)
        if speed is not None:
            self.speeds.add(speed)
        self.bracket = self.bracket or bracket
        self.tool_ids.update(tool_ids)
        for index in range(6):
            value = values[index]
            if value is not None and (self.maxes[index] is None or value > self.maxes[index]):
                self.maxes[index] = value
        if all(value == 0 for value in values):
            self.zero_lines += 1
        self.invalid = self.invalid or invalid

    def merge_file_group(self, other, agent_id, derived):
        """Fold one file's group into the cross-file group (SPEC 4.5, 4.9)."""
        if other.ts_ns is not None and (self.ts_ns is None or other.ts_ns < self.ts_ns):
            self.ts_ns = other.ts_ns
        self.models.update(other.models)
        self.speeds.update(other.speeds)
        self.bracket = self.bracket or other.bracket
        self.tool_ids.update(other.tool_ids)
        for index in range(6):
            value = other.maxes[index]
            if value is not None and (self.maxes[index] is None or value > self.maxes[index]):
                self.maxes[index] = value
        self.zero_lines += other.zero_lines
        self.invalid = self.invalid or other.invalid
        self.agent_ids.add(agent_id)
        self.derived.append(derived)


def _derive_prompt(group, tool_results, tool_invalid):
    """SPEC 5.1 inside one file. Returns (prompt_id, basis, conflict)."""
    values = set()
    conflict = False
    matched_invalid = False
    for tool_id in group.tool_ids:
        matched_invalid = matched_invalid or tool_invalid.get(tool_id, False)
        found = tool_results.get(tool_id)
        if found is None:
            continue
        if found is _CONFLICT:
            conflict = True
        else:
            values.add(found)
    group.invalid = group.invalid or matched_invalid
    if conflict or len(values) > 1:
        return None, None, True
    if len(values) == 1:
        return next(iter(values)), "tool_result", False
    group.invalid = group.invalid or group.position_invalid
    if group.position_prompt is None:
        return None, None, False
    return group.position_prompt, "position", False


class _FileState:
    def __init__(self):
        self.groups = {}
        self.tool_results = {}
        self.last_user_prompt = None
        self.last_user_invalid = False
        self.tool_invalid = {}

    def add_user(self, prompt, tool_ids, invalid):
        self.last_user_prompt = prompt
        self.last_user_invalid = invalid
        for tool_id in tool_ids:
            self.tool_invalid[tool_id] = self.tool_invalid.get(tool_id, False) or invalid
        if prompt is None:
            return
        for tool_id in tool_ids:
            known = self.tool_results.get(tool_id)
            if known is None:
                self.tool_results[tool_id] = prompt
            elif known is not _CONFLICT and known != prompt:
                self.tool_results[tool_id] = _CONFLICT

    def add_assistant(self, fields):
        key = fields[0]
        group = self.groups.get(key)
        if group is None:
            group = _Group()
            group.position_prompt = self.last_user_prompt
            group.position_invalid = self.last_user_invalid
            self.groups[key] = group
            if len(self.groups) > MAX_ROWS:
                raise ReaderError("too_many_rows")
        group.add_line(fields)


# --- paths (SPEC 3.5) -------------------------------------------------------------


def _fs(path):
    """On Windows, open through the extended-length prefix; elsewhere the path as given."""
    if os.name != "nt":
        return path
    full = os.path.abspath(path)
    if full.startswith("\\\\?\\"):
        return full
    if full.startswith("\\\\"):
        return "\\\\?\\UNC\\" + full[2:]
    return "\\\\?\\" + full


def _is_reparse(st):
    """True for a symlink, or on Windows any reparse point (junction included)."""
    if stat.S_ISLNK(st.st_mode):
        return True
    return bool(getattr(st, "st_file_attributes", 0) & _FILE_ATTRIBUTE_REPARSE_POINT)


def _lstat(path):
    try:
        return os.lstat(path)
    except OSError:
        raise ReaderError("input_unreadable")


def _regular_file(path):
    st = _lstat(path)
    if _is_reparse(st) or not stat.S_ISREG(st.st_mode):
        raise ReaderError("input_not_regular")
    return st


def _plain_dir(path):
    st = _lstat(path)
    if _is_reparse(st) or not stat.S_ISDIR(st.st_mode):
        raise ReaderError("input_not_regular")


def _names(path):
    try:
        with os.scandir(path) as entries:
            return sorted(entry.name for entry in entries)
    except OSError:
        raise ReaderError("input_unreadable")


class _Input:
    __slots__ = ("path", "kind", "agent_id", "size")

    def __init__(self, path, kind, agent_id, size):
        self.path = path
        self.kind = kind
        self.agent_id = agent_id
        self.size = size


def _agent_files(directory, kind, found, counters):
    """Add the agent-<id>.jsonl files of one directory; count every other entry."""
    for name in _names(directory):
        match = _vocab.AGENT_FILE_RE.fullmatch(name)
        if match is None:
            counters["files_ignored_name"] += 1
            continue
        path = os.path.join(directory, name)
        st = _regular_file(path)
        found.append(_Input(path, kind, match.group(1), st.st_size))
        if len(found) > MAX_SUBAGENT_FILES:
            raise ReaderError("too_many_files")


def _subagent_inputs(subagents_dir, counters):
    root = _fs(subagents_dir)
    _plain_dir(root)
    found = []
    for name in _names(root):
        path = os.path.join(root, name)
        match = _vocab.AGENT_FILE_RE.fullmatch(name)
        if match is not None:
            st = _regular_file(path)
            found.append(_Input(path, "subagent", match.group(1), st.st_size))
            if len(found) > MAX_SUBAGENT_FILES:
                raise ReaderError("too_many_files")
        elif name == "workflows":
            st = _lstat(path)
            if _is_reparse(st):
                raise ReaderError("input_not_regular")
            if not stat.S_ISDIR(st.st_mode):
                counters["files_ignored_name"] += 1
                continue
            _workflow_inputs(path, found, counters)
        else:
            counters["files_ignored_name"] += 1
    return found


def _workflow_inputs(workflows, found, counters):
    for name in _names(workflows):
        path = os.path.join(workflows, name)
        if _vocab.RUN_RE.fullmatch(name) is None:
            counters["files_ignored_name"] += 1
            continue
        st = _lstat(path)
        if _is_reparse(st):
            raise ReaderError("input_not_regular")
        if not stat.S_ISDIR(st.st_mode):
            counters["files_ignored_name"] += 1
            continue
        _agent_files(path, "workflow", found, counters)


def _order_files(files):
    """Processing order. Output must not depend on it (SPEC 4.8); tests patch this."""
    return sorted(files, key=lambda item: (item.kind, item.path))


# --- reading one file ---------------------------------------------------------------


def _open_regular(path):
    """Open and validate the final object; parent path components remain trusted."""
    if os.name == "nt":
        import ctypes
        import ctypes.wintypes
        import msvcrt

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel.CreateFileW
        create.argtypes = (ctypes.wintypes.LPCWSTR, ctypes.wintypes.DWORD,
                           ctypes.wintypes.DWORD, ctypes.wintypes.LPVOID,
                           ctypes.wintypes.DWORD, ctypes.wintypes.DWORD,
                           ctypes.wintypes.HANDLE)
        create.restype = ctypes.wintypes.HANDLE
        close = kernel.CloseHandle
        close.argtypes = (ctypes.wintypes.HANDLE,)
        close.restype = ctypes.wintypes.BOOL
        get_type = kernel.GetFileType
        get_type.argtypes = (ctypes.wintypes.HANDLE,)
        get_type.restype = ctypes.wintypes.DWORD
        info = kernel.GetFileInformationByHandleEx
        info.argtypes = (ctypes.wintypes.HANDLE, ctypes.c_int,
                         ctypes.wintypes.LPVOID, ctypes.wintypes.DWORD)
        info.restype = ctypes.wintypes.BOOL

        class AttributeTagInfo(ctypes.Structure):
            _fields_ = (("attributes", ctypes.wintypes.DWORD),
                        ("tag", ctypes.wintypes.DWORD))

        generic_read = 0x80000000
        share_all = 7
        open_existing = 3
        open_reparse_point = 0x00200000
        backup_semantics = 0x02000000
        file_type_disk = 1
        file_attribute_tag_info = 9
        native = create(path, generic_read, share_all, None, open_existing,
                        open_reparse_point | backup_semantics, None)
        if native == ctypes.c_void_p(-1).value:
            raise ReaderError("input_unreadable")
        try:
            if get_type(native) != file_type_disk:
                raise ReaderError("input_not_regular")
            attributes = AttributeTagInfo()
            if not info(native, file_attribute_tag_info, ctypes.byref(attributes),
                        ctypes.sizeof(attributes)):
                raise ReaderError("input_unreadable")
            if attributes.attributes & _FILE_ATTRIBUTE_REPARSE_POINT:
                raise ReaderError("input_not_regular")
            fd = msvcrt.open_osfhandle(native, os.O_RDONLY | os.O_BINARY)
            native = None  # ownership transferred to fd
        finally:
            if native is not None:
                close(native)
    else:
        if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_NONBLOCK"):
            raise ReaderError("input_unreadable")
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ReaderError("input_not_regular")
        if os.name == "nt" and not hasattr(st, "st_file_attributes"):
            raise ReaderError("input_unreadable")
        if getattr(st, "st_file_attributes", 0) & _FILE_ATTRIBUTE_REPARSE_POINT:
            raise ReaderError("input_not_regular")
        stream = os.fdopen(fd, "rb")
        fd = None  # ownership transferred to stream
        return stream, st.st_size
    finally:
        if fd is not None:
            os.close(fd)


def _read_file(item, session, counters, global_state):
    """Read one file line by line. Returns (FileState, kept records, bytes read)."""
    try:
        handle, opened_size = _open_regular(item.path)
    except OSError:
        raise ReaderError("input_unreadable")
    if opened_size > MAX_FILE_BYTES:
        handle.close()
        raise ReaderError("file_too_large")
    state = _FileState()
    kept = 0
    size = 0
    with handle:
        while True:
            try:
                line = handle.readline(MAX_LINE_BYTES + 1)
            except OSError:
                raise ReaderError("input_unreadable")
            if not line:
                break
            size += len(line)
            if size > MAX_FILE_BYTES:
                raise ReaderError("file_too_large")
            if global_state[0] + size > MAX_TOTAL_BYTES:
                raise ReaderError("input_too_large")
            counters["records_read"] += 1
            if len(line) > MAX_LINE_BYTES:
                # Over the line cap: skip to the newline in fixed-size chunks.
                counters[_OVERSIZE] += 1
                while not line.endswith(b"\n"):
                    try:
                        chunk = handle.readline(_SKIP_CHUNK)
                    except OSError:
                        raise ReaderError("input_unreadable")
                    size += len(chunk)
                    if size > MAX_FILE_BYTES:
                        raise ReaderError("file_too_large")
                    if global_state[0] + size > MAX_TOTAL_BYTES:
                        raise ReaderError("input_too_large")
                    if not chunk or chunk.endswith(b"\n"):
                        break
                continue
            bucket, event = _process_line(line, item.kind, item.agent_id, session)
            if bucket is not None:
                counters[bucket] += 1
                continue
            kept += 1
            if event[0] == "user":
                state.add_user(event[1], event[2], event[3])
            elif event[0] == "assistant":
                state.add_assistant(event[1])
            elif event[0] == "synthetic":
                counters["rows_synthetic_dropped"] += 1
            else:
                counters["rows_no_id"] += 1
    return state, kept, size


# --- the public entry point --------------------------------------------------------------


def read_session(session, transcript, subagents_dir=None):
    """Read the main transcript and the subagent files of one session.

    Raises ReaderError (fixed code, no partial output). Returns a ReadResult.
    """
    session_id = _valid_uuid(session)
    if session_id is None:
        raise ReaderError("session_invalid")
    counters = {name: 0 for name in _vocab.COUNTER_NAMES}

    main_path = _fs(transcript)
    main_st = _regular_file(main_path)
    inputs = [_Input(main_path, "main", None, main_st.st_size)]
    if subagents_dir is not None:
        inputs.extend(_subagent_inputs(subagents_dir, counters))
    for item in inputs:
        if item.size > MAX_FILE_BYTES:
            raise ReaderError("file_too_large")
    if sum(item.size for item in inputs) > MAX_TOTAL_BYTES:
        raise ReaderError("input_too_large")

    groups = {}
    total_bytes = [0]
    records_kept = 0
    for item in _order_files(inputs):
        state, kept, size = _read_file(item, session_id, counters, total_bytes)
        total_bytes[0] += size
        records_kept += kept
        counters["files_read"] += 1
        if item.kind == "subagent":
            counters["files_subagent"] += 1
        elif item.kind == "workflow":
            counters["files_workflow"] += 1
        for key, file_group in state.groups.items():
            derived = _derive_prompt(file_group, state.tool_results, state.tool_invalid)
            target = groups.get(key)
            if target is None:
                target = _Group()
                groups[key] = target
                if len(groups) > MAX_ROWS:
                    raise ReaderError("too_many_rows")
            target.merge_file_group(file_group, item.agent_id, derived)

    rows = [_finish_row(key, group, counters) for key, group in groups.items()]
    counters["rows_written"] = len(rows)
    return ReadResult(session_id, counters, rows, records_kept)


def _finish_row(key, group, counters):
    """Merge a group (SPEC 4.9) into one sidecar row and update the row counters."""
    agent_id = None
    owner_conflict = len(group.agent_ids) > 1
    if not owner_conflict:
        agent_id = next(iter(group.agent_ids))

    values = {item[0] for item in group.derived}
    conflict = any(item[2] for item in group.derived) or len(values) > 1
    prompt_id = None
    basis = None
    if not conflict:
        prompt_id = next(iter(values))
        if prompt_id is not None:
            basis = "position"
            if any(item[1] == "tool_result" for item in group.derived):
                basis = "tool_result"
    if owner_conflict:
        agent_id = None
        prompt_id = None
        basis = None
        counters["rows_owner_conflict"] += 1
    if conflict:
        counters["rows_prompt_conflict"] += 1
    elif basis == "tool_result":
        counters["rows_prompt_tool_result"] += 1
    elif basis == "position":
        counters["rows_prompt_position"] += 1
    else:
        counters["rows_prompt_none"] += 1

    model = None
    if len(group.models) == 1:
        model = next(iter(group.models))
    elif len(group.models) > 1:
        counters["rows_model_conflict"] += 1
    speed = None
    if len(group.speeds) == 1:
        speed = next(iter(group.speeds))
    elif len(group.speeds) > 1:
        counters["rows_speed_conflict"] += 1
    if group.invalid:
        counters["rows_field_invalid"] += 1
    if any(value is not None and value > 0 for value in group.maxes):
        counters["group_zero_copies"] += group.zero_lines

    row = {
        "row_key": key,
        "agent_id": agent_id,
        "prompt_id": prompt_id,
        "prompt_id_basis": basis,
        "ts_ns": group.ts_ns,
        "model": model,
        "tool_use_ids": sorted(group.tool_ids),
        "speed": speed,
        "model_bracket": group.bracket,
        "cost_micro_usd": None,
    }
    for name, value in zip(_vocab.TOKEN_KEYS, group.maxes):
        row[name] = value
    return row
