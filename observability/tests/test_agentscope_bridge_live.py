"""Live-mode delivery tests for the AgentScope bridge (M7-B adapter).

Covers the live acknowledgment path: Copilot exporter span names are
renamed to the canonical vocabulary, unapproved attributes are dropped
and counted, and real observations are never delivered with a
synthetic-only acknowledgment. Claude Code observations are accepted
live only as the claude_code_plugin adapter's JSON span array (no
normalization, strict agent.name/observation.source checks); every
other Claude Code shape is refused before any import or delivery.
"""
import hashlib
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agentscope_importer import bridge, ledger  # noqa: E402
from agentscope_importer.bridge import BridgeError, deliver_snapshot  # noqa: E402
from agentscope_importer.mapper import canonical_bytes  # noqa: E402
from claude_code_plugin import mapping as cc_mapping  # noqa: E402
from claude_code_plugin import _vocab  # noqa: E402
from tests.test_claude_code_plugin import _s8_lines  # noqa: E402
from tests.test_agentscope_bridge import (  # noqa: E402
    BASE, CHILD, ROOT, TRACE_A, pinned_agentscope_projections, readback_for,
    report_for,
)


def copilot_spans(trace=TRACE_A):
    """Raw Copilot exporter spans: invoke_agent root, chat, execute_tool.

    Carries one unapproved attribute (gen_ai.system) that live mode must
    drop and count, and real token counts (120 in / 340 out).
    """
    return [
        {
            "traceId": trace, "spanId": ROOT, "name": "invoke_agent",
            "startTimeUnixNano": BASE, "endTimeUnixNano": BASE + 2_000_000_000,
            "attributes": {"agent.name": "copilot", "gen_ai.system": "copilot-chat"},
            "status": {"code": 1},
        },
        {
            "traceId": trace, "spanId": CHILD, "parentSpanId": ROOT,
            "name": "chat",
            "startTimeUnixNano": BASE + 500_000_000,
            "endTimeUnixNano": BASE + 1_500_000_000,
            "attributes": {
                "gen_ai.request.model": "gpt-5",
                "gen_ai.usage.input_tokens": 120,
                "gen_ai.usage.output_tokens": 340,
            },
            "status": {"code": 1},
        },
        {
            "traceId": trace, "spanId": "3" * 16, "parentSpanId": ROOT,
            "name": "execute_tool",
            "startTimeUnixNano": BASE + 1_600_000_000,
            "endTimeUnixNano": BASE + 1_900_000_000,
            "attributes": {
                "gen_ai.tool.name": "web-search",
                "gen_ai.tool.call.id": "call-123",
            },
            "status": {"code": 1},
        },
    ]


def copilot_otlp(spans):
    """Wrap flat Copilot exporter spans in one OTLP/JSON resourceSpans payload."""
    def attrs(values):
        return [
            {"key": key, "value": {"intValue": str(value)} if isinstance(value, int) else {"stringValue": value}}
            for key, value in values.items()
        ]
    return {"resourceSpans": [{"resource": {"attributes": []}, "scopeSpans": [{"scope": {}, "spans": [
        dict(
            span, attributes=attrs(span["attributes"]),
            startTimeUnixNano=str(span["startTimeUnixNano"]),
            endTimeUnixNano=str(span["endTimeUnixNano"]),
        )
        for span in spans
    ]}]}]}


def live_canonical_doc(trace=TRACE_A):
    kind, _, documents, _ = bridge._parse_source_snapshot(
        json.dumps(copilot_spans(trace)).encode(), "copilot", live=True
    )
    assert kind == "spans"
    return documents[0]


def claude_code_spans():
    spans, _counters = cc_mapping.convert_lines(_s8_lines())
    return spans


def claude_code_raw():
    return cc_mapping.serialize(claude_code_spans())


CC_RESULT = {
    "outcome": "partial", "quality": "partial",
    "already_imported": False, "verified": True,
}


