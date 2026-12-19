"""Manage curated revision stores explicitly; the runtime reads data/knowledge."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.memory import knowledge_publication as publication
from backend.memory.sinapse import ROUTES, REVISION_STORE


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, required=True,
                        help="Pasta separada de revisões, fora da coleção candidata.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("inspect")
    commands.add_parser("inventory", help="Mostra revisões e limites, sem alterar arquivos.")
    publish = commands.add_parser("publish")
    publish.add_argument("candidate", type=Path)
    activate = commands.add_parser("activate")
    activate.add_argument("revision")
    for command in (publish, activate):
        command.add_argument("--expected", required=True,
                             help="Revisão ativa esperada, ou 'none' na primeira publicação.")
    args = parser.parse_args()
    try:
        if args.command == "inventory":
            print(json.dumps(publication.retention_status(args.store, ROUTES), indent=2))
            return 0
        if args.command == "inspect":
            revision = publication.inspect_active(args.store, ROUTES)
        else:
            expected = None if args.expected == "none" else args.expected
            if args.command == "publish":
                revision = publication.publish_collection(args.store, args.candidate,
                                                          ROUTES, expected=expected)
            else:
                revision = publication.activate_revision(args.store, args.revision,
                                                        ROUTES, expected=expected)
    except (OSError, ValueError) as exc:
        print(f"Operação não confirmada: {exc}. Inspecione a revisão antes de repetir.", file=sys.stderr)
        return 1
    print(json.dumps({"active_revision": revision,
                      "runtime_store": args.store.resolve() == REVISION_STORE.resolve()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
