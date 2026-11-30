# Gateway handover after an interrupted reply

In the local Graphile Worker experiment, the Gateway resumed an approved request. The adapter wrote the request ID and the new job ID into a receipt in the same PostgreSQL transaction that queued the job. A separate query matched the receipt to the queue row. The test host stopped before handing the Gateway result to the caller.

The [complete case](../examples/gateway.json) follows the run through the host interruption. The [missing-span case](../examples/gateway-missing-span.json) uses the same run without its final host span. The last row shows a replay without the database receipt. The job receipt describes the enqueue; whether the worker ran the job is a separate question.

| View | Approval accepted | Enqueue committed | Reply delivered | Retry guidance |
| --- | --- | --- | --- | --- |
| Full host observations | Supported | Supported | Refuted | Keep the existing enqueue |
| Final host span omitted | Supported | Supported | Unresolved | Keep the existing enqueue |
| Target receipt withheld | Supported | Unresolved | Refuted | Hold pending the target outcome |

The database receipt shows that the job was queued. If the host reports an interruption, look for a way to return the existing result. If the final host span is missing, keep the queued job and look for a delivery record or caller acknowledgement for that request. Without the receipt, hold the retry and check the database.
