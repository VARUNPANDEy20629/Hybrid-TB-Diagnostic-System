import io
import json
import secrets
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from config import (
    FUZZY_FEATURES,
    METADATA_PATH,
    MODEL_PATH,
    NUMERIC_FEATURES,
    PROJECT_ROOT,
    RAW_DATA_PATH,
    REPORT_DIR,
    TEMPLATE_DATA_PATH,
)
from src.fuzzy.fuzzy_engine import _high, _low, _medium, add_fuzzy_features
from src.utils.helpers import severity_label
from src.utils.validation import validate_patient_input

STATE_DIR = PROJECT_ROOT / "data" / "processed"
HISTORY_FILE = STATE_DIR / "screening_history.json"
AUDIT_FILE = STATE_DIR / "audit_log.json"
SAMPLE_PATH = PROJECT_ROOT / "data" / "sample" / "sample_patients.csv"

FEATURE_LABELS = {
    "cough_duration_weeks": "Cough Duration (Weeks)",
    "cough_severity": "Cough Severity",
    "fever": "Fever Severity",
    "night_sweats": "Night Sweats",
    "weight_loss": "Unintentional Weight Loss",
    "blood_in_sputum": "Blood in Sputum (Hemoptysis)",
    "fatigue": "Fatigue Severity",
}

DEMO_FEATURE_WEIGHTS = {
    "blood_in_sputum": 0.25,
    "cough_duration_weeks": 0.22,
    "cough_severity": 0.16,
    "night_sweats": 0.13,
    "weight_loss": 0.11,
    "fever": 0.08,
    "fatigue": 0.05,
}


def _load_json(path: Path, default: Any) -> Any:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return default


def _save_json(path: Path, payload: Any) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(path)


def log_audit(user_email: str, action: str, detail: str, category: str = "system") -> None:
    entries = _load_json(AUDIT_FILE, [])
    if not isinstance(entries, list):
        entries = []
    entries.insert(
        0,
        {
            "id": secrets.token_hex(6),
            "timestamp": int(time.time()),
            "user_email": user_email,
            "action": action,
            "detail": detail,
            "category": category,
        },
    )
    _save_json(AUDIT_FILE, entries[:250])


