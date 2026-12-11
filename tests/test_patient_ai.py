import io
import numpy as np
from PIL import Image
import httpx
import pytest
from fastapi import HTTPException

import server
import src.auth_service as auth_service
import src.patient_ai as patient_ai
import src.web_service as web_service


def _make_synthetic_xray_png() -> bytes:
    arr = np.zeros((160, 160), dtype=np.uint8)
    arr[25:130, 22:70] = 140
    arr[25:130, 90:138] = 110
    arr[28:65, 26:65] = 205
    img = Image.fromarray(arr, mode="L")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def isolated_ai_state(tmp_path, monkeypatch):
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
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(patient_ai, "PROJECT_ROOT", tmp_path)
    return tmp_path


def _register_and_seed_patient():
    p_reg = server.api_register(
        server.RegisterRequest(
            email="ai.patient@tb-lab.org",
            password="Password123",
            full_name="AI Test Patient",
            account_type="user",
        )
    )
    p_user = server.require_user(f"Bearer {p_reg['token']}")

    d_reg = server.api_register(
        server.RegisterRequest(
            email="ai.doctor@tb-lab.org",
            password="Password123",
            full_name="Dr. AI Reviewer",
            account_type="doctor",
        )
    )
    d_user = server.require_user(f"Bearer {d_reg['token']}")

    scr = server.api_screen(
        server.ScreeningRequest(
            cough_duration_weeks=5,
            cough_severity=3,
            fever=2,
            night_sweats=2,
            weight_loss=1,
            blood_in_sputum=1,
            fatigue=2,
            case_label="Persistent Cough Check",
        ),
        user=p_user,
    )["result"]

    xray = web_service.submit_xray_screening(
        image_bytes=_make_synthetic_xray_png(),
        filename="chest_pa.png",
        user_email=p_user["email"],
        user_name=p_user["full_name"],
        case_label="Upper Zone Check",
        notes="5 week cough",
    )

    web_service.review_xray_submission(
        submission_id=xray["id"],
        doctor_email=d_user["email"],
        doctor_name=d_user["full_name"],
        status="follow_up",
        recommendation="Order sputum GeneXpert MTB/RIF test",
        clinical_notes="Upper-lobe asymmetry warrants confirmatory testing.",
    )
    return p_user, scr, xray


def test_patient_ai_auth_and_local_fallback_answers(isolated_ai_state):
    with pytest.raises(HTTPException) as exc:
        server.require_user(None)
    assert exc.value.status_code == 401

    p_user, scr, xray = _register_and_seed_patient()

    status_data = server.api_patient_ai_status(user=p_user)
    assert status_data["gemini_configured"] is False
    assert status_data["mode"] == "local_fallback"
    assert status_data["latest_screening"]["id"] == scr["id"]
    assert status_data["latest_xray"]["id"] == xray["id"]

    # 1. Explain patient's own screening
    scr_body = server.api_patient_ai_chat(
        server.PatientAIChatRequest(question="Explain my symptom screening score"),
        user=p_user,
    )
    assert scr_body["mode"] == "local_fallback"
    assert scr["id"] in scr_body["answer"]
    assert str(scr["score_percent"]) in scr_body["answer"]
    assert scr_body["context_used"]["screening_id"] == scr["id"]

    # 2. Explain patient's own X-ray + doctor review
    xray_body = server.api_patient_ai_chat(
        server.PatientAIChatRequest(question="Explain my uploaded X-ray report and doctor review"),
        user=p_user,
    )
    assert xray_body["mode"] == "local_fallback"
    assert xray["id"] in xray_body["answer"]
    assert "GeneXpert" in xray_body["answer"]
    assert "Dr. AI Reviewer" in xray_body["answer"]

    # 3. Project architecture question
    proj_body = server.api_patient_ai_chat(
        server.PatientAIChatRequest(question="How does fuzzy logic and Random Forest work in this project?"),
        user=p_user,
    )
    assert "Fuzzy" in proj_body["answer"]
    assert "Random Forest" in proj_body["answer"]

    # 4. Provisional assessment + educational treatment overview (non-diagnostic / non-prescriptive)
    assess_body = server.api_patient_ai_chat(
        server.PatientAIChatRequest(question="What problem do I have and what medicine or treatment is used?"),
        user=p_user,
    )
    assert "Provisional Prototype Pattern Assessment (Non-Diagnostic)" in assess_body["answer"]
    assert "Educational Treatment & Care Overview (Non-Prescriptive)" in assess_body["answer"]
    assert "RIPE" in assess_body["answer"]
    assert "Check With a Doctor to Confirm" in assess_body["answer"]
    assert xray["id"] in assess_body["answer"]
    assert scr["id"] in assess_body["answer"]

    # 5. Context disabled
    no_ctx = server.api_patient_ai_chat(
        server.PatientAIChatRequest(
            question="Explain my uploaded X-ray report",
            include_patient_context=False,
        ),
        user=p_user,
    )
    assert no_ctx["context_used"]["xray_id"] is None
    assert xray["id"] not in no_ctx["answer"]


