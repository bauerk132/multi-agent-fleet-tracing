"""Vocabulary for the Claude Code transcript usage reader (SPEC rev 2, sections 3 and 6).

Pure constants and two pure checks. tests/test_claude_transcript_usage.py pins every
set below against literals written in the test file. This package does not import
claude_hook_log or agentscope_importer.
"""

from __future__ import annotations

import re

SCHEMA = "claude-usage/1"

# Key names that survive decode-time projection (SPEC 3.1, 3.4). A name is kept at
# every depth; stage two then reads exact paths only.
ALLOWED_KEY_NAMES = frozenset({
    "type",
    "sessionId",
    "isSidechain",
    "agentId",
    "timestamp",
    "promptId",
    "requestId",
    "requestedModel",
    "message",
    "id",
    "model",
    "usage",
    "content",
    "tool_use_id",
    "input_tokens",
    "output_tokens",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
    "cache_creation",
    "ephemeral_5m_input_tokens",
    "ephemeral_1h_input_tokens",
    "speed",
})

# Record types that are skipped after `type` is read (SPEC 3.3). The counter name comes
# from this table, never from the type string in the file.
SKIPPED_TYPE_COUNTERS = {
    "system": "records_skipped_system",
    "attachment": "records_skipped_attachment",
    "cost-state": "records_skipped_cost_state",
    "api-request": "records_skipped_api_request",
    "api-request-blob": "records_skipped_api_request_blob",
    "derived-from": "records_skipped_derived_from",
    "ai-title": "records_skipped_ai_title",
    "queue-operation": "records_skipped_queue_operation",
    "last-prompt": "records_skipped_last_prompt",
}
FILE_HISTORY_PREFIX = "file-history-"
FILE_HISTORY_COUNTER = "records_skipped_file_history"
OTHER_COUNTER = "records_skipped_other"

# Every reader counter (SPEC 6). M4 adds rows_unpriced_model, rows_cost_modifier and
# rows_cost_incomplete; they are not part of M1.
COUNTER_NAMES = (
    "files_read",
    "files_subagent",
    "files_workflow",
    "files_ignored_name",
    "records_read",
    "records_bad_json",
    "records_oversize",
    "records_skipped_system",
    "records_skipped_attachment",
    "records_skipped_cost_state",
    "records_skipped_api_request",
    "records_skipped_api_request_blob",
    "records_skipped_derived_from",
    "records_skipped_ai_title",
    "records_skipped_queue_operation",
    "records_skipped_last_prompt",
    "records_skipped_file_history",
    "records_skipped_other",
    "records_foreign_session",
    "records_sidechain_in_main",
    "records_agent_mismatch",
    "rows_synthetic_dropped",
    "rows_no_id",
    "rows_field_invalid",
    "group_zero_copies",
    "rows_written",
    "rows_prompt_tool_result",
    "rows_prompt_position",
    "rows_prompt_none",
    "rows_prompt_conflict",
    "rows_model_conflict",
    "rows_speed_conflict",
    "rows_owner_conflict",
)

HEADER_KEYS = frozenset({
    "schema", "session_id", "price_table", "cost_basis", "counters", "rows",
})

ROW_KEYS = frozenset({
    "row_key", "agent_id", "prompt_id", "prompt_id_basis", "ts_ns", "model",
    "tool_use_ids", "input", "output", "cache_read", "cache_write",
    "cache_write_5m", "cache_write_1h", "speed", "model_bracket", "cost_micro_usd",
})

TOKEN_KEYS = ("input", "output", "cache_read", "cache_write", "cache_write_5m", "cache_write_1h")

PROMPT_BASES = frozenset({"tool_result", "position"})
SPEEDS = frozenset({"standard", "other"})

REFUSAL_CODES = (
    "session_invalid",
    "input_unreadable",
    "input_name_invalid",
    "input_not_regular",
    "file_too_large",
    "too_many_files",
    "input_too_large",
    "too_many_rows",
    "output_exists",
    "output_too_large",
    "output_unwritable",
    "internal_error",
    "no_rows",
)

MAX_TOKEN = 10 ** 12

# --- checks (SPEC 3.1) --------------------------------------------------------

UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
TYPE_RE = re.compile(r"[a-z][a-z0-9_-]{0,39}")
ID_RE = re.compile(r"[A-Za-z0-9_-]{1,128}")
AGENT_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
RUN_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
AGENT_FILE_RE = re.compile(r"agent-([A-Za-z0-9_-]{1,64})\.jsonl")
MODEL_RE = re.compile(r"[a-z0-9][a-z0-9._:@+-]{0,63}")
PRICE_TABLE_RE = re.compile(r"[0-9A-Za-z.\-]{1,32}")
HEX16_RE = re.compile(r"[0-9a-f]{16}")

# Copied by value from claude_hook_log/convert.py (SAFE_METADATA_RE, EMAIL_RE,
# SECRET_VALUE_RE, ABSOLUTE_PATH_RE, safe_text). The reader must not import that package;
# a pin test keeps the verdicts equal on a shared corpus.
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

TOOL_ID_LIMIT = 256


def is_safe_tool_id(value, limit=TOOL_ID_LIMIT):
    """True when value passes the converter's safe-text check (copied rules)."""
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
