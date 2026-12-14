from typing import Any

MIN_SYSTEM_RESERVE_PERCENT = 30
MAX_ALEXIA_CPU_THREADS_PERCENT = 100 - MIN_SYSTEM_RESERVE_PERCENT


def effective_thread_count(
    configured_threads: int,
    logical_cores: int | None,
) -> int:
    """Limit AlexIA's CPU worker threads to the non-reserved logical capacity."""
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
    """Evaluate whether starting/continuing the local model respects the 30% reserve.

    CPU thread limits are enforced separately. CPU utilization is a point-in-time
    admission check only; it cannot guarantee a fixed utilization ceiling.
    """
    reserve = MIN_SYSTEM_RESERVE_PERCENT
    blockers: list[str] = []
    checks: dict[str, Any] = {}

    cpu = snapshot.get("cpu") or {}
    cpu_usage = cpu.get("usage_percent")
    if check_cpu_load and isinstance(cpu_usage, (int, float)):
        cpu_ok = cpu_usage <= 100 - reserve
        checks["cpu"] = {
            "ok": cpu_ok,
            "usage_percent": cpu_usage,
            "maximum_before_start_percent": 100 - reserve,
        }
        if not cpu_ok:
            blockers.append(
                f"CPU já está com {cpu_usage:.1f}% de uso; a AlexIA só iniciará "
                f"com uso abaixo de {100 - reserve}%."
            )

    memory = snapshot.get("memory") or {}
    total_ram = memory.get("total_mb")
    available_ram = memory.get("available_mb")
    if isinstance(total_ram, (int, float)) and total_ram > 0 and isinstance(available_ram, (int, float)):
        required_ram = total_ram * reserve / 100
        ram_ok = available_ram >= required_ram
        checks["memory"] = {
            "ok": ram_ok,
            "available_mb": available_ram,
            "minimum_available_mb": round(required_ram),
            "reserve_percent": reserve,
        }
        if not ram_ok:
            blockers.append(
                f"RAM disponível abaixo da reserva de {reserve}%: "
                f"{available_ram:.0f} MB livres; mínimo {required_ram:.0f} MB."
            )
    else:
        checks["memory"] = {"ok": False, "available": False}
        blockers.append("Não foi possível verificar a memória RAM disponível.")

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
                "minimum_available_mb": round(required_vram),
                "reserve_percent": reserve,
            }
            if not vram_ok:
                blockers.append(
                    f"VRAM disponível abaixo da reserva de {reserve}%: "
                    f"{free_vram:.0f} MB livres; mínimo {required_vram:.0f} MB."
                )
        else:
            checks["vram"] = {"ok": False, "available": False}
            blockers.append("Não foi possível verificar a VRAM disponível.")
    else:
        # CPU-only mode may proceed without VRAM metrics. GPU mode may not.
        checks["vram"] = {"ok": None, "available": False}
        if require_gpu_monitoring:
            blockers.append(
                "Não foi possível verificar a VRAM, portanto o modelo não será iniciado "
                "com aceleração GPU sem confirmar a reserva de 30%."
            )

    return {
        "allowed": not blockers,
        "reserve_percent": reserve,
        "checks": checks,
        "blockers": blockers,
    }
