/// <reference lib="webworker" />
// Runs the Python engine off the main thread. The files arrive by message and go nowhere else.
import type { Files, Report } from "./types.ts";

type Reply = { ok: true; report: Report } | { ok: false; error: string };
declare const self: DedicatedWorkerGlobalScope;

async function start() {
  const url = new URL("/pyodide/pyodide.mjs", self.location.origin).href;
  const { loadPyodide } = await import(/* @vite-ignore */ url);
  const [py, source] = await Promise.all([
    loadPyodide({ indexURL: new URL("/pyodide/", self.location.origin).href }),
    fetch("/engine.json").then((r) => r.json() as Promise<Files>),
  ]);
  py.FS.mkdirTree("/app/tieout");
  for (const [path, text] of Object.entries(source)) py.FS.writeFile(`/app/${path}`, text);
  py.runPython(`
import json, sys
sys.path.insert(0, "/app")
from tieout.ingest import DataRoomError, load
from tieout.report import analyse

def check(text):
    try:
        return json.dumps({"ok": True, "report": analyse(load(json.loads(text)))})
    except (DataRoomError, ValueError) as exc:
        return json.dumps({"ok": False, "error": str(exc)})
`);
  return py.globals.get("check") as (text: string) => string;
}

let ready: Promise<(text: string) => string> | null = null;

self.onmessage = async (e: MessageEvent<Files>) => {
  let reply: Reply;
  try {
    ready ??= start();
    reply = JSON.parse((await ready)(JSON.stringify(e.data)));
  } catch (err) {
    ready = null;
    reply = { ok: false, error: `The checker could not start in this browser. ${err instanceof Error ? err.message : ""}`.trim() };
  }
  self.postMessage(reply);
};
