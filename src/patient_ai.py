import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from config import PROJECT_ROOT
from src.web_service import (
    FEATURE_LABELS,
    get_screening_history,
    get_system_status,
    get_xray_submission,
    list_xray_submissions,
)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"

MEDICAL_DISCLAIMER = (
    "Educational & research prototype guidance only — NOT a confirmed medical diagnosis or personal prescription. "
    "Please check with a qualified doctor to confirm any assessment, testing, or treatment plan."
)

DOCTOR_CONFIRMATION_NOTE = (
    "**Important — Check With a Doctor to Confirm:** This is an automated educational & research prototype overview, "
    "not a confirmed medical diagnosis or personal prescription. Always consult a qualified doctor for clinical confirmation "
    "(such as sputum GeneXpert/culture testing) before starting, changing, or stopping any medication."
)

SYSTEM_INSTRUCTION_BASE = """You are PulmoFuzzy AI, the patient-facing educational assistant inside the Hybrid TB Diagnostic System (Research Prototype v2.0).

Your role is to help patients and users understand:
1. Tuberculosis (TB) education: symptoms, airborne transmission, latent vs. active TB, diagnostic tests (sputum AFB smear, GeneXpert/NAAT, culture, drug-susceptibility testing, chest X-ray, tuberculin skin test, IGRA blood test), general treatment concepts, exposure steps, and preparing for a doctor visit.
2. How this project works:
   - Fuzzy Symptom Representation: 6 severity scores (0-3) for cough severity, fever, night sweats, weight loss, blood in sputum, and fatigue are converted into low/medium/high fuzzy membership degrees, alongside cough duration in weeks.
   - Classification & Explainability: Random Forest + SHAP TreeExplainer (when trained) or a transparent Fuzzy Membership Demo Engine computes a pattern score and per-feature attribution.
   - Chest X-Ray Processing: Exposure-invariant lung ROI Z-score normalization measures upper-lung bilateral asymmetry, focal 90th-percentile asymmetry, scarring/texture heterogeneity, and gradient density, rendering an opacity heatmap overlay. When paired with symptoms, combined score = 60% X-Ray Image + 40% Symptom Profile (50.0% pattern cutoff).
   - Dual Portals: Patients/Users upload X-rays and run screenings; Doctors inspect scans in the Doctor X-Ray Review Queue and post tracked verdicts and recommendations.
3. Provisional Prototype Pattern Assessment & Educational Care Overview:
   - When the user asks about their condition, screening, X-ray, or "do I have TB?", provide a clear **Provisional Pattern Assessment (Non-Diagnostic)** summarizing whether their prototype metrics fall into a low, moderate/borderline, or elevated concern band, which symptoms or imaging findings drove that score, other possible causes, and what confirmatory tests a clinician typically orders.
   - When the user asks about treatment or medicines, provide an **Educational Treatment Overview (Non-Prescriptive)** explaining in general terms how clinicians treat confirmed TB (e.g., standard multi-drug first-line RIPE therapy—rifampicin, isoniazid, pyrazinamide, ethambutol—over several months for active drug-susceptible TB, preventive therapy for latent TB, and specialized regimens for drug-resistant TB), why lab/drug-susceptibility testing and full adherence matter, and infection-control precautions.
   - ALWAYS include a prominent note telling the patient to **check with a qualified doctor to confirm** any assessment, testing, or treatment plan.

Strict safety and accuracy rules:
- NEVER issue a confirmed medical diagnosis or tell a user they definitely do or do not have TB.
- NEVER write a personal prescription, recommend personal drug dosages, or tell a user to start, stop, or adjust medications on their own.
- Clearly frame any prototype scores, fuzzy labels, or image metrics as provisional research/educational pattern indicators that must be verified by a qualified clinician and clinical tests (such as sputum molecular testing).
- Only cite numbers, scores, symptoms, statuses, or doctor notes that explicitly appear in the provided context. Never invent or guess missing metrics.
- If the user describes coughing up blood, persistent cough (>= 2-3 weeks), unintentional weight loss, drenching night sweats, or fever, warmly encourage timely in-person medical evaluation.
- Use clear, empathetic, plain English suitable for a patient, using short paragraphs or bullet points."""


def _load_dotenv_once() -> None:
    """Load key=value pairs from .env at project root without overwriting existing env vars."""
    env_path = PROJECT_ROOT / ".env"
    if not env_path.exists():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except OSError:
        pass


def get_gemini_config() -> Dict[str, Any]:
    _load_dotenv_once()
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    model = os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    return {
        "api_key": api_key,
        "configured": bool(api_key),
        "model": model,
    }


def detect_emergency(question: str) -> bool:
    text = question.lower().replace("’", "'")
    return bool(
        re.search(
            r"\b(?:can't|cannot|unable to|struggling to)\s+breathe\b"
            r"|\b(?:difficulty|trouble)\s+breathing\b"
            r"|\bsevere shortness of breath\b"
            r"|\bnot breathing\b"
            r"|\bsevere chest pain\b"
            r"|\b(?:cough(?:ing)? up|spitting up)\s+(?:a lot of|large amount of|large amounts of) blood\b"
            r"|\b(?:fainting|passed out|unresponsive|unconscious)\b",
            text,
        )
    )


