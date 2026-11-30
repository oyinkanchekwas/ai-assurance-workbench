# AI Assurance Workbench

An approved tool call can queue a job even if the reply goes missing. The Workbench helps an operator decide what to check before retrying. For each request it answers separate questions: was the call approved, did the database commit the job, and did the reply reach the caller?

## Try the Gateway case

Run from the repository root with Python 3.11 or later. The commands run offline using the standard library.

```sh
PYTHONPATH=src python -m assurance_workbench assess examples/gateway.json
PYTHONPATH=src python -m assurance_workbench assess examples/gateway-missing-span.json
PYTHONPATH=src python -m assurance_workbench replay examples/gateway.json
```

In the [worked example](docs/gateway.md), PostgreSQL committed the job and Secure Agent Gateway returned success. The host stopped before passing the result to the caller. With the final host span missing, the database receipt still shows that the job was queued. Retrying could queue it twice.

Use `assess --format json` to read the observation IDs behind each verdict. To remove a source from the handover, use `--without host` or `--without target`. Files use the [case format](docs/case-format.md).

## Try the caller acknowledgement case

In the [reminder queue example](docs/caller-ack.md), the caller reads a reply over a local socket and acknowledges it using the reply ID. If the transaction receipt is missing, hold the retry and check the database. The example also covers disagreements about delivery and the transaction outcome.

## Tests

```sh
PYTHONPATH=src python -m unittest discover -s tests -v
```

[Related work](docs/related-work.md) covers governance platforms, claim assessment, and risk management.

## Licence

[MIT](LICENSE). See [CITATION.cff](CITATION.cff) for the software citation.
