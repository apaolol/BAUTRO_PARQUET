from pathlib import Path

import duckdb
import streamlit as st


st.title("Website Sessions Dashboard")

gold_path = Path(__file__).with_name("gold.parquet")
if not gold_path.is_file():
    st.error("Run gold.py to create gold.parquet.")
    st.stop()

# Keep conversion rates weighted by the number of sessions.
[(sessions, purchases, conversion)] = duckdb.sql(
    """
    SELECT
        COALESCE(SUM(session_count), 0),
        COALESCE(SUM(purchase_session_count), 0),
        COALESCE(100.0 * SUM(purchase_session_count) / NULLIF(SUM(session_count), 0), 0)
    FROM read_parquet(?)
    """,
    params=[str(gold_path)],
).fetchall()

session_card, purchase_card, conversion_card = st.columns(3)
session_card.metric("Total sessions", f"{sessions:,}")
purchase_card.metric("Purchase sessions", f"{purchases:,}")
conversion_card.metric("Purchase conversion", f"{conversion:.2f}%")

daily_sessions = duckdb.sql(
    """
    SELECT session_date, SUM(session_count) AS sessions
    FROM read_parquet(?)
    GROUP BY session_date
    ORDER BY session_date
    """,
    params=[str(gold_path)],
).fetchall()

st.subheader("Daily sessions")
if daily_sessions:
    st.line_chart(
        {
            "Date": [day for day, _ in daily_sessions],
            "Sessions": [count for _, count in daily_sessions],
        },
        x="Date",
        y="Sessions",
    )
else:
    st.info("No sessions to plot.")

device_conversion = duckdb.sql(
    """
    SELECT
        device_type,
        SUM(session_count),
        SUM(purchase_session_count),
        COALESCE(100.0 * SUM(purchase_session_count) / NULLIF(SUM(session_count), 0), 0)
    FROM read_parquet(?)
    GROUP BY device_type
    ORDER BY device_type
    """,
    params=[str(gold_path)],
).fetchall()

st.subheader("Conversion by device")
st.table(
    [
        {
            "Device": device,
            "Sessions": count,
            "Purchase sessions": purchased,
            "Conversion": f"{rate:.2f}%",
        }
        for device, count, purchased, rate in device_conversion
    ]
)
