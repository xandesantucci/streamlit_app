import streamlit as st
import pandas as pd
from utils import get_public_tables, upsert_dataframe, get_conflict_keys
from translations import t

st.set_page_config(
    page_title=t("settings_title", st.session_state.lang),
    page_icon="⚙️",
    layout="wide",
    initial_sidebar_state="expanded"
)

lang = st.session_state.lang

st.markdown(f'<h1 class="section-header">⚙️ {t("settings_title", lang)}</h1>', unsafe_allow_html=True)
st.caption(t("settings_desc", lang))

# ── Mobile App / PWA Section ──────────────────────────────────────────────────
st.markdown("---")
st.subheader(t("settings_mobile_title", lang))
st.write(t("settings_mobile_desc", lang))

mobile_col1, mobile_col2 = st.columns([1, 1])

with mobile_col1:
    with st.expander(t("settings_android_title", lang), expanded=False):
        st.markdown(t("settings_android_steps", lang))

with mobile_col2:
    with st.expander(t("settings_ios_title", lang), expanded=False):
        st.markdown(t("settings_ios_steps", lang))

st.markdown("---")

# ── Database Sync Section ─────────────────────────────────────────────────────
st.subheader("🗄️ Atualização de Tabelas (Supabase)")

try:
    available_tables = get_public_tables()
except Exception as err:
    available_tables = ["fct_training", "dim_training", "dim_exercise"]
    st.warning(f"Não foi possível listar as tabelas automaticamente: {err}")

col_target, col_info = st.columns([1, 1])

with col_target:
    selected_table = st.selectbox(
        t("settings_target_table", lang),
        options=available_tables,
        index=0 if available_tables else None
    )

with col_info:
    if selected_table:
        try:
            primary_keys = get_conflict_keys(selected_table)
            st.info(f"🔑 **Chave Primária / Conflito:** `{', '.join(primary_keys)}`")
        except Exception:
            st.info("ℹ️ Não foram detectadas restrições explícitas de chave.")

uploaded_file = st.file_uploader(
    t("settings_file_upload", lang),
    type=["csv", "xlsx", "xls"],
    help=t("settings_upload_help", lang)
)

if uploaded_file is not None:
    try:
        file_name = uploaded_file.name.lower()
        if file_name.endswith(".csv"):
            try:
                uploaded_df = pd.read_csv(uploaded_file, sep=None, engine="python")
            except Exception:
                uploaded_file.seek(0)
                uploaded_df = pd.read_csv(uploaded_file, sep=",")
        else:
            uploaded_df = pd.read_excel(uploaded_file)

        st.subheader(t("settings_preview", lang))
        st.write(f"Total de linhas no arquivo: **{len(uploaded_df)}** | Colunas: **{len(uploaded_df.columns)}**")
        st.dataframe(uploaded_df.head(10), width='stretch')

        if st.button(t("settings_btn_update", lang), type="primary"):
            with st.spinner("Processando e atualizando dados no Supabase..."):
                try:
                    rows_updated = upsert_dataframe(selected_table, uploaded_df)
                    st.success(f"{t('settings_success', lang)} ({rows_updated} linhas processadas)")
                except Exception as update_err:
                    st.error(f"{t('settings_error', lang)} {update_err}")

    except Exception as read_err:
        st.error(f"Erro ao ler o arquivo: {read_err}")
