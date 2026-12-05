"""Feedback submission and administration endpoint tests."""

from uuid import UUID


ADMIN_HEADERS = {"X-Admin-Key": "briefready-dev-admin"}


def test_feedback_submission_and_admin_status_workflow(client):
    created = client.post(
        "/api/feedback",
        json={
            "name": "A User",
            "email": "user@gmail.com",
            "feedback_type": "feature_request",
            "message": "Please add export.",
            "page_or_context": "brief page",
        },
    )

    assert created.status_code == 201
    item = created.json()
    assert UUID(item["id"])
    assert item["status"] == "new"
    assert item["feedback_type"] == "feature_request"

    listed = client.get("/api/admin/feedback", headers=ADMIN_HEADERS)
    assert listed.status_code == 200
    assert listed.json()[0]["email"] == "user@gmail.com"

    updated = client.patch(
        f"/api/admin/feedback/{item['id']}",
        headers=ADMIN_HEADERS,
        json={"status": "reviewed"},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "reviewed"


def test_feedback_rejects_invalid_email_and_admin_is_protected(client):
    invalid = client.post(
        "/api/feedback",
        json={
            "name": "A User",
            "email": "not-an-email",
            "feedback_type": "issue",
            "message": "It broke.",
        },
    )
    assert invalid.status_code == 422
    assert client.get("/api/admin/feedback").status_code == 401


def test_admin_status_validation_and_missing_record(client):
    invalid = client.patch(
        "/api/admin/feedback/00000000-0000-0000-0000-000000000001",
        headers=ADMIN_HEADERS,
        json={"status": "closed"},
    )
    missing = client.patch(
        "/api/admin/feedback/00000000-0000-0000-0000-000000000001",
        headers=ADMIN_HEADERS,
        json={"status": "resolved"},
    )

    assert invalid.status_code == 422
    assert missing.status_code == 404


def test_health_reports_safe_memory_and_mock_defaults(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["database"] == "memory"
    assert response.json()["provider"] == "mock"
