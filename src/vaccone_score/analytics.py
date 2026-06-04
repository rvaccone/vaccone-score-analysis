from dataclasses import dataclass

import numpy
from sklearn.linear_model import Ridge, RidgeCV

from vaccone_score.schemas import (
    AnalyzeResponse,
    LambdaSource,
    Match,
    ParticipantRating,
)

FloatArray = numpy.typing.NDArray[numpy.float64]

# Fallback regularization strength used when none is provided and there is too
# little data to cross-validate.
DEFAULT_LAMBDA = 1.0

# Log-spaced grid of candidate regularization strengths for cross-validation,
# spanning very weak (1e-3) to very strong (1e3) shrinkage. Includes 1.0.
_CV_LAMBDA_GRID = numpy.logspace(-3, 3, 25)

# Minimum number of matches required before attempting cross-validation.
# Below this, leave-one-out CV is too unstable to be meaningful.
_MIN_MATCHES_FOR_CV = 3


class AnalyticsError(Exception):
    pass


@dataclass
class AnalyticsArtifacts:
    participants: list[str]
    X: FloatArray
    y: FloatArray


def collect_participants(matches: list[Match]) -> list[str]:
    return sorted(
        {
            participant
            for match in matches
            for participant in [*match.teamA, *match.teamB]
        }
    )


def validate_matches(matches: list[Match]) -> None:
    for match in matches:
        if len(match.teamA) == 0 or len(match.teamB) == 0:
            raise AnalyticsError(
                f"Match {match.id} must have at least one participant per team."
            )

        all_participants = [*match.teamA, *match.teamB]
        if len(set(all_participants)) != len(all_participants):
            raise AnalyticsError(f"Match {match.id} contains duplicate participants.")


def build_design_matrix(matches: list[Match]) -> AnalyticsArtifacts:
    participants = collect_participants(matches)
    participant_index = {
        participant: index for index, participant in enumerate(participants)
    }

    X: FloatArray = numpy.zeros((len(matches), len(participants)), dtype=float)
    y: FloatArray = numpy.zeros(len(matches), dtype=float)

    for row_index, match in enumerate(matches):
        y[row_index] = match.scoreA - match.scoreB

        team_a_weight = 1.0 / len(match.teamA)
        team_b_weight = 1.0 / len(match.teamB)

        for participant in match.teamA:
            X[row_index, participant_index[participant]] += team_a_weight

        for participant in match.teamB:
            X[row_index, participant_index[participant]] -= team_b_weight

    return AnalyticsArtifacts(
        participants=participants,
        X=X,
        y=y,
    )


def compute_match_stats(
    matches: list[Match],
    participants: list[str],
) -> dict[str, dict[str, int]]:
    stats = {
        participant: {
            "matchesPlayed": 0,
            "wins": 0,
            "losses": 0,
            "pointDifferential": 0,
        }
        for participant in participants
    }

    for match in matches:
        margin = match.scoreA - match.scoreB
        team_a_won = margin > 0
        team_b_won = margin < 0

        for participant in match.teamA:
            stats[participant]["matchesPlayed"] += 1
            stats[participant]["pointDifferential"] += int(margin)

            if team_a_won:
                stats[participant]["wins"] += 1
            elif team_b_won:
                stats[participant]["losses"] += 1

        for participant in match.teamB:
            stats[participant]["matchesPlayed"] += 1
            stats[participant]["pointDifferential"] -= int(margin)

            if team_b_won:
                stats[participant]["wins"] += 1
            elif team_a_won:
                stats[participant]["losses"] += 1

    return stats


def _fit_ratings(
    X: FloatArray,
    y: FloatArray,
    lambda_: float | None,
) -> tuple[FloatArray, float, LambdaSource]:
    """Fit player ratings, resolving the regularization strength.

    Returns the raw (uncentered) coefficients, the effective lambda, and where
    that lambda came from:

    - ``provided``: the caller pinned an explicit value.
    - ``cross_validated``: chosen by leave-one-out CV over ``_CV_LAMBDA_GRID``.
    - ``default``: fell back to ``DEFAULT_LAMBDA`` because there were too few
      matches to cross-validate.
    """
    if lambda_ is not None:
        model = Ridge(alpha=lambda_, fit_intercept=False)
        model.fit(X, y)
        return numpy.asarray(model.coef_, dtype=float), float(lambda_), "provided"

    if X.shape[0] < _MIN_MATCHES_FOR_CV:
        model = Ridge(alpha=DEFAULT_LAMBDA, fit_intercept=False)
        model.fit(X, y)
        return numpy.asarray(model.coef_, dtype=float), DEFAULT_LAMBDA, "default"

    cv_model = RidgeCV(alphas=_CV_LAMBDA_GRID, fit_intercept=False)
    cv_model.fit(X, y)
    return (
        numpy.asarray(cv_model.coef_, dtype=float),
        float(cv_model.alpha_),
        "cross_validated",
    )


def analyze_matches(
    matches: list[Match],
    lambda_: float | None = None,
) -> AnalyzeResponse:
    if lambda_ is not None and lambda_ <= 0:
        raise AnalyticsError("lambda_ must be greater than 0.")

    if len(matches) == 0:
        return AnalyzeResponse(
            participantOrder=[],
            ratings={},
            ranking=[],
            lambda_=lambda_ if lambda_ is not None else DEFAULT_LAMBDA,
            lambdaSource="provided" if lambda_ is not None else "default",
            matchCount=0,
            rmse=0.0,
            mae=0.0,
        )

    validate_matches(matches)
    artifacts = build_design_matrix(matches)

    ratings_array, effective_lambda, lambda_source = _fit_ratings(
        artifacts.X, artifacts.y, lambda_
    )
    centered_ratings = ratings_array - ratings_array.mean()

    predictions = artifacts.X @ centered_ratings
    errors = predictions - artifacts.y

    rmse = float(numpy.sqrt(numpy.mean(errors**2)))
    mae = float(numpy.mean(numpy.abs(errors)))

    stats = compute_match_stats(matches, artifacts.participants)

    ratings = {
        participant: float(centered_ratings[index])
        for index, participant in enumerate(artifacts.participants)
    }

    ranking = [
        ParticipantRating(
            participant=participant,
            rating=ratings[participant],
            matchesPlayed=stats[participant]["matchesPlayed"],
            wins=stats[participant]["wins"],
            losses=stats[participant]["losses"],
            pointDifferential=stats[participant]["pointDifferential"],
        )
        for participant in artifacts.participants
    ]

    ranking.sort(key=lambda entry: (-entry.rating, entry.participant))

    return AnalyzeResponse(
        participantOrder=artifacts.participants,
        ratings=ratings,
        ranking=ranking,
        lambda_=effective_lambda,
        lambdaSource=lambda_source,
        matchCount=len(matches),
        rmse=rmse,
        mae=mae,
    )
