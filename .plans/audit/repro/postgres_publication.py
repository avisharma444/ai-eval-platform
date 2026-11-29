"""Run the two-transaction publication probe in a newly created local PostgreSQL cluster."""

import argparse
import json
import shlex
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from app.core.hashing import dataset_checksum
from app.persistence.database import Base, make_engine, make_session_factory
from app.persistence.models import CaseOrigin, ReviewStatus
from app.services import datasets
from app.services.errors import ConflictError
from sqlalchemy import URL


def probe(socket_dir):
    db = URL.create(
        "postgresql+psycopg",
        username="postgres",
        database="postgres",
        query={"host": str(socket_dir)},
    )
    engine = make_engine(db.render_as_string())
    try:
        Base.metadata.create_all(engine)
        factory = make_session_factory(engine)
        with factory.begin() as session:
            dataset = datasets.create_dataset(
                session, name="audit-publication-race", plugin_id="rag"
            )
            version_id = dataset.versions[0].id
            case = datasets.add_case(
                session,
                version_id,
                case_key="q1",
                input={"question": "Original fixture question?"},
                expected={"answerable": False},
                origin=CaseOrigin.GENERATED,
                generator={"model": "synthetic-fixture"},
            )
            case_id = case.id
            datasets.review_case(
                session, case_id, reviewer="Synthetic reviewer", decision=ReviewStatus.APPROVED
            )

        with factory() as publisher:
            version = datasets.get_version(publisher, version_id)
            assert version.cases[0].review_status is ReviewStatus.APPROVED
            with factory.begin() as editor:
                edited = datasets.update_case(
                    editor, case_id, input={"question": "Edited fixture question?"}
                )
                assert edited.review_status is ReviewStatus.UNREVIEWED
            try:
                datasets.publish(publisher, version_id, publisher="Synthetic publisher")
                publisher.commit()
            except ConflictError:
                publisher.rollback()

        with factory() as session:
            version = datasets.get_version(session, version_id)
            if version.checksum is None:
                matches = None
            else:
                computed = dataset_checksum(datasets.to_core_case(case) for case in version.cases)
                matches = version.checksum == computed
            return {
                "state": version.status.value,
                "case_review": version.cases[0].review_status.value,
                "checksums_match": matches,
            }
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pg-bin", type=Path, required=True, help="Directory containing initdb and pg_ctl"
    )
    parser.add_argument("--expect", choices=("baseline", "fixed"), default="baseline")
    args = parser.parse_args()
    pg_bin = args.pg_bin.resolve()

    def pg(command, *parameters):
        subprocess.run([pg_bin / command, *parameters], check=True, capture_output=True, timeout=30)

    with TemporaryDirectory(prefix="aep-audit-pg-", dir="/tmp") as staging:
        directory = Path(staging)
        data = directory / "data"
        socket_dir = directory / "socket"
        socket_dir.mkdir()
        pg(
            "initdb",
            "-D",
            data,
            "--auth=trust",
            "--username=postgres",
            "--locale=C",
            "--encoding=UTF8",
        )
        options = (
            f"-c listen_addresses= -c statement_timeout=3000 -k {shlex.quote(str(socket_dir))}"
        )
        pg("pg_ctl", "-D", data, "-l", directory / "postgres.log", "-o", options, "-w", "start")
        try:
            outcome = probe(socket_dir)
        finally:
            pg("pg_ctl", "-D", data, "-m", "fast", "-w", "stop")

    print(json.dumps({"probe": "AUD-002", **outcome}))
    if args.expect == "baseline":
        assert outcome == {
            "state": "PUBLISHED",
            "case_review": "UNREVIEWED",
            "checksums_match": False,
        }
    else:
        assert outcome == {"state": "DRAFT", "case_review": "UNREVIEWED", "checksums_match": None}


if __name__ == "__main__":
    main()
