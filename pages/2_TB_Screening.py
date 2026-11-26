import pandas as pd
import streamlit as st

from src.ui_theme import render_safety_ribbon, require_auth_gate
from src.web_service import (
    SAMPLE_PATH,
    compute_fuzzy_profile,
    get_sample_patients,
    run_batch_csv,
    run_screening,
)

st.set_page_config(page_title="TB Screening Lab · PulmoFuzzy AI", page_icon="🫁", layout="wide")

user = require_auth_gate()
st.title("TB Screening Lab & Batch Cohort")
render_safety_ribbon()

tab_single, tab_batch = st.tabs(["Single Case + Live Fuzzy", "Batch CSV Screening"])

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

    with col_fuzzy:
        st.subheader("Live Fuzzy Memberships")
        profile = compute_fuzzy_profile(live_row)
        profile_df = pd.DataFrame(profile.values())[["label", "low", "medium", "high", "dominant"]]
        st.dataframe(profile_df, use_container_width=True, hide_index=True)

    if run_btn:
        result = run_screening(live_row, user_email=user["email"], case_label=case_label, notes=notes)
        st.session_state["latest_result"] = result
        st.success(f"Completed {result['id']}: {result['class_label']} ({result['score_percent']}%) — inspect details on Prediction Results.")

with tab_batch:
    uploaded = st.file_uploader("Upload cohort CSV", type=["csv"])
    c_a, c_b = st.columns(2)
    run_uploaded = c_a.button("Process Uploaded CSV", type="primary", use_container_width=True)
    run_sample = c_b.button("Run sample_patients.csv", use_container_width=True)

    batch_out = None
    if run_uploaded:
        if uploaded is None:
            st.warning("Upload a CSV file first.")
        else:
            try:
                batch_out = run_batch_csv(uploaded.getvalue().decode("utf-8"), user["email"], uploaded.name)
            except Exception as exc:
                st.error(str(exc))
    elif run_sample:
        batch_out = run_batch_csv(SAMPLE_PATH.read_text(encoding="utf-8"), user["email"], "sample_patients.csv")

    if batch_out:
        st.metric("Processed Rows", batch_out["processed_count"])
        rows = [
            {
                "Row": r["row"],
                **r["inputs"],
                "Score (%)": r["score_percent"],
                "Class": r["class_label"],
                "Top Driver": r["top_driver"],
            }
            for r in batch_out["results"]
        ]
        df_res = pd.DataFrame(rows)
        st.dataframe(df_res, use_container_width=True, hide_index=True)
        st.download_button(
            "Download Batch Results CSV",
            df_res.to_csv(index=False),
            file_name="batch_tb_results.csv",
            mime="text/csv",
        )
