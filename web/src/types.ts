export const ROLES = ["top", "jungle", "mid", "adc", "support"] as const;

export type Role = (typeof ROLES)[number];

export const ROLE_LABELS: Record<Role, string> = {
  top: "Top",
  jungle: "Jungle",
  mid: "Mid",
  adc: "ADC",
  support: "Support",
};

export interface MatchmakingRules {
  avg_secondaries_per_match: number;
  avg_autofills_per_match: number;
  game_duration_minutes: number;
  overall_queue_time_tolerance_minutes: number;
}

export interface RolePreferenceEntry {
  primary_percent: number;
  secondaries: Partial<Record<Role, number>>;
}

export interface SimulationConfig {
  rules: MatchmakingRules;
  role_preferences: Record<Role, RolePreferenceEntry>;
}

export interface AssignedRoleShares {
  top: number;
  jungle: number;
  mid: number;
  adc: number;
  support: number;
}

export interface RoleProfile {
  primary: Role;
  secondary: Role;
}

export interface ProfileResult {
  profile: RoleProfile;
  population_percent: number;
  average_queue_minutes: number;
  assigned_role_shares: AssignedRoleShares;
}

export interface SimulationResult {
  overall_average_queue_minutes: number;
  average_secondaries_per_match: number;
  average_autofills_per_match: number;
  profiles: ProfileResult[];
}

export interface SolveRequest {
  type: "solve";
  requestId: number;
  baseUrl: string;
  config: SimulationConfig;
}

export interface StatusMessage {
  type: "status";
  requestId: number;
  message: string;
}

export interface ResultMessage {
  type: "result";
  requestId: number;
  result: SimulationResult;
}

export interface ErrorMessage {
  type: "error";
  requestId: number;
  message: string;
}

export type WorkerRequest = SolveRequest;
export type WorkerResponse = StatusMessage | ResultMessage | ErrorMessage;