class LiveBridgeTests(unittest.TestCase):
    def setUp(self):
        self.conn = ledger.open_ledger(":memory:")

    def tearDown(self):
        self.conn.close()

    def test_unreadable_live_copilot_snapshot_refused_before_ledger_rows(self):
        normalization = {"records_total": 0, "unreadable_lines": 1}
        with patch.object(bridge, "_parse_source_snapshot", return_value=("jsonl", ([], 1), [], normalization)), \
             patch.object(bridge, "import_bytes", wraps=bridge.import_bytes) as imp, \
             patch.object(bridge, "_deliver_document") as send:
            with self.assertRaises(BridgeError) as caught:
                deliver_snapshot(self.conn, b"placeholder", "copilot", "http://127.0.0.1:8765", "fake-token", live=True)
        self.assertEqual(caught.exception.outcome, "rejected")
        imp.assert_not_called()
        send.assert_not_called()
        self.assertTrue(all(value == 0 for value in ledger.counts(self.conn).values()))

    def test_live_copilot_jsonl_classification_controls(self):
        unreadable = b"ordinary unreadable text"
        span = json.dumps(copilot_spans()[0]).encode()
        metric = json.dumps({"resource": {"attributes": {}}, "scopeMetrics": [{
            "scope": {"name": "example"}, "metrics": [{"descriptor": {"name": "duration", "type": "HISTOGRAM"}}]
        }]}).encode()
        samples = ((unreadable, 0, 1, 0), (unreadable + b"\n" + span, 1, 1, 0),
                   (metric + b"\n" + metric, 2, 0, 2))
        for raw, records, unreadable_count, metrics in samples:
            with self.subTest(records=records):
                kind, _, docs, norm = bridge._parse_source_snapshot(raw, "copilot", live=True)
                self.assertEqual((kind, norm["records_total"], norm["unreadable_lines"], norm["metrics_skipped"]),
                                 ("jsonl", records, unreadable_count, metrics))
                if records == 0:
                    with self.assertRaises(BridgeError) as caught:
                        deliver_snapshot(self.conn, raw, "copilot", "http://127.0.0.1:8765", "token", live=True)
                    self.assertEqual(caught.exception.outcome, "rejected")
                    self.assertTrue(all(value == 0 for value in ledger.counts(self.conn).values()))
                elif metrics:
                    result = deliver_snapshot(self.conn, raw, "copilot", "http://127.0.0.1:8765", "token", live=True)
                    self.assertEqual(result["outcome"], "rejected")
                else:
                    self.assertEqual(len(docs), 1)
                    with patch.object(bridge, "_deliver_document", return_value={
                        "outcome": "delivered", "quality": "complete", "already_imported": False, "verified": True,
                    }) as send:
                        result = deliver_snapshot(self.conn, raw, "copilot", "http://127.0.0.1:8765", "token", live=True)
                    self.assertEqual(send.call_count, 1)
                    self.assertEqual(result["live_normalization"]["unreadable_lines"], 1)

    def test_decoder_recursion_fallback_keeps_other_lines_readable(self):
        normal = json.dumps(copilot_spans()[0])
        raw = ("sentinel\n" + normal).encode()
        real_loads = json.loads
        for failing in ("whole", "line"):
            def decode(value, *args, **kwargs):
                if (failing == "whole" and value == raw.decode()) or (failing == "line" and value == "sentinel"):
                    raise RecursionError("decoder double")
                return real_loads(value, *args, **kwargs)
            with self.subTest(failing=failing), patch.object(json, "loads", side_effect=decode):
                self.assertIsInstance(bridge._carries_hook_log_source(raw), bool)
                kind, parsed, docs, norm = bridge._parse_source_snapshot(raw, "copilot", live=True)
                self.assertEqual((kind, parsed[1], norm["unreadable_lines"]), ("jsonl", 1, 1))
                self.assertEqual(len(parsed[0]), 1)
                self.assertEqual(len(docs), 1)
                conn = ledger.open_ledger(":memory:")
                try:
                    receipt = bridge.import_bytes(conn, raw, "copilot")
                    self.assertEqual(receipt["quality"], "partial")
                finally:
                    conn.close()

    def test_live_renames_copilot_names_and_counts_sanitized_attributes(self):
        kind, _, documents, normalization = bridge._parse_source_snapshot(
            json.dumps(copilot_spans()).encode(), "copilot", live=True
        )
        self.assertEqual(kind, "spans")
        self.assertEqual(normalization["renamed_spans"], 3)
        self.assertEqual(normalization["dropped_attributes"], 1)
        doc = documents[0]
        self.assertEqual(
            [span["name"] for span in doc["spans"]],
            ["agent.run", "llm.call", "tool.exec"],
        )
        self.assertNotIn("gen_ai.system", doc["spans"][0]["attributes"])
        self.assertEqual(doc["spans"][1]["llm"]["input_tokens"], 120)
        self.assertEqual(doc["spans"][1]["llm"]["output_tokens"], 340)
        self.assertEqual(doc["spans"][2]["tool"]["name"], "web-search")

    def test_live_delivery_accepts_copilot_spans(self):
        raw = json.dumps(copilot_spans(), sort_keys=True).encode()
        with patch.object(bridge, "_deliver_document", return_value={
            "outcome": "partial", "quality": "partial",
            "already_imported": False, "verified": True,
        }) as send:
            result = deliver_snapshot(
                self.conn, raw, "copilot", "http://127.0.0.1:8765",
                "fake-token", live=True,
            )
        self.assertEqual(send.call_count, 1)
        self.assertTrue(send.call_args.kwargs["live"])
        self.assertFalse(send.call_args.kwargs["synthetic_only"])
        self.assertEqual(result["mode"], "live")
        self.assertEqual(result["live_normalization"]["renamed_spans"], 3)
        self.assertEqual(result["live_normalization"]["dropped_attributes"], 1)
        self.assertEqual(result["outcome"], "partial")
        self.assertTrue(result["verified"])

    def test_live_refuses_without_acknowledgment(self):
        raw = json.dumps(copilot_spans(), sort_keys=True).encode()
        with patch.object(bridge, "_deliver_document") as send:
            with self.assertRaises(BridgeError):
                deliver_snapshot(
                    self.conn, raw, "copilot", "http://127.0.0.1:8765",
                    "fake-token",
                )
        send.assert_not_called()
        self.assertEqual(ledger.counts(self.conn)["imports"], 0)

    def test_live_refuses_conflicting_acknowledgments(self):
        raw = json.dumps(copilot_spans(), sort_keys=True).encode()
        with self.assertRaises(BridgeError):
            deliver_snapshot(
                self.conn, raw, "copilot", "http://127.0.0.1:8765",
                "fake-token", synthetic_only=True, live=True,
            )
        with self.assertRaises(BridgeError):
            bridge._deliver_document(
                raw, "http://127.0.0.1:8765", "fake-token",
                synthetic_only=True, live=True,
            )

    def test_live_refuses_unknown_copilot_span_name(self):
        spans = copilot_spans()
        spans[1]["name"] = "do_something_weird"
        with self.assertRaises(BridgeError):
            bridge._parse_source_snapshot(
                json.dumps(spans).encode(), "copilot", live=True
            )

    def test_live_still_refuses_unsafe_attribute_values(self):
        spans = copilot_spans()
        spans[1]["attributes"]["gen_ai.request.model"] = "sk-secret-model"
        with self.assertRaises(BridgeError):
            bridge._parse_source_snapshot(
                json.dumps(spans).encode(), "copilot", live=True
            )

    def test_live_requires_copilot_producer(self):
        raw = json.dumps(copilot_spans(), sort_keys=True).encode()
        with self.assertRaises(BridgeError):
            deliver_snapshot(
                self.conn, raw, "hermes", "http://127.0.0.1:8765",
                "fake-token", live=True,
            )

    def test_live_deliver_document_uses_actual_api_projection_shapes(self):
        raw = canonical_bytes(live_canonical_doc())
        report = report_for(raw)
        persisted = report_for(raw)
        run, spans, run_summary = readback_for(raw)
        responses = [(201, report), (200, persisted), (200, run), (200, [run_summary]), (200, spans)]
        with patch.object(bridge, "request_json", side_effect=responses) as request:
            result = bridge._deliver_document(
                raw, "http://127.0.0.1:8765", "live-token", live=True
            )
        self.assertTrue(result["verified"])
        self.assertEqual(request.call_count, 5)
        self.assertTrue(request.call_args_list[0].kwargs["body"].find(raw) >= 0)

    def test_live_document_accepted_by_real_agentscope_pipeline(self):
        raw = canonical_bytes(live_canonical_doc())
        projections = pinned_agentscope_projections(raw)
        report = projections["report"]
        self.assertEqual(report["import_id"], bridge.predict_target_ids(raw)["import_id"])
        self.assertIn(report["quality"], ("partial", "complete"))
        self.assertEqual(len(projections["spans"]), 3)
        self.assertEqual(
            projections["run"]["id"],
            bridge.predict_target_ids(raw)["runs"][TRACE_A],
        )


