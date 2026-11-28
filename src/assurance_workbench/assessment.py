"""Keep approval, queue state, and caller delivery separate in a handover."""

from dataclasses import asdict, dataclass

from .evidence import Case, EvidenceError, Observation, SOURCE_VALUES


RULESET = "enqueue-handover-v1"


@dataclass(frozen=True)
class Claim:
    id: str
    text: str
    source: str
    positive: str
    next_check: str


CLAIMS = (
    Claim("approval_accepted", "Gateway accepted approval", "approval", "accepted",
          "Check the Gateway approval record for this request."),
    Claim("enqueue_committed", "Enqueue committed", "target", "committed",
          "Look up the transaction receipt or a definitive rollback record."),
    Claim("reply_delivered", "Host handed the reply to the caller", "host", "delivered",
          "Check the host delivery record or a caller acknowledgement."),
)

RETRY = {
    "supported": ("keep_enqueue", "Keep the existing enqueue; investigate delivery separately."),
    "refuted": ("review_retry", "Check retry safeguards and seek a fresh approval before resubmitting."),
    "unresolved": ("hold", "Hold the retry while the transaction outcome is unresolved."),
    "conflicted": ("hold", "Hold the retry and reconcile the target records."),
}


def _evaluate_claim(claim: Claim, observations: tuple[Observation, ...]) -> dict:
    matching = [record for record in observations if record.source == claim.source]
    support = [record.id for record in matching if record.outcome == claim.positive]
    refute = [record.id for record in matching if record.outcome != claim.positive]
    if support and refute:
        status = "conflicted"
    elif support:
        status = "supported"
    elif refute:
        status = "refuted"
    else:
        status = "unresolved"
    return {
        "id": claim.id,
        "claim": claim.text,
        "source": claim.source,
        "status": status,
        "support": support,
        "refute": refute,
        "next_check": claim.next_check if status in {"unresolved", "conflicted"} else None,
    }


def _assess(observations: tuple[Observation, ...]) -> dict:
    claims = [_evaluate_claim(claim, observations) for claim in CLAIMS]
    enqueue = next(result for result in claims if result["id"] == "enqueue_committed")
    decision, guidance = RETRY[enqueue["status"]]
    return {
        "claims": claims,
        "gateway_status": [
            {"id": record.id, "outcome": record.outcome}
            for record in observations if record.source == "gateway"
        ],
        "retry": {"decision": decision, "guidance": guidance},
    }


def assess(case: Case, withheld: frozenset[str] = frozenset()) -> dict:
    if withheld - SOURCE_VALUES.keys():
        raise EvidenceError("unknown observation source")
    in_scope = tuple(record for record in case.observations if record.scope == case.scope)
    observations = tuple(record for record in in_scope if record.source not in withheld)
    return {
        "ruleset": RULESET,
        "scope": asdict(case.scope),
        "out_of_scope": len(case.observations) - len(in_scope),
        "withheld": sorted(withheld),
        **_assess(observations),
    }


def replay_source_loss(case: Case) -> dict:
    baseline = assess(case)
    sources = sorted({record.source for record in case.observations if record.scope == case.scope})
    scenarios = []
    for source in sources:
        reduced = assess(case, frozenset({source}))
        changes = [
            {"claim": after["id"], "from": before["status"], "to": after["status"]}
            for before, after in zip(baseline["claims"], reduced["claims"], strict=True)
            if before["status"] != after["status"]
        ]
        scenarios.append({
            "source": source,
            "claim_changes": changes,
            "retry_before": baseline["retry"]["decision"],
            "retry_after": reduced["retry"]["decision"],
        })
    return {"baseline": baseline, "source_loss": scenarios}
