"""Paired local comparison. Only the optional GGUF download contacts the Internet."""
import argparse
from datetime import datetime
import hashlib
import json
import multiprocessing
import re
from pathlib import Path
import shutil
from statistics import median
import subprocess
import sys
import threading
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
from run import ROOT, local, get_system_resources, guard_resources
from run_controlled import name, validate, deny
from engine import Coordinator, Store, norm

CURRENT="Qwen3-8B-Q4_K_M"
NEW="Qwen3.5-4B-Q4_K_M"
DIGESTS={
    CURRENT:"d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785",
    NEW:"25082a7dd3776cc3c741c6347d3bd04523f05796607b3fbc32fa3a25dfa1418c",
}
URL=f"https://huggingface.co/lmstudio-community/Qwen3.5-4B-GGUF/resolve/main/{NEW}.gguf?download=true"


def verify(path,key):
    if not path.is_file():
        raise ValueError("GGUF ausente: "+path.name)
    before=path.stat()
    digest=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(4*1024*1024),b""):
            digest.update(block)
    if digest.hexdigest()!=DIGESTS[key] or path.stat().st_mtime_ns!=before.st_mtime_ns:
        raise ValueError("SHA-256 divergente: "+path.name)
    return dict(name=key,path=str(path),size=before.st_size,mtime=before.st_mtime_ns,sha256=digest.hexdigest())