class LiveClaudeCodeBridgeTests(unittest.TestCase):
    def setUp(self):
        self.conn = ledger.open_ledger(":memory:")

    def tearDown(self):
        self.conn.close()

    def assert_refused(self, raw, producer="claude-code", message=None):
        with patch.object(bridge, "_deliver_document") as send:
            with self.assertRaises(BridgeError) as caught:
                deliver_snapshot(
                    self.conn, raw, producer, "http://127.0.0.1:8765",
                    "fake-token", live=True,
                )
        send.assert_not_called()
        self.assertEqual(ledger.counts(self.conn)["imports"], 0)
        if message is not None:
            self.assertIn(message, str(caught.exception))

    def test_live_claude_code_delivery_accepts_adapter_spans(self):
        raw = claude_code_raw()
        with patch.object(bridge, "_deliver_document", return_value=CC_RESULT) as send:
            result = deliver_snapshot(
                self.conn, raw, "claude-code", "http://127.0.0.1:8765",
                "fake-token", live=True,
            )
        self.assertEqual(send.call_count, 1)
        self.assertTrue(send.call_args.kwargs["live"])
        self.assertFalse(send.call_args.kwargs["synthetic_only"])
        self.assertEqual(result["mode"], "live")
        self.assertEqual(result["live_normalization"]["renamed_spans"], 0)
        self.assertEqual(result["live_normalization"]["dropped_attributes"], 0)
        self.assertEqual(result["outcome"], "partial")
        self.assertEqual(ledger.counts(self.conn)["imports"], 1)

    def test_live_claude_code_ledger_imports_exactly_delivered_bytes(self):
        raw = claude_code_raw()
        with patch.object(bridge, "_deliver_document", return_value=CC_RESULT), \
                patch.object(bridge, "import_bytes", wraps=bridge.import_bytes) as imported:
            deliver_snapshot(
                self.conn, raw, "claude-code", "http://127.0.0.1:8765",
                "fake-token", live=True,
            )
        self.assertEqual(imported.call_count, 1)
        self.assertEqual(imported.call_args.args[1], claude_code_raw())
        self.assertEqual(imported.call_args.args[1], raw)

    def test_claude_code_parse_is_not_copilot_normalized(self):
        raw = claude_code_raw()
        kind, parsed, documents, normalization = bridge._parse_source_snapshot(
            raw, "claude-code", live=False
        )
        self.assertEqual(kind, "spans")
        self.assertEqual(
            [span["name"] for span in parsed],
            [span["name"] for span in claude_code_spans()],
        )
        self.assertEqual(normalization["renamed_spans"], 0)
        self.assertEqual(normalization["dropped_attributes"], 0)
        self.assertTrue(documents)
        for document in documents:
            self.assertEqual(document["run"]["metadata"]["producer"], "claude-code")

    def test_refuses_raw_receiver_jsonl(self):
        raw = "\n".join(_s8_lines()).encode("utf-8")
        self.assert_refused(raw)

    def test_refuses_otlp_payload(self):
        payload = json.loads(_s8_lines()[0])
        self.assertIn("resourceSpans", payload)
        self.assert_refused(json.dumps(payload).encode("utf-8"))

    def test_refuses_canonical_document(self):
        doc = bridge._parse_source_snapshot(claude_code_raw(), "claude-code")[2][0]
        # Pins the input-kind rule itself: the marker loop would also
        # refuse a dict, but with a message that does not point at the
        # adapter.
        self.assert_refused(canonical_bytes(doc), message="python -m claude_code_plugin convert")

    def test_refuses_copilot_span_name_even_with_adapter_markers(self):
        # Live Claude Code must not run Copilot normalization: a Copilot
        # exporter name would be renamed (and accepted) if it did.
        spans = claude_code_spans()
        spans[0]["name"] = "invoke_agent"
        self.assert_refused(cc_mapping.serialize(spans), message="unapproved span name")

    def test_live_copilot_refuses_canonical_document_of_other_producer(self):
        doc = bridge._parse_source_snapshot(
            json.dumps(copilot_spans()).encode(), "hermes", live=True
        )[2][0]
        self.assert_refused(
            canonical_bytes(doc), producer="copilot",
            message="document producer must match the requested producer",
        )

    def test_refuses_span_missing_agent_name(self):
        spans = claude_code_spans()
        spans[0]["attributes"].pop("agent.name")
        self.assert_refused(cc_mapping.serialize(spans))

    def test_refuses_span_missing_observation_source(self):
        spans = claude_code_spans()
        spans[0]["attributes"].pop("observation.source")
        self.assert_refused(cc_mapping.serialize(spans))

    def test_refuses_span_with_wrong_agent_name(self):
        spans = claude_code_spans()
        spans[0]["attributes"]["agent.name"] = "copilot"
        self.assert_refused(cc_mapping.serialize(spans))

    def test_refuses_copilot_shaped_spans_as_claude_code(self):
        self.assert_refused(json.dumps(copilot_spans(), sort_keys=True).encode())

    def test_refuses_empty_span_array(self):
        self.assert_refused(b"[]")

    def test_other_producers_still_refused_live(self):
        raw = claude_code_raw()
        for producer in ("hermes", "fleet-tracing"):
            with self.subTest(producer=producer):
                self.assert_refused(raw, producer=producer)

    def test_live_claude_code_document_accepted_by_real_agentscope_pipeline(self):
        raw = canonical_bytes(bridge._parse_source_snapshot(claude_code_raw(), "claude-code")[2][0])
        projections = pinned_agentscope_projections(raw)
        report = projections["report"]
        self.assertEqual(report["import_id"], bridge.predict_target_ids(raw)["import_id"])
        self.assertIn(report["quality"], ("partial", "complete"))


class LiveAcknowledgmentTypeTests(unittest.TestCase):
    def setUp(self):
        self.conn = ledger.open_ledger(":memory:")

    def tearDown(self):
        self.conn.close()

    def assert_ack_type_refused(self, raw, producer, **flags):
        with patch.object(bridge, "_deliver_document") as send, \
                patch.object(bridge, "import_bytes", wraps=bridge.import_bytes) as imported:
            with self.assertRaises(BridgeError) as caught:
                deliver_snapshot(
                    self.conn, raw, producer, "http://127.0.0.1:8765",
                    "fake-token", **flags,
                )
        self.assertIn("must be True or False", str(caught.exception))
        imported.assert_not_called()
        send.assert_not_called()
        self.assertEqual(ledger.counts(self.conn)["imports"], 0)

    def test_non_boolean_acknowledgments_refused_before_import(self):
        copilot_raw = json.dumps(copilot_spans(), sort_keys=True).encode()
        cases = [
            ("claude-code live=1", claude_code_raw(), "claude-code", {"live": 1}),
            ("claude-code live=yes", claude_code_raw(), "claude-code", {"live": "yes"}),
            ("claude-code live=1.0", claude_code_raw(), "claude-code", {"live": 1.0}),
            ("copilot live=1", copilot_raw, "copilot", {"live": 1}),
            ("claude-code synthetic_only=1", claude_code_raw(), "claude-code",
             {"synthetic_only": 1}),
            ("copilot synthetic_only=true", copilot_raw, "copilot",
             {"synthetic_only": "true"}),
            ("claude-code live=None", claude_code_raw(), "claude-code", {"live": None}),
        ]
        for label, raw, producer, flags in cases:
            with self.subTest(case=label):
                self.assert_ack_type_refused(raw, producer, **flags)

    def test_refusal_does_not_echo_acknowledgment_value(self):
        with patch.object(bridge, "_deliver_document") as send:
            with self.assertRaises(BridgeError) as caught:
                deliver_snapshot(
                    self.conn, claude_code_raw(), "claude-code",
                    "http://127.0.0.1:8765", "fake-token",
                    live="CANARY-ACK-7f3a",
                )
        self.assertNotIn("CANARY-ACK-7f3a", str(caught.exception))
        send.assert_not_called()
        self.assertEqual(ledger.counts(self.conn)["imports"], 0)

    def test_live_true_still_accepted_for_claude_code(self):
        with patch.object(bridge, "_deliver_document", return_value=CC_RESULT) as send:
            result = deliver_snapshot(
                self.conn, claude_code_raw(), "claude-code",
                "http://127.0.0.1:8765", "fake-token", live=True,
            )
        self.assertEqual(send.call_count, 1)
        self.assertEqual(result["mode"], "live")
        self.assertEqual(ledger.counts(self.conn)["imports"], 1)


