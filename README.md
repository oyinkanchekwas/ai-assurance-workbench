# AI Assurance Workbench

An approved tool call can change a target system even if its reply goes missing. The Workbench prepares a handover for one request. It checks which observations support approval, an enqueue commit, and delivery to the caller. A second command shows which conclusions change when a source is removed.

## Try the Gateway case

Run from the repository root with Python 3.11 or later. The commands run offline using the standard library.

```sh
PYTHONPATH=src python -m assurance_workbench assess examples/gateway.json
PYTHONPATH=src python -m assurance_workbench assess examples/gateway-missing-span.json
PYTHONPATH=src python -m assurance_workbench replay examples/gateway.json
```

In the [worked example](docs/gateway.md), PostgreSQL committed the enqueue and Secure Agent Gateway returned success. The host stopped before passing the result to the caller. The receipt supports keeping the existing enqueue. When the host's interruption span is omitted, delivery becomes unresolved and the retry guidance stays the same.

Use `assess --format json` to read the observation IDs behind each verdict. To remove a source from the handover, use `--without host` or `--without target`. Files use the [case format](docs/case-format.md).

The Workbench uses observations supplied by the operator. Its rules check their scope and meaning. Source identity and the accuracy of exported observations depend on the systems that produced them. Use the handover for human review of a single request.

## Try the caller acknowledgement case

The [reminder queue example](docs/caller-ack.md) sends a reply over a local socket and reads back an acknowledgement for that reply. Withhold the transaction receipt to see why a reply can be acknowledged while a retry remains on hold. The same example exercises disagreements about delivery and the enqueue.

## Tests

```sh
PYTHONPATH=src python -m unittest discover -s tests -v
```

[Related work](docs/related-work.md) covers governance platforms, claim assessment, and risk management.
