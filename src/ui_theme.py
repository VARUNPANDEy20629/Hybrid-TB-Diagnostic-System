import streamlit as st

from src.auth_service import (
    authenticate_token,
    create_password_reset_token,
    google_login_user,
    list_demo_accounts,
    login_user,
    logout_token,
    register_user,
    reset_password_with_token,
    update_user_profile,
)
from src.web_service import get_system_status, log_audit


def init_session_defaults() -> None:
    if "theme" not in st.session_state:
        st.session_state["theme"] = "dark"
    if "auth_token" not in st.session_state:
        st.session_state["auth_token"] = None
    if "current_user" not in st.session_state:
        st.session_state["current_user"] = None
    if "latest_result" not in st.session_state:
        st.session_state["latest_result"] = None


def apply_theme_css() -> None:
    is_dark = st.session_state.get("theme", "dark") == "dark"
    if is_dark:
        bg = "#0b111b"
        surface = "#111a28"
        elevated = "#162235"
        text = "#f1f5f9"
        muted = "#94a3b8"
        border = "#233349"
        accent = "#38bdf8"
        warn_bg = "rgba(251, 191, 36, 0.14)"
        warn_fg = "#fbbf24"
    else:
        bg = "#f3f6fa"
        surface = "#ffffff"
        elevated = "#f8fafd"
        text = "#0f172a"
        muted = "#64748b"
        border = "#dbe4ef"
        accent = "#0d6efd"
        warn_bg = "rgba(217, 119, 6, 0.10)"
        warn_fg = "#b45309"

    st.markdown(
        f"""
        <style>
        .stApp {{
            background-color: {bg};
            color: {text};
        }}
        section[data-testid="stSidebar"] {{
            background-color: {surface};
            border-right: 1px solid {border};
        }}
        .tb-card {{
            background: {surface};
            border: 1px solid {border};
            border-radius: 12px;
            padding: 1.1rem 1.25rem;
            margin-bottom: 0.9rem;
        }}
        .tb-kpi {{
            background: {elevated};
            border: 1px solid {border};
            border-radius: 10px;
            padding: 0.9rem 1rem;
        }}
        .tb-kpi-label {{
            font-size: 0.8rem;
            color: {muted};
            font-weight: 600;
        }}
        .tb-kpi-val {{
            font-size: 1.5rem;
            font-weight: 800;
            color: {text};
        }}
        .tb-safety-ribbon {{
            background: {warn_bg};
            border: 1px solid {warn_fg};
            color: {text};
            border-radius: 10px;
            padding: 0.7rem 1rem;
            margin-bottom: 1rem;
            font-size: 0.88rem;
        }}
        .tb-badge {{
            display: inline-block;
            padding: 0.2rem 0.6rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 700;
            background: rgba(56, 189, 248, 0.15);
            color: {accent};
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_safety_ribbon() -> None:
    st.markdown(
        """
        <div class="tb-safety-ribbon">
          <strong>⚠ Research Prototype Only:</strong>
          Not a clinical diagnostic device. Outputs reflect dataset/fuzzy patterns only — consult a qualified clinician for TB testing.
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_sidebar_controls() -> None:
    user = st.session_state.get("current_user")
    status = get_system_status()
    with st.sidebar:
        st.markdown("### PulmoFuzzy AI")
        st.caption(status["engine_label"])

        theme_choice = st.radio(
            "Color Theme",
            options=["dark", "light"],
            index=0 if st.session_state.get("theme", "dark") == "dark" else 1,
            format_func=lambda m: "☾ Dark Mode" if m == "dark" else "☀ Light Mode",
            horizontal=True,
            key="sidebar_theme_radio",
        )
        if theme_choice != st.session_state.get("theme"):
            st.session_state["theme"] = theme_choice
            if user:
                try:
                    st.session_state["current_user"] = update_user_profile(
                        user["email"], theme=theme_choice
                    )
                except Exception:
                    pass
            st.rerun()

        if user:
            st.divider()
            portal_label = "Doctor Portal" if user.get("account_type") == "doctor" else "User Portal"
            st.markdown(f"**{user['full_name']}**")
            st.caption(f"{portal_label} · {user['role']}")
            if st.button("Sign Out", use_container_width=True, type="secondary"):
                logout_token(st.session_state.get("auth_token"))
                log_audit(user["email"], "Sign Out (Streamlit)", "Session closed", category="auth")
                st.session_state["auth_token"] = None
                st.session_state["current_user"] = None
                st.session_state["latest_result"] = None
                st.rerun()


def require_auth_gate() -> dict:
    init_session_defaults()
    token = st.session_state.get("auth_token")
    user = authenticate_token(token) if token else None
    st.session_state["current_user"] = user
    apply_theme_css()

    if user:
        render_sidebar_controls()
        return user

    render_sidebar_controls()
    st.title("PulmoFuzzy AI · Hybrid TB Research Platform")
    st.caption("Fuzzy Symptom Representation • Random Forest • Explainable AI")
    render_safety_ribbon()

    tab_login, tab_google, tab_register, tab_reset = st.tabs(
        ["Sign In (Patient / Doctor)", "Continue with Google", "Create Account", "Forgot / Reset Password"]
    )
    with tab_login:
        login_portal = st.radio(
            "Select Login Portal",
            options=["user", "doctor"],
            format_func=lambda p: "Patient Login (Upload X-Ray & Track)" if p == "user" else "Doctor Login (Inspect Patient X-Rays)",
            horizontal=True,
            key="st_login_portal_radio",
        )
        with st.form("st_login_form"):
            email = st.text_input(
                "Email",
                placeholder="doctor@tb-lab.org" if login_portal == "doctor" else "user@tb-lab.org",
            )
            password = st.text_input("Password", type="password")
            btn_label = "Sign In to Doctor Portal" if login_portal == "doctor" else "Sign In to Patient Portal"
            submitted = st.form_submit_button(btn_label, type="primary", use_container_width=True)
        if submitted:
            try:
                res = login_user(email, password, expected_account_type=login_portal)
                st.session_state["auth_token"] = res["token"]
                st.session_state["current_user"] = res["user"]
                if res["user"].get("theme") in {"dark", "light"}:
                    st.session_state["theme"] = res["user"]["theme"]
                log_audit(res["user"]["email"], f"Sign In ({login_portal.title()} Streamlit)", "Authenticated", category="auth")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

        st.markdown("#### Quick Demo Login")
        cols = st.columns(2)
        for idx, acc in enumerate(list_demo_accounts()):
            with cols[idx % 2]:
                label = f"{'Doctor' if acc.get('account_type') == 'doctor' else 'Patient'} Demo: {acc['name']}"
                if st.button(label, key=f"demo_st_{idx}", use_container_width=True):
                    res = login_user(acc["email"], acc["password"], expected_account_type=acc.get("account_type"))
                    st.session_state["auth_token"] = res["token"]
                    st.session_state["current_user"] = res["user"]
                    log_audit(res["user"]["email"], "Demo Sign In (Streamlit)", "Authenticated", category="auth")
                    st.rerun()

    with tab_google:
        g_portal = st.radio(
            "Google Portal Access",
            options=["user", "doctor"],
            format_func=lambda p: "Patient Portal" if p == "user" else "Doctor Portal",
            horizontal=True,
            key="st_google_portal_radio",
        )
        with st.form("st_google_form"):
            g_email = st.text_input("Google Email", placeholder="yourname@gmail.com")
            g_name = st.text_input("Display Name (Optional)", placeholder="Aarav Sharma")
            g_submit = st.form_submit_button("Allow & Continue with Google", type="primary", use_container_width=True)
        if g_submit:
            try:
                res = google_login_user(g_email, full_name=g_name, account_type=g_portal)
                st.session_state["auth_token"] = res["token"]
                st.session_state["current_user"] = res["user"]
                log_audit(res["user"]["email"], f"Google Sign In ({g_portal.title()} Streamlit)", "Authenticated", category="auth")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    with tab_register:
        reg_portal = st.radio(
            "Account Type",
            options=["user", "doctor"],
            format_func=lambda p: "Patient Account" if p == "user" else "Doctor / Clinician Account",
            horizontal=True,
            key="st_reg_portal_radio",
        )
        with st.form("st_reg_form"):
            full_name = st.text_input("Full Name", placeholder="Dr. Maya Lin" if reg_portal == "doctor" else "Aarav Sharma")
            c1, c2 = st.columns(2)
            with c1:
                role = st.text_input("Role", value="Pulmonologist / Doctor" if reg_portal == "doctor" else "Patient / User")
            with c2:
                dept = st.text_input("Department", value="Pulmonary Diagnostics" if reg_portal == "doctor" else "Self-Screening Portal")
            reg_email = st.text_input("Email Address")
            reg_pass = st.text_input("Password (min 6 chars)", type="password")
            reg_submit = st.form_submit_button("Create Account & Sign In", type="primary", use_container_width=True)
        if reg_submit:
            try:
                res = register_user(reg_email, reg_pass, full_name, role=role, department=dept, account_type=reg_portal)
                st.session_state["auth_token"] = res["token"]
                st.session_state["current_user"] = res["user"]
                log_audit(res["user"]["email"], f"Register ({reg_portal.title()} Streamlit)", "Account created", category="auth")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    with tab_reset:
        with st.form("st_forgot_form"):
            f_email = st.text_input("Account Email for Reset Link", placeholder="user@tb-lab.org")
            f_btn = st.form_submit_button("Generate Reset Token")
        if f_btn:
            try:
                info = create_password_reset_token(f_email)
                st.session_state["st_reset_token"] = info["token"]
                st.success(f"Reset token generated (valid {info['expires_in_minutes']} min): `{info['token']}`")
            except ValueError as exc:
                st.error(str(exc))

        with st.form("st_reset_pw_form"):
            r_tok = st.text_input("Reset Token", value=st.session_state.get("st_reset_token", ""))
            r_new = st.text_input("New Password (min 6 chars)", type="password")
            r_btn = st.form_submit_button("Reset Password", type="primary")
        if r_btn:
            try:
                out = reset_password_with_token(r_tok, r_new)
                st.session_state["st_reset_token"] = ""
                st.success(f"Password updated for {out['email']}. Sign in on the first tab.")
            except ValueError as exc:
                st.error(str(exc))

    st.stop()
