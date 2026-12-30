"""Closed-population steady-state role allocation and queue-time calculation.

Notation
--------
There are 20 ordered role profiles ``j = (primary_j, secondary_j)``.  Each
profile has a configured population percentage ``pi_j`` and population fraction
``w_j = pi_j / 100``; the configured percentages sum to 100, so the population
fractions sum to 1.

Each profile ``j`` has five assignment variables ``z_{j,a}`` (five because
autofill can assign each of the three roles outside primary/secondary):

* ``(PRIMARY, primary_j)``
* ``(SECONDARY, secondary_j)``
* ``(AUTOFILL, r)`` for the three roles ``r`` outside primary/secondary

``z_{j,a}`` is the fraction of profile ``j``'s population playing assignment
``a`` per one game-duration.  The profile play fraction is:

    ``u_j = sum_a z_{j,a}``, with ``0 <= u_j <= 1``.

A player of profile ``j`` who queues every cycle has average cycle time
``1 / u_j`` game-durations, so average queue waiting time in game-durations is
``1 / u_j - 1``, and in minutes is
``(1 / u_j - 1) * game_duration_minutes``.

Total player-game rate per game-duration is ``G = sum_j w_j * u_j``.  Each
match uses 2 players for each of the 5 roles, so each role receives 20% of
player-games.  The role-demand equations are homogeneous equalities:

    ``sum_{j,a: role(a) = r} w_j z_{j,a} = (1/5) * G``.

Secondary and autofill assignment caps are ``q_s = avg_secondaries / 10`` and
``q_a = avg_autofills / 10``, giving two inequalities:

    ``sum_{j,a: outcome(a) = k} w_j z_{j,a} <= q_k * G``.

Actual off-role usage may be lower than the configured caps.  Define the
population player-game rate ``G(z) = sum_j w_j u_j``, the autofill rate
``A(z) = sum_{outcome(a)=autofill} w_j z_{j,a}``, and the secondary rate
``S(z) = sum_{outcome(a)=secondary} w_j z_{j,a}``.  The optimization first
minimizes population-weighted average queue time:

    ``minimize sum_j w_j * (1 / u_j - 1)``.

Within an allowed average queue-time tolerance above that optimum, two
lexicographic stages minimize the off-role shares ``A(z) / G(z)`` and then
``S(z) / G(z)``.  A final stage minimizes queue time again subject to the
minimal off-role shares, so unused tolerance does not become extra waiting.
A final smoothing stage keeps every profile's play fraction and the autofill
rate fixed while spreading secondary assignments across profiles, which leaves
all queue times unchanged.

The problem is solved using SciPy:

1. :func:`scipy.optimize.linprog` (HiGHS) finds a strictly positive feasible
   assignment for every profile.
2. :func:`scipy.optimize.minimize` (SLSQP) solves the average queue-time
   objective.
3. SLSQP minimizes the autofill share within the queue-time tolerance, with a
   Dinkelbach linearization fallback if SLSQP fails to converge.
4. SLSQP minimizes the secondary share within the same tolerance and the
   minimum autofill share, using the same fallback.
5. SLSQP minimizes queue time again while holding both off-role shares at
   their minimal levels.
6. SLSQP smooths secondary assignment rates across profiles while keeping all
   profile play fractions and the autofill rate fixed.

See ``MODEL.md`` for the full derivation and worked examples.
"""

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, cast

import numpy as np
from scipy.optimize import (
    Bounds,
    LinearConstraint,
    NonlinearConstraint,
    linprog,
    minimize,
)

