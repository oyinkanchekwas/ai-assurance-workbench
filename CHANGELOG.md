# Release notes

## 0.1.0

The Workbench prepares a handover for a tool request that queues a job. It
assesses the queue transaction separately from delivery of the reply. Use
`assess` for one request and `replay` to see how the handover changes when
each source is removed in turn.

The [Gateway example](docs/gateway.md) follows a job committed in PostgreSQL
whose reply stops at the host. The [reminder queue example](docs/caller-ack.md)
matches a caller acknowledgement to a reply ID. Its cases cover a missing
transaction receipt and disagreement about the transaction or the reply.
