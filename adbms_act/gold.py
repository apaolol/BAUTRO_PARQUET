import duckdb


# DuckDB sums TRUE as 1 and FALSE as 0.
duckdb.sql("""
    COPY (
        SELECT
            session_date,
            device_type,
            COUNT(*) AS session_count,
            CAST(COALESCE(SUM(session_purchase_made), 0) AS BIGINT) AS purchase_session_count,
            CAST(SUM(session_duration_minutes) AS BIGINT) AS total_duration_minutes
        FROM 'silver.parquet'
        GROUP BY session_date, device_type
    )
    TO 'gold.parquet'
    (FORMAT PARQUET);
""")
