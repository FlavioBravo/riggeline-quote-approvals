import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_review_roles_and_edit_stub(client: AsyncClient) -> None:
    processed = await client.post("/quotes/process-samples")
    assert processed.status_code == 200
    by_id = {item["draft_id"]: item for item in processed.json()}
    assert by_id["DQ-24101"]["status"] == "specialist_only"
    assert by_id["DQ-24101"]["approver_id"] is None
    assert by_id["DQ-24110"]["status"] == "duplicate"
    assert by_id["DQ-24110"]["duplicate_of"] == "DQ-24102"

    specialist = {"X-User-Id": "S01"}
    listed = await client.get("/quotes", headers=specialist)
    assert listed.status_code == 200
    listed_ids = {item["draft_id"] for item in listed.json()}
    assert "DQ-24101" in listed_ids
    assert "DQ-24110" not in listed_ids

    wrong_step = await client.post("/quotes/DQ-24101/approve", headers={"X-User-Id": "U01"})
    assert wrong_step.status_code == 403

    approved = await client.post("/quotes/DQ-24101/approve", headers=specialist)
    assert approved.status_code == 200
    assert approved.json()["workflow_status"] == "approved"

    again = await client.post("/quotes/DQ-24101/approve", headers=specialist)
    assert again.status_code == 409

    manager_quote = by_id["DQ-24102"]
    assert manager_quote["status"] == "approver_required"
    approver_id = manager_quote["approver_id"]
    assert approver_id

    moved = await client.post("/quotes/DQ-24102/approve", headers=specialist)
    assert moved.status_code == 200
    assert moved.json()["workflow_status"] == "pending_approver"

    other_id = "U05" if approver_id != "U05" else "U01"
    denied = await client.post("/quotes/DQ-24102/approve", headers={"X-User-Id": other_id})
    assert denied.status_code == 403

    final = await client.post("/quotes/DQ-24102/approve", headers={"X-User-Id": approver_id})
    assert final.status_code == 200
    assert final.json()["workflow_status"] == "approved"

    edited = await client.patch("/quotes/DQ-24102", headers=specialist)
    assert edited.status_code == 501
    assert "reprice" in edited.json()["detail"]
