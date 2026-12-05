"""Vocabulary for the Claude Code hook-log converter.

Pure constants. tests/test_claude_hook_log.py checks them against the
AgentScope bridge's own lists. This package does not import agentscope_importer.
"""

from __future__ import annotations

AGENT_NAME = "claude-code"
OBSERVATION_SOURCE = "hook-log"

SPAN_NAMES = frozenset({"agent.run", "tool.exec"})

OUTPUT_ATTRIBUTE_KEYS = frozenset({
    "agent.name",
    "agent.role",
    "session.id",
    "turn.id",
    "observation.source",
    "observation.completeness",
    "gen_ai.tool.name",
    "gen_ai.tool.call.id",
    "error.type",
})

COMPLETENESS_LABELS = frozenset({
    "derived",
    "end-missing",
    "start-missing",
    "parent-inferred",
    "parent-ambiguous",
    "parent-unmatched",
})

ERROR_TYPES = frozenset({"ToolError", "Cancelled"})
