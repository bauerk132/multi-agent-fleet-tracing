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

import contextlib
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
    raw_sidechain = rec.get("isSidechain")
    sidechain = raw_sidechain is True
    invalid_sidechain = raw_sidechain is not None and not isinstance(raw_sidechain, bool)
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
        return None, _user_event(rec, invalid_sidechain)
    return None, _assistant_event(rec, invalid_sidechain)


def _user_event(rec, invalid):
    prompt = _valid_uuid(rec.get("promptId"))
    invalid = invalid or (rec.get("promptId") is not None and prompt is None)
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


def _assistant_event(rec, invalid):
    message = rec.get("message")
    if not isinstance(message, dict):
        message = {}
    model_raw = message.get("model")
    if isinstance(model_raw, str) and model_raw == "<synthetic>":
        return ("synthetic",)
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


def _child_name(name):
    if (not isinstance(name, str) or not name or name in (".", "..")
            or "/" in name or (os.name == "nt" and "\\" in name) or "\x00" in name):
        raise ReaderError("input_unreadable")
    return name


class _PosixFile:
    def __init__(self, fd, size):
        self.fd = fd
        self.size = size

    @contextlib.contextmanager
    def stream(self):
        # Duplicate the already validated open file description, never reopen by name.
        fd = os.dup(self.fd)
        try:
            handle = os.fdopen(fd, "rb")
            fd = None
            with handle:
                yield handle
        finally:
            if fd is not None:
                os.close(fd)


class _PosixPaths:
    @staticmethod
    def anchor(path):
        path = os.fsdecode(os.fspath(path))
        if not path or "\x00" in path:
            raise ReaderError("input_unreadable")
        trailing_separator = path.endswith("/")
        if not path.startswith("/"):
            path = os.getcwd() + "/" + path
        components = tuple(part for part in path.split("/") if part)
        if trailing_separator:
            components += (".",)
        return _PosixPaths._root(), components

    @staticmethod
    @contextlib.contextmanager
    def _root():
        if not all(hasattr(os, name) for name in ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK")):
            raise ReaderError("input_unreadable")
        fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if not stat.S_ISDIR(os.fstat(fd).st_mode):
                raise ReaderError("input_not_regular")
            yield fd
        finally:
            os.close(fd)

    @staticmethod
    @contextlib.contextmanager
    def directory(parent, name, *, optional=False):
        _child_name(name)
        try:
            fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_NONBLOCK,
                         dir_fd=parent)
        except OSError:
            # Inspect the entry itself only to distinguish an ordinary nondirectory
            # from a link. Neither case is subsequently opened or followed here.
            try:
                st = os.stat(name, dir_fd=parent, follow_symlinks=False)
            except OSError:
                raise ReaderError("input_unreadable")
            if stat.S_ISLNK(st.st_mode):
                raise ReaderError("input_not_regular")
            if not stat.S_ISDIR(st.st_mode):
                if optional:
                    yield None
                    return
                raise ReaderError("input_not_regular")
            raise ReaderError("input_unreadable")
        try:
            if not stat.S_ISDIR(os.fstat(fd).st_mode):
                raise ReaderError("input_not_regular")
            yield fd
        finally:
            os.close(fd)

    @staticmethod
    def names(directory):
        with os.scandir(directory) as entries:
            return [_child_name(entry.name) for entry in entries]

    @staticmethod
    @contextlib.contextmanager
    def file(parent, name):
        _child_name(name)
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        except OSError:
            try:
                st = os.stat(name, dir_fd=parent, follow_symlinks=False)
            except OSError:
                raise ReaderError("input_unreadable")
            if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
                raise ReaderError("input_not_regular")
            raise ReaderError("input_unreadable")
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                raise ReaderError("input_not_regular")
            yield _PosixFile(fd, st.st_size)
        finally:
            os.close(fd)


