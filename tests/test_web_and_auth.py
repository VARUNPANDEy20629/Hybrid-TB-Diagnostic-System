import io
import numpy as np
from PIL import Image
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import src.auth_service as auth_service
import src.web_service as web_service
import server


def _make_synthetic_xray_png() -> bytes:
    """Create a synthetic grayscale chest X-ray PNG in memory for testing."""
    arr = np.zeros((160, 160), dtype=np.uint8)
    # Brighter lung-field patches + apical asymmetry
    arr[25:130, 22:70] = 140
    arr[25:130, 90:138] = 110
    arr[28:65, 26:65] = 205
    img = Image.fromarray(arr, mode="L")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def isolated_state(tmp_path, monkeypatch):
    xray_dir = tmp_path / "xrays"
    monkeypatch.setattr(auth_service, "STATE_DIR", tmp_path)
    monkeypatch.setattr(auth_service, "USERS_FILE", tmp_path / "users.json")
    monkeypatch.setattr(auth_service, "SESSIONS_FILE", tmp_path / "sessions.json")
    monkeypatch.setattr(auth_service, "SECRET_KEY_FILE", tmp_path / ".auth_secret")
    monkeypatch.setattr(web_service, "STATE_DIR", tmp_path)
    monkeypatch.setattr(web_service, "HISTORY_FILE", tmp_path / "screening_history.json")
    monkeypatch.setattr(web_service, "XRAY_HISTORY_FILE", tmp_path / "xray_submissions.json")
    monkeypatch.setattr(web_service, "AUDIT_FILE", tmp_path / "audit_log.json")
    monkeypatch.setattr(web_service, "XRAY_UPLOAD_DIR", xray_dir)
    monkeypatch.setattr(server, "XRAY_UPLOAD_DIR", xray_dir)
    return tmp_path


def test_dual_login_xray_processing_and_doctor_tracking(isolated_state):
    client = TestClient(server.app)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    # Unauthenticated access rejected
    assert client.get("/api/xray/submissions").status_code == 401

    # Register User (patient perspective) and Doctor (clinician perspective)
    user_reg = client.post(
        "/api/auth/register",
        json={
            "email": "patient.test@tb-lab.org",
            "password": "Password123",
            "full_name": "Test Patient",
            "account_type": "user",
        },
    )
    assert user_reg.status_code == 200
    user_data = user_reg.json()
    assert user_data["user"]["account_type"] == "user"
    user_headers = {"Authorization": f"Bearer {user_data['token']}"}

    doc_reg = client.post(
        "/api/auth/register",
        json={
            "email": "doctor.test@tb-lab.org",
            "password": "Password123",
            "full_name": "Dr. Test Clinician",
            "account_type": "doctor",
        },
    )
    assert doc_reg.status_code == 200
    doc_data = doc_reg.json()
    assert doc_data["user"]["account_type"] == "doctor"
    doc_headers = {"Authorization": f"Bearer {doc_data['token']}"}

    # Cross-portal login rejection check
    wrong_portal = client.post(
        "/api/auth/login",
        json={"email": "patient.test@tb-lab.org", "password": "Password123", "account_type": "doctor"},
    )
    assert wrong_portal.status_code == 401

    # User uploads a Chest X-ray image
    png_bytes = _make_synthetic_xray_png()
    upload_resp = client.post(
        "/api/xray/upload",
        headers=user_headers,
        files={"file": ("chest_pa.png", png_bytes, "image/png")},
        data={"case_label": "Chest-PA-Check", "notes": "3 week cough"},
    )
    assert upload_resp.status_code == 200
    sub = upload_resp.json()["submission"]
    assert sub["id"].startswith("XRAY-")
    assert sub["status"] == "pending_review"
    assert sub["image_metrics"]["width"] == 160
    assert sub["image_metrics"]["height"] == 160
    assert sub["combined_score_percent"] > 0

    # Both original & processed images are downloadable
    assert client.get(f"/api/xray/image/{sub['id']}/original", headers=user_headers).status_code == 200
    assert client.get(f"/api/xray/image/{sub['id']}/processed", headers=doc_headers).status_code == 200

    # User cannot submit doctor review
    forbidden = client.post(
        f"/api/xray/submissions/{sub['id']}/review",
        headers=user_headers,
        json={"status": "follow_up", "clinical_notes": "Should fail"},
    )
    assert forbidden.status_code == 403

    # Doctor sees the user's X-ray in the Doctor Queue and submits a tracked review
    doc_list = client.get("/api/xray/submissions", headers=doc_headers).json()["items"]
    assert any(item["id"] == sub["id"] for item in doc_list)

    review_resp = client.post(
        f"/api/xray/submissions/{sub['id']}/review",
        headers=doc_headers,
        json={
            "status": "follow_up",
            "recommendation": "Order sputum GeneXpert test",
            "clinical_notes": "Upper-zone asymmetry observed; clinical follow-up advised.",
        },
    )
    assert review_resp.status_code == 200
    reviewed = review_resp.json()["submission"]
    assert reviewed["status"] == "follow_up"
    assert len(reviewed["tracking_history"]) == 2

    # User tracks the X-ray and sees the doctor's review
    user_list = client.get("/api/xray/submissions", headers=user_headers).json()["items"]
    assert len(user_list) == 1
    assert user_list[0]["status"] == "follow_up"
    assert user_list[0]["doctor_review"]["reviewed_by_name"] == "Dr. Test Clinician"
    assert "GeneXpert" in user_list[0]["doctor_review"]["recommendation"]


