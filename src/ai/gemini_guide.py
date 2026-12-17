import base64
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from google import genai

from config import PROJECT_ROOT, XRAY_UPLOAD_DIR

GEMINI_MODEL = "gemini-4-hydrogen"
ENV_FILE = PROJECT_ROOT / ".env"

PATIENT_GUIDE_SYSTEM_INSTRUCTION = """You are the PulmoFuzzy AI Patient Q&A Guide & Chest X-Ray Report Explainer.
Your role is to help patients and researchers understand tuberculosis (TB) concepts, chest X-ray screening outputs, lung-zone image metrics, and how to prepare for a doctor visit.

Guidelines you MUST follow:
1. Ground every scan explanation in the attached chest X-ray image(s), the processed lung ROI & opacity heatmap overlay, and the exact telemetry provided in the Scan Context. Never invent measurements or claim a definitive medical diagnosis.
2. When explaining an X-ray scan, describe in clear, accessible language:
   - What the TB Pattern Score (%) and classification band mean relative to the 50% prototype cutoff.
   - Visual observations from the original chest radiograph and the processed lung ROI / heatmap overlay (e.g., upper-zone vs lower-zone clarity, asymmetry between left and right lungs, focal opacities, scarring/cavitary regions if visible).
   - How the computed metrics (upper-lung asymmetry, texture heterogeneity, gradient density, image quality) relate to the visual image.
   - Any attached symptom screening values or Doctor Review notes if present.
3. Keep answers empathetic, clear, concise, and well-structured using clean bullet points or short sections.
4. Safety boundary (always uphold):
   - Clearly remind the user that PulmoFuzzy AI is an educational & research prototype, NOT a clinical diagnosis.
   - Confirming or ruling out TB requires a qualified clinician and microbiological/laboratory tests (such as sputum molecular testing / GeneXpert or culture).
   - If the user mentions urgent symptoms (severe trouble breathing, severe chest pain, fainting, coughing up large amounts of blood), instruct them to seek emergency medical care immediately.
"""


def get_gemini_api_key() -> Optional[str]:
    """Read GEMINI_API_KEY from environment or local gitignored .env file."""
    for env_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = os.environ.get(env_name, "").strip()
        if val:
            return val
    if ENV_FILE.exists():
        try:
            for raw_line in ENV_FILE.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                if key.strip() in {"GEMINI_API_KEY", "GOOGLE_API_KEY"}:
                    cleaned = val.strip().strip('"').strip("'")
                    if cleaned:
                        return cleaned
        except OSError:
            pass
    return None


def is_gemini_configured() -> bool:
    return bool(get_gemini_api_key())


def _build_scan_context_text(submission: Optional[Dict[str, Any]]) -> str:
    if not submission:
        return (
            "SCAN CONTEXT: No chest X-ray scan is currently uploaded or selected for this user. "
            "Answer general TB education questions clearly and remind them they can upload a chest X-ray "
            "in 'Upload Chest X-Ray' to get a personalized scan report."
        )

    m = submission.get("image_metrics") or {}
    sym = submission.get("symptom_screening")
    rev = submission.get("doctor_review")

    lines = [
        "=== ATTACHED PATIENT CHEST X-RAY SCAN CONTEXT ===",
        f"Submission ID: {submission.get('id')}",
        f"Case Label: {submission.get('case_label')}",
        f"Filename: {submission.get('original_filename')}",
        f"Combined TB Pattern Score: {submission.get('combined_score_percent')}% ({submission.get('class_label')} · {submission.get('band')})",
        f"X-Ray Image-Only Score: {m.get('imaging_score_percent')}% ({m.get('imaging_band')})",
        f"Tracking Status: {submission.get('status_label')}",
        f"Image Quality: {m.get('quality_label')} ({m.get('width')}x{m.get('height')} px, {m.get('format')}, contrast std {m.get('contrast_std')})",
        f"Upper-Lung Bilateral Asymmetry (z-norm): {m.get('upper_asymmetry')} (90th pct focal: {m.get('upper_p90_asymmetry')})",
        f"Upper-Lung Scarring/Texture Heterogeneity: {m.get('upper_heterogeneity')} (gradient density: {m.get('upper_edge_density')})",
        f"Overall Bilateral Asymmetry: {m.get('bilateral_asymmetry')} | Apical/Lower Ratio: {m.get('apical_ratio')}",
    ]
    if submission.get("notes"):
        lines.append(f"Patient Notes: {submission.get('notes')}")
    if m.get("findings"):
        lines.append("Automated Findings: " + " | ".join(m["findings"]))
    if sym:
        lines.append(
            f"Linked Symptom Screening: {sym.get('score_percent')}% ({sym.get('class_label')}) with inputs {sym.get('inputs')}"
        )
    if rev:
        lines.append(
            f"Doctor Review ({rev.get('reviewed_by_name')}): Status={rev.get('status_label')}; "
            f"Recommendation={rev.get('recommendation') or 'None'}; Notes={rev.get('clinical_notes') or 'None'}"
        )
    lines.append("Image 1 (if attached): Original uploaded chest radiograph.")
    lines.append("Image 2 (if attached): Processed lung-ROI contrast-enhanced radiograph with opacity/asymmetry heatmap overlay.")
    return "\n".join(lines)