if os.name == "nt":
    # Windows-only, descriptor-relative reader backend. Embedded in reader.py.
    import ctypes
    import ctypes.wintypes as _wt
    import ntpath
    import msvcrt


    class _WindowsPaths:
        class _Unicode(ctypes.Structure):
            _fields_ = (("Length", _wt.USHORT), ("MaximumLength", _wt.USHORT),
                        ("Buffer", _wt.LPWSTR))

        class _Attributes(ctypes.Structure):
            _fields_ = (("Length", _wt.ULONG), ("RootDirectory", _wt.HANDLE),
                        ("ObjectName", ctypes.c_void_p), ("Attributes", _wt.ULONG),
                        ("SecurityDescriptor", ctypes.c_void_p),
                        ("SecurityQualityOfService", ctypes.c_void_p))

        class _Io(ctypes.Structure):
            _fields_ = (("Status", ctypes.c_void_p), ("Information", ctypes.c_size_t))

        class _Tag(ctypes.Structure):
            _fields_ = (("attributes", _wt.DWORD), ("tag", _wt.DWORD))

        class _Standard(ctypes.Structure):
            _fields_ = (("allocation", ctypes.c_longlong), ("end", ctypes.c_longlong),
                        ("links", _wt.DWORD), ("delete_pending", ctypes.c_ubyte),
                        ("directory", ctypes.c_ubyte))

        def __init__(self):
            self._k = ctypes.WinDLL("kernel32", use_last_error=True)
            self._nt = ctypes.WinDLL("ntdll")
            self._k.CreateFileW.argtypes = (_wt.LPCWSTR, _wt.DWORD, _wt.DWORD, ctypes.c_void_p,
                                           _wt.DWORD, _wt.DWORD, _wt.HANDLE)
            self._k.CreateFileW.restype = _wt.HANDLE
            self._k.CloseHandle.argtypes = (_wt.HANDLE,)
            self._k.GetFileType.argtypes = (_wt.HANDLE,)
            self._k.GetFileType.restype = _wt.DWORD
            self._k.GetFileInformationByHandleEx.argtypes = (_wt.HANDLE, ctypes.c_int,
                                                             ctypes.c_void_p, _wt.DWORD)
            self._k.GetFileInformationByHandleEx.restype = _wt.BOOL
            self._k.GetCurrentProcess.restype = _wt.HANDLE
            self._k.DuplicateHandle.argtypes = (_wt.HANDLE, _wt.HANDLE, _wt.HANDLE,
                                                ctypes.POINTER(_wt.HANDLE), _wt.DWORD,
                                                _wt.BOOL, _wt.DWORD)
            self._k.DuplicateHandle.restype = _wt.BOOL
            self._nt.NtCreateFile.argtypes = (ctypes.POINTER(_wt.HANDLE), _wt.ULONG,
                ctypes.POINTER(self._Attributes), ctypes.POINTER(self._Io), ctypes.c_void_p,
                _wt.ULONG, _wt.ULONG, _wt.ULONG, _wt.ULONG, ctypes.c_void_p, _wt.ULONG)
            self._nt.NtCreateFile.restype = ctypes.c_long
            self._active_stream = False

        @staticmethod
        def _component(name):
            if (not isinstance(name, str) or not name or name in (".", "..")
                    or any(c in name for c in '\\/\x00:*?"<>|')
                    or name[-1] in " ." or any(ord(c) < 32 for c in name)):
                raise ReaderError("input_unreadable")
            stem = name.split(".", 1)[0].upper()
            if (stem in ("CON", "PRN", "AUX", "NUL") or
                    re.fullmatch(r"(?:COM|LPT)[1-9¹²³]", stem)):
                raise ReaderError("input_unreadable")
            if len(name.encode("utf-16-le", "surrogatepass")) > 65534:
                raise ReaderError("input_unreadable")
            return name

        def _inspect(self, handle):
            if self._k.GetFileType(handle) != 1:
                raise ReaderError("input_not_regular")
            tag = self._Tag()
            standard = self._Standard()
            if not self._k.GetFileInformationByHandleEx(handle, 9, ctypes.byref(tag), ctypes.sizeof(tag)):
                raise ReaderError("input_unreadable")
            if tag.attributes & _FILE_ATTRIBUTE_REPARSE_POINT:
                raise ReaderError("input_not_regular")
            if not self._k.GetFileInformationByHandleEx(handle, 1, ctypes.byref(standard), ctypes.sizeof(standard)):
                raise ReaderError("input_unreadable")
            return bool(standard.directory), standard.end

        @contextlib.contextmanager
        def _owned(self, handle):
            try:
                yield handle
            finally:
                self._k.CloseHandle(handle)

        def anchor(self, path):
            try:
                path = os.fsdecode(os.fspath(path))
                if not path:
                    raise ReaderError("input_unreadable")
                path = path.replace("/", "\\")
                trailing_separator = path.endswith("\\")
                # Drive-relative, root-relative, and device namespaces have ambiguous semantics.
                if path.startswith("\\\\.\\") or path.startswith("\\??\\"):
                    raise ReaderError("input_unreadable")
                if path.startswith("\\\\?\\"):
                    tail = path[4:]
                    if tail.upper().startswith("UNC\\"):
                        path = "\\\\" + tail[4:]
                    elif len(tail) >= 3 and tail[1:3] == ":\\" and tail[0].isascii() and tail[0].isalpha():
                        path = tail
                    else:
                        raise ReaderError("input_unreadable")
                drive, rest = ntpath.splitdrive(path)
                if not drive:
                    base_drive, base_rest = ntpath.splitdrive(os.getcwd())
                    if not base_drive or not base_rest.startswith("\\"):
                        raise ReaderError("input_unreadable")
                    drive = base_drive
                    if not rest.startswith("\\"):
                        rest = base_rest.rstrip("\\") + "\\" + rest
                elif not rest.startswith("\\"):
                    # Resolve only the drive's current directory, never the supplied tail.
                    if len(drive) != 2 or drive[1] != ":":
                        raise ReaderError("input_unreadable")
                    resolved_drive, base_rest = ntpath.splitdrive(ntpath.abspath(drive + "."))
                    if resolved_drive.lower() != drive.lower() or not base_rest.startswith("\\"):
                        raise ReaderError("input_unreadable")
                    rest = base_rest.rstrip("\\") + "\\" + rest
                parts = tuple(p if p in (".", "..") else self._component(p)
                              for p in rest.split("\\") if p)
                if trailing_separator:
                    parts += (".",)
                if drive.startswith("\\\\"):
                    server_share = drive[2:].split("\\")
                    if len(server_share) != 2:
                        raise ReaderError("input_unreadable")
                    for item in server_share:
                        self._component(item)
                    root = "\\\\?\\UNC\\" + drive[2:] + "\\"
                elif len(drive) == 2 and drive[0].isascii() and drive[0].isalpha() and drive[1] == ":":
                    root = "\\\\?\\" + drive + "\\"
                else:
                    raise ReaderError("input_unreadable")
                handle = self._k.CreateFileW(root, 0x80000000, 7, None, 3, 0x02200000, None)
                if handle == ctypes.c_void_p(-1).value:
                    raise ReaderError("input_unreadable")
                try:
                    isdir, _ = self._inspect(handle)
                    if not isdir:
                        raise ReaderError("input_not_regular")
                    owned = self._owned(handle)
                    handle = None
                    return owned, parts
                finally:
                    if handle is not None:
                        self._k.CloseHandle(handle)
            except (OSError, ValueError, TypeError, UnicodeError):
                raise ReaderError("input_unreadable")

        def _open(self, parent, name):
            self._component(name)
            encoded = name.encode("utf-16-le", "surrogatepass")
            buf = ctypes.create_unicode_buffer(name)
            uni = self._Unicode(len(encoded), len(encoded), ctypes.cast(buf, _wt.LPWSTR))
            attrs = self._Attributes(ctypes.sizeof(self._Attributes), parent,
                                     ctypes.cast(ctypes.pointer(uni), ctypes.c_void_p), 0x40, None, None)
            ios = self._Io()
            handle = _wt.HANDLE()
            status = self._nt.NtCreateFile(ctypes.byref(handle), 0x00100081, ctypes.byref(attrs),
                                          ctypes.byref(ios), None, 0, 7, 1,
                                          0x00200020, None, 0)
            if status < 0:
                raise ReaderError("input_unreadable")
            return handle.value

        @contextlib.contextmanager
        def directory(self, parent, name, *, optional=False):
            handle = self._open(parent, name)
            with self._owned(handle):
                isdir, _ = self._inspect(handle)
                if not isdir:
                    if optional:
                        yield None
                        return
                    raise ReaderError("input_not_regular")
                yield handle

        def names(self, directory):
            # FILE_ID_BOTH_DIR_INFO: variable UTF-16 filename begins at byte 104.
            size = 65536
            buf = ctypes.create_string_buffer(size)
            result = []
            kind = 11
            while True:
                if not self._k.GetFileInformationByHandleEx(directory, kind, buf, size):
                    if ctypes.get_last_error() == 18:
                        return result
                    raise ReaderError("input_unreadable")
                kind = 10
                offset = 0
                while True:
                    if offset + 104 > size:
                        raise ReaderError("input_unreadable")
                    next_offset = ctypes.c_uint32.from_buffer(buf, offset).value
                    length = ctypes.c_uint32.from_buffer(buf, offset + 60).value
                    end = offset + 104 + length
                    if length % 2 or end > size or (next_offset and (next_offset < 104 or offset + next_offset > size or end > offset + next_offset)):
                        raise ReaderError("input_unreadable")
                    try:
                        name = bytes(buf[offset + 104:end]).decode("utf-16-le", "surrogatepass")
                    except UnicodeError:
                        raise ReaderError("input_unreadable")
                    if name not in (".", ".."):
                        result.append(name)
                    if not next_offset:
                        break
                    offset += next_offset

        class _File:
            def __init__(self, backend, handle, size):
                self.backend = backend
                self.handle = handle
                self.size = size

            @contextlib.contextmanager
            def stream(self):
                backend = self.backend
                if backend._active_stream or self.handle is None:
                    raise ReaderError("input_unreadable")
                backend._active_stream = True
                dup = _wt.HANDLE()
                fd = None
                try:
                    process = backend._k.GetCurrentProcess()
                    if not backend._k.DuplicateHandle(process, self.handle, process, ctypes.byref(dup), 0, False, 2):
                        raise ReaderError("input_unreadable")
                    try:
                        fd = msvcrt.open_osfhandle(dup.value, os.O_RDONLY | os.O_BINARY)
                        dup.value = None
                        stream = os.fdopen(fd, "rb")
                        fd = None
                        with stream:
                            yield stream
                    except OSError:
                        raise ReaderError("input_unreadable")
                finally:
                    try:
                        if fd is not None:
                            os.close(fd)
                    finally:
                        try:
                            if dup.value is not None:
                                backend._k.CloseHandle(dup)
                        finally:
                            backend._active_stream = False

        @contextlib.contextmanager
        def file(self, parent, name):
            handle = self._open(parent, name)
            with self._owned(handle):
                isdir, size = self._inspect(handle)
                if isdir or size < 0:
                    raise ReaderError("input_not_regular")
                item = self._File(self, handle, size)
                try:
                    yield item
                finally:
                    item.handle = None



