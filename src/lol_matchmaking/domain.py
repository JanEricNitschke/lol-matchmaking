"""Core domain types for the League of Legends matchmaking model."""

import math
from enum import StrEnum
from typing import Annotated, Final, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Percent = Annotated[
    float,
    Field(strict=True, ge=0.0, le=100.0, allow_inf_nan=False),
]
PERCENT_TOTAL: Final[float] = 100.0
PERCENT_TOTAL_TOLERANCE: Final[float] = 1e-6


def ensure_percent_total(total: float, subject: str) -> None:
    """Raise if percentages do not sum to 100 within tolerance."""
    if not math.isclose(
        total,
        PERCENT_TOTAL,
        rel_tol=0.0,
        abs_tol=PERCENT_TOTAL_TOLERANCE,
    ):
        msg = f"{subject} percentages must sum to 100, got {total!r}"
        raise ValueError(msg)


class Role(StrEnum):
    """The five standard Summoner's Rift roles."""

    TOP = "top"
    JUNGLE = "jungle"
    MID = "mid"
    ADC = "adc"
    SUPPORT = "support"


class AssignmentOutcome(StrEnum):
    """How a player was assigned to their role in a match."""

    PRIMARY = "primary"
    SECONDARY = "secondary"
    AUTOFILL = "autofill"


TEAM_SIZE: Final[int] = len(Role)
PLAYERS_PER_MATCH: Final[int] = TEAM_SIZE * 2


class RoleProfile(BaseModel):
    """A player's selected primary and secondary roles."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    primary: Role
    secondary: Role

    @model_validator(mode="after")
    def _validate_distinct_roles(self) -> Self:
        """Reject profiles that select the same role twice."""
        if self.primary is self.secondary:
            msg = "Primary and secondary roles must differ"
            raise ValueError(msg)
        return self


ROLE_PROFILES: Final[tuple[RoleProfile, ...]] = tuple(
    RoleProfile(primary=primary, secondary=secondary)
    for primary in Role
    for secondary in Role
    if primary is not secondary
)
