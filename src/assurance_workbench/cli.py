"""Read an assessment or replay the loss of one source at a time."""

import argparse
import json
from pathlib import Path
import sys

from .assessment import assess, replay_source_loss
from .evidence import EvidenceError, SOURCE_VALUES, read_case


def _markdown(report: dict) -> str:
    scope = report["scope"]
    lines = [
        f"# Handover for `{scope['request']}`",
        "",
        f"System: `{scope['system']}` at `{scope['revision']}` (`{scope['environment']}`).",
    ]
    if report.get("reply_id"):
        lines.append(f"Reply: `{report['reply_id']}`.")
    lines.extend([
        "",
        f"Retry: {report['retry']['guidance']}",
        "",
        "| Claim | Status | Observation IDs |",
        "| --- | --- | --- |",
    ])
    for claim in report["claims"]:
        records = ", ".join(f"`{item}`" for item in claim["support"] + claim["refute"])
        lines.append(f"| {claim['claim']} | {claim['status']} | {records or 'None'} |")
    if report["gateway_status"]:
        states = ", ".join(f"`{entry['outcome']}` (`{entry['id']}`)"
                           for entry in report["gateway_status"])
        lines.extend(["", f"Gateway result: {states}."])
    for claim in report["claims"]:
        if claim["next_check"]:
            lines.extend(["", claim["next_check"]])
    if report["withheld"]:
        lines.extend(["", "Sources omitted: " + ", ".join(report["withheld"]) + "."])
    if report["out_of_scope"]:
        lines.extend(["", f"Observations from other scopes: {report['out_of_scope']}."])
    if report.get("other_reply"):
        lines.extend(["", f"Observations for a different reply: {report['other_reply']}."])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    assessment = commands.add_parser("assess", help="Prepare a handover for one tool request")
    assessment.add_argument("case", type=Path)
    assessment.add_argument("--format", choices=("markdown", "json"), default="markdown")
    assessment.add_argument("--without", choices=sorted(SOURCE_VALUES), action="append", default=[])
    replay = commands.add_parser("replay", help="Compare the handover with one source removed")
    replay.add_argument("case", type=Path)
    args = parser.parse_args(argv)
    try:
        case = read_case(args.case)
        if args.command == "replay":
            print(json.dumps(replay_source_loss(case), indent=2))
        else:
            report = assess(case, frozenset(args.without))
            print(_markdown(report) if args.format == "markdown" else json.dumps(report, indent=2))
    except (OSError, EvidenceError) as error:
        print(f"assurance-workbench: {error}", file=sys.stderr)
        return 2
    return 0