class LiveDroppedRunTests(unittest.TestCase):
    def setUp(self):
        self.conn = ledger.open_ledger(":memory:")

    def tearDown(self):
        self.conn.close()

    def assert_dropped_refused(self, raw, producer):
        with patch.object(bridge, "_deliver_document") as send, \
                patch.object(bridge, "import_bytes", wraps=bridge.import_bytes) as imported:
            with self.assertRaises(BridgeError) as caught:
                deliver_snapshot(
                    self.conn, raw, producer, "http://127.0.0.1:8765",
                    "fake-token", live=True,
                )
        self.assertIn("refused before import", str(caught.exception))
        imported.assert_not_called()
        send.assert_not_called()
        self.assertEqual(ledger.counts(self.conn)["imports"], 0)
        return str(caught.exception)

    def test_copilot_duplicate_span_id_refused_before_import(self):
        spans = copilot_spans()
        spans[2]["spanId"] = CHILD
        self.assert_dropped_refused(json.dumps(spans, sort_keys=True).encode(), "copilot")

    def test_copilot_parent_cycle_refused_before_import(self):
        spans = copilot_spans()
        spans[0]["parentSpanId"] = CHILD
        self.assert_dropped_refused(json.dumps(spans, sort_keys=True).encode(), "copilot")

    def test_claude_code_duplicate_span_id_refused_before_import(self):
        spans = claude_code_spans()
        # hook.exec (...60008) takes the spanId of llm.call (...60002) in the same trace.
        spans[2]["spanId"] = "a1b2c3d4e5f60002"
        self.assert_dropped_refused(cc_mapping.serialize(spans), "claude-code")

    def test_claude_code_parent_cycle_refused_before_import(self):
        spans = claude_code_spans()
        # agent.run (...60001) and llm.call (...60002) become each other's parent.
        spans[0]["parentSpanId"] = "a1b2c3d4e5f60002"
        self.assert_dropped_refused(cc_mapping.serialize(spans), "claude-code")

    def test_refusal_does_not_echo_span_id(self):
        spans = claude_code_spans()
        spans[2]["spanId"] = "a1b2c3d4e5f60002"
        message = self.assert_dropped_refused(cc_mapping.serialize(spans), "claude-code")
        self.assertNotIn("a1b2c3d4e5f60002", message)

    def test_copilot_otlp_duplicate_span_id_refused_before_import(self):
        spans = copilot_spans()
        spans[2]["spanId"] = CHILD
        self.assert_dropped_refused(json.dumps(copilot_otlp(spans)).encode(), "copilot")

    def test_copilot_jsonl_duplicate_span_id_refused_before_import(self):
        spans = copilot_spans()
        spans[2]["spanId"] = CHILD
        raw = "\n".join(json.dumps(span, sort_keys=True) for span in spans).encode()
        self.assert_dropped_refused(raw, "copilot")

    def test_synthetic_delivery_of_duplicate_span_id_keeps_existing_behaviour(self):
        # The strict check is live-only: synthetic delivery still imports
        # (an invalid ledger row) and returns "rejected" without sending.
        spans = copilot_spans()
        spans[2]["spanId"] = CHILD
        for span, name in zip(spans, ("agent.run", "llm.call", "tool.exec")):
            span["name"] = name
        spans[0]["attributes"].pop("gen_ai.system")
        raw = json.dumps(spans, sort_keys=True).encode()
        with patch.object(bridge, "_deliver_document", return_value=CC_RESULT) as send:
            result = deliver_snapshot(
                self.conn, raw, "copilot", "http://127.0.0.1:8765",
                "fake-token", synthetic_only=True,
            )
        send.assert_not_called()
        self.assertEqual(result["outcome"], "rejected")
        self.assertEqual(ledger.counts(self.conn)["imports"], 1)

    def test_live_claude_code_clean_snapshot_still_delivered(self):
        with patch.object(bridge, "_deliver_document", return_value=CC_RESULT) as send:
            result = deliver_snapshot(
                self.conn, claude_code_raw(), "claude-code",
                "http://127.0.0.1:8765", "fake-token", live=True,
            )
        self.assertEqual(send.call_count, 1)
        self.assertEqual(result["mode"], "live")
        self.assertEqual(ledger.counts(self.conn)["imports"], 1)


