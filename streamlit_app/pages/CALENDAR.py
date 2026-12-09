import pandas as pd
import streamlit as st
from streamlit_calendar import calendar
from datetime import date
import colorsys
from utils import select_all, select_fact_with_dimensions
from translations import t

GYM_PAGE = "pages/GYM.py"

# ----------------------------------------------------------------------
# 1. Data Preparation
# ----------------------------------------------------------------------

def prepare_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["dt_ymd"] = pd.to_datetime(df["dt_ymd"]).dt.date
    return df


def get_color_by_group(letter: str) -> str:
    """Generates a deterministic hex color from the group letter."""
    if not letter:
        return "#888888"
    index = ord(letter.upper()[0]) - ord("A")
    hue = (index * 0.15) % 1.0
    r, g, b = colorsys.hsv_to_rgb(hue, 0.55, 0.85)
    return f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"


def get_rotation_order(df_dim: pd.DataFrame) -> list:
    if df_dim.empty:
        return []

    order = (
        df_dim.groupby("group")["nbr_training"]
        .max()
        .sort_index()
        .index.tolist()
    )
    return order


def get_next_group(df_fact: pd.DataFrame, df_dim: pd.DataFrame):
    if df_fact.empty or df_dim.empty:
        return None

    rotation = get_rotation_order(df_dim)
    if not rotation:
        return None

    # Latest record in fact table
    last_row = df_fact.sort_values("dt_ymd").iloc[-1]
    last_group = last_row["group"]

    try:
        index = rotation.index(last_group)
    except ValueError:
        return rotation[0]

    next_group = rotation[(index + 1) % len(rotation)]
    return next_group


def get_daily_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Returns trained group/number per day."""
    return df[["dt_ymd", "group", "nbr_training"]].drop_duplicates().reset_index(drop=True)


def get_suggested_workout_details(df: pd.DataFrame, group: str) -> pd.DataFrame:
    """Returns series/exercises of the latest registered training for the given group."""
    if not group:
        return pd.DataFrame()

    df_group = df[df["group"] == group]
    if df_group.empty:
        return pd.DataFrame()

    last_number = df_group["nbr_training"].max()
    workout = df_group[df_group["nbr_training"] == last_number]
    if "order_exercise" in workout.columns:
        workout = workout.sort_values("order_exercise")
    return workout


# ----------------------------------------------------------------------
# 2. Calendar Events Construction
# ----------------------------------------------------------------------

def build_events(df: pd.DataFrame, suggested_group: str) -> list[dict]:
    summary = get_daily_summary(df)
    today = date.today()
    trained_today = today in df["dt_ymd"].values

    events = []
    for _, row in summary.iterrows():
        color = get_color_by_group(row["group"])
        events.append(
            {
                "title": f"- {row['group']} -",
                "start": row["dt_ymd"].isoformat(),
                "end": row["dt_ymd"].isoformat(),
                "color": color,
                "textColor": "#030303",
                "extendedProps": {"group": row["group"], "number": row["nbr_training"]},
            }
        )

    # Suggestion event for today if no training registered yet
    if not trained_today and suggested_group:
        events.append(
            {
                "title": f"⭐ {suggested_group}",
                "start": today.isoformat(),
                "end": today.isoformat(),
                "color": "#444444",
                "textColor": "#FFFFFF",
                "extendedProps": {"sugestao": True, "group": suggested_group},
            }
        )

    return events


# ----------------------------------------------------------------------
# 3. Streamlit Page
# ----------------------------------------------------------------------

def render_calendar_page(df: pd.DataFrame, df_dim: pd.DataFrame):
    st.title(t("calendar", st.session_state.lang))

    if df.empty:
        st.info("Nenhum treino encontrado ainda.")
        return

    df = prepare_dataframe(df)
    suggestion = get_next_group(df, df_dim)

    today = date.today()
    trained_today = today in df["dt_ymd"].values

    st.metric("Hoje", today.strftime("%d/%m/%Y"))
    if trained_today:
        today_group = df.loc[df["dt_ymd"] == today, "group"].iloc[0]
        st.success(f"Treino de hoje: **{today_group}**")
    elif suggestion:
        st.warning(f"Próximo treino: **{suggestion}**")

    events = build_events(df, suggestion)

    calendar_options = {
        "initialView": "dayGridWeek",
        "initialDate": today.isoformat(),
        "locale": "pt-br",
        "firstDay": 1,
        "height": 250,
        "headerToolbar": {
            "left": "prev,next today",
            "center": "title",
            "right": "dayGridWeek,dayGridMonth",
        },
    }

    calendar_state = calendar(
        events=events,
        options=calendar_options,
        key="calendario_treinos",
    )

    # ------------------------------------------------------------------
    # Clicked Day Detail / Navigation
    # ------------------------------------------------------------------
    selected_date = None
    if calendar_state and calendar_state.get("callback") == "dateClick":
        selected_date = pd.to_datetime(
            calendar_state["dateClick"]["date"]
        ).date()

        # Redireciona para GYM apenas se for hoje e ainda não tiver treinado hoje
        if selected_date == today and not trained_today and suggestion:
            st.session_state["grupo_sugerido"] = suggestion
            suggested_workout = get_suggested_workout_details(df, suggestion)
            if not suggested_workout.empty and "nbr_training" in suggested_workout.columns:
                st.session_state["treino_selecionado"] = int(suggested_workout["nbr_training"].max())
            st.switch_page(GYM_PAGE)
            return

    elif calendar_state and calendar_state.get("callback") == "eventClick":
        clicked_event = calendar_state["eventClick"]["event"]
        selected_date = pd.to_datetime(clicked_event["start"]).date()
        props = clicked_event.get("extendedProps", {})

        # Redireciona para GYM apenas se for o evento de sugestão (hoje e não treinado)
        if props.get("sugestao") and selected_date == today and not trained_today:
            suggested_group = props.get("group")
            suggested_workout = get_suggested_workout_details(df, suggested_group)

            st.session_state["grupo_sugerido"] = suggested_group
            if not suggested_workout.empty and "nbr_training" in suggested_workout.columns:
                st.session_state["treino_selecionado"] = int(suggested_workout["nbr_training"].max())
            st.session_state["treino_sugerido"] = suggested_workout.to_dict("records")
            st.switch_page(GYM_PAGE)
            return

    if selected_date:
        st.subheader(f"Detalhes de {selected_date.strftime('%d/%m/%Y')}")
        day_df = df[df["dt_ymd"] == selected_date]

        if day_df.empty and selected_date == today and suggestion:
            st.write(f"Nenhum treino lançado ainda. Sugestão: **Treino {suggestion}**")
        elif day_df.empty:
            st.write("Sem treino registrado nesse dia.")
        else:
            cols = ["type", "exercise", "series", "rep", "weight"]
            cols = [c for c in cols if c in day_df.columns]
            st.dataframe(
                day_df.sort_values("order_exercise")[cols].rename(
                    columns={
                        "type": "Grupo Muscular",
                        "exercise": "Exercício",
                        "series": "Séries",
                        "rep": "Reps",
                        "weight": "Carga (kg)",
                    }
                ),
                hide_index=True,
                width='stretch',
            )


# ----------------------------------------------------------------------
# App Execution
# ----------------------------------------------------------------------
if __name__ == "__main__":
    st.set_page_config(page_icon="📅", page_title=t("calendar", st.session_state.lang), layout="wide")
    df_dim = pd.DataFrame(select_all("dim_training"))
    df = pd.DataFrame(select_fact_with_dimensions("fct_training", ["dim_training", "dim_exercise"]))

    render_calendar_page(df, df_dim)
