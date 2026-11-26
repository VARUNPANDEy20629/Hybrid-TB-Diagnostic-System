import json
import pandas as pd
import streamlit as st

from src.ui_theme import render_safety_ribbon, require_auth_gate
from src.web_service import clear_screening_history, get_screening_history

st.set_page_config(page_title="Prediction Results · PulmoFuzzy AI", page_icon="🫁", layout="wide")

user = require_auth_gate()
st.title("Prediction Results & History")
render_safety_ribbon()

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

    st.download_button(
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
    st.info("No screening results yet. Run a case in TB Screening first.")
