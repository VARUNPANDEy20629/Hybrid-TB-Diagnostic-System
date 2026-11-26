import pandas as pd
import streamlit as st

from src.ui_theme import render_safety_ribbon, require_auth_gate
from src.web_service import get_system_status, trigger_model_training, validate_and_save_dataset

st.set_page_config(page_title="Model Insights · PulmoFuzzy AI", page_icon="🫁", layout="wide")

user = require_auth_gate()
status = get_system_status()

st.title("Model Insights & Dataset Studio")
render_safety_ribbon()

c1, c2 = st.columns(2)
with c1:
    st.subheader("Runtime & Artifact Status")
    st.write(f"**Active Engine:** {status['engine_label']}")
    st.write(f"**Model Artifact:** {'Present' if status['model_exists'] else 'Not trained yet'}")
    st.write(f"**Dataset:** {status['dataset_rows']} rows" if status["dataset_exists"] else "**Dataset:** Not uploaded yet")
    st.json(status["packages"])

with c2:
    st.subheader("Upload Verified Dataset & Train")
    uploaded = st.file_uploader("Upload verified tb_dataset.csv", type=["csv"])
    if st.button("Validate & Save Dataset", use_container_width=True):
        if uploaded is None:
            st.warning("Select a CSV file first.")
        else:
            try:
                res = validate_and_save_dataset(uploaded.getvalue().decode("utf-8"), user["email"])
                st.success(f"Validated and saved {res['cleaned_rows']} rows.")
            except Exception as exc:
                st.error(str(exc))

    if st.button("Train Random Forest Model", type="primary", use_container_width=True):
        try:
            meta = trigger_model_training(user["email"])
            st.success(f"Model trained on {meta.get('training_rows', 0)} rows.")
            st.rerun()
        except Exception as exc:
            st.error(str(exc))

metadata = status.get("metadata")
if metadata and metadata.get("metrics"):
    st.subheader("Held-Out Test Metrics")
    st.json(metadata["metrics"])
else:
    st.info("No Random Forest evaluation metrics yet. Upload a verified dataset and train, or use the Fuzzy Demo Engine.")

st.subheader("Documented Feature Schema")
st.dataframe(pd.DataFrame(status["feature_schema"]), use_container_width=True, hide_index=True)
