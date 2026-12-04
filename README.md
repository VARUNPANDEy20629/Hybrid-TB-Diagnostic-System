<div align="center">

# 🫁 PulmoFuzzy AI — Hybrid TB Diagnostic & X-Ray Triage System

**Exposure-Invariant Chest X-Ray Analysis · Triangular Fuzzy Symptom Modeling · Random Forest + SHAP · Dual Patient & Doctor Portals**

<p>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10+"></a>
  <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-0.115%2B-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI"></a>
  <a href="https://streamlit.io/"><img src="https://img.shields.io/badge/Streamlit-1.35%2B-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white" alt="Streamlit"></a>
  <a href="https://scikit-learn.org/"><img src="https://img.shields.io/badge/scikit--learn-1.3%2B-F7931E?style=for-the-badge&logo=scikitlearn&logoColor=white" alt="scikit-learn"></a>
  <a href="https://shap.readthedocs.io/"><img src="https://img.shields.io/badge/Explainable%20AI-SHAP-6D28D9?style=for-the-badge" alt="SHAP"></a>
  <a href="https://python-pillow.org/"><img src="https://img.shields.io/badge/Imaging-Pillow%20%2B%20NumPy-0F766E?style=for-the-badge" alt="Pillow + NumPy"></a>
  <a href="https://docs.pytest.org/"><img src="https://img.shields.io/badge/Tests-pytest-0A9EDC?style=for-the-badge&logo=pytest&logoColor=white" alt="pytest"></a>
</p>

<p>
  <a href="#-patient-vs-doctor-portals">Dual Portals</a> •
  <a href="#-chest-x-ray-image-processing">X-Ray Engine</a> •
  <a href="#-architecture--workflow">Architecture</a> •
  <a href="#-quick-start">Quick Start</a> •
  <a href="#-rest-api-reference">REST API</a> •
  <a href="#-medical-safety-notice">Safety Notice</a>
</p>

<img src="web/assets/login-hero.jpg" alt="PulmoFuzzy AI Patient and Doctor Care Visual" width="760" />

</div>

---

> [!CAUTION]
> ## ⚠️ Medical Safety Notice
> This application is an **educational and research prototype — NOT a medical diagnostic device**. It must **not** be used to diagnose, rule out, triage, or treat tuberculosis.
> Symptoms and prototype image-processing scores alone cannot confirm TB. Qualified clinical evaluation and laboratory/microbiological testing (such as sputum molecular testing) are always required.
> **Do not enter personally identifiable patient information (PII).**

---

## 🌟 What Makes PulmoFuzzy AI Different?

**PulmoFuzzy AI** bridges **explainable tabular symptom modeling**, **exposure-invariant chest X-ray image analysis**, and **real-time Patient-to-Doctor case tracking** inside a dual-interface platform (a modern **FastAPI Single-Page Web App** + a synced **Streamlit Dashboard**).

- **Works immediately out of the box** — includes an interactive **Fuzzy Membership Demo Engine** and **X-Ray Lung ROI Processor** even before you train a custom Random Forest model.
- **Upgrades automatically** — drop in a verified dataset, train Random Forest from the Doctor UI or CLI, and every prediction switches to **Random Forest + SHAP TreeExplainer**.
- **Built for two perspectives** — Patients get a calm, guided upload & status-tracking experience; Doctors get a clinical triage workbench with lesion heatmaps, telemetry, and review controls.

---

## 🔐 Dual Login Experience & Auth Capabilities

The authentication gateway (`web/index.html`) uses a split-card editorial interface with full Light/Dark theme support and multiple sign-in paths:

| Capability | Details |
|---|---|
| **Portal Perspective Switch** | Toggle between **Patient Portal** and **Doctor Portal** at sign-in or registration (with cross-portal guardrails). |
| **Continue with Google** | Supports live **Google OAuth 2.0** (`/api/auth/google/start` → `/callback`) when OAuth env credentials are set, plus a built-in **Google Account & Access Consent modal** for local runs. |
| **Forgot & Reset Password** | Generates cryptographically hashed, 15-minute single-use reset links (`/?reset_token=...`) with audit logging. |
| **One-Click Demo Logins** | Instant **Patient Demo** (`user@tb-lab.org`) and **Doctor Demo** (`doctor@tb-lab.org`) access for evaluation. |

---

## 🧑‍⚕️ Patient vs. Doctor Portals

