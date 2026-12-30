"""Result models for the matchmaking calculation."""

import math
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from lol_matchmaking.domain import (
    ROLE_PROFILES,
    Percent,
    RoleProfile,
    ensure_percent_total,
)

QueueMinutes = Annotated[
    float,
    Field(strict=True, ge=0.0, allow_inf_nan=False),
]
NonnegativeRate = Annotated[
    float,
    Field(strict=True, ge=0.0, allow_inf_nan=False),
]


class AssignedRoleShares(BaseModel):
    """Percentage share of games actually played in each role."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    top: Percent
    jungle: Percent
    mid: Percent
    adc: Percent
    support: Percent

    @model_validator(mode="after")
    def _validate_total(self) -> Self:
        """Require the role shares to sum to 100."""
        total = math.fsum((self.top, self.jungle, self.mid, self.adc, self.support))
        ensure_percent_total(total, "Assigned role share")
        return self


class ProfileResult(BaseModel):
    """Queueing and assignment result for one role profile."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    profile: RoleProfile
    population_percent: Percent
    average_queue_minutes: QueueMinutes
    assigned_role_shares: AssignedRoleShares


class SimulationResult(BaseModel):
    """Complete result for all ordered role profiles."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    overall_average_queue_minutes: QueueMinutes
    average_secondaries_per_match: NonnegativeRate
    average_autofills_per_match: NonnegativeRate
    profiles: tuple[ProfileResult, ...]

    @model_validator(mode="after")
    def _validate_profiles(self) -> Self:
        """Validate full profile coverage, population sum and weighted average."""
        expected = {(profile.primary, profile.secondary) for profile in ROLE_PROFILES}
        seen = [
            (result.profile.primary, result.profile.secondary)
            for result in self.profiles
        ]
        if len(seen) != len(expected) or set(seen) != expected:
            missing = sorted(
                (primary.value, secondary.value)
                for primary, secondary in expected - set(seen)
            )
            extra = sorted(
                (primary.value, secondary.value)
                for primary, secondary in set(seen) - expected
            )
            msg = (
                "SimulationResult must contain every primary/secondary profile once; "
                f"missing={missing}, extra={extra}"
            )
            raise ValueError(msg)
        total_population = math.fsum(
            result.population_percent for result in self.profiles
        )
        ensure_percent_total(total_population, "Profile population")
        weighted_average = math.fsum(
            result.population_percent / 100.0 * result.average_queue_minutes
            for result in self.profiles
        )
        if not math.isclose(
            self.overall_average_queue_minutes,
            weighted_average,
            rel_tol=1e-9,
            abs_tol=1e-9,
        ):
            msg = (
                "overall_average_queue_minutes does not match the population-weighted "
                "profile average"
            )
            raise ValueError(msg)
        return self