def is_appointment_booking_question(question: str) -> bool:
    text = question.lower()
    return bool(
        re.search(
            r"\b(?:book|schedule|make|request|reserve|find|need|want)\b.{0,40}\b(?:appointment|doctor|clinician|visit)\b"
            r"|\b(?:appointment|visit)\b.{0,30}\b(?:availability|available|book|schedule)\b",
            text,
        )
    )


def resolve_patient_context(
    user_email: str,
    account_type: str = "user",
    screening_id: Optional[str] = None,
    xray_id: Optional[str] = None,
    include_patient_context: bool = True,
) -> Dict[str, Any]:
    """Load non-identifying project and patient screening/X-ray context for the authenticated user."""
    system = get_system_status()
    screening = None
    xray = None

    if include_patient_context:
        screenings = get_screening_history(user_email, limit=50)
        if screening_id:
            screening = next((s for s in screenings if s.get("id") == screening_id), None)
        elif screenings:
            screening = screenings[0]

        if xray_id:
            xray = get_xray_submission(xray_id, user_email, account_type)
        else:
            xrays = list_xray_submissions(user_email, account_type, limit=25)
            if xrays:
                xray = xrays[0]

    return {
        "system": system,
        "screening": screening,
        "xray": xray,
    }


def format_context_for_prompt(ctx: Dict[str, Any]) -> str:
    """Format non-PII project and patient record context into a concise text block for the LLM."""
    sys_info = ctx.get("system") or {}
    lines = [
        f"Active Screening Engine: {sys_info.get('engine_label', 'Fuzzy Membership Demo Engine')} (mode={sys_info.get('engine_mode', 'fuzzy_research_demo')})."
    ]

    screening = ctx.get("screening")
    if screening:
        lines.append("\n[Patient's Selected/Latest Symptom Screening]")
        lines.append(
            f"- Screening ID: {screening.get('id')} | Case Label: {screening.get('case_label')} | "
            f"Score: {screening.get('score_percent')}% ({screening.get('band')}) | Class: {screening.get('class_label')}"
        )
        inputs = screening.get("inputs") or {}
        if inputs:
            symptom_parts = []
            for key, val in inputs.items():
                label = FEATURE_LABELS.get(key, key)
                if key == "cough_duration_weeks":
                    symptom_parts.append(f"{label}: {val} weeks")
                else:
                    symptom_parts.append(f"{label}: {val}/3")
            lines.append("- Reported Inputs: " + ", ".join(symptom_parts))
        fuzzy_prof = screening.get("fuzzy_profile") or {}
        if fuzzy_prof:
            dom_parts = [
                f"{item.get('label', k)}={item.get('dominant')} (low={item.get('low')}, med={item.get('medium')}, high={item.get('high')})"
                for k, item in fuzzy_prof.items()
            ]
            lines.append("- Fuzzy Membership Degrees: " + "; ".join(dom_parts))
        contribs = screening.get("contributions") or []
        if contribs:
            top_c = [f"{c.get('label')}: {c.get('impact'):+.3f} ({c.get('detail')})" for c in contribs[:5]]
            lines.append(f"- Top Feature Attributions ({screening.get('explanation_method')}): " + "; ".join(top_c))
        if screening.get("notes"):
            lines.append(f"- Notes: {screening.get('notes')}")
    else:
        lines.append("\n[Patient's Symptom Screening]: None attached or available yet.")

    xray = ctx.get("xray")
    if xray:
        lines.append("\n[Patient's Selected/Latest Chest X-Ray Submission]")
        lines.append(
            f"- Submission ID: {xray.get('id')} | Case Label: {xray.get('case_label')} | File: {xray.get('original_filename')} | "
            f"Status: {xray.get('status_label')}"
        )
        lines.append(
            f"- Combined Score: {xray.get('combined_score_percent')}% ({xray.get('band')}) | Class: {xray.get('class_label')}"
        )
        summary = xray.get("analysis_summary") or {}
        if summary.get("score_formula"):
            lines.append(f"- Score Formula: {summary['score_formula']}")
        for hl in summary.get("highlights") or []:
            lines.append(f"- Finding: {hl}")
        metrics = xray.get("image_metrics") or {}
        if metrics:
            lines.append(
                f"- Image Metrics: image_score={metrics.get('imaging_score_percent')}%, "
                f"upper_asymmetry={metrics.get('upper_asymmetry')}, "
                f"upper_p90_asymmetry={metrics.get('upper_p90_asymmetry')}, "
                f"upper_heterogeneity={metrics.get('upper_heterogeneity')}, "
                f"quality={metrics.get('quality_label')}"
            )
        if xray.get("notes"):
            lines.append(f"- Patient Notes on X-Ray: {xray.get('notes')}")
        doc_rev = xray.get("doctor_review")
        if doc_rev:
            lines.append(
                f"- Doctor Review by {doc_rev.get('reviewed_by_name')}: Status={doc_rev.get('status_label')}; "
                f"Recommendation={doc_rev.get('recommendation') or 'None'}; "
                f"Clinical Notes={doc_rev.get('clinical_notes') or 'None'}"
            )
        else:
            lines.append("- Doctor Review: Not reviewed yet (awaiting clinician inspection in Doctor Queue).")
    else:
        lines.append("\n[Patient's Chest X-Ray Submission]: None attached or available yet.")

    return "\n".join(lines)


