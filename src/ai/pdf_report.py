"""Generate clean clinical-research PDF reports for X-ray scans and Gemini AI analysis."""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from fpdf import FPDF

from config import XRAY_UPLOAD_DIR

_UNICODE_REPLACEMENTS = {
    "\u2014": "--",
    "\u2013": "-",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2022": "*",
    "\u00b7": "|",
    "\u2192": "->",
    "\u2190": "<-",
    "\u2265": ">=",
    "\u2264": "<=",
    "\u00b1": "+/-",
    "\u00d7": "x",
    "\u2713": "[OK]",
    "\u2714": "[OK]",
    "\u25b2": "[!]",
    "\u26a0": "[!]",
    "\u2726": "*",
    "\u2715": "x",
    "\u2026": "...",
    "\u00a0": " ",
}


def _pdf_safe(value: Any) -> str:
    """Convert arbitrary text to Latin-1-safe string for standard PDF core fonts."""
    text = str(value if value is not None else "")
    for src, dst in _UNICODE_REPLACEMENTS.items():
        text = text.replace(src, dst)
    # Strip any remaining non-latin-1 glyphs cleanly instead of crashing
    return text.encode("latin-1", errors="ignore").decode("latin-1")


def _fmt_epoch(epoch_sec: Optional[int]) -> str:
    if not epoch_sec:
        return "N/A"
    return dt.datetime.fromtimestamp(int(epoch_sec)).strftime("%Y-%m-%d %H:%M:%S")


def _strip_md_inline(text: str) -> str:
    cleaned = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    return _pdf_safe(cleaned.strip())


class _PulmoPDF(FPDF):
    def __init__(self, submission_id: str) -> None:
        super().__init__(orientation="P", unit="mm", format="A4")
        self.submission_id = _pdf_safe(submission_id)
        self.set_auto_page_break(auto=True, margin=18)

    def header(self) -> None:
        if self.page_no() == 1:
            return
        self.set_font("Helvetica", "B", 8.5)
        self.set_text_color(71, 85, 105)
        self.cell(0, 6, f"PulmoFuzzy AI | Pulmonary X-Ray & AI Report | {self.submission_id}", align="L")
        self.ln(5)
        self.set_draw_color(219, 228, 239)
        self.line(12, self.get_y(), 198, self.get_y())
        self.ln(4)

    def footer(self) -> None:
        self.set_y(-14)
        self.set_draw_color(219, 228, 239)
        self.line(12, self.get_y(), 198, self.get_y())
        self.ln(2)
        self.set_font("Helvetica", "", 7.5)
        self.set_text_color(100, 116, 139)
        self.cell(
            140,
            5,
            "Research & Educational Prototype Only - Not a Clinical Diagnosis. Confirm with sputum testing & physician review.",
            align="L",
        )
        self.cell(0, 5, f"Page {self.page_no()}/{{nb}}", align="R")


def _draw_section_heading(pdf: _PulmoPDF, title: str) -> None:
    if pdf.get_y() > 258:
        pdf.add_page()
    pdf.ln(3)
    pdf.set_fill_color(239, 244, 252)
    pdf.set_text_color(20, 70, 138)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 8, f"  {_pdf_safe(title)}", fill=True, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.set_text_color(15, 23, 42)


def _mc(pdf: _PulmoPDF, text: str, h: float = 5.2, x: float = 12.0, **kwargs: Any) -> None:
    """Safely render a wrapped multi_cell aligned to left margin x within A4 margins (12..198 mm)."""
    pdf.set_x(x)
    width = max(40.0, 198.0 - float(x))
    pdf.multi_cell(width, h, text, new_x="LMARGIN", new_y="NEXT", **kwargs)


