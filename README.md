<div align="center">

# 🫁 PulmoFuzzy AI

### Hybrid TB Diagnostic System — Research Prototype v2.0

**Fuzzy symptom representation · Random Forest classification · SHAP explainability**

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
> Symptoms alone cannot confirm TB — a qualified healthcare professional and appropriate tests (e.g. sputum molecular testing and/or other clinician-selected tests) are required.
> **Do not enter identifiable patient information.**

---

## 📖 Overview

**PulmoFuzzy AI** is a symptom-based **research and education prototype** that explores how fuzzy logic can make clinical symptom data more expressive and interpretable for machine-learning models.

Instead of feeding raw symptom scores straight into a classifier, each symptom is converted into **fuzzy membership degrees** (`low` / `medium` / `high`). These features feed a **Random Forest** classifier, and **SHAP** explains which symptoms drove each result.

No trained model yet? No problem — the app ships with a built-in **Fuzzy Membership Demo Engine** so you can explore everything out of the box.

---

## ✨ Features

| | Feature | Description |
|---|---|---|
| 🧠 | **Hybrid engine** | Fuzzy membership features + Random Forest binary classification |
| 🔍 | **Explainability** | Per-screening feature attribution via SHAP, with fuzzy degree breakdown |
| 🔄 | **Automatic engine switching** | Starts on the Fuzzy Demo Engine and upgrades to Random Forest once a model artifact exists |
| 🌗 | **Dark / Light web UI** | Modern single-page interface served by FastAPI |
| 🔐 | **Full authentication** | Login, sign up, demo credentials, profile management, password change, logout |
| 📈 | **Live fuzzy curves** | Interactive membership-function visualisation |
| 📂 | **Batch CSV screening** | Upload a file, paste CSV text, or run the bundled sample |
| 🗂️ | **Screening history** | Per-user history with record deletion and bulk clearing |
| 🧾 | **Exportable reports** | Share and archive screening outputs |
| 🛡️ | **Audit logging** | Sign-ins, profile changes, uploads, and training runs are recorded |
| 💬 | **Patient Q&A Guide** | Local-topic-matching educational guide for TB awareness and clinician-visit preparation *(no LLM, no data saved or sent)* |
| 🧪 | **Model & Dataset Studio** | Validate and upload a dataset, then train the model from the UI |
| 📊 | **Streamlit dashboard** | Alternative interface sharing the same auth, theme, and screening engine |

---

## 🏗️ How It Works

```mermaid
flowchart LR
    A[Symptom input<br/>7 features] --> B[Validation]
    B --> C[Fuzzy engine<br/>low / medium / high]
    C --> D{Trained model<br/>available?}
    D -- Yes --> E[Random Forest<br/>+ SHAP]
    D -- No --> F[Fuzzy Demo<br/>Engine]
    E --> G[Class · Score · Band<br/>Feature attribution]
    F --> G
    G --> H[(History &<br/>Audit log)]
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
git clone https://github.com/<your-username>/<your-repo>.git
cd <your-repo>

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

| Role | Email | Password |
|---|---|---|
| Principal Researcher | `researcher@tb-lab.org` | `Research@2026` |
| Clinical Data Analyst | `analyst@tb-lab.org` | `Analyst@2026` |

You can also click the one-click **Demo Credentials** buttons on the login screen, or register a new account.

> [!WARNING]
> These credentials are for local demonstration only. Remove or change them before exposing the app on any network.

---

## 🎓 Train the Random Forest on Your Own Data

1. Place your **verified, properly licensed** CSV at `data/raw/tb_dataset.csv` (or upload it through **Model & Dataset Studio**).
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

The FastAPI backend exposes interactive docs at **http://127.0.0.1:8000/docs** (Swagger UI). Protected endpoints require a `Authorization: Bearer <token>` header obtained from login.

<details>
<summary><b>View endpoint reference</b></summary>

| Method | Endpoint | Auth | Purpose |
|---|---|:---:|---|
| `GET` | `/api/health` | ❌ | Health check and system status |
| `GET` | `/api/auth/demo-accounts` | ❌ | List demo accounts |
| `POST` | `/api/auth/login` | ❌ | Sign in, receive session token |
| `POST` | `/api/auth/register` | ❌ | Create an account |
| `POST` | `/api/auth/logout` | ✅ | Revoke current session |
| `GET` | `/api/auth/me` | ✅ | Current user |
| `PATCH` | `/api/auth/profile` | ✅ | Update name, role, department, theme |
| `POST` | `/api/auth/password` | ✅ | Change password |
| `GET` | `/api/system/status` | ✅ | Engine status and user statistics |
| `GET` | `/api/samples` | ✅ | Sample symptom profiles |
| `POST` | `/api/screen` | ✅ | Run a single screening |
| `POST` | `/api/batch/upload` | ✅ | Batch screening from an uploaded CSV |
| `POST` | `/api/batch/text` | ✅ | Batch screening from pasted CSV text |
| `POST` | `/api/batch/sample` | ✅ | Batch screening on the bundled sample |
| `GET` | `/api/history` | ✅ | Screening history |
| `DELETE` | `/api/history/{record_id}` | ✅ | Delete one record |
| `DELETE` | `/api/history` | ✅ | Clear all history |
| `GET` | `/api/audit` | ✅ | Audit log entries |
| `GET` | `/api/dataset/template` | ❌ | Download CSV dataset template |
| `POST` | `/api/dataset/upload` | ✅ | Validate and save a training dataset |
| `POST` | `/api/model/train` | ✅ | Train the Random Forest model |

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
│   ├── auth_service.py    # Authentication & sessions
│   ├── web_service.py     # Screening, history, audit, dataset, training
│   ├── ui_theme.py        # Shared Dark/Light theme & auth gate
│   ├── fuzzy/             # Fuzzy membership engine
│   ├── models/            # Random Forest training & inference
│   ├── explainability/    # SHAP explanations
│   └── utils/             # Input validation
├── data/
│   ├── raw/               # tb_dataset.csv (your data)
│   └── processed/         # Cleaned dataset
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
- **ML:** scikit-learn (Random Forest), pandas, NumPy, joblib
- **Explainability:** SHAP, Matplotlib
- **Testing:** pytest, httpx

---

## 🔒 Privacy & Responsible Use

- Use **only non-identifying** case labels and notes.
- The Patient Q&A Guide uses local topic matching and fixed educational responses. It does **not** use a language model, give individualised medical advice, or save/send questions.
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
