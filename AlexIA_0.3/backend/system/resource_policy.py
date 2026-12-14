from typing import Any

# This is a soft operating target, not a hard requirement imposed by Windows.
MIN_SYSTEM_RESERVE_PERCENT = 20
MAX_ALEXIA_CPU_THREADS_PERCENT = 100 - MIN_SYSTEM_RESERVE_PERCENT


def effective_thread_count(
    configured_threads: int,
    logical_cores: int | None,
) -> int:
    """Keep a logical-CPU share available for Windows and other applications."""
    cores = max(1, int(logical_cores or 1))
    maximum = max(1, int(cores * MAX_ALEXIA_CPU_THREADS_PERCENT / 100))
    requested = int(configured_threads)
    if requested <= 0:
        return maximum
    return max(1, min(requested, maximum))


def evaluate_resource_reserve(
    snapshot: dict[str, Any],
    *,
    check_cpu_load: bool = True,
    require_gpu_monitoring: bool = False,
) -> dict[str, Any]:
    """Report whether the 20% target is met without blocking model execution.

    The operating system remains responsible for memory management. Falling below
    this target is a warning: llama.cpp is still allowed to start or continue. Actual
    allocation failures are handled by the model server and reported to the caller.
    """
    reserve = MIN_SYSTEM_RESERVE_PERCENT
    warnings: list[str] = []
    checks: dict[str, Any] = {}

    cpu = snapshot.get("cpu") or {}
    cpu_usage = cpu.get("usage_percent")
    if isinstance(cpu_usage, (int, float)):
        cpu_ok = cpu_usage <= 100 - reserve
        checks["cpu"] = {
            "ok": cpu_ok,
            "usage_percent": cpu_usage,
            "target_maximum_percent": 100 - reserve,
        }
        if check_cpu_load and not cpu_ok:
            warnings.append(
                f"CPU já está com {cpu_usage:.1f}% de uso; a resposta pode demorar "
                f"porque a AlexIA tentará preservar aproximadamente {reserve}% da capacidade."
            )
    else:
        checks["cpu"] = {"ok": None, "available": False}

    memory = snapshot.get("memory") or {}
    total_ram = memory.get("total_mb")
    available_ram = memory.get("available_mb")
    if isinstance(total_ram, (int, float)) and total_ram > 0 and isinstance(available_ram, (int, float)):
        required_ram = total_ram * reserve / 100
        ram_ok = available_ram >= required_ram
        checks["memory"] = {
            "ok": ram_ok,
            "available_mb": available_ram,
            "minimum_target_mb": round(required_ram),
            "reserve_percent": reserve,
        }
        if not ram_ok:
            warnings.append(
                f"RAM disponível abaixo da meta de {reserve}%: "
                f"{available_ram:.0f} MB livres; referência {required_ram:.0f} MB. "
                "A AlexIA continuará tentando executar."
            )
    else:
        checks["memory"] = {"ok": None, "available": False}
        warnings.append("Não foi possível medir a RAM disponível; a AlexIA tentará executar.")

    gpu = snapshot.get("gpu")
    if isinstance(gpu, dict) and gpu.get("available"):
        total_vram = gpu.get("memory_total_mb")
        free_vram = gpu.get("memory_free_mb")
        if isinstance(total_vram, (int, float)) and total_vram > 0 and isinstance(free_vram, (int, float)):
            required_vram = total_vram * reserve / 100
            vram_ok = free_vram >= required_vram
            checks["vram"] = {
                "ok": vram_ok,
                "available_mb": free_vram,
                "minimum_target_mb": round(required_vram),
                "reserve_percent": reserve,
            }
            if not vram_ok:
                warnings.append(
                    f"VRAM disponível abaixo da meta de {reserve}%: "
                    f"{free_vram:.0f} MB livres; referência {required_vram:.0f} MB. "
                    "A AlexIA continuará tentando executar."
                )
        else:
            checks["vram"] = {"ok": None, "available": False}
            if require_gpu_monitoring:
                warnings.append("Não foi possível medir a VRAM; o início será tentado mesmo assim.")
    else:
        checks["vram"] = {"ok": None, "available": False}
        if require_gpu_monitoring:
            warnings.append("Monitoramento da VRAM indisponível; a AlexIA tentará iniciar o modelo.")

    return {
        "allowed": True,
        "within_reserve": not warnings,
        "reserve_percent": reserve,
        "checks": checks,
        "warnings": warnings,
        # Kept as an empty compatibility field; resource pressure is no longer a blocker.
        "blockers": [],
    }