from lol_matchmaking.domain import (
    PLAYERS_PER_MATCH,
    AssignmentOutcome,
    Role,
    RoleProfile,
)
from lol_matchmaking.results import (
    AssignedRoleShares,
    ProfileResult,
    SimulationResult,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from lol_matchmaking.config import SimulationConfig
    from lol_matchmaking.distributions import ProfileShare

type FloatVector = np.ndarray[tuple[int], np.dtype[np.float64]]
type FloatMatrix = np.ndarray[tuple[int, int], np.dtype[np.float64]]
type IntVector = np.ndarray[tuple[int], np.dtype[np.int64]]

type ProfileWeightVector = np.ndarray[tuple[Literal[20]], np.dtype[np.float64]]
type PlayFractionVector = np.ndarray[tuple[Literal[20]], np.dtype[np.float64]]
type AssignmentVector = np.ndarray[tuple[Literal[100]], np.dtype[np.float64]]
type ProfileIndexVector = np.ndarray[tuple[Literal[100]], np.dtype[np.int64]]
type ProfilePlayFractionMatrix = np.ndarray[
    tuple[Literal[20], Literal[100]], np.dtype[np.float64]
]
type InequalityMatrix = np.ndarray[
    tuple[Literal[22], Literal[100]], np.dtype[np.float64]
]
type InequalityRhs = np.ndarray[tuple[Literal[22]], np.dtype[np.float64]]
type EqualityMatrix = np.ndarray[tuple[Literal[4], Literal[100]], np.dtype[np.float64]]
type EqualityRhs = np.ndarray[tuple[Literal[4]], np.dtype[np.float64]]

_EPSILON = 1e-9
_RESIDUAL_TOLERANCE = 1e-12
_SHARE_TOLERANCE = 1e-9
_MAX_PLAY_FRACTION = 1.0
_MAX_OPTIMIZER_ITERATIONS = 2_000
_MAX_DINKELBACH_ITERATIONS = 50
_SLSQP_FTOLS = (1e-10, 1e-8)


class InfeasibleMatchmakingError(ValueError):
    """Raised when configured role preferences and quotas are infeasible."""


class OptimizationConvergenceError(RuntimeError):
    """Raised when the convex role-allocation optimization fails to converge."""


@dataclass(frozen=True, slots=True)
class _AssignmentVariable:
    """Metadata for one column of the ``z`` assignment vector.

    Attributes
    ----------
    profile_index
        Index into the ordered tuple of 20 role profiles.
    role
        Role filled by this assignment.
    outcome
        Whether this assignment is primary, secondary, or autofill.
    """

    profile_index: int
    role: Role
    outcome: AssignmentOutcome


@dataclass(frozen=True, slots=True)
class _System:
    """Linear constraint system over the assignment variables ``z``.

    All 20 ordered role profiles are present with positive configured
    population percentages.  Each profile has 5 assignment variables
    (1 primary + 1 secondary + 3 autofill), giving ``20 * 5 = 100``
    assignment columns.

    Attributes
    ----------
    profiles
        Ordered role profiles corresponding to indices ``j = 0..19``.
    weights
        Population fractions ``w_j = percent_j / 100``
        (shape ``(20,)``).
    variables
        Metadata for each z column (shape ``(100,)``).
    profile_indices
        Profile index 0..19 for each z column (shape ``(100,)``).
    profile_play_fraction_matrix
        Rows map each profile's five z columns to ``u_j = sum_a z_{j,a}``
        (shape ``(20, 100)``).
    inequality_matrix
        20 profile play-fraction rows + 2 off-role cap rows
        (shape ``(22, 100)``).
    inequality_rhs
        Upper bounds for ``inequality_matrix``: ``_MAX_PLAY_FRACTION`` for
        profile rows and 0 for secondary/autofill cap rows (shape ``(22,)``).
    equality_matrix
        Four independent role-demand rows (shape ``(4, 100)``), each equal 0.
    equality_rhs
        Right-hand side zeros for ``equality_matrix`` (shape ``(4,)``).
    """

    profiles: tuple[RoleProfile, ...]
    weights: ProfileWeightVector
    variables: tuple[_AssignmentVariable, ...]
    profile_indices: ProfileIndexVector
    profile_play_fraction_matrix: ProfilePlayFractionMatrix
    inequality_matrix: InequalityMatrix
    inequality_rhs: InequalityRhs
    equality_matrix: EqualityMatrix
    equality_rhs: EqualityRhs


def calculate_simulation(config: SimulationConfig) -> SimulationResult:
    """Calculate steady-state queue times and assigned roles for all profiles.

    Pipeline
    --------
    1. Build the fixed 20-profile constraint system (:func:`_build_system`).
    2. Use HiGHS to find a feasible assignment with strictly positive play
       fraction for every profile (:func:`_initial_feasible_values`).
    3. Minimize population-weighted queue time with SLSQP, then minimize
       autofill share and secondary share within the configured queue-time
       tolerance, then minimize queue time again with those shares fixed
       (:func:`_solve_lexicographic_program`).
    4. Convert each profile's ``u_j`` into queue minutes and its ``z_{j,a}``
       variables into assigned-role percentages (:func:`_role_share_percentages`).
    """
    shares = config.role_preferences.profiles()
    system = _build_system(shares, config)
    initial_values = _initial_feasible_values(system)
    tolerance_games = (
        config.rules.overall_queue_time_tolerance_minutes
        / config.rules.game_duration_minutes
    )
    values = _solve_lexicographic_program(
        system,
        initial_values,
        tolerance_games,
    )
    play_fractions = _profile_play_fractions(values, system.profile_indices)

    profile_results: list[ProfileResult] = []
    for profile_index, share in enumerate(shares):
        play_fraction = float(play_fractions[profile_index])
        if play_fraction <= _EPSILON:
            msg = f"Role profile {share.profile} cannot be matched"
            raise InfeasibleMatchmakingError(msg)
        wait_games = max(0.0, 1.0 / play_fraction - 1.0)
        average_queue_minutes = wait_games * config.rules.game_duration_minutes
        profile_results.append(
            ProfileResult(
                profile=share.profile,
                population_percent=share.percent,
                average_queue_minutes=average_queue_minutes,
                assigned_role_shares=_role_share_percentages(
                    values,
                    system.variables,
                    profile_index,
                    play_fraction,
                ),
            )
        )

    overall_average = math.fsum(
        result.population_percent / 100.0 * result.average_queue_minutes
        for result in profile_results
    )
    game_rate = float(np.dot(_game_rate_coefficients(system), values))
    if game_rate <= _EPSILON:
        msg = "Calculated population game rate is not positive"
        raise InfeasibleMatchmakingError(msg)
    secondary_share = (
        float(
            np.dot(
                _outcome_rate_coefficients(system, AssignmentOutcome.SECONDARY),
                values,
            )
        )
        / game_rate
    )
    autofill_share = (
        float(
            np.dot(
                _outcome_rate_coefficients(system, AssignmentOutcome.AUTOFILL),
                values,
            )
        )
        / game_rate
    )
    return SimulationResult(
        overall_average_queue_minutes=overall_average,
        average_secondaries_per_match=secondary_share * PLAYERS_PER_MATCH,
        average_autofills_per_match=autofill_share * PLAYERS_PER_MATCH,
        profiles=tuple(profile_results),
    )


def _build_system(
    shares: tuple[ProfileShare, ...],
    config: SimulationConfig,
) -> _System:
    """Build profile metadata and the linear constraint matrices.

    ``shares`` contains all 20 profiles in enum order.  The returned matrices
    keep fixed dimensions (20 profiles, 100 assignment columns) and encode:

    * play fraction limit: ``u_j = sum_a z_{j,a} <= 1`` for every profile ``j``;
    * role demand: for four roles,
      ``sum_{j,a: role(a)=r} w_j z_{j,a} = (1/5) * G`` in homogeneous form;
    * secondary cap:
      ``sum_{j,a: outcome(a)=secondary} w_j z_{j,a} <= q_s * G``;
    * autofill cap:
      ``sum_{j,a: outcome(a)=autofill} w_j z_{j,a} <= q_a * G``.

    The off-role caps are upper bounds: actual secondary/autofill usage can be
    lower than the configured maximum.  Each ``w_j = percent_j / 100`` scales
    profile ``j``'s contribution: ``z_{j,a}`` is an intensity per player of
    that profile, so multiplying by the population fraction turns it into a
    population-wide player-game rate.
    """
    # Example: index 0 is (Top, Jungle), index 1 is (Top, Mid), etc.
    profiles = tuple(share.profile for share in shares)
    # Example: w_0 = 4.25 / 100 = 0.0425.
    weights: ProfileWeightVector = np.array(
        [share.percent / 100.0 for share in shares],
        dtype=np.float64,
    )
    # Example for profile 0 (Top, Jungle): its five columns are
    # primary Top, secondary Jungle, autofill Mid, autofill ADC, autofill Support.
    variables = _build_variables(profiles)
    # Example: columns 0..4 map to profile 0, columns 5..9 map to profile 1, ...
    profile_indices: ProfileIndexVector = np.array(
        [variable.profile_index for variable in variables],
        dtype=np.int64,
    )

    # Row j has coefficient 1.0 on each of profile j's five z columns and 0.0
    # elsewhere.  Example row 0: [1, 1, 1, 1, 1, 0, ...]; row_0 . z = u_0.
    # The right-hand side bound _MAX_PLAY_FRACTION = 1.0 gives u_0 <= 1.
    profile_play_fraction_matrix: ProfilePlayFractionMatrix = np.zeros(
        (20, 100), dtype=np.float64
    )
    for variable_index, variable in enumerate(variables):
        profile_play_fraction_matrix[variable.profile_index, variable_index] = 1.0

    # Role row example (role = Top): for profile (Top, Mid) with w = 0.065,
    # its primary-Top column gets 0.065 * (1.0 - 0.2) = 0.052 and its
    # secondary-Mid column gets 0.065 * (0.0 - 0.2) = -0.013.  Setting the
    # weighted role sum minus 0.2 * G to 0 enforces Top share = 20% of G.
    equality_rows: list[AssignmentVector] = []
    role_share = 1.0 / len(Role)
    for role in tuple(Role)[:-1]:
        equality_rows.append(
            np.array(
                [
                    weights[variable.profile_index]
                    * ((1.0 if variable.role is role else 0.0) - role_share)
                    for variable in variables
                ],
                dtype=np.float64,
            )
        )

    # Example (secondary cap, q_s = 0.09): a secondary-assignment column of
    # profile (Top, Mid) with w = 0.065 gets coefficient 0.065 * (1 - 0.09)
    # = 0.05915; its primary and autofill columns get 0.065 * (0 - 0.09)
    # = -0.00585.  Row . z <= 0 is equivalent to secondary share <= 9% of G.
    quota_targets = (
        (AssignmentOutcome.SECONDARY, config.rules.secondary_assignment_share),
        (AssignmentOutcome.AUTOFILL, config.rules.autofill_assignment_share),
    )
    quota_rows: list[AssignmentVector] = [
        np.array(
            [
                weights[variable.profile_index]
                * ((1.0 if variable.outcome is outcome else 0.0) - target)
                for variable in variables
            ],
            dtype=np.float64,
        )
        for outcome, target in quota_targets
    ]

    inequality_matrix: InequalityMatrix = np.vstack(
        [profile_play_fraction_matrix, *quota_rows]
    )
    inequality_rhs: InequalityRhs = np.concatenate(
        [
            np.full(len(profiles), _MAX_PLAY_FRACTION, dtype=np.float64),
            np.zeros(len(quota_rows), dtype=np.float64),
        ]
    )
    equality_matrix: EqualityMatrix = np.vstack(equality_rows)
    equality_rhs: EqualityRhs = np.zeros((4,), dtype=np.float64)
    return _System(
        profiles=profiles,
        weights=weights,
        variables=variables,
        profile_indices=profile_indices,
        profile_play_fraction_matrix=profile_play_fraction_matrix,
        inequality_matrix=inequality_matrix,
        inequality_rhs=inequality_rhs,
        equality_matrix=equality_matrix,
        equality_rhs=equality_rhs,
    )


def _build_variables(
    profiles: tuple[RoleProfile, ...],
) -> tuple[_AssignmentVariable, ...]:
    """Create assignment variables in deterministic column order.

    Each profile contributes ``len(Role) = 5`` columns: primary role,
    secondary role, then one autofill column for each of the other three
    roles in ``Role`` order.  For 20 profiles this is ``20 * 5 = 100``
    columns.

    Concrete example for profile ``(Top, Mid)``: the five columns are
    ``(primary, Top)``, ``(secondary, Mid)``, ``(autofill, Jungle)``,
    ``(autofill, ADC)``, and ``(autofill, Support)``.  Their values sum to
    ``u_{Top/Mid}``, the fraction of a Top/Mid player's game-duration cycles
    spent playing.
    """
    variables: list[_AssignmentVariable] = []
    for profile_index, profile in enumerate(profiles):
        variables.append(
            _AssignmentVariable(
                profile_index=profile_index,
                role=profile.primary,
                outcome=AssignmentOutcome.PRIMARY,
            )
        )
        variables.append(
            _AssignmentVariable(
                profile_index=profile_index,
                role=profile.secondary,
                outcome=AssignmentOutcome.SECONDARY,
            )
        )
        for role in Role:
            if role not in (profile.primary, profile.secondary):
                variables.append(
                    _AssignmentVariable(
                        profile_index=profile_index,
                        role=role,
                        outcome=AssignmentOutcome.AUTOFILL,
                    )
                )
    return tuple(variables)


def _initial_feasible_values(system: _System) -> AssignmentVector:
    """Find a strictly positive feasible assignment using HiGHS.

    The LP has variables ``(z, t)`` where ``z`` are the assignment
    intensities (100 entries) and ``t`` is a common lower bound on all
    profile play fractions.  It maximizes ``t`` subject to:

    * the play-fraction and off-role cap inequalities ``A_ub z <= b_ub``;
    * ``sum_a z_{j,a} >= t`` for each profile ``j`` (so every profile starts
      with positive play fraction);
    * the role-demand equalities ``A_eq z = 0``.

    The LP is written as ``minimize -t`` and solved with HiGHS via
    ``scipy.optimize.linprog``.  A positive ``t`` certifies a feasible
    assignment for every role profile; a non-positive ``t`` marks the
    configuration as infeasible.
    """
    variable_count = len(system.variables)
    profile_count = len(system.profiles)
    inequality_row_count = system.inequality_matrix.shape[0]
    padded_inequality = np.hstack(
        [
            system.inequality_matrix,
            np.zeros((inequality_row_count, 1), dtype=np.float64),
        ]
    )
    fairness = np.hstack(
        [
            -system.profile_play_fraction_matrix,
            np.full((profile_count, 1), _MAX_PLAY_FRACTION, dtype=np.float64),
        ]
    )
    inequality_matrix = np.vstack([padded_inequality, fairness])
    inequality_rhs = np.concatenate(
        [
            system.inequality_rhs,
            np.zeros(profile_count, dtype=np.float64),
        ]
    )
    equality_matrix = np.hstack(
        [
            system.equality_matrix,
            np.zeros((system.equality_matrix.shape[0], 1), dtype=np.float64),
        ]
    )
    objective = np.zeros(variable_count + 1, dtype=np.float64)
    objective[-1] = -1.0

    result = linprog(
        objective,
        A_ub=inequality_matrix,
        b_ub=inequality_rhs,
        A_eq=equality_matrix,
        b_eq=system.equality_rhs,
        bounds=(0.0, None),
        method="highs",
    )
    values = None if result.x is None else np.asarray(result.x, dtype=np.float64)
    if not result.success or values is None or float(values[-1]) <= _EPSILON:
        msg = (
            "Role preferences and secondary/autofill budgets cannot fill all "
            "five roles for every role profile"
        )
        raise InfeasibleMatchmakingError(msg)
    return values[:variable_count]


def _profile_play_fractions(
    values: FloatVector,
    profile_indices: IntVector,
) -> PlayFractionVector:
    """Aggregate ``z`` columns into the 20 profile play fractions ``u_j``.

    ``values`` has shape ``(100,)`` and ``profile_indices`` has shape ``(100,)``
    mapping each column to its profile index.  The result has shape ``(20,)``
    with ``u_j = sum_{a in profile j} z_{j,a}``.
    """
    # bincount with minlength=20 returns shape (20,) when indices are 0..19.
    return cast(
        "PlayFractionVector",
        np.bincount(profile_indices, weights=values, minlength=20),
    )


def _safe_play_fractions(system: _System, values: FloatVector) -> FloatVector:
    """Return profile play fractions with a small positive floor for SLSQP."""
    play_fractions = _profile_play_fractions(values, system.profile_indices)
    return np.maximum(play_fractions, _EPSILON)


def _queue_time_objective(system: _System, values: FloatVector) -> float:
    """Return ``F(z) = sum_j w_j / u_j`` (average cycle time in games)."""
    play_fractions = _safe_play_fractions(system, values)
    return float(np.sum(system.weights / play_fractions))


def _queue_time_gradient(system: _System, values: FloatVector) -> FloatVector:
    """Return the 100-column gradient of ``F(z)`` with respect to each z."""
    play_fractions = _safe_play_fractions(system, values)
    profile_gradient = -system.weights / (play_fractions * play_fractions)
    return profile_gradient[system.profile_indices]


def _game_rate_coefficients(system: _System) -> AssignmentVector:
    """Return linear coefficients for ``G(z) = sum_j w_j u_j``."""
    return np.array(
        [system.weights[variable.profile_index] for variable in system.variables],
        dtype=np.float64,
    )


def _outcome_rate_coefficients(
    system: _System,
    outcome: AssignmentOutcome,
) -> AssignmentVector:
    """Return linear coefficients for an outcome's population rate."""
    return np.array(
        [
            system.weights[variable.profile_index]
            if variable.outcome is outcome
            else 0.0
            for variable in system.variables
        ],
        dtype=np.float64,
    )


def _outcome_share_objective(
    numerator_coefficients: FloatVector,
    game_rate_coefficients: FloatVector,
    values: FloatVector,
) -> float:
    """Return an outcome rate divided by total population game rate."""
    game_rate = max(float(np.dot(game_rate_coefficients, values)), _EPSILON)
    numerator = float(np.dot(numerator_coefficients, values))
    return numerator / game_rate


def _outcome_share_gradient(
    numerator_coefficients: FloatVector,
    game_rate_coefficients: FloatVector,
    values: FloatVector,
) -> FloatVector:
    """Return the gradient of ``(a . z) / (g . z)`` with respect to ``z``."""
    game_rate = max(float(np.dot(game_rate_coefficients, values)), _EPSILON)
    numerator = float(np.dot(numerator_coefficients, values))
    share = numerator / game_rate
    return (numerator_coefficients - share * game_rate_coefficients) / game_rate


def _share_limit_constraint(
    numerator_coefficients: FloatVector,
    game_rate_coefficients: FloatVector,
    maximum_share: float,
) -> LinearConstraint:
    """Return the linear constraint ``numerator / G <= maximum_share``."""
    row = numerator_coefficients - maximum_share * game_rate_coefficients
    return LinearConstraint(row.reshape(1, -1), -np.inf, 0.0)


def _run_slsqp(
    objective: Callable[[FloatVector], float],
    gradient: Callable[[FloatVector], FloatVector],
    start: FloatVector,
    constraints: tuple[LinearConstraint | NonlinearConstraint, ...],
) -> FloatVector:
    """Run SLSQP with the shared bounds and iteration options."""
    message = ""
    for ftol in _SLSQP_FTOLS:
        result = minimize(
            objective,
            start,
            jac=gradient,
            method="SLSQP",
            bounds=Bounds(0.0, np.inf),
            constraints=constraints,
            options={
                "maxiter": _MAX_OPTIMIZER_ITERATIONS,
                "ftol": ftol,
            },
        )
        if result.success:
            return np.maximum(np.asarray(result.x, dtype=np.float64), 0.0)
        message = str(result.message)
    msg = f"SLSQP optimization failed: {message}"
    raise OptimizationConvergenceError(msg)


def _solve_linearized_share(
    coefficients: FloatVector,
    start: FloatVector,
    constraints: tuple[LinearConstraint | NonlinearConstraint, ...],
) -> FloatVector:
    """Minimize one Dinkelbach linear subproblem."""

    def objective(values: FloatVector) -> float:
        return float(np.dot(coefficients, values))

    def gradient(_values: FloatVector) -> FloatVector:
        return coefficients

    return _run_slsqp(objective, gradient, start, constraints)


def _dinkelbach_share(
    numerator_coefficients: FloatVector,
    game_rate_coefficients: FloatVector,
    start: FloatVector,
    constraints: tuple[LinearConstraint | NonlinearConstraint, ...],
) -> FloatVector:
    """Minimize a linear-fractional share using Dinkelbach's method."""
    share = _outcome_share_objective(
        numerator_coefficients,
        game_rate_coefficients,
        start,
    )
    if share <= _SHARE_TOLERANCE:
        return start
    values = start
    for _ in range(_MAX_DINKELBACH_ITERATIONS):
        coefficients = numerator_coefficients - share * game_rate_coefficients
        updated = _solve_linearized_share(coefficients, values, constraints)
        updated_share = _outcome_share_objective(
            numerator_coefficients,
            game_rate_coefficients,
            updated,
        )
        if abs(updated_share - share) <= _SHARE_TOLERANCE:
            return updated
        values = updated
        share = updated_share
    msg = "Dinkelbach linear-fractional optimization did not converge"
    raise OptimizationConvergenceError(msg)


def _minimize_share(
    numerator_coefficients: FloatVector,
    game_rate_coefficients: FloatVector,
    start: FloatVector,
    constraints: tuple[LinearConstraint | NonlinearConstraint, ...],
) -> FloatVector:
    """Minimize an outcome share, falling back to Dinkelbach if needed."""

    def objective(values: FloatVector) -> float:
        return _outcome_share_objective(
            numerator_coefficients,
            game_rate_coefficients,
            values,
        )

    def gradient(values: FloatVector) -> FloatVector:
        return _outcome_share_gradient(
            numerator_coefficients,
            game_rate_coefficients,
            values,
        )

    try:
        return _run_slsqp(objective, gradient, start, constraints)
    except OptimizationConvergenceError:
        return _dinkelbach_share(
            numerator_coefficients,
            game_rate_coefficients,
            start,
            constraints,
        )


def _linear_constraints(system: _System) -> tuple[LinearConstraint, ...]:
    """Return the fixed play-limit, cap, and role-demand constraints."""
    return (
        LinearConstraint(
            system.inequality_matrix,
            -np.inf,
            system.inequality_rhs,
        ),
        LinearConstraint(
            system.equality_matrix,
            system.equality_rhs,
            system.equality_rhs,
        ),
    )


def _solve_lexicographic_program(
    system: _System,
    initial_values: FloatVector,
    tolerance_games: float,
) -> FloatVector:
    """Solve queue time, then off-role shares, then queue time again.

    Define the population player-game rate ``G(z) = sum_j w_j u_j``, the
    autofill rate ``A(z)``, and the secondary rate ``S(z)``.

    Stage 1 minimizes ``F(z) = sum_j w_j / u_j``, whose value minus one is
    average queue time in game-durations.  Its optimum is ``F*``.

    Stage 2 keeps ``F(z) <= F* + tolerance_games`` and minimizes the autofill
    share ``A(z) / G(z)``.  Its minimum is ``r_A*``.

    Stage 3 keeps the same queue-time bound and requires
    ``A(z) / G(z) <= r_A* + tolerance``, which is the linear constraint
    ``A(z) - (r_A* + tolerance) G(z) <= 0``, then minimizes the secondary
    share ``S(z) / G(z)``.  Its minimum is ``r_S*``.

    Stage 4 keeps the queue-time bound and both off-role share bounds and
    minimizes ``F(z)`` again, so tolerance is not left as unnecessary waiting.

    The tolerance is ``overall_queue_time_tolerance_minutes / L`` in
    game-durations, so the average queue-time allowance converts directly into
    a bound on ``F(z)``.
    """
    base_constraints = _linear_constraints(system)

    def queue_time_objective(values: FloatVector) -> float:
        return _queue_time_objective(system, values)

    def queue_time_gradient(values: FloatVector) -> FloatVector:
        return _queue_time_gradient(system, values)

    def queue_time_constraint_value(values: FloatVector) -> FloatVector:
        return np.array([_queue_time_objective(system, values)], dtype=np.float64)

    def queue_time_constraint_jacobian(values: FloatVector) -> FloatMatrix:
        return _queue_time_gradient(system, values).reshape(1, -1)

    baseline = _run_slsqp(
        queue_time_objective,
        queue_time_gradient,
        initial_values,
        base_constraints,
    )
    baseline_cycle_time = _queue_time_objective(system, baseline)
    queue_time_limit = baseline_cycle_time + tolerance_games
    queue_time_constraint = NonlinearConstraint(
        queue_time_constraint_value,
        -np.inf,
        queue_time_limit,
        jac=queue_time_constraint_jacobian,
    )
    tolerance_constraints: tuple[LinearConstraint | NonlinearConstraint, ...] = (
        *base_constraints,
        queue_time_constraint,
    )

    game_rate_coefficients = _game_rate_coefficients(system)
    autofill_coefficients = _outcome_rate_coefficients(
        system, AssignmentOutcome.AUTOFILL
    )
    secondary_coefficients = _outcome_rate_coefficients(
        system, AssignmentOutcome.SECONDARY
    )
    if (
        _outcome_share_objective(
            autofill_coefficients,
            game_rate_coefficients,
            baseline,
        )
        <= _SHARE_TOLERANCE
        and _outcome_share_objective(
            secondary_coefficients,
            game_rate_coefficients,
            baseline,
        )
        <= _SHARE_TOLERANCE
    ):
        return baseline

    autofill_result = _minimize_share(
        autofill_coefficients,
        game_rate_coefficients,
        baseline,
        tolerance_constraints,
    )
    minimum_autofill_share = _outcome_share_objective(
        autofill_coefficients,
        game_rate_coefficients,
        autofill_result,
    )
    autofill_limit_constraint = _share_limit_constraint(
        autofill_coefficients,
        game_rate_coefficients,
        minimum_autofill_share + _SHARE_TOLERANCE,
    )
    secondary_constraints: tuple[LinearConstraint | NonlinearConstraint, ...] = (
        *tolerance_constraints,
        autofill_limit_constraint,
    )

    secondary_result = _minimize_share(
        secondary_coefficients,
        game_rate_coefficients,
        autofill_result,
        secondary_constraints,
    )
    minimum_secondary_share = _outcome_share_objective(
        secondary_coefficients,
        game_rate_coefficients,
        secondary_result,
    )
    secondary_limit_constraint = _share_limit_constraint(
        secondary_coefficients,
        game_rate_coefficients,
        minimum_secondary_share + _SHARE_TOLERANCE,
    )
    final_constraints: tuple[LinearConstraint | NonlinearConstraint, ...] = (
        *secondary_constraints,
        secondary_limit_constraint,
    )
    final_values = _run_slsqp(
        queue_time_objective,
        queue_time_gradient,
        secondary_result,
        final_constraints,
    )
    try:
        return _smooth_secondary_assignments(
            system,
            final_values,
            autofill_coefficients,
        )
    except OptimizationConvergenceError:
        return final_values


def _smooth_secondary_assignments(
    system: _System,
    values: FloatVector,
    autofill_coefficients: FloatVector,
) -> FloatVector:
    """Spread secondary rates across profiles without changing queue times."""
    secondary_rate_coefficients = np.array(
        [
            system.weights[variable.profile_index]
            if variable.outcome is AssignmentOutcome.SECONDARY
            else 0.0
            for variable in system.variables
        ],
        dtype=np.float64,
    )
    if float(np.dot(secondary_rate_coefficients, values)) <= _SHARE_TOLERANCE:
        return values
    play_fractions = np.minimum(
        _profile_play_fractions(values, system.profile_indices),
        _MAX_PLAY_FRACTION,
    )
    autofill_rate = float(np.dot(autofill_coefficients, values))
    fixed_matrix = np.vstack(
        [
            system.profile_play_fraction_matrix,
            autofill_coefficients.reshape(1, -1),
        ]
    )
    fixed_rhs = np.concatenate([play_fractions, np.array([autofill_rate])])
    constraints: tuple[LinearConstraint | NonlinearConstraint, ...] = (
        *_linear_constraints(system),
        LinearConstraint(fixed_matrix, fixed_rhs, fixed_rhs),
    )

    def objective(current: FloatVector) -> float:
        rates = secondary_rate_coefficients * current
        return float(np.dot(rates, rates))

    def gradient(current: FloatVector) -> FloatVector:
        return 2.0 * secondary_rate_coefficients * secondary_rate_coefficients * current

    return _run_slsqp(objective, gradient, values, constraints)


def _role_share_percentages(
    values: FloatVector,
    variables: tuple[_AssignmentVariable, ...],
    profile_index: int,
    play_fraction: float,
) -> AssignedRoleShares:
    """Convert ``z`` columns of one profile into assigned-role percentages.

    For profile ``j`` and role ``r``:

        ``role_share_{j,r} = 100 * (sum_{a: role(a)=r} z_{j,a}) / u_j``.

    The five role percentages sum to 100%.  Example: for profile ``(Top, Mid)``,
    the ``top`` share equals ``100 * z_{j,(primary,Top)} / u_j`` and the ``mid``
    share equals ``100 * z_{j,(secondary,Mid)} / u_j``; the remaining three
    autofill columns are grouped into ``jungle``, ``adc``, and ``support``.
    """
    role_totals = [
        math.fsum(
            float(value)
            for variable, value in zip(variables, values, strict=True)
            if variable.profile_index == profile_index and variable.role is role
        )
        for role in Role
    ]
    percentages = _bounded_percentages(
        tuple(total / play_fraction * 100.0 for total in role_totals)
    )
    return AssignedRoleShares(
        top=percentages[0],
        jungle=percentages[1],
        mid=percentages[2],
        adc=percentages[3],
        support=percentages[4],
    )


def _bounded_percentages(values: tuple[float, ...]) -> tuple[float, ...]:
    """Clamp floating-point percentage noise to [0, 100] and preserve 100 total."""
    clamped = [min(100.0, max(0.0, value)) for value in values]
    residual = 100.0 - math.fsum(clamped)
    if abs(residual) > _RESIDUAL_TOLERANCE:
        largest_index = max(range(len(clamped)), key=clamped.__getitem__)
        clamped[largest_index] = min(100.0, max(0.0, clamped[largest_index] + residual))
    return tuple(clamped)
