"""Delivery tests for the claude_hook_log converter (synthetic fixtures only).

Two paths from converter output to AgentScope:

* Re-delivery through the bridge's live gate, against a stub AgentScope
  server bound to 127.0.0.1 and started and stopped by the test itself.
* The real AgentScope import (agentscope_importer.verify.real_import_check).
  It skips with the reason printed when AGENTSCOPE_SRC or pydantic is not
  available, exactly as the existing real-import check does.

Run from observability/:  python -B -m unittest tests.test_claude_hook_log_delivery -v
"""

from __future__ import annotations

import http.server
import json
import os
import sys
import threading
import unittest
import urllib.parse
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from agentscope_importer import bridge, ledger  # noqa: E402
from agentscope_importer.mapper import canonical_bytes  # noqa: E402
from agentscope_importer.verify import real_import_check  # noqa: E402
from claude_hook_log import convert  # noqa: E402
from tests.test_agentscope_bridge import readback_for, report_for  # noqa: E402
from tests.test_claude_hook_log import FIX1, FIX2, read_lines  # noqa: E402

TOKEN = "synthetic-stub-token"


def converter_snapshot():
    """The converter's JSON span array, exactly the bytes the CLI writes."""
    spans, _counters = convert.convert_lines(read_lines(FIX1, FIX2))
    return convert.serialize(spans)


def canonical_documents(raw):
    """The canonical documents deliver_snapshot posts, one per trace."""
    _kind, _parsed, documents, _norm = bridge._parse_source_snapshot(
        raw, "claude-code", live=False, strict=True,
    )
    return documents


class _StubState:
    """Canned AgentScope API answers, keyed by the ids the bridge predicts."""

    def __init__(self, raws):
        self.docs = {}      # import_id -> canonical upload bytes
        self.runs = {}      # run_id -> {"run": ..., "spans": [...]}
        self.summaries = []
        self.seen = set()   # import ids already POSTed once
        for raw in raws:
            import_id = bridge.predict_target_ids(raw)["import_id"]
            run, spans, summary = readback_for(raw)
            self.docs[import_id] = raw
            self.runs[run["id"]] = {"run": run, "spans": spans}
            self.summaries.append(summary)


class _StubHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self):
        return self.headers.get("Authorization") == "Bearer " + TOKEN

    def do_POST(self):
        state = self.server.state
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        if not self._authorized():
            return self._send(401, {"error": "unauthorized"})
        if self.path != "/api/v1/imports":
            return self._send(404, {"error": "not found"})
        for import_id, raw in state.docs.items():
            if raw in body:
                break
        else:
            return self._send(400, {"error": "unknown upload"})
        status = 200 if import_id in state.seen else 201
        state.seen.add(import_id)
        return self._send(status, report_for(raw, already=status == 200))

    def do_GET(self):
        state = self.server.state
        if not self._authorized():
            return self._send(401, {"error": "unauthorized"})
        url = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(url.query)
        path = url.path
        if path == "/api/v1/runs":
            offset = int(query.get("offset", ["0"])[0])
            return self._send(200, list(state.summaries) if offset == 0 else [])
        if path.startswith("/api/v1/imports/"):
            import_id = urllib.parse.unquote(path[len("/api/v1/imports/"):])
            raw = state.docs.get(import_id)
            if raw is None:
                return self._send(404, {"error": "not found"})
            return self._send(200, report_for(raw, already=import_id in state.seen))
        if path.startswith("/api/v1/runs/"):
            rest = path[len("/api/v1/runs/"):]
            if rest.endswith("/spans"):
                entry = state.runs.get(urllib.parse.unquote(rest[:-len("/spans")]))
                if entry is None:
                    return self._send(404, {"error": "not found"})
                offset = int(query.get("offset", ["0"])[0])
                limit = int(query.get("limit", ["200"])[0])
                return self._send(200, entry["spans"][offset:offset + limit])
            entry = state.runs.get(urllib.parse.unquote(rest))
            if entry is None:
                return self._send(404, {"error": "not found"})
            return self._send(200, entry["run"])
        return self._send(404, {"error": "not found"})


class _Stub:
    """A loopback-only AgentScope stand-in, started and stopped by the test."""

    def __init__(self, raws):
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _StubHandler)
        self.httpd.daemon_threads = True
        self.httpd.state = _StubState(raws)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def url(self):
        return "http://127.0.0.1:%d" % self.httpd.server_address[1]

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


