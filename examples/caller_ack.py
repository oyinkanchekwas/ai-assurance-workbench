"""Run a local reminder enqueue and return the observations for its handover."""

import argparse
from contextlib import closing
from http.client import HTTPResponse
import json
from pathlib import Path
import socket
import sqlite3
from tempfile import TemporaryDirectory
from uuid import uuid4


SCENARIOS = ("full", "missing-receipt", "conflicting-delivery", "conflicting-target")


def _enqueue(path: Path, request: str) -> None:
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("CREATE TABLE reminder (job_id INTEGER PRIMARY KEY)")
        connection.execute("CREATE TABLE receipt (request TEXT PRIMARY KEY, job_id INTEGER)")
        job_id = connection.execute("INSERT INTO reminder DEFAULT VALUES").lastrowid
        connection.execute("INSERT INTO receipt VALUES (?, ?)", (request, job_id))
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as connection:
        row = connection.execute(
            "SELECT receipt.job_id FROM receipt JOIN reminder USING (job_id) WHERE request = ?",
            (request,),
        ).fetchone()
    if row != (job_id,):
        raise RuntimeError("enqueue receipt and queue row disagree")


def _exchange_reply(request: str, reply_id: str) -> dict:
    body = json.dumps({"request": request, "reply_id": reply_id}).encode()
    headers = f"HTTP/1.1 200 OK\r\nContent-Length: {len(body)}\r\n\r\n".encode("ascii")
    host, caller = socket.socketpair()
    with host, caller:
        host.settimeout(2)
        caller.settimeout(2)
        host.sendall(headers + body)
        with closing(HTTPResponse(caller)) as response:
            response.begin()
            if response.status != 200:
                raise RuntimeError("caller did not receive the expected response")
            received = json.loads(response.read())
        if received.get("request") != request or received.get("reply_id") != reply_id:
            raise RuntimeError("caller received a reply for a different request")
        caller.sendall(json.dumps(received).encode() + b"\n")
        with host.makefile("rb") as incoming:
            acknowledgement = json.loads(incoming.readline())
        if acknowledgement != received:
            raise RuntimeError("host received a different acknowledgement")
    return acknowledgement


def run(scenario: str) -> dict:
    if scenario not in SCENARIOS:
        raise ValueError("unknown scenario")
    scope = {
        "system": "reminder-queue",
        "revision": "socket-fixture-1",
        "environment": "local-fixture",
        "request": uuid4().hex,
    }
    reply_id = uuid4().hex
    with TemporaryDirectory(prefix="workbench-reminder-") as directory:
        _enqueue(Path(directory).resolve() / "queue.sqlite", scope["request"])
        acknowledgement = _exchange_reply(scope["request"], reply_id)

    def observe(record_id, source, outcome, reply=None):
        result = {"id": record_id, "scope": scope, "source": source, "outcome": outcome}
        if reply is not None:
            result["reply_id"] = reply
        return result

    observations = [
        observe("host-handoff", "host", "delivered", reply_id),
        observe("caller-ack", "caller", "acknowledged", acknowledgement["reply_id"]),
    ]
    if scenario != "missing-receipt":
        observations.append(observe("target-receipt", "target", "committed"))
    if scenario == "conflicting-delivery":
        # The review includes a second account of the handoff for the same reply.
        observations[0] = observe("host-interruption", "host", "interrupted", reply_id)
    if scenario == "conflicting-target":
        observations.append(observe("target-rollback", "target", "rolled_back"))
    return {"schema_version": 2, "scope": scope, "reply_id": reply_id, "observations": observations}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=SCENARIOS)
    print(json.dumps(run(parser.parse_args().scenario), indent=2))
