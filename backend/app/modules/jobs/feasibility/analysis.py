import math
from itertools import combinations
from app.modules.jobs.feasibility.schemas import AdvisorRequest


def effective_state(criterion, cell):
    if not cell or cell.get("state") not in {"supported", "not_supported"}:
        return "unknown"
    if criterion["kind"] == "experience":
        value = cell.get("observed_years")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 60:
            return "unknown"
        return "supported" if value >= criterion["minimum_years"] else "not_supported"
    return cell["state"]


def pool_counts(context, criteria=None):
    criteria = criteria if criteria is not None else context["criteria"]
    required = [row for row in criteria if row["required"]]
    if not required:
        raise ValueError("Keep at least one mandatory requirement")
    counts = {"evidence_supported": 0, "explicit_gap": 0, "unresolved": 0, "total": len(context["matrix"])}
    for row in context["matrix"]:
        cells = {cell["criterion_id"]: cell for cell in row["cells"]}
        states = [effective_state(criterion, cells.get(criterion["id"])) for criterion in required]
        key = "explicit_gap" if "not_supported" in states else "unresolved" if "unknown" in states else "evidence_supported"
        counts[key] += 1
    return counts


def changed_criteria(context, changes):
    changes = AdvisorRequest(changes=changes).changes
    if len({row.criterion_id for row in changes}) != len(changes):
        raise ValueError("Change each requirement at most once")
    criteria = {row["id"]: dict(row) for row in context["criteria"]}
    for change in changes:
        criterion = criteria.get(change.criterion_id)
        if not criterion:
            raise ValueError("Choose a requirement from this job")
        if criterion["locked"]:
            raise ValueError("Essential locked requirements cannot be changed")
        if not criterion["required"]:
            raise ValueError("Only mandatory requirements can be relaxed")
        if change.action == "make_desirable":
            if change.minimum_years is not None:
                raise ValueError("A desirable change cannot also change experience years")
            criterion["required"] = False
        else:
            if criterion["kind"] != "experience" or change.minimum_years is None or change.minimum_years >= criterion["minimum_years"]:
                raise ValueError("Choose a lower explicit experience threshold")
            criterion["minimum_years"] = change.minimum_years
    if not any(row["required"] for row in criteria.values()):
        raise ValueError("Keep at least one mandatory requirement")
    return list(criteria.values()), [row.model_dump() for row in changes]


def scenario(context, changes):
    criteria, changes = changed_criteria(context, changes)
    baseline, counts = pool_counts(context), pool_counts(context, criteria)
    by_id = {row["id"]: row for row in context["criteria"]}
    descriptions = [by_id[row["criterion_id"]]["label"] + (
        " becomes desirable" if row["action"] == "make_desirable" else f" minimum becomes {row['minimum_years']:g} years") for row in changes]
    return {"changes": changes, "description": "; ".join(descriptions), "baseline": baseline, "counts": counts,
        "additional_supported": counts["evidence_supported"] - baseline["evidence_supported"],
        "mandatory_retained": [row["id"] for row in criteria if row["required"]],
        "locked_retained": [row["id"] for row in criteria if row["locked"]],
        "snapshot_hash": context["snapshot_hash"]}


def describe_pool(context):
    warnings = ["Counts describe evidence in this saved applicant pool, not verified ability or the wider labour market."]
    if context["pool"] == "synthetic":
        warnings.append("Synthetic demonstration data is selected; these records are not real applicants.")
    if context["readiness"]["evidence_ready"] < 5:
        warnings.append("Fewer than five CVs have current evidence; treat these results as exploratory.")
    if context["readiness"]["evidence_ready"] < context["readiness"]["total"]:
        warnings.append("Incomplete or outdated evidence remains unresolved; missing information does not prove a skill is absent.")
    return {key: context[key] for key in ["job_id", "job_version", "requirement_revision", "pool", "snapshot_hash", "readiness"]} | {
        "criteria": [{key: value for key, value in row.items() if key != "source_text"} for row in context["criteria"]],
        "baseline": pool_counts(context), "warnings": warnings}


def find_bottlenecks(context, limit=8):
    if not 1 <= limit <= 10:
        raise ValueError("Choose one to ten scenarios")
    coverage = []
    for criterion in context["criteria"]:
        counts = {"supported": 0, "not_supported": 0, "unknown": 0}
        for row in context["matrix"]:
            cell = next((cell for cell in row["cells"] if cell["criterion_id"] == criterion["id"]), None)
            counts[effective_state(criterion, cell)] += 1
        coverage.append({"criterion_id": criterion["id"], "label": criterion["label"], "required": criterion["required"],
            "locked": criterion["locked"], **counts})
    editable = [row for row in context["criteria"] if row["required"] and not row["locked"]]
    scenarios = []
    single_gains = {}
    required_count = sum(row["required"] for row in context["criteria"])
    for size in [1, 2]:
        if size >= required_count:
            continue
        for group in combinations(editable, size):
            result = scenario(context, [{"criterion_id": row["id"], "action": "make_desirable"} for row in group])
            if size == 1:
                single_gains[group[0]["id"]] = result["additional_supported"]
            result["combination_gain"] = result["additional_supported"] - max((single_gains.get(row["id"], 0) for row in group), default=0)
            if result["additional_supported"] > 0:
                scenarios.append(result)
    scenarios.sort(key=lambda row: (-row["additional_supported"], len(row["changes"]), row["description"]))
    return {"snapshot_hash": context["snapshot_hash"], "baseline": pool_counts(context), "coverage": coverage,
        "scenarios": scenarios[:limit], "tested_scenarios": sum(1 for size in [1, 2] if size < required_count for _ in combinations(editable, size)),
        "note": "Scenarios relax only unlocked mandatory criteria. Their benefit must be weighed against the removed requirements."}
