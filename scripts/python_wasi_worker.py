"""One isolated WASI invocation. Reads source through stdin, never saves a .py file."""
from __future__ import annotations

import importlib.metadata
import json
import sys


def main():
    payload = json.loads(sys.stdin.read(100000))
    source = payload["source"]
    if not isinstance(source, str) or not source.strip() or len(source) > 16000:
        raise ValueError("Invalid source")
    for name, version in (("wasi-python", "0.1.8"), ("wasmtime", "51.0.0")):
        if importlib.metadata.version(name) != version:
            raise RuntimeError("Optional runtime version mismatch")
    from wasi_python import run
    result = run(
        ["-c", source], root=False, grants=(), mounts=(), import_path=(),
        env={}, stdin=b"", host=None, tools=None, cache_dir=False,
        memory_bytes=256 * 1024**2, deadline_s=10.0, output_bytes=16384,
    )
    print(json.dumps({
        "stdout": result.stdout[:16384].decode("utf-8", errors="replace"),
        "stderr": result.stderr[:16384].decode("utf-8", errors="replace"),
        "exit_code": result.exit_code,
        "trapped": None if result.trapped is None else str(result.trapped),
        "truncated": bool(result.truncated),
    }, ensure_ascii=True))


if __name__ == "__main__":
    main()