class LiveClaudeCodeShapeTests(unittest.TestCase):
    def setUp(self):
        self.conn = ledger.open_ledger(":memory:")

    def tearDown(self):
        self.conn.close()

    def assert_refused(self, raw, producer="claude-code", message=None):
        with patch.object(bridge, "_deliver_document") as send, \
                patch.object(bridge, "import_bytes", wraps=bridge.import_bytes) as imported:
            with self.assertRaises(BridgeError) as caught:
                deliver_snapshot(
                    self.conn, raw, producer, "http://127.0.0.1:8765",
                    "fake-token", live=True,
                )
        send.assert_not_called()
        imported.assert_not_called()
        self.assertEqual(ledger.counts(self.conn)["imports"], 0)
        if message is not None:
            self.assertIn(message, str(caught.exception))
        return str(caught.exception)

    def test_extra_span_fields_refused(self):
        extras = [
            ("events", [{"name": "x", "attributes": {}}]),
            ("resource", {}),
            ("scope", {}),
            ("kind", 1),
        ]
        for field, value in extras:
            with self.subTest(field=field):
                spans = claude_code_spans()
                spans[1][field] = value
                # events is refused earlier by the general validator (its own
                # message), so only the refusal itself is asserted for it.
                message = None if field == "events" else "field the adapter never emits"
                self.assert_refused(cc_mapping.serialize(spans), message=message)

    def test_span_names_outside_adapter_refused(self):
        for name in ("state.write", "agent.handoff", "subagent.spawn", "approval.request"):
            with self.subTest(name=name):
                spans = claude_code_spans()
                spans[1]["name"] = name
                self.assert_refused(
                    cc_mapping.serialize(spans),
                    message="span name is not one the adapter emits",
                )

    def test_attributes_outside_adapter_refused(self):
        for key, value in (
            ("copilot.agent.type", "x"),
            ("hermes.attempt", 1),
            ("approval.kind", "x"),
            ("synthetic", True),
        ):
            with self.subTest(key=key):
                spans = claude_code_spans()
                spans[1]["attributes"][key] = value
                self.assert_refused(
                    cc_mapping.serialize(spans),
                    message="attribute the adapter never emits",
                )

    def test_refusal_does_not_echo_key_or_value(self):
        spans = claude_code_spans()
        spans[1]["attributes"]["copilot.agent.type"] = "CANARY-VAL-91c2"
        message = self.assert_refused(
            cc_mapping.serialize(spans),
            message="attribute the adapter never emits",
        )
        self.assertNotIn("copilot.agent.type", message)
        self.assertNotIn("CANARY-VAL-91c2", message)

    def test_live_copilot_synthetic_span_attribute_refused(self):
        spans = copilot_spans()
        spans[1]["attributes"]["synthetic"] = "true"
        self.assert_refused(
            json.dumps(spans, sort_keys=True).encode(),
            producer="copilot", message="synthetic marker",
        )

    def test_live_copilot_synthetic_span_attribute_refused_in_otlp(self):
        spans = copilot_spans()
        spans[1]["attributes"]["synthetic"] = "true"
        self.assert_refused(
            json.dumps(copilot_otlp(spans)).encode(),
            producer="copilot", message="synthetic marker",
        )

    def test_live_copilot_synthetic_false_refused(self):
        spans = copilot_spans()
        spans[1]["attributes"]["synthetic"] = "false"
        self.assert_refused(
            json.dumps(spans, sort_keys=True).encode(),
            producer="copilot", message="synthetic marker",
        )

    def test_live_copilot_synthetic_resource_attribute_not_carried(self):
        # Live OTLP normalization keeps only service.name and service.version
        # on the resource, so a resource-level synthetic marker never reaches
        # a canonical document and the delivery is not refused for it.
        payload = copilot_otlp(copilot_spans())
        payload["resourceSpans"][0]["resource"]["attributes"] = [
            {"key": "synthetic", "value": {"stringValue": "true"}},
        ]
        raw = json.dumps(payload).encode()
        _kind, _parsed, documents, _norm = bridge._parse_source_snapshot(
            raw, "copilot", live=True
        )
        for document in documents:
            self.assertNotIn("synthetic", json.dumps(document, sort_keys=True))
        with patch.object(bridge, "_deliver_document", return_value=CC_RESULT) as send:
            deliver_snapshot(
                self.conn, raw, "copilot", "http://127.0.0.1:8765",
                "fake-token", live=True,
            )
        self.assertEqual(send.call_count, 1)
        self.assertEqual(ledger.counts(self.conn)["imports"], 1)

    def test_synthetic_only_delivery_still_accepts_synthetic_marker(self):
        spans = copilot_spans()
        for span, name in zip(spans, ("agent.run", "llm.call", "tool.exec")):
            span["name"] = name
        spans[0]["attributes"].pop("gen_ai.system")
        spans[1]["attributes"]["synthetic"] = "true"
        raw = json.dumps(spans, sort_keys=True).encode()
        with patch.object(bridge, "_deliver_document", return_value=CC_RESULT) as send:
            result = deliver_snapshot(
                self.conn, raw, "copilot", "http://127.0.0.1:8765",
                "fake-token", synthetic_only=True,
            )
        self.assertEqual(send.call_count, 1)
        self.assertEqual(result["mode"], "synthetic")
        self.assertEqual(ledger.counts(self.conn)["imports"], 1)

    def test_live_claude_code_clean_snapshot_delivered_once(self):
        with patch.object(bridge, "_deliver_document", return_value=CC_RESULT) as send:
            result = deliver_snapshot(
                self.conn, claude_code_raw(), "claude-code",
                "http://127.0.0.1:8765", "fake-token", live=True,
            )
        self.assertEqual(send.call_count, 1)
        self.assertEqual(result["mode"], "live")
        self.assertEqual(ledger.counts(self.conn)["imports"], 1)

    def test_live_constants_pinned_to_adapter(self):
        self.assertEqual(
            bridge.LIVE_CLAUDE_CODE_SPAN_NAMES,
            frozenset(_vocab.SPAN_TYPE_TO_V1.values()),
        )
        self.assertEqual(
            bridge.LIVE_CLAUDE_CODE_ATTRIBUTE_KEYS,
            frozenset(_vocab.OUTPUT_ATTRIBUTE_KEYS),
        )

    def test_adapter_output_within_live_constants(self):
        for span in claude_code_spans():
            with self.subTest(name=span.get("name")):
                self.assertLessEqual(set(span), bridge.LIVE_CLAUDE_CODE_SPAN_KEYS)
                self.assertLessEqual(
                    set(span["attributes"]), bridge.LIVE_CLAUDE_CODE_ATTRIBUTE_KEYS
                )


class LiveClaudeCodeGapTests(unittest.TestCase):
    """Review G2-B23-P3-03: live Claude Code delivery gaps.

    Each case must be refused before any import or delivery; where the
    refusing check is specific, its message is asserted too.
    """

    def setUp(self):
        self.conn = ledger.open_ledger(":memory:")

    def tearDown(self):
        self.conn.close()

    def assert_refused(self, raw, producer="claude-code", message=None):
        with patch.object(bridge, "_deliver_document") as send, \
                patch.object(bridge, "import_bytes", wraps=bridge.import_bytes) as imported:
            with self.assertRaises(BridgeError) as caught:
                deliver_snapshot(
                    self.conn, raw, producer, "http://127.0.0.1:8765",
                    "fake-token", live=True,
                )
        imported.assert_not_called()
        send.assert_not_called()
        self.assertEqual(ledger.counts(self.conn)["imports"], 0)
        text = str(caught.exception)
        if message is not None:
            self.assertIn(message, text)
        return text

    def test_refuses_wrong_observation_source(self):
        spans = claude_code_spans()
        spans[1]["attributes"]["observation.source"] = "hook"
        self.assert_refused(
            cc_mapping.serialize(spans),
            message="observation.source otel-export",
        )

    def test_refuses_array_with_non_object_entry(self):
        raw = json.dumps(claude_code_spans() + [None], sort_keys=True).encode()
        message = self.assert_refused(raw)
        self.assertTrue(message)

    def test_refuses_metric_and_log_records_in_array(self):
        # Imported here: the real-exporter module imports this module at
        # top level, so a module-level import would be circular.
        from tests.test_agentscope_bridge_real_exporter import log_record, metric_record
        for label, record in (("metric", metric_record()), ("log", log_record())):
            with self.subTest(record=label):
                raw = json.dumps(claude_code_spans() + [record], sort_keys=True).encode()
                self.assert_refused(raw)

    def test_refuses_otlp_payload_carrying_adapter_markers(self):
        spans = claude_code_spans()
        # The adapter's string status is not an OTLP status object; give each
        # span one so the refusal comes from the adapter-marker check.
        for span in spans:
            span["status"] = {"code": 1}
        payload = copilot_otlp(spans)
        self.assert_refused(
            json.dumps(payload).encode(),
            message="python -m claude_code_plugin convert",
        )

    def test_marker_refusal_does_not_echo_canary_values(self):
        canaries = (
            ("agent.name", "CANARY-AGENT-5d1e"),
            ("observation.source", "CANARY-SRC-5d1e"),
        )
        for key, value in canaries:
            with self.subTest(key=key):
                spans = claude_code_spans()
                spans[1]["attributes"][key] = value
                message = self.assert_refused(cc_mapping.serialize(spans))
                self.assertNotIn(value, message)


HOOK_TRACE = "0f1e2d3c4b5a69788796a5b4c3d2e1f0"
HOOK_SESSION = "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0"
HOOK_TOOL_ERROR = cc_mapping.SAFE_MSG["tool"]


def _hook_attrs(**extra):
    base = {
        "agent.name": "claude-code", "observation.source": "hook-log",
        "agent.role": "main", "session.id": HOOK_SESSION,
    }
    base.update(extra)
    return base


