<div align="center">
### Hybrid TB Diagnostic System — Research Prototype v2.0

**Fuzzy symptom representation · Chest X-ray image processing · Random Forest + SHAP · User & Doctor portals**

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.35%2B-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![scikit-learn](https://img.shields.io/badge/scikit--learn-1.3%2B-F7931E?logo=scikitlearn&logoColor=white)](https://scikit-learn.org/)
[![SHAP](https://img.shields.io/badge/Explainable%20AI-SHAP-8A2BE2)](https://shap.readthedocs.io/)
[![Tests](https://img.shields.io/badge/tests-pytest-0A9EDC?logo=pytest&logoColor=white)](https://docs.pytest.org/)
[![Status](https://img.shields.io/badge/status-research%20prototype-orange)](#-medical-safety-notice)

</div>
---

> [!CAUTION] 
> ## ⚠️ Medical Safety Notice
> This application is **not a diagnostic device**. It must **not** be used to diagnose, rule out, triage, or treat tuberculosis.
> Symptoms and prototype image-processing scores alone cannot confirm TB — a qualified healthcare professional and appropriate tests (e.g. sputum molecular testing and/or other clinician-selected tests) are required.
> **Do not enter identifiable patient information.**

---

## 📖 Overview

**PulmoFuzzy AI** is a **research and education prototype** combining fuzzy-logic symptom modeling, Random Forest + SHAP explainability, and exposure-invariant Chest X-Ray image processing with dual **User (Patient)** and **Doctor (Clinician)** portals.

Instead of feeding raw symptom scores straight into a classifier, each symptom is converted into **fuzzy membership degrees** (`low` / `medium` / `high`). Users can also upload chest X-ray images for automated bilateral lung-zone analysis and opacity heatmap rendering, and track real-time reviews submitted from the Doctor portal.

No trained model yet? No problem — the app ships with a built-in **Fuzzy Membership Demo Engine** and **X-Ray Image Processor** so you can explore everything out of the box.

---

## ✨ Features

| | Feature | Description |
|---|---|---|
| 🔐 | **Dual Login Portals** | Separate **User Login** (upload X-rays & track reviews) and **Doctor Login** (inspect scans & submit clinical verdicts) |
| 🩻 | **Chest X-Ray Image Processing** | Upload PNG/JPG/WEBP/BMP/TIFF radiographs for exposure-invariant lung-zone asymmetry, scarring heterogeneity, and opacity heatmap overlay |
| 🩺 | **Doctor Review & Tracking** | Every user X-ray upload flows to the **Doctor X-Ray Review Queue** with live status updates (`Pending Review`, `Under Review`, `Follow-up Recommended`, `Reviewed — Low Concern`) |
| 🧠 | **Hybrid symptom engine** | Fuzzy membership features + Random Forest binary classification (with Fuzzy Demo Engine fallback) |
| 🔍 | **Explainability** | Per-screening feature attribution via SHAP, fuzzy degree breakdown, and structured TB vs Non-TB percentage analysis |
| 🌗 | **Dark / Light web UI** | Modern single-page interface served by FastAPI with no-cache headers and profile/password/audit management |
| 📈 | **Live fuzzy curves** | Interactive membership-function visualisation |
| 🗂️ | **Screening history** | Per-user history with record deletion and bulk clearing |
| 🧾 | **Exportable reports** | Share and archive screening outputs |
| 🛡️ | **Audit logging** | Sign-ins, profile changes, X-ray uploads, doctor reviews, and training runs are recorded |
| 💬 | **Patient AI Assistant** | Gemini-powered conversational AI (with built-in local project AI fallback) explaining TB, project architecture, patient screenings, X-ray reports, and doctor reviews |
| 🧪 | **Model & Dataset Studio** | Validate and upload a verified training dataset, then train the Random Forest model from the Doctor UI |
| 📊 | **Streamlit dashboard** | Alternative interface sharing the same User/Doctor auth, X-ray processing & tracking, theme, and screening engine |

---

## 🏗️ How It Works

```mermaid
flowchart LR
    A[User Portal<br/>X-Ray + Optional Symptoms] --> B[X-Ray Processor<br/>Lung ROI & Z-Norm]
    A --> C[Fuzzy Engine<br/>low / medium / high]
    B --> D[Combined TB Pattern %<br/>+ Opacity Heatmap]
    C --> D
    D --> E[(Tracked Submission<br/>Pending Doctor Review)]
    E --> F[Doctor Portal<br/>Inspect & Clinical Notes]
    F --> E
```

### Input features

| Feature | Type | Range |
|---|---|---|
| `cough_duration_weeks` | Numeric | 0 – 260 weeks |
| `cough_severity` | Severity score | 0 (none) – 3 (severe) |
| `fever` | Severity score | 0 – 3 |
| `night_sweats` | Severity score | 0 – 3 |
| `weight_loss` | Severity score | 0 – 3 |
| `blood_in_sputum` | Severity score | 0 – 3 |
| `fatigue` | Severity score | 0 – 3 |

The six severity features are fuzzified into `low` / `medium` / `high` membership degrees. The training target column is `tb_label`.

---

## 🚀 Quick Start

### 1. Clone & install

```bash
git clone https://github.com/VARUNPANDEy20629/Hybrid-TB-Diagnostic-System.git
cd Hybrid-TB-Diagnostic-System

python -m venv .venv
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Launch the Modern Web UI *(recommended)*

```bash
python server.py
```

Open **http://127.0.0.1:8000** in your browser.

### 3. …or launch the Streamlit UI

```bash
streamlit run app.py
```

### 🔑 Demo credentials

| Portal | Role | Email | Password |
|---|---|---|---|
| User Portal | Patient / User | `user@tb-lab.org` | `User@2026` |
| Doctor Portal | Pulmonologist / Doctor | `doctor@tb-lab.org` | `Doctor@2026` |

You can also click the one-click **Demo Credentials** buttons on the login screen, or register a new User or Doctor account.

> [!WARNING]
> These credentials are for local demonstration only. Remove or change them before exposing the app on any network.

---

## 🎓 Train the Random Forest on Your Own Data

1. Place your **verified, properly licensed** CSV at `data/raw/tb_dataset.csv` (or upload it through **Model & Dataset Studio** from the Doctor Portal).
2. Your CSV needs these columns:

   ```
   cough_duration_weeks, cough_severity, fever, night_sweats,
   weight_loss, blood_in_sputum, fatigue, tb_label
   ```
3. Train:

   ```bash
   python -m src.models.train_model
   ```

Once `models/random_forest.joblib` and `models/metadata.json` exist, the UI switches automatically from the **Fuzzy Demo Engine** to **Random Forest + SHAP**. A CSV template is available from the API at `/api/dataset/template`.

---

## 🔌 REST API

The FastAPI backend exposes interactive docs at **http://127.0.0.1:8000/docs** (Swagger UI). Protected endpoints require an `Authorization: Bearer <token>` header obtained from login.

<details>
<summary><b>View endpoint reference</b></summary>

| Method | Endpoint | Auth | Purpose |
|---|---|:---:|---|
| `GET` | `/api/health` | ❌ | Health check and system status |
| `GET` | `/api/auth/demo-accounts` | ❌ | List User and Doctor demo accounts |
| `POST` | `/api/auth/login` | ❌ | Sign in with portal check (`user` / `doctor`), receive session token |
| `POST` | `/api/auth/register` | ❌ | Create a User or Doctor account |
| `POST` | `/api/auth/logout` | ✅ | Revoke current session |
| `GET` | `/api/auth/me` | ✅ | Current user |
| `PATCH` | `/api/auth/profile` | ✅ | Update name, role, department, theme |
| `POST` | `/api/auth/password` | ✅ | Change password |
| `GET` | `/api/system/status` | ✅ | Engine status, screening stats, and X-ray queue stats |
| `GET` | `/api/samples` | ✅ | Sample symptom profiles |
| `POST` | `/api/screen` | ✅ | Run a single symptom screening |
| `POST` | `/api/xray/upload` | ✅ | Upload & process a chest X-ray image (optional symptom fusion) |
| `GET` | `/api/xray/submissions` | ✅ | List X-ray submissions (User's own, or all patient scans for Doctor) |
| `GET` | `/api/xray/submissions/{id}` | ✅ | Inspect a single tracked X-ray submission |
| `GET` | `/api/xray/image/{id}/{variant}` | ✅ | Serve `original` or `processed` X-ray PNG |
| `POST` | `/api/xray/submissions/{id}/review` | ✅ (Doctor) | Submit clinical verdict, recommendation & status update |
| `DELETE` | `/api/xray/submissions/{id}` | ✅ | Delete a tracked X-ray submission |
| `GET` | `/api/history` | ✅ | Screening history |
| `DELETE` | `/api/history/{record_id}` | ✅ | Delete one record |
| `DELETE` | `/api/history` | ✅ | Clear all history |
| `GET` | `/api/audit` | ✅ | Audit log entries |
| `GET` | `/api/dataset/template` | ❌ | Download CSV dataset template |
| `POST` | `/api/dataset/upload` | ✅ | Validate and save a training dataset |
| `POST` | `/api/model/train` | ✅ | Train the Random Forest model |
| `GET` | `/api/patient-ai/status` | ✅ | Patient AI engine status (`gemini` / `local_fallback`) & latest report context |
| `POST` | `/api/patient-ai/chat` | ✅ | Ask Patient AI questions about TB, the project, or your screening/X-ray reports |

</details>

**Example — single screening**

```bash
curl -X POST http://127.0.0.1:8000/api/screen \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
        "cough_duration_weeks": 4,
        "cough_severity": 2,
        "fever": 1,
        "night_sweats": 2,
        "weight_loss": 1,
        "blood_in_sputum": 0,
        "fatigue": 2,
        "case_label": "Study Case 001"
      }'
```

---

## 📁 Project Structure

```
.
├── server.py              # FastAPI backend + SPA host
├── app.py                 # Streamlit dashboard entry point
├── config.py              # Paths and feature definitions
├── requirements.txt
├── pages/                 # Additional Streamlit pages
├── web/                   # Web UI (HTML / CSS / JS)
├── src/
│   ├── auth_service.py    # Dual User/Doctor authentication & sessions
│   ├── web_service.py     # Screening, X-ray tracking, doctor review, audit, dataset
│   ├── ui_theme.py        # Shared Dark/Light theme & dual-portal auth gate
│   ├── imaging/           # Chest X-ray image processing & opacity heatmap overlay
│   ├── fuzzy/             # Fuzzy membership engine
│   ├── models/            # Random Forest training & inference
│   ├── explainability/    # SHAP explanations
│   └── utils/             # Input validation
├── data/
│   ├── raw/               # tb_dataset.csv (your data)
│   ├── processed/         # Cleaned dataset & local runtime state (gitignored)
│   └── uploads/xrays/     # Uploaded & processed X-ray images (gitignored)
├── models/                # random_forest.joblib + metadata.json
├── reports/               # Generated reports
└── tests/                 # pytest suite
```

---

## 🧪 Run the Tests

```bash
pytest -v tests
```

---

## 🛠️ Tech Stack

- **Backend:** FastAPI, Uvicorn, Pydantic v2
- **Frontend:** Custom single-page web UI + Streamlit
- **Image Processing:** Pillow, NumPy (exposure-invariant lung ROI & heatmap overlay)
- **ML:** scikit-learn (Random Forest), pandas, NumPy, joblib
- **Explainability:** SHAP, Matplotlib
- **Testing:** pytest, httpx

---

## 🔒 Privacy & Responsible Use

- Use **only non-identifying** case labels and notes.
- The Patient AI Assistant uses Google Gemini when `GEMINI_API_KEY` is configured (see `.env.example`), or falls back to a built-in local project AI engine. Only non-identifying screening/X-ray metrics are shared in the prompt context, and it never provides a medical diagnosis.
- The appointment flow is a **demo preview only** — no provider is connected and no real appointment is booked.
- Only train on datasets you are **licensed and ethically cleared** to use.
- Outputs are research artefacts, **not clinical decisions**.

---

## 🗺️ Roadmap Ideas

- [ ] Model performance dashboard (ROC, PR curves, calibration)
- [ ] Cross-validation and hyperparameter search from the UI
- [ ] Customisable membership functions
- [ ] Docker image for one-command deployment
- [ ] Multilingual Patient Q&A Guide

---

## 🤝 Contributing

Contributions, issues, and feature requests are welcome.

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/my-feature`
3. Run the tests: `pytest -v tests`
4. Commit and open a pull request

---

## 📜 License

Add your license here (e.g. MIT) and include a `LICENSE` file in the repository root.

---

<div align="center">

**Built for research and education — never a substitute for professional medical care.**

</div>
