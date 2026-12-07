from datetime import timedelta
from html import escape
from math import ceil
from pathlib import Path

import altair as alt
import duckdb
import streamlit as st


st.set_page_config(page_title="Website Sessions Dashboard", layout="wide")
st.html(Path(__file__).with_name("dashboard.css"))

gold = Path(__file__).with_name("gold.parquet")
if not gold.is_file():
    st.error("Run gold.py to create gold.parquet.")
    st.stop()

first_day, last_day = duckdb.sql(
    "SELECT MIN(session_date), MAX(session_date) FROM read_parquet(?)", params=[str(gold)]
).fetchall()[0]
st.title("Website Sessions Dashboard")
if first_day is None:
    st.info("Gold contains no sessions. Regenerate it after adding session data.")
    st.stop()

st.caption(f"Data available {first_day:%b %d, %Y} – {last_day:%b %d, %Y}")
devices = duckdb.sql(
    "SELECT DISTINCT device_type FROM read_parquet(?) ORDER BY device_type", params=[str(gold)]
).fetchall()

date_filter, device_filter = st.columns([1, 1])
with date_filter:
    dates = st.date_input("Date range", (first_day, last_day), min_value=first_day, max_value=last_day)
with device_filter:
    selected = st.multiselect("Devices", [device for device, in devices], placeholder="All devices")
if len(dates) != 2:
    st.info("Select both a start and end date.")
    st.stop()

start, end = dates
prior_end = start - timedelta(days=1)
prior_start = prior_end - (end - start)

# Each query uses the same parameterized device and date filters.
def query(sql, start_date=start, end_date=end, extra_params=()):
    return duckdb.sql(
        """
        WITH filtered AS (
            SELECT * FROM read_parquet(?)
            WHERE session_date BETWEEN ? AND ?
              AND (len(?) = 0 OR device_type IN (SELECT UNNEST(?)))
        )
        """ + sql,
        params=[str(gold), start_date, end_date, selected, selected, *extra_params],
    )


def chart_data(result):
    columns = result.columns
    return alt.Data(values=[dict(zip(columns, row)) for row in result.fetchall()])


def show_chart(chart):
    st.altair_chart(chart.properties(
        width="container",
        height=228,
        autosize=alt.AutoSizeParams(type="fit", contains="padding", resize=True),
    ))


totals_sql = """
    SELECT COALESCE(SUM(session_count), 0), COALESCE(SUM(purchase_session_count), 0),
           COALESCE(100.0 * SUM(purchase_session_count) / NULLIF(SUM(session_count), 0), 0)
    FROM filtered
"""
sessions, purchases, conversion = query(totals_sql).fetchall()[0]
prior_sessions, prior_purchases, prior_conversion = query(totals_sql, prior_start, prior_end).fetchall()[0]

if prior_sessions:
    coverage = " (partial data)" if prior_start < first_day else ""
    st.caption(f"Compared with {prior_start:%b %d, %Y} – {prior_end:%b %d, %Y}{coverage}")

st.html(f"""
    <dl class="session-metrics">
        <div><dt>Total sessions</dt><dd>{sessions:,}</dd>
            <dd class="change">{f'{sessions - prior_sessions:+,} sessions' if prior_sessions else 'No prior data'}</dd></div>
        <div><dt>Purchase sessions</dt><dd>{purchases:,}</dd>
            <dd class="change">{f'{purchases - prior_purchases:+,} purchases' if prior_sessions else 'No prior data'}</dd></div>
        <div><dt>Purchase conversion</dt><dd>{f'{conversion:.2f}%' if sessions else '—'}</dd>
            <dd class="change">{f'{conversion - prior_conversion:+.2f} percentage points' if sessions and prior_sessions else 'No prior data' if not prior_sessions else 'No sessions to compare'}</dd></div>
    </dl>
""")
if not sessions:
    st.info("No sessions match these filters. Try a wider date range or select another device.")
    st.stop()

