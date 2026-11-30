from copy import deepcopy
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from examples.caller_ack import run
from assurance_workbench.assessment import assess, replay_source_loss
from assurance_workbench.cli import main
from assurance_workbench.evidence import EvidenceError, parse_case


def claims(report):
    return {claim["id"]: claim for claim in report["claims"]}


class CallerAcknowledgementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.full = run("full")

    def test_caller_reads_reply_and_acknowledges_it_over_local_socket(self):
        result = assess(parse_case(self.full))
        self.assertEqual(result["ruleset"], "enqueue-handover-v2")
        self.assertEqual(result["reply_id"], self.full["reply_id"])
        self.assertEqual(claims(result)["caller_received"]["status"], "supported")
        self.assertEqual(claims(result)["caller_received"]["support"], ["caller-ack"])
        self.assertIsNone(claims(result)["caller_received"]["next_check"])
        self.assertEqual(claims(result)["reply_delivered"]["claim"], "Host handed the reply to transport")
        self.assertEqual(result["retry"], {
            "decision": "keep_enqueue", "guidance": "Keep the existing job.",
        })

    def test_missing_receipt_holds_retry_even_when_the_caller_acknowledged(self):
        result = assess(parse_case(run("missing-receipt")))
        self.assertEqual(claims(result)["caller_received"]["status"], "supported")
        self.assertEqual(claims(result)["enqueue_committed"]["status"], "unresolved")
        self.assertIn("transaction receipt", claims(result)["enqueue_committed"]["next_check"])
        self.assertEqual(result["retry"]["decision"], "hold")

    def test_host_and_caller_disagreement_keeps_both_record_ids(self):
        result = assess(parse_case(run("conflicting-delivery")))
        delivery = claims(result)["caller_received"]
        self.assertEqual(delivery["status"], "conflicted")
        self.assertEqual(delivery["support"], ["caller-ack"])
        self.assertEqual(delivery["refute"], ["host-interruption"])
        self.assertIn("Reconcile", delivery["next_check"])
        self.assertEqual(result["retry"]["decision"], "keep_enqueue")
        self.assertEqual(result["retry"]["guidance"], "Keep the existing job.")

    def test_conflicting_target_records_hold_retry(self):
        result = assess(parse_case(run("conflicting-target")))
        enqueue = claims(result)["enqueue_committed"]
        self.assertEqual(enqueue["status"], "conflicted")
        self.assertEqual(enqueue["support"], ["target-receipt"])
        self.assertEqual(enqueue["refute"], ["target-rollback"])
        self.assertEqual(claims(result)["caller_received"]["status"], "supported")
        self.assertEqual(result["retry"]["decision"], "hold")

    def test_missing_receipt_and_disagreement_can_coexist(self):
        result = assess(parse_case(run("conflicting-delivery")), frozenset({"target"}))
        self.assertEqual(claims(result)["caller_received"]["status"], "conflicted")
        self.assertEqual(claims(result)["enqueue_committed"]["status"], "unresolved")
        self.assertEqual(result["retry"]["decision"], "hold")

    def test_wrong_reply_acknowledgement_cannot_create_a_conflict(self):
        data = run("conflicting-delivery")
        data["observations"][1]["reply_id"] = "reply-for-another-attempt"
        result = assess(parse_case(data))
        self.assertEqual(result["other_reply"], 1)
        self.assertNotIn("caller-ack", json.dumps(result))
        self.assertEqual(claims(result)["caller_received"]["status"], "refuted")
        replay = replay_source_loss(parse_case(data))
        self.assertNotIn("caller", {item["source"] for item in replay["source_loss"]})

    def test_other_request_acknowledgement_is_excluded_even_with_a_matching_reply_id(self):
        data = deepcopy(self.full)
        ack = data["observations"][1]
        ack["scope"] = {**ack["scope"], "request": "different-request"}
        result = assess(parse_case(data))
        self.assertEqual(result["out_of_scope"], 1)
        self.assertEqual(claims(result)["caller_received"]["status"], "unresolved")

    def test_ack_can_support_receipt_when_host_observation_is_missing(self):
        result = assess(parse_case(self.full), frozenset({"host"}))
        self.assertEqual(claims(result)["reply_delivered"]["status"], "unresolved")
        self.assertEqual(claims(result)["caller_received"]["status"], "supported")

    def test_host_handoff_alone_leaves_caller_receipt_unresolved(self):
        result = assess(parse_case(self.full), frozenset({"caller"}))
        self.assertEqual(result["retry"]["decision"], "keep_enqueue")
        self.assertEqual(result["retry"]["guidance"], "Keep the existing job.")
        self.assertEqual(claims(result)["reply_delivered"]["status"], "supported")
        self.assertEqual(claims(result)["caller_received"]["status"], "unresolved")
        self.assertEqual(
            claims(result)["caller_received"]["next_check"],
            "Check for a caller acknowledgement for this reply ID.",
        )

    def test_missing_host_record_points_to_host_when_acknowledgement_is_present(self):
        result = assess(parse_case(run("conflicting-target")), frozenset({"host"}))
        by_claim = claims(result)
        self.assertEqual(result["retry"]["decision"], "hold")
        self.assertEqual(by_claim["enqueue_committed"]["status"], "conflicted")
        self.assertEqual(by_claim["caller_received"]["status"], "supported")
        self.assertIsNone(by_claim["caller_received"]["next_check"])
        self.assertEqual(
            by_claim["reply_delivered"]["next_check"],
            "Check the host handoff record for this reply ID.",
        )

    def test_conflicting_host_records_cannot_settle_caller_receipt_on_their_own(self):
        data = deepcopy(self.full)
        delivered = data["observations"][0]
        data["observations"] = [delivered, {
            **delivered, "id": "host-interruption", "outcome": "interrupted",
        }]
        result = assess(parse_case(data))
        self.assertEqual(claims(result)["reply_delivered"]["status"], "conflicted")
        self.assertEqual(claims(result)["caller_received"]["status"], "unresolved")
        self.assertIn("Reconcile", claims(result)["caller_received"]["next_check"])

    def test_removing_each_source_changes_only_the_relevant_question(self):
        report = replay_source_loss(parse_case(self.full))
        by_source = {entry["source"]: entry for entry in report["source_loss"]}
        self.assertEqual(by_source["caller"]["retry_after"], "keep_enqueue")
        self.assertEqual(by_source["caller"]["claim_changes"], [
            {"claim": "caller_received", "from": "supported", "to": "unresolved"},
        ])
        self.assertEqual(by_source["target"]["retry_after"], "hold")
        self.assertEqual(by_source["target"]["claim_changes"], [
            {"claim": "enqueue_committed", "from": "supported", "to": "unresolved"},
        ])

    def test_rejects_unbound_reply_observations(self):
        for field in ("host", "caller", "case"):
            with self.subTest(field=field):
                data = deepcopy(self.full)
                record = (
                    data if field == "case"
                    else next(item for item in data["observations"] if item["source"] == field)
                )
                del record["reply_id"]
                with self.assertRaises(EvidenceError):
                    parse_case(data)

    def test_version_one_cannot_implicitly_accept_caller_acknowledgement(self):
        data = deepcopy(self.full)
        data["schema_version"] = 1
        del data["reply_id"]
        for record in data["observations"]:
            record.pop("reply_id", None)
        with self.assertRaisesRegex(EvidenceError, "caller observations require version 2"):
            parse_case(data)

    def test_markdown_contains_reply_id_and_the_conflicting_observations(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "case.json"
            data = run("conflicting-delivery")
            path.write_text(json.dumps(data), encoding="utf-8")
            stdout = StringIO()
            with redirect_stdout(stdout):
                self.assertEqual(main(["assess", str(path)]), 0)
            self.assertIn(f"Reply: `{data['reply_id']}`.", stdout.getvalue())
            self.assertIn(
                "| Caller received this reply | conflicted | `caller-ack`, `host-interruption` |",
                stdout.getvalue(),
            )
