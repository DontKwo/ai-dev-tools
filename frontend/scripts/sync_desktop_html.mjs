import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const frontendDir = path.resolve(scriptDir, "..");
const repoRoot = path.resolve(frontendDir, "..");
const builtHtmlPath = path.join(frontendDir, "dist", "index.html");
const targetDir = path.join(repoRoot, "scripts", "frontend_dist");
const targetHtmlPath = path.join(targetDir, "index.html");

if (!fs.existsSync(builtHtmlPath)) {
  throw new Error(`Missing Vite bundle at ${builtHtmlPath}`);
}

fs.mkdirSync(targetDir, { recursive: true });
const rawHtml = fs.readFileSync(builtHtmlPath, "utf-8").replace(/\r\n/g, "\n");
fs.writeFileSync(targetHtmlPath, rawHtml, "utf-8");
