# Case format

A case describes one attempt to enqueue a job. Use a different request identifier for each attempt. Version 1 takes a JSON object with `schema_version: 1`, `scope`, and an `observations` array.

A scope has `system`, `revision`, `environment`, and `request`. Each observation has an `id`, a full `scope`, a `source`, and an `outcome`. Observation IDs must be distinct within the file. The case uses observations whose four scope fields match its own. Reports count the rest without displaying their identifiers.

| Source | Outcomes | What to record |
| --- | --- | --- |
| `approval` | `accepted`, `rejected` | The Gateway's approval decision for the request. |
| `target` | `committed`, `rolled_back` | A receipt written in the enqueue transaction, or an authoritative record of rollback. |
| `gateway` | `succeeded`, `execution_failed`, `execution_uncertain` | The Gateway's own result. |
| `host` | `delivered`, `interrupted` | A host or caller observation that settles the reply handoff. |

Use opaque identifiers. An unavailable span, an empty queue search, and a missing receipt leave their respective outcomes unobserved. For an interrupted host reply, supply `interrupted` only when the source establishes that this attempt stopped before handoff.

The assessor gives a claim one of four statuses: supported, refuted, unresolved, or conflicted. Conflicted claims carry the IDs on both sides. JSON handovers separate those IDs into `support` and `refute`. The `replay` command removes one in-scope source at a time and returns the status changes and retry guidance for each omission.

If the transaction rolled back, check the retry safeguards and seek fresh approval. Hold the retry if the database outcome is unclear. Keep the existing job if the receipt shows that the transaction committed. Follow up on missing or conflicting delivery information under the reply claim.

## Version 2 reply identifiers

Set `schema_version` to `2` and add a `reply_id` to the case. Every host or caller observation needs its own `reply_id`. The case counts observations for another reply separately and excludes them from the verdicts. Approval, target, and Gateway observations still match by scope. Use a distinct reply ID for each reply and recipient.

The `caller` source accepts `acknowledged` for a reply the caller read. Host `delivered` means handoff to transport in version 2. Host `interrupted` means the host observed that the only delivery path stopped before handoff. A caller acknowledgement and a pre-handoff interruption for the same reply conflict. Where the host contradicts its own handoff account, reconcile those records before using them to judge receipt.

Use the database receipt for the enqueue outcome and the caller acknowledgement for receipt of the reply. If an observation is disputed, check it with the system that reported it.
