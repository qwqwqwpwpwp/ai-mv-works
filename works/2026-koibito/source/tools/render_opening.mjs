import { spawn } from "node:child_process";
import { EventEmitter, once } from "node:events";
import { mkdtemp, readFile, readdir, realpath, rm, stat } from "node:fs/promises";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const FONT_ROOT = String.raw`C:\Windows\Fonts`;
const DEADLINE_MS = 60_000;
const MIME = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".ttf": "font/ttf",
  ".otf": "font/otf",
  ".woff2": "font/woff2",
};

class NoWebGL2 extends Error {}

function log(message) {
  process.stderr.write(`${message}\n`);
}

function positiveInteger(name, value) {
  if (!/^\d+$/.test(value)) throw new Error(`--${name} must be a positive integer`);
  const n = Number(value);
  if (!Number.isSafeInteger(n) || n < 1) throw new Error(`--${name} must be a positive integer`);
  return n;
}

function options() {
  const { values } = parseArgs({
    options: {
      config: { type: "string" },
      times: { type: "string" },
      root: { type: "string", default: path.dirname(SCRIPT_DIR) },
      w: { type: "string" },
      h: { type: "string" },
      pages: { type: "string", default: "2" },
      gl: { type: "string", default: "auto" },
      page: { type: "string", default: "opening.html" },
      channels: { type: "string", default: "3" },
      selftest: { type: "boolean", default: false },
    },
  });
  if (!values.config || !values.w || !values.h || (!values.selftest && !values.times)) {
    throw new Error("Usage: node tools/render_opening.mjs --config FILE --times FILE --w W --h H [--pages N] [--gl auto|gpu|swiftshader] [--root DIR] [--selftest]");
  }
  if (!["auto", "gpu", "swiftshader"].includes(values.gl)) {
    throw new Error("--gl must be auto, gpu or swiftshader");
  }
  return {
    ...values,
    w: positiveInteger("w", values.w),
    h: positiveInteger("h", values.h),
    pages: positiveInteger("pages", values.pages),
    channels: positiveInteger("channels", values.channels),
  };
}

function parseJSON(bytes) {
  return JSON.parse(bytes.toString("utf8").replace(/^\uFEFF/, ""));
}