def hook_log_spans():
    return [
        {"traceId": HOOK_TRACE, "spanId": "1111111111111111", "name": "agent.run",
         "startTimeUnixNano": 1764890506390000000, "endTimeUnixNano": 1764890509000000000,
         "status": "ok",
         "attributes": _hook_attrs(**{"turn.id": "1", "observation.completeness": "derived"})},
        {"traceId": HOOK_TRACE, "spanId": "2222222222222222",
         "parentSpanId": "1111111111111111", "name": "tool.exec",
         "startTimeUnixNano": 1764890506800000000, "endTimeUnixNano": 1764890507019000000,
         "status": "ok",
         "attributes": _hook_attrs(**{
             "gen_ai.tool.name": "mcp__hivemind__memory_write",
             "gen_ai.tool.call.id": "toolu_01SYNTHETIC0001"})},
        {"traceId": HOOK_TRACE, "spanId": "3333333333333333",
         "parentSpanId": "2222222222222222", "name": "agent.run",
         "startTimeUnixNano": 1764890506546000000, "status": "unknown",
         "attributes": _hook_attrs(**{
             "agent.role": "subagent:Explore",
             "observation.completeness": "end-missing+parent-inferred"})},
        {"traceId": HOOK_TRACE, "spanId": "4444444444444444",
         "parentSpanId": "1111111111111111", "name": "tool.exec",
         "startTimeUnixNano": 1764890508000000000, "endTimeUnixNano": 1764890508100000000,
         "status": {"code": 2, "message": HOOK_TOOL_ERROR},
         "attributes": _hook_attrs(**{
             "gen_ai.tool.name": "Bash",
             "gen_ai.tool.call.id": "toolu_01SYNTHETIC0002",
             "error.type": "ToolError"})},
        {"traceId": HOOK_TRACE, "spanId": "5555555555555555",
         "parentSpanId": "1111111111111111", "name": "tool.exec",
         "startTimeUnixNano": 1764890508200000000, "endTimeUnixNano": 1764890508300000000,
         "status": "cancelled",
         "attributes": _hook_attrs(**{
             "gen_ai.tool.name": "Bash",
             "gen_ai.tool.call.id": "toolu_01SYNTHETIC0003",
             "error.type": "Cancelled"})},
    ]


def hook_log_raw(spans=None):
    return json.dumps(
        hook_log_spans() if spans is None else spans, sort_keys=True,
    ).encode("utf-8")


