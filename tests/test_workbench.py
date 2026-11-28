from copy import deepcopy
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from assurance_workbench.assessment import assess, replay_source_loss
from assurance_workbench.cli import main
from assurance_workbench.evidence import EvidenceError, parse_case, read_case


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
FULL = EXAMPLES / "gateway.json"
PARTIAL = EXAMPLES / "gateway-missing-span.json"


def payload():
    return json.loads(FULL.read_text(encoding="utf-8"))


def statuses(report):
    return {claim["id"]: claim["status"] for claim in report["claims"]}


class HandoverTests(unittest.TestCase):
    def test_full_handover(self):
        result = assess(read_case(FULL))
        self.assertEqual(statuses(result), {
            "approval_accepted": "supported",
            "enqueue_committed": "supported",
            "reply_delivered": "refuted",
        })
        self.assertEqual(result["retry"]["decision"], "keep_enqueue")
        self.assertEqual(result["claims"][1]["support"], ["receipt-2"])
        self.assertEqual(result["claims"][2]["refute"], ["host-4"])

    def test_missing_span_preserves_receipt_decision(self):
        result = assess(read_case(PARTIAL))
        self.assertEqual(statuses(result)["reply_delivered"], "unresolved")
        self.assertEqual(result["retry"]["decision"], "keep_enqueue")
        self.assertIn("caller acknowledgement", result["claims"][2]["next_check"])

    def test_missing_fixture_matches_host_omission(self):
        projected = assess(read_case(FULL), frozenset({"host"}))
        self.assertEqual({**projected, "withheld": []}, assess(read_case(PARTIAL)))

    def test_missing_receipt_keeps_retry_on_hold(self):
        result = assess(read_case(FULL), frozenset({"target"}))
        self.assertEqual(statuses(result)["enqueue_committed"], "unresolved")
        self.assertEqual(result["retry"]["decision"], "hold")

    def test_gateway_result_cannot_settle_other_claims(self):
        data = payload()
        gateway = data["observations"][2]
        data["observations"] = [gateway]
        for outcome in ("succeeded", "execution_failed", "execution_uncertain"):
            with self.subTest(outcome=outcome):
                gateway["outcome"] = outcome
                result = assess(parse_case(data))
                self.assertEqual(set(statuses(result).values()), {"unresolved"})
                self.assertEqual(result["retry"]["decision"], "hold")

    def test_gateway_error_and_committed_receipt_can_coexist(self):
        data = payload()
        data["observations"][2]["outcome"] = "execution_failed"
        result = assess(parse_case(data))
        self.assertEqual(result["retry"]["decision"], "keep_enqueue")
        self.assertEqual(result["gateway_status"][0]["outcome"], "execution_failed")

    def test_rollback_calls_for_review(self):
        data = payload()
        data["observations"][1]["outcome"] = "rolled_back"
        result = assess(parse_case(data))
        self.assertEqual(statuses(result)["enqueue_committed"], "refuted")
        self.assertEqual(result["retry"]["decision"], "review_retry")
        self.assertIn("fresh approval", result["retry"]["guidance"])

    def test_conflicting_receipts_hold_retry(self):
        data = payload()
        data["observations"].append({
            "id": "rollback-5", "scope": data["scope"], "source": "target", "outcome": "rolled_back",
        })
        result = assess(parse_case(data))
        self.assertEqual(statuses(result)["enqueue_committed"], "conflicted")
        self.assertEqual(result["retry"]["decision"], "hold")
        self.assertEqual(result["claims"][1]["support"], ["receipt-2"])
        self.assertEqual(result["claims"][1]["refute"], ["rollback-5"])

    def test_conflicting_delivery_does_not_change_retry_guidance(self):
        data = payload()
        data["observations"].append({
            "id": "reply-5", "scope": data["scope"], "source": "host", "outcome": "delivered",
        })
        result = assess(parse_case(data))
        self.assertEqual(statuses(result)["reply_delivered"], "conflicted")
        self.assertEqual(result["retry"]["decision"], "keep_enqueue")

    def test_each_scope_field_prevents_a_cross_request_join(self):
        for field in ("system", "revision", "environment", "request"):
            with self.subTest(field=field):
                data = payload()
                data["observations"][1]["scope"][field] = "different"
                result = assess(parse_case(data))
                self.assertEqual(result["out_of_scope"], 1)
                self.assertEqual(result["retry"]["decision"], "hold")
                self.assertNotIn("receipt-2", json.dumps(result))

    def test_replay_separates_delivery_from_retry(self):
        runs = replay_source_loss(read_case(FULL))["source_loss"]
        by_source = {run["source"]: run for run in runs}
        self.assertEqual(by_source["gateway"]["claim_changes"], [])
        self.assertEqual(by_source["approval"]["claim_changes"], [{
            "claim": "approval_accepted", "from": "supported", "to": "unresolved",
        }])
        self.assertEqual(by_source["host"]["retry_after"], "keep_enqueue")
        self.assertEqual(by_source["host"]["claim_changes"], [{
            "claim": "reply_delivered", "from": "refuted", "to": "unresolved",
        }])
        self.assertEqual(by_source["target"]["retry_after"], "hold")
        self.assertEqual(by_source["target"]["claim_changes"], [{
            "claim": "enqueue_committed", "from": "supported", "to": "unresolved",
        }])

    def test_empty_observations_leave_all_claims_unresolved(self):
        data = payload()
        data["observations"] = []
        case = parse_case(data)
        self.assertEqual(set(statuses(assess(case)).values()), {"unresolved"})
        self.assertEqual(replay_source_loss(case)["source_loss"], [])

    def test_result_is_independent_of_record_order(self):
        data = payload()
        data["observations"].reverse()
        self.assertEqual(replay_source_loss(parse_case(data)), replay_source_loss(read_case(FULL)))

    def test_unknown_withholding_is_an_error(self):
        with self.assertRaises(EvidenceError):
            assess(read_case(FULL), frozenset({"unknown"}))


