"""Offline audit of curated claims, independent of retrieval keywords."""
from collections import defaultdict
from itertools import combinations
from pathlib import Path

from backend.memory.knowledge_governance import approved_rows


def audit_collection(directory: Path, areas):
    """Check all configured packs without writing indexes or calling the model.

    Intervals are half-open [reviewed, expires), like SINAPSE retrieval.
    Identical values are compatible. Different canonical claim identifiers
    remain independent; this is not a semantic or factual verifier.
    """
    directory = Path(directory)
    names = sorted(set(areas))
    errors = []
    claims = defaultdict(lambda: defaultdict(list))
    count = 0
    try:
        unexpected = sorted({path.stem for path in directory.glob("*.json")} - set(names))
    except OSError as exc:
        unexpected = []
        errors.append({"area": "collection", "reason": type(exc).__name__})
    for area in unexpected:
        errors.append({"area": area, "reason": "unconfigured_pack"})
    if not names:
        errors.append({"area": "collection", "reason": "no_configured_areas"})
    for area in names:
        try:
            rows = approved_rows((directory / f"{area}.json").read_bytes())
        except (OSError, ValueError, TypeError, KeyError, RecursionError) as exc:
            errors.append({"area": area, "reason": type(exc).__name__})
            continue
        count += len(rows)
        for key, _, source, reviewed, expires, claim, value, _ in rows:
            claims[claim][(reviewed, expires, value)].append({
                "area": area, "id": key, "source": source,
            })
    conflicts = []
    for claim, groups in sorted(claims.items()):
        for first, second in combinations(sorted(groups), 2):
            if first[2] == second[2] or max(first[0], second[0]) >= min(first[1], second[1]):
                continue
            conflicts.append({
                "claim": claim,
                "overlap": [max(first[0], second[0]), min(first[1], second[1])],
                "alternatives": [
                    {"value": group[2], "reviewed": group[0], "expires": group[1],
                     "references": sorted(groups[group], key=lambda item: (item["area"], item["id"]))}
                    for group in (first, second)
                ],
            })
    return {"ok": not errors and not conflicts, "approved_records": count,
            "distinct_claims": len(claims), "errors": errors, "conflicts": conflicts}
