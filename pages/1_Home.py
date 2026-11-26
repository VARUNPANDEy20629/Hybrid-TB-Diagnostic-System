import pandas as pd
import streamlit as st

from src.ui_theme import render_safety_ribbon, require_auth_gate
from src.web_service import get_screening_history, get_system_status

st.set_page_config(page_title="Home · PulmoFuzzy AI", page_icon="🫁", layout="wide")

user = require_auth_gate()
status = get_system_status()
history = get_screening_history(user["email"], limit=50)

st.title("Workspace Overview")
st.caption(f"Welcome, {user['full_name']} • {user['role']} ({user['department']})")
render_safety_ribbon()

c1, c2, c3, c4 = st.columns(4)
c1.metric("Your Screenings", len(history))
c2.metric("TB-Labelled Cases", sum(1 for h in history if h.get("prediction") == 1))
c3.metric("Active Engine", "Random Forest" if status["can_run_rf"] else "Fuzzy Demo")
c4.metric("Dataset Rows", status["dataset_rows"] if status["dataset_exists"] else 0)

if history:
    st.subheader("Recent Screenings")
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
else:
    st.info("No screenings recorded yet. Open **TB Screening** in the sidebar to run your first demonstration case.")