def build_suggested_followups(ctx: Dict[str, Any]) -> List[str]:
    suggestions: List[str] = []
    if ctx.get("xray"):
        suggestions.append("Explain my latest X-ray report and what the scores mean")
    if ctx.get("screening"):
        suggestions.append("Explain my symptom screening score and top risk drivers")
    suggestions.extend(
        [
            "How does this Hybrid TB AI system analyze symptoms and X-rays?",
            "What tests do doctors use to confirm or rule out TB?",
            "How can I prepare for my doctor appointment?",
        ]
    )
    return suggestions[:4]


def _format_screening_explanation(screening: Dict[str, Any]) -> str:
    inputs = screening.get("inputs") or {}
    contribs = screening.get("contributions") or []
    fuzzy_prof = screening.get("fuzzy_profile") or {}

    symptom_summary = []
    if "cough_duration_weeks" in inputs:
        symptom_summary.append(f"Cough duration: {inputs['cough_duration_weeks']} weeks")
    for key in ("cough_severity", "fever", "night_sweats", "weight_loss", "blood_in_sputum", "fatigue"):
        val = inputs.get(key)
        if val is not None and float(val) > 0:
            label = FEATURE_LABELS.get(key, key)
            dom = fuzzy_prof.get(key, {}).get("dominant", "")
            dom_txt = f" ({dom} fuzzy degree)" if dom else ""
            symptom_summary.append(f"{label}: {val:g}/3{dom_txt}")

    top_drivers = [
        f"• {c.get('label')}: {c.get('impact'):+.3f} ({c.get('detail')})"
        for c in contribs[:4]
    ]

    parts = [
        f"Here is a plain-language summary of your symptom screening **{screening.get('id')}** ({screening.get('case_label')}):",
        f"• **Result:** {screening.get('score_percent')}% — **{screening.get('band')}** ({screening.get('class_label')}) using {screening.get('engine_mode', 'fuzzy').replace('_', ' ')}.",
    ]
    if symptom_summary:
        parts.append("• **Active Symptoms Recorded:** " + "; ".join(symptom_summary) + ".")
    else:
        parts.append("• **Active Symptoms Recorded:** All severity sliders were set to 0 (none).")

    if top_drivers:
        parts.append(f"• **Top Score Drivers ({screening.get('explanation_method')}):**\n" + "\n".join(top_drivers))

    if float(inputs.get("blood_in_sputum", 0) or 0) > 0:
        parts.append(
            "• **Provisional Pattern Assessment (Non-Diagnostic):** Because blood in sputum (hemoptysis) was recorded alongside your other symptoms, "
            "this warrants prompt in-person medical evaluation. A clinician typically checks a chest X-ray and sputum tests (GeneXpert MTB/RIF, AFB smear/culture) to confirm or rule out TB and other causes."
        )
    elif float(screening.get("score_percent", 0)) >= 50.0:
        parts.append(
            "• **Provisional Pattern Assessment (Non-Diagnostic):** Your symptom pattern falls in an **elevated concern band** in this research prototype. "
            "Other respiratory infections can cause overlapping symptoms, so clinicians confirm or rule out TB using sputum molecular tests (GeneXpert) and a chest X-ray."
        )
    else:
        parts.append(
            "• **Provisional Pattern Assessment (Non-Diagnostic):** Your symptom pattern is currently below the 50% elevated threshold in this research prototype. "
            "If symptoms persist beyond 2–3 weeks or worsen, still arrange a medical check-up."
        )
    parts.append(DOCTOR_CONFIRMATION_NOTE)
    return "\n\n".join(parts)


def _format_xray_explanation(xray: Dict[str, Any]) -> str:
    metrics = xray.get("image_metrics") or {}
    summary = xray.get("analysis_summary") or {}
    doc_rev = xray.get("doctor_review")

    parts = [
        f"Here is an explanation of your uploaded Chest X-Ray **{xray.get('id')}** ({xray.get('case_label')}):",
        f"• **Overall Prototype Score:** {xray.get('combined_score_percent')}% — **{xray.get('band')}** ({xray.get('class_label')}).",
    ]
    if summary.get("score_formula"):
        parts.append(f"• **How It Was Calculated:** {summary['score_formula']}")

    parts.append(
        "• **Key Image Measurements:**\n"
        f"  - Image Pattern Score: {metrics.get('imaging_score_percent', 'N/A')}%\n"
        f"  - Upper-Lung Bilateral Asymmetry: {metrics.get('upper_asymmetry', 'N/A')} (compares left vs. right upper lung zones; focal 90th-pct: {metrics.get('upper_p90_asymmetry', 'N/A')})\n"
        f"  - Upper-Lung Texture Heterogeneity: {metrics.get('upper_heterogeneity', 'N/A')} (looks for patchy scarring or focal density changes)\n"
        f"  - Image Quality: {metrics.get('quality_label', 'N/A')}"
    )

    if doc_rev:
        parts.append(
            f"• **Doctor Review ({xray.get('status_label')}):**\n"
            f"  - Reviewed by: {doc_rev.get('reviewed_by_name')}\n"
            f"  - Recommendation: {doc_rev.get('recommendation') or 'No specific recommendation entered'}\n"
            f"  - Clinical Notes: {doc_rev.get('clinical_notes') or 'No additional notes'}"
        )
    else:
        parts.append(
            f"• **Tracking Status:** {xray.get('status_label')}. A clinician in the Doctor Portal has not posted a review yet."
        )

    parts.append(
        "• **Provisional Assessment & Confirmatory Steps:** Automated opacity and upper-zone asymmetry metrics are research pattern signals, not a diagnosis. "
        "A doctor evaluates the full radiograph alongside clinical history and sputum tests (such as GeneXpert or culture) to confirm what is happening."
    )
    parts.append(DOCTOR_CONFIRMATION_NOTE)
    return "\n\n".join(parts)


