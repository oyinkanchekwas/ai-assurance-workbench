# Gateway handover after an interrupted reply

In the local Graphile Worker experiment, the Gateway resumed a request after scripted approval. The adapter stored the Gateway request ID and the Graphile Worker job ID in the same PostgreSQL transaction as the enqueue. A separate database query matched the receipt to the queue row. A local host stub stopped before handing the Gateway result to the fixture caller.

The [complete case](../examples/gateway.json) uses short identifiers for the approval, receipt, Gateway result, and host interruption. The [missing-span view](../examples/gateway-missing-span.json) represents the same host-interruption path with the final host observation omitted. Each file describes a local, controlled run. The receipt establishes that the enqueue committed; job execution is outside the case.

| View | Approval accepted | Enqueue committed | Reply delivered | Retry guidance |
| --- | --- | --- | --- | --- |
| Full host observations | Supported | Supported | Refuted | Keep the existing enqueue |
| Final host span omitted | Supported | Supported | Unresolved | Keep the existing enqueue |
| Target receipt withheld | Supported | Unresolved | Refuted | Hold pending the target outcome |

The third row is an omission in the Workbench replay. It describes the reviewer's view when the target observation is withheld. For a known interruption with a committed enqueue, the operator can check how to return the existing result. For an unresolved delivery, the next check is a host delivery record or a caller acknowledgement for the same request.
