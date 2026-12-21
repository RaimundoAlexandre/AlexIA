"""Activate the validated v7 on this installation, after an SQLite backup."""
import argparse
from contextlib import closing
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.memory.semantic_v7.engine import Store
from backend.memory.semantic_v7.integration import MODEL
from backend.memory.semantic_v7.legacy import migrate
from backend.providers import local


def check_database(db):
    if db.execute("PRAGMA integrity_check").fetchall() != [('ok',)]:
        raise RuntimeError("SQLite: falha de integridade.")
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise RuntimeError("SQLite: vínculos inválidos.")


def ident(name):
    return '"' + name.replace('"', '""') + '"'


def snapshot(db):
    """Verify all original non-v7 tables without exporting any private content."""
    result = {}
    for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
        if name.startswith(("sqlite_", "sinapse_v7_")):
            continue
        columns = [r[1] for r in db.execute("PRAGMA table_info(" + ident(name) + ")")]
        if not columns:
            continue
        digest = hashlib.sha256()
        count = 0
        for row in db.execute("SELECT * FROM " + ident(name) + " ORDER BY " +
                              ",".join(ident(c) for c in columns)):
            digest.update(repr(tuple(row)).encode("utf-8"))
            digest.update(b"\n")
            count += 1
        result[name] = (count, digest.hexdigest())
    return result


def validate_v7(db):
    db.row_factory = None
    check_database(db)
    for key,value,proof,verified,category,subcategory,payload in db.execute(
            """SELECT f.key,f.value,f.proof,f.verified,f.category,f.subcategory,e.payload
               FROM sinapse_v7_facts f LEFT JOIN sinapse_v7_events e ON f.event_id=e.id"""):
        if json.loads(payload or "null") != dict(key=key,value=value,proof=proof,verified=verified,
                                                 category=category,subcategory=subcategory):
            raise RuntimeError("SINAPSE: fato não corresponde ao evento de validação.")
    return db.execute("SELECT count(*) FROM sinapse_v7_facts").fetchone()[0]


def check_stopped(ports):
    for port in set(ports):
        with socket.socket() as sock:
            sock.settimeout(0.5)
            if sock.connect_ex(("127.0.0.1", int(port))) == 0:
                raise RuntimeError(f"Porta {port} em uso. Encerre a AlexIA antes de atualizar.")


def atomic_bytes(path, data):
    fd, filename = tempfile.mkstemp(prefix=path.name+".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(filename, path)
    finally:
        Path(filename).unlink(missing_ok=True)


def prepare_model(root, source):
    destination = root / "Modelos" / "Geral" / MODEL
    if destination.exists():
        if not local._inspect_model_file(destination)["looks_complete"]:
            raise RuntimeError("Modelo de destino inválido; não será sobrescrito.")
        return destination
    if source is None or source.name != MODEL or not local._inspect_model_file(source)["looks_complete"]:
        raise RuntimeError("Modelo Qwen3.5-4B validado não encontrado.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(destination.parent).free < source.stat().st_size + 100 * 1024**2:
        raise RuntimeError("Espaço insuficiente para copiar o modelo sem apagar o anterior.")
    with tempfile.TemporaryDirectory(dir=destination.parent) as folder:
        temp = Path(folder) / MODEL
        shutil.copyfile(source, temp)
        if not local._inspect_model_file(temp)["looks_complete"]:
            raise RuntimeError("Falha na verificação SHA-256 da cópia do modelo.")
        if destination.exists():
            raise RuntimeError("Destino apareceu durante a cópia; não será sobrescrito.")
        os.replace(temp, destination)
    return destination


def activate(root, source, config):
    path = root / "data" / "alexia.sqlite3"
    if not path.is_file():
        raise RuntimeError("Banco original não encontrado. Nada será criado em seu lugar.")
    ports = (8765, config["port"])
    check_stopped(ports)
    backup_dir = path.parent / "backups" / ("ativacao-v7-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    backup_dir.mkdir(parents=True)
    print("Backup:", backup_dir, flush=True)
    backup = backup_dir / path.name
    override = root / "Configuracoes" / "local_model.override.json"
    previous = override.read_bytes() if override.exists() else None
    if previous is not None:
        (backup_dir / override.name).write_bytes(previous)
    base = override.with_name("local_model.json")
    if base.exists():
        shutil.copy2(base, backup_dir / base.name)
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as original:
        check_database(original)
        with closing(sqlite3.connect(backup)) as copy:
            original.backup(copy)
            check_database(copy)
            before = snapshot(copy)
            if snapshot(original) != before:
                raise RuntimeError("Banco alterado durante o backup. Feche a AlexIA e repita.")
    # Rehearse the exact migration on a disposable copy, never on the backup.
    with tempfile.TemporaryDirectory(dir=backup_dir) as temp:
        staged = Path(temp) / "staged.sqlite3"
        shutil.copyfile(backup, staged)
        with closing(sqlite3.connect(staged)) as db:
            rehearsal = migrate(Store(db))
            expected_count = validate_v7(db)
            if snapshot(db) != before:
                raise RuntimeError("A migração de ensaio alterou dados anteriores.")
    destination = prepare_model(root, source)
    check_stopped(ports)
    result = dict(backup=str(backup), migration=rehearsal, legacy_tables=len(before),
                  legacy_rows=sum(r[0] for r in before.values()), v7_facts=expected_count,
                  status="backup_validado")
    # The original receives additive migration only after the backup and rehearsal.
    with closing(sqlite3.connect(path, timeout=5)) as db:
        check_database(db)
        if snapshot(db) != before:
            raise RuntimeError("Banco foi alterado após o backup. Atualização interrompida.")
        migration = migrate(Store(db))
        count = validate_v7(db)
        if snapshot(db) != before or count != expected_count or migration != rehearsal:
            raise RuntimeError("Resultado da migração diferente do ensaio; modelo anterior mantido.")
        values = json.loads(previous) if previous is not None else {}
        values.update(model_path=destination.relative_to(root).as_posix(), context_size=4096,
                      semantic_v7_enabled=True)
        # Settings and override are activated together; restore on failure.
        changed = False
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                for key,value in (("provider","local"),("sinapse_enabled","true"),("model",MODEL.removesuffix(".gguf"))):
                    db.execute("INSERT INTO settings(key,value) VALUES(?,?) "
                               "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key,value))
                atomic_bytes(override, (json.dumps(values,indent=2,ensure_ascii=False)+"\n").encode("utf-8"))
                changed = True
        except BaseException:
            if changed:
                if previous is None:
                    override.unlink(missing_ok=True)
                else:
                    atomic_bytes(override, previous)
            raise
        check_database(db)
    result.update(status="ativado", migration=migration, model=destination.name)
    atomic_bytes(backup_dir / "report.json", json.dumps(result,indent=2,ensure_ascii=False).encode("utf-8"))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--modelo",type=Path,help="Modelo previamente validado no laboratório")
    parser.add_argument("--executar",action="store_true")
    args = parser.parse_args()
    if not args.executar:
        parser.error("Use --executar com a AlexIA encerrada.")
    config = local.load_local_config()
    if local._runtime_executable(config) is None:
        parser.error("Runtime llama.cpp ausente na instalação.")
    try:
        result = activate(ROOT, args.modelo.resolve() if args.modelo else None, config)
    except (OSError, ValueError, sqlite3.Error, RuntimeError) as exc:
        parser.exit(1, f"Ativação interrompida: {exc}\nPreserve o backup e não repita sem verificar.\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
