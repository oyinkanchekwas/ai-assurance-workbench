# Reminder queue with a caller acknowledgement

The example inserts a reminder and its receipt in one SQLite transaction. A separate connection reads the receipt and matches its job ID to the queue row. The host writes an HTTP reply to a local socket, the caller reads it, and the caller sends the request and reply IDs back over the socket. The acknowledgement comes from the receiving side after it parses the reply.

| Records available for review | Enqueue committed | Caller received reply | Retry |
| --- | --- | --- | --- |
| Transaction receipt and caller acknowledgement | Supported | Supported | Keep the existing job |
| Caller acknowledgement; transaction receipt withheld | Unresolved | Supported | Hold pending the transaction outcome |
| Receipt and acknowledgement; host reports pre-handoff interruption | Supported | Conflicted | Keep the existing job; reconcile the delivery records |
| Receipt and rollback report; caller acknowledgement | Conflicted | Supported | Hold and reconcile the target records |

Each run queues one reminder. The disagreement cases add a host interruption or rollback report after the socket exchange.

## Run the cases

```sh
mkdir -p local-cases
for scenario in full missing-receipt conflicting-delivery conflicting-target; do
    python examples/caller_ack.py "$scenario" > "local-cases/$scenario.json"
    PYTHONPATH=src python -m assurance_workbench assess "local-cases/$scenario.json"
done
PYTHONPATH=src python -m assurance_workbench replay local-cases/full.json
```

The retry rule follows the target observation. This is useful when handling requests with side effects: [HTTP Semantics, section 9.2.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.2.2) distinguishes retrying idempotent requests from retrying requests whose previous effect is uncertain.
