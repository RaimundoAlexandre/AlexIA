"""Conservative selection for development. Unknown paths require the full suite."""
import os
import subprocess
from pathlib import Path


def select(paths):
    patterns = set()
    browser = False
    for path in paths:
        if path.startswith("frontend/") or path in {
            "scripts/test_frontend_browser.py", "tests/test_reply_recovery.js"
        }:
            browser = True
        elif path.startswith(("backend/analysis/", "backend/memory/", "backend/research/")):
            patterns.update(("test_sinapse*", "test_knowledge*", "test_local_provider*",
                             "test_routes*", "test_p04*", "test_place*", "test_research*", "test_question*",
                             "test_conversation*", "test_acceptance*", "test_text*",
                             "test_history*", "test_memory*", "test_cognitive*"))
        elif path.startswith("tests/test_") and path.endswith(".py") and Path(path).is_file():
            patterns.add(Path(path).name)
        else:
            return "full", []
    if not browser and not patterns:
        return "full", []
    return ("browser" if browser else "backend"), sorted(patterns)


def changes():
    base, head = os.environ.get("BASE_SHA"), os.environ.get("HEAD_SHA")
    if not base or not head:
        return []
    try:
        raw = subprocess.check_output(
            ["git", "diff", "--no-renames", "--name-only", "-z", base, head, "--"],
        )
    except subprocess.CalledProcessError:
        return []
    return [os.fsdecode(p) for p in raw.split(b"\0") if p]


if __name__ == "__main__":
    scope, patterns = select(changes()) if os.environ.get("INCREMENTAL") == "true" else ("full", [])
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print("scope=" + scope, file=output)
    if patterns:
        import unittest
        import sys
        sys.path.insert(0, str(Path.cwd()))
        suite = unittest.TestSuite()
        for test in sorted(Path("tests").glob("test_*.py")):
            if any(test.match(pattern) for pattern in patterns):
                suite.addTests(unittest.defaultTestLoader.discover("tests", pattern=test.name))
        if not suite.countTestCases():
            raise SystemExit("No matching tests")
        raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
