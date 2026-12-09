import re
import streamlit as st
import requests
import json
import base64
import pandas as pd
import psycopg2
from psycopg2.extras import execute_values
from contextlib import contextmanager
import tomllib
from pathlib import Path
from functools import lru_cache
import os
from psycopg2 import sql

# ─────────────────────────────────────────────
# CONFIG.TOML READING
# ─────────────────────────────────────────────

def get_db_config() -> dict:
    """Reads database configuration from st.secrets (production) or local toml file (development)."""
    try:
        # Production: st.secrets available
        return {
            "host":            st.secrets["SUPABASE_HOST"],
            "port":            st.secrets.get("SUPABASE_PORT", "6543"),
            "dbname":          st.secrets.get("SUPABASE_DBNAME", "postgres"),
            "user":            st.secrets.get("SUPABASE_USER", "postgres.qyzfchjuhljfkgmjlwcs"),
            "password":        st.secrets["SUPABASE_PASSWORD"],
            "sslmode":         "require",
            "connect_timeout": 10,
        }
    except Exception:
        # Local: read from toml file
        config_path = Path("folder_gitignore/config_app.toml")
        with open(config_path, "rb") as f:
            config = tomllib.load(f)
        return {
            "host":            config["SUPABASE_HOST"],
            "port":            config.get("SUPABASE_PORT", "6543"),
            "dbname":          config.get("SUPABASE_DBNAME", "postgres"),
            "user":            config.get("SUPABASE_USER", "postgres.qyzfchjuhljfkgmjlwcs"),
            "password":        config["SUPABASE_PASSWORD"],
            "sslmode":         "require",
            "connect_timeout": 10,
        }

DB_CONFIG = get_db_config()

# ─────────────────────────────────────────────
# CONNECTION MANAGER
# ─────────────────────────────────────────────
@contextmanager
def get_connection():
    """Opens and closes database connection automatically."""
    conn = None
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        yield conn
        conn.commit()
    except psycopg2.OperationalError as e:
        print(f"[ERROR] Connection failed: {e}")
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        print(f"[ERROR] Transaction rolled back: {e}")
        raise
    finally:
        if conn:
            conn.close()


def _get_table_columns(cur, table: str) -> list[str]:
    """Returns the column names of a database table."""
    cur.execute(sql.SQL("SELECT * FROM {} LIMIT 0").format(sql.Identifier(table)))
    return [desc[0] for desc in cur.description]


