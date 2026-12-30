import "./style.css";
import { DEFAULT_CONFIG } from "./default-config";
import {
  ROLES,
  ROLE_LABELS,
  type MatchmakingRules,
  type ProfileResult,
  type Role,
  type SimulationResult,
  type WorkerResponse,
} from "./types";
import {
  PERCENT_TOTAL,
  PERCENT_TOTAL_TOLERANCE,
  PLAYERS_PER_MATCH,
  configFromState,
  primaryTotal,
  secondaryRowTotal,
  stateFromConfig,
  validateState,
  type EditorState,
} from "./validation";

interface RuleField {
  key: keyof MatchmakingRules;
  label: string;
  hint: string;
  min: string;
}

const RULE_FIELDS: readonly RuleField[] = [
  {
    key: "avg_secondaries_per_match",
    label: "Max secondaries / match",
    hint: "Max avg players per match assigned to their secondary role.",
    min: "0",
  },
  {
    key: "avg_autofills_per_match",
    label: "Max autofills / match",
    hint: "Max avg players per match assigned outside primary and secondary.",
    min: "0",
  },
  {
    key: "game_duration_minutes",
    label: "Game duration (min)",
    hint: "Length of one game, used to convert waiting time into minutes.",
    min: "0",
  },
  {
    key: "overall_queue_time_tolerance_minutes",
    label: "Queue-time tolerance (min)",
    hint: "Allowed rise in average queue time to reduce off-role usage; 0 = pure queue-time priority.",
    min: "0",
  },
];

function getElement<T extends HTMLElement>(id: string): T {
  const element = document.getElementById(id);
  if (element === null) throw new Error(`Missing element #${id}`);
  return element as T;
}

const runButton = getElement<HTMLButtonElement>("run-button");
const validationErrors = getElement<HTMLDivElement>("validation-errors");
const resultError = getElement<HTMLDivElement>("result-error");
const resultStatus = getElement<HTMLSpanElement>("result-status");
const resultsPlaceholder = getElement<HTMLDivElement>("results-placeholder");
const resultsContent = getElement<HTMLDivElement>("results-content");
const rulesInputs = getElement<HTMLDivElement>("rules-inputs");
const primaryInputs = getElement<HTMLDivElement>("primary-inputs");
const secondaryInputs = getElement<HTMLDivElement>("secondary-inputs");
const summaryCards = getElement<HTMLDivElement>("summary-cards");
const resultBody = getElement<HTMLTableSectionElement>("result-body");
const resultFooter = getElement<HTMLTableSectionElement>("result-footer");

const ruleInputMap = new Map<keyof MatchmakingRules, HTMLInputElement>();
const primaryInputMap = new Map<Role, HTMLInputElement>();
const secondaryInputMap = new Map<Role, Map<Role, HTMLInputElement>>();
const secondaryTotalMap = new Map<Role, HTMLSpanElement>();
let primaryTotalElement: HTMLSpanElement | null = null;

let state: EditorState = stateFromConfig(DEFAULT_CONFIG);

const worker = new Worker(new URL("./worker.ts", import.meta.url), {
  type: "module",
});

let latestRequestId = 0;
let busy = false;
let currentErrors: string[] = [];

function formatInputNumber(value: number): string {
  return Number.isFinite(value) ? String(value) : "";
}

function formatTotal(value: number): string {
  return Number.isFinite(value) ? `${value.toFixed(2)}%` : "—";
}

function formatFixed(value: number, digits: number): string {
  return Number.isFinite(value) ? value.toFixed(digits) : "—";
}

function isPercentSumValid(value: number): boolean {
  return Math.abs(value - PERCENT_TOTAL) <= PERCENT_TOTAL_TOLERANCE;
}

function syncStateFromInputs(): void {
  for (const [key, input] of ruleInputMap) {
    state.rules[key] = input.valueAsNumber;
  }
  for (const [role, input] of primaryInputMap) {
    state.primary[role] = input.valueAsNumber;
  }
  for (const primary of ROLES) {
    const row = secondaryInputMap.get(primary);
    if (row === undefined) continue;
    for (const [secondary, input] of row) {
      state.secondary[primary][secondary] = input.valueAsNumber;
    }
  }
}

