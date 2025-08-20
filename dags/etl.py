import os
import pandas as pd
import numpy as np
import yfinance as yf
from datetime import datetime
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

# Load environment variables
load_dotenv()
DB_URL = os.environ.get("POSTGRES_ETL_DB_URL")
if not DB_URL:
    raise RuntimeError("POSTGRES_ETL_DB_URL is not set.")
print(f"[DEBUG] Using DB URL: {DB_URL}")

# Create SQLAlchemy engine
engine = create_engine(DB_URL, pool_pre_ping=True, echo=False)

# --- Table creation statements (create only if missing) ---
DDL_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS campaigns_data (
        campaign_id VARCHAR PRIMARY KEY,
        company VARCHAR NOT NULL,
        date DATE NOT NULL,
        spend NUMERIC(12,2) NOT NULL,
        revenue NUMERIC(12,2) NOT NULL,
        impressions INT NOT NULL,
        conversions INT NOT NULL,
        run_id TIMESTAMP NOT NULL DEFAULT now()
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS fx_rates (
        date DATE NOT NULL,
        run_id TIMESTAMP NOT NULL DEFAULT now(),
        rate NUMERIC(10,6) NOT NULL,
        PRIMARY KEY (date, run_id)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS commodity_prices (
        id SERIAL PRIMARY KEY,
        date DATE NOT NULL,
        commodity VARCHAR NOT NULL,
        price NUMERIC(12,2) NOT NULL,
        run_id TIMESTAMP NOT NULL DEFAULT now(),
        UNIQUE(date, commodity, run_id)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS kpi_trends (
        run_id TIMESTAMP PRIMARY KEY,
        date DATE NOT NULL,
        fx_volatility NUMERIC(12,6),
        gold_7d_ma NUMERIC(12,2),
        avg_campaign_roi NUMERIC(12,2),
        avg_conv_rate NUMERIC(12,2)
    );
    """
]

def ensure_tables():
    print("[DEBUG] Ensuring all tables exist...")
    with engine.begin() as conn:
        for ddl in DDL_STATEMENTS:
            conn.execute(text(ddl))
    print("[DEBUG] Tables ensured (created if missing).")

# --- Campaigns ETL ---
def populate_campaigns():
    print("[DEBUG] Starting populate_campaigns()")
    ensure_tables()
    companies = ["American Express", "Deloitte", "Goldman Sachs", "JPMorgan Chase", "PayPal"]
    n_records = 50
    rng = np.random.default_rng(seed=42)

    spend = rng.uniform(1000, 10000, n_records).round(2)
    revenue = (spend * rng.uniform(1.1, 1.5, n_records)).round(2)
    impressions = rng.integers(1000, 100000, n_records)
    conversions = (impressions * rng.uniform(0.01, 0.1, n_records)).astype(int)

    df = pd.DataFrame({
        "campaign_id": [f"CAMP-{i:03d}" for i in range(1, n_records + 1)],
        "company": rng.choice(companies, n_records),
        "date": pd.date_range(start="2025-01-01", periods=n_records),
        "spend": spend,
        "revenue": revenue,
        "impressions": impressions,
        "conversions": conversions
    })
    print(f"[DEBUG] Campaigns DataFrame sample rows:\n{df.head()}")

    insert_sql = """
    INSERT INTO campaigns_data 
    (campaign_id, company, date, spend, revenue, impressions, conversions)
    VALUES (:campaign_id, :company, :date, :spend, :revenue, :impressions, :conversions)
    ON CONFLICT (campaign_id) DO NOTHING;
    """
    with engine.begin() as conn:
        conn.execute(text(insert_sql), df.to_dict(orient="records"))
    print("[DEBUG] 'campaigns_data' table populated.")
    compute_kpis()

# --- FX ETL ---
def populate_fx():
    print("[DEBUG] Starting populate_fx()")
    ensure_tables()
    today = pd.Timestamp.now().date()
    last_rate = 0.01142

    df_last = pd.read_sql("SELECT rate FROM fx_rates ORDER BY run_id DESC LIMIT 1", engine)
    if not df_last.empty:
        last_rate = float(df_last['rate'].iloc[0])

    rate = round(last_rate * (1 + float(np.random.uniform(-0.005, 0.005))), 6)
    print(f"[DEBUG] Calculated new FX rate: {rate}")

    insert_sql = """
    INSERT INTO fx_rates (date, rate) 
    VALUES (:date, :rate);
    """
    with engine.begin() as conn:
        conn.execute(text(insert_sql), {"date": today, "rate": rate})
    print(f"[DEBUG] FX rate inserted for {today}: {rate}")
    compute_kpis()

# --- Commodities ETL ---
def _safe_yf_close(ticker: str) -> pd.Series:
    try:
        data = yf.download(ticker, period="7d", interval="1d", progress=False)
        if "Close" in data and not data["Close"].empty:
            return data["Close"]
    except Exception:
        pass
    idx = pd.date_range(end=pd.Timestamp.today().normalize(), periods=7)
    base = 2000 if ticker == "GC=F" else 70
    synthetic = pd.Series(base + np.cumsum(np.random.normal(0, 0.5, len(idx))), index=idx)
    return synthetic

def populate_commodities():
    print("[DEBUG] Starting populate_commodities()")
    ensure_tables()
    gold_series = _safe_yf_close("GC=F")
    oil_series = _safe_yf_close("CL=F")

    df = pd.concat([
        pd.DataFrame({"date": pd.to_datetime(gold_series.index).normalize(), "commodity": "Gold", "price": gold_series.values.flatten()}),
        pd.DataFrame({"date": pd.to_datetime(oil_series.index).normalize(), "commodity": "Oil", "price": oil_series.values.flatten()})
    ], ignore_index=True)

    insert_sql = """
    INSERT INTO commodity_prices (date, commodity, price)
    VALUES (:date, :commodity, :price)
    ON CONFLICT (date, commodity, run_id) DO NOTHING;
    """
    with engine.begin() as conn:
        conn.execute(text(insert_sql), df.to_dict(orient="records"))
    print("[DEBUG] Commodity prices inserted.")
    compute_kpis()

# --- KPI computation ---
def compute_kpis():
    print("[DEBUG] Starting compute_kpis()")
    ensure_tables()
    run_id = pd.Timestamp.now()

    fx_df = pd.read_sql("SELECT * FROM fx_rates ORDER BY run_id DESC LIMIT 7", engine).sort_values("run_id")
    fx_vol = fx_df['rate'].pct_change().std() * 100 if len(fx_df) > 1 else 0

    gold_df = pd.read_sql("SELECT * FROM commodity_prices WHERE commodity='Gold' ORDER BY run_id DESC LIMIT 7", engine).sort_values("run_id")
    gold_ma = float(gold_df['price'].mean()) if len(gold_df) > 0 else 0

    campaign_df = pd.read_sql("SELECT * FROM campaigns_data", engine)
    if not campaign_df.empty:
        campaign_df['ROI'] = (campaign_df['revenue'] - campaign_df['spend']) / campaign_df['spend'] * 100
        campaign_df['ConversionRate'] = (campaign_df['conversions'] / campaign_df['impressions']) * 100
        avg_roi = float(campaign_df['ROI'].mean())
        avg_conv = float(campaign_df['ConversionRate'].mean())
    else:
        avg_roi = avg_conv = 0

    kpi = {
        "run_id": run_id,
        "date": pd.Timestamp.now().date(),
        "fx_volatility": fx_vol,
        "gold_7d_ma": gold_ma,
        "avg_campaign_roi": avg_roi,
        "avg_conv_rate": avg_conv
    }

    insert_sql = """
    INSERT INTO kpi_trends (run_id, date, fx_volatility, gold_7d_ma, avg_campaign_roi, avg_conv_rate)
    VALUES (:run_id, :date, :fx_volatility, :gold_7d_ma, :avg_campaign_roi, :avg_conv_rate);
    """
    with engine.begin() as conn:
        conn.execute(text(insert_sql), kpi)
    print("[DEBUG] KPI record inserted.")

# --- Aliases for Airflow DAG ---
ensure_campaigns = populate_campaigns
fetch_fx = populate_fx
fetch_commodities = populate_commodities
compute_advanced_kpis = compute_kpis

# --- MAIN ---
if __name__ == "__main__":
    print("[DEBUG] Running ETL main process start.")
    populate_campaigns()
    populate_fx()
    populate_commodities()
    compute_kpis()
    print("[DEBUG] ETL main process completed.")
