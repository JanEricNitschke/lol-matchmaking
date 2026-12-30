"""Expose the matchmaking solver to the browser worker."""

from lol_matchmaking.config import SimulationConfig
from lol_matchmaking.steady_state import calculate_simulation


def solve_config(config_json: str) -> str:
    """Validate a JSON config, solve it, and return the result JSON."""
    config = SimulationConfig.model_validate_json(config_json)
    result = calculate_simulation(config)
    return result.model_dump_json()
