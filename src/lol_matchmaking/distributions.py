"""Role preference distributions for the matchmaking model."""

import math
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, RootModel, model_validator

from lol_matchmaking.domain import Role, RoleProfile

Percent = Annotated[
    float,
    Field(strict=True, ge=0.0, le=100.0, allow_inf_nan=False),
]


class ProfileShare(BaseModel):
    """Population percentage for one ordered primary/secondary role profile."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    profile: RoleProfile
    percent: Percent


class RolePreferenceDistribution(RootModel[dict[Role, dict[Role, Percent]]]):
    """Joint percentage distribution over ordered primary/secondary role profiles."""

    model_config = ConfigDict(frozen=True)

    @model_validator(mode="after")
    def _validate_distribution(self) -> Self:
        """Validate keys and require percentages to sum to 100."""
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
            if set(row) != allowed:
                missing = sorted(role.value for role in allowed - set(row))
                extra = sorted(str(key) for key in set(row) - allowed)
                msg = (
                    f"Role preferences for primary={primary.value} must contain "
                    f"every other secondary role; missing={missing}, extra={extra}"
                )
                raise ValueError(msg)
        total = math.fsum(
            value for row in preferences.values() for value in row.values()
        )
        if not math.isclose(total, 100.0, rel_tol=0.0, abs_tol=1e-6):
            msg = f"Role preference percentages must sum to 100, got {total:g}"
            raise ValueError(msg)
        return self

    def profiles(self) -> tuple[ProfileShare, ...]:
        """Return all ordered primary/secondary role profiles in enum order."""
        return tuple(
            ProfileShare(
                profile=RoleProfile(primary=primary, secondary=secondary),
                percent=self.root[primary][secondary],
            )
            for primary in Role
            for secondary in Role
            if primary is not secondary
        )