def _build_image_blocks(submission: Optional[Dict[str, Any]], include_images: bool = True) -> List[Dict[str, Any]]:
    if not submission or not include_images:
        return []
    blocks: List[Dict[str, Any]] = []
    for key in ("original_image_name", "processed_image_name"):
        fname = submission.get(key)
        if not fname:
            continue
        path: Path = XRAY_UPLOAD_DIR / fname
        if path.exists():
            raw = path.read_bytes()
            blocks.append(
                {
                    "type": "image",
                    "data": base64.b64encode(raw).decode("utf-8"),
                    "mime_type": "image/png",
                }
            )
    return blocks


def ask_gemini_patient_guide(
    question: str,
    submission: Optional[Dict[str, Any]] = None,
    previous_interaction_id: Optional[str] = None,
    include_images: bool = True,
) -> Dict[str, Any]:
    """Send a question to Gemini (gemini-4-hydrogen) grounded in the user's X-ray scan and metrics."""
    clean_q = (question or "").strip()
    if not clean_q:
        raise ValueError("Please enter a question.")

    api_key = get_gemini_api_key()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured. Add it to .env or environment variables.")

    client = genai.Client(api_key=api_key)
    context_text = _build_scan_context_text(submission)
    image_blocks = _build_image_blocks(submission, include_images=include_images)

    prompt_text = f"{context_text}\n\nUSER QUESTION: {clean_q}"
    input_blocks: List[Dict[str, Any]] = [{"type": "text", "text": prompt_text}, *image_blocks]

    kwargs: Dict[str, Any] = {
        "model": GEMINI_MODEL,
        "system_instruction": PATIENT_GUIDE_SYSTEM_INSTRUCTION,
        "input": input_blocks,
    }
    if previous_interaction_id:
        kwargs["previous_interaction_id"] = previous_interaction_id

    try:
        interaction = client.interactions.create(**kwargs)
    except Exception:
        if previous_interaction_id:
            # Retry as a fresh turn with full scan context if previous interaction expired
            kwargs.pop("previous_interaction_id", None)
            interaction = client.interactions.create(**kwargs)
        else:
            raise

    answer = (interaction.output_text or "").strip()
    if not answer:
        answer = "I could not generate a response for that input. Please try rephrasing your question."

    return {
        "answer": answer,
        "interaction_id": getattr(interaction, "id", None),
        "model": GEMINI_MODEL,
        "attached_scan_id": submission.get("id") if submission else None,
        "attached_scan_label": submission.get("case_label") if submission else None,
        "images_attached": len(image_blocks),
    }


def generate_xray_scan_report(submission: Dict[str, Any]) -> Dict[str, Any]:
    """Generate a comprehensive structured X-ray scan report using Gemini multimodal understanding."""
    report_prompt = (
        "Generate a thorough, easy-to-understand Pulmonary X-Ray Screening Report for the attached scan. "
        "Organize the report with these exact sections:\n"
        "1. **Scan Summary & TB Pattern Percentage** (state the exact percentage, classification band, and whether symptoms were included)\n"
        "2. **Visual Radiograph & Heatmap Findings** (describe what is visible in the original chest X-ray and what the highlighted lung-zone regions show)\n"
        "3. **Metric-by-Metric Explanation** (explain upper-lung asymmetry, texture heterogeneity, gradient density, and image quality in plain words)\n"
        "4. **Tracking & Doctor Review Status** (summarize current status and any doctor notes)\n"
        "5. **Recommended Questions for Your Doctor & Next Clinical Steps** (e.g., sputum molecular testing / clinical exam)\n"
        "6. **Important Research Disclaimer**"
    )
    res = ask_gemini_patient_guide(
        question=report_prompt,
        submission=submission,
        previous_interaction_id=None,
        include_images=True,
    )
    return {
        "report": res["answer"],
        "interaction_id": res["interaction_id"],
        "model": res["model"],
        "submission_id": submission.get("id"),
        "case_label": submission.get("case_label"),
        "score_percent": submission.get("combined_score_percent"),
        "class_label": submission.get("class_label"),
        "images_attached": res["images_attached"],
    }