class HookLogRedelivery(unittest.TestCase):
    def setUp(self):
        self.conn = ledger.open_ledger(":memory:")

    def tearDown(self):
        self.conn.close()

    def test_redelivery_marks_every_item_already_imported(self):
        """Second live delivery of the same bytes: every item is already_imported.

        HOOKLOG-CON-3-9: the second delivery's fleet receipt says so too, and
        its top-level outcome is "partial" (tree-mode runs are always partial
        in AgentScope, CONTRACT §7), the same as the first.
        """
        raw = converter_snapshot()
        raws = [canonical_bytes(doc) for doc in canonical_documents(raw)]
        self.assertGreaterEqual(len(raws), 2)
        with _Stub(raws) as stub:
            first = bridge.deliver_snapshot(
                self.conn, raw, "claude-code", stub.url, TOKEN, live=True,
            )
            second = bridge.deliver_snapshot(
                self.conn, raw, "claude-code", stub.url, TOKEN, live=True,
            )
        self.assertEqual(first["failures"], [])
        self.assertEqual(len(first["deliveries"]), len(raws))
        self.assertFalse(any(item["already_imported"] for item in first["deliveries"]))
        self.assertEqual(second["source_snapshot_sha256"], first["source_snapshot_sha256"])
        self.assertEqual(second["failures"], [])
        self.assertEqual(len(second["deliveries"]), len(raws))
        for item in second["deliveries"]:
            self.assertIs(item["already_imported"], True)
        self.assertIs(second["fleet_receipt"]["already_imported"], True)
        self.assertEqual(second["outcome"], "partial")


class HookLogProducerGate(unittest.TestCase):
    """HOOKLOG-SEC-1-2: converter output is accepted live only as claude-code."""

    def setUp(self):
        self.conn = ledger.open_ledger(":memory:")

    def tearDown(self):
        self.conn.close()

    def test_converter_output_refused_live_under_copilot_before_any_upload(self):
        raw = converter_snapshot()
        with mock.patch.object(bridge, "_deliver_document") as send,                 mock.patch.object(bridge, "import_bytes",
                                  wraps=bridge.import_bytes) as imported:
            with self.assertRaises(bridge.BridgeError) as caught:
                bridge.deliver_snapshot(
                    self.conn, raw, "copilot", "http://127.0.0.1:1", TOKEN, live=True,
                )
        send.assert_not_called()
        imported.assert_not_called()
        self.assertEqual(ledger.counts(self.conn)["imports"], 0)
        self.assertIn("producer claude-code", str(caught.exception))

    def test_synthetic_only_accepts_hook_log_with_copilot_producer(self):
        raw = converter_snapshot()
        with mock.patch.object(bridge, "_deliver_document", return_value={"quality": "complete"}) as send, \
                mock.patch.object(bridge, "import_bytes", wraps=bridge.import_bytes) as imported:
            result = bridge.deliver_snapshot(self.conn, raw, "copilot", "http://127.0.0.1:1", TOKEN, synthetic_only=True)
        self.assertEqual(result["mode"], "synthetic")
        self.assertEqual(imported.call_count, 1)
        self.assertGreater(send.call_count, 0)
        self.assertEqual(ledger.counts(self.conn)["imports"], 1)
        for call in send.call_args_list:
            document = json.loads(call.args[0])
            self.assertEqual(document["run"]["metadata"]["producer"], "copilot")
            self.assertTrue(call.kwargs["synthetic_only"])

    def test_converter_output_still_delivered_live_under_claude_code(self):
        raw = converter_snapshot()
        raws = [canonical_bytes(doc) for doc in canonical_documents(raw)]
        with _Stub(raws) as stub:
            result = bridge.deliver_snapshot(
                self.conn, raw, "claude-code", stub.url, TOKEN, live=True,
            )
        self.assertEqual(result["failures"], [])
        self.assertEqual(len(result["deliveries"]), len(raws))


class HookLogRealImport(unittest.TestCase):
    def test_real_import_accepts_hook_log_documents(self):
        """The real AgentScope import accepts each trace document.

        Skips (never fails or errors) when real_import_check reports skip:
        AGENTSCOPE_SRC unset, no backend/src under it, or pydantic missing.
        Also checks that every subagent span the fixture matched one-to-one
        to an Agent call carries the parent-inferred label, in the canonical
        document the real importer accepted.
        """
        src = os.environ.get("AGENTSCOPE_SRC", "")
        documents = canonical_documents(converter_snapshot())
        self.assertGreaterEqual(len(documents), 2)
        labelled = 0
        for document in documents:
            status, detail = real_import_check(document, src)
            if status == "skip":
                self.skipTest(detail)
            self.assertEqual(status, "pass", detail)
            labelled += self._assert_parent_inferred_labels(document)
        self.assertGreaterEqual(labelled, 1)

    def _assert_parent_inferred_labels(self, document):
        by_native = {span["native_id"]: span for span in document["spans"]}
        found = 0
        for span in document["spans"]:
            attributes = span["attributes"]
            labels = attributes.get("observation.completeness", "").split("+")
            if "parent-inferred" not in labels:
                continue
            if not attributes.get("agent.role", "").startswith("subagent"):
                continue
            found += 1
            parent = by_native[span["parent_native_id"]]
            self.assertEqual(parent["attributes"].get("gen_ai.tool.name"), "Agent")
        return found


if __name__ == "__main__":
    unittest.main()