| Dimension | 🩺 Patient Portal (`user`) | 👨‍⚕️ Doctor Workbench (`doctor`) |
|---|---|---|
| **Visual Accent & Theme** | Calming Clinical **Teal** (`#0d9488` / `#2dd4bf`) | Diagnostic **Indigo** (`#4f46e5` / `#818cf8`) |
| **Landing Dashboard** | **My Care Home** — upload status, latest doctor feedback, next-step cards | **Clinician Triage Overview** — incoming scan queue, follow-up KPIs, trajectory |
| **Primary Action** | Upload Chest X-Ray (`.png`, `.jpg`, `.webp`, `.bmp`, `.tiff`) + optional symptoms | Inspect any patient scan side-by-side with processed opacity heatmap |
| **Analysis Output** | Clear **TB vs. Non-TB Pattern %**, risk band, and Doctor's clinical notes | Full lung-zone telemetry (`upper_asymmetry`, `p90`, `heterogeneity`, `edge_density`) |
| **Tracking & Verdict** | Live timeline (`Pending` → `Under Review` → `Follow-up` / `Cleared`) | Submit status updates, recommendations, and patient-visible clinical notes |
| **ML & Governance** | Hidden to keep the patient view simple & distraction-free | Access **Prediction & XAI** (SHAP waterfall) and **Model & Dataset Studio** |

---

## 🩻 Chest X-Ray Image Processing

Implemented in [`src/imaging/xray_processor.py`](src/imaging/xray_processor.py) using **Pillow + NumPy**:

1. **Format & Quality Validation** — Supports `PNG`, `JPG`, `JPEG`, `BMP`, `WEBP`, and `TIFF` (up to `15 MB`), applies EXIF orientation correction, and evaluates resolution & contrast (`Good` / `Fair` / `Low Contrast`).
2. **Exposure-Invariant Lung ROI Z-Normalization** — Normalizes intensities strictly *inside* bilateral lung-field Regions of Interest (ROIs) rather than relying on raw brightness, preventing under- or over-exposed scans from skewing results.
3. **Radiological Feature Extraction** — Measures:
   - **Upper-Lung Bilateral Asymmetry** (`upper_asymmetry` & 90th-percentile focal excess `upper_p90_asymmetry`)
   - **Upper-Lung Scarring / Cavitary Heterogeneity** (`upper_heterogeneity` via local high-pass filtering)
   - **Fibrotic Gradient / Edge Density** (`upper_edge_density`)
   - **Lower-Zone Asymmetry** (`lower_asymmetry`) & **Apical-to-Lower Ratio**
4. **Lesion Attention Heatmap Overlay** — Renders a side-by-side contrast-enhanced X-ray with bilateral lung ROI bounding boxes and a cyan-to-coral anomaly heatmap overlay (`data/uploads/xrays/`).
5. **Optional Multimodal Fusion** — When a user attaches symptom sliders from the Screening Lab, the system computes a transparent weighted blend:
   $$\text{Combined Pattern Score} = 0.60 \times \text{X-Ray Image Score} + 0.40 \times \text{Symptom Fuzzy/RF Score}$$

---

## 🏗️ Architecture & Workflow

```mermaid
flowchart LR
    subgraph Auth["Authentication Gateway"]
      A1[Email / Password] --> T[PBKDF2 + HMAC Token]
      A2[Google OAuth / Consent] --> T
      A3[15-min Password Reset] --> A1
    end

    subgraph Patient["Patient Portal"]
      P1[Upload Chest X-Ray] --> X[X-Ray Processor<br/>Lung ROI Z-Norm + Heatmap]
      P2[Optional Symptom Sliders] --> F[Fuzzy Engine<br/>18 Membership Features]
      F --> M{RF Model<br/>Trained?}
      M -- Yes --> RF[Random Forest + SHAP]
      M -- No --> FD[Fuzzy Demo Engine]
      X --> S[Combined TB Pattern %<br/>& Analysis Breakdown]
      RF --> S
      FD --> S
    end

    subgraph Doctor["Doctor Workbench"]
      D1[Patient X-Ray Queue] --> D2[Side-by-Side Original<br/>& Heatmap Inspection]
      D2 --> D3[Submit Status, Recommendation<br/>& Clinical Notes]
    end

    T --> Patient
    T --> Doctor
    S --> Q[(Tracked Submission<br/>xray_submissions.json)]
    Q --> D1
    D3 --> Q
```

<details>
<summary><b>View Symptom Feature Schema (7 Inputs → 25 Engineered Features)</b></summary>

