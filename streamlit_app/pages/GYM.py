import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
from utils import st_write_justify, update_github_json, select_all, insert_one, select_fact_with_dimensions
import time
import numpy as np
import plotly.express as px
from translations import t

st.set_page_config(
    page_title=t("gym_title", st.session_state.lang),
    page_icon="💪",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.markdown('<h1 class="section-header">' + "💪" + t("gym_title", st.session_state.lang) + '</h1>', unsafe_allow_html=True)

df_raw = pd.DataFrame(select_fact_with_dimensions("fct_training", ["dim_training", "dim_exercise"]))
df = df_raw.copy()
lang = st.session_state.lang

col1, col2, col3 = st.columns([1, 1, 1])

# Handle training and group passed from other pages (e.g. CALENDAR)
training_options = np.sort(df['nbr_training'].unique())[::-1]
training_index = 0
if "treino_selecionado" in st.session_state and st.session_state["treino_selecionado"] is not None:
    matched_training = np.where(training_options == st.session_state["treino_selecionado"])[0]
    if len(matched_training) > 0:
        training_index = int(matched_training[0])
    st.session_state["treino_selecionado"] = None

with col1:
    selected_training = st.selectbox(
        t("gym_training", lang),
        options=training_options,
        index=training_index,
        key="select_traine_page"
    )
    df = df[df['nbr_training'] == selected_training]

with col2:
    group_options = np.sort(df['group'].unique())
    group_index = 0
    if "grupo_sugerido" in st.session_state and st.session_state["grupo_sugerido"] is not None:
        matched_group = np.where(group_options == st.session_state["grupo_sugerido"])[0]
        if len(matched_group) > 0:
            group_index = int(matched_group[0])
        st.session_state["grupo_sugerido"] = None

    selected_group = st.selectbox(t("gym_series", lang), group_options, index=group_index)
    df = df[df['group'] == selected_group]

with col3:
    rest_seconds = st.number_input(t("gym_break", lang), value=60, step=5)

latest_exercises = df.groupby('exercise').tail(3)

# Create ranking within exercise
latest_exercises['order_rank'] = latest_exercises.groupby(['exercise', 'nbr_series', 'order_exercise']).cumcount() + 1

# Pivot
result = latest_exercises.pivot(
    index=['exercise', 'nbr_series', 'order_exercise'],
    columns='order_rank',
    values='weight'
).reset_index()

result = result.sort_values(['order_exercise']).reset_index(drop=True)

try:
    result.columns = [
        'Exercise',
        'Series',
        'order_exercise',
        '3 Weeks',
        'Last',
        'Now'
    ]
except Exception:
    try:
        result.columns = [
            'Exercise',
            'Series',
            'order_exercise',
            'Last',
            'Now'
        ]
    except Exception:
        result.columns = [
            'Exercise',
            'Series',
            'order_exercise',
            'Now'
        ]

try:
    result['Dif'] = result['Now'] - result['Last']
except Exception:
    result['Dif'] = 0

try:
    result['Proposition'] = np.where(
        result['Dif'] == 0,
        (result['Now'] - result['3 Weeks']),
        result['Dif']
    )
except Exception:
    result['Proposition'] = 0

result['Proposition'] = np.where(
    result['Proposition'] == 0,
    result['Now'] * 1.08,
    result['Now']
)

result['Exercise'] = result['Exercise'].str.capitalize()

if "historico" not in st.session_state:
    st.session_state.historico = []

if "saved" not in st.session_state:
    st.session_state.saved = []


for exercise in result['Exercise'].unique():
    df_exercise_info = df[df['exercise'] == exercise.lower()]
    series_val = ""
    reps_val = ""
    if not df_exercise_info.empty:
        first_info = df_exercise_info.iloc[0]
        if "nbr_series" in df_exercise_info.columns and pd.notna(first_info["nbr_series"]):
            series_val = str(first_info["nbr_series"])
        elif "series" in df_exercise_info.columns and pd.notna(first_info["series"]):
            series_val = str(first_info["series"])

        raw_reps = None
        if "repetitions" in df_exercise_info.columns and pd.notna(first_info["repetitions"]):
            raw_reps = first_info["repetitions"]
        elif "rep" in df_exercise_info.columns and pd.notna(first_info["rep"]):
            raw_reps = first_info["rep"]
        elif "reps" in df_exercise_info.columns and pd.notna(first_info["reps"]):
            raw_reps = first_info["reps"]

        if raw_reps is not None:
            try:
                reps_val = str(int(float(raw_reps)))
            except (ValueError, TypeError):
                reps_val = str(raw_reps)

    if series_val and reps_val:
        expander_title = f"{exercise} [{series_val} - {reps_val}]"
    elif series_val:
        expander_title = f"{exercise} [{series_val}]"
    else:
        expander_title = exercise

    with st.expander(expander_title, key=f'my_expander_id_{exercise}'):
        done_placeholder = st.empty()
        timer_placeholder = st.empty()

        # col1, col2, col3, col4, col5 = st.columns([1, 1, 2.5, 2.5, 1])
        col1, col2, col3, col5 = st.columns([0.7, 0.75, 2.5, 1])

    
        with col1:
            st.markdown("""
            <style>
            .center-column {
                display: flex;
                justify-content: center;
            }
            </style>
            """, unsafe_allow_html=True)

            if st.button(t("gym_start", lang), key=f'exercise_button_id_{exercise}', width='stretch'):
                end_time = datetime.now() + timedelta(seconds=rest_seconds) - timedelta(hours=3)

                for i in range(rest_seconds, -1, -1):
                    mins, secs = divmod(i, 60)
                    timer_placeholder.markdown(
                        f"""
                        <h1 style='text-align:center;font-size:50px;'>
                            {mins:02d}:{secs:02d}
                        </h1>
                        """,
                        unsafe_allow_html=True
                    )
                    time.sleep(1)
                st.session_state.historico.append(f'exercise_button_id_{exercise}')

        performed_count = st.session_state.historico.count(f'exercise_button_id_{exercise}')

        df_result = result[['Exercise', 'Now', 'Proposition']]
        df_result = df_result[df_result['Exercise'] == exercise]
        df_result['Performed'] = performed_count

        with col2:
            new_weight = st.number_input(
                t("gym_weight", lang),
                value=df_result['Now'].iloc[0],
                step=0.5,
                key=f'exercise_number_id_{exercise}'
            )

        fct_cd_training = df['cd_training'][df['exercise'] == exercise.lower()].reset_index(drop=True).iloc[0]
        fct_dt_ymd = df['dt_ymd'][df['exercise'] == exercise.lower()].reset_index(drop=True).iloc[0]

        data_fct_update = {
            'dt_ymd': datetime.now().strftime('%Y-%m-%d'),
            'cd_training': fct_cd_training,
            'weight': new_weight
        }

        df_exercise_data = result[result['Exercise'] == exercise].reset_index()
        target_series = df_exercise_data['Series'].iloc[0]

        if target_series == st.session_state.historico.count(f'exercise_button_id_{exercise}'):
            st.write('Updating...')
            insert_one("fct_training", data_fct_update)
            st.write('Done')
            st.session_state.historico = []

        with col3:
            if pd.isna(df_result['Now'].iloc[0]):
                st.metric("🏋️ Peso", "-", border=True)
            else:
                st.metric("🏋️ Peso", f"{df_result['Now'].iloc[0]:.1f} kg",delta= f"{df_result['Proposition'].iloc[0]:.1f} kg",delta_description='🎯 Meta', border=True)
                
        # with col4:
        #     if pd.isna(df_result['Proposition'].iloc[0]):
        #         st.metric("🎯 Meta", "-", border=True)
        #     else:
        #         st.metric("🎯 Meta", f"{df_result['Proposition'].iloc[0]:.1f} kg", delta='8%', width="stretch", height="content", border=True)

        with col5:
            st.markdown("""
            <style>
            .center-column {
                display: flex;
                justify-content: center;
                align-items:center;
            }
            </style>
            """, unsafe_allow_html=True)

            st.button(
                t("gym_save", lang),
                key=f'save_button_id_{exercise}',
                on_click=insert_one,
                args=("fct_training", data_fct_update),
                # width='stretch'
               
            )

        # Verifica se existe registro para este exercício na data de hoje
        today_str = datetime.now().strftime('%Y-%m-%d')
        exercise_done_today = False
        if 'dt_ymd' in df_raw.columns:
            df_ex_records = df_raw[df_raw['exercise'] == exercise.lower()]
            if not df_ex_records.empty:
                dates_str = pd.to_datetime(df_ex_records['dt_ymd']).dt.strftime('%Y-%m-%d')
                exercise_done_today = today_str in dates_str.values

        try:
            total_series = max(1, int(float(target_series))) if pd.notna(target_series) else 1
        except (ValueError, TypeError):
            total_series = 1

        filled_series = total_series if exercise_done_today else min(performed_count, total_series)

        dots_html = "".join(
            f'<span style="width:15px;height:15px;border-radius:50%;display:inline-block;'
            + (
                'background-color:#22c55e;border:1.5px solid #16a34a;'
                if idx < filled_series
                else 'background-color:transparent;border:1.5px solid rgba(148,163,184,0.6);'
            )
            + '"></span>'
            for idx in range(total_series)
        )

        done_placeholder.markdown(
            f"""
            <div style="display:flex;align-items:center;gap:10px;margin-bottom:8px;">
                <span style="font-size:0.85rem;font-weight:500;">{t("gym_done", lang)}:</span>
                <div style="display:flex;flex-wrap:wrap;align-items:center;gap:6px;">
                    {dots_html}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


try:
    result_dataframe = result[['Exercise', '3 Weeks', 'Last', 'Now', 'Dif']]
except Exception:
    try:
        result_dataframe = result[['Exercise', 'Last', 'Now', 'Dif']]
    except Exception:
        result_dataframe = result[['Exercise', 'Now', 'Dif']]


st.dataframe(
    result_dataframe.style.format({
        '3 Weeks': '{:.1f}',
        'Last': '{:.1f}',
        'Now': '{:.1f}',
        'Dif': '{:.1f}'
    }).highlight_between('Dif', left=0.1, right=10, color='green'),
    hide_index=True,
    height=(len(result_dataframe) + 1) * 36,
    column_config={
        "Exercise": st.column_config.TextColumn(width="medium"),
        "3 Weeks": st.column_config.NumberColumn(width="small"),
        "Last": st.column_config.NumberColumn(width="small"),
        "Now": st.column_config.NumberColumn(width="small"),
        "Dif": st.column_config.NumberColumn(width="small"),
    }
)
