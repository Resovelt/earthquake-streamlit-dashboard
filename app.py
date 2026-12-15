import streamlit as st
import pandas as pd
import plotly.express as px
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

st.set_page_config(page_title="Earthquake Monitoring", page_icon="🌍", layout="wide")
st.title("🌍 Global Earthquake Monitoring Dashboard")
st.caption("Pipeline: USGS API → PySpark (Google Colab) → Supabase PostgreSQL → Streamlit Cloud")

MAG_ORDER = ["Minor", "Light", "Moderate", "Strong"]
DEPTH_ORDER = ["Shallow", "Intermediate", "Deep", "Unknown"]
DEPTH_COLORS = {"Shallow": "#e4572e", "Intermediate": "#f3a712",
                "Deep": "#2e5eaa", "Unknown": "#8a8a8a"}


@st.cache_resource
def get_engine():
    cfg = st.secrets["database"]
    url = URL.create(
        drivername="postgresql+psycopg2",
        username=cfg["user"],
        password=cfg["password"],
        host=cfg["host"],
        port=int(cfg["port"]),
        database=cfg["dbname"],
        query={"sslmode": "require"},
    )
    return create_engine(url, pool_pre_ping=True)


@st.cache_data(ttl=60)
def load_data():
    with get_engine().connect() as conn:
        df_clean = pd.read_sql(
            text("SELECT * FROM public.earthquakes_clean ORDER BY event_time DESC"), conn)
        df_depth = pd.read_sql(
            text("SELECT * FROM public.earthquakes_depth_summary ORDER BY total_events DESC"), conn)
    return df_clean, df_depth


if st.button("🔄 Refresh Data from Supabase"):
    st.cache_data.clear()
df_clean, df_depth = load_data()

# Filter sidebar
st.sidebar.header("Filter Data")
categories = st.sidebar.multiselect(
    "Magnitude Category", MAG_ORDER, default=MAG_ORDER,
    help="Minor < 3.0 · Light 3.0–3.9 · Moderate 4.0–4.9 · Strong ≥ 5.0")
min_mag = st.sidebar.slider("Minimum Magnitude", 0.0, 8.0, 0.0, 0.5)
search_place = st.sidebar.text_input("Search Location (e.g., Alaska, Japan)")

filtered = df_clean[
    df_clean["magnitude_category"].isin(categories) & (df_clean["magnitude"] >= min_mag)
].copy()
if search_place:
    filtered = filtered[filtered["place"].str.contains(
        search_place, case=False, na=False, regex=False)]

if filtered.empty:
    st.info("Tidak ada data yang cocok. Longgarkan filter di sidebar.")
    st.stop()

# Metrik KPI
c1, c2, c3, c4 = st.columns(4)
c1.metric("Total Events", len(filtered))
c2.metric("Average Magnitude", f"{filtered['magnitude'].mean():.2f}")
c3.metric("Max Magnitude", f"{filtered['magnitude'].max():.2f}")
c4.metric("Tsunami Alerts", int(filtered["tsunami"].fillna(0).sum()))


def count_chart(column, order, colors=None):
    counts = filtered[column].value_counts().reindex(order).dropna().reset_index()
    counts.columns = [column, "total_events"]
    fig = px.bar(counts, x=column, y="total_events", color=column, text="total_events",
                 category_orders={column: order}, color_discrete_map=colors)
    fig.update_layout(showlegend=False)
    st.plotly_chart(fig, width="stretch")


col_left, col_right = st.columns(2)
with col_left:
    st.subheader("Events by Magnitude Category")
    count_chart("magnitude_category", MAG_ORDER)
with col_right:
    st.subheader("Events by Depth Category")
    count_chart("depth_category", DEPTH_ORDER, DEPTH_COLORS)

st.subheader("Depth Distribution")
st.caption("Shallow < 70 km, Intermediate 70–300 km, Deep > 300 km")
fig_hist = px.histogram(
    filtered, x="depth_km", color="depth_category", nbins=60,
    category_orders={"depth_category": DEPTH_ORDER},
    color_discrete_map=DEPTH_COLORS,
    labels={"depth_km": "Depth (km)", "depth_category": "Category"})
for limit in (70, 300):
    fig_hist.add_vline(x=limit, line_dash="dash", line_color="gray")
st.plotly_chart(fig_hist, width="stretch")

st.subheader("Earthquake Epicenter Map")
st.map(filtered.rename(columns={"latitude": "lat", "longitude": "lon"}))

st.subheader("Depth Summary (latest ETL batch)")
st.caption("Dihitung oleh PySpark, tidak terpengaruh filter.")
st.dataframe(df_depth, hide_index=True, width="stretch")

st.subheader("Cleaned Earthquake Records")
st.dataframe(filtered, width="stretch")
