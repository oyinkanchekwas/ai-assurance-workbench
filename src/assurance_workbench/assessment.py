"""Keep approval, queue state, and caller delivery separate in a handover."""

from dataclasses import asdict, dataclass

from .evidence import Case, EvidenceError, Observation, REPLY_SOURCES, SOURCE_VALUES


RULESET = "enqueue-handover-v1"


@dataclass(frozen=True)
class Claim:
    id: str
    text: str
    source: str
    positive: str
    next_check: str


COMMON_CLAIMS = (
    Claim("approval_accepted", "Gateway accepted approval", "approval", "accepted",
          "Check the Gateway approval record for this request."),
    Claim("enqueue_committed", "Enqueue committed", "target", "committed",
          "Look up the transaction receipt or a definitive rollback record."),
)
HOST_DELIVERY = Claim(
    "reply_delivered", "Host handed the reply to the caller", "host", "delivered",
    "Check the host delivery record or a caller acknowledgement.",
)
HOST_HANDOFF = Claim(
    "reply_delivered", "Host handed the reply to transport", "host", "delivered",
    "Check the host handoff record for this reply ID.",
)

RETRY = {
    "supported": ("keep_enqueue", "Keep the existing enqueue; investigate delivery separately."),
    "refuted": ("review_retry", "Check retry safeguards and seek a fresh approval before resubmitting."),
    "unresolved": ("hold", "Hold the retry while the transaction outcome is unresolved."),
    "conflicted": ("hold", "Hold the retry and reconcile the target records."),
}


def _verdict(support: list[str], refute: list[str]) -> str:
    if support and refute:
        return "conflicted"
    if support:
        return "supported"
    if refute:
        return "refuted"
    return "unresolved"


def _evaluate_claim(claim: Claim, observations: tuple[Observation, ...]) -> dict:
    matching = [record for record in observations if record.source == claim.source]
    support = [record.id for record in matching if record.outcome == claim.positive]
    refute = [record.id for record in matching if record.outcome != claim.positive]
    status = _verdict(support, refute)
    return {
        "id": claim.id,
        "claim": claim.text,
        "source": claim.source,
        "status": status,
        "support": support,
        "refute": refute,
        "next_check": claim.next_check if status in {"unresolved", "conflicted"} else None,
    }


def _caller_receipt(observations: tuple[Observation, ...]) -> dict:
    support = [record.id for record in observations if record.source == "caller"]
    refute = [
        record.id for record in observations
        if record.source == "host" and record.outcome == "interrupted"
    ]
    # A host handoff establishes a send, so it supplies no positive caller evidence.
    host_handoff = any(
        record.source == "host" and record.outcome == "delivered" for record in observations
    )
    status = _verdict(support, refute)
    if status == "refuted" and host_handoff:
        status = "unresolved"
    follow_up = {
        "unresolved": "Check for a caller acknowledgement for this reply ID.",
        "conflicted": "Reconcile the caller acknowledgement with the host interruption for this reply ID.",
    }
    if status == "unresolved" and refute:
        follow_up["unresolved"] = "Reconcile the conflicting host handoff records for this reply ID."
    return {
        "id": "caller_received",
        "claim": "Caller received this reply",
        "sources": ["caller", "host"],
        "status": status,
        "support": support,
        "refute": refute,
        "next_check": follow_up.get(status),
    }


def _assess(observations: tuple[Observation, ...], *, reply_bound: bool) -> dict:
    host_claim = HOST_HANDOFF if reply_bound else HOST_DELIVERY
    claims = [_evaluate_claim(claim, observations) for claim in (*COMMON_CLAIMS, host_claim)]
    if reply_bound:
        claims.append(_caller_receipt(observations))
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


def _matching_observations(case: Case) -> tuple[tuple[Observation, ...], int, int]:
    in_scope = tuple(record for record in case.observations if record.scope == case.scope)
    matched = tuple(
        record for record in in_scope
        if record.source not in REPLY_SOURCES or record.reply_id == case.reply_id
    )
    return matched, len(case.observations) - len(in_scope), len(in_scope) - len(matched)


def assess(case: Case, withheld: frozenset[str] = frozenset()) -> dict:
    if withheld - SOURCE_VALUES.keys() or (case.reply_id is None and "caller" in withheld):
        raise EvidenceError("unknown observation source for this case")
    matched, out_of_scope, other_reply = _matching_observations(case)
    reply_bound = case.reply_id is not None
    observations = tuple(record for record in matched if record.source not in withheld)
    reply = {"reply_id": case.reply_id, "other_reply": other_reply} if reply_bound else {}
    return {
        "ruleset": "enqueue-handover-v2" if reply_bound else RULESET,
        "scope": asdict(case.scope),
        "out_of_scope": out_of_scope,
        "withheld": sorted(withheld),
        **reply,
        **_assess(observations, reply_bound=reply_bound),
    }


def replay_source_loss(case: Case) -> dict:
    baseline = assess(case)
    matched, _, _ = _matching_observations(case)
    sources = sorted({record.source for record in matched})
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
