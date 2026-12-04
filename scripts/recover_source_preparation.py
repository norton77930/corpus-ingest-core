"""Operator-only recovery of source preparation jobs; preview unless --confirm (SPEC061; unblock added by SPEC062)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from corpus_ingest_core import source_preparation_recovery as recovery


def _release(args: argparse.Namespace) -> dict:
    return recovery.release(
        args.job_id,
        confirm=args.confirm,
        worker_stopped_ack=args.worker_stopped_ack,
        pid_reused_ack=args.pid_reused_ack,
    )


def _archive(args: argparse.Namespace) -> dict:
    return recovery.archive(confirm=args.confirm)


def _unblock(args: argparse.Namespace) -> dict:
    return recovery.unblock(args.job_id, confirm=args.confirm)


def _print_result(result: dict) -> None:
    """Print the result as one JSON object; escape non-ASCII when the stream's code page cannot encode it.

    A confirmed command has already changed the ledger by now, and its output is the
    only place the one-time ``previous_reason`` is shown, so it must not be lost.
    """
    try:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except UnicodeEncodeError:
        print(json.dumps(result, ensure_ascii=True, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Operator recovery of source preparation jobs. Previews and writes nothing unless --confirm."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    release = commands.add_parser("release", help="Release the slot of one job whose worker is gone")
    release.add_argument("job_id")
    release.add_argument("--confirm", action="store_true", help="Actually release the slot")
    release.add_argument(
        "--worker-stopped-ack",
        dest="worker_stopped_ack",
        help="Repeat the job id to state that its worker has stopped",
    )
    release.add_argument(
        "--pid-reused-ack",
        dest="pid_reused_ack",
        help="The recorded worker pid, stating that the running process with it is something else",
    )
    release.set_defaults(handler=_release)
    archive = commands.add_parser("archive", help="Move finished jobs out of a full store into an archive file")
    archive.add_argument("--confirm", action="store_true", help="Actually write the archive and remove those rows")
    archive.set_defaults(handler=_archive)
    unblock = commands.add_parser(
        "unblock", help="Let a new preparation of a source whose last job failed and freed its slot (SPEC062)"
    )
    unblock.add_argument("job_id")
    unblock.add_argument("--confirm", action="store_true", help="Actually record operator_released for this job")
    unblock.set_defaults(handler=_unblock)
    args = parser.parse_args(argv)

    result = args.handler(args)
    _print_result(result)
    return 1 if result.get("refusal") is not None else 0


if __name__ == "__main__":
    raise SystemExit(main())
