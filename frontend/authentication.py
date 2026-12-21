"""Streamlit login gate; no anonymous access to the analytics workspace."""
import streamlit as st
from access_control import identity_owner
from access_requests import show_access_request_form


def require_login():
    try:
        auth = st.secrets["auth"]
        metadata_url = auth["server_metadata_url"]
        issuer = metadata_url.removesuffix("/.well-known/openid-configuration")
        client_id = auth["client_id"]
        if not metadata_url.endswith("/.well-known/openid-configuration"):
            raise ValueError("Invalid OIDC discovery URL")
    except Exception:
        st.title("RetailFlow Analytics")
        st.info("The secure workspace is being configured.")
        st.stop()

    if not st.user.is_logged_in:
        st.title("RetailFlow Analytics")
        st.write("Sign in with your invited account to access the analytics workspace.")
        provider_logout = st.secrets.get("retailflow", {}).get("logout_url")
        if provider_logout:
            st.link_button("Clear the previous sign-in session", provider_logout)
        if st.button("Sign in", type="primary"):
            st.login()
        show_access_request_form()
        st.stop()

    try:
        owner = identity_owner(st.user.to_dict(), issuer, client_id)
    except PermissionError:
        st.warning("Your session has expired. Please sign in again.")
        if st.button("Return to sign in"):
            st.logout()
        st.stop()

    # Never reuse one identity's Streamlit session data for another identity.
    if st.session_state.get("account_owner") != owner:
        st.session_state.clear()
        st.session_state["account_owner"] = owner
    return owner
