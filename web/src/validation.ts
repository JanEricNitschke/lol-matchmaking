import {
  ROLES,
  type MatchmakingRules,
  type Role,
  type RolePreferenceEntry,
  type SimulationConfig,
} from "./types";

export const MIN_PROFILE_PERCENT = 0.1;
export const PERCENT_TOTAL = 100;
export const PERCENT_TOTAL_TOLERANCE = 1e-6;
export const PLAYERS_PER_MATCH = 10;

export interface EditorState {
  rules: MatchmakingRules;
  primary: Record<Role, number>;
  secondary: Record<Role, Record<Role, number>>;
}

export function emptyRoleRecord(): Record<Role, number> {
  const result = {} as Record<Role, number>;
  for (const role of ROLES) {
    result[role] = 0;
  }
  return result;
}

export function emptySecondaryMatrix(): Record<Role, Record<Role, number>> {
  const result = {} as Record<Role, Record<Role, number>>;
  for (const primary of ROLES) {
    result[primary] = emptyRoleRecord();
  }
  return result;
}

export function jointPercent(primaryPercent: number, secondaryPercent: number): number {
  return Math.round((primaryPercent * secondaryPercent) / 100 * 1e9) / 1e9;
}

export function stateFromConfig(config: SimulationConfig): EditorState {
  const primary = emptyRoleRecord();
  const secondary = emptySecondaryMatrix();
  for (const primaryRole of ROLES) {
    const preference = config.role_preferences[primaryRole];
    primary[primaryRole] = preference.primary_percent;
    for (const secondaryRole of ROLES) {
      if (secondaryRole === primaryRole) continue;
      secondary[primaryRole][secondaryRole] =
        preference.secondaries[secondaryRole] ?? 0;
    }
  }
  return {
    rules: { ...config.rules },
    primary,
    secondary,
  };
}

export function configFromState(state: EditorState): SimulationConfig {
  const rolePreferences = {} as Record<Role, RolePreferenceEntry>;
  for (const primary of ROLES) {
    const secondaries: Partial<Record<Role, number>> = {};
    for (const secondary of ROLES) {
      if (secondary === primary) continue;
      secondaries[secondary] = state.secondary[primary][secondary];
    }
    rolePreferences[primary] = {
      primary_percent: state.primary[primary],
      secondaries,
    };
  }
  return {
    rules: {
      avg_secondaries_per_match: state.rules.avg_secondaries_per_match,
      avg_autofills_per_match: state.rules.avg_autofills_per_match,
      game_duration_minutes: state.rules.game_duration_minutes,
      overall_queue_time_tolerance_minutes:
        state.rules.overall_queue_time_tolerance_minutes,
    },
    role_preferences: rolePreferences,
  };
}

function sumRecord(record: Record<Role, number>): number {
  let total = 0;
  for (const role of ROLES) {
    total += record[role];
  }
  return total;
}

export function primaryTotal(state: EditorState): number {
  return sumRecord(state.primary);
}

export function secondaryRowTotal(state: EditorState, primary: Role): number {
  return sumRecord(state.secondary[primary]);
}

function isCloseToHundred(value: number): boolean {
  return Math.abs(value - PERCENT_TOTAL) <= PERCENT_TOTAL_TOLERANCE;
}

function isFiniteNumber(value: number): boolean {
  return Number.isFinite(value);
}

export function validateState(state: EditorState): string[] {
  const errors: string[] = [];
  const rules = state.rules;

  if (!isFiniteNumber(rules.avg_secondaries_per_match) || rules.avg_secondaries_per_match < 0) {
    errors.push("Average secondaries per match must be a non-negative number.");
  }
  if (!isFiniteNumber(rules.avg_autofills_per_match) || rules.avg_autofills_per_match < 0) {
    errors.push("Average autofills per match must be a non-negative number.");
  }
  if (
    isFiniteNumber(rules.avg_secondaries_per_match) &&
    isFiniteNumber(rules.avg_autofills_per_match) &&
    rules.avg_secondaries_per_match + rules.avg_autofills_per_match >
      PLAYERS_PER_MATCH
  ) {
    errors.push("Secondary and autofill caps cannot sum to more than 10 players per match.");
  }
  if (!isFiniteNumber(rules.game_duration_minutes) || rules.game_duration_minutes <= 0) {
    errors.push("Game duration must be a positive number.");
  }
  if (
    !isFiniteNumber(rules.overall_queue_time_tolerance_minutes) ||
    rules.overall_queue_time_tolerance_minutes < 0
  ) {
    errors.push("Queue-time tolerance must be a non-negative number.");
  }

  for (const role of ROLES) {
    const value = state.primary[role];
    if (!isFiniteNumber(value) || value < 0 || value > 100) {
      errors.push(`Primary percentage for ${role} must be between 0 and 100.`);
    }
  }
  const total = primaryTotal(state);
  if (isFiniteNumber(total) && !isCloseToHundred(total)) {
    errors.push(`Primary percentages must sum to 100 (currently ${total.toFixed(6)}).`);
  }

  for (const primary of ROLES) {
    for (const secondary of ROLES) {
      if (secondary === primary) continue;
      const value = state.secondary[primary][secondary];
      if (!isFiniteNumber(value) || value < 0 || value > 100) {
        errors.push(
          `Secondary percentage for ${primary} -> ${secondary} must be between 0 and 100.`,
        );
      }
    }
    const rowTotal = secondaryRowTotal(state, primary);
    if (isFiniteNumber(rowTotal) && !isCloseToHundred(rowTotal)) {
      errors.push(
        `Secondary percentages for ${primary} must sum to 100 (currently ${rowTotal.toFixed(6)}).`,
      );
    }
  }

  for (const primary of ROLES) {
    const primaryValue = state.primary[primary];
    if (!isFiniteNumber(primaryValue)) continue;
    for (const secondary of ROLES) {
      if (secondary === primary) continue;
      const secondaryValue = state.secondary[primary][secondary];
      if (!isFiniteNumber(secondaryValue)) continue;
      const joint = jointPercent(primaryValue, secondaryValue);
      if (joint < MIN_PROFILE_PERCENT) {
        errors.push(
          `Joint profile (${primary}, ${secondary}) must be at least ${MIN_PROFILE_PERCENT}% (currently ${joint}).`,
        );
      }
    }
  }

  return errors;
}
