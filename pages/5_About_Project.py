import pandas as pd
import streamlit as st

from src.auth_service import update_user_profile
from src.ui_theme import render_safety_ribbon, require_auth_gate
from src.web_service import get_audit_log

st.set_page_config(page_title="About & Profile · PulmoFuzzy AI", page_icon="🫁", layout="wide")

user = require_auth_gate()
st.title("Architecture, Safety & Researcher Profile")
render_safety_ribbon()

st.markdown(
    """
### Hybrid Pipeline
1. **Input Validation (`src/utils/validation.py`):** Checks cough duration (`>= 0`) and 6 symptom severities (`0-3`).
2. **Fuzzy Membership Engine (`src/fuzzy/fuzzy_engine.py`):** Expands each symptom into `low`, `medium`, and `high` memberships.
3. **Classification & Explainability (`src/models/`, `src/explainability/`):** Runs Random Forest + SHAP TreeExplainer when trained, or the transparent Fuzzy Demo Engine.

### Medical Safety
This is an educational research prototype. It is **not** validated for clinical use, does not diagnose tuberculosis, and cannot replace professional clinical assessment or laboratory testing.
"""
)

st.subheader("Update Profile")
with st.form("st_profile_form"):
    name = st.text_input("Full Name", value=user["full_name"])
    role = st.text_input("Role", value=user["role"])
    dept = st.text_input("Department", value=user["department"])
    if st.form_submit_button("Save Profile", type="primary"):
        updated = update_user_profile(user["email"], full_name=name, role=role, department=dept)
        st.session_state["current_user"] = updated
        st.success("Profile updated.")

st.subheader("Recent Audit Log")
entries = get_audit_log(user["email"], limit=25)
if entries:
    st.dataframe(pd.DataFrame(entries)[["action", "detail", "category"]], use_container_width=True, hide_index=True)
else:
    st.caption("No audit entries yet.")
