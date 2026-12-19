"""Audit the entire configured knowledge collection without creating indexes."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.memory.knowledge_audit import audit_collection
from backend.memory.sinapse import PACKS, ROUTES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packs", type=Path, default=PACKS,
                        help="Cópia dos pacotes a auditar; somente leitura.")
    args = parser.parse_args()
    result = audit_collection(args.packs, ROUTES)
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
