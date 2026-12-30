"""Entry point for the League of Legends matchmaking queue-time model.

Run with either ``uv run lol-matchmaking`` or ``uv run python -m lol_matchmaking``.
An optional positional argument selects a config file instead of
``lol_matchmaking.json``.
"""

import sys
from pathlib import Path
from typing import TYPE_CHECKING

from lol_matchmaking.config import SimulationConfig
from lol_matchmaking.domain import PLAYERS_PER_MATCH
from lol_matchmaking.steady_state import (
    InfeasibleMatchmakingError,
    calculate_simulation,
)

if TYPE_CHECKING:
    from lol_matchmaking.results import ProfileResult, SimulationResult


def main() -> int:
    """Load configuration, solve the model, print the report, return exit code."""
    args = sys.argv[1:]
    if len(args) > 1:
        print("Usage: lol-matchmaking [CONFIG_PATH]", file=sys.stderr)
        return 2
    config_path = Path(args[0]) if args else None
    try:
        result = run(config_path)
    except InfeasibleMatchmakingError as error:
        print(f"Infeasible configuration: {error}", file=sys.stderr)
        return 1
    print(format_result(result), end="")
    return 0


def run(config_path: Path | None = None) -> SimulationResult:
    """Load the selected config and calculate the simulation result."""
    config = SimulationConfig.from_json(config_path)
    return calculate_simulation(config)


def format_result(result: SimulationResult) -> str:
    """Render the overall and per-profile results as a plain-text table."""
    secondary_percent = result.average_secondaries_per_match / PLAYERS_PER_MATCH * 100
    autofill_percent = result.average_autofills_per_match / PLAYERS_PER_MATCH * 100
    lines = [
        f"Overall average queue time: {result.overall_average_queue_minutes:.2f} min",
        (
            f"Actual average secondaries per match: "
            f"{result.average_secondaries_per_match:.3f} "
            f"({secondary_percent:.2f}% of player-games)"
        ),
        (
            f"Actual average autofills per match: "
            f"{result.average_autofills_per_match:.3f} "
            f"({autofill_percent:.2f}% of player-games)"
        ),
        "",
        (
            f"{'Primary':<7} {'Secondary':<9} {'Pop %':>7} {'Queue min':>10} "
            f"{'Top %':>7} {'Jungle %':>8} {'Mid %':>7} {'ADC %':>7} {'Support %':>10}"
        ),
        "-" * 80,
    ]
    lines.extend(_format_profile_row(profile) for profile in result.profiles)
    return "\n".join(lines) + "\n"


def _format_profile_row(result: ProfileResult) -> str:
    """Render one profile row."""
    primary = result.profile.primary.name
    secondary = result.profile.secondary.name
    shares = result.assigned_role_shares
    return (
        f"{primary:<7} {secondary:<9} {result.population_percent:7.2f} "
        f"{result.average_queue_minutes:10.2f} "
        f"{shares.top:7.1f} {shares.jungle:8.1f} {shares.mid:7.1f} "
        f"{shares.adc:7.1f} {shares.support:10.1f}"
    )