function updateIndicators(): void {
  if (primaryTotalElement !== null) {
    const total = primaryTotal(state);
    primaryTotalElement.textContent = `Sum: ${formatTotal(total)}`;
    primaryTotalElement.classList.toggle("invalid", !isPercentSumValid(total));
  }
  for (const primary of ROLES) {
    const indicator = secondaryTotalMap.get(primary);
    if (indicator === undefined) continue;
    const total = secondaryRowTotal(state, primary);
    indicator.textContent = formatTotal(total);
    indicator.classList.toggle("invalid", !isPercentSumValid(total));
  }
}

function renderValidationErrors(): void {
  validationErrors.replaceChildren();
  if (currentErrors.length === 0) {
    validationErrors.hidden = true;
    return;
  }
  validationErrors.hidden = false;
  const heading = document.createElement("strong");
  heading.textContent = "Fix these issues before running:";
  const list = document.createElement("ul");
  for (const error of currentErrors) {
    const item = document.createElement("li");
    item.textContent = error;
    list.append(item);
  }
  validationErrors.append(heading, list);
}

function updateValidation(): void {
  syncStateFromInputs();
  updateIndicators();
  currentErrors = validateState(state);
  renderValidationErrors();
  runButton.disabled = busy || currentErrors.length > 0;
}

function handleInput(): void {
  updateValidation();
}

function renderRules(): void {
  rulesInputs.replaceChildren();
  ruleInputMap.clear();
  for (const field of RULE_FIELDS) {
    const label = document.createElement("label");
    label.className = "field";
    label.title = field.hint;

    const text = document.createElement("span");
    text.className = "field-label";
    text.textContent = field.label;

    const input = document.createElement("input");
    input.type = "number";
    input.step = "any";
    input.min = field.min;
    input.addEventListener("input", handleInput);

    const hint = document.createElement("small");
    hint.className = "field-hint";
    hint.textContent = field.hint;

    ruleInputMap.set(field.key, input);
    label.append(text, input, hint);
    rulesInputs.append(label);
  }
}

function renderPrimaryInputs(): void {
  primaryInputs.replaceChildren();
  primaryInputMap.clear();
  for (const role of ROLES) {
    const label = document.createElement("label");
    label.className = "field compact";
    label.title = `${ROLE_LABELS[role]} primary role population percentage`;

    const text = document.createElement("span");
    text.className = "field-label";
    text.textContent = ROLE_LABELS[role];

    const input = document.createElement("input");
    input.type = "number";
    input.step = "any";
    input.min = "0";
    input.max = "100";
    input.addEventListener("input", handleInput);

    primaryInputMap.set(role, input);
    label.append(text, input);
    primaryInputs.append(label);
  }

  primaryTotalElement = document.createElement("span");
  primaryTotalElement.className = "sum-indicator";
  primaryInputs.append(primaryTotalElement);
}

