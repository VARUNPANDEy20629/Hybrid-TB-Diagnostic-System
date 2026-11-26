from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from config import PROJECT_ROOT
from src.auth_service import (
    authenticate_token,
    change_user_password,
    list_demo_accounts,
    login_user,
    logout_token,
    register_user,
    update_user_profile,
)
from src.web_service import (
    SAMPLE_PATH,
    clear_screening_history,
    delete_screening_record,
    get_audit_log,
    get_sample_patients,
    get_screening_history,
    get_system_status,
    get_template_csv,
    log_audit,
    run_batch_csv,
    run_screening,
    trigger_model_training,
    validate_and_save_dataset,
)

WEB_DIR = PROJECT_ROOT / "web"

app = FastAPI(
    title="Hybrid TB Diagnostic Research Interface",
    description="Fuzzy Symptom Representation + Random Forest + Explainable AI Research Prototype",
    version="2.0.0",
)


class LoginRequest(BaseModel):
    email: str
    password: str


class RegisterRequest(BaseModel):
    email: str
    password: str = Field(min_length=6)
    full_name: str = Field(min_length=2)
    role: str = "Researcher"
    department: str = "Clinical AI Research"


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = None
    department: Optional[str] = None
    theme: Optional[str] = None


class PasswordChangeRequest(BaseModel):
    current_password: str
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


class BatchTextRequest(BaseModel):
    csv_text: str
    source_name: str = "pasted_batch.csv"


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


@app.post("/api/auth/login")
def api_login(payload: LoginRequest) -> Dict[str, Any]:
    try:
        res = login_user(payload.email, payload.password)
        log_audit(res["user"]["email"], "Sign In", "User authenticated successfully", category="auth")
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
        )
        log_audit(res["user"]["email"], "Account Created", "Registered new researcher profile", category="auth")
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
    status["user_stats"] = {
        "total_screenings": len(history),
        "tb_labelled_count": tb_count,
        "non_tb_count": len(history) - tb_count,
        "latest_screening": history[0] if history else None,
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


@app.post("/api/batch/upload")
async def api_batch_upload(
    file: UploadFile = File(...),
    user: Dict[str, Any] = Depends(require_user),
) -> Dict[str, Any]:
    raw = await file.read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    try:
        return run_batch_csv(text, user_email=user["email"], source_name=file.filename or "uploaded.csv")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/batch/sample")
def api_batch_sample(user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    if not SAMPLE_PATH.exists():
        raise HTTPException(status_code=404, detail="Sample CSV file not found.")
    text = SAMPLE_PATH.read_text(encoding="utf-8")
    return run_batch_csv(text, user_email=user["email"], source_name="sample_patients.csv")


@app.post("/api/batch/text")
def api_batch_text(
    payload: BatchTextRequest,
    user: Dict[str, Any] = Depends(require_user),
) -> Dict[str, Any]:
    try:
        return run_batch_csv(payload.csv_text, user_email=user["email"], source_name=payload.source_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/history")
def api_history(user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    return {"items": get_screening_history(user["email"], limit=200)}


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