function safePart(part) {
  // Reject Windows device names, ADS, and components with ambiguous trailing characters.
  return part && !/[\\:\x00-\x1f*?"<>|]/u.test(part)
    && !/[. ]$/.test(part)
    && !/^(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)/iu.test(part);
}

function fontName(config) {
  if (!config.font?.url) return null;
  const url = new URL(config.font.url, "http://127.0.0.1");
  const name = path.posix.basename(decodeURIComponent(url.pathname));
  return safePart(name) ? name : null;
}

async function fileUnder(root, parts) {
  const file = await realpath(path.join(root, ...parts));
  const relative = path.relative(root, file);
  if (!relative || relative === ".." || relative.startsWith(`..${path.sep}`) || path.isAbsolute(relative)) {
    return null;
  }
  return (await stat(file)).isFile() ? file : null;
}

function send(response, status, bytes, type = "text/plain; charset=utf-8") {
  response.writeHead(status, {
    "Content-Type": type,
    "Content-Length": Buffer.byteLength(bytes),
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
  });
  response.end(bytes);
}

async function serve(request, response, root, configBytes, allowedFont) {
  if (request.method !== "GET") {
    response.setHeader("Allow", "GET");
    send(response, 405, "GET required");
    return;
  }

  let pathname;
  try {
    pathname = decodeURIComponent(request.url.split("?", 1)[0]);
  } catch {
    send(response, 400, "Invalid URL encoding");
    return;
  }

  const parts = pathname.slice(1).split("/");
  if (!pathname.startsWith("/") || !parts.every(safePart)) {
    send(response, 403, "Path rejected");
    return;
  }
  if (pathname === "/__config.json") {
    send(response, 200, configBytes, MIME[".json"]);
    return;
  }

  try {
    let file;
    if (parts[0] === "__font") {
      if (parts.length !== 2 || parts[1] !== allowedFont) {
        send(response, 403, "Font is outside the allowlist");
        return;
      }
      file = await fileUnder(await realpath(FONT_ROOT), [allowedFont]);
    } else {
      file = await fileUnder(root, parts);
    }
    if (!file) {
      send(response, 404, "File not found");
      return;
    }
    const bytes = await readFile(file);
    send(response, 200, bytes, MIME[path.extname(file).toLowerCase()] ?? "application/octet-stream");
  } catch (error) {
    if (["ENOENT", "ENOTDIR", "EACCES", "EPERM", "EINVAL", "ELOOP"].includes(error.code)) {
      send(response, 404, "File not found");
    } else {
      log(`Opening HTTP error for ${pathname}: ${error.message}`);
      send(response, 500, "File read failed");
    }
  }
}

async function isFile(file) {
  try {
    return (await stat(file)).isFile();
  } catch (error) {
    if (["ENOENT", "ENOTDIR"].includes(error.code)) return false;
    throw error;
  }
}

async function findChrome() {
  if (process.env.OPENING_CHROME) {
    const chrome = path.resolve(process.env.OPENING_CHROME);
    if (!(await isFile(chrome))) throw new Error(`OPENING_CHROME points to a missing executable: ${chrome}`);
    return chrome;
  }

  const candidates = [
    String.raw`C:\Program Files\Google\Chrome\Application\chrome.exe`,
    String.raw`C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`,
  ];
  for (const candidate of candidates) {
    if (await isFile(candidate)) return candidate;
  }

  if (process.env.LOCALAPPDATA) {
    const playwright = path.join(process.env.LOCALAPPDATA, "ms-playwright");
    const list = async directory => {
      try {
        return await readdir(directory, { withFileTypes: true });
      } catch (error) {
        if (error.code === "ENOENT") return [];
        throw error;
      }
    };
    const versions = (await list(playwright))
      .filter(entry => entry.isDirectory() && /^chromium-\d+$/.test(entry.name))
      .sort((a, b) => Number(b.name.slice(9)) - Number(a.name.slice(9)));
    for (const { name } of versions) {
      const directory = path.join(playwright, name);
      const builds = (await list(directory))
        .filter(entry => entry.isDirectory() && entry.name.startsWith("chrome-win"));
      for (const build of builds) {
        const candidate = path.join(directory, build.name, "chrome.exe");
        if (await isFile(candidate)) return candidate;
      }
    }
  }
  throw new Error("Chrome, Edge and Playwright Chromium were not found. Set OPENING_CHROME.");
}

function bounded(promise, signal, ms, label) {
  return new Promise((resolve, reject) => {
    let timer;
    const abort = () => finish(reject, signal.reason);
    function finish(settle, value) {
      clearTimeout(timer);
      signal.removeEventListener("abort", abort);
      settle(value);
    }
    promise.then(value => finish(resolve, value), error => finish(reject, error));
    if (signal.aborted) {
      abort();
    } else {
      signal.addEventListener("abort", abort, { once: true });
      if (ms > 0) timer = setTimeout(() => finish(reject, new Error(`${label} timed out after ${ms / 1000}s`)), ms);
    }
  });
}

function exceptionText(details) {
  const text = details.exception?.description ?? details.exception?.value ?? details.text ?? "Page exception";
  const location = details.url ? ` (${details.url}:${details.lineNumber + 1})` : "";
  return `${text}${location}`;
}

class CDP {
  constructor(url, browserSignal) {
    this.failed = new AbortController();
    this.signal = AbortSignal.any([browserSignal, this.failed.signal]);
    this.socket = new WebSocket(url);
    this.pending = new Map();
    this.nextId = 0;
    this.events = new EventEmitter().setMaxListeners(0);
    this.loaded = new Set();
    this.opened = once(this.socket, "open");
    this.socket.addEventListener("message", event => {
      try {
        this.receive(JSON.parse(event.data));
      } catch (error) {
        this.fail(new Error("Failed to process a Chrome DevTools message", { cause: error }));
      }
    });
    this.socket.addEventListener("error", () => this.fail(new Error("Chrome DevTools WebSocket error")));
    this.socket.addEventListener("close", () => this.fail(new Error("Chrome DevTools WebSocket closed")));
  }

  fail(error) {
    this.failed.abort(error);
  }

  receive(message) {
    if (message.id !== undefined) {
      const pending = this.pending.get(message.id);
      if (pending) {
        if (message.error) pending.reject(new Error(`${pending.method}: ${message.error.message}`));
        else pending.resolve(message.result);
      }
      return;
    }

    const { sessionId, method, params } = message;
    if (method === "Page.lifecycleEvent" && params.name === "load") {
      const key = `${sessionId}/${params.loaderId}`;
      this.loaded.add(key);
      this.events.emit("load", key);
    } else if (method === "Runtime.consoleAPICalled") {
      const args = params.args.map(arg => arg.unserializableValue ?? arg.description ?? arg.value ?? arg.type);
      log(`[page ${params.type}] ${args.map(String).join(" ")}`);
    } else if (method === "Runtime.exceptionThrown") {
      const text = exceptionText(params.exceptionDetails);
      log(`[page exception] ${text}`);
      this.fail(new Error(text));
    } else if (method === "Log.entryAdded") {
      const { entry } = params;
      log(`[page ${entry.source}/${entry.level}] ${entry.text}`);
    } else if (method === "Target.targetCrashed" || method === "Inspector.targetCrashed") {
      this.fail(new Error("Chrome rendering tab crashed"));
    } else if (method === "Target.detachedFromTarget") {
      this.fail(new Error("Chrome rendering tab detached"));
    }
  }

  async send(method, params = {}, sessionId, label = method) {
    this.signal.throwIfAborted();
    const id = ++this.nextId;
    const pending = Promise.withResolvers();
    this.pending.set(id, { ...pending, method });
    try {
      this.socket.send(JSON.stringify({ id, method, params, sessionId }));
      return await bounded(pending.promise, this.signal, DEADLINE_MS, label);
    } finally {
      this.pending.delete(id);
    }
  }

  async waitForLoad(sessionId, loaderId) {
    const wanted = `${sessionId}/${loaderId}`;
    if (this.loaded.has(wanted)) return;
    const loaded = Promise.withResolvers();
    const listener = key => {
      if (key === wanted) loaded.resolve();
    };
    this.events.on("load", listener);
    try {
      await bounded(loaded.promise, this.signal, DEADLINE_MS, "Loading opening.html");
    } finally {
      this.events.off("load", listener);
    }
  }

  async value(sessionId, expression, label) {
    const response = await this.send("Runtime.evaluate", {
      expression, awaitPromise: true, returnByValue: true,
    }, sessionId, label);
    if (response.exceptionDetails) throw new Error(`${label}: ${exceptionText(response.exceptionDetails)}`);
    return response.result.value;
  }
}

async function openPage(cdp, url) {
  const { targetId } = await cdp.send("Target.createTarget", { url: "about:blank" });
  const { sessionId } = await cdp.send("Target.attachToTarget", { targetId, flatten: true });
  await Promise.all([
    cdp.send("Page.enable", {}, sessionId),
    cdp.send("Runtime.enable", {}, sessionId),
    cdp.send("Log.enable", {}, sessionId),
    cdp.send("Inspector.enable", {}, sessionId),
  ]);
  await cdp.send("Page.setLifecycleEventsEnabled", { enabled: true }, sessionId);
  const navigation = await cdp.send("Page.navigate", { url }, sessionId);
  if (navigation.errorText || !navigation.loaderId) {
    throw new Error(`Chrome could not navigate to opening.html: ${navigation.errorText ?? "missing loader ID"}`);
  }
  await cdp.waitForLoad(sessionId, navigation.loaderId);
  const ready = await cdp.value(sessionId, `(() => {
    if (!window.openingReady) return { error: "openingReady is missing" };
    return window.openingReady.then(
      renderer => ({ renderer }),
      error => ({ code: window.openingError, error: String(error?.stack ?? error) })
    );
  })()`, "Opening page initialization");
  if (ready?.code === "nowebgl2") throw new NoWebGL2(ready.error);
  if (typeof ready?.renderer !== "string") throw new Error(ready?.error ?? "Missing WebGL renderer");
  return { sessionId, renderer: ready.renderer };
}

function watchChrome(child, lifetime) {
  const endpoint = Promise.withResolvers();
  const exited = Promise.withResolvers();
  let lineBuffer = "";
  let tail = "";

  child.stderr.setEncoding("utf8");
  child.stderr.on("data", chunk => {
    tail = (tail + chunk).slice(-12_000);
    lineBuffer += chunk;
    const lines = lineBuffer.split(/\r?\n/);
    lineBuffer = lines.pop();
    for (const line of lines) {
      const match = /DevTools listening on (ws:\/\/\S+)/.exec(line);
      if (match) endpoint.resolve(match[1]);
    }
    lineBuffer = lineBuffer.slice(-12_000);
  });
  child.stderr.on("error", error => lifetime.abort(error));
  child.once("error", error => {
    if (!child.pid) exited.resolve();
    lifetime.abort(new Error(`Could not launch Chrome: ${error.message}`, { cause: error }));
  });
  child.once("exit", (code, signal) => {
    exited.resolve();
    lifetime.abort(new Error(`Chrome exited (${signal ?? code})${tail.trim() ? `\n${tail.trim()}` : ""}`));
  });
  return { endpoint: endpoint.promise, exited: exited.promise, stderr: () => tail.trim() };
}

async function settlesWithin(promise, ms) {
  let timer;
  try {
    return await Promise.race([
      promise.then(() => true),
      new Promise(resolve => { timer = setTimeout(resolve, ms, false); }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

async function killWindowsTree(pid) {
  const systemRoot = process.env.SystemRoot ?? String.raw`C:\Windows`;
  const command = path.join(systemRoot, "System32", "taskkill.exe");
  const killer = spawn(command, ["/PID", String(pid), "/T", "/F"], {
    windowsHide: true, stdio: "ignore",
  });
  const done = new Promise(resolve => {
    killer.once("exit", resolve);
    killer.once("error", resolve);
  });
  if (!await settlesWithin(done, 3_000)) killer.kill();
}

async function stopChrome(child, monitor, cdp) {
  const socket = cdp?.socket;
  try {
    if (socket?.readyState === WebSocket.OPEN) {
      try {
        socket.send(JSON.stringify({ id: 0, method: "Browser.close" }));
      } catch {
        // The child may have exited between checking the socket and sending.
      }
      if (await settlesWithin(monitor.exited, 2_000)) return;
    }

    if (!child?.pid) return;
    if (process.platform === "win32") {
      if (child.exitCode === null && child.signalCode === null) await killWindowsTree(child.pid);
    } else {
      try {
        process.kill(-child.pid, "SIGKILL");
      } catch (error) {
        if (error.code !== "ESRCH") throw error;
      }
    }
    if (await settlesWithin(monitor.exited, 1_500)) return;
    child.kill("SIGKILL");
    if (!await settlesWithin(monitor.exited, 2_000)) throw new Error("Chrome did not terminate");
  } finally {
    if (socket && socket.readyState < WebSocket.CLOSING) socket.close();
  }
}

async function withChrome(executable, opt, mode, signal, work) {
  signal.throwIfAborted();
  const profile = await mkdtemp(path.join(os.tmpdir(), "opening-chrome-"));
  let child;
  let monitor;
  let cdp;
  try {
    signal.throwIfAborted();
    const flags = [
      "--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`,
      "--no-first-run", "--no-default-browser-check", "--disable-extensions",
      "--hide-scrollbars", "--mute-audio", "--force-device-scale-factor=1",
      `--window-size=${opt.w},${opt.h}`, "--disable-background-timer-throttling",
      "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows",
      ...(mode === "gpu"
        ? ["--use-angle=d3d11", "--enable-gpu", "--ignore-gpu-blocklist"]
        : ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]),
      "about:blank",
    ];
    child = spawn(executable, flags, {
      windowsHide: true,
      detached: process.platform !== "win32",
      stdio: ["ignore", "ignore", "pipe"],
    });
    const lifetime = new AbortController();
    monitor = watchChrome(child, lifetime);
    const browserSignal = AbortSignal.any([signal, lifetime.signal]);
    let endpoint;
    try {
      endpoint = await bounded(monitor.endpoint, browserSignal, DEADLINE_MS, "Chrome DevTools startup");
    } catch (error) {
      if (browserSignal.aborted || !monitor.stderr()) throw error;
      throw new Error(`${error.message}\n${monitor.stderr()}`, { cause: error });
    }

    cdp = new CDP(endpoint, browserSignal);
    await bounded(cdp.opened, cdp.signal, DEADLINE_MS, "Connecting to Chrome DevTools");
    await cdp.send("Target.setDiscoverTargets", { discover: true });
    return await work(cdp);
  } finally {
    cdp?.fail(new Error("Closing Chrome"));
    try {
      await stopChrome(child, monitor, cdp);
    } finally {
      await rm(profile, { recursive: true, force: true, maxRetries: 8, retryDelay: 150 });
    }
  }
}

async function writeFrame(bytes, signal) {
  signal.throwIfAborted();
  const written = Promise.withResolvers();
  const ready = process.stdout.write(bytes, error => {
    if (error) written.reject(error);
    else written.resolve();
  });
  const drained = ready ? Promise.resolve() : once(process.stdout, "drain", { signal });
  await bounded(Promise.all([written.promise, drained]), signal, 0, "Writing RGB output");
}

async function renderTimes(cdp, tabs, times, opt) {
  const bytesPerFrame = opt.w * opt.h * opt.channels;
  const start = index => {
    const tab = tabs[index % tabs.length];
    const t = times[index];
    const label = `Frame ${index + 1} at t=${t}`;
    const began = process.hrtime.bigint();
    return cdp.value(tab.sessionId, `window.renderFrameRGB(${JSON.stringify(t)})`, label)
      .then(value => {
        const elapsed = Number(process.hrtime.bigint() - began) / 1e6;
        if (typeof value !== "string") throw new Error(`${label}: missing base64 RGB data`);
        const bytes = Buffer.from(value, "base64");
        if (bytes.length !== bytesPerFrame) {
          throw new Error(`${label}: expected ${bytesPerFrame} bytes, got ${bytes.length}`);
        }
        return { bytes, elapsed };
      })
      .catch(error => {
        cdp.fail(error);
        return null;
      });
  };

  // Each slot belongs to one tab. A tab is reused only after its prior result is consumed.
  const slots = Array.from({ length: Math.min(tabs.length, times.length) }, (_, i) => start(i));
  let lastDecile = 0;
  for (let i = 0; i < times.length; i++) {
    const slot = i % tabs.length;
    const result = await slots[slot];
    cdp.signal.throwIfAborted();

    const next = i + tabs.length;
    slots[slot] = next < times.length ? start(next) : null;
    if (opt.selftest) {
      log(`Self-test t=${times[i].toFixed(3)} s: ${result.elapsed.toFixed(1)} ms`);
    } else {
      await writeFrame(result.bytes, cdp.signal);
      const decile = Math.floor(10 * (i + 1) / times.length);
      if (decile > lastDecile) {
        lastDecile = decile;
        log(`Rendered ${i + 1}/${times.length} frames (${Math.floor(100 * (i + 1) / times.length)}%)`);
      }
    }
  }
}

async function main(signal) {
  const opt = options();
  const [root, configBytes, times, executable] = await Promise.all([
    realpath(path.resolve(opt.root)),
    readFile(opt.config),
    opt.selftest ? [1.0, 12.1, 19.0] : readFile(opt.times).then(parseJSON),
    findChrome(),
  ]);
  if (!Array.isArray(times) || !times.every(Number.isFinite)) {
    throw new Error("Times must be a JSON array of finite numbers");
  }
  const allowedFont = fontName(parseJSON(configBytes));

  signal.throwIfAborted();
  const httpFailure = new AbortController();
  const runSignal = AbortSignal.any([signal, httpFailure.signal]);
  const server = http.createServer((request, response) => {
    serve(request, response, root, configBytes, allowedFont).catch(error => response.destroy(error));
  });
  server.on("error", error => httpFailure.abort(error));
  try {
    const listening = once(server, "listening");
    server.listen(0, "127.0.0.1");
    await bounded(listening, runSignal, DEADLINE_MS, "Starting opening HTTP server");
    const url = new URL(`http://127.0.0.1:${server.address().port}/opening/${opt.page}`);
    url.search = new URLSearchParams({ w: opt.w, h: opt.h, cfg: "/__config.json" }).toString();

    const render = async cdp => {
      // Probe one tab first so failed WebGL initialization can cleanly trigger auto fallback.
      const first = await openPage(cdp, url.href);
      const rest = await Promise.all(Array.from({ length: opt.pages - 1 }, () => openPage(cdp, url.href)));
      log(`WebGL renderer: ${first.renderer}`);
      await renderTimes(cdp, [first, ...rest], times, opt);
      cdp.signal.throwIfAborted();
    };

    try {
      await withChrome(executable, opt, opt.gl === "auto" ? "gpu" : opt.gl, runSignal, render);
    } catch (error) {
      if (opt.gl !== "auto" || !(error instanceof NoWebGL2)) throw error;
      runSignal.throwIfAborted();
      log("GPU WebGL2 is unavailable. Retrying with SwiftShader.");
      await withChrome(executable, opt, "swiftshader", runSignal, render);
    }
    runSignal.throwIfAborted();
  } finally {
    const closed = new Promise(resolve => server.close(resolve));
    server.closeAllConnections();
    await closed;
  }
}

const stop = new AbortController();
let signalExitCode = 0;
for (const [name, code] of [["SIGINT", 130], ["SIGTERM", 143]]) {
  process.on(name, () => {
    signalExitCode ||= code;
    stop.abort(new Error(`Received ${name}`));
  });
}
process.stdout.on("error", error => stop.abort(error));

try {
  await main(stop.signal);
  stop.signal.throwIfAborted();
} catch (error) {
  // Browser and HTTP cleanup have completed. Exit even if a failed pipe is still blocked.
  const diagnostic = error instanceof Error ? error.stack ?? error.message : String(error);
  process.stderr.write(`${diagnostic}\n`, () => {});
  process.exit(signalExitCode || 1);
}
