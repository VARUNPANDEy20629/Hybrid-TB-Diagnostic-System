import json
import os
import secrets
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlencode

import httpx
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from config import PROJECT_ROOT, XRAY_UPLOAD_DIR
from src.ai.gemini_guide import (
    GEMINI_MODEL,
    ask_gemini_patient_guide,
    generate_xray_scan_report,
    is_gemini_configured,
)
from src.ai.pdf_report import build_screening_pdf_report, build_xray_pdf_report
from src.auth_service import (
    authenticate_token,
    change_user_password,
    create_password_reset_token,
    google_login_user,
    list_demo_accounts,
    login_user,
    logout_token,
    register_user,
    reset_password_with_token,
    update_user_profile,
)
from src.web_service import (
    XRAY_STATUS_LABELS,
    clear_screening_history,
    delete_screening_record,
    delete_xray_submission,
    get_audit_log,
    get_sample_patients,
    get_screening_history,
    get_system_status,
    get_template_csv,
    get_xray_submission,
    list_xray_submissions,
    log_audit,
    review_xray_submission,
    run_screening,
    save_xray_ai_report,
    submit_xray_screening,
    trigger_model_training,
    validate_and_save_dataset,
)

WEB_DIR = PROJECT_ROOT / "web"

app = FastAPI(
    title="Hybrid TB Diagnostic Research Interface",
    description="Fuzzy Symptom Representation + Random Forest + Explainable AI Research Prototype",
    version="2.0.0",
)


@app.middleware("http")
async def disable_ui_caching(request: Request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/") or not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


class LoginRequest(BaseModel):
    email: str
    password: str
    account_type: Optional[str] = None


class RegisterRequest(BaseModel):
    email: str
    password: str = Field(min_length=6)
    full_name: str = Field(min_length=2)
    role: str = ""
    department: str = ""
    account_type: str = "user"


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = None
    department: Optional[str] = None
    theme: Optional[str] = None


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=6)


class GoogleAuthRequest(BaseModel):
    email: str
    full_name: str = ""
    account_type: str = "user"


class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=6)


class ScreeningRequest(BaseModel):
    cough_duration_weeks: float = Field(ge=0, le=260)
    cough_severity: float = Field(ge=0, le=3)
    fever: float = Field(ge=0, le=3)
    night_sweats: float = Field(ge=0, le=3)
    weight_loss: float = Field(ge=0, le=3)
    blood_in_sputum: float = Field(ge=0, le=3)
    fatigue: float = Field(ge=0, le=3)
    case_label: str = ""
    notes: str = ""


class XRayReviewRequest(BaseModel):
    status: str
    clinical_notes: str = ""
    recommendation: str = ""


class GuideAskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    submission_id: Optional[str] = None
    previous_interaction_id: Optional[str] = None
    include_images: bool = True


class GuideReportRequest(BaseModel):
    submission_id: Optional[str] = None


