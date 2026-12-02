import pandas as pd
import streamlit as st

from config import XRAY_UPLOAD_DIR
from src.ui_theme import render_safety_ribbon, require_auth_gate
from src.web_service import (
    compute_fuzzy_profile,
    get_sample_patients,
    list_xray_submissions,
    run_screening,
    submit_xray_screening,
)

st.set_page_config(page_title="TB Screening & X-Ray Lab · PulmoFuzzy AI", page_icon="🫁", layout="wide")

user = require_auth_gate()
st.title("Chest X-Ray Upload & TB Screening Lab")
render_safety_ribbon()

tab_xray, tab_single = st.tabs(["Chest X-Ray Upload & Image Processing", "Single Case + Live Fuzzy"])

with tab_xray:
    st.subheader("Upload Chest X-Ray Image for Processing & Doctor Tracking")
    col_up, col_out = st.columns([1.05, 1.15])

    with col_up:
        uploaded_img = st.file_uploader(
            "Select Chest X-Ray Image (PNG, JPG, JPEG, WEBP, BMP, TIFF)",
            type=["png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff"],
        )
        if uploaded_img is not None:
            st.image(uploaded_img, caption=f"Selected Preview: {uploaded_img.name}", use_container_width=True)

        xray_label = st.text_input("Case Reference Label (Non-PII)", placeholder="e.g., Chest-PA-Week3-Cough")
        xray_notes = st.text_area("Context / Notes for Doctor (Optional)", height=70)
        attach_symptoms = st.checkbox("Attach symptom values from the Single Case tab", value=False)
        submit_xray = st.button("Upload, Process X-Ray & Track", type="primary", use_container_width=True)

    if submit_xray:
        if uploaded_img is None:
            st.warning("Please upload a chest X-ray image first.")
        else:
            try:
                symptoms = st.session_state.get("st_live_row") if attach_symptoms else None
                sub = submit_xray_screening(
                    image_bytes=uploaded_img.getvalue(),
                    filename=uploaded_img.name,
                    user_email=user["email"],
                    user_name=user["full_name"],
                    case_label=xray_label,
                    notes=xray_notes,
                    symptoms=symptoms,
                )
                st.session_state["latest_xray"] = sub
                st.success(f"Uploaded {sub['id']} ({sub['combined_score_percent']}%) — Tracked as: {sub['status_label']}")
            except Exception as exc:
                st.error(f"Could not process X-ray image: {exc}")

    with col_out:
        latest = st.session_state.get("latest_xray")
        if latest:
            st.markdown(f"#### Latest Processed X-Ray: `{latest['id']}` · {latest['status_label']}")
            img_c1, img_c2 = st.columns(2)
            orig_p = XRAY_UPLOAD_DIR / latest["original_image_name"]
            proc_p = XRAY_UPLOAD_DIR / latest["processed_image_name"]
            if orig_p.exists():
                img_c1.image(str(orig_p), caption="Original X-Ray", use_container_width=True)
            if proc_p.exists():
                img_c2.image(str(proc_p), caption="Processed Lung ROI & Opacity Heatmap", use_container_width=True)

            m = latest["image_metrics"]
            is_tb = latest["prediction"] == 1
            verdict_msg = (
                f"**{latest['class_label']} ({latest['combined_score_percent']}%)** — {latest['band']} (≥ 50% cutoff)"
                if is_tb
                else f"**{latest['class_label']} ({latest['combined_score_percent']}%)** — {latest['band']} (< 50% cutoff)"
            )
            if is_tb:
                st.warning(verdict_msg)
            else:
                st.success(verdict_msg)

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("TB Pattern %", f"{latest['combined_score_percent']}%")
            m2.metric("X-Ray Image %", f"{m['imaging_score_percent']}%")
            m3.metric("Upper-Zone Opacity", f"{m['upper_zone_opacity']:.2f}")
            m4.metric("Bilateral Asymmetry", f"{m['bilateral_asymmetry']:.3f}")
            summary = latest.get("analysis_summary")
            if summary:
                st.caption(summary["score_formula"])
                for h in summary.get("highlights", []):
                    st.write(f"- {h}")
            for finding in m.get("findings", []):
                st.write(f"- {finding}")
        else:
            st.info("Upload a chest X-ray image on the left to inspect lung-field processing and send it to the Doctor Review Queue.")

    st.divider()
    st.subheader("Tracked X-Ray Submissions")
    tracked = list_xray_submissions(user["email"], user.get("account_type", "user"), limit=50)
    if tracked:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "ID": x["id"],
                        "Case Label": x["case_label"],
                        "File": x["original_filename"],
                        "Score (%)": x["combined_score_percent"],
                        "Status": x["status_label"],
                        "Doctor Notes": (x.get("doctor_review") or {}).get("clinical_notes", "Awaiting review"),
                    }
                    for x in tracked
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.caption("No tracked X-ray submissions yet.")

with tab_single:
    presets = get_sample_patients()
    chosen = st.selectbox("Sample Preset", ["Custom"] + [p["title"] for p in presets])
    vals = {
        "cough_duration_weeks": 2.0,
        "cough_severity": 1,
        "fever": 0,
        "night_sweats": 0,
        "weight_loss": 0,
        "blood_in_sputum": 0,
        "fatigue": 1,
    }
    if chosen != "Custom":
        found = next((p for p in presets if p["title"] == chosen), None)
        if found:
            vals = found["values"]

    col_form, col_fuzzy = st.columns([1.2, 1])
    with col_form:
        case_label = st.text_input("Case Label", value=chosen if chosen != "Custom" else "Lab Screening Case")
        cough_duration_weeks = st.number_input("Cough Duration (weeks)", 0.0, 260.0, float(vals["cough_duration_weeks"]), 0.5)
        cough_severity = st.slider("Cough Severity", 0, 3, int(round(vals["cough_severity"])))
        fever = st.slider("Fever Severity", 0, 3, int(round(vals["fever"])))
        night_sweats = st.slider("Night Sweats", 0, 3, int(round(vals["night_sweats"])))
        weight_loss = st.slider("Weight Loss", 0, 3, int(round(vals["weight_loss"])))
        blood_in_sputum = st.slider("Blood in Sputum", 0, 3, int(round(vals["blood_in_sputum"])))
        fatigue = st.slider("Fatigue", 0, 3, int(round(vals["fatigue"])))
        notes = st.text_area("Research Notes", height=70)
        run_btn = st.button("Run Screening", type="primary", use_container_width=True)

    live_row = {
        "cough_duration_weeks": cough_duration_weeks,
        "cough_severity": cough_severity,
        "fever": fever,
        "night_sweats": night_sweats,
        "weight_loss": weight_loss,
        "blood_in_sputum": blood_in_sputum,
        "fatigue": fatigue,
    }
    st.session_state["st_live_row"] = live_row

    with col_fuzzy:
        st.subheader("Live Fuzzy Memberships")
        profile = compute_fuzzy_profile(live_row)
        profile_df = pd.DataFrame(profile.values())[["label", "low", "medium", "high", "dominant"]]
        st.dataframe(profile_df, use_container_width=True, hide_index=True)

    if run_btn:
        result = run_screening(live_row, user_email=user["email"], case_label=case_label, notes=notes)
        st.session_state["latest_result"] = result
        st.success(f"Completed {result['id']}: {result['class_label']} ({result['score_percent']}%) — inspect details on Prediction Results.")