device_rows = query("""
    SELECT device_type, SUM(session_count), SUM(purchase_session_count),
           COALESCE(100.0 * SUM(purchase_session_count) / NULLIF(SUM(session_count), 0), 0) AS conversion
    FROM filtered
    GROUP BY device_type
    ORDER BY conversion DESC, device_type
""").fetchall()

small_sample = 10
if prior_sessions:
    takeaway = (
        f"Traffic changed by {sessions - prior_sessions:+,} sessions and conversion by "
        f"{conversion - prior_conversion:+.2f} percentage points versus the prior period."
    )
else:
    device, count, bought, rate = device_rows[0]
    caveat = " This is a small sample." if bought < small_sample else ""
    takeaway = f"{device.capitalize()} converted {bought:,} of {count:,} sessions ({rate:.2f}%).{caveat}"
st.markdown(takeaway)

accent = "#8AB4F8"
muted = "#A8ADB7"
day_axis = alt.Axis(format="%b %d", labelOverlap="greedy", tickCount=5)
day_tooltip = alt.Tooltip("day:T", title="Date", format="%b %d, %Y")
week_axis = alt.Axis(format="%b %d", labelOverlap="greedy", tickCount=5)
week_tooltip = alt.Tooltip("week:T", title="Week of", format="%b %d, %Y")

daily = chart_data(query("""
    , calendar AS (
        SELECT CAST(day AS DATE) AS day
        FROM generate_series(CAST(? AS DATE), CAST(? AS DATE), INTERVAL 1 DAY) AS series(day)
    ), daily AS (
        SELECT calendar.day, COALESCE(SUM(session_count), 0) AS sessions
        FROM calendar
        LEFT JOIN filtered ON calendar.day = filtered.session_date
        GROUP BY calendar.day
    )
    SELECT CAST(day AS VARCHAR) AS day, CAST(sessions AS BIGINT) AS sessions,
           CASE WHEN COUNT(*) OVER rolling_week = 7 THEN AVG(sessions) OVER rolling_week END AS average
    FROM daily
    WINDOW rolling_week AS (ORDER BY day ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)
    ORDER BY day
""", extra_params=(start, end)))

traffic, device_panel = st.columns([3, 2], gap="large")
with traffic:
    st.subheader("Daily sessions")
    st.caption("Daily counts in gray · 7-day average in blue" if len(daily.values) >= 7
               else "Select at least 7 days to see the average.")
    daily_base = alt.Chart(daily).encode(x=alt.X("day:T", title=None, axis=day_axis))
    daily_line = daily_base.mark_line(color=muted, opacity=0.58, point=len(daily.values) == 1).encode(
        y=alt.Y("sessions:Q", title="Sessions", axis=alt.Axis(tickMinStep=1)),
        tooltip=[day_tooltip, alt.Tooltip("sessions:Q", title="Sessions")],
    )
    average_line = daily_base.mark_line(color=accent, strokeWidth=2.6).encode(
        y=alt.Y("average:Q", title="Sessions"),
        tooltip=[day_tooltip, alt.Tooltip("average:Q", title="7-day average", format=".1f")],
    )
    show_chart(daily_line + average_line)
with device_panel:
    st.subheader("Conversion by device")
    scale_max = max(10, ceil(device_rows[0][3] / 10) * 10)
    st.caption(f"Shared scale from 0% to {scale_max}%.")
    bars = []
    for device, count, bought, rate in device_rows:
        small = " · Small sample" if bought < small_sample else ""
        bars.append(f"""
            <div class="device-row">
                <div class="device-label"><strong>{escape(device.capitalize())}</strong><strong>{rate:.2f}%</strong></div>
                <div class="device-track" aria-hidden="true"><span style="width:{rate / scale_max * 100:.3f}%"></span></div>
                <div class="device-detail">{count:,} sessions · {bought:,} purchases{small}</div>
            </div>
        """)
    st.html("".join(bars))
    if any(row[2] < small_sample for row in device_rows):
        st.caption("Small sample: fewer than 10 purchases.")