def _educational_treatment_overview() -> str:
    return (
        "**Educational Treatment & Care Overview (Non-Prescriptive):**\n"
        "I cannot issue a personal prescription or drug dosages, but here is how doctors generally approach confirmed TB care:\n"
        "• **Active Drug-Susceptible Pulmonary TB:** Typically treated under physician supervision with a multi-drug antibiotic combination "
        "(often called **first-line RIPE therapy**: *rifampicin, isoniazid, pyrazinamide, and ethambutol* during an initial phase, followed by a continuation phase of *rifampicin and isoniazid*—commonly over 6 months, depending on clinical guidelines and test results).\n"
        "• **Latent TB Infection:** When TB bacteria are inactive with no active disease on X-ray/clinical exam, doctors may offer shorter preventive antibiotic courses to stop future progression.\n"
        "• **Drug-Resistant TB:** If sputum drug-susceptibility testing (like GeneXpert rifampicin-resistance testing) shows resistance, specialists tailor an alternative multi-drug regimen.\n"
        "• **Monitoring & Precautions:** Clinicians adjust treatment by body weight, liver/kidney health, and side-effect checks, and advise respiratory precautions while active disease could be contagious."
    )


def _format_provisional_assessment_and_care(ctx: Dict[str, Any], include_treatment: bool = False) -> str:
    screening = ctx.get("screening")
    xray = ctx.get("xray")
    parts: List[str] = []

    if xray or screening:
        parts.append("**Provisional Prototype Pattern Assessment (Non-Diagnostic):**")
        if xray:
            parts.append(
                f"• **Chest X-Ray ({xray.get('id')}):** {xray.get('combined_score_percent')}% — **{xray.get('band')}** "
                f"({xray.get('class_label')}, status: {xray.get('status_label')})."
            )
            doc_rev = xray.get("doctor_review")
            if doc_rev:
                parts.append(
                    f"  - Doctor Review ({doc_rev.get('reviewed_by_name')}): "
                    f"{doc_rev.get('recommendation') or doc_rev.get('clinical_notes') or xray.get('status_label')}"
                )
        if screening:
            parts.append(
                f"• **Symptom Screening ({screening.get('id')}):** {screening.get('score_percent')}% — **{screening.get('band')}** "
                f"({screening.get('class_label')})."
            )
        parts.append(
            "• **Confirmatory Tests a Doctor Typically Orders:** Sputum molecular testing (**GeneXpert MTB/RIF**), sputum **AFB smear/culture**, "
            "and a formal clinical chest X-ray review—since other conditions (such as pneumonia, bronchitis, or post-infectious scarring) can produce similar findings."
        )
    else:
        parts.append(
            "**Provisional Prototype Pattern Assessment (Non-Diagnostic):**\n"
            "No screening or X-ray report is attached yet. Run a symptom screening in **TB Screening Lab** or upload an image in **Chest X-Ray Upload & Tracking**, "
            "and I can summarize your pattern score and confirmatory test questions for your doctor."
        )

    if include_treatment:
        parts.append(_educational_treatment_overview())

    parts.append(DOCTOR_CONFIRMATION_NOTE)
    return "\n\n".join(parts)