def select_fact_with_dimensions(fact_table: str, dimension_tables: list[str]) -> list[dict]:
    """
    Returns the fact table joined with dimensions (LEFT JOIN).
    Each dimension is linked to any already included table by matching 'cd_*' keys.
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            fact_columns = _get_table_columns(cur, fact_table)

            select_parts = [
                sql.SQL("f.{}").format(sql.Identifier(c)) for c in fact_columns
            ]
            used_names = set(fact_columns)
            joins = []

            # Linked tables: (name, alias, columns) -> starts with fact table
            linked_tables = [(fact_table, "f", fact_columns)]
            pending_dimensions = list(dimension_tables)
            counter = 0

            while pending_dimensions:
                progress = False

                for dim in list(pending_dimensions):
                    dim_columns = _get_table_columns(cur, dim)

                    # Look for first linked table with matching cd_* key
                    parent = None
                    for parent_name, parent_alias, parent_cols in linked_tables:
                        keys = [
                            c for c in dim_columns
                            if c.lower().startswith("cd_") and c in parent_cols
                        ]
                        if keys:
                            parent = (parent_alias, keys)
                            break

                    if parent is None:
                        continue  # Try next round

                    parent_alias, keys = parent
                    alias = f"d{counter}"
                    counter += 1

                    join_condition = sql.SQL(" AND ").join(
                        sql.SQL("{p}.{c} = {a}.{c}").format(
                            p=sql.Identifier(parent_alias),
                            c=sql.Identifier(k),
                            a=sql.Identifier(alias),
                        )
                        for k in keys
                    )
                    joins.append(
                        sql.SQL("LEFT JOIN {t} AS {a} ON {cond}").format(
                            t=sql.Identifier(dim),
                            a=sql.Identifier(alias),
                            cond=join_condition,
                        )
                    )

                    for col in dim_columns:
                        if col in keys or (col.lower().startswith("cd_") and col in used_names):
                            continue
                        name = col if col not in used_names else f"{dim}_{col}"
                        used_names.add(name)
                        select_parts.append(
                            sql.SQL("{a}.{c} AS {n}").format(
                                a=sql.Identifier(alias),
                                c=sql.Identifier(col),
                                n=sql.Identifier(name),
                            )
                        )

                    linked_tables.append((dim, alias, dim_columns))
                    pending_dimensions.remove(dim)
                    progress = True

                if not progress:
                    raise ValueError(
                        f"Could not find common 'cd_*' key to link: {pending_dimensions}"
                    )

            query = sql.SQL("SELECT {cols} FROM {fact_table} AS f {joins}").format(
                cols=sql.SQL(", ").join(select_parts),
                fact_table=sql.Identifier(fact_table),
                joins=sql.SQL(" ").join(joins),
            )

            cur.execute(query)
            return_columns = [desc[0] for desc in cur.description]
            rows = cur.fetchall()

    return [dict(zip(return_columns, row)) for row in rows]


# Backward compatibility alias
select_fato_com_dimensoes = select_fact_with_dimensions


# ─────────────────────────────────────────────
# READ FUNCTIONS
# ─────────────────────────────────────────────
def select_all(table: str, columns: list[str] = None) -> list[dict]:
    """Returns all rows from a table as a list of dictionaries."""
    cols = ", ".join(columns) if columns else "*"
    query = f"SELECT {cols} FROM {table}"

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query)
            return_columns = [desc[0] for desc in cur.description]
            rows = cur.fetchall()

    return [dict(zip(return_columns, row)) for row in rows]


# ─────────────────────────────────────────────
# INSERT FUNCTIONS
# ─────────────────────────────────────────────
@lru_cache(maxsize=None)
def get_conflict_keys(table: str) -> tuple[str, ...]:
    """Finds primary key or UNIQUE index columns for the table. Result is cached."""
    schema, _, table_name = table.rpartition(".")
    schema = schema or "public"

    query = """
        SELECT a.attname
        FROM pg_index i
        JOIN pg_attribute a
          ON a.attrelid = i.indrelid
         AND a.attnum = ANY(i.indkey)
        WHERE i.indrelid = to_regclass(%s)
          AND {cond}
        ORDER BY array_position(i.indkey::int2[], a.attnum)
    """
    identifier = f'"{schema}"."{table_name}"'

    with get_connection() as conn:
        with conn.cursor() as cur:
            # 1) Try primary key
            cur.execute(query.format(cond="i.indisprimary"), (identifier,))
            cols = [r[0] for r in cur.fetchall()]

            # 2) Fallback: first non-partial unique index
            if not cols:
                cur.execute(
                    query.format(cond="i.indisunique AND i.indpred IS NULL")
                    .replace("ORDER BY", "ORDER BY i.indexrelid, "),
                    (identifier,),
                )
                rows = cur.fetchall()
                cols = [r[0] for r in rows]

    if not cols:
        raise ValueError(f"Table '{table}' has no primary key or UNIQUE index.")
    return tuple(cols)


def get_public_tables() -> list[str]:
    """Returns a list of all public table names in the database."""
    query = """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'public'
          AND table_type = 'BASE TABLE'
        ORDER BY table_name;
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query)
            return [row[0] for row in cur.fetchall()]


def get_connected_dimension_tables(base_table: str) -> list[str]:
    """
    Discovers dimension tables ('dim_*') linked directly or transitively to base_table
    via foreign keys, primary keys, or matching 'cd_*' columns.
    """
    public_tables = get_public_tables()
    dim_candidates = [t for t in public_tables if t != base_table and t.lower().startswith("dim_")]
    if not dim_candidates:
        return []

    fk_query = """
        SELECT tc.table_name AS source_table, ccu.table_name AS target_table
        FROM information_schema.table_constraints AS tc
        JOIN information_schema.constraint_column_usage AS ccu
          ON ccu.constraint_name = tc.constraint_name
         AND ccu.table_schema = tc.table_schema
        WHERE tc.constraint_type = 'FOREIGN KEY'
          AND tc.table_schema = 'public';
    """

    with get_connection() as conn:
        with conn.cursor() as cur:
            linked_tables = {base_table}
            linked_cols = set(_get_table_columns(cur, base_table))

            cur.execute(fk_query)
            fk_edges = cur.fetchall()

            dim_columns_map = {dim: _get_table_columns(cur, dim) for dim in dim_candidates}

    dim_pks = {}
    for dim in dim_candidates:
        try:
            dim_pks[dim] = list(get_conflict_keys(dim))
        except Exception:
            dim_pks[dim] = []

    connected = []
    remaining = list(dim_candidates)

    while remaining:
        progressed = False
        for dim in list(remaining):
            dim_cols = dim_columns_map[dim]
            has_fk = any(src in linked_tables and tgt == dim for src, tgt in fk_edges)
            pk_cols = dim_pks.get(dim, [])
            has_pk_match = bool(pk_cols) and all(c in linked_cols for c in pk_cols)
            has_cd_match = not pk_cols and any(
                c.lower().startswith("cd_") and c in linked_cols for c in dim_cols
            )

            if has_fk or has_pk_match or has_cd_match:
                connected.append(dim)
                linked_tables.add(dim)
                linked_cols.update(dim_cols)
                remaining.remove(dim)
                progressed = True

        if not progressed:
            break

    return connected