class _Input:
    __slots__ = ("kind", "agent_id", "size", "file")

    def __init__(self, kind, agent_id, file):
        self.kind = kind
        self.agent_id = agent_id
        self.file = file
        self.size = file.size


def _open_parent(backend, path, stack, *, directory=False):
    root, parts = backend.anchor(path)
    components = parts if directory else parts[:-1]
    # Plan every checked descent and the last use of each checked parent.
    steps = []
    ancestry = [0]
    last_use = {}
    for part in components:
        if part == ".":
            continue
        if part == "..":
            if len(ancestry) > 1:
                ancestry.pop()
            continue
        parent_id = ancestry[-1]
        node_id = len(steps) + 1
        steps.append((parent_id, part))
        last_use[parent_id] = node_id
        ancestry.append(node_id)
    final_id = ancestry[-1]
    last_use[final_id] = len(steps) + 1

    with contextlib.ExitStack() as cleanup:
        def own(context):
            owner = contextlib.ExitStack()
            cleanup.callback(owner.close)
            return owner, owner.enter_context(context)

        live = {0: own(root)}
        for node_id, (parent_id, part) in enumerate(steps, 1):
            parent_owner, parent = live[parent_id]
            owner, child = own(backend.directory(parent, _child_name(part)))
            live[node_id] = (owner, child)
            if last_use[parent_id] == node_id:
                parent_owner.close()
                del live[parent_id]
            if node_id not in last_use:
                owner.close()
                del live[node_id]
        if not directory and (not parts or parts[-1] in (".", "..")):
            raise ReaderError("input_not_regular")
        owner, final = live[final_id]
        stack.enter_context(owner.pop_all())
        return final, parts