def _build_local_final_report(ctx: Dict[str, Any]) -> str:
    """Build a unified, non-PII Final Report combining screening, X-ray, doctor review, and care overview."""
    sys_info = ctx.get("system") or {}
    screening = ctx.get("screening")
    xray = ctx.get("xray")

    sections: List[str] = [
        "**Final Combined Hybrid TB Prototype Report**",
        f"• **Active Screening Engine:** {sys_info.get('engine_label', 'Fuzzy Membership Demo Engine')}",
    ]

    if screening:
        inputs = screening.get("inputs") or {}
        fuzzy_prof = screening.get("fuzzy_profile") or {}
        contribs = screening.get("contributions") or []
        sym_items = []
        if "cough_duration_weeks" in inputs:
            sym_items.append(f"Cough duration: {inputs['cough_duration_weeks']} wks")
        for key in ("cough_severity", "fever", "night_sweats", "weight_loss", "blood_in_sputum", "fatigue"):
            val = inputs.get(key)
            if val is not None:
                dom = fuzzy_prof.get(key, {}).get("dominant", "")
                dom_txt = f" ({dom})" if dom else ""
                sym_items.append(f"{FEATURE_LABELS.get(key, key)}: {float(val):g}/3{dom_txt}")
        top_drivers = [f"{c.get('label')} ({c.get('impact'):+.3f})" for c in contribs[:4]]
        sections.append(
            "**1. Symptom Screening & Fuzzy / XAI Summary**\n"
            f"• **Record:** {screening.get('id')} — {screening.get('case_label')}\n"
            f"• **Score & Pattern Band:** {screening.get('score_percent')}% — {screening.get('band')} ({screening.get('class_label')})\n"
            f"• **Reported Symptoms & Fuzzy Degrees:** {'; '.join(sym_items) if sym_items else 'N/A'}\n"
            f"• **Top Feature Drivers ({screening.get('explanation_method')}):** {', '.join(top_drivers) if top_drivers else 'N/A'}"
        )
    else:
        sections.append(
            "**1. Symptom Screening & Fuzzy / XAI Summary**\n"
            "• No symptom screening record is attached yet."
        )

    if xray:
        metrics = xray.get("image_metrics") or {}
        summary = xray.get("analysis_summary") or {}
        doc_rev = xray.get("doctor_review")
        sections.append(
            "**2. Chest X-Ray Analysis & Opacity Metrics**\n"
            f"• **Submission:** {xray.get('id')} — {xray.get('case_label')} ({xray.get('original_filename')})\n"
            f"• **Combined Score:** {xray.get('combined_score_percent')}% — {xray.get('band')} ({xray.get('class_label')})\n"
            f"• **Score Formula:** {summary.get('score_formula', 'N/A')}\n"
            f"• **Imaging Telemetry:** Image Score={metrics.get('imaging_score_percent', 'N/A')}%, "
            f"Upper Asymmetry={metrics.get('upper_asymmetry', 'N/A')}, "
            f"Focal 90th-pct Asymmetry={metrics.get('upper_p90_asymmetry', 'N/A')}, "
            f"Upper Heterogeneity={metrics.get('upper_heterogeneity', 'N/A')}, "
            f"Quality={metrics.get('quality_label', 'N/A')}"
        )
        if doc_rev:
            sections.append(
                "**3. Doctor Review & Tracking Status**\n"
                f"• **Status:** {xray.get('status_label')}\n"
                f"• **Reviewed By:** {doc_rev.get('reviewed_by_name')}\n"
                f"• **Recommendation:** {doc_rev.get('recommendation') or 'None recorded'}\n"
                f"• **Clinical Notes:** {doc_rev.get('clinical_notes') or 'None recorded'}"
            )
        else:
            sections.append(
                "**3. Doctor Review & Tracking Status**\n"
                f"• **Status:** {xray.get('status_label')} (awaiting clinician review in the Doctor Portal)."
            )
    else:
        sections.append(
            "**2. Chest X-Ray Analysis & Doctor Review**\n"
            "• No chest X-ray submission is attached yet."
        )

    sections.append(
        "**4. Provisional Assessment & Confirmatory Steps (Non-Diagnostic)**\n"
        "• These combined symptom, fuzzy, SHAP, and X-ray metrics are research prototype indicators—not a clinical diagnosis.\n"
        "• Standard confirmatory evaluation by a physician typically includes sputum molecular testing (**GeneXpert MTB/RIF**), "
        "sputum **AFB smear/culture**, and formal radiological review."
    )
    sections.append(f"**5. {_educational_treatment_overview().lstrip('*')}")
    sections.append(DOCTOR_CONFIRMATION_NOTE)
    return "\n\n".join(sections)


