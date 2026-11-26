import io
import json
import pytest
from fastapi import HTTPException

import src.auth_service as auth_service
import src.web_service as web_service
import server


@pytest.fixture()
def isolated_state(tmp_path, monkeypatch):
    monkeypatch.setattr(auth_service, "STATE_DIR", tmp_path)
    monkeypatch.setattr(auth_service, "USERS_FILE", tmp_path / "users.json")
    monkeypatch.setattr(auth_service, "SESSIONS_FILE", tmp_path / "sessions.json")
    monkeypatch.setattr(auth_service, "SECRET_KEY_FILE", tmp_path / ".auth_secret")
    monkeypatch.setattr(web_service, "STATE_DIR", tmp_path)
    monkeypatch.setattr(web_service, "HISTORY_FILE", tmp_path / "screening_history.json")
    monkeypatch.setattr(web_service, "AUDIT_FILE", tmp_path / "audit_log.json")
    return tmp_path


def test_full_auth_and_screening_lifecycle(isolated_state):
    health = server.health()
    assert health["status"] == "ok"

    # Unauthenticated token check is rejected
    with pytest.raises(HTTPException) as exc_info:
        server.require_user(None)
    assert exc_info.value.status_code == 401

    # Register a new researcher
    reg = server.api_register(
        server.RegisterRequest(
            email="test.user@tb-lab.org",
            password="Password123",
            full_name="Test Researcher",
            role="Researcher",
            department="AI Unit",
        )
    )
    token = reg["token"]
    auth_header = f"Bearer {token}"
    user = server.require_user(auth_header)

    # Update theme & profile
    prof = server.api_update_profile(
        server.ProfileUpdateRequest(theme="dark", full_name="Dr. Test Researcher"),
        user=user,
    )
    assert prof["user"]["theme"] == "dark"
    assert prof["user"]["full_name"] == "Dr. Test Researcher"

    # Run a single TB screening
    screen = server.api_screen(
        server.ScreeningRequest(
            cough_duration_weeks=5.0,
            cough_severity=3,
            fever=2,
            night_sweats=2,
            weight_loss=2,
            blood_in_sputum=1,
            fatigue=3,
            case_label="Unit-Test-Case",
            notes="Synthetic validation",
        ),
        user=user,
    )
    result = screen["result"]
    assert result["score_percent"] > 50
    assert len(result["contributions"]) == 7

    # Run sample batch CSV
    batch = server.api_batch_sample(user=user)
    assert batch["processed_count"] >= 2

    # History contains the saved single screening
    hist = server.api_history(user=user)
    assert len(hist["items"]) == 1

    # Audit log recorded actions
    audit = server.api_audit(user=user)
    assert len(audit["entries"]) >= 3

    # Logout invalidates token
    out = server.api_logout(authorization=auth_header)
    assert out["logged_out"] is True
    with pytest.raises(HTTPException) as exc_after:
        server.require_user(auth_header)
    assert exc_after.value.status_code == 401
