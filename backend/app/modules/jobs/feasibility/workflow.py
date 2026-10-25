from typing import TypedDict
from langgraph.graph import END, START, StateGraph


class AdvisorState(TypedDict, total=False):
    pool: dict
    findings: dict
    simulation: dict | None
    result: dict


def build_feasibility_graph(client, job_id, pool, changes):
    async def establish_snapshot(state):
        result = await client.call("describe_applicant_pool", {"job_id": str(job_id), "pool": pool})
        return {"pool": result}

    async def analyze_combinations(state):
        result = await client.call("find_requirement_bottlenecks", {"job_id": str(job_id), "pool": pool,
            "snapshot_hash": state["pool"]["snapshot_hash"]})
        return {"findings": result}

    async def simulate_changes(state):
        if not changes:
            return {"simulation": None}
        result = await client.call("simulate_requirement_changes", {"job_id": str(job_id), "pool": pool,
            "snapshot_hash": state["pool"]["snapshot_hash"], "changes": changes})
        return {"simulation": result}

    async def prepare_report(state):
        snapshot = state["pool"]["snapshot_hash"]
        if state["findings"]["snapshot_hash"] != snapshot or (state.get("simulation") and state["simulation"]["snapshot_hash"] != snapshot):
            raise ValueError("Advisor tools returned inconsistent snapshots")
        return {"result": {"pool": state["pool"], "findings": state["findings"], "simulation": state.get("simulation")}}

    builder = StateGraph(AdvisorState)
    for name, node in [("snapshot", establish_snapshot), ("bottlenecks", analyze_combinations),
            ("simulation", simulate_changes), ("report", prepare_report)]:
        builder.add_node(name, node)
    builder.add_edge(START, "snapshot")
    builder.add_edge("snapshot", "bottlenecks")
    builder.add_edge("bottlenecks", "simulation")
    builder.add_edge("simulation", "report")
    builder.add_edge("report", END)
    return builder.compile()