def download(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    partial=path.with_suffix(".gguf.partial")
    if partial.is_symlink() or path.is_symlink():
        raise ValueError("Destino de download invalido.")
    curl=shutil.which("curl.exe") or shutil.which("curl")
    if not curl:
        raise ValueError("curl.exe ausente")
    if shutil.disk_usage(path.parent).free<3_000_000_000:
        raise ValueError("Libere 3 GB no disco do laboratorio.")
    print("Baixando 2,71 GB no laboratorio. O download pode ser retomado.",flush=True)
    cmd=[curl,"--fail","--location","--proto","=https","--proto-redir","=https",
         "--connect-timeout","30","--speed-time","90","--speed-limit","1024",
         "--retry","2","--continue-at","-","--output",str(partial),URL]
    if subprocess.run(cmd).returncode:
        raise ValueError("Download interrompido. Execute novamente para retomar.")
    try:
        result=verify(partial,NEW)
    except ValueError:
        partial.unlink(missing_ok=True)
        raise
    partial.replace(path)
    return dict(result,path=str(path))


def preflight(installation,fetch,only_4b=False):
    if installation.is_relative_to(ROOT) or ROOT.is_relative_to(installation):
        raise ValueError("O laboratorio deve ficar separado da instalacao.")
    with patch.object(local,"ROOT_DIR",installation),patch.object(
            local,"LOCAL_CONFIG_PATH",installation/"Configuracoes/local_model.json"):
        config=local.load_local_config()
        if config["context_size"]!=4096:
            raise ValueError("Esperado contexto de 4096 tokens.")
        if not local._runtime_executable(config):
            raise ValueError("llama-server.exe ausente na AlexIA.")
        if local.get_local_status()["server_running"]:
            raise ValueError("Feche a AlexIA antes da comparacao.")
        guard_resources()
        print("Conferindo os pesos e o runtime...",flush=True)
        current=None if only_4b else verify(local._model_path(config),CURRENT)
    new=ROOT/"Modelos"/"Geral"/(NEW+".gguf")
    if not new.resolve().is_relative_to(ROOT):
        raise ValueError("O novo modelo deve ficar no laboratorio.")
    other=download(new) if fetch and not new.exists() else verify(new,NEW)
    return [other] if only_4b else [current,other]


def probes(q):
    # Independent fresh contexts. Expected labels never go to the model.
    anime=[dict(user="Estamos falando do anime Cyberpunk: Mercenários.",assistant="Certo!")]
    creator=[dict(user="Quem criou Python e Linux?",assistant="[resposta factual]")]
    cases=[
        ("agradecimento","ótimo obrigado",creator,"chat",[],False),
        ("intencao","só te agradeci",creator,"chat",[],False),
        ("homonimo","vc conhece a Rebecca?",anime,"facts",[("rebecca","cyberpunk")],False),
        ("correcao","Você errou sobre Python. Confira de novo.",creator,"facts",[("python",)],True),
        ("mudanca","Agora quero saber qual é a capital do Canadá.",anime,"facts",[("canada",)],False),
        ("duplo","Quem criou o Linux e qual é a capital da Austrália?",[],"facts",[("linux",),("australia",)],False),
        ("referencia","ela fica em qual município?",
         [dict(user="Quero conhecer a praia de Canoa Quebrada.",assistant="Claro!")],
         "facts",[("canoa","quebrada")],False),
    ]
    # Only scoring uses this answer key. It never routes or modifies a turn.
    relations={"python":r"criador|criou|desenvolv|autori|autor|criacao|creator|inventor",
               "linux":r"criador|criou|desenvolv|autori|autor|criacao|creator|inventor",
               "canada":r"capital","australia":r"capital",
               "canoa":r"municipio|cidade|localiza|situad|onde|pertenc"}
    def matches(t,group):
        names=set(re.findall(r"\w+",norm(t["subject"]+" "+t["scope"])))
        return (all(w in names for w in group)
                and bool(re.search(relations.get(group[0],r"."),norm(t["property"]))))
    results={}
    for label,message,history,action,groups,review in cases:
        result=results[label]=dict(ok=False,message=message,history=history)
        try:
            store=Store(":memory:")
            try:
                coordinator=Coordinator(store,q,deny,False)
                coordinator.history=history
                turn=coordinator.turn(message)
            finally:
                store.close()
            result.update(events=turn["events"],status=turn["status"])
            if turn["events"][:1]!=["sinapse_lookup"] or turn["search_calls"]:
                continue
            if action=="chat":
                result["ok"]=turn["status"]=="chat" and bool(turn["answer"].strip()) and not turn["items"]
                result["reply"]=turn["answer"][:250]
                continue
            items=turn["items"]
            result["targets"]=[{k:t[k] for k in ("subject","property","scope","review")} for t in items]
            result["ok"]=(turn["status"]=="partial" and len(items)==len(groups)
                and all(sum(matches(t,group) for t in items)==1 for group in groups)
                and all(sum(matches(t,group) for group in groups)==1 for t in items)
                and all(t["review"]==review for t in items))
        except (ValueError,KeyError,TypeError) as exc:
            result["error"]=str(exc)[:80] if isinstance(exc,ValueError) else type(exc).__name__
    return results


def sample():
    s=get_system_resources(force_refresh=True)
    m=s["memory"]
    gpu=s.get("gpu") or {}
    return dict(ram_mb=m["total_mb"]-m["available_mb"],free_ram_mb=m["available_mb"],
                cpu=s["cpu"]["usage_percent"],gpu=gpu.get("utilization_percent"),
                vram_mb=gpu.get("memory_used_mb"),free_vram_mb=gpu.get("memory_free_mb"),
                ram_reserve=m["available_mb"]>=.2*m["total_mb"],
                vram_reserve=gpu["memory_free_mb"]>=.2*gpu["memory_total_mb"] if gpu else None)


def monitor(done,samples):
    while not done.wait(1):
        samples.append(sample())


def metrics(samples):
    def peak(k):
        return max((s[k] for s in samples if s[k] is not None),default=None)
    def increase(k):
        return peak(k)-samples[0][k] if samples[0][k] is not None else None
    return dict(before=samples[0],after=samples[-1],samples=len(samples),
                peak_ram_mb=peak("ram_mb"),peak_vram_mb=peak("vram_mb"),
                delta_ram_mb=increase("ram_mb"),delta_vram_mb=increase("vram_mb"),
                peak_cpu_percent=peak("cpu"),peak_gpu_percent=peak("gpu"),
                ram_reserve=all(s["ram_reserve"] for s in samples),
                vram_reserve=(all(s["vram_reserve"] for s in samples)
                              if all(s["vram_reserve"] is not None for s in samples) else None))


def run_one(installation,directory,model,spec):
    directory.mkdir()
    report={"result":"INCONCLUSIVO"}
    samples=[sample()]
    done=threading.Event()
    worker=threading.Thread(target=monitor,args=(done,samples),daemon=True)
    worker.start()
    try:
        validate(installation,directory,report,spec=spec,model=model,probes=probes)
        tests=report["semantics"]
        report["semantic_hits"]=sum(x["ok"] for x in tests.values())
        turns=[s["seconds"] for s in report["stages"].values() if s["model_calls"]]
        report["median_turn_seconds"]=median(turns)
        measurements=report["measurements"]+report["restart"].get("measurements",[])
        report["total_calls"]=len(measurements)
        if (report["restart"].get("error") or any(x.get("failure") for x in measurements)
                or any(x.get("finish")!="stop" for x in measurements)):
            report["result"]="INCONCLUSIVO"
        elif not all(x["ok"] for x in tests.values()):
            report["result"]="REPROVADO"
    except Exception as exc:
        report["error"]=type(exc).__name__
        report["reason"]=str(exc)[:300] if isinstance(exc,(ValueError,RuntimeError)) else "Verifique o log do servidor."
    finally:
        done.set()
        worker.join()
        samples.append(sample())
        report["hardware"]=metrics(samples)
        report["hardware"]["gpu_measured"]=report["hardware"]["vram_reserve"] is not None
        if not report["hardware"]["gpu_measured"] and report["result"]=="APROVADO":
            report["result"]="INCONCLUSIVO"
            report["reason"]="VRAM indisponivel. Avalie os resultados funcionais separadamente."
        report["model"]={k:v for k,v in model.items() if k not in ("path","mtime")}
    return report


def summary(report):
    h=report["hardware"]
    checks=report.get("criteria",{})
    print(report["model"]["name"],report["result"],flush=True)
    if "reason" in report:
        print(report.get("error",""),report["reason"])
    if "semantic_hits" in report:
        failed=[k for k,v in report["semantics"].items() if not v["ok"]]
        print("Semantica",report["semantic_hits"],"/",len(report["semantics"]),"falhas",failed)
    print("Ciclo",sum(checks.values()),"/",len(checks),"falhas",[k for k,v in checks.items() if not v])
    if checks:
        for k in ("lookup_before_inference","selective_correction","reject_false_correction","persistent_recall"):
            print(k,"OK" if checks.get(k) else "FALHOU")
        recall=report.get("restart",{}).get("stage",{})
        print("Eventos recuperados apos reinicio",recall.get("retrieval",{}).get("used_event_ids",[]),
              "| pesquisas",recall.get("search_calls","?"))
    print("Picos do sistema em MiB | RAM",h["peak_ram_mb"],"| VRAM",h["peak_vram_mb"],
          "| CPU %",h["peak_cpu_percent"],"| GPU %",h["peak_gpu_percent"])
    print("Reserva 20% RAM/VRAM",h["ram_reserve"],h["vram_reserve"],
          "| Mediana por turno (s)",report.get("median_turn_seconds"),flush=True)


FIXTURE_FIELDS=("software","city","old","new","capital")

def previous_fixture(logs):
    """Repeat the same synthetic names from the newest complete 4B report.
    Only the fixture is returned, never the old answers or scores."""
    for path in sorted(logs.glob("comparacao-*/report.json"),reverse=True):
        try:
            data=json.loads(path.read_text(encoding="utf-8"))
            fixture=data["models"][NEW]["fixture"]
            if (set(fixture)==set(FIXTURE_FIELDS) and
                all(isinstance(x,str) and re.fullmatch(r"Z[a-z]{7}",x) for x in fixture.values())
                and len(set(fixture.values()))==len(FIXTURE_FIELDS)):
                return dict(fixture),path.parent.name
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            continue
    raise ValueError("Nenhum relatorio 4B anterior com fixture valida.")

def main():
    parser=argparse.ArgumentParser(description="Comparacao local no laboratorio, sem Tavily.")
    parser.add_argument("--instalacao",type=Path,default=ROOT.parent/"AlexIA")
    parser.add_argument("--executar",action="store_true",help="Autoriza baixar e verificar o 4B e executar ambos")
    parser.add_argument("--somente-4b",action="store_true",help="Executa apenas o Qwen3.5-4B do laboratorio")
    parser.add_argument("--repetir-ultimo",action="store_true",
                        help="Repete a fixture do ultimo relatorio 4B para comparar resultados")
    args=parser.parse_args()
    if not args.executar:
        parser.print_help()
        return 2
    installation=args.instalacao.resolve()
    directory=ROOT/"Logs"/("comparacao-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    directory.mkdir(parents=True)
    path=directory/"report.json"
    revision=None
    try:
        git=subprocess.run(["git","-C",str(ROOT),"rev-parse","HEAD"],
                           capture_output=True,text=True,timeout=5,check=True)
        revision=git.stdout.strip()
    except (OSError,subprocess.SubprocessError):
        pass
    result=dict(flow_version="memory-first-v4",revision=revision,context=4096,
                seed=42,thinking=False,tavily_calls=0,models={})
    print("Fluxo:",result["flow_version"],"| Revisao:",revision,flush=True)
    def save():
        tmp=path.with_suffix(".partial")
        tmp.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
        tmp.replace(path)
    print("Relatorio:",path,flush=True)
    try:
        if args.repetir_ultimo:
            spec,source=previous_fixture(ROOT/"Logs")
            result["fixture_source"]=source
            print("Repetindo os nomes do teste:",source,flush=True)
        else:
            spec=dict(zip(FIXTURE_FIELDS,[name() for _ in FIXTURE_FIELDS]))
        models=preflight(installation,True,args.somente_4b)
        for model in models:
            print("Iniciando",model["name"],flush=True)
            guard_resources()
            report=run_one(installation,directory/model["name"],model,spec)
            result["models"][model["name"]]=report
            save()
            summary(report)
            if local._process and local._process.poll() is None:
                raise RuntimeError("O servidor anterior ainda esta ativo.")
            if report.get("reason") in ("low_ram_stop","low_vram_stop"):
                break
    except Exception as exc:
        result["error"]=type(exc).__name__+" "+str(exc)[:300]
        print(result["error"])
    finally:
        save()
        print("Relatorio:",path)
    if len(result["models"])==2:
        print("Modelo | Semantica /7 | Ciclo (acertos/total) | RAM MiB | VRAM MiB | Mediana s | Resultado")
        for key,r in result["models"].items():
            h=r["hardware"]
            print(key,r.get("semantic_hits","?"),str(sum(r.get("criteria",{}).values()))+"/"+str(len(r.get("criteria",{}))),
                  h["peak_ram_mb"],h["peak_vram_mb"],r.get("median_turn_seconds","?"),
                  r["result"],sep=" | ")
    return 0 if "error" not in result and len(result["models"])==(1 if args.somente_4b else 2) and all(
        x["result"]=="APROVADO" for x in result["models"].values()) else 1


if __name__=="__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