def _render_markdown_into_pdf(pdf: _PulmoPDF, md_text: str) -> None:
    lines = str(md_text or "").replace("\r\n", "\n").split("\n")
    for raw in lines:
        line = raw.strip()
        if not line:
            pdf.ln(2)
            continue

        if re.match(r"^#{1,4}\s+", line):
            heading = _strip_md_inline(re.sub(r"^#{1,4}\s+", "", line))
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 10.5)
            pdf.set_text_color(20, 70, 138)
            _mc(pdf, heading, h=5.5, x=12.0)
            pdf.set_text_color(15, 23, 42)
            continue

        num_match = re.match(r"^(\d+\.)\s+(.*)$", line)
        bullet_match = re.match(r"^[-*]\s+(.*)$", line)
        if num_match:
            prefix = _pdf_safe(num_match.group(1))
            body = _strip_md_inline(num_match.group(2))
            pdf.set_font("Helvetica", "B", 9.5)
            _mc(pdf, f"{prefix} {body}", h=5.2, x=14.0)
            continue

        if bullet_match:
            body = _strip_md_inline(bullet_match.group(1))
            pdf.set_font("Helvetica", "", 9.5)
            _mc(pdf, f"- {body}", h=5.2, x=16.0)
            continue

        bold_lead = re.match(r"^\*\*([^*]+)\*\*:?\s*(.*)$", line)
        if bold_lead and bold_lead.group(2):
            pdf.set_font("Helvetica", "", 9.5)
            _mc(
                pdf,
                f"{_pdf_safe(bold_lead.group(1))}: {_strip_md_inline(bold_lead.group(2))}",
                h=5.2,
                x=12.0,
            )
        else:
            pdf.set_font("Helvetica", "", 9.5)
            _mc(pdf, _strip_md_inline(line), h=5.2, x=12.0)


