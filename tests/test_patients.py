import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_patients_endpoints_unauthenticated(client: AsyncClient):
    # Unauthenticated requests must be rejected
    res = await client.get("/api/v1/patients/me")
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_parent_cannot_link_a_therapist_directly(client: AsyncClient):
    """Links only come from a therapist accepting a request, never from the parent."""
    headers = {"X-Patient-UID": "patient_user_a"}
    await client.post(
        "/api/v1/profiles",
        json={"parent_name": "Ahmad", "child_name": "Hamza", "phone": "+923001234567"},
        headers=headers,
    )
    payload = {
        "doctor_id": "doc-1234-uuid",
        "name": "Hamza Ali",
        "age": 6,
        "phone": "+92 300 1234567",
        "parent_email": "parent@example.com",
        "accuracy": 75.5,
    }
    create_res = await client.post("/api/v1/patients", json=payload, headers=headers)
    assert create_res.status_code == 403
    update_res = await client.put("/api/v1/patients/me", json=payload, headers=headers)
    assert update_res.status_code == 403

    # Nothing was linked
    get_res = await client.get("/api/v1/patients/me", headers=headers)
    assert get_res.status_code == 404
    status_res = await client.get("/api/v1/therapists/my-status", headers=headers)
    assert status_res.json()["status"] == "none"

    # Deleting when not linked is still fine
    del_res = await client.delete("/api/v1/patients/me", headers=headers)
    assert del_res.status_code == 204
