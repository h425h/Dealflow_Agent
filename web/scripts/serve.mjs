// Serve dist/ with the same headers Vercel will send, so tests run under the real security policy.
import { createReadStream, existsSync, readFileSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join, normalize } from "node:path";

const port = Number(process.argv[2] ?? 4173);
const root = join(import.meta.dirname, "..", "dist");
const rules = JSON.parse(readFileSync(join(import.meta.dirname, "..", "vercel.json"), "utf8")).headers;
const types = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".json": "application/json",
  ".svg": "image/svg+xml", ".wasm": "application/wasm", ".woff2": "font/woff2", ".zip": "application/zip" };

createServer((req, res) => {
  const path = normalize(decodeURIComponent(new URL(req.url, "http://x").pathname));
  const file = join(root, path === "/" ? "index.html" : path);
  if (!file.startsWith(root) || !existsSync(file) || !statSync(file).isFile()) return void res.writeHead(404).end();
  for (const r of rules) if (new RegExp(`^${r.source}$`).test(path)) for (const h of r.headers) res.setHeader(h.key, h.value);
  res.setHeader("Content-Type", types[extname(file)] ?? "application/octet-stream");
  createReadStream(file).pipe(res);
}).listen(port, () => console.log(`http://localhost:${port}`));
