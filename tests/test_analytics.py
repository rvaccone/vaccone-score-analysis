import math

import pytest

from vaccone_score.analytics import (
    DEFAULT_LAMBDA,
    AnalyticsError,
    analyze_matches,
)
from vaccone_score.schemas import Match


def make_match(
    team_a: list[str],
    team_b: list[str],
    score_a: int,
    score_b: int,
    match_id: str = "m",
    created_at: str = "2024-01-01T00:00:00Z",
) -> Match:
    return Match(
        id=match_id,
        teamA=team_a,
        teamB=team_b,
        scoreA=score_a,
        scoreB=score_b,
        createdAt=created_at,
    )


# --- empty input -----------------------------------------------------------


def test_empty_matches_returns_empty_response() -> None:
    result = analyze_matches([])

    assert result.matchCount == 0
    assert result.ratings == {}
    assert result.ranking == []
    assert result.participantOrder == []
    assert result.rmse == 0.0
    assert result.mae == 0.0
    assert result.lambdaSource == "default"
    assert result.lambda_ == DEFAULT_LAMBDA


def test_empty_matches_echoes_provided_lambda() -> None:
    result = analyze_matches([], lambda_=2.5)

    assert result.lambda_ == 2.5
    assert result.lambdaSource == "provided"


# --- core ranking behavior -------------------------------------------------


def test_single_match_winner_outranks_loser() -> None:
    result = analyze_matches([make_match(["alice"], ["bob"], 10, 0)], lambda_=1.0)

    assert result.ranking[0].participant == "alice"
    assert result.ratings["alice"] > result.ratings["bob"]


def test_consistent_winner_tops_ranking() -> None:
    matches = [
        make_match(["alice"], ["bob"], 10, 2, "m1"),
        make_match(["alice"], ["carol"], 9, 1, "m2"),
        make_match(["alice"], ["bob"], 8, 0, "m3"),
    ]

    result = analyze_matches(matches, lambda_=1.0)

    assert result.ranking[0].participant == "alice"


def test_ranking_sorted_by_rating_descending() -> None:
    matches = [
        make_match(["alice", "bob"], ["carol", "dave"], 11, 5, "m1"),
        make_match(["alice", "carol"], ["bob", "dave"], 10, 8, "m2"),
    ]

    result = analyze_matches(matches, lambda_=1.0)

    ratings = [entry.rating for entry in result.ranking]
    assert ratings == sorted(ratings, reverse=True)


# --- mathematical properties ----------------------------------------------


def test_ratings_are_mean_centered() -> None:
    matches = [
        make_match(["alice"], ["bob"], 10, 0, "m1"),
        make_match(["carol"], ["alice"], 3, 8, "m2"),
    ]

    result = analyze_matches(matches, lambda_=1.0)

    assert math.isclose(sum(result.ratings.values()), 0.0, abs_tol=1e-9)


def test_team_label_swap_is_invariant() -> None:
    """Swapping which team is A vs B (and the scores) must not change ratings."""
    base = analyze_matches([make_match(["alice"], ["bob"], 10, 2)], lambda_=1.0)
    swapped = analyze_matches([make_match(["bob"], ["alice"], 2, 10)], lambda_=1.0)

    for participant, rating in base.ratings.items():
        assert math.isclose(rating, swapped.ratings[participant], abs_tol=1e-9)


def test_ratings_depend_only_on_margin() -> None:
    """Two matches with the same point margin produce identical ratings."""
    a = analyze_matches([make_match(["alice"], ["bob"], 10, 0)], lambda_=1.0)
    b = analyze_matches([make_match(["alice"], ["bob"], 12, 2)], lambda_=1.0)

    for participant, rating in a.ratings.items():
        assert math.isclose(rating, b.ratings[participant], abs_tol=1e-9)


def test_doubling_margin_doubles_ratings() -> None:
    """For a fixed lambda the ridge solution is linear in the score margin."""
    single = analyze_matches([make_match(["alice"], ["bob"], 10, 0)], lambda_=1.0)
    double = analyze_matches([make_match(["alice"], ["bob"], 20, 0)], lambda_=1.0)

    for participant, rating in single.ratings.items():
        assert math.isclose(
            double.ratings[participant], 2 * rating, rel_tol=1e-9, abs_tol=1e-12
        )


# --- match statistics ------------------------------------------------------


def test_tie_counts_as_no_win_or_loss() -> None:
    result = analyze_matches([make_match(["alice"], ["bob"], 5, 5)], lambda_=1.0)

    for entry in result.ranking:
        assert entry.matchesPlayed == 1
        assert entry.wins == 0
        assert entry.losses == 0
        assert entry.pointDifferential == 0
        assert math.isclose(entry.rating, 0.0, abs_tol=1e-9)


def test_match_stats_are_accurate() -> None:
    matches = [
        make_match(["alice", "bob"], ["carol"], 10, 4, "m1"),  # A wins by 6
        make_match(["alice"], ["bob"], 5, 7, "m2"),  # B wins by 2
        make_match(["carol", "bob"], ["alice"], 8, 8, "m3"),  # tie
    ]

    result = analyze_matches(matches, lambda_=1.0)
    by_name = {entry.participant: entry for entry in result.ranking}

    assert (
        by_name["alice"].matchesPlayed,
        by_name["alice"].wins,
        by_name["alice"].losses,
    ) == (3, 1, 1)
    assert by_name["alice"].pointDifferential == 4

    assert (
        by_name["bob"].matchesPlayed,
        by_name["bob"].wins,
        by_name["bob"].losses,
    ) == (3, 2, 0)
    assert by_name["bob"].pointDifferential == 8

    assert (
        by_name["carol"].matchesPlayed,
        by_name["carol"].wins,
        by_name["carol"].losses,
    ) == (2, 0, 1)
    assert by_name["carol"].pointDifferential == -6


# --- validation ------------------------------------------------------------


def test_empty_team_raises() -> None:
    with pytest.raises(AnalyticsError):
        analyze_matches([make_match([], ["bob"], 1, 0)], lambda_=1.0)


def test_duplicate_participant_raises() -> None:
    with pytest.raises(AnalyticsError):
        analyze_matches([make_match(["alice"], ["alice"], 1, 0)], lambda_=1.0)


def test_non_positive_lambda_raises() -> None:
    with pytest.raises(AnalyticsError):
        analyze_matches([make_match(["alice"], ["bob"], 1, 0)], lambda_=0.0)


# --- lambda resolution / cross-validation ---------------------------------


def test_provided_lambda_is_reported() -> None:
    result = analyze_matches([make_match(["alice"], ["bob"], 10, 0)], lambda_=3.0)

    assert result.lambdaSource == "provided"
    assert result.lambda_ == 3.0


def test_too_few_matches_falls_back_to_default() -> None:
    result = analyze_matches([make_match(["alice"], ["bob"], 10, 0)])

    assert result.lambdaSource == "default"
    assert result.lambda_ == DEFAULT_LAMBDA


def test_cross_validation_selects_lambda_from_grid() -> None:
    matches = [
        make_match(["alice", "bob"], ["carol"], 10, 4, "m1"),
        make_match(["alice"], ["bob"], 5, 7, "m2"),
        make_match(["carol", "bob"], ["alice"], 8, 6, "m3"),
        make_match(["alice", "carol"], ["bob"], 9, 7, "m4"),
    ]

    result = analyze_matches(matches)

    assert result.lambdaSource == "cross_validated"
    assert 1e-3 <= result.lambda_ <= 1e3
