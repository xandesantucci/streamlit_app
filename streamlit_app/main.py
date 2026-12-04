import streamlit as st
from translations import t

if "lang" not in st.session_state:
    st.session_state.lang = "pt"

try:
    if not st.user.is_logged_in:
        st.login('google')
        st.stop()
except Exception as e:
    st.error("Error: " + str(e))

page_router = st.navigation([
    st.Page("pages/CALENDAR.py", title="📅 " + t("calendar", st.session_state.lang)),
    st.Page("pages/GYM.py", title="💪 " + t("gym_title", st.session_state.lang)),
    st.Page("pages/DIET.py", title="🥗 " + t("diet_title", st.session_state.lang)),
    st.Page("pages/SETTINGS.py", title="⚙️ " + t("settings_title", st.session_state.lang)),
])

with st.sidebar:
    st.markdown("""
        <style>
        /* Estiliza o segmented control de idioma no sidebar */
        div[data-testid="stSegmentedControl"] {
            display: flex;
            justify-content: center;
            width: 100%;
        }
        div[data-testid="stSegmentedControl"] button {
            font-size: 1.15rem !important;
            padding: 8px 16px !important;
            border-radius: 8px !important;
        }
        </style>
    """, unsafe_allow_html=True)

    flag_options = ["🇧🇷 Português", "🇬🇧 English"]
    default_selected = "🇧🇷 Português" if st.session_state.lang == "pt" else "🇬🇧 English"

    selected_option = st.segmented_control(
        label="Idioma / Language",
        options=flag_options,
        default=default_selected,
        selection_mode="single",
        label_visibility="visible",
        key="lang_segmented_control"
    )

    if selected_option:
        chosen_lang = "pt" if "🇧🇷" in selected_option else "en"
        if chosen_lang != st.session_state.lang:
            st.session_state.lang = chosen_lang
            st.rerun()

    st.markdown("---")
    st.link_button('DEV: Alexandre Santucci', 'https://www.linkedin.com/in/alexandre-santucci-breves-oliveira/', width='stretch')

page_router.run()
