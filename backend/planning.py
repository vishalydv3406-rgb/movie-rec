from fastapi import APIRouter, HTTPException

from planner import Options, plan

router = APIRouter(prefix="/api/v1/double-features", tags=["movie nights"])


def solve(body: Options, optimal: bool) -> dict:
    from .ml import catalog

    outcome = plan(catalog(), body, optimal)
    if not outcome:
        raise HTTPException(404, "No programme fits these constraints")
    return outcome


@router.post("/plan")
def quick(body: Options) -> dict:
    return solve(body, False)


@router.post("/optimize")
def optimize(body: Options) -> dict:
    return solve(body, True)