| Feature | Type | Range | Fuzzy Membership Expansion |
|---|---|---|---|
| `cough_duration_weeks` | Numeric (`float`) | `0` – `260` weeks | Direct numeric feature |
| `cough_severity` | Severity (`0–3`) | `0` (None) – `3` (Severe) | `low`, `medium`, `high` |
| `fever` | Severity (`0–3`) | `0` – `3` | `low`, `medium`, `high` |
| `night_sweats` | Severity (`0–3`) | `0` – `3` | `low`, `medium`, `high` |
| `weight_loss` | Severity (`0–3`) | `0` – `3` | `low`, `medium`, `high` |
| `blood_in_sputum` | Severity (`0–3`) | `0` – `3` | `low`, `medium`, `high` |
| `fatigue` | Severity (`0–3`) | `0` – `3` | `low`, `medium`, `high` |

</details>

---

## 🚀 Quick Start

### 1. Clone & Set Up Environment

```bash
git clone https://github.com/VARUNPANDEy20629/Hybrid-TB-Diagnostic-System.git
cd Hybrid-TB-Diagnostic-System

python -m venv .venv
```

**Activate virtual environment & install dependencies:**
```powershell
# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
```bash
# macOS / Linux
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Launch the Modern Web UI *(Recommended)*

```bash
python server.py
```
Open **http://127.0.0.1:8000** in your browser (Swagger API docs at **http://127.0.0.1:8000/docs**).

### 3. …or Launch the Streamlit Dashboard

```bash
streamlit run app.py
```

### 🔑 Demo Accounts

| Portal | Role | Email | Password |
|---|---|---|---|
| **Patient Portal** | Patient / User | `user@tb-lab.org` | `User@2026` |
| **Doctor Workbench** | Pulmonologist / Doctor | `doctor@tb-lab.org` | `Doctor@2026` |

> [!TIP]
> You can also click **Enter Patient Demo** / **Enter Doctor Demo** on the login showcase card or register a fresh account via email or **Login with Google**.

<details>
<summary><b>Optional: Enable Live Google OAuth 2.0</b></summary>

Without environment variables, clicking **Login with Google** opens a local Google Account & Access Consent flow. To enable live Google OAuth 2.0 redirects, export these before running `python server.py`:

```powershell
$env:GOOGLE_CLIENT_ID="your-client-id.apps.googleusercontent.com"
$env:GOOGLE_CLIENT_SECRET="your-client-secret"
$env:GOOGLE_REDIRECT_URI="http://127.0.0.1:8000/api/auth/google/callback"
python server.py
```

</details>

---

## 🎓 Train Random Forest on Your Own Dataset

1. Place your **verified, properly licensed** CSV at `data/raw/tb_dataset.csv` (or upload it inside the Doctor Workbench under **Model & Dataset**).
2. Ensure it includes the 7 input features plus `tb_label` (`0` / `1`) — a template CSV is available at `/api/dataset/template`.
3. Train the model:
   ```bash
   python -m src.models.train_model
   ```
Once `models/random_forest.joblib` and `models/metadata.json` exist, the app automatically switches from the **Fuzzy Demo Engine** to **Random Forest + SHAP**.

---

## 🔌 REST API Reference

Interactive OpenAPI documentation is available at **http://127.0.0.1:8000/docs**. Protected routes accept `Authorization: Bearer <token>`.

<details>
<summary><b>View All Endpoints (Auth, Google OAuth, Password Reset, X-Ray Tracking, Screening & ML)</b></summary>

