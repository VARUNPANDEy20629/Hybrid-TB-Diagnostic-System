
import pandas as pd
import streamlit as st

from src.ui_theme import render_safety_ribbon, require_auth_gate
from src.web_service import (
    get_sample_patients,
    get_screening_history,
    list_xray_submissions,
    run_screening,
)

st.set_page_config(
    page_title="PulmoFuzzy AI · TB Screening",
    page_icon="🫁",
    layout="wide",
)

user = require_auth_gate()

history = get_screening_history(user["email"], limit=100)
xrays = list_xray_submissions(
    user["email"],
    user.get("account_type", "user"),
    limit=100,
)

portal_name = (
    "Doctor Portal"
    if user.get("account_type") == "doctor"
    else "Patient Portal"
)

st.title("TB Screening Dashboard")
st.caption(f"Welcome, {user['full_name']} · {portal_name}")

render_safety_ribbon()

k1, k2, k3 = st.columns(3)

k1.metric("Screenings Completed", len(history))
k2.metric("X-Ray Submissions", len(xrays))
k3.metric(
    "Pending Doctor Review",
    sum(1 for x in xrays if x.get("status") == "pending_review"),
)

st.subheader("TB Symptom Screening")
st.write(
    "Enter the following information to complete your symptom screening."
)

presets = get_sample_patients()
preset_names = ["Custom Input"] + [p["title"] for p in presets]

chosen = st.selectbox("Sample Profile", preset_names)

default_vals = {
    "cough_duration_weeks": 2.0,
    "cough_severity": 1,
    "fever": 0,
    "night_sweats": 0,
    "weight_loss": 0,
    "blood_in_sputum": 0,
    "fatigue": 1,
}

if chosen != "Custom Input":
    match = next(
        (p for p in presets if p["title"] == chosen),
        None,
    )
    if match:
        default_vals = match["values"]

with st.form("main_screening_form"):

    case_label = st.text_input(
        "Case Reference",
        value=chosen if chosen != "Custom Input" else "Study Case",
    )

    c1, c2 = st.columns(2)

    with c1:
        cough_duration_weeks = st.number_input(
            "Cough duration (weeks)",
            min_value=0.0,
            max_value=260.0,
            value=float(default_vals["cough_duration_weeks"]),
            step=0.5,
        )

        cough_severity = st.slider(
            "Cough severity",
            0, 3,
            int(round(default_vals["cough_severity"])),
        )

        fever = st.slider(
            "Fever severity",
            0, 3,
            int(round(default_vals["fever"])),
        )

        night_sweats = st.slider(
            "Night sweats severity",
            0, 3,
            int(round(default_vals["night_sweats"])),
        )

    with c2:
        weight_loss = st.slider(
            "Weight loss severity",
            0, 3,
            int(round(default_vals["weight_loss"])),
        )

        blood_in_sputum = st.slider(
            "Blood in sputum severity",
            0, 3,
            int(round(default_vals["blood_in_sputum"])),
        )

        fatigue = st.slider(
            "Fatigue severity",
            0, 3,
            int(round(default_vals["fatigue"])),
        )

        notes = st.text_input(
            "Additional Notes (Optional)",
            placeholder="Enter additional observations",
        )

    submitted = st.form_submit_button(
        "Submit Screening",
        type="primary",
        use_container_width=True,
    )

if submitted:

    row = {
        "cough_duration_weeks": cough_duration_weeks,
        "cough_severity": cough_severity,
        "fever": fever,
        "night_sweats": night_sweats,
        "weight_loss": weight_loss,
        "blood_in_sputum": blood_in_sputum,
        "fatigue": fatigue,
    }

    try:
        result = run_screening(
            row,
            user_email=user["email"],
            case_label=case_label,
            notes=notes,
        )

        st.session_state["latest_result"] = result

        st.success("Your screening has been completed successfully.")

        r1, r2, r3 = st.columns(3)

        r1.metric("Screening Result", result["class_label"])
        r2.metric("Screening Score", f"{result['score_percent']}%")
        r3.metric("Result Category", result["band"])

        st.subheader("Factors Influencing the Result")

        contrib_df = pd.DataFrame(result["contributions"])[
            ["label", "impact", "detail"]
        ]

        st.bar_chart(
            contrib_df.set_index("label")["impact"]
        )

        st.dataframe(
            contrib_df,
            use_container_width=True,
            hide_index=True,
        )

    except Exception as exc:
        st.error(f"Unable to complete screening: {exc}")