class InputTests(unittest.TestCase):
    def test_rejects_unknown_fields_and_unexpected_types(self):
        changes = (
            lambda item: item.update(schema_version=True),
            lambda item: item.update(schema_version=2),
            lambda item: item.update(observations={}),
            lambda item: item["scope"].update(request="bad|identifier"),
            lambda item: item["observations"][0].update(source=[]),
            lambda item: item["observations"][0].update(source="foreign"),
            lambda item: item["observations"][0].update(outcome="succeeded"),
            lambda item: item["observations"][0].update(outcome=None),
            lambda item: item["observations"][0].update(payload="tool contents"),
            lambda item: item["observations"].append(deepcopy(item["observations"][0])),
        )
        for index, change in enumerate(changes):
            with self.subTest(index=index):
                data = payload()
                change(data)
                with self.assertRaises(EvidenceError):
                    parse_case(data)

    def test_refuses_duplicate_json_fields(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate.json"
            path.write_text('{"schema_version": 1, "schema_version": 2}', encoding="utf-8")
            with self.assertRaisesRegex(EvidenceError, "duplicate field"):
                read_case(path)

    def test_refuses_oversized_case(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "oversized.json"
            path.write_bytes(b" " * 1_048_577)
            with self.assertRaisesRegex(EvidenceError, "1 MiB"):
                read_case(path)

    def test_bad_json_returns_usage_error(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.json"
            path.write_text("{broken", encoding="utf-8")
            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                result = main(["assess", str(path)])
            self.assertEqual(result, 2)
            self.assertEqual(stdout.getvalue(), "")
            self.assertIn("valid JSON", stderr.getvalue())

    def test_large_integer_in_invalid_input_is_a_usage_error(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "invalid-version.json"
            path.write_text('{"schema_version":' + "7" * 5_000 + "}", encoding="utf-8")
            with redirect_stderr(StringIO()):
                self.assertEqual(main(["assess", str(path)]), 2)

    def test_markdown_and_json_cli(self):
        stdout = StringIO()
        with redirect_stdout(stdout):
            result = main(["assess", str(FULL)])
        self.assertEqual(result, 0)
        self.assertIn("| Host handed the reply to the caller | refuted |", stdout.getvalue())
        stdout = StringIO()
        with redirect_stdout(stdout):
            result = main(["assess", str(FULL), "--without", "target", "--format", "json"])
        self.assertEqual(result, 0)
        self.assertEqual(json.loads(stdout.getvalue())["retry"]["decision"], "hold")
