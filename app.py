import streamlit as st
import pandas as pd
import psycopg2
import plotly.express as px
from datetime import datetime

st.set_page_config(page_title="Apparel Analytics Hub Pro", layout="wide")

from dotenv import load_dotenv
import os

load_dotenv()  # Load environment variables from .env file

DB_NAME = os.getenv("DB_NAME")
DB_USER = os.getenv("DB_USER")
DB_PASS = os.getenv("DB_PASS")
DB_HOST = os.getenv("DB_HOST")
DB_PORT = os.getenv("DB_PORT")

def get_connection():
    return psycopg2.connect(
        dbname=DB_NAME, user=DB_USER, password=DB_PASS,
        host=DB_HOST, port=DB_PORT
    )

@st.cache_data
def load_table(table_name):
    conn = get_connection()
    df = pd.read_sql(f"SELECT * FROM {table_name};", conn)
    conn.close()
    return df

# Load Data
commodity_prices = load_table("commodity_prices")
campaign_roi = load_table("campaigns_data")
fx_rates = load_table("fx_rates")

# Convert date columns to datetime once
commodity_prices['date'] = pd.to_datetime(commodity_prices['date'])
campaign_roi['date'] = pd.to_datetime(campaign_roi['date'])
fx_rates['date'] = pd.to_datetime(fx_rates['date'])

# Sidebar filters
st.sidebar.header("Filters")
commodities = commodity_prices['commodity'].unique().tolist()
selected_commodities = st.sidebar.multiselect("Select Commodities", commodities, default=commodities)

companies = campaign_roi['company'].unique().tolist()
selected_companies = st.sidebar.multiselect("Select Companies", companies, default=companies)

date_min = min(commodity_prices['date'].min(), campaign_roi['date'].min())
date_max = max(commodity_prices['date'].max(), campaign_roi['date'].max())
selected_date_range = st.sidebar.date_input("Select Date Range", [date_min, date_max])
start_date = pd.to_datetime(selected_date_range[0])
end_date = pd.to_datetime(selected_date_range[1])

commodity_prices_filtered = commodity_prices[
    (commodity_prices['commodity'].isin(selected_commodities)) &
    (commodity_prices['date'].between(start_date, end_date))
]

campaign_roi_filtered = campaign_roi[
    (campaign_roi['company'].isin(selected_companies)) &
    (campaign_roi['date'].between(start_date, end_date))
]

# Calculate KPIs with insights
def compute_kpis():
    # FX Volatility 7d
    fx_df = fx_rates.sort_values("date").tail(7)
    fx_vol = fx_df['rate'].pct_change().std() * 100 if len(fx_df) > 1 else 0

    # Gold 7-day MA
    gold_df = commodity_prices[
        (commodity_prices['commodity'] == 'Gold') &
        (commodity_prices['date'].between(start_date, end_date))
    ]
    gold_ma = float(gold_df['price'].mean()) if not gold_df.empty else 0

    # Campaign ROI and Conversion Rate
    df = campaign_roi_filtered.copy()
    df['ROI'] = (df['revenue'] - df['spend']) / df['spend'] * 100
    df['ConversionRate'] = (df['conversions'] / df['impressions']) * 100
    avg_roi = df['ROI'].mean() if not df.empty else 0
    avg_conv = df['ConversionRate'].mean() if not df.empty else 0
    
    insights = []
    if fx_vol > 1.5:
        insights.append("⚠️ FX volatility is high, expect potential market instability.")
    else:
        insights.append("✅ FX volatility is stable.")
    
    if gold_ma > 3300:
        insights.append("💰 Gold prices remain strong.")
    else:
        insights.append("⚠️ Gold price is relatively weak.")
    
    if avg_roi > 30:
        insights.append("🚀 Campaign ROI is performing well.")
    else:
        insights.append("⚠️ Campaign ROI is below expectations.")
    
    return {
        "fx_volatility": fx_vol,
        "gold_7d_ma": gold_ma,
        "avg_campaign_roi": avg_roi,
        "avg_conv_rate": avg_conv,
        "insights": insights
    }

kpis = compute_kpis()

st.title("📊 Apparel Analytics Hub Pro")

# KPIs & Insights as Cards with color coding
cols = st.columns(4)
cols[0].metric("FX Volatility (7d)", f"{kpis['fx_volatility']:.2f}%", delta="High" if kpis["fx_volatility"] > 1.5 else "Stable")
cols[1].metric("Gold 7d Moving Avg", f"${kpis['gold_7d_ma']:.2f}")
cols[2].metric("Avg Campaign ROI", f"{kpis['avg_campaign_roi']:.2f}%", delta="Good" if kpis["avg_campaign_roi"] > 30 else "Low")
cols[3].metric("Avg Conversion Rate", f"{kpis['avg_conv_rate']:.2f}%")

st.markdown("### 💡 Insights")
for insight in kpis['insights']:
    st.info(insight)

st.divider()

# Commodity Price Trends Interactive
st.subheader("🧾 Commodity Price Trends")
fig_commodity = px.line(commodity_prices_filtered, x='date', y='price', color='commodity', 
                        markers=True, title="Commodity Price Trends", template='plotly_dark')
st.plotly_chart(fig_commodity, use_container_width=True)

# Campaign ROI by Company Interactive
st.subheader("🎯 Campaign ROI Trends by Company")
campaign_roi_filtered['ROI'] = (campaign_roi_filtered['revenue'] - campaign_roi_filtered['spend']) / campaign_roi_filtered['spend'] * 100
fig_roi = px.line(campaign_roi_filtered, x='date', y='ROI', color='company', markers=True,
                  title="Campaign ROI by Company", template='plotly_dark')
st.plotly_chart(fig_roi, use_container_width=True)

# Additional Campaign ROI Stats - Box Plot for ROI Distribution
st.subheader("📊 ROI Distribution by Company")
fig_box = px.box(campaign_roi_filtered, x='company', y='ROI', points="all", template='plotly_dark')
st.plotly_chart(fig_box, use_container_width=True)

# FX Rates & Latest Indicator
st.subheader("💱 FX Rates (Latest Show)")
latest_fx = fx_rates['rate'].iloc[-1] if not fx_rates.empty else 0
st.metric("Latest FX Rate", f"{latest_fx:.4f}")

# FX Rate Time Series
fig_fx = px.line(fx_rates, x='date', y='rate', markers=True, title='FX Rates over Time', template='plotly_dark')
st.plotly_chart(fig_fx, use_container_width=True)

# Export filtered data option
st.subheader("📥 Export Filtered Data")
if st.button("Download Commodity Prices CSV"):
    csv = commodity_prices_filtered.to_csv(index=False)
    st.download_button("Download CSV", csv, "commodity_prices_filtered.csv", "text/csv")

if st.button("Download Campaign Data CSV"):
    csv2 = campaign_roi_filtered.to_csv(index=False)
    st.download_button("Download CSV", csv2, "campaign_data_filtered.csv", "text/csv")
