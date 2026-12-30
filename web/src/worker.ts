import { PYTHON_SOURCES } from "./generated/python-sources";
import type {
  SimulationResult,
  WorkerRequest,
  WorkerResponse,
} from "./types";

const PYODIDE_VERSION = "314.0.8";
const PYODIDE_BASE = `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`;

interface PyodideFileSystem {
  mkdirTree(path: string): void;
  writeFile(path: string, data: Uint8Array): void;
}

interface PyodideRuntime {
  FS: PyodideFileSystem;
  loadPackage(packages: string[]): Promise<void>;
  runPython(code: string): unknown;
  runPythonAsync(code: string): Promise<unknown>;
  globals: {
    get(name: string): unknown;
  };
}

interface PyodideModule {
  loadPyodide(options: { indexURL: string }): Promise<PyodideRuntime>;
}

interface LoadedSolver {
  solve: (configJson: string) => unknown;
}

interface WorkerScope {
  onmessage: ((event: MessageEvent<WorkerRequest>) => void) | null;
  postMessage(message: WorkerResponse): void;
}

const scope = self as unknown as WorkerScope;
let solverPromise: Promise<LoadedSolver> | null = null;
let queue: Promise<void> = Promise.resolve();

function postStatus(requestId: number, message: string): void {
  scope.postMessage({ type: "status", requestId, message });
}

async function initializeSolver(requestId: number): Promise<LoadedSolver> {
  postStatus(requestId, "Loading Python runtime...");
  const pyodideModule = (await import(
    /* @vite-ignore */ `${PYODIDE_BASE}pyodide.mjs`
  )) as PyodideModule;
  const pyodide = await pyodideModule.loadPyodide({ indexURL: PYODIDE_BASE });

  postStatus(requestId, "Loading NumPy, SciPy, and Pydantic...");
  await pyodide.loadPackage(["numpy", "scipy", "pydantic"]);

  postStatus(requestId, "Loading matchmaking model...");
  pyodide.FS.mkdirTree("/app");
  const encoder = new TextEncoder();
  for (const [file, source] of Object.entries(PYTHON_SOURCES)) {
    const slashIndex = file.lastIndexOf("/");
    if (slashIndex >= 0) {
      pyodide.FS.mkdirTree(`/app/${file.slice(0, slashIndex)}`);
    }
    pyodide.FS.writeFile(`/app/${file}`, encoder.encode(source));
  }

  await pyodide.runPythonAsync("import sys\nsys.path.insert(0, '/app')\n");
  const bridgeSource = PYTHON_SOURCES["bridge.py"];
  if (bridgeSource === undefined) {
    throw new Error("Python solver bridge is missing from the build");
  }
  await pyodide.runPythonAsync(bridgeSource);

  const solve = pyodide.globals.get("solve_config");
  if (typeof solve !== "function") {
    throw new Error("Python solver bridge did not expose solve_config");
  }
  return { solve: solve as (configJson: string) => unknown };
}

async function loadSolver(requestId: number): Promise<LoadedSolver> {
  if (solverPromise === null) {
    solverPromise = initializeSolver(requestId).catch((error: unknown) => {
      solverPromise = null;
      throw error;
    });
  }
  return solverPromise;
}

function errorMessage(error: unknown): string {
  if (error instanceof Error) return error.message;
  return String(error);
}

async function handleRequest(request: WorkerRequest): Promise<void> {
  try {
    const solver = await loadSolver(request.requestId);
    postStatus(request.requestId, "Solving...");
    const raw = solver.solve(JSON.stringify(request.config));
    const resultJson = typeof raw === "string" ? raw : String(raw);
    const result = JSON.parse(resultJson) as SimulationResult;
    scope.postMessage({ type: "result", requestId: request.requestId, result });
  } catch (error) {
    scope.postMessage({
      type: "error",
      requestId: request.requestId,
      message: errorMessage(error),
    });
  }
}

scope.onmessage = (event: MessageEvent<WorkerRequest>) => {
  const request = event.data;
  if (request.type !== "solve") return;
  queue = queue.then(() => handleRequest(request));
};
