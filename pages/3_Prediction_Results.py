import json
import pandas as pd
import streamlit as st

from config import XRAY_UPLOAD_DIR
from src.ai.gemini_guide import generate_xray_scan_report, is_gemini_configured
from src.ai.pdf_report import build_screening_pdf_report, build_xray_pdf_report
from src.ui_theme import render_safety_ribbon, require_auth_gate
from src.web_service import (
    XRAY_STATUS_LABELS,
    clear_screening_history,
    get_screening_history,
    list_xray_submissions,
    review_xray_submission,
    save_xray_ai_report,
)

st.set_page_config(page_title="Prediction Results & X-Ray Tracking · PulmoFuzzy AI", page_icon="🫁", layout="wide")

user = require_auth_gate()
account_type = user.get("account_type", "user")
is_doctor = account_type == "doctor"

st.title("Doctor X-Ray Review & Prediction Results" if is_doctor else "X-Ray Tracking & Prediction Results")
render_safety_ribbon()

tab_xray, tab_sym = st.tabs(["X-Ray Tracking & Doctor Review", "Symptom Screening & XAI"])

with tab_xray:
    status_filter = "all"
    if is_doctor:
        status_filter = st.selectbox(
            "Filter Patient X-Ray Queue by Status",
            options=["all"] + list(XRAY_STATUS_LABELS.keys()),
            format_func=lambda k: "All Submissions" if k == "all" else XRAY_STATUS_LABELS[k],
        )

    xrays = list_xray_submissions(user["email"], account_type, status_filter=status_filter, limit=100)
    if not xrays:
        st.info("No X-ray submissions available for this filter yet.")
    else:
        xray_options = {
            f"{x['id']} · {x['case_label']} · {x['patient_name']} ({x['status_label']})": x
            for x in xrays
        }
        chosen_key = st.selectbox("Select Tracked X-Ray Case", list(xray_options.keys()))
        sub = xray_options[chosen_key]

        c_img1, c_img2 = st.columns(2)
        orig_p = XRAY_UPLOAD_DIR / sub["original_image_name"]
        proc_p = XRAY_UPLOAD_DIR / sub["processed_image_name"]
        if orig_p.exists():
            c_img1.image(str(orig_p), caption=f"Original X-Ray ({sub['original_filename']})", use_container_width=True)
        if proc_p.exists():
            c_img2.image(str(proc_p), caption="Processed Lung ROI & Opacity Heatmap", use_container_width=True)

        m = sub["image_metrics"]
        is_tb = sub["prediction"] == 1
        if is_tb:
            st.warning(f"**{sub['class_label']} ({sub['combined_score_percent']}%)** · {sub['band']}")
        else:
            st.success(f"**{sub['class_label']} ({sub['combined_score_percent']}%)** · {sub['band']}")

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("TB Pattern %", f"{sub['combined_score_percent']}%")
        k2.metric("X-Ray Image %", f"{m['imaging_score_percent']}%")
        k3.metric("Upper-Zone Opacity", f"{m['upper_zone_opacity']:.2f}")
        k4.metric("Bilateral Asymmetry", f"{m['bilateral_asymmetry']:.3f}")

        summary = sub.get("analysis_summary")
        if summary:
            st.caption(summary["score_formula"])
            for h in summary.get("highlights", []):
                st.write(f"- {h}")
        if sub.get("notes"):
            st.write(f"**User Notes:** {sub['notes']}")
        for finding in m.get("findings", []):
            st.write(f"- {finding}")

        st.subheader("Tracking Timeline")
        for ev in sub.get("tracking_history", []):
            st.write(f"- **{ev['status_label']}** — {ev['actor_name']} ({ev['actor_role']}): {ev['comment']}")

        st.divider()
        st.subheader("Download Full Patient Report (PDF)")
        ai_rep = sub.get("ai_report")
        if is_gemini_configured() and (not ai_rep or not ai_rep.get("report")):
            if st.button("Generate Gemini AI Summary for Report", key=f"st_gen_ai_{sub['id']}"):
                with st.spinner("Generating Gemini AI scan summary..."):
                    try:
                        ai_rep = generate_xray_scan_report(sub)
                        save_xray_ai_report(sub["id"], ai_rep)
                        st.success("AI scan summary attached to this report!")
                        st.rerun()
                    except Exception as exc:
                        st.warning(f"Could not attach live Gemini summary: {exc}")
        if ai_rep and ai_rep.get("report"):
            with st.expander("Preview Attached Gemini AI Scan Report", expanded=False):
                st.markdown(ai_rep["report"])
        st.download_button(
            "Download Full X-Ray & AI Report (PDF)",
            data=build_xray_pdf_report(sub, ai_report=ai_rep),
            file_name=f"PulmoFuzzy_{sub['id']}_Report.pdf",
            mime="application/pdf",
            type="primary",
            key=f"st_pdf_xray_{sub['id']}",
        )

        if is_doctor:
            st.divider()
            st.subheader("Doctor Clinical Review & Status Update")
            existing = sub.get("doctor_review") or {}
            status_keys = list(XRAY_STATUS_LABELS.keys())
            default_status = sub["status"] if sub["status"] != "pending_review" else "under_review"
            with st.form("st_doctor_review_form"):
                new_status = st.selectbox(
                    "Update Tracking Status",
                    options=status_keys,
                    index=status_keys.index(default_status) if default_status in status_keys else 0,
                    format_func=lambda k: XRAY_STATUS_LABELS[k],
                )
                recommendation = st.text_input(
                    "Clinical Recommendation",
                    value=existing.get("recommendation", ""),
                    placeholder="e.g., Schedule sputum GeneXpert / clinical evaluation",
                )
                clinical_notes = st.text_area(
                    "Doctor Review Notes (Visible to User)",
                    value=existing.get("clinical_notes", ""),
                    height=100,
                )
                save_review = st.form_submit_button("Save Review & Update Tracker", type="primary")
            if save_review:
                try:
                    review_xray_submission(
                        submission_id=sub["id"],
                        doctor_email=user["email"],
                        doctor_name=user["full_name"],
                        status=new_status,
                        clinical_notes=clinical_notes,
                        recommendation=recommendation,
                    )
                    st.success(f"Updated {sub['id']} to '{XRAY_STATUS_LABELS[new_status]}'.")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))
        else:
            review = sub.get("doctor_review")
            if review:
                st.success(
                    f"Reviewed by **{review['reviewed_by_name']}** ({review['status_label']}): "
                    f"{review.get('clinical_notes') or 'No extra notes.'} "
                    f"{('· Recommendation: ' + review['recommendation']) if review.get('recommendation') else ''}"
                )
            else:
                st.info("This X-ray is currently in the Doctor Review Queue awaiting clinician feedback.")