def get_audit_log(user_email: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
    entries = _load_json(AUDIT_FILE, [])
    if not isinstance(entries, list):
        return []
    if user_email:
        entries = [e for e in entries if e.get("user_email") == user_email]
    return entries[:limit]


def _check_ml_packages() -> Dict[str, bool]:
    available = {}
    for pkg in ("sklearn", "joblib", "shap", "matplotlib", "streamlit"):
        try:
            __import__(pkg)
            available[pkg] = True
        except ImportError:
            available[pkg] = False
    return available


def get_system_status() -> Dict[str, Any]:
    pkgs = _check_ml_packages()
    model_exists = MODEL_PATH.exists() and METADATA_PATH.exists()
    dataset_exists = RAW_DATA_PATH.exists()
    metadata = None
    if METADATA_PATH.exists():
        try:
            metadata = json.loads(METADATA_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            metadata = None

    dataset_rows = 0
    if dataset_exists:
        try:
            dataset_rows = len(pd.read_csv(RAW_DATA_PATH))
        except Exception:
            dataset_rows = 0

    can_run_rf = bool(model_exists and pkgs.get("sklearn") and pkgs.get("joblib"))
    return {
        "engine_mode": "random_forest" if can_run_rf else "fuzzy_research_demo",
        "engine_label": (
            "Random Forest + Fuzzy Features"
            if can_run_rf
            else "Fuzzy Membership Demo Engine (No RF Artifact Trained)"
        ),
        "model_exists": model_exists,
        "can_run_rf": can_run_rf,
        "dataset_exists": dataset_exists,
        "dataset_rows": dataset_rows,
        "packages": pkgs,
        "metadata": metadata,
        "feature_schema": [
            {
                "name": col,
                "label": FEATURE_LABELS.get(col, col),
                "type": "float (>= 0)" if col == "cough_duration_weeks" else "int/float (0-3)",
                "range": "0 to 260 weeks" if col == "cough_duration_weeks" else "0 (None) to 3 (Severe)",
                "fuzzy": col in FUZZY_FEATURES,
            }
            for col in NUMERIC_FEATURES
        ],
    }


def compute_fuzzy_profile(row: Dict[str, Any]) -> Dict[str, Dict[str, float]]:
    profile = {}
    for feat in FUZZY_FEATURES:
        val = float(row[feat])
        low_v = round(_low(val), 4)
        med_v = round(_medium(val), 4)
        high_v = round(_high(val), 4)
        dominant = max(
            [("Low", low_v), ("Medium", med_v), ("High", high_v)],
            key=lambda item: item[1],
        )[0]
        profile[feat] = {
            "label": FEATURE_LABELS.get(feat, feat),
            "raw": val,
            "severity_text": severity_label(round(val)),
            "low": low_v,
            "medium": med_v,
            "high": high_v,
            "dominant": dominant,
        }
    return profile


def _demo_score_and_contributions(row: Dict[str, Any], fuzzy_df: pd.DataFrame) -> Dict[str, Any]:
    """Compute transparent fuzzy-weighted research demo score and per-feature attributions."""
    baseline = 0.28
    dur = float(row["cough_duration_weeks"])
    dur_norm = min(1.0, dur / 8.0)  # >=8 weeks saturates duration fuzzy intensity
    # Cough >=2-3 weeks elevates pulmonary screening flag in research literature
    dur_signal = dur_norm - 0.25

    contributions = []
    weighted_sum = DEMO_FEATURE_WEIGHTS["cough_duration_weeks"] * dur_norm
    contributions.append(
        {
            "feature": "cough_duration_weeks",
            "label": FEATURE_LABELS["cough_duration_weeks"],
            "raw_value": dur,
            "impact": round(DEMO_FEATURE_WEIGHTS["cough_duration_weeks"] * dur_signal, 4),
            "detail": f"{dur:.1f} wks ({'prolonged >=2 wks' if dur >= 2 else 'short duration'})",
        }
    )

    for feat in FUZZY_FEATURES:
        val = float(row[feat])
        low_m = float(fuzzy_df.loc[0, f"{feat}_low"])
        med_m = float(fuzzy_df.loc[0, f"{feat}_medium"])
        high_m = float(fuzzy_df.loc[0, f"{feat}_high"])
        intensity = 0.05 * low_m + 0.50 * med_m + 1.0 * high_m
        weight = DEMO_FEATURE_WEIGHTS[feat]
        weighted_sum += weight * intensity
        centered = intensity - 0.30
        contributions.append(
            {
                "feature": feat,
                "label": FEATURE_LABELS.get(feat, feat),
                "raw_value": val,
                "impact": round(weight * centered, 4),
                "detail": f"L:{low_m:.2f} M:{med_m:.2f} H:{high_m:.2f}",
            }
        )

    score = max(0.02, min(0.98, round(weighted_sum, 4)))
    prediction = 1 if score >= 0.50 else 0
    contributions.sort(key=lambda c: abs(c["impact"]), reverse=True)
    return {
        "score": score,
        "prediction": prediction,
        "baseline": baseline,
        "contributions": contributions,
        "explanation_method": "Fuzzy Membership Attribution (Research Demo)",
    }


def _rf_score_and_contributions(row: Dict[str, Any]) -> Dict[str, Any]:
    from src.models.predict import load_model, predict_one

    model, metadata = load_model()
    res = predict_one(model, row, metadata)
    features = res["features"]
    score = res.get("probability")
    if score is None:
        score = float(res["prediction"])
    prediction = int(res["prediction"])

    contributions = []
    baseline = 0.5
    method = "Random Forest Feature Importance"
    try:
        import shap

        explainer = shap.TreeExplainer(model)
        exp = explainer(features)
        vals = exp.values
        base = exp.base_values
        if getattr(vals, "ndim", 0) == 3:
            cls_idx = 1 if vals.shape[-1] > 1 else 0
            shap_vals = vals[0, :, cls_idx]
            baseline = float(base[0, cls_idx])
        elif getattr(vals, "ndim", 0) == 2:
            shap_vals = vals[0]
            baseline = float(base[0]) if hasattr(base, "__len__") else float(base)
        else:
            shap_vals = vals
        for col, sv in zip(features.columns, shap_vals):
            contributions.append(
                {
                    "feature": col,
                    "label": FEATURE_LABELS.get(col, col.replace("_", " ").title()),
                    "raw_value": float(features.loc[0, col]),
                    "impact": round(float(sv), 4),
                    "detail": f"Feature value: {float(features.loc[0, col]):.2f}",
                }
            )
        contributions.sort(key=lambda c: abs(c["impact"]), reverse=True)
        contributions = contributions[:12]
        method = "SHAP TreeExplainer"
    except Exception:
        if hasattr(model, "feature_importances_"):
            for col, imp in zip(features.columns, model.feature_importances_):
                val = float(features.loc[0, col])
                contributions.append(
                    {
                        "feature": col,
                        "label": FEATURE_LABELS.get(col, col.replace("_", " ").title()),
                        "raw_value": val,
                        "impact": round(float(imp) * (1 if val > 0 else -0.25), 4),
                        "detail": f"Gini importance {imp:.3f}",
                    }
                )
            contributions.sort(key=lambda c: abs(c["impact"]), reverse=True)
            contributions = contributions[:12]

    return {
        "score": round(float(score), 4),
        "prediction": prediction,
        "baseline": round(baseline, 4),
        "contributions": contributions,
        "explanation_method": method,
    }


def run_screening(
    values: Dict[str, Any],
    user_email: str,
    case_label: str = "",
    notes: str = "",
    save_history: bool = True,
) -> Dict[str, Any]:
    errors = validate_patient_input(values)
    if errors:
        raise ValueError("; ".join(errors))

    clean_row = {
        name: round(float(values[name]), 2) if name == "cough_duration_weeks" else float(values[name])
        for name in NUMERIC_FEATURES
    }
    row_df = pd.DataFrame([clean_row], columns=NUMERIC_FEATURES)
    fuzzy_df = add_fuzzy_features(row_df)
    fuzzy_profile = compute_fuzzy_profile(clean_row)

    status = get_system_status()
    if status["can_run_rf"]:
        inference = _rf_score_and_contributions(clean_row)
        engine_mode = "random_forest"
    else:
        inference = _demo_score_and_contributions(clean_row, fuzzy_df)
        engine_mode = "fuzzy_research_demo"

    score = inference["score"]
    if score >= 0.65:
        band = "Elevated Pattern Score"
    elif score >= 0.40:
        band = "Moderate / Borderline Pattern"
    else:
        band = "Low Pattern Score"

    record = {
        "id": f"SCR-{secrets.token_hex(4).upper()}",
        "timestamp": int(time.time()),
        "user_email": user_email,
        "case_label": case_label.strip() or "Research Screening Case",
        "notes": notes.strip(),
        "inputs": clean_row,
        "fuzzy_profile": fuzzy_profile,
        "fuzzy_vector": {col: round(float(fuzzy_df.loc[0, col]), 4) for col in fuzzy_df.columns},
        "prediction": inference["prediction"],
        "class_label": "TB-labelled class" if inference["prediction"] == 1 else "Non-TB-labelled class",
        "score": score,
        "score_percent": round(score * 100, 1),
        "band": band,
        "baseline": inference["baseline"],
        "contributions": inference["contributions"],
        "explanation_method": inference["explanation_method"],
        "engine_mode": engine_mode,
        "disclaimer": (
            "Research prototype output only — NOT a medical diagnosis. "
            "Consult a qualified healthcare professional for clinical TB evaluation."
        ),
    }

    if save_history:
        history = _load_json(HISTORY_FILE, [])
        if not isinstance(history, list):
            history = []
        history.insert(0, record)
        _save_json(HISTORY_FILE, history[:500])
        log_audit(
            user_email,
            "Run TB Screening",
            f"{record['id']} ({record['case_label']}) -> {record['class_label']} ({record['score_percent']}%)",
            category="screening",
        )

    return record


def get_screening_history(user_email: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
    history = _load_json(HISTORY_FILE, [])
    if not isinstance(history, list):
        return []
    if user_email:
        history = [item for item in history if item.get("user_email") == user_email]
    return history[:limit]


def delete_screening_record(record_id: str, user_email: str) -> bool:
    history = _load_json(HISTORY_FILE, [])
    if not isinstance(history, list):
        return False
    updated = [
        item
        for item in history
        if not (item.get("id") == record_id and item.get("user_email") == user_email)
    ]
    if len(updated) == len(history):
        return False
    _save_json(HISTORY_FILE, updated)
    log_audit(user_email, "Delete Screening Record", f"Removed {record_id}", category="history")
    return True


def clear_screening_history(user_email: str) -> int:
    history = _load_json(HISTORY_FILE, [])
    if not isinstance(history, list):
        return 0
    kept = [item for item in history if item.get("user_email") != user_email]
    removed = len(history) - len(kept)
    _save_json(HISTORY_FILE, kept)
    log_audit(user_email, "Clear History", f"Cleared {removed} screening records", category="history")
    return removed


def run_batch_csv(csv_text: str, user_email: str, source_name: str = "uploaded.csv") -> Dict[str, Any]:
    try:
        df = pd.read_csv(io.StringIO(csv_text))
    except Exception as exc:
        raise ValueError(f"Could not parse CSV: {exc}")

    missing = [col for col in NUMERIC_FEATURES if col not in df.columns]
    if missing:
        raise ValueError(f"CSV is missing required feature columns: {missing}")

    if len(df) == 0:
        raise ValueError("CSV contains zero rows.")
    if len(df) > 250:
        df = df.head(250)

    results = []
    errors = []
    for idx, row in df.iterrows():
        payload = {col: row[col] for col in NUMERIC_FEATURES}
        try:
            rec = run_screening(
                payload,
                user_email=user_email,
                case_label=f"{source_name} · Row {idx + 1}",
                save_history=False,
            )
            results.append(
                {
                    "row": int(idx + 1),
                    "inputs": rec["inputs"],
                    "prediction": rec["prediction"],
                    "class_label": rec["class_label"],
                    "score": rec["score"],
                    "score_percent": rec["score_percent"],
                    "band": rec["band"],
                    "top_driver": rec["contributions"][0]["label"] if rec["contributions"] else "-",
                    "engine_mode": rec["engine_mode"],
                }
            )
        except Exception as exc:
            errors.append({"row": int(idx + 1), "error": str(exc)})

    flagged = sum(1 for r in results if r["prediction"] == 1)
    avg_score = round(sum(r["score_percent"] for r in results) / len(results), 1) if results else 0.0
    log_audit(
        user_email,
        "Batch CSV Screening",
        f"Processed {len(results)} rows from {source_name} ({flagged} TB-labelled)",
        category="batch",
    )
    return {
        "source": source_name,
        "total_rows": len(df),
        "processed_count": len(results),
        "error_count": len(errors),
        "tb_labelled_count": flagged,
        "non_tb_count": len(results) - flagged,
        "average_score_percent": avg_score,
        "results": results,
        "errors": errors,
    }


def get_sample_patients() -> List[Dict[str, Any]]:
    presets = [
        {
            "id": "preset_low",
            "title": "Low-Intensity Acute Cough",
            "subtitle": "Short duration (1 wk), mild cough & fatigue",
            "values": {
                "cough_duration_weeks": 1.0,
                "cough_severity": 1,
                "fever": 0,
                "night_sweats": 0,
                "weight_loss": 0,
                "blood_in_sputum": 0,
                "fatigue": 1,
            },
        },
        {
            "id": "preset_mod",
            "title": "Borderline Persistent Cough",
            "subtitle": "3-week moderate cough, low fever & night sweats",
            "values": {
                "cough_duration_weeks": 3.0,
                "cough_severity": 2,
                "fever": 1,
                "night_sweats": 1,
                "weight_loss": 1,
                "blood_in_sputum": 0,
                "fatigue": 2,
            },
        },
        {
            "id": "preset_high",
            "title": "High-Severity Multi-Symptom",
            "subtitle": "6-week severe cough, fever, night sweats & hemoptysis",
            "values": {
                "cough_duration_weeks": 6.0,
                "cough_severity": 3,
                "fever": 2,
                "night_sweats": 3,
                "weight_loss": 2,
                "blood_in_sputum": 2,
                "fatigue": 3,
            },
        },
    ]

    if SAMPLE_PATH.exists():
        try:
            df = pd.read_csv(SAMPLE_PATH)
            for idx, row in df.iterrows():
                presets.append(
                    {
                        "id": f"sample_csv_{idx + 1}",
                        "title": f"Sample CSV Patient #{idx + 1}",
                        "subtitle": "From data/sample/sample_patients.csv (synthetic)",
                        "values": {col: float(row[col]) for col in NUMERIC_FEATURES},
                    }
                )
        except Exception:
            pass
    return presets


def validate_and_save_dataset(csv_text: str, user_email: str) -> Dict[str, Any]:
    from src.data.preprocessing import clean_dataset

    df = pd.read_csv(io.StringIO(csv_text))
    cleaned = clean_dataset(df)
    RAW_DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    RAW_DATA_PATH.write_text(csv_text, encoding="utf-8")
    counts = {str(k): int(v) for k, v in cleaned["tb_label"].value_counts().items()}
    log_audit(
        user_email,
        "Upload Dataset",
        f"Validated and saved {len(cleaned)} cleaned rows to data/raw/tb_dataset.csv",
        category="dataset",
    )
    return {
        "raw_rows": int(len(df)),
        "cleaned_rows": int(len(cleaned)),
        "class_counts": counts,
        "preview": cleaned.head(10).to_dict(orient="records"),
    }


def trigger_model_training(user_email: str) -> Dict[str, Any]:
    pkgs = _check_ml_packages()
    if not (pkgs.get("sklearn") and pkgs.get("joblib")):
        raise RuntimeError(
            "scikit-learn and joblib are required to train the Random Forest model. "
            "Install dependencies via: pip install -r requirements.txt"
        )
    if not RAW_DATA_PATH.exists():
        raise FileNotFoundError(
            "No dataset found at data/raw/tb_dataset.csv. Upload or place a verified dataset first."
        )
    from src.models.train_model import main as train_main

    train_main()
    metadata = json.loads(METADATA_PATH.read_text(encoding="utf-8"))
    log_audit(
        user_email,
        "Train Random Forest Model",
        f"Trained on {metadata.get('training_rows', 0)} rows; accuracy={metadata.get('metrics', {}).get('accuracy', 0):.3f}",
        category="model",
    )
    return metadata


def get_template_csv() -> str:
    if TEMPLATE_DATA_PATH.exists():
        return TEMPLATE_DATA_PATH.read_text(encoding="utf-8")
    return ",".join(NUMERIC_FEATURES + ["tb_label"]) + "\n"
