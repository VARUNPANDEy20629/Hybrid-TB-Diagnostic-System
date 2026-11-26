# Hybrid TB Diagnostic System (Research Prototype v2.0)

A symptom-based **research & education prototype** combining:
- Symptom input and validation (`src/utils/validation.py`)
- Fuzzy membership features (`low` / `medium` / `high` in `src/fuzzy/fuzzy_engine.py`)
- Random Forest binary classification + SHAP explanations (`src/models/`, `src/explainability/`) with an out-of-the-box Fuzzy Membership Demo Engine when no Random Forest artifact is trained yet
- **Modern Dark/Light Web Interface** (`server.py` + `web/`) with full authentication (Login, Sign Up, Demo Credentials, Profile, Logout), an in-browser Patient Q&A Guide for general TB education and clinician-visit preparation, interactive live fuzzy curves, batch CSV screening, screening history, exportable reports, and audit logging
- **Upgraded Streamlit Interface** (`app.py` + `pages/`) sharing the exact same auth, Dark/Light theme, and screening engine

## Medical safety
This application is **not a diagnostic device** and must not be used to diagnose, rule out, triage, or treat tuberculosis. Symptoms alone cannot confirm TB. A qualified healthcare professional and appropriate tests (such as sputum molecular testing and/or other tests selected by a clinician) are required. Do not enter identifiable patient information.

The Patient Q&A Guide uses local topic matching and fixed educational responses; it does not use a language model, provide individualized medical advice, or save/send questions. Its appointment flow is a demo preview only: no provider is connected and no real appointment is booked.

## Quick Start — Modern Web UI (Recommended)
```powershell
python server.py
```
Then open `http://127.0.0.1:8000` in your browser.

### Demo Login Credentials
- **Principal Researcher:** `researcher@tb-lab.org` / `Research@2026`
- **Clinical Data Analyst:** `analyst@tb-lab.org` / `Analyst@2026`
- Or click the one-click **Demo Credentials** buttons on the Login screen or register a new account.

## Quick Start — Streamlit UI
```powershell
pip install -r requirements.txt
streamlit run app.py
```

## Optional: Train Random Forest on Your Verified Dataset
Place your verified, properly licensed CSV at `data/raw/tb_dataset.csv` (or upload it in **Model & Dataset Studio**), then run:
```powershell
python -m src.models.train_model
```
The UI automatically switches from Fuzzy Demo Engine to **Random Forest + SHAP** once `models/random_forest.joblib` and `models/metadata.json` exist.

## Run Tests
```powershell
pytest -v tests
```