def _visit_subagents(backend, root, counters, visit):
    """Discover afresh under checked handles; visit one opened file at a time."""
    # Kind order matches the former global (kind, path) sort without retaining
    # a selection or treating an earlier listing as permission to open a file.
    for name in sorted(backend.names(root)):
        _child_name(name)
        match = _vocab.AGENT_FILE_RE.fullmatch(name)
        if match is not None:
            visit(root, name, "subagent", match.group(1))
            continue
        if name != "workflows":
            counters["files_ignored_name"] += 1
            continue
        with backend.directory(root, name, optional=True) as workflows:
            if workflows is None:
                counters["files_ignored_name"] += 1
                continue
            for run_name in sorted(backend.names(workflows)):
                _child_name(run_name)
                if _vocab.RUN_RE.fullmatch(run_name) is None:
                    counters["files_ignored_name"] += 1
                    continue
                with backend.directory(workflows, run_name, optional=True) as run:
                    if run is None:
                        counters["files_ignored_name"] += 1
                        continue
                    for file_name in sorted(backend.names(run)):
                        _child_name(file_name)
                        match = _vocab.AGENT_FILE_RE.fullmatch(file_name)
                        if match is None:
                            counters["files_ignored_name"] += 1
                            continue
                        visit(run, file_name, "workflow", match.group(1))


