"""Role preference distributions for the matchmaking model."""

import math
from typing import Annotated, Final, Self

from pydantic import BaseModel, ConfigDict, Field, RootModel, model_validator

from lol_matchmaking.domain import (
    ROLE_PROFILES,
    Percent,
    Role,
    RoleProfile,
    ensure_percent_total,
)

MIN_PROFILE_PERCENT: Final[float] = 0.1
ProfilePercent = Annotated[
    float,
    Field(strict=True, ge=MIN_PROFILE_PERCENT, le=100.0, allow_inf_nan=False),
]


class ProfileShare(BaseModel):
    """Population percentage for one ordered primary/secondary role profile."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    profile: RoleProfile
    percent: ProfilePercent


class PrimaryRolePreference(BaseModel):
    """Overall primary-role percentage and relative secondary percentages."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    primary_percent: Percent
    secondaries: dict[Role, Percent]


def _joint_percent(primary_percent: float, secondary_percent: float) -> float:
    """Combine a primary percentage and a relative secondary percentage."""
    return round(primary_percent * secondary_percent / 100.0, 9)


class RolePreferenceDistribution(RootModel[dict[Role, PrimaryRolePreference]]):
    """Primary-role percentages with relative secondary-role percentages."""

    model_config = ConfigDict(frozen=True)

    @model_validator(mode="after")
    def _validate_distribution(self) -> Self:
        """Validate keys, sums, and the minimum joint profile percentage."""
        preferences = self.root
        if set(preferences) != set(Role):
            missing = sorted(role.value for role in set(Role) - set(preferences))
            extra = sorted(str(key) for key in set(preferences) - set(Role))
            msg = (
                "Role preferences must contain every primary role; "
                f"missing={missing}, extra={extra}"
            )
            raise ValueError(msg)
        for primary in Role:
            row = preferences[primary]
            allowed = set(Role) - {primary}
            if set(row.secondaries) != allowed:
                missing = sorted(role.value for role in allowed - set(row.secondaries))
                extra = sorted(str(key) for key in set(row.secondaries) - allowed)
                msg = (
                    f"Role preferences for primary={primary.value} must contain "
                    f"every other secondary role; missing={missing}, extra={extra}"
                )
                raise ValueError(msg)
        primary_total = math.fsum(row.primary_percent for row in preferences.values())
        ensure_percent_total(primary_total, "Primary role")
        for primary in Role:
            row = preferences[primary]
            secondary_total = math.fsum(row.secondaries.values())
            ensure_percent_total(
                secondary_total,
                f"Secondary role distribution for primary={primary.value}",
            )
            for secondary, secondary_percent in row.secondaries.items():
                joint = _joint_percent(row.primary_percent, secondary_percent)
                if joint < MIN_PROFILE_PERCENT:
                    msg = (
                        f"Role profile ({primary.value}, {secondary.value}) joint "
                        f"percentage must be at least {MIN_PROFILE_PERCENT}, "
                        f"got {joint!r}"
                    )
                    raise ValueError(msg)
        return self

    def profiles(self) -> tuple[ProfileShare, ...]:
        """Return all ordered primary/secondary role profiles in enum order."""
        return tuple(
            ProfileShare(
                profile=profile,
                percent=_joint_percent(
                    self.root[profile.primary].primary_percent,
                    self.root[profile.primary].secondaries[profile.secondary],
                ),
            )
            for profile in ROLE_PROFILES
        )