def export_table_with_dimensions(base_table: str) -> tuple[pd.DataFrame, list[str]]:
    """
    Loads base_table joined with all connected dimension tables and returns
    (DataFrame, list of connected dimension table names).
    """
    connected_dims = get_connected_dimension_tables(base_table)
    if connected_dims:
        rows = select_fact_with_dimensions(base_table, connected_dims)
    else:
        rows = select_all(base_table)

    df_export = pd.DataFrame(rows)
    for col in df_export.columns:
        if isinstance(df_export[col].dtype, pd.DatetimeTZDtype):
            df_export[col] = df_export[col].dt.tz_localize(None)

    return df_export, connected_dims


def get_table_schema(table: str) -> dict:
    """
    Returns metadata for the target table:
    - 'all_columns': all column names in ordinal order
    - 'conflict_keys': primary key / unique conflict key columns
    - 'required_columns': conflict keys plus NOT NULL columns without default/identity
    """
    schema, _, table_name = table.rpartition(".")
    schema = schema or "public"

    query = """
        SELECT column_name, is_nullable, column_default, is_identity
        FROM information_schema.columns
        WHERE table_schema = %s
          AND table_name = %s
        ORDER BY ordinal_position;
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (schema, table_name))
            rows = cur.fetchall()

    if not rows:
        raise ValueError(f"Table '{table}' not found or has no columns.")

    all_columns = [r[0] for r in rows]
    conflict_keys = list(get_conflict_keys(table))
    not_null_no_default = [
        col for col, is_nullable, col_default, is_identity in rows
        if is_nullable == "NO" and col_default is None and is_identity != "YES"
    ]

    required_columns = []
    for col in conflict_keys + not_null_no_default:
        if col not in required_columns:
            required_columns.append(col)

    return {
        "all_columns": all_columns,
        "conflict_keys": conflict_keys,
        "required_columns": required_columns,
    }


def upsert_dataframe(table: str, df: pd.DataFrame, batch_size: int = 500) -> int:
    """
    Inserts or updates multiple rows from a DataFrame into the target table,
    validating required columns and ignoring extra columns not in the target table.
    Returns the number of rows processed.
    """
    if df.empty:
        return 0

    schema = get_table_schema(table)
    conflict_keys = schema["conflict_keys"]
    missing_required = [col for col in schema["required_columns"] if col not in df.columns]
    if missing_required:
        raise ValueError(
            f"Missing required columns for table '{table}': {missing_required}"
        )

    columns = [col for col in schema["all_columns"] if col in df.columns]
    df_filtered = df[columns]

    def sanitize(val):
        if hasattr(val, "item"):
            return val.item()
        if pd.isna(val):
            return None
        return val

    # Sanitize dataframe using only target table columns
    records = df_filtered.to_dict(orient="records")
    sanitized_records = [
        {k: sanitize(v) for k, v in row.items()}
        for row in records
    ]

    table_identifier = sql.SQL(".").join(sql.Identifier(p) for p in table.split("."))
    column_identifiers = sql.SQL(", ").join(sql.Identifier(k) for k in columns)
    conflict_identifiers = sql.SQL(", ").join(sql.Identifier(k) for k in conflict_keys)

    update_fields = [k for k in columns if k not in conflict_keys]
    if update_fields:
        action = sql.SQL("DO UPDATE SET {}").format(
            sql.SQL(", ").join(
                sql.SQL("{0} = EXCLUDED.{0}").format(sql.Identifier(k)) for k in update_fields
            )
        )
    else:
        action = sql.SQL("DO NOTHING")

    query_template = sql.SQL(
        "INSERT INTO {} ({}) VALUES %s ON CONFLICT ({}) {}"
    ).format(table_identifier, column_identifiers, conflict_identifiers, action)

    total_rows = len(sanitized_records)
    with get_connection() as conn:
        with conn.cursor() as cur:
            for i in range(0, total_rows, batch_size):
                batch = sanitized_records[i:i + batch_size]
                batch_values = [
                    [row[col] for col in columns]
                    for row in batch
                ]
                execute_values(cur, query_template.as_string(conn), batch_values)

    return total_rows


def insert_one(table: str, data: dict) -> None:
    """Inserts or updates a record using the table's PK as conflict key."""
    def sanitize(val):
        if hasattr(val, "item"):
            return val.item()
        if pd.isna(val):
            return None
        return val

    sanitized_data = {k: sanitize(v) for k, v in data.items()}
    conflict_keys = get_conflict_keys(table)

    missing_keys = [c for c in conflict_keys if c not in sanitized_data]
    if missing_keys:
        raise ValueError(f"Missing key columns {missing_keys} in 'data'.")

    table_identifier = sql.SQL(".").join(sql.Identifier(p) for p in table.split("."))
    columns = sql.SQL(", ").join(sql.Identifier(k) for k in sanitized_data)
    placeholders = sql.SQL(", ").join(sql.Placeholder() * len(sanitized_data))
    conflict_columns = sql.SQL(", ").join(sql.Identifier(k) for k in conflict_keys)

    update_fields = [k for k in sanitized_data if k not in conflict_keys]
    if update_fields:
        action = sql.SQL("DO UPDATE SET {}").format(
            sql.SQL(", ").join(
                sql.SQL("{0} = EXCLUDED.{0}").format(sql.Identifier(k)) for k in update_fields
            )
        )
    else:
        action = sql.SQL("DO NOTHING")

    query = sql.SQL(
        "INSERT INTO {} ({}) VALUES ({}) ON CONFLICT ({}) {}"
    ).format(table_identifier, columns, placeholders, conflict_columns, action)

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, list(sanitized_data.values()))


