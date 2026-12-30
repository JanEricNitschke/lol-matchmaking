import {
  copyFileSync,
  mkdirSync,
  readdirSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const webDir = fileURLToPath(new URL("..", import.meta.url));
const repoRoot = dirname(webDir);
const publicDir = join(webDir, "public");
const pyDir = join(publicDir, "py");
const packageDir = join(pyDir, "lol_matchmaking");

rmSync(publicDir, { recursive: true, force: true });
mkdirSync(packageDir, { recursive: true });

const pythonSourceDir = join(repoRoot, "src", "lol_matchmaking");
const pythonFiles = readdirSync(pythonSourceDir, { withFileTypes: true })
  .filter((entry) => entry.isFile() && entry.name.endsWith(".py"))
  .map((entry) => entry.name)
  .sort();

for (const fileName of pythonFiles) {
  copyFileSync(join(pythonSourceDir, fileName), join(packageDir, fileName));
}
copyFileSync(join(webDir, "python", "bridge.py"), join(pyDir, "bridge.py"));

const pyManifest = {
  files: [
    "bridge.py",
    ...pythonFiles.map((fileName) => `lol_matchmaking/${fileName}`),
  ],
};
writeFileSync(
  join(pyDir, "manifest.json"),
  `${JSON.stringify(pyManifest, null, 2)}\n`,
);
