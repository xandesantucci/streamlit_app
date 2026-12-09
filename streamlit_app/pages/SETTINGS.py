import io
import streamlit as st
import pandas as pd
from utils import get_public_tables, upsert_dataframe, get_conflict_keys, export_table_with_dimensions, get_table_schema
from translations import t
from ocr import reconhecer_imagem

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

if selected_table:
    col_exp_btn, col_exp_dl = st.columns([1, 2])
    with col_exp_btn:
        if st.button(t("settings_export_btn", lang), key="btn_prepare_export"):
            with st.spinner("Exportando dados e conectando dimensões..."):
                try:
                    df_export, connected_dims = export_table_with_dimensions(selected_table)
                    buffer = io.BytesIO()
                    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                        df_export.to_excel(writer, index=False, sheet_name=selected_table[:31])
                    st.session_state["export_payload"] = {
                        "table": selected_table,
                        "bytes": buffer.getvalue(),
                        "rows": len(df_export),
                        "dims": connected_dims,
                    }
                except Exception as export_err:
                    st.error(f"{t('settings_export_err', lang)} {export_err}")

    payload = st.session_state.get("export_payload")
    if payload and payload.get("table") == selected_table:
        with col_exp_dl:
            st.download_button(
                label=f"{t('settings_download_btn', lang)} ({payload['rows']} linhas)",
                data=payload["bytes"],
                file_name=f"{selected_table}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="btn_download_xlsx",
            )
        if payload["dims"]:
            st.caption(f"{t('settings_export_dims', lang)} `{', '.join(payload['dims'])}`")
        else:
            st.caption(t("settings_export_none", lang))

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

        schema_info = get_table_schema(selected_table)
        target_cols = [c for c in schema_info["all_columns"] if c in uploaded_df.columns]
        extra_cols = [c for c in uploaded_df.columns if c not in schema_info["all_columns"]]
        missing_required = [c for c in schema_info["required_columns"] if c not in uploaded_df.columns]

        st.write(
            f"Total de linhas no arquivo: **{len(uploaded_df)}** | "
            f"Colunas da tabela `{selected_table}` encontradas: **{len(target_cols)}**"
        )
        if extra_cols:
            st.info(
                f"ℹ️ Colunas extras (de outras tabelas/dimensões) serão ignoradas na atualização: "
                f"`{', '.join(map(str, extra_cols))}`"
            )
        if missing_required:
            st.error(
                f"❌ Faltam colunas obrigatórias para `{selected_table}`: "
                f"`{', '.join(missing_required)}`"
            )

        st.dataframe(uploaded_df[target_cols].head(10) if target_cols else uploaded_df.head(10), width='stretch')

        if st.button(t("settings_btn_update", lang), type="primary", disabled=bool(missing_required)):
            with st.spinner("Processando e atualizando dados no Supabase..."):
                try:
                    rows_updated = upsert_dataframe(selected_table, uploaded_df)
                    st.success(f"{t('settings_success', lang)} ({rows_updated} linhas processadas)")
                except Exception as update_err:
                    st.error(f"{t('settings_error', lang)} {update_err}")

    except Exception as read_err:
        st.error(f"Erro ao ler o arquivo: {read_err}")

    
arquivo = st.file_uploader(
    "Selecione o relatório Fitdays",
    type=["jpg", "jpeg", "png"]
)

if arquivo is not None:

    st.subheader("Imagem enviada")

    st.image(
        arquivo,
        caption="Relatório Fitdays",
        width=500
    )

    if st.button("🔍 Processar relatório"):

        with st.spinner("Reconhecendo informações..."):

            try:
                dados = reconhecer_imagem(arquivo)

                if dados:

                    
                    st.subheader("Textos identificados")

                    df = pd.DataFrame(dados)

                    st.dataframe(
                        df,
                        use_container_width=True,
                        height=600
                    )

                    # Mostrar todo o texto reconhecido
                    texto_completo = "\n".join(
                        item["texto"] for item in dados
                    )

                    with st.expander("Visualizar texto completo do OCR"):
                        st.text(texto_completo)

                    # Permitir baixar os resultados
                    st.download_button(
                        "Baixar resultado do OCR",
                        data=texto_completo,
                        file_name="resultado_ocr.txt",
                        mime="text/plain"
                    )


            except Exception as erro:

                st.error(f"Erro no processamento: {erro}")