| Method | Endpoint | Auth | Description |
|---|---|:---:|---|
| `GET` | `/api/health` | ❌ | Health check & engine status |
| `GET` | `/api/auth/demo-accounts` | ❌ | List Patient & Doctor demo accounts |
| `POST` | `/api/auth/login` | ❌ | Sign in with portal enforcement (`user` / `doctor`) |
| `POST` | `/api/auth/register` | ❌ | Register a new Patient or Doctor account |
| `GET` | `/api/auth/google/config` | ❌ | Check whether live Google OAuth 2.0 is configured |
| `GET` | `/api/auth/google/start` | ❌ | Initiate live Google OAuth 2.0 redirect |
| `GET` | `/api/auth/google/callback` | ❌ | Handle Google OAuth 2.0 callback |
| `POST` | `/api/auth/google` | ❌ | Local Google Sign-In & access consent endpoint |
| `POST` | `/api/auth/forgot-password` | ❌ | Generate a 15-minute password reset link/token |
| `POST` | `/api/auth/reset-password` | ❌ | Reset password using a valid single-use token |
| `POST` | `/api/auth/logout` | ✅ | Revoke active session token |
| `GET` | `/api/auth/me` | ✅ | Fetch current authenticated user |
| `PATCH` | `/api/auth/profile` | ✅ | Update full name, role, department, or theme |
| `POST` | `/api/auth/password` | ✅ | Change password while signed in |
| `GET` | `/api/system/status` | ✅ | Engine status, screening stats & X-ray queue metrics |
| `GET` | `/api/samples` | ✅ | Sample clinical symptom presets |
| `POST` | `/api/screen` | ✅ | Run single symptom screening + fuzzy/SHAP attribution |
| `POST` | `/api/xray/upload` | ✅ | Upload & process chest X-ray (optional symptom fusion) |
| `GET` | `/api/xray/submissions` | ✅ | List X-rays (Patient's own, or all patient scans for Doctor) |
| `GET` | `/api/xray/submissions/{id}` | ✅ | Retrieve detailed tracked X-ray record |
| `GET` | `/api/xray/image/{id}/{variant}` | ✅ | Serve `original` or `processed` X-ray PNG |
| `POST` | `/api/xray/submissions/{id}/review` | ✅ (Doctor) | Save clinical review status, recommendation & notes |
| `DELETE` | `/api/xray/submissions/{id}` | ✅ | Delete a tracked X-ray submission |
| `GET` | `/api/history` | ✅ | Retrieve symptom screening history |
| `DELETE` | `/api/history/{record_id}` | ✅ | Delete one screening record |
| `DELETE` | `/api/history` | ✅ | Clear user screening history |
| `GET` | `/api/audit` | ✅ | Retrieve user audit log |
| `GET` | `/api/dataset/template` | ❌ | Download training CSV template |
| `POST` | `/api/dataset/upload` | ✅ | Validate & save verified training CSV |
| `POST` | `/api/model/train` | ✅ | Train Random Forest classifier |

</details>

---

## 📁 Project Structure

```text
.
├── server.py                     # FastAPI server, OAuth/reset routes, X-ray & ML APIs
├── app.py                        # Streamlit entry point
├── config.py                     # Paths, upload directories, and feature schema
├── requirements.txt              # Python dependencies
├── pages/                        # Multi-page Streamlit app (Home, X-Ray Lab, Results, Insights, About)
├── web/
│   ├── index.html                # Split-card Auth + Patient & Doctor SPA shell
│   ├── styles.css                # Light/Dark themes & portal-specific styling
│   ├── app.js                    # Client state, live fuzzy SVG, X-ray tracker & doctor queue
│   └── assets/login-hero.jpg     # Auth showcase illustration
├── src/
│   ├── auth_service.py           # PBKDF2 hashing, HMAC tokens, Google sign-in, password resets
│   ├── web_service.py            # Screening orchestration, X-ray tracking, doctor review, audit log
│   ├── ui_theme.py               # Shared Streamlit Light/Dark theme & multi-tab auth gate
│   ├── imaging/xray_processor.py # Exposure-invariant lung ROI analysis & heatmap generator
│   ├── fuzzy/fuzzy_engine.py     # Triangular Low / Medium / High membership functions
│   ├── models/                   # Random Forest training, evaluation & inference
│   ├── explainability/           # SHAP TreeExplainer utilities
│   └── utils/                    # Input validation & helpers
├── data/
│   ├── raw/                      # tb_dataset_template.csv & optional verified dataset
│   ├── processed/                # Local runtime JSON state (gitignored)
│   └── uploads/xrays/            # Uploaded & processed X-ray PNGs (gitignored)
└── tests/                        # Automated pytest suite (auth, X-ray tracking, fuzzy, validation)
```

---

## 🧪 Run the Test Suite

```bash
.\.venv\Scripts\python.exe -m pytest -v tests
```

Covers fuzzy feature generation, symptom input validation, dual Patient/Doctor authentication, cross-portal protection, X-ray upload & image processing, Doctor review tracking, Google sign-in, and single-use password reset links.

---

## 🔒 Privacy & Responsible Use

- Use **only non-identifying** case references and clinical notes.
- The **Patient Q&A Guide** runs entirely locally using deterministic topic matching — no LLM calls, no external data transmission, and no chat storage.
- The **Demo Appointment Preview** is strictly a UI preview — no clinic is connected and no booking is made.
- Always pair research prototype outputs with qualified clinical assessment and laboratory confirmation.

---

<div align="center">

**Built for explainable healthcare AI research and education — never a substitute for professional medical care.**

</div>