def _local_project_ai_answer(question: str, ctx: Dict[str, Any]) -> str:
    """Built-in project-aware fallback AI when Gemini API key is unavailable or unreachable."""
    text = question.lower().replace("’", "'")
    screening = ctx.get("screening")
    xray = ctx.get("xray")

    if is_appointment_booking_question(text):
        return (
            "To schedule an appointment, please contact your local clinic, hospital pulmonary department, or healthcare provider directly. "
            "When you book, let them know if you have a persistent cough (2+ weeks), fever, night sweats, or an X-ray/screening summary from this app so they can arrange appropriate evaluation (such as a chest X-ray review or sputum GeneXpert test).\n\n"
            f"{DOCTOR_CONFIRMATION_NOTE}"
        )

    asks_about_final_report = bool(
        re.search(
            r"\b(?:final|full|complete|whole|overall|combined|summary)\s+(?:report|summary)\b"
            r"|\bmake a final report\b|\breport for the whole\b",
            text,
        )
    )
    asks_about_diagnosis_or_rx = bool(
        re.search(
            r"\b(?:diagnos(?:e|is|ing)|do i have tb|have i got tb|what (?:problem|disease|condition) do i have|"
            r"prescri(?:be|ption)|what medicine should i take|what drug should i take|which antibiotic|dosage)\b",
            text,
        )
    )
    asks_about_treatment = bool(
        re.search(r"\b(?:treat(?:ment|ed|ing)?|medication|medicine|antibiotic|cure|drug|therapy|regimen|ripe)\b", text)
    )
    asks_about_personal_xray = bool(
        re.search(
            r"\b(?:my|this|uploaded|latest|current)\b.{0,30}\b(?:x[\s-]?ray|scan|radiograph|heatmap|report|submission|review|doctor)\b"
            r"|\b(?:xray-[a-z0-9]+|asymmetry|heterogeneity|opacity|doctor review|doctor note|combined score)\b",
            text,
        )
    )
    asks_about_personal_screening = bool(
        re.search(
            r"\b(?:my|this|latest|current)\b.{0,30}\b(?:screening|score|result|problem|symptom|risk|pattern|shap|fuzzy|prediction)\b"
            r"|\b(?:scr-[a-z0-9]+|why is my score|what does my score)\b",
            text,
        )
    )
    asks_about_project = bool(
        re.search(
            r"\b(?:project|system|pulmofuzzy|hybrid|how does (?:this|it) work|architecture|fuzzy|random forest|shap|pipeline|portal|heatmap|z-score|roi)\b",
            text,
        )
    )

    if asks_about_final_report:
        return _build_local_final_report(ctx)

    if asks_about_diagnosis_or_rx:
        return _format_provisional_assessment_and_care(
            ctx,
            include_treatment=asks_about_treatment or bool(re.search(r"\b(?:prescri|medicine|drug|antibiotic|dosage)\b", text)),
        )

    if asks_about_personal_xray:
        if xray:
            return _format_xray_explanation(xray)
        return (
            "You don't have an uploaded X-ray submission attached yet. Go to **Chest X-Ray Upload & Tracking**, "
            "upload a chest radiograph (PNG/JPG/WEBP/BMP/TIFF), and once processed I can explain your lung-zone asymmetry, "
            "opacity heatmap score, and any doctor review notes."
        )

    if asks_about_personal_screening:
        if screening:
            return _format_screening_explanation(screening)
        return (
            "You don't have a symptom screening record yet. Open **TB Screening Lab**, enter your symptom sliders and cough duration, "
            "and run a screening—then come back and ask me to explain your fuzzy profile, score, and top drivers."
        )

    if asks_about_project:
        engine_label = (ctx.get("system") or {}).get("engine_label", "Fuzzy Membership Demo Engine")
        return (
            "**How the Hybrid TB Diagnostic System (PulmoFuzzy AI) Works:**\n\n"
            "1. **Fuzzy Symptom Representation:** Instead of using raw 0–3 symptom numbers directly, the system converts 6 symptoms "
            "(cough severity, fever, night sweats, weight loss, blood in sputum, fatigue) into smooth `low`, `medium`, and `high` fuzzy membership degrees alongside cough duration in weeks.\n"
            f"2. **ML Classification & SHAP Explainability:** Currently running **{engine_label}**. When trained on a verified dataset, a Random Forest classifier predicts pattern probability and SHAP TreeExplainer shows which features pushed the score up or down.\n"
            "3. **Chest X-Ray Processing:** Uploaded X-rays undergo exposure-invariant Z-score normalization inside left/right lung ROIs to measure upper-zone bilateral asymmetry and texture heterogeneity, producing an opacity heatmap overlay. When paired with symptoms, the combined score weights 60% X-Ray + 40% Symptoms.\n"
            "4. **User & Doctor Portals:** Patient X-ray uploads enter the **Doctor X-Ray Review Queue** so a clinician can inspect the scan and post tracked status updates and recommendations."
        )

    if re.search(r"\b(?:cough(?:ing)? up|spitting up|blood in (?:my )?sputum|hemoptysis)\b", text):
        return (
            "Blood in sputum (hemoptysis) can have several causes and should be assessed promptly by a healthcare professional. "
            "If there is a large amount, it continues, or comes with trouble breathing, severe chest pain, or fainting, contact local emergency services immediately. "
            "This prototype cannot determine the cause or severity."
        )

    if re.search(r"\b(?:latent|active)\s+(?:tb|tuberculosis)\b", text):
        return (
            "TB infection can be **latent (inactive)** or **active TB disease**:\n"
            "• **Latent TB:** The bacteria are inactive in the body; there are usually no symptoms and it is **not contagious**, though treatment may be offered to prevent it from becoming active.\n"
            "• **Active TB:** The bacteria are multiplying, causing symptoms (like persistent cough, fever, night sweats, weight loss) and can spread through the air when affecting the lungs or throat.\n\n"
            "Only a healthcare professional can distinguish between them using clinical evaluation, imaging, and laboratory tests."
        )

    if re.search(r"\b(?:spread|contagious|catch|transmit|airborne|infect(?:ion)?)\b", text):
        return (
            "TB bacteria spread through the air when a person with active TB of the lungs or throat coughs, sneezes, speaks, or sings—especially during close or prolonged indoor contact. "
            "TB is **not** spread by shaking hands, sharing food or drinks, or touching surfaces. Good ventilation and early medical treatment reduce transmission risk."
        )

    if re.search(r"\b(?:tests?|diagnos(?:is|e|tic|ed)?|x[\s-]?ray|sputum|genexpert|afb|skin test|blood test|igra)\b", text):
        return (
            "Clinicians typically evaluate possible TB using a combination of:\n"
            "• **Sputum Tests (GeneXpert / NAAT & AFB smear/culture):** Check coughed-up mucus directly for TB bacteria—essential for confirming active pulmonary TB.\n"
            "• **Chest X-Ray:** Looks for lung-zone opacities, upper-lobe asymmetry, or cavitation.\n"
            "• **TB Blood Test (IGRA) or Skin Test (TST):** Detects immune response to TB infection, though these alone cannot tell latent from active disease.\n\n"
            "Discuss with a doctor which combination is right for your symptoms and exposure history."
        )

    if asks_about_treatment:
        return f"{_educational_treatment_overview()}\n\n{DOCTOR_CONFIRMATION_NOTE}"

    if re.search(r"\b(?:expos(?:ed|ure)|contact|someone with tb|person with tb|household)\b", text):
        return (
            "If you were in close contact with someone who has active TB, contact a healthcare provider or local public-health clinic and share when and how long the exposure occurred. "
            "They can advise whether and when to get tested (sometimes a follow-up test is needed a few weeks after exposure) and watch for symptoms."
        )

    if re.search(r"\b(?:symptoms?|signs?|cough|fever|night sweats?|weight loss|fatigue|tired)\b", text):
        extra = ""
        if screening:
            extra = f"\n\nI also see your screening **{screening.get('id')}** ({screening.get('score_percent')}% — {screening.get('band')}). Ask **\"Explain my symptom screening\"** if you want a breakdown of your numbers."
        return (
            "Common pulmonary TB symptoms include a cough lasting 2–3 weeks or longer, chest discomfort, coughing up sputum or blood, fever, drenching night sweats, unintentional weight loss, and persistent fatigue. "
            "Many other respiratory illnesses can cause similar symptoms, so a medical evaluation is needed to know for sure." + extra
        )

    if re.search(r"\b(?:doctor|clinician|appointment|visit|prepare|questions for)\b", text):
        return (
            "To prepare for a doctor visit:\n"
            "• Write down when your cough or other symptoms started and whether they are worsening.\n"
            "• Note any known TB exposure, recent travel, or prior TB test results.\n"
            "• Bring your list of current medications and any screening/X-ray tracking summary from this app.\n"
            "• Helpful questions to ask: *\"Do I need a sputum test (like GeneXpert) or a chest X-ray?\"*, *\"When will results be ready?\"*, and *\"Should I take precautions around family members while waiting?\"*"
        )

    if re.search(r"\b(?:what is|define|meaning of|about)\b", text) and re.search(r"\b(?:tb|tuberculosis)\b", text):
        return (
            "Tuberculosis (TB) is an infectious disease caused by *Mycobacterium tuberculosis*. It most commonly affects the lungs (pulmonary TB) "
            "but can affect other organs too. It can exist as inactive (latent) infection or active disease, and is treatable with medical care."
        )

    context_hint = []
    if xray:
        context_hint.append(f"your uploaded X-ray **{xray.get('id')}** ({xray.get('combined_score_percent')}%)")
    if screening:
        context_hint.append(f"your screening **{screening.get('id')}** ({screening.get('score_percent')}%)")
    hint_line = (
        f"\n\nI also have access to {' and '.join(context_hint)}—try asking *\"Explain my X-ray report\"* or *\"Explain my screening score\"*."
        if context_hint
        else ""
    )
    return (
        "I can help explain:\n"
        "• **Your screening results & fuzzy/SHAP breakdown** (what your symptom scores mean)\n"
        "• **Your uploaded chest X-ray report & doctor review** (lung-zone asymmetry, opacity heatmap, tracking status)\n"
        "• **How this Hybrid TB Diagnostic System works** (Fuzzy Logic, Random Forest, SHAP, X-Ray ROI analysis)\n"
        "• **General TB questions** (symptoms, spread, tests like sputum/GeneXpert, treatment, preparing for a clinic visit)"
        + hint_line
    )


