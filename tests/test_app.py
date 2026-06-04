from typing import Any

from litestar.testing import TestClient

from vaccone_score.app import app


def match_dict(
    team_a: list[str],
    team_b: list[str],
    score_a: int,
    score_b: int,
    match_id: str = "m",
    created_at: str = "2024-01-01T00:00:00Z",
) -> dict[str, Any]:
    return {
        "id": match_id,
        "teamA": team_a,
        "teamB": team_b,
        "scoreA": score_a,
        "scoreB": score_b,
        "createdAt": created_at,
    }


def test_health_ok() -> None:
    with TestClient(app=app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": True}


def test_analyze_returns_ratings() -> None:
    payload = {
        "matches": [
            match_dict(["alice"], ["bob"], 10, 2, "m1"),
            match_dict(["alice"], ["carol"], 10, 2, "m2"),
            match_dict(["bob"], ["carol"], 7, 5, "m3"),
        ]
    }

    with TestClient(app=app) as client:
        response = client.post("/analyze", json=payload)

    # Litestar defaults POST handlers to 201 Created.
    assert response.status_code == 201
    body = response.json()
    assert body["matchCount"] == 3
    assert body["lambdaSource"] == "cross_validated"
    assert body["lambda_"] > 0
    assert set(body["ratings"]) == {"alice", "bob", "carol"}
    assert body["ranking"][0]["participant"] == "alice"


def test_analyze_ignores_stray_lambda() -> None:
    # `lambda_` is no longer part of the request contract. If an old client
    # still sends it, it must be silently ignored and CV used regardless.
    payload = {
        "matches": [
            match_dict(["alice", "bob"], ["carol"], 10, 4, "m1"),
            match_dict(["alice"], ["bob"], 5, 7, "m2"),
            match_dict(["carol", "bob"], ["alice"], 8, 6, "m3"),
        ],
        "lambda_": 999.0,
    }

    with TestClient(app=app) as client:
        response = client.post("/analyze", json=payload)

    assert response.status_code == 201
    body = response.json()
    assert body["lambdaSource"] == "cross_validated"
    assert body["lambda_"] != 999.0


def test_analyze_invalid_team_returns_400() -> None:
    payload = {"matches": [match_dict([], ["bob"], 1, 0)]}

    with TestClient(app=app) as client:
        response = client.post("/analyze", json=payload)

    assert response.status_code == 400
    assert "detail" in response.json()


def test_analyze_duplicate_participant_returns_400() -> None:
    payload = {"matches": [match_dict(["alice"], ["alice"], 1, 0)]}

    with TestClient(app=app) as client:
        response = client.post("/analyze", json=payload)

    assert response.status_code == 400