class LiveHookLogBridgeTests(unittest.TestCase):
    def setUp(self):
        self.conn = ledger.open_ledger(":memory:")

    def tearDown(self):
        self.conn.close()

    def assert_refused(self, spans, message=None):
        with patch.object(bridge, "_deliver_document") as send, \
                patch.object(bridge, "import_bytes", wraps=bridge.import_bytes) as imported:
            with self.assertRaises(BridgeError) as caught:
                deliver_snapshot(
                    self.conn, hook_log_raw(spans), "claude-code",
                    "http://127.0.0.1:8765", "fake-token", live=True,
                )
        send.assert_not_called()
        imported.assert_not_called()
        self.assertEqual(ledger.counts(self.conn)["imports"], 0)
        text = str(caught.exception)
        if message is not None:
            self.assertIn(message, text)
        return text

    def test_hook_log_array_passes_gate_and_validation(self):
        raw = hook_log_raw()
        kind, parsed, documents, _norm = bridge._parse_source_snapshot(
            raw, "claude-code", live=False, strict=True
        )
        self.assertEqual(kind, "spans")
        bridge._check_live_claude_code_spans(kind, parsed)
        self.assertTrue(documents)
        for document in documents:
            bridge.validate_artifact(
                document, canonical_bytes(document),
                bridge.ImportSettings().max_bytes_per_import,
            )
            self.assertEqual(document["run"]["metadata"]["producer"], "claude-code")
            self.assertFalse(bridge._carries_synthetic_marker(document))

    def test_hook_log_array_delivered_live(self):
        with patch.object(bridge, "_deliver_document", return_value=CC_RESULT) as send:
            result = deliver_snapshot(
                self.conn, hook_log_raw(), "claude-code",
                "http://127.0.0.1:8765", "fake-token", live=True,
            )
        self.assertEqual(send.call_count, 1)
        self.assertEqual(result["mode"], "live")
        self.assertEqual(ledger.counts(self.conn)["imports"], 1)

    def assert_copilot_refused(self, raw):
        with patch.object(bridge, "_deliver_document") as send,                 patch.object(bridge, "import_bytes", wraps=bridge.import_bytes) as imported:
            with self.assertRaises(BridgeError) as caught:
                deliver_snapshot(
                    self.conn, raw, "copilot",
                    "http://127.0.0.1:8765", "fake-token", live=True,
                )
        send.assert_not_called()
        imported.assert_not_called()
        self.assertEqual(ledger.counts(self.conn)["imports"], 0)
        return str(caught.exception)

    def test_hook_log_refused_for_copilot_producer_live(self):
        text = self.assert_copilot_refused(hook_log_raw())
        self.assertIn("producer claude-code", text)

    def test_hook_log_span_among_others_refused_for_copilot_live(self):
        canary = "CANARY-VAL-6c2d"
        for position in (0, 1, -1):
            with self.subTest(position=position):
                spans = hook_log_spans()
                for span in spans:
                    span["attributes"]["observation.source"] = canary
                spans[position]["attributes"]["observation.source"] = "hook-log"
                text = self.assert_copilot_refused(hook_log_raw(spans))
                self.assertNotIn(canary, text)

    def test_hook_log_jsonl_refused_for_copilot_live(self):
        raw = b"\n".join(
            json.dumps(span, sort_keys=True).encode("utf-8") for span in hook_log_spans()
        )
        self.assert_copilot_refused(raw)

    # HOOKLOG-SEC-3-1: the JSONL parse decodes with errors="replace", so the
    # producer gate must decode the same way. One invalid byte anywhere in a
    # JSONL snapshot must not let a hook-log span through under copilot.
    def assert_invalid_byte_refused(self, raw):
        text = self.assert_copilot_refused(raw)
        self.assertIn("hook-log spans are accepted only with producer claude-code", text)

    def test_hook_log_jsonl_with_leading_invalid_byte_refused_for_copilot_live(self):
        line = json.dumps(hook_log_spans()[0], sort_keys=True).encode("utf-8")
        self.assert_invalid_byte_refused(b"\xff\n" + line)

    def test_hook_log_jsonl_with_invalid_byte_in_the_hook_log_line_refused_for_copilot_live(self):
        span = hook_log_spans()[0]
        span["attributes"]["note.dropped"] = "MARK"
        line = json.dumps(span, sort_keys=True).encode("utf-8")
        self.assertEqual(line.count(b"MARK"), 1)
        self.assert_invalid_byte_refused(line.replace(b"MARK", b"a\xffb"))

    def test_hook_log_jsonl_with_invalid_byte_after_the_hook_log_line_refused_for_copilot_live(self):
        line = json.dumps(hook_log_spans()[0], sort_keys=True).encode("utf-8")
        self.assert_invalid_byte_refused(line + b"\n\xff\n")

    def test_hook_log_jsonl_with_crlf_and_invalid_byte_refused_for_copilot_live(self):
        line = json.dumps(hook_log_spans()[0], sort_keys=True).encode("utf-8")
        self.assert_invalid_byte_refused(b"\xff\r\n" + line + b"\r\n")

    def test_copilot_jsonl_with_invalid_byte_and_no_hook_log_source_not_refused_by_the_gate(self):
        spans = hook_log_spans()
        for span in spans:
            span["attributes"]["observation.source"] = "otel-export"
        raw = b"\xff\n" + b"\n".join(
            json.dumps(span, sort_keys=True).encode("utf-8") for span in spans
        )
        self.assertFalse(bridge._carries_hook_log_source(raw))
        with patch.object(bridge, "_deliver_document", return_value=CC_RESULT) as send:
            deliver_snapshot(
                self.conn, raw, "copilot",
                "http://127.0.0.1:8765", "fake-token", live=True,
            )
        self.assertEqual(send.call_count, 1)

    # HOOKLOG-TST-5-1: the gate and the JSONL parse must decode the same way.
    # Mutants (each in a temp copy): M1 `errors="ignore"` in the parse, M2 in
    # the shared helper, M3 in the gate.
    @staticmethod
    def jsonl(*spans):
        return b"\n".join(json.dumps(span, sort_keys=True).encode("utf-8") for span in spans)

    def test_the_helper_keeps_a_replacement_character_for_an_invalid_byte(self):
        self.assertEqual(bridge._decode_jsonl_snapshot(b"a\xffb"), "a�b")
        self.assertEqual(bridge._decode_jsonl_snapshot(b"hook-\xfflog"), "hook-�log")
        self.assertNotEqual(bridge._decode_jsonl_snapshot(b"hook-\xfflog"), "hook-log")

    def test_an_invalid_byte_inside_the_source_value_is_not_read_as_hook_log(self):
        raw = self.jsonl(hook_log_spans()[0]).replace(b'"hook-log"', b'"hook-\xfflog"')
        self.assertIn(b"hook-\xfflog", raw)
        self.assertFalse(bridge._carries_hook_log_source(raw))
        with patch.object(bridge, "_deliver_document") as send, \
                patch.object(bridge, "import_bytes", wraps=bridge.import_bytes) as imported:
            with self.assertRaises(BridgeError) as caught:
                deliver_snapshot(
                    self.conn, raw, "copilot",
                    "http://127.0.0.1:8765", "fake-token", live=True,
                )
        send.assert_not_called()
        imported.assert_not_called()
        self.assertEqual(ledger.counts(self.conn)["imports"], 0)
        # The parse refuses it as malformed metadata; the gate did not fire.
        self.assertNotIn("hook-log spans are accepted only", str(caught.exception))

    def parse_says_hook_log(self, raw):
        """True if the JSONL parse reads a span whose observation.source is "hook-log".

        Span validation and mapping are stubbed so the answer depends only on
        how the parse decoded the bytes, not on whether the rest of the span
        would later be refused.
        """
        with patch.object(bridge, "_validate_flat_spans"), \
                patch.object(bridge, "map_spans",
                             return_value={"documents": [], "dropped": []}):
            kind, parsed, _docs, _norm = bridge._parse_source_snapshot(
                raw, "claude-code", live=False, strict=False)
        spans = parsed[0] if kind == "jsonl" else [parsed]
        return any(isinstance(span, dict)
                   and isinstance(span.get("attributes"), dict)
                   and span["attributes"].get("observation.source") == "hook-log"
                   for span in spans)

    def test_jsonl_blank_lines_are_not_counted_as_unreadable(self):
        spans = hook_log_spans()[:2]
        raw = self.jsonl(spans[0]) + b"\n\n \t \n" + self.jsonl(spans[1])
        with patch.object(bridge, "_validate_flat_spans"), patch.object(bridge, "map_spans", return_value={"documents": [], "dropped": []}):
            kind, parsed, _, normalization = bridge._parse_source_snapshot(raw, "claude-code", live=False, strict=False)
        self.assertEqual(kind, "jsonl")
        self.assertEqual(parsed[0], spans)
        self.assertEqual((parsed[1], normalization["unreadable_lines"]), (0, 0))

    def test_the_gate_and_the_parse_agree_on_every_byte_variant(self):
        root = hook_log_spans()[0]
        child = hook_log_spans()[1]
        line = self.jsonl(root)
        marked = dict(root, attributes=dict(root["attributes"], **{"turn.id": "MARK"}))
        bad_source = line.replace(b'"hook-log"', b'"hook-\xfflog"')
        other = dict(child, attributes=dict(child["attributes"]))
        other["attributes"]["observation.source"] = "otel-export"
        cases = {
            "clean": (line, True),
            "invalid byte in the source value": (bad_source, False),
            "invalid byte in another value":
                (self.jsonl(marked).replace(b"MARK", b"a\xffb"), True),
            "invalid byte before the line": (b"\xff\n" + line, True),
            "invalid byte after the line": (line + b"\n\xff\n", True),
            "invalid byte on its own line between spans":
                (line + b"\n\xff\n" + self.jsonl(child), True),
            "CRLF and an invalid byte": (b"\xff\r\n" + line + b"\r\n", True),
            "CRLF with the invalid byte in the source value":
                (bad_source + b"\r\n", False),
            "good line next to a bad-source line":
                (line + b"\n" + bad_source, True),
            "bad-source line next to another source":
                (self.jsonl(other) + b"\n" + bad_source, False),
            # HOOKLOG-TST-6-1: a blank line is skipped, never the end of input.
            "blank line first": (b"\n" + line, True),
            "blank line between another source and hook-log":
                (self.jsonl(other) + b"\n\n" + line, True),
            "whitespace-only line between another source and hook-log":
                (self.jsonl(other) + b"\n \t \n" + line, True),
            "CRLF blank line between another source and hook-log":
                (self.jsonl(other) + b"\r\n\r\n" + line + b"\r\n", True),
            "blank line then bad-source line":
                (self.jsonl(other) + b"\n\n" + bad_source, False),
            # HOOKLOG-TST-6b-1: each line is stripped by str.strip() in both the
            # gate and the parse. JSON tolerates only space, tab, CR and LF, so
            # NBSP and \x1f tell a real strip from a no-op. The whole-text
            # json.loads fails on all three, so the per-line path is the one used.
            # Mutants: R14d (gate strip), R14d-parse (parse strip), R14d-both.
            "NBSP-suffixed hook-log line": (line + "\u00a0".encode("utf-8"), True),
            "NBSP-prefixed hook-log line": (b"\xc2\xa0" + line, True),
            "x1f-prefixed hook-log line": (b"\x1f" + line, True),
            "NBSP-prefixed hook-log line after another source":
                (self.jsonl(other) + b"\n\xc2\xa0" + line, True),
        }
        for name, (raw, expected) in cases.items():
            with self.subTest(case=name):
                gate = bridge._carries_hook_log_source(raw)
                parse = self.parse_says_hook_log(raw)
                self.assertEqual(gate, parse)
                self.assertEqual(gate, expected)

    def test_gate_decodes_normalized_suffixed_line(self):
        line = self.jsonl(hook_log_spans()[0])
        raw = line + "\u00a0".encode("utf-8")
        real_loads = json.loads
        with patch.object(bridge.json, "loads", wraps=real_loads) as loads:
            self.assertTrue(bridge._carries_hook_log_source(raw))
        self.assertEqual(loads.call_args_list[-1].args[0], line.decode("utf-8"))

    # HOOKLOG-TST-6-1: the gate skips blank lines (it must not stop at one).
    # Mutant R14: `continue` to `break` on the blank-line skip in the gate.
    def test_hook_log_line_after_a_blank_line_refused_for_copilot_live(self):
        other = hook_log_spans()[1]
        other["attributes"]["observation.source"] = "otel-export"
        first = self.jsonl(other)
        rest = self.jsonl(*hook_log_spans()[:2])
        for name, blank in (
            ("empty line", b"\n\n"),
            ("whitespace-only line", b"\n \t \n"),
            ("CRLF blank line", b"\r\n\r\n"),
            ("several blank lines", b"\n\n\n \n\n"),
        ):
            with self.subTest(blank=name):
                self.assertTrue(bridge._carries_hook_log_source(first + blank + rest))
                text = self.assert_copilot_refused(first + blank + rest)
                self.assertIn("hook-log spans are accepted only with producer claude-code", text)

    def test_hook_log_otlp_attribute_refused_for_copilot_live(self):
        spans = []
        for span in hook_log_spans():
            attrs = [{"key": k, "value": {"stringValue": v}}
                     for k, v in span["attributes"].items()]
            spans.append({"traceId": span["traceId"], "spanId": span["spanId"],
                          "name": span["name"], "attributes": attrs})
        payload = {"resourceSpans": [{"resource": {"attributes": []},
                                      "scopeSpans": [{"spans": spans}]}]}
        self.assert_copilot_refused(json.dumps(payload).encode("utf-8"))

    def test_copilot_live_without_hook_log_source_is_not_refused_by_the_gate(self):
        # Copilot snapshots that carry no hook-log span keep working as before.
        spans = hook_log_spans()
        for span in spans:
            span["attributes"]["observation.source"] = "otel-export"
        with patch.object(bridge, "_deliver_document", return_value=CC_RESULT) as send:
            deliver_snapshot(
                self.conn, hook_log_raw(spans), "copilot",
                "http://127.0.0.1:8765", "fake-token", live=True,
            )
        self.assertEqual(send.call_count, 1)

    def test_hook_log_llm_call_refused(self):
        spans = hook_log_spans()
        spans[1]["name"] = "llm.call"
        self.assert_refused(spans, message="span name is not one the adapter emits")

    def test_hook_log_hook_exec_refused(self):
        spans = hook_log_spans()
        spans[1]["name"] = "hook.exec"
        self.assert_refused(spans, message="span name is not one the adapter emits")

    def test_hook_log_otel_only_attribute_keys_refused(self):
        for key, value in (
            ("gen_ai.usage.input_tokens", 5),
            ("gen_ai.usage.output_tokens", 5),
            ("gen_ai.usage.cache_read.input_tokens", 5),
            ("gen_ai.usage.cache_creation.input_tokens", 5),
            ("gen_ai.request.model", "CANARY-MODEL-7a3f"),
            ("fleet.span", "x"),
            ("fleet.trace", "x"),
        ):
            with self.subTest(key=key):
                spans = hook_log_spans()
                spans[0]["attributes"][key] = value
                text = self.assert_refused(
                    spans, message="attribute the adapter never emits"
                )
                self.assertNotIn(key, text)
                self.assertNotIn("CANARY-MODEL-7a3f", text)

    def test_hook_log_extra_span_field_refused(self):
        spans = hook_log_spans()
        spans[1]["kind"] = 1
        self.assert_refused(spans, message="field the adapter never emits")

    def test_mixed_sources_refused(self):
        mixed = hook_log_spans() + claude_code_spans()
        self.assert_refused(mixed, message="mixed sources")
        reverse = claude_code_spans() + hook_log_spans()
        self.assert_refused(reverse, message="mixed sources")

    def test_unknown_or_missing_source_refused(self):
        # Safe-looking unknown values reach the gate. Empty, non-string and
        # missing values are refused earlier by the general parse checks.
        for source in ("hook-logs", "hook", "CANARY-SRC-8c1d"):
            with self.subTest(source=source):
                spans = hook_log_spans()
                spans[1]["attributes"]["observation.source"] = source
                text = self.assert_refused(
                    spans, message="observation.source otel-export or hook-log"
                )
                if source.startswith("CANARY"):
                    self.assertNotIn(source, text)
        for source in ("", None, 7):
            with self.subTest(source=source):
                spans = hook_log_spans()
                spans[1]["attributes"]["observation.source"] = source
                self.assert_refused(spans)
        spans = hook_log_spans()
        spans[1]["attributes"].pop("observation.source")
        self.assert_refused(spans)

    def test_wrong_agent_name_refused(self):
        spans = hook_log_spans()
        spans[0]["attributes"]["agent.name"] = "CANARY-AGENT-2b9e"
        text = self.assert_refused(spans)
        self.assertNotIn("CANARY-AGENT-2b9e", text)

    def test_refusal_messages_do_not_echo_values(self):
        canary = "CANARY-VAL-4e6a"
        cases = []
        spans = hook_log_spans()
        spans[1]["name"] = canary
        cases.append(spans)
        spans = hook_log_spans()
        spans[1]["attributes"][canary] = canary
        cases.append(spans)
        spans = hook_log_spans()
        spans[1][canary] = canary
        cases.append(spans)
        spans = hook_log_spans()
        spans[1]["attributes"]["observation.source"] = canary
        cases.append(spans)
        for index, spans in enumerate(cases):
            with self.subTest(case=index):
                self.assertNotIn(canary, self.assert_refused(spans))

    def test_refusal_hint_names_both_converters(self):
        with self.assertRaises(BridgeError) as caught:
            bridge._check_live_claude_code_spans("otlp", [])
        text = str(caught.exception)
        self.assertIn("python -m claude_code_plugin convert", text)
        self.assertIn("python -m claude_hook_log convert", text)

    def test_hook_log_constants_pinned(self):
        self.assertEqual(
            bridge.LIVE_CLAUDE_CODE_SOURCES, frozenset({"otel-export", "hook-log"})
        )
        self.assertEqual(
            bridge.LIVE_HOOK_LOG_SPAN_NAMES, frozenset({"agent.run", "tool.exec"})
        )
        self.assertEqual(
            bridge.LIVE_HOOK_LOG_ATTRIBUTE_KEYS,
            frozenset({
                "agent.name", "agent.role", "session.id", "turn.id",
                "observation.source", "observation.completeness",
                "gen_ai.tool.name", "gen_ai.tool.call.id", "error.type",
            }),
        )
        self.assertLessEqual(
            bridge.LIVE_HOOK_LOG_SPAN_NAMES, bridge.LIVE_CLAUDE_CODE_SPAN_NAMES
        )
        self.assertLessEqual(
            bridge.LIVE_HOOK_LOG_ATTRIBUTE_KEYS, bridge.LIVE_CLAUDE_CODE_ATTRIBUTE_KEYS
        )


if __name__ == "__main__":
    unittest.main()