def test_patient_ai_emergency_and_isolation(isolated_ai_state):
    p_user, scr, xray = _register_and_seed_patient()

    # Emergency red-flag bypasses LLM and gives urgent care notice
    emerg = server.api_patient_ai_chat(
        server.PatientAIChatRequest(question="I have severe chest pain and difficulty breathing right now"),
        user=p_user,
    )
    assert emerg["mode"] == "emergency"
    assert "emergency" in emerg["answer"].lower()

    # Second patient cannot access first patient's X-ray or screening IDs
    other_reg = server.api_register(
        server.RegisterRequest(
            email="other.patient@tb-lab.org",
            password="Password123",
            full_name="Other Patient",
            account_type="user",
        )
    )
    other_user = server.require_user(f"Bearer {other_reg['token']}")

    body = server.api_patient_ai_chat(
        server.PatientAIChatRequest(
            question="Explain my X-ray report",
            screening_id=scr["id"],
            xray_id=xray["id"],
        ),
        user=other_user,
    )
    assert body["context_used"]["screening_id"] is None
    assert body["context_used"]["xray_id"] is None
    assert xray["id"] not in body["answer"]


def test_patient_ai_gemini_success_and_error_fallback(isolated_ai_state, monkeypatch):
    p_user, scr, xray = _register_and_seed_patient()
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")

    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": f"Your X-ray {xray['id']} shows upper-lobe asymmetry. Your doctor recommended a sputum GeneXpert test."
                                }
                            ]
                        }
                    }
                ]
            }

    def fake_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        captured["json"] = json
        return FakeResponse()

    monkeypatch.setattr(patient_ai.httpx, "post", fake_post)

    data = server.api_patient_ai_chat(
        server.PatientAIChatRequest(
            question="What did my X-ray and doctor review say?",
            history=[
                server.ChatTurn(role="user", content="Hi"),
                server.ChatTurn(role="assistant", content="Hello!"),
            ],
        ),
        user=p_user,
    )
    assert data["mode"] == "gemini"
    assert data["model"] == "gemini-2.5-flash"
    assert xray["id"] in data["answer"]
    assert captured["headers"]["x-goog-api-key"] == "test-fake-gemini-key"
    sys_text = captured["json"]["systemInstruction"]["parts"][0]["text"]
    assert xray["id"] in sys_text
    assert scr["id"] in sys_text
    assert "ai.patient@tb-lab.org" not in sys_text
    assert len(captured["json"]["contents"]) == 3

    # Now simulate Gemini network failure -> automatic local fallback
    def failing_post(*args, **kwargs):
        raise httpx.ConnectError("Network unreachable")

    monkeypatch.setattr(patient_ai.httpx, "post", failing_post)

    fb_data = server.api_patient_ai_chat(
        server.PatientAIChatRequest(question="Explain my symptom screening score"),
        user=p_user,
    )
    assert fb_data["mode"] == "local_fallback"
    assert "ConnectError" in fb_data["fallback_reason"]
    assert scr["id"] in fb_data["answer"]


def test_patient_ai_final_report_local_and_gemini(isolated_ai_state, monkeypatch):
    p_user, scr, xray = _register_and_seed_patient()

    # 1. Local fallback via dedicated endpoint
    local_res = server.api_patient_ai_final_report(
        server.FinalReportRequest(),
        user=p_user,
    )
    assert local_res["mode"] == "local_fallback"
    assert local_res["context_used"]["screening_id"] == scr["id"]
    assert local_res["context_used"]["xray_id"] == xray["id"]
    assert "Final Combined Hybrid TB Prototype Report" in local_res["report"]
    assert scr["id"] in local_res["report"]
    assert xray["id"] in local_res["report"]
    assert "GeneXpert" in local_res["report"]
    assert "Check With a Doctor to Confirm" in local_res["report"]

    # 2. Chat trigger for final report
    chat_res = server.api_patient_ai_chat(
        server.PatientAIChatRequest(question="Can you make a final report for the whole?"),
        user=p_user,
    )
    assert "Final Combined Hybrid TB Prototype Report" in chat_res["answer"]
    assert scr["id"] in chat_res["answer"]
    assert xray["id"] in chat_res["answer"]

    # 3. Gemini mode for final report
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-gemini-key")

    class FakeReportResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": f"# Final Report\nIncludes {scr['id']} and {xray['id']}. Check with a doctor to confirm."}
                            ]
                        }
                    }
                ]
            }

    monkeypatch.setattr(patient_ai.httpx, "post", lambda *a, **kw: FakeReportResponse())
    gem_res = server.api_patient_ai_final_report(
        server.FinalReportRequest(screening_id=scr["id"], xray_id=xray["id"]),
        user=p_user,
    )
    assert gem_res["mode"] == "gemini"
    assert scr["id"] in gem_res["report"]
    assert xray["id"] in gem_res["report"]
