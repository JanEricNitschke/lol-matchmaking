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

interface PyManifest {
  files: string[];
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

async function fetchText(url: string): Promise<string> {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`Failed to fetch ${url}: ${response.status} ${response.statusText}`);
  }
  return response.text();
}

async function fetchBytes(url: string): Promise<Uint8Array> {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`Failed to fetch ${url}: ${response.status} ${response.statusText}`);
  }
  return new Uint8Array(await response.arrayBuffer());
}

async function fetchJson<T>(url: string): Promise<T> {
  return JSON.parse(await fetchText(url)) as T;
}

async function initializeSolver(
  baseUrl: string,
  requestId: number,
): Promise<LoadedSolver> {
  postStatus(requestId, "Loading Python runtime (first run downloads the solver)...");
  const pyodideModule = (await import(
    /* @vite-ignore */ `${PYODIDE_BASE}pyodide.mjs`
  )) as PyodideModule;
  const pyodide = await pyodideModule.loadPyodide({ indexURL: PYODIDE_BASE });

  postStatus(requestId, "Loading NumPy, SciPy, and Pydantic...");
  await pyodide.loadPackage(["numpy", "scipy", "pydantic"]);

  postStatus(requestId, "Loading matchmaking model...");
  const manifest = await fetchJson<PyManifest>(`${baseUrl}py/manifest.json`);
  pyodide.FS.mkdirTree("/app");
  await Promise.all(
    manifest.files.map(async (file) => {
      const bytes = await fetchBytes(`${baseUrl}py/${file}`);
      const slashIndex = file.lastIndexOf("/");
      if (slashIndex >= 0) {
        pyodide.FS.mkdirTree(`/app/${file.slice(0, slashIndex)}`);
      }
      pyodide.FS.writeFile(`/app/${file}`, bytes);
    }),
  );

  await pyodide.runPythonAsync("import sys\nsys.path.insert(0, '/app')\n");
  await pyodide.runPythonAsync(await fetchText(`${baseUrl}py/bridge.py`));

  const solve = pyodide.globals.get("solve_config");
  if (typeof solve !== "function") {
    throw new Error("Python solver bridge did not expose solve_config");
  }
  return { solve: solve as (configJson: string) => unknown };
}

async function loadSolver(baseUrl: string, requestId: number): Promise<LoadedSolver> {
  if (solverPromise === null) {
    solverPromise = initializeSolver(baseUrl, requestId).catch((error: unknown) => {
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
    const solver = await loadSolver(request.baseUrl, request.requestId);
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
