"""Configuration models and JSON config loading."""

from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from lol_matchmaking.distributions import RolePreferenceDistribution  # noqa: TC001
from lol_matchmaking.domain import PLAYERS_PER_MATCH

_DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "lol_matchmaking.json"


class MatchmakingRules(BaseModel):
    """Policy knobs for a matchmaking scenario."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    avg_secondaries_per_match: float = Field(strict=True, ge=0.0, allow_inf_nan=False)
    avg_autofills_per_match: float = Field(strict=True, ge=0.0, allow_inf_nan=False)
    game_duration_minutes: float = Field(strict=True, gt=0.0, allow_inf_nan=False)
    overall_queue_time_tolerance_minutes: float = Field(
        strict=True,
        ge=0.0,
        allow_inf_nan=False,
    )

    @model_validator(mode="after")
    def _validate_off_role_budget(self) -> Self:
        """Reject off-role budgets larger than the match size."""
        if (
            self.avg_secondaries_per_match + self.avg_autofills_per_match
            > PLAYERS_PER_MATCH
        ):
            msg = (
                "Average secondary and autofill counts cannot exceed players per match"
            )
            raise ValueError(msg)
        return self

    @property
    def secondary_assignment_share(self) -> float:
        """Return the share of player-games assigned via the secondary role."""
        return self.avg_secondaries_per_match / PLAYERS_PER_MATCH

    @property
    def autofill_assignment_share(self) -> float:
        """Return the share of player-games assigned via autofill."""
        return self.avg_autofills_per_match / PLAYERS_PER_MATCH


class SimulationConfig(BaseModel):
    """Complete input configuration for a queue-time calculation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    role_preferences: RolePreferenceDistribution
    rules: MatchmakingRules

    @classmethod
    def from_json(cls, path: Path | None = None) -> Self:
        """Load and validate the configuration from a JSON file."""
        config_path = path if path is not None else _DEFAULT_CONFIG_PATH
        return cls.model_validate_json(config_path.read_text(encoding="utf-8"))