def test_symptom_screening_and_logout(isolated_state):
    reg = server.api_register(
        server.RegisterRequest(
            email="symptom.user@tb-lab.org",
            password="Password123",
            full_name="Symptom User",
            account_type="user",
        )
    )
    token = reg["token"]
    auth_header = f"Bearer {token}"
    user = server.require_user(auth_header)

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
    assert screen["result"]["score_percent"] > 50
    assert len(screen["result"]["contributions"]) == 7

    scr_pdf = server.api_history_pdf_report(
        record_id=screen["result"]["id"],
        token=token,
        authorization=None,
    )
    assert scr_pdf.media_type == "application/pdf"
    assert scr_pdf.body.startswith(b"%PDF-")

    out = server.api_logout(authorization=auth_header)
    assert out["logged_out"] is True
    with pytest.raises(HTTPException) as exc_after:
        server.require_user(auth_header)
    assert exc_after.value.status_code == 401


def test_google_login_and_password_reset_flow(isolated_state):
    client = TestClient(server.app)

    # Google Sign-In creates a new Patient account
    g_patient = client.post(
        "/api/auth/google",
        json={"email": "patient.google@gmail.com", "full_name": "Google Patient", "account_type": "user"},
    )
    assert g_patient.status_code == 200
    assert g_patient.json()["user"]["account_type"] == "user"
    assert g_patient.json()["user"]["auth_provider"] == "google"

    # Cross-portal Google sign-in attempt is blocked
    g_mismatch = client.post(
        "/api/auth/google",
        json={"email": "patient.google@gmail.com", "account_type": "doctor"},
    )
    assert g_mismatch.status_code == 400

    # Password Reset link generation -> reset -> login with new password
    forgot = client.post("/api/auth/forgot-password", json={"email": "patient.google@gmail.com"})
    assert forgot.status_code == 200
    reset_token = forgot.json()["reset_token"]
    assert "reset_token=" in forgot.json()["reset_url"]

    reset = client.post(
        "/api/auth/reset-password",
        json={"token": reset_token, "new_password": "NewSecurePassword9"},
    )
    assert reset.status_code == 200
    assert reset.json()["reset"] is True

    # Token cannot be reused
    reused = client.post(
        "/api/auth/reset-password",
        json={"token": reset_token, "new_password": "AnotherPassword9"},
    )
    assert reused.status_code == 400

    # New password works for login
    login_ok = client.post(
        "/api/auth/login",
        json={"email": "patient.google@gmail.com", "password": "NewSecurePassword9", "account_type": "user"},
    )
    assert login_ok.status_code == 200


def test_gemini_patient_guide_and_xray_report_routes(isolated_state, monkeypatch):
    import src.ai.gemini_guide as gemini_guide

    client = TestClient(server.app)
    reg = client.post(
        "/api/auth/register",
        json={
            "email": "guide.user@tb-lab.org",
            "password": "Password123",
            "full_name": "Guide Patient",
            "account_type": "user",
        },
    ).json()
    headers = {"Authorization": f"Bearer {reg['token']}"}

    png_bytes = _make_synthetic_xray_png()
    up = client.post(
        "/api/xray/upload",
        headers=headers,
        files={"file": ("chest_scan.png", png_bytes, "image/png")},
        data={"case_label": "Guide-XRay-Test", "notes": "2 week cough"},
    ).json()["submission"]

    captured = {}

    def fake_ask(question, submission=None, previous_interaction_id=None, include_images=True):
        captured["question"] = question
        captured["submission_id"] = submission["id"] if submission else None
        captured["include_images"] = include_images
        return {
            "answer": "Mocked Gemini explanation grounded in scan metrics.",
            "interaction_id": "int_mock_123",
            "model": gemini_guide.GEMINI_MODEL,
            "attached_scan_id": submission["id"] if submission else None,
            "attached_scan_label": submission["case_label"] if submission else None,
            "images_attached": 2 if submission and include_images else 0,
        }

    monkeypatch.setattr(server, "ask_gemini_patient_guide", fake_ask)
    monkeypatch.setattr(
        server,
        "generate_xray_scan_report",
        lambda sub: {
            "report": f"## Scan Report for {sub['id']}\nScore: {sub['combined_score_percent']}%",
            "interaction_id": "int_rep_456",
            "model": gemini_guide.GEMINI_MODEL,
            "submission_id": sub["id"],
            "case_label": sub["case_label"],
            "score_percent": sub["combined_score_percent"],
            "class_label": sub["class_label"],
            "images_attached": 2,
        },
    )

    st_resp = client.get("/api/guide/status", headers=headers)
    assert st_resp.status_code == 200
    assert st_resp.json()["scan_count"] == 1

    ask_resp = client.post(
        "/api/guide/ask",
        headers=headers,
        json={"question": "How does TB affect the lungs based on my scan?"},
    )
    assert ask_resp.status_code == 200
    assert ask_resp.json()["attached_scan_id"] == up["id"]
    assert ask_resp.json()["images_attached"] == 2
    assert captured["submission_id"] == up["id"]

    rep_resp = client.post(
        "/api/guide/xray-report",
        headers=headers,
        json={"submission_id": up["id"]},
    )
    assert rep_resp.status_code == 200
    assert up["id"] in rep_resp.json()["report"]

    # Download complete PDF report containing X-ray images, metrics, and persisted Gemini AI report
    assert client.get(f"/api/xray/submissions/{up['id']}/report.pdf").status_code == 401
    pdf_resp = client.get(
        f"/api/xray/submissions/{up['id']}/report.pdf?generate_ai=false",
        headers=headers,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")
    assert len(pdf_resp.content) > 1500
