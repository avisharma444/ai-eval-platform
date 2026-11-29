"""Reproduce the stale review on a synthetic in-memory dataset."""

import argparse
import json
import secrets

from app.api.main import create_app
from app.persistence.database import Base, make_engine
from fastapi.testclient import TestClient


def read_response(response):
    response.raise_for_status()
    return response.json()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expect", choices=("baseline", "fixed"), default="baseline")
    parser.add_argument("--revision-field", help="Review request field for the reviewed revision")
    parser.add_argument(
        "--response-field", help="Top-level case revision field if named differently"
    )
    args = parser.parse_args()

    api_key = secrets.token_urlsafe()
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    app = create_app(engine=engine, api_key=api_key, policies={})
    headers = {"Authorization": f"Bearer {api_key}"}

    def review_body(snapshot):
        body = {"reviewer": "Synthetic reviewer", "decision": "APPROVED"}
        if args.revision_field:
            body[args.revision_field] = snapshot[args.response_field or args.revision_field]
        return body

    with TestClient(app, headers=headers) as client:
        dataset = read_response(
            client.post(
                "/datasets",
                json={
                    "name": "audit-stale-review",
                    "plugin_id": "rag",
                },
            )
        )
        version = f"/versions/{dataset['versions'][0]['id']}"
        read_response(
            client.post(
                f"{version}/cases",
                json={
                    "origin": "GENERATED",
                    "generator": {"model": "synthetic-fixture"},
                    "cases": [
                        {
                            "case_key": "q1",
                            "input": {"question": "Original fixture question?"},
                            "expected": {"answerable": False},
                        }
                    ],
                },
            )
        )
        stale = read_response(client.get(version))["cases"][0]
        case = f"/cases/{stale['id']}"
        review = f"{case}/review"
        publish = f"{version}/publish"
        publisher = {"publisher": "Synthetic publisher"}

        assert client.post(publish, json=publisher).status_code == 409
        unauthenticated = client.post(
            review, headers={"Authorization": ""}, json=review_body(stale)
        )
        assert unauthenticated.status_code == 401
        assert (
            read_response(client.post(review, json=review_body(stale)))["review"]["status"]
            == "APPROVED"
        )
        edited = read_response(
            client.patch(case, json={"input": {"question": "Edited fixture question?"}})
        )
        assert edited["review"]["status"] == "UNREVIEWED"
        assert client.post(publish, json=publisher).status_code == 409
        result = client.post(review, json=review_body(stale))

        if args.expect == "baseline":
            updated = read_response(result)
            assert updated["input"] != stale["input"]
            assert updated["review"]["status"] == "APPROVED"
        else:
            assert result.status_code in {409, 412}, result.status_code
            assert client.post(publish, json=publisher).status_code == 409
            fresh = read_response(client.get(version))["cases"][0]
            assert fresh["review"]["status"] == "UNREVIEWED"
            read_response(client.post(review, json=review_body(fresh)))

        assert read_response(client.post(publish, json=publisher))["status"] == "PUBLISHED"
        assert (
            client.patch(case, json={"input": {"question": "Publish guard control?"}}).status_code
            == 409
        )

    print(
        json.dumps(
            {
                "probe": "AUD-001",
                "expect": args.expect,
                "stale_review_status": result.status_code,
                "publish_after_valid_approval": "PUBLISHED",
            }
        )
    )


if __name__ == "__main__":
    main()