with tab_sym:
    history = get_screening_history(user["email"], limit=100)
    rec = st.session_state.get("latest_result") or (history[0] if history else None)

    if history:
        options = {f"{h['id']} · {h['case_label']} ({h['score_percent']}%)": h for h in history}
        selected_key = st.selectbox("Inspect Saved Screening", list(options.keys()))
        rec = options[selected_key]

    if rec:
        c1, c2, c3 = st.columns(3)
        c1.metric("Predicted Class", rec["class_label"])
        c2.metric("Pattern Score", f"{rec['score_percent']}%")
        c3.metric("Engine", "Random Forest" if rec["engine_mode"] == "random_forest" else "Fuzzy Demo")

        st.subheader(f"Feature Attribution ({rec['explanation_method']})")
        contrib_df = pd.DataFrame(rec["contributions"])[["label", "impact", "detail"]]
        st.bar_chart(contrib_df.set_index("label")["impact"])
        st.dataframe(contrib_df, use_container_width=True, hide_index=True)

        c_dl1, c_dl2 = st.columns(2)
        c_dl1.download_button(
            "Download Screening Report (PDF)",
            data=build_screening_pdf_report(rec),
            file_name=f"PulmoFuzzy_{rec['id']}_Report.pdf",
            mime="application/pdf",
            type="primary",
            key=f"st_pdf_scr_{rec['id']}",
        )
        c_dl2.download_button(
            "Download JSON Report",
            json.dumps(rec, indent=2),
            file_name=f"{rec['id']}_report.json",
            mime="application/json",
        )

        if st.button("Clear My Screening History", type="secondary"):
            clear_screening_history(user["email"])
            st.session_state["latest_result"] = None
            st.rerun()
    else:
        st.info("No symptom screening results yet. Run a case in TB Screening first.")
