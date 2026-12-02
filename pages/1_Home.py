import pandas as pd
import streamlit as st

from src.ui_theme import render_safety_ribbon, require_auth_gate
from src.web_service import get_screening_history, get_system_status, list_xray_submissions

st.set_page_config(page_title="Home · PulmoFuzzy AI", page_icon="🫁", layout="wide")

user = require_auth_gate()
status = get_system_status()
account_type = user.get("account_type", "user")
history = get_screening_history(user["email"], limit=50)
xrays = list_xray_submissions(user["email"], account_type, limit=50)

st.title("Workspace Overview")
portal_label = "Doctor Review Portal" if account_type == "doctor" else "User Screening Portal"
st.caption(f"Welcome, {user['full_name']} • {portal_label} ({user['department']})")
render_safety_ribbon()

c1, c2, c3, c4 = st.columns(4)
c1.metric("X-Ray Submissions" if account_type == "doctor" else "My X-Ray Uploads", len(xrays))
c2.metric("Pending Doctor Review", sum(1 for x in xrays if x.get("status") == "pending_review"))
c3.metric("Symptom Screenings", len(history))
c4.metric("Active Engine", "Random Forest" if status["can_run_rf"] else "Fuzzy Demo")

if xrays:
    st.subheader("Recent X-Ray Submissions & Tracking")
    x_rows = [
        {
            "ID": x["id"],
            "Patient": x["patient_name"],
            "Case": x["case_label"],
            "Score (%)": x["combined_score_percent"],
            "Tracking Status": x["status_label"],
        }
        for x in xrays[:10]
    ]
    st.dataframe(pd.DataFrame(x_rows), use_container_width=True, hide_index=True)
else:
    st.info("No X-ray uploads yet. Open **TB Screening** to upload a chest X-ray image for processing and doctor tracking.")

if history:
    st.subheader("Recent Symptom Screenings")
    rows = [
        {
            "ID": h["id"],
            "Case": h["case_label"],
            "Score (%)": h["score_percent"],
            "Class": h["class_label"],
            "Engine": h["engine_mode"],
        }
        for h in history[:10]
    ]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
