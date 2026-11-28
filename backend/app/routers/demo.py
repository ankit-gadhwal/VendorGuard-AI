"""Demo scenarios, edge-case catalog, and seeding endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlmodel import Session

from app.db import get_session
from app.services.demo_fixtures import (
    EDGE_CASE_CATALOG,
    get_scenario_definitions,
    seed_demo_scenarios,
)

router = APIRouter(prefix="/api/demo", tags=["demo"])


@router.get("/edge-cases")
def list_edge_cases():
    """Return documentation of the designed non-trivial edge cases."""
    return {"edge_cases": EDGE_CASE_CATALOG}


@router.get("/presets")
def list_form_presets():
    """Return form presets so reviewers/evaluators can test scenarios from the UI."""
    presets = []
    for sc in get_scenario_definitions():
        presets.append(
            {
                "scenario_tag": sc["scenario_tag"],
                "label": sc["form"]["legal_name"],
                "form": sc["form"],
            }
        )
    return {"presets": presets}


@router.post("/seed")
async def trigger_seed(
    reset: bool = Query(default=False),
    session: Session = Depends(get_session),
):
    """Populate (or reset) the database with the 7 curated onboarding scenarios."""
    created = await seed_demo_scenarios(session, reset=reset)
    return {"seeded_count": created, "reset": reset}