def st_write_justify(text: str, word: str = 'none', color: str = "green"):
    if word != 'none':
        text = re.sub(
            word,
            lambda m: f"<span style='color:{color}; font-weight:bold'>{m.group(0)}</span>",
            text,
            flags=re.IGNORECASE
        )

    return st.markdown(
        f"<div style='text-align: justify;'>{text}</div>",
        unsafe_allow_html=True
    )


def update_github_json(df: pd.DataFrame):
    try:
        github_token = st.secrets["GITHUB_TOKEN"]
        owner = "xandesantucci"
        repo = "streamlit_app"
        file_path = "streamlit_app/gym.json"
        branch = "main"
        url = f"https://api.github.com/repos/{owner}/{repo}/contents/{file_path}"

        headers = {
            "Authorization": f"Bearer {github_token}",
            "Accept": "application/vnd.github+json"
        }

        # 1. Fetch current file SHA
        response = requests.get(url, headers=headers)

        if response.status_code != 200:
            raise Exception(f"Error locating file: {response.text}")

        file_data = response.json()
        sha = file_data["sha"]

        # Read current content
        current_content = base64.b64decode(file_data["content"]).decode("utf-8")

        try:
            json_data = json.loads(current_content)
            if isinstance(json_data, dict):
                json_data = [json_data]
        except Exception:
            json_data = []

        # Append dataframe rows
        for _, row in df.iterrows():
            record = row.to_dict()

            # Convert dates to string format
            for key, val in record.items():
                if pd.isna(val):
                    record[key] = None
                elif isinstance(val, (pd.Timestamp,)):
                    record[key] = val.strftime("%Y-%m-%d %H:%M:%S")
                elif hasattr(val, "strftime"):
                    record[key] = val.strftime("%Y-%m-%d")

            json_data.append(record)

        content = json.dumps(json_data, ensure_ascii=False, indent=4)
        content_base64 = base64.b64encode(content.encode("utf-8")).decode("utf-8")

        # 3. Update file on GitHub
        payload = {
            "message": "Automatic JSON update",
            "content": content_base64,
            "sha": sha,
            "branch": branch
        }

        response = requests.put(url, headers=headers, json=payload)
        # st.write("Status:", response.status_code)

        if response.status_code not in [200, 201]:
            raise Exception(response.text)

        if "saved" in st.session_state:
            for exercise in df['exercise'].unique():
                st.session_state.saved.append(f'exercise_saved_{exercise}')

        return response.json()

    except Exception as e:
        print("Error:", str(e))
        st.write("Error:", str(e))
        return None