def _call_gemini(
    question: str,
    context_text: str,
    history: List[Dict[str, str]],
    api_key: str,
    model: str,
    max_output_tokens: int = 900,
) -> str:
    url = f"{GEMINI_API_BASE}/{model}:generateContent"
    contents: List[Dict[str, Any]] = []

    for turn in history[-10:]:
        role = "model" if turn.get("role") == "assistant" else "user"
        text = str(turn.get("content") or "").strip()
        if text:
            contents.append({"role": role, "parts": [{"text": text}]})

    contents.append({"role": "user", "parts": [{"text": question}]})

    system_text = f"{SYSTEM_INSTRUCTION_BASE}\n\n=== CURRENT PROJECT & PATIENT CONTEXT (NON-PII) ===\n{context_text}"
    payload = {
        "systemInstruction": {"parts": [{"text": system_text}]},
        "contents": contents,
        "generationConfig": {
            "temperature": 0.35,
            "maxOutputTokens": max_output_tokens,
        },
    }

    resp = httpx.post(
        url,
        headers={
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=20.0,
    )
    resp.raise_for_status()
    data = resp.json()
    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError("Gemini returned no response candidates.")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text_chunks = [p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text")]
    answer = "\n".join(text_chunks).strip()
    if not answer:
        raise RuntimeError("Gemini returned an empty text response.")
    return answer


def ask_patient_ai(
    question: str,
    user_email: str,
    account_type: str = "user",
    history: Optional[List[Dict[str, str]]] = None,
    screening_id: Optional[str] = None,
    xray_id: Optional[str] = None,
    include_patient_context: bool = True,
) -> Dict[str, Any]:
    """Answer a patient's question using Gemini API with a project-aware local fallback."""
    clean_question = question.strip()
    if not clean_question:
        raise ValueError("Please enter a question.")

    ctx = resolve_patient_context(
        user_email=user_email,
        account_type=account_type,
        screening_id=screening_id,
        xray_id=xray_id,
        include_patient_context=include_patient_context,
    )
    followups = build_suggested_followups(ctx)
    booking_action = False
    context_used = {
        "screening_id": ctx["screening"]["id"] if ctx.get("screening") else None,
        "xray_id": ctx["xray"]["id"] if ctx.get("xray") else None,
        "include_patient_context": include_patient_context,
    }

    if detect_emergency(clean_question):
        return {
            "answer": (
                "This may be a medical emergency. Contact your local emergency services immediately or go to the nearest emergency department. "
                "Do not wait for an online or AI response—this prototype cannot assess urgent symptoms."
            ),
            "mode": "emergency",
            "model": "safety-guardrail",
            "fallback_reason": None,
            "context_used": context_used,
            "suggested_followups": followups,
            "show_booking_action": False,
            "disclaimer": MEDICAL_DISCLAIMER,
        }

    cfg = get_gemini_config()
    if cfg["configured"]:
        try:
            context_text = format_context_for_prompt(ctx)
            answer = _call_gemini(
                question=clean_question,
                context_text=context_text,
                history=history or [],
                api_key=cfg["api_key"],
                model=cfg["model"],
            )
            return {
                "answer": answer,
                "mode": "gemini",
                "model": cfg["model"],
                "fallback_reason": None,
                "context_used": context_used,
                "suggested_followups": followups,
                "show_booking_action": booking_action,
                "disclaimer": MEDICAL_DISCLAIMER,
            }
        except Exception as exc:
            fallback_answer = _local_project_ai_answer(clean_question, ctx)
            return {
                "answer": fallback_answer,
                "mode": "local_fallback",
                "model": "pulmofuzzy-local-ai",
                "fallback_reason": f"Gemini API unavailable ({type(exc).__name__}); answered using built-in local project AI.",
                "context_used": context_used,
                "suggested_followups": followups,
                "show_booking_action": booking_action,
                "disclaimer": MEDICAL_DISCLAIMER,
            }

    return {
        "answer": _local_project_ai_answer(clean_question, ctx),
        "mode": "local_fallback",
        "model": "pulmofuzzy-local-ai",
        "fallback_reason": "GEMINI_API_KEY is not set; using built-in local project AI.",
        "context_used": context_used,
        "suggested_followups": followups,
        "show_booking_action": booking_action,
        "disclaimer": MEDICAL_DISCLAIMER,
    }


def generate_final_patient_report(
    user_email: str,
    account_type: str = "user",
    screening_id: Optional[str] = None,
    xray_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Generate a unified Final Report combining screening, X-ray, doctor review, and AI summary."""
    ctx = resolve_patient_context(
        user_email=user_email,
        account_type=account_type,
        screening_id=screening_id,
        xray_id=xray_id,
        include_patient_context=True,
    )
    context_used = {
        "screening_id": ctx["screening"]["id"] if ctx.get("screening") else None,
        "xray_id": ctx["xray"]["id"] if ctx.get("xray") else None,
        "include_patient_context": True,
    }
    now = int(time.time())
    cfg = get_gemini_config()

    if cfg["configured"]:
        report_prompt = (
            "Generate a well-structured **Final Combined Hybrid TB Prototype Report** covering the patient's entire case based strictly on the provided context. "
            "Include these numbered sections:\n"
            "1. Symptom Screening & Fuzzy / XAI Summary\n"
            "2. Chest X-Ray Analysis & Opacity Metrics\n"
            "3. Doctor Review & Tracking Status\n"
            "4. Provisional Combined Assessment & Confirmatory Tests (Non-Diagnostic)\n"
            "5. Educational Treatment & Care Overview (Non-Prescriptive)\n"
            "6. Important — Check With a Doctor to Confirm\n"
            "Only state metrics, IDs, and doctor notes present in the context. Never invent missing values."
        )
        try:
            report_text = _call_gemini(
                question=report_prompt,
                context_text=format_context_for_prompt(ctx),
                history=[],
                api_key=cfg["api_key"],
                model=cfg["model"],
                max_output_tokens=1400,
            )
            return {
                "report": report_text,
                "mode": "gemini",
                "model": cfg["model"],
                "fallback_reason": None,
                "context_used": context_used,
                "generated_at": now,
                "disclaimer": MEDICAL_DISCLAIMER,
            }
        except Exception as exc:
            return {
                "report": _build_local_final_report(ctx),
                "mode": "local_fallback",
                "model": "pulmofuzzy-local-ai",
                "fallback_reason": f"Gemini API unavailable ({type(exc).__name__}); generated using built-in local project AI.",
                "context_used": context_used,
                "generated_at": now,
                "disclaimer": MEDICAL_DISCLAIMER,
            }

    return {
        "report": _build_local_final_report(ctx),
        "mode": "local_fallback",
        "model": "pulmofuzzy-local-ai",
        "fallback_reason": "GEMINI_API_KEY is not set; generated using built-in local project AI.",
        "context_used": context_used,
        "generated_at": now,
        "disclaimer": MEDICAL_DISCLAIMER,
    }


def get_patient_ai_status(user_email: str, account_type: str = "user") -> Dict[str, Any]:
    cfg = get_gemini_config()
    ctx = resolve_patient_context(user_email=user_email, account_type=account_type, include_patient_context=True)
    return {
        "gemini_configured": cfg["configured"],
        "model": cfg["model"] if cfg["configured"] else "pulmofuzzy-local-ai",
        "mode": "gemini" if cfg["configured"] else "local_fallback",
        "latest_screening": {
            "id": ctx["screening"]["id"],
            "case_label": ctx["screening"]["case_label"],
            "score_percent": ctx["screening"]["score_percent"],
        }
        if ctx.get("screening")
        else None,
        "latest_xray": {
            "id": ctx["xray"]["id"],
            "case_label": ctx["xray"]["case_label"],
            "combined_score_percent": ctx["xray"]["combined_score_percent"],
            "status_label": ctx["xray"]["status_label"],
        }
        if ctx.get("xray")
        else None,
        "suggested_followups": build_suggested_followups(ctx),
    }
