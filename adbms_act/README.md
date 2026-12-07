# Website Sessions Dashboard

Run these commands from this folder. The dashboard was verified with Python 3.14.

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Open the Local URL printed by Streamlit. The existing `gold.parquet` is ready to use. If you update `silver.parquet`, run `python gold.py` before launching the dashboard.

With all dates and devices selected, expect **700 sessions**, **137 purchase sessions**, and **19.57% conversion**. Date and device filters update the dashboard and its comparison with the preceding period of equal length. Conversion is purchase sessions divided by total sessions.