function renderSecondaryInputs(): void {
  secondaryInputs.replaceChildren();
  secondaryInputMap.clear();
  secondaryTotalMap.clear();

  const table = document.createElement("table");
  table.className = "secondary-table";

  const thead = document.createElement("thead");
  const headerRow = document.createElement("tr");
  const corner = document.createElement("th");
  corner.scope = "col";
  corner.textContent = "Primary \\ Secondary";
  headerRow.append(corner);
  for (const secondary of ROLES) {
    const header = document.createElement("th");
    header.scope = "col";
    header.textContent = ROLE_LABELS[secondary];
    headerRow.append(header);
  }
  const totalHeader = document.createElement("th");
  totalHeader.scope = "col";
  totalHeader.textContent = "Row sum";
  headerRow.append(totalHeader);
  thead.append(headerRow);
  table.append(thead);

  const tbody = document.createElement("tbody");
  for (const primary of ROLES) {
    const row = document.createElement("tr");
    const rowHeader = document.createElement("th");
    rowHeader.scope = "row";
    rowHeader.textContent = ROLE_LABELS[primary];
    row.append(rowHeader);

    const rowInputs = new Map<Role, HTMLInputElement>();
    secondaryInputMap.set(primary, rowInputs);

    for (const secondary of ROLES) {
      const cell = document.createElement("td");
      if (secondary === primary) {
        cell.className = "diagonal";
        cell.textContent = "—";
      } else {
        const input = document.createElement("input");
        input.type = "number";
        input.step = "any";
        input.min = "0";
        input.max = "100";
        input.setAttribute(
          "aria-label",
          `${ROLE_LABELS[primary]} primary, ${ROLE_LABELS[secondary]} secondary percentage`,
        );
        input.addEventListener("input", handleInput);
        rowInputs.set(secondary, input);
        cell.append(input);
      }
      row.append(cell);
    }

    const totalCell = document.createElement("td");
    const totalIndicator = document.createElement("span");
    totalIndicator.className = "sum-indicator";
    secondaryTotalMap.set(primary, totalIndicator);
    totalCell.append(totalIndicator);
    row.append(totalCell);
    tbody.append(row);
  }
  table.append(tbody);
  secondaryInputs.append(table);
}

function populateInputs(): void {
  for (const [key, input] of ruleInputMap) {
    input.value = formatInputNumber(state.rules[key]);
  }
  for (const [role, input] of primaryInputMap) {
    input.value = formatInputNumber(state.primary[role]);
  }
  for (const primary of ROLES) {
    const row = secondaryInputMap.get(primary);
    if (row === undefined) continue;
    for (const [secondary, input] of row) {
      input.value = formatInputNumber(state.secondary[primary][secondary]);
    }
  }
  updateValidation();
}

function card(label: string, value: string, detail: string): HTMLElement {
  const element = document.createElement("article");
  element.className = "summary-card";
  const labelElement = document.createElement("span");
  labelElement.className = "summary-label";
  labelElement.textContent = label;
  const valueElement = document.createElement("strong");
  valueElement.className = "summary-value";
  valueElement.textContent = value;
  const detailElement = document.createElement("span");
  detailElement.className = "summary-detail";
  detailElement.textContent = detail;
  element.append(labelElement, valueElement, detailElement);
  return element;
}

function maxProfileDescription(
  maxQueue: number,
  profiles: readonly ProfileResult[],
): string {
  const tied = profiles.filter(
    (profile) => Math.abs(profile.average_queue_minutes - maxQueue) <= 1e-6,
  );
  if (tied.length === profiles.length) {
    return `All ${profiles.length} profiles tied`;
  }
  return tied
    .map(
      (profile) =>
        `${ROLE_LABELS[profile.profile.primary]} / ${ROLE_LABELS[profile.profile.secondary]}`,
    )
    .join(", ");
}