def build_xray_pdf_report(
    submission: Dict[str, Any],
    ai_report: Optional[Dict[str, Any]] = None,
) -> bytes:
    """Render a complete multi-section PDF report with X-ray images, metrics, doctor review, and AI explanation."""
    sub_id = str(submission.get("id") or "XRAY-REPORT")
    pdf = _PulmoPDF(sub_id)
    pdf.alias_nb_pages()
    pdf.set_margins(12, 12, 12)
    pdf.add_page()

    # Header Banner
    pdf.set_fill_color(20, 70, 138)
    pdf.rect(12, 12, 186, 26, style="F")
    pdf.set_xy(16, 15.5)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 7, "PulmoFuzzy AI - Chest X-Ray & AI Screening Report", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(16)
    pdf.set_font("Helvetica", "", 9.5)
    pdf.cell(
        0,
        5.5,
        _pdf_safe(
            f"Submission ID: {sub_id}  |  Generated: {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}  |  "
            f"Status: {submission.get('status_label', 'Pending')}"
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.set_x(16)
    pdf.set_font("Helvetica", "", 8.5)
    pdf.cell(
        0,
        5,
        _pdf_safe(
            f"Case: {submission.get('case_label', 'Chest X-Ray')}  |  "
            f"Patient/Submitter: {submission.get('patient_name', submission.get('patient_email', 'User'))}  |  "
            f"Uploaded: {_fmt_epoch(submission.get('timestamp'))}"
        ),
    )

    pdf.set_y(42)
    pdf.set_text_color(15, 23, 42)

    # Verdict Summary Box
    is_tb = submission.get("prediction") == 1
    pct = submission.get("combined_score_percent", 0)
    band = submission.get("band", "")
    class_label = submission.get("class_label", "")
    if is_tb:
        pdf.set_fill_color(254, 243, 199)
        pdf.set_draw_color(217, 119, 6)
        verdict_color = (180, 83, 9)
    else:
        pdf.set_fill_color(236, 253, 245)
        pdf.set_draw_color(16, 185, 129)
        verdict_color = (4, 120, 87)

    box_y = pdf.get_y()
    pdf.rect(12, box_y, 186, 20, style="FD")
    pdf.set_xy(16, box_y + 3)
    pdf.set_text_color(*verdict_color)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 6.5, _pdf_safe(f"Screening Verdict: {class_label} ({pct}% TB Pattern Score) - {band}"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(16)
    pdf.set_text_color(51, 65, 85)
    pdf.set_font("Helvetica", "", 9)
    summary = submission.get("analysis_summary") or {}
    formula = summary.get("score_formula") or f"Image-only analysis score = {pct}% (50.0% prototype cutoff)."
    pdf.multi_cell(178, 5, _pdf_safe(formula))
    pdf.set_y(box_y + 23)
    pdf.set_text_color(15, 23, 42)

    # Embedded Radiograph Images
    _draw_section_heading(pdf, "1. Uploaded Chest Radiograph & Lung-ROI Heatmap")
    orig_name = submission.get("original_image_name")
    proc_name = submission.get("processed_image_name")
    orig_path: Optional[Path] = (XRAY_UPLOAD_DIR / orig_name) if orig_name else None
    proc_path: Optional[Path] = (XRAY_UPLOAD_DIR / proc_name) if proc_name else None

    img_y = pdf.get_y()
    img_w = 88
    img_h = 68
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_xy(12, img_y)
    pdf.cell(img_w, 5, _pdf_safe(f"Original X-Ray ({submission.get('original_filename', 'image')})"))
    pdf.set_xy(108, img_y)
    pdf.cell(img_w, 5, "Processed Lung ROI & Opacity Heatmap")

    frame_y = img_y + 6
    pdf.set_draw_color(203, 213, 225)
    pdf.rect(12, frame_y, img_w, img_h)
    pdf.rect(108, frame_y, img_w, img_h)

    if orig_path and orig_path.exists():
        try:
            pdf.image(str(orig_path), x=14, y=frame_y + 2, w=img_w - 4, h=img_h - 4, keep_aspect_ratio=True)
        except Exception:
            pdf.set_xy(16, frame_y + 28)
            pdf.set_font("Helvetica", "", 8.5)
            pdf.cell(img_w - 8, 5, "Original image preview unavailable.")
    if proc_path and proc_path.exists():
        try:
            pdf.image(str(proc_path), x=110, y=frame_y + 2, w=img_w - 4, h=img_h - 4, keep_aspect_ratio=True)
        except Exception:
            pdf.set_xy(112, frame_y + 28)
            pdf.set_font("Helvetica", "", 8.5)
            pdf.cell(img_w - 8, 5, "Processed heatmap preview unavailable.")

    pdf.set_y(frame_y + img_h + 4)

    # Imaging Metrics & Automated Findings
    _draw_section_heading(pdf, "2. Lung-Zone Telemetry & Quantitative Findings")
    m = submission.get("image_metrics") or {}
    sym = submission.get("symptom_screening")
    rows: List[tuple[str, str]] = [
        ("X-Ray Imaging Score", f"{m.get('imaging_score_percent', pct)}% ({m.get('imaging_band', band)})"),
        ("Non-TB Margin", f"{round(100.0 - float(pct), 1)}%"),
        ("Image Resolution & Quality", f"{m.get('quality_label', 'N/A')} ({m.get('width', '-')}x{m.get('height', '-')} px, {m.get('format', '-')})"),
        ("Upper-Lung Bilateral Asymmetry", f"{m.get('upper_asymmetry', m.get('bilateral_asymmetry', 'N/A'))} (90th pct focal: {m.get('upper_p90_asymmetry', 'N/A')})"),
        ("Texture Heterogeneity & Gradient", f"{m.get('upper_heterogeneity', 'N/A')} (edge density: {m.get('upper_edge_density', m.get('edge_density', 'N/A'))})"),
        ("Overall Bilateral / Apical Ratio", f"Asymmetry {m.get('bilateral_asymmetry', 'N/A')} | Apical/Lower {m.get('apical_ratio', 'N/A')}"),
    ]
    if sym:
        rows.append(("Linked Symptom Score", f"{sym.get('score_percent')}% ({sym.get('class_label')})"))
    if submission.get("notes"):
        rows.append(("Patient Context Notes", str(submission.get("notes"))))

    for label, val in rows:
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_fill_color(248, 250, 252)
        pdf.set_draw_color(226, 232, 240)
        pdf.cell(64, 6.5, _pdf_safe(f" {label}"), border=1, fill=True)
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(122, 6.5, _pdf_safe(f" {val}"), border=1, new_x="LMARGIN", new_y="NEXT")

    findings = list(summary.get("highlights") or []) + list(m.get("findings") or [])
    if findings:
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_x(12)
        pdf.cell(0, 5.5, "Automated Radiograph Observations:", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        for item in findings:
            _mc(pdf, _pdf_safe(f"- {item}"), h=5.0, x=15.0)

    # Doctor Review & Tracking
    _draw_section_heading(pdf, "3. Clinician Review & Tracking Status")
    rev = submission.get("doctor_review")
    if rev:
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_x(12)
        pdf.cell(
            0,
            5.5,
            _pdf_safe(f"Reviewed By: {rev.get('reviewed_by_name', 'Clinician')}  |  Date: {_fmt_epoch(rev.get('reviewed_at'))}  |  Status: {rev.get('status_label', '')}"),
            new_x="LMARGIN",
            new_y="NEXT",
        )
        pdf.set_font("Helvetica", "", 9.5)
        if rev.get("recommendation"):
            _mc(pdf, _pdf_safe(f"Recommendation: {rev.get('recommendation')}"), h=5.2, x=12.0)
        if rev.get("clinical_notes"):
            _mc(pdf, _pdf_safe(f"Clinical Notes: {rev.get('clinical_notes')}"), h=5.2, x=12.0)
    else:
        pdf.set_font("Helvetica", "", 9.5)
        _mc(pdf, _pdf_safe(f"Current Status: {submission.get('status_label', 'Pending Doctor Review')}. Awaiting clinician sign-off."), h=5.2, x=12.0)

    # Gemini AI Multimodal Report
    _draw_section_heading(pdf, "4. Gemini AI Multimodal Scan Explanation & Patient Report")
    active_ai = ai_report or submission.get("ai_report")
    if active_ai and active_ai.get("report"):
        pdf.set_font("Helvetica", "I", 8.5)
        pdf.set_text_color(71, 85, 105)
        pdf.set_x(12)
        pdf.cell(
            0,
            5,
            _pdf_safe(
                f"AI Model: {active_ai.get('model', 'Gemini AI')}  |  "
                f"Images Analyzed: {active_ai.get('images_attached', 2)}"
            ),
            new_x="LMARGIN",
            new_y="NEXT",
        )
        pdf.ln(1.5)
        pdf.set_text_color(15, 23, 42)
        _render_markdown_into_pdf(pdf, active_ai["report"])
    else:
        pdf.set_font("Helvetica", "", 9.5)
        _mc(
            pdf,
            "No live Gemini AI narrative was attached for this scan yet. Generate a Gemini X-Ray Scan Report inside the Patient Q&A Guide to include the full multimodal AI narrative here.",
            h=5.2,
            x=12.0,
        )

    # Disclaimer
    pdf.ln(4)
    pdf.set_fill_color(248, 250, 252)
    pdf.set_draw_color(203, 213, 225)
    pdf.set_font("Helvetica", "B", 8.5)
    _mc(
        pdf,
        _pdf_safe(
            "IMPORTANT DISCLAIMER: "
            + (submission.get("disclaimer") or "Research prototype only - not a clinical diagnostic device. Consult a qualified clinician and confirm with sputum testing (GeneXpert / culture).")
        ),
        h=4.8,
        x=12.0,
        border=1,
        fill=True,
    )

    out = pdf.output()
    return bytes(out)


def build_screening_pdf_report(record: Dict[str, Any]) -> bytes:
    """Render a PDF report for a fuzzy + Random Forest symptom screening record."""
    rec_id = str(record.get("id") or "SCR-REPORT")
    pdf = _PulmoPDF(rec_id)
    pdf.alias_nb_pages()
    pdf.set_margins(12, 12, 12)
    pdf.add_page()

    # Header Banner
    pdf.set_fill_color(20, 70, 138)
    pdf.rect(12, 12, 186, 24, style="F")
    pdf.set_xy(16, 15.5)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 7, "PulmoFuzzy AI - Symptom Screening & XAI Report", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(16)
    pdf.set_font("Helvetica", "", 9.5)
    pdf.cell(
        0,
        5.5,
        _pdf_safe(
            f"Record ID: {rec_id}  |  Generated: {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}  |  "
            f"Engine: {record.get('engine_mode', 'fuzzy_research_demo')}"
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.set_x(16)
    pdf.set_font("Helvetica", "", 8.5)
    pdf.cell(
        0,
        5,
        _pdf_safe(
            f"Case: {record.get('case_label', 'Research Screening Case')}  |  "
            f"Recorded: {_fmt_epoch(record.get('timestamp'))}"
        ),
    )

    pdf.set_y(40)
    pdf.set_text_color(15, 23, 42)
    is_tb = record.get("prediction") == 1
    pct = record.get("score_percent", 0)
    band = record.get("band", "")
    class_label = record.get("class_label", "")
    if is_tb:
        pdf.set_fill_color(254, 243, 199)
        pdf.set_draw_color(217, 119, 6)
        vcolor = (180, 83, 9)
    else:
        pdf.set_fill_color(236, 253, 245)
        pdf.set_draw_color(16, 185, 129)
        vcolor = (4, 120, 87)

    by = pdf.get_y()
    pdf.rect(12, by, 186, 17, style="FD")
    pdf.set_xy(16, by + 3)
    pdf.set_text_color(*vcolor)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 6, _pdf_safe(f"Screening Pattern: {class_label} ({pct}%) - {band}"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(16)
    pdf.set_text_color(51, 65, 85)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, _pdf_safe(f"Attribution Method: {record.get('explanation_method', 'Fuzzy / SHAP')}"))
    pdf.set_y(by + 20)
    pdf.set_text_color(15, 23, 42)

    _draw_section_heading(pdf, "1. Reported Clinical Symptom Inputs")
    inputs = record.get("inputs") or {}
    for k, v in inputs.items():
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_fill_color(248, 250, 252)
        pdf.set_draw_color(226, 232, 240)
        pdf.cell(75, 6.2, _pdf_safe(f" {k.replace('_', ' ').title()}"), border=1, fill=True)
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(111, 6.2, _pdf_safe(f" {v}"), border=1, new_x="LMARGIN", new_y="NEXT")
    if record.get("notes"):
        pdf.ln(2)
        _mc(pdf, _pdf_safe(f"Notes: {record.get('notes')}"), h=5.2, x=12.0)

    _draw_section_heading(pdf, "2. Top Feature Attribution Drivers (XAI)")
    for c in (record.get("contributions") or [])[:10]:
        impact = float(c.get("impact", 0))
        sign = "+" if impact >= 0 else ""
        _mc(
            pdf,
            _pdf_safe(f"- {c.get('label', c.get('feature', ''))}: {sign}{impact:.3f} ({c.get('detail', '')})"),
            h=5.0,
            x=14.0,
        )

    pdf.ln(4)
    pdf.set_fill_color(248, 250, 252)
    pdf.set_draw_color(203, 213, 225)
    pdf.set_font("Helvetica", "B", 8.5)
    _mc(
        pdf,
        _pdf_safe(
            "IMPORTANT DISCLAIMER: "
            + (record.get("disclaimer") or "Research prototype only - not a medical diagnosis. Consult a qualified clinician.")
        ),
        h=4.8,
        x=12.0,
        border=1,
        fill=True,
    )
    return bytes(pdf.output())
