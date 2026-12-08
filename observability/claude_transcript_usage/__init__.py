"""Read a Claude Code transcript's token usage into a claude-usage/1 sidecar.

reader.py is the only code in the repo allowed to open a transcript. Stdlib only.
Run with: python -m claude_transcript_usage extract --session <uuid> --transcript <main.jsonl> --out <usage.json>
"""
