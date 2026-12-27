"""Plan collection routes for a selected run in the reviewed runtime database."""

import argparse
import json
import logging
import sys
from pathlib import Path
from uuid import UUID

import psycopg

from backend.telemetry.__main__ import PRIVATE, ROOT, runtime_target
from database.hosted.connection import TargetError, connect_hosted, read_only_session, require_backend_tls
from database.hosted.policy import verify_runtime
from database.migrate import MigrationError

from .roads import GRAPH_LOCATOR, PlanningError, load_roads
from .store import plan_run, read_release


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", type=UUID, required=True)
    parser.add_argument("--graph", type=Path, default=ROOT / GRAPH_LOCATOR)
    parser.add_argument("--runtime-profile", type=Path, default=PRIVATE / "deployment" / "runtime.env")
    parser.add_argument("--apply", action="store_true", help="Persist plans. The default is read-only.")
    parser.add_argument("--demo-container", action="append", type=UUID, default=[],
                        help="Opt in to a scheduled request for this container. Repeat up to ten times.")
    args = parser.parse_args(argv)
    logging.getLogger("psycopg").setLevel(logging.CRITICAL + 1)
    try:
        target, password = runtime_target(args.runtime_profile)
        with connect_hosted(target, "runtime-check", password) as connection:
            with connection.transaction():
                read_only_session(connection)
                require_backend_tls(connection)
                verify_runtime(connection)
                release = read_release(connection, args.run_id)
            roads = load_roads(args.graph, release)
            result = plan_run(connection, args.run_id, roads, release, apply=args.apply,
                              demo_containers=args.demo_container)
        print(json.dumps(result, indent=2, default=str))
    except PlanningError as error:
        print(f"Planning refused: {error}", file=sys.stderr)
        return 1
    except (TargetError, MigrationError, psycopg.Error, OSError):
        print("Planning failed. Verify the runtime profile, services and migration status.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