function renderResult(result: SimulationResult): void {
  const maxQueue = Math.max(
    ...result.profiles.map((profile) => profile.average_queue_minutes),
  );
  const secondaryPercent =
    (result.average_secondaries_per_match / PLAYERS_PER_MATCH) * 100;
  const autofillPercent =
    (result.average_autofills_per_match / PLAYERS_PER_MATCH) * 100;

  summaryCards.replaceChildren(
    card(
      "Overall average queue",
      `${formatFixed(result.overall_average_queue_minutes, 2)} min`,
      "Population-weighted average",
    ),
    card(
      "Max profile queue",
      `${formatFixed(maxQueue, 2)} min`,
      maxProfileDescription(maxQueue, result.profiles),
    ),
    card(
      "Actual secondaries",
      `${formatFixed(result.average_secondaries_per_match, 3)} / match`,
      `${formatFixed(secondaryPercent, 2)}% of player-games`,
    ),
    card(
      "Actual autofills",
      `${formatFixed(result.average_autofills_per_match, 3)} / match`,
      `${formatFixed(autofillPercent, 2)}% of player-games`,
    ),
  );

  resultBody.replaceChildren();
  for (const profile of result.profiles) {
    const row = document.createElement("tr");
    if (Math.abs(profile.average_queue_minutes - maxQueue) <= 1e-6) {
      row.classList.add("max-row");
    }
    const shares = profile.assigned_role_shares;
    const values: readonly [string, boolean][] = [
      [ROLE_LABELS[profile.profile.primary], false],
      [ROLE_LABELS[profile.profile.secondary], false],
      [formatFixed(profile.population_percent, 2), true],
      [formatFixed(profile.average_queue_minutes, 2), true],
      [formatFixed(shares.top, 1), true],
      [formatFixed(shares.jungle, 1), true],
      [formatFixed(shares.mid, 1), true],
      [formatFixed(shares.adc, 1), true],
      [formatFixed(shares.support, 1), true],
    ];
    for (const [text, numeric] of values) {
      const cell = document.createElement("td");
      cell.textContent = text;
      if (numeric) cell.className = "numeric";
      row.append(cell);
    }
    resultBody.append(row);
  }

  const populationTotal = result.profiles.reduce(
    (total, profile) => total + profile.population_percent,
    0,
  );
  const footerRow = document.createElement("tr");
  const footerLabel = document.createElement("td");
  footerLabel.colSpan = 2;
  footerLabel.textContent = "Total";
  const footerPopulation = document.createElement("td");
  footerPopulation.className = "numeric";
  footerPopulation.textContent = formatFixed(populationTotal, 2);
  footerRow.append(footerLabel, footerPopulation);
  for (let index = 0; index < 6; index += 1) {
    const cell = document.createElement("td");
    cell.className = "numeric";
    cell.textContent = "—";
    footerRow.append(cell);
  }
  resultFooter.replaceChildren(footerRow);

  resultsPlaceholder.hidden = true;
  resultsContent.hidden = false;
}

function clearResultError(): void {
  resultError.hidden = true;
  resultError.textContent = "";
}

function showResultError(message: string): void {
  resultError.hidden = false;
  resultError.textContent = message;
}

function setResultStatus(message: string): void {
  resultStatus.hidden = false;
  resultStatus.textContent = message;
}

function requestSolve(): void {
  updateValidation();
  if (currentErrors.length > 0) return;
  const requestId = ++latestRequestId;
  busy = true;
  runButton.disabled = true;
  runButton.textContent = "Running...";
  clearResultError();
  setResultStatus("Starting solver...");
  worker.postMessage({
    type: "solve",
    requestId,
    config: configFromState(state),
  });
}

worker.onmessage = (event: MessageEvent<WorkerResponse>) => {
  const message = event.data;
  if (message.requestId !== latestRequestId) return;
  if (message.type === "status") {
    setResultStatus(message.message);
    if (message.message.startsWith("Loading")) {
      runButton.textContent = "Loading...";
    } else if (message.message.startsWith("Solving")) {
      runButton.textContent = "Solving...";
    }
    return;
  }
  if (message.type === "result") {
    busy = false;
    runButton.textContent = "Run";
    clearResultError();
    renderResult(message.result);
    setResultStatus("Solved.");
    updateValidation();
    return;
  }
  busy = false;
  runButton.textContent = "Run";
  resultsPlaceholder.hidden = false;
  resultsPlaceholder.textContent = "Solver failed. Check the error above and run again.";
  resultsContent.hidden = true;
  showResultError(`Solver error: ${message.message}`);
  setResultStatus("Error.");
  updateValidation();
};

worker.onerror = (event: ErrorEvent) => {
  busy = false;
  runButton.textContent = "Run";
  resultsPlaceholder.hidden = false;
  resultsPlaceholder.textContent = "Solver failed. Check the error above and run again.";
  resultsContent.hidden = true;
  showResultError(`Worker error: ${event.message}`);
  setResultStatus("Error.");
  updateValidation();
};

function bootstrap(): void {
  renderRules();
  renderPrimaryInputs();
  renderSecondaryInputs();
  populateInputs();
  runButton.addEventListener("click", () => {
    requestSolve();
  });
  requestSolve();
}

bootstrap();
