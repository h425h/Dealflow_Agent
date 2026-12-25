import type { Files, Report } from "./types.ts";

let worker: Worker | null = null;

export function check(files: Files): Promise<Report> {
  worker ??= new Worker(new URL("./engine.worker.ts", import.meta.url), { type: "module" });
  const w = worker;
  return new Promise((resolve, reject) => {
    w.onmessage = (e) => (e.data.ok ? resolve(e.data.report) : reject(new Error(e.data.error)));
    w.onerror = () => { worker = null; reject(new Error("The checker stopped unexpectedly. Try again.")); };
    w.postMessage(files);
  });
}
