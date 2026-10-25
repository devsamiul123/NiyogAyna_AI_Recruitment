import argparse
import asyncio
import json
import sys
from uuid import UUID
from app.integrations.recruitment_mcp import RecruitmentGateway, read_session
from app.modules.jobs.feasibility.client import AdvisorClient
from app.modules.jobs.feasibility.schemas import AdvisorRequest
from app.modules.jobs.feasibility.workflow import build_feasibility_graph


async def demonstrate(job_id, pool, changes, criterion_id=None, parameters=None):
    gateway = RecruitmentGateway()
    token = gateway.session_token or read_session(gateway.session_file)
    async with AdvisorClient(token, parameters) as client:
        state = await build_feasibility_graph(client, job_id, pool, changes).ainvoke({})
        result = state["result"]
        if criterion_id:
            result["evidence"] = await client.call("get_requirement_evidence", {"job_id": str(job_id), "pool": pool,
                "snapshot_hash": result["pool"]["snapshot_hash"], "criterion_id": criterion_id, "limit": 3})
        return {"result": result, "trace": client.trace}


def main():
    parser = argparse.ArgumentParser(description="Read the same advisor MCP tools as the web workspace, without saving an analysis run")
    parser.add_argument("--job-id", type=UUID, required=True)
    parser.add_argument("--pool", choices=["live", "synthetic"], required=True)
    parser.add_argument("--make-desirable", action="append", default=[], metavar="CRITERION_ID")
    parser.add_argument("--evidence", metavar="CRITERION_ID")
    args = parser.parse_args()
    try:
        payload = AdvisorRequest(pool=args.pool, changes=[{"criterion_id": key, "action": "make_desirable"} for key in args.make_desirable])
        result = asyncio.run(demonstrate(args.job_id, args.pool, [row.model_dump() for row in payload.changes], args.evidence))
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except Exception:
        print("Advisor demonstration failed. Check interviewer login, owned job, confirmed requirements and current evidence; refresh changed sources.", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
