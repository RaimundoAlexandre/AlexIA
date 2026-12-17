// A fresh module worker owns exactly one interpreter. Only text crosses the console.
import { loadPyodide } from "./pyodide.mjs";

const python = await loadPyodide({
  indexURL: new URL("./", self.location.href).href,
  fullStdLib: false,
  jsglobals: Object.create(null)
});

self.onmessage = ({ data: { source, buffer } }) => {
  self.onmessage = null;
  const header = new Int32Array(buffer, 0, 2);
  const bytes = new Uint8Array(buffer, 8);
  const decoder = new TextDecoder();
  let remaining = 16384;
  let requests = 0;
  let output = "";
  function flush() {
    if (output) self.postMessage({ output });
    output = "";
  }
  function write(chunk) {
    if (remaining > 0) {
      output += decoder.decode(chunk.subarray(0, remaining), { stream: true });
      if (chunk.length > remaining) output += "\n[Saída limitada a 16 KiB]";
      remaining -= chunk.length;
    }
    return chunk.length;
  }
  python.setStdout({ write });
  python.setStderr({ write });
  python.setStdin({
    stdin() {
      if (++requests > 32) return undefined;
      flush();
      Atomics.store(header, 0, 0);
      self.postMessage({ read: true });
      if (Atomics.wait(header, 0, 0, 120000) === "timed-out") return undefined;
      const line = new TextDecoder().decode(bytes.slice(0, header[1]));
      bytes.fill(0);
      return line;
    }
  });
  try {
    const result = python.runPython(source);
    result?.destroy?.();
  } catch (error) {
    const message = String(error.message || error).trim();
    const start = message.indexOf('File "<exec>"');
    output += (start < 0 ? message : message.slice(start)).slice(-2000);
  }
  flush();
  self.postMessage({ done: true });
};
self.postMessage({ ready: true });