def _extract_token(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return authorization.strip()


def require_user(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    token = _extract_token(authorization)
    user = authenticate_token(token)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required or session expired.")
    return user


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {"status": "ok", "system": get_system_status()}


@app.get("/api/auth/demo-accounts")
def demo_accounts() -> Dict[str, Any]:
    return {"accounts": list_demo_accounts()}


def _google_oauth_settings(request: Request) -> Dict[str, str]:
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
    redirect_uri = os.environ.get("GOOGLE_REDIRECT_URI", "").strip() or str(
        request.url_for("api_google_callback")
    )
    return {
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
    }


@app.get("/api/auth/google/config")
def api_google_config(request: Request) -> Dict[str, Any]:
    cfg = _google_oauth_settings(request)
    return {"oauth_configured": bool(cfg["client_id"] and cfg["client_secret"])}


@app.get("/api/auth/google/start")
def api_google_start(
    request: Request,
    account_type: str = Query(default="user"),
) -> RedirectResponse:
    cfg = _google_oauth_settings(request)
    if not (cfg["client_id"] and cfg["client_secret"]):
        raise HTTPException(
            status_code=501,
            detail="Google OAuth client credentials are not set on the server.",
        )
    portal = "doctor" if account_type == "doctor" else "user"
    state_token = f"{portal}:{secrets.token_urlsafe(16)}"
    params = urlencode(
        {
            "client_id": cfg["client_id"],
            "redirect_uri": cfg["redirect_uri"],
            "response_type": "code",
            "scope": "openid email profile",
            "access_type": "online",
            "prompt": "select_account",
            "state": state_token,
        }
    )
    return RedirectResponse(f"https://accounts.google.com/o/oauth2/v2/auth?{params}")


@app.get("/api/auth/google/callback", name="api_google_callback")
def api_google_callback(
    request: Request,
    code: Optional[str] = Query(default=None),
    state: str = Query(default="user:"),
    error: Optional[str] = Query(default=None),
) -> RedirectResponse:
    if error or not code:
        return RedirectResponse(f"/?auth_error={error or 'Google sign-in was cancelled.'}")
    cfg = _google_oauth_settings(request)
    if not (cfg["client_id"] and cfg["client_secret"]):
        return RedirectResponse("/?auth_error=Google+OAuth+not+configured.")
    portal = "doctor" if state.startswith("doctor:") else "user"
    try:
        token_resp = httpx.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": cfg["client_id"],
                "client_secret": cfg["client_secret"],
                "redirect_uri": cfg["redirect_uri"],
                "grant_type": "authorization_code",
            },
            timeout=15.0,
        )
        token_resp.raise_for_status()
        access_token = token_resp.json().get("access_token")
        info_resp = httpx.get(
            "https://openidconnect.googleapis.com/v1/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=15.0,
        )
        info_resp.raise_for_status()
        info = info_resp.json()
        res = google_login_user(
            email=info["email"],
            full_name=info.get("name", ""),
            account_type=portal,
        )
        log_audit(res["user"]["email"], f"Google OAuth Sign In ({portal.title()})", "Authenticated via Google", category="auth")
        return RedirectResponse(f"/?google_token={res['token']}")
    except Exception as exc:
        return RedirectResponse(f"/?auth_error={str(exc)}")


@app.post("/api/auth/google")
def api_google_login(payload: GoogleAuthRequest) -> Dict[str, Any]:
    try:
        res = google_login_user(
            email=payload.email,
            full_name=payload.full_name,
            account_type=payload.account_type,
        )
        log_audit(
            res["user"]["email"],
            f"Google Sign In ({res['user']['account_type'].title()})",
            "Authenticated via Google portal access",
            category="auth",
        )
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/auth/forgot-password")
def api_forgot_password(request: Request, payload: ForgotPasswordRequest) -> Dict[str, Any]:
    try:
        info = create_password_reset_token(payload.email)
        base_url = str(request.base_url).rstrip("/")
        reset_url = f"{base_url}/?reset_token={info['token']}"
        log_audit(info["email"], "Password Reset Requested", "Generated 15-minute reset link", category="auth")
        return {
            "message": f"Password reset link generated for {info['email']} (valid for {info['expires_in_minutes']} minutes).",
            "reset_token": info["token"],
            "reset_url": reset_url,
            "expires_in_minutes": info["expires_in_minutes"],
            "account_type": info["account_type"],
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/auth/reset-password")
def api_reset_password(payload: ResetPasswordRequest) -> Dict[str, Any]:
    try:
        res = reset_password_with_token(payload.token, payload.new_password)
        log_audit(res["email"], "Password Reset Completed", "Password updated via reset link", category="auth")
        return {"reset": True, "email": res["email"], "account_type": res["account_type"]}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/auth/login")
def api_login(payload: LoginRequest) -> Dict[str, Any]:
    try:
        res = login_user(
            payload.email,
            payload.password,
            expected_account_type=payload.account_type,
        )
        log_audit(
            res["user"]["email"],
            f"Sign In ({res['user']['account_type'].title()})",
            "User authenticated successfully",
            category="auth",
        )
        return res
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc))