def _visit_inputs(backend, parent, main_name, root, counters, consume):
    consume(parent, main_name, "main", None)
    if root is not None:
        _visit_subagents(backend, root, counters, consume)


# --- reading one file ---------------------------------------------------------------


def _read_file(item, session, counters, global_state):
    """Read one file line by line. Returns (FileState, kept records, bytes read)."""
    if item.size > MAX_FILE_BYTES:
        raise ReaderError("file_too_large")
    state = _FileState()
    kept = 0
    size = 0
    with item.file.stream() as handle:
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
    """Read from checked handles in two independent bounded passes."""
    session_id = _valid_uuid(session)
    if session_id is None:
        raise ReaderError("session_invalid")
    counters = {name: 0 for name in _vocab.COUNTER_NAMES}
    backend = _WindowsPaths() if os.name == "nt" else _PosixPaths
    try:
        with contextlib.ExitStack() as directories:
            parent, parts = _open_parent(backend, transcript, directories)
            # Advisory metadata only: stable over-limit selections fail before
            # reading content. No identities or selections survive this pass.
            advisory = {"count": 0, "total": 0, "large": False}
            def check_metadata(parent, name, kind, agent_id):
                with backend.file(parent, _child_name(name)) as file:
                    if kind != "main":
                        advisory["count"] += 1
                        if advisory["count"] > MAX_SUBAGENT_FILES:
                            raise ReaderError("too_many_files")
                    advisory["large"] |= file.size > MAX_FILE_BYTES
                    advisory["total"] += file.size
            check_metadata(parent, parts[-1], "main", None)
            root = None
            if subagents_dir is not None:
                root, _ = _open_parent(backend, subagents_dir, directories, directory=True)
                _visit_subagents(backend, root,
                                 {name: 0 for name in _vocab.COUNTER_NAMES}, check_metadata)
            if advisory["large"]:
                raise ReaderError("file_too_large")
            if advisory["total"] > MAX_TOTAL_BYTES:
                raise ReaderError("input_too_large")

            groups = {}
            total_bytes = [0]
            records_kept = [0]
            count = [0]
            def consume(parent, name, kind, agent_id):
                with backend.file(parent, _child_name(name)) as file:
                    if kind != "main":
                        count[0] += 1
                        if count[0] > MAX_SUBAGENT_FILES:
                            raise ReaderError("too_many_files")
                    if file.size > MAX_FILE_BYTES:
                        raise ReaderError("file_too_large")
                    if total_bytes[0] + file.size > MAX_TOTAL_BYTES:
                        raise ReaderError("input_too_large")
                    item = _Input(kind, agent_id, file)
                    state, kept, size = _read_file(item, session_id, counters, total_bytes)
                    total_bytes[0] += size
                    records_kept[0] += kept
                    counters["files_read"] += 1
                    if kind == "subagent":
                        counters["files_subagent"] += 1
                    elif kind == "workflow":
                        counters["files_workflow"] += 1
                    for key, file_group in state.groups.items():
                        derived = _derive_prompt(file_group, state.tool_results, state.tool_invalid)
                        target = groups.get(key)
                        if target is None:
                            target = _Group()
                            groups[key] = target
                            if len(groups) > MAX_ROWS:
                                raise ReaderError("too_many_rows")
                        target.merge_file_group(file_group, agent_id, derived)
            _visit_inputs(backend, parent, parts[-1], root, counters, consume)
            rows = [_finish_row(key, group, counters) for key, group in groups.items()]
            counters["rows_written"] = len(rows)
            return ReadResult(session_id, counters, rows, records_kept[0])
    except OSError:
        raise ReaderError("input_unreadable")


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
