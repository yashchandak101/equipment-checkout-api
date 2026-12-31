// Serves the exported web version, and passes /api on to the server. A phone calls the API
// directly, but a browser would refuse that from another address.
import { createReadStream, existsSync, statSync } from "node:fs";
import { createServer, request } from "node:http";
import { extname, join, normalize } from "node:path";

const FOLDER = join(import.meta.dirname, "../dist");
const API = new URL(process.env.API_URL ?? "http://localhost:8000");
const PORT = Number(process.env.PORT ?? 8090);
const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript",
  ".ttf": "font/ttf",
  ".png": "image/png",
  ".ico": "image/x-icon",
};

createServer((req, res) => {
  const { pathname } = new URL(req.url ?? "/", "http://localhost");
  if (pathname.startsWith("/api/")) {
    const options = { method: req.method, headers: { ...req.headers, host: API.host } };
    const passedOn = request(new URL(req.url ?? "/", API), options, (answer) => {
      res.writeHead(answer.statusCode ?? 502, answer.headers);
      answer.pipe(res);
    });
    passedOn.on("error", () => res.writeHead(502).end());
    req.pipe(passedOn);
    return;
  }
  const file = join(FOLDER, normalize(decodeURIComponent(pathname)));
  const found = existsSync(file) && statSync(file).isFile() ? file : join(FOLDER, "index.html");
  res.writeHead(200, { "Content-Type": TYPES[extname(found)] ?? "application/octet-stream" });
  createReadStream(found).pipe(res);
}).listen(PORT, () => console.log(`http://localhost:${PORT}`));