@app.post("/api/auth/register")
def api_register(payload: RegisterRequest) -> Dict[str, Any]:
    try:
        res = register_user(
            email=payload.email,
            password=payload.password,
            full_name=payload.full_name,
            role=payload.role,
            department=payload.department,
            account_type=payload.account_type,
        )
        log_audit(
            res["user"]["email"],
            f"Account Created ({res['user']['account_type'].title()})",
            f"Registered new {res['user']['account_type']} profile",
            category="auth",
        )
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/auth/logout")
def api_logout(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    token = _extract_token(authorization)
    user = authenticate_token(token)
    revoked = logout_token(token)
    if user:
        log_audit(user["email"], "Sign Out", "Session terminated cleanly", category="auth")
    return {"logged_out": True, "session_revoked": revoked}


@app.get("/api/auth/me")
def api_me(user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    return {"user": user}


@app.patch("/api/auth/profile")
def api_update_profile(
    payload: ProfileUpdateRequest,
    user: Dict[str, Any] = Depends(require_user),
) -> Dict[str, Any]:
    try:
        updated = update_user_profile(
            user["email"],
            full_name=payload.full_name,
            role=payload.role,
            department=payload.department,
            theme=payload.theme,
        )
        log_audit(user["email"], "Update Profile", f"Updated preferences (theme={updated['theme']})", category="profile")
        return {"user": updated}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/auth/password")
def api_change_password(
    payload: PasswordChangeRequest,
    user: Dict[str, Any] = Depends(require_user),
) -> Dict[str, Any]:
    try:
        change_user_password(user["email"], payload.current_password, payload.new_password)
        log_audit(user["email"], "Change Password", "Password updated", category="auth")
        return {"updated": True}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/system/status")
def api_system_status(user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    status = get_system_status()
    history = get_screening_history(user["email"], limit=500)
    tb_count = sum(1 for item in history if item.get("prediction") == 1)
    account_type = user.get("account_type", "user")
    xrays = list_xray_submissions(user["email"], account_type, limit=500)
    status["user_stats"] = {
        "total_screenings": len(history),
        "tb_labelled_count": tb_count,
        "non_tb_count": len(history) - tb_count,
        "latest_screening": history[0] if history else None,
    }
    status["xray_stats"] = {
        "total_submissions": len(xrays),
        "pending_review": sum(1 for x in xrays if x.get("status") == "pending_review"),
        "under_review": sum(1 for x in xrays if x.get("status") == "under_review"),
        "follow_up": sum(1 for x in xrays if x.get("status") == "follow_up"),
        "cleared": sum(1 for x in xrays if x.get("status") == "cleared"),
        "latest_submission": xrays[0] if xrays else None,
    }
    return status


@app.get("/api/samples")
def api_samples(user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    return {"presets": get_sample_patients()}


@app.post("/api/screen")
def api_screen(
    payload: ScreeningRequest,
    user: Dict[str, Any] = Depends(require_user),
) -> Dict[str, Any]:
    try:
        values = payload.model_dump(exclude={"case_label", "notes"})
        record = run_screening(
            values,
            user_email=user["email"],
            case_label=payload.case_label,
            notes=payload.notes,
            save_history=True,
        )
        return {"result": record}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/xray/upload")
async def api_xray_upload(
    file: UploadFile = File(...),
    case_label: str = Form(""),
    notes: str = Form(""),
    include_symptoms: bool = Form(False),
    symptoms_json: str = Form(""),
    user: Dict[str, Any] = Depends(require_user),
) -> Dict[str, Any]:
    raw = await file.read()
    symptoms = None
    if include_symptoms and symptoms_json.strip():
        try:
            symptoms = json.loads(symptoms_json)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid symptom payload: {exc}")
    try:
        record = submit_xray_screening(
            image_bytes=raw,
            filename=file.filename or "xray.png",
            user_email=user["email"],
            user_name=user.get("full_name", user["email"]),
            case_label=case_label,
            notes=notes,
            symptoms=symptoms,
        )
        return {"submission": record}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/xray/submissions")
def api_xray_list(
    status: Optional[str] = Query(default=None),
    user: Dict[str, Any] = Depends(require_user),
) -> Dict[str, Any]:
    items = list_xray_submissions(
        viewer_email=user["email"],
        account_type=user.get("account_type", "user"),
        status_filter=status,
        limit=250,
    )
    return {"items": items, "status_labels": XRAY_STATUS_LABELS}


@app.get("/api/xray/submissions/{submission_id}")
def api_xray_detail(
    submission_id: str,
    user: Dict[str, Any] = Depends(require_user),
) -> Dict[str, Any]:
    item = get_xray_submission(submission_id, user["email"], user.get("account_type", "user"))
    if not item:
        raise HTTPException(status_code=404, detail="X-ray submission not found.")
    return {"submission": item}


@app.post("/api/xray/submissions/{submission_id}/review")
def api_xray_review(
    submission_id: str,
    payload: XRayReviewRequest,
    user: Dict[str, Any] = Depends(require_user),
) -> Dict[str, Any]:
    if user.get("account_type") != "doctor":
        raise HTTPException(status_code=403, detail="Only Doctor accounts can submit clinical X-ray reviews.")
    try:
        updated = review_xray_submission(
            submission_id=submission_id,
            doctor_email=user["email"],
            doctor_name=user.get("full_name", user["email"]),
            status=payload.status,
            clinical_notes=payload.clinical_notes,
            recommendation=payload.recommendation,
        )
        return {"submission": updated}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/xray/submissions/{submission_id}")
def api_xray_delete(
    submission_id: str,
    user: Dict[str, Any] = Depends(require_user),
) -> Dict[str, Any]:
    deleted = delete_xray_submission(submission_id, user["email"], user.get("account_type", "user"))
    if not deleted:
        raise HTTPException(status_code=404, detail="X-ray submission not found.")
    return {"deleted": True}


@app.get("/api/xray/image/{submission_id}/{variant}")
def api_xray_image(
    submission_id: str,
    variant: str,
    token: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
) -> FileResponse:
    auth_token = _extract_token(authorization) or token
    user = authenticate_token(auth_token)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required.")
    if variant not in {"original", "processed"}:
        raise HTTPException(status_code=400, detail="Variant must be 'original' or 'processed'.")
    item = get_xray_submission(submission_id, user["email"], user.get("account_type", "user"))
    if not item:
        raise HTTPException(status_code=404, detail="X-ray submission not found.")
    key = "original_image_name" if variant == "original" else "processed_image_name"
    img_path = XRAY_UPLOAD_DIR / item[key]
    if not img_path.exists():
        raise HTTPException(status_code=404, detail="X-ray image file not found on disk.")
    return FileResponse(img_path, media_type="image/png")


@app.get("/api/history")
def api_history(user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    return {"items": get_screening_history(user["email"], limit=200)}


@app.get("/api/history/{record_id}/report.pdf")
def api_history_pdf_report(
    record_id: str,
    token: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
) -> Response:
    auth_token = _extract_token(authorization) or token
    user = authenticate_token(auth_token)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required.")
    items = get_screening_history(user["email"], limit=500)
    target = next((item for item in items if item.get("id") == record_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Screening record not found.")
    pdf_bytes = build_screening_pdf_report(target)
    safe_id = "".join(ch for ch in record_id if ch.isalnum() or ch in ("-", "_")) or "SCREEN"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="PulmoFuzzy_{safe_id}_Report.pdf"'},
    )


@app.delete("/api/history/{record_id}")
def api_delete_history(record_id: str, user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    deleted = delete_screening_record(record_id, user["email"])
    if not deleted:
        raise HTTPException(status_code=404, detail="Record not found.")
    return {"deleted": True}


@app.delete("/api/history")
def api_clear_history(user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    removed = clear_screening_history(user["email"])
    return {"removed": removed}


@app.get("/api/audit")
def api_audit(user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    return {"entries": get_audit_log(user["email"], limit=60)}


@app.get("/api/guide/status")
def api_guide_status(user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    scans = list_xray_submissions(user["email"], user.get("account_type", "user"), limit=50)
    return {
        "configured": is_gemini_configured(),
        "model": GEMINI_MODEL,
        "scan_count": len(scans),
    }


@app.post("/api/guide/ask")
def api_guide_ask(
    payload: GuideAskRequest,
    user: Dict[str, Any] = Depends(require_user),
) -> Dict[str, Any]:
    account_type = user.get("account_type", "user")
    submission = None
    if payload.submission_id:
        submission = get_xray_submission(payload.submission_id, user["email"], account_type)
        if not submission:
            raise HTTPException(status_code=404, detail="Selected X-ray scan not found.")
    else:
        scans = list_xray_submissions(user["email"], account_type, limit=1)
        submission = scans[0] if scans else None

    try:
        return ask_gemini_patient_guide(
            question=payload.question,
            submission=submission,
            previous_interaction_id=payload.previous_interaction_id,
            include_images=payload.include_images,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Gemini AI error: {exc}")


@app.post("/api/guide/xray-report")
def api_guide_xray_report(
    payload: GuideReportRequest,
    user: Dict[str, Any] = Depends(require_user),
) -> Dict[str, Any]:
    account_type = user.get("account_type", "user")
    if payload.submission_id:
        submission = get_xray_submission(payload.submission_id, user["email"], account_type)
        if not submission:
            raise HTTPException(status_code=404, detail="Selected X-ray scan not found.")
    else:
        scans = list_xray_submissions(user["email"], account_type, limit=1)
        submission = scans[0] if scans else None

    if not submission:
        raise HTTPException(status_code=400, detail="Please upload a chest X-ray image first to generate a scan report.")

    try:
        report_data = generate_xray_scan_report(submission)
        save_xray_ai_report(submission["id"], report_data)
        log_audit(
            user["email"],
            "Generate Gemini X-Ray Report",
            f"Generated AI report for {submission['id']} ({submission['case_label']})",
            category="ai_guide",
        )
        return report_data
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not generate Gemini X-ray report: {exc}")


@app.get("/api/xray/submissions/{submission_id}/report.pdf")
def api_xray_pdf_report(
    submission_id: str,
    generate_ai: bool = Query(default=True),
    token: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
) -> Response:
    auth_token = _extract_token(authorization) or token
    user = authenticate_token(auth_token)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required.")
    item = get_xray_submission(submission_id, user["email"], user.get("account_type", "user"))
    if not item:
        raise HTTPException(status_code=404, detail="X-ray submission not found.")

    ai_report = item.get("ai_report")
    if (not ai_report or not ai_report.get("report")) and generate_ai and is_gemini_configured():
        try:
            ai_report = generate_xray_scan_report(item)
            save_xray_ai_report(submission_id, ai_report)
        except Exception:
            ai_report = item.get("ai_report")

    pdf_bytes = build_xray_pdf_report(item, ai_report=ai_report)
    log_audit(
        user["email"],
        "Download X-Ray PDF Report",
        f"Exported PDF report for {submission_id}",
        category="ai_guide",
    )
    safe_id = "".join(ch for ch in submission_id if ch.isalnum() or ch in ("-", "_")) or "XRAY"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="PulmoFuzzy_{safe_id}_Report.pdf"'},
    )


@app.get("/api/dataset/template", response_class=PlainTextResponse)
def api_dataset_template() -> str:
    return get_template_csv()


@app.post("/api/dataset/upload")
async def api_dataset_upload(
    file: UploadFile = File(...),
    user: Dict[str, Any] = Depends(require_user),
) -> Dict[str, Any]:
    raw = await file.read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    try:
        return validate_and_save_dataset(text, user_email=user["email"])
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/model/train")
def api_train_model(user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    try:
        metadata = trigger_model_training(user["email"])
        return {"metadata": metadata}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


@app.get("/{full_path:path}")
def serve_spa(full_path: str) -> FileResponse:
    index_file = WEB_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Web UI not found.")
    return FileResponse(index_file)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("server:app", host="127.0.0.1", port=8000, reload=False)
