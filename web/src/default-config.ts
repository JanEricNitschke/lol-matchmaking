import type { SimulationConfig } from "./types";

export const DEFAULT_CONFIG: SimulationConfig = {
  rules: {
    avg_secondaries_per_match: 0.9,
    avg_autofills_per_match: 0.1,
    game_duration_minutes: 30.0,
    overall_queue_time_tolerance_minutes: 1.0,
  },
  role_preferences: {
    top: {
      primary_percent: 20.0,
      secondaries: {
        jungle: 21.25,
        mid: 32.5,
        adc: 25.0,
        support: 21.25,
      },
    },
    jungle: {
      primary_percent: 17.01,
      secondaries: {
        top: 24.103469,
        mid: 31.334508,
        adc: 24.103469,
        support: 20.458554,
      },
    },
    mid: {
      primary_percent: 25.98,
      secondaries: {
        top: 26.982294,
        jungle: 22.979215,
        adc: 27.059276,
        support: 22.979215,
      },
    },
    adc: {
      primary_percent: 20.0,
      secondaries: {
        top: 25.0,
        jungle: 21.25,
        mid: 32.5,
        support: 21.25,
      },
    },
    support: {
      primary_percent: 17.01,
      secondaries: {
        top: 24.103469,
        jungle: 20.458554,
        mid: 31.334508,
        adc: 24.103469,
      },
    },
  },
};