weekly = chart_data(query("""
    SELECT CAST(DATE_TRUNC('week', session_date) AS VARCHAR) AS week,
           CAST(SUM(session_count) AS BIGINT) AS sessions,
           CAST(SUM(purchase_session_count) AS BIGINT) AS purchases,
           100.0 * SUM(purchase_session_count) / NULLIF(SUM(session_count), 0) AS conversion,
           CASE WHEN DATE_TRUNC('week', session_date) < CAST(? AS DATE)
                  OR DATE_TRUNC('week', session_date) + INTERVAL 6 DAY > CAST(? AS DATE)
                THEN 'Partial week' ELSE 'Full week' END AS coverage,
           CASE WHEN SUM(purchase_session_count) < 10 THEN 'Small sample' ELSE '10 or more purchases' END AS sample
    FROM filtered
    GROUP BY DATE_TRUNC('week', session_date)
    ORDER BY week
""", extra_params=(start, end)))

mix = chart_data(query("""
    SELECT CAST(DATE_TRUNC('week', session_date) AS VARCHAR) AS week, device_type,
           CAST(SUM(session_count) AS BIGINT) AS sessions,
           CASE WHEN DATE_TRUNC('week', session_date) < CAST(? AS DATE)
                  OR DATE_TRUNC('week', session_date) + INTERVAL 6 DAY > CAST(? AS DATE)
                THEN 'Partial week' ELSE 'Full week' END AS coverage
    FROM filtered
    GROUP BY DATE_TRUNC('week', session_date), device_type
    ORDER BY week, device_type
""", extra_params=(start, end)))

weekly_panel, mix_panel = st.columns(2, gap="large")
with weekly_panel:
    st.subheader("Weekly conversion")
    st.caption("Triangles: fewer than 10 purchases. Hollow markers: partial weeks.")
    weekly_base = alt.Chart(weekly).encode(
        x=alt.X("week:T", title=None, axis=week_axis),
        y=alt.Y("conversion:Q", title="Conversion (%)", axis=alt.Axis(labelExpr="datum.label + '%'")),
    )
    weekly_line = weekly_base.mark_line(color=accent)
    weekly_points = weekly_base.mark_point(color=accent, size=78, opacity=1).encode(
        shape=alt.Shape("sample:N", scale=alt.Scale(domain=["10 or more purchases", "Small sample"],
                                                   range=["circle", "triangle"]), legend=None),
        fill=alt.Fill("coverage:N", scale=alt.Scale(domain=["Full week", "Partial week"],
                                                    range=[accent, "#1C1A20"]), legend=None),
        tooltip=[week_tooltip, alt.Tooltip("conversion:Q", title="Conversion (%)", format=".2f"),
                 alt.Tooltip("sessions:Q", title="Sessions"), alt.Tooltip("purchases:Q", title="Purchases"),
                 alt.Tooltip("coverage:N", title="Coverage"), alt.Tooltip("sample:N", title="Sample")],
    )
    show_chart(weekly_line + weekly_points)
with mix_panel:
    st.subheader("Weekly traffic mix")
    mix_chart = alt.Chart(mix).mark_bar().encode(
        x=alt.X("week:O", title="Week beginning", axis=alt.Axis(labelAngle=-40, labelOverlap="greedy",
                labelExpr="timeFormat(toDate(datum.value), '%b %d')")),
        y=alt.Y("sessions:Q", title="Sessions", stack="zero"),
        color=alt.Color("device_type:N", legend=alt.Legend(orient="bottom", title=None), scale=alt.Scale(
            domain=[device for device, in devices], range=[accent, "#A8ADB7", "#646C79"])),
        tooltip=[week_tooltip, alt.Tooltip("device_type:N", title="Device"),
                 alt.Tooltip("sessions:Q", title="Sessions"), alt.Tooltip("coverage:N", title="Coverage")],
    )
    show_chart(mix_chart)
