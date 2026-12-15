
import streamlit as st
import pandas as pd
import plotly.express as px

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL


# ==========================================
# 1. Konfigurasi Dashboard
# ==========================================

st.set_page_config(
    page_title="Earthquake Monitoring",
    page_icon="🌍",
    layout="wide",
)

st.title("🌍 Global Earthquake Monitoring Dashboard")

st.caption(
    "Pipeline: USGS API → PySpark (Google Colab) "
    "→ Supabase PostgreSQL → Streamlit Cloud"
)


# ==========================================
# 2. Koneksi ke Supabase PostgreSQL
# ==========================================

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

    return create_engine(
        url,
        pool_pre_ping=True,
    )


# ==========================================
# 3. Mengambil Data dari Database
# ==========================================

@st.cache_data(ttl=60)
def load_data():
    engine = get_engine()

    with engine.connect() as conn:

        # Mengambil data gempa yang sudah dibersihkan
        df_clean = pd.read_sql(
            text("""
                SELECT *
                FROM public.earthquakes_clean
                ORDER BY event_time DESC
            """),
            conn,
        )

        # Mengambil data ringkasan gempa
        df_summary = pd.read_sql(
            text("""
                SELECT *
                FROM public.earthquakes_summary
                ORDER BY total_events DESC
            """),
            conn,
        )

    return df_clean, df_summary


# ==========================================
# 4. Refresh Data
# ==========================================

if st.button("🔄 Refresh Data from Supabase"):
    st.cache_data.clear()

df_clean, df_summary = load_data()


# ==========================================
# 5. Filter Data
# ==========================================

st.sidebar.header("Filter Data")

min_mag = st.sidebar.slider(
    "Minimum Magnitude",
    min_value=0.0,
    max_value=8.0,
    value=2.0,
    step=0.5,
)

search_place = st.sidebar.text_input(
    "Search Location (e.g., Alaska, Japan)"
)

# Filter berdasarkan magnitudo
filtered = df_clean[
    df_clean["magnitude"] >= min_mag
].copy()

# Filter berdasarkan lokasi
if search_place:
    filtered = filtered[
        filtered["place"].str.contains(
            search_place,
            case=False,
            na=False,
        )
    ]


# ==========================================
# 6. KPI Metrics
# ==========================================

c1, c2, c3, c4 = st.columns(4)

c1.metric(
    "Total Events",
    len(filtered),
)

c2.metric(
    "Average Magnitude",
    f"{filtered['magnitude'].mean():.2f}"
    if len(filtered) else "0.00",
)

c3.metric(
    "Max Magnitude",
    f"{filtered['magnitude'].max():.2f}"
    if len(filtered) else "0.00",
)

c4.metric(
    "Tsunami Alerts",
    int(filtered["tsunami"].fillna(0).sum())
    if len(filtered) else 0,
)


# ==========================================
# 7. Visualisasi Data
# ==========================================

col_left, col_right = st.columns([1, 1.3])


# Grafik Kategori Magnitudo
with col_left:
    st.subheader("Events by Magnitude Category")

    fig_bar = px.bar(
        df_summary,
        x="magnitude_category",
        y="total_events",
        color="magnitude_category",
        text="total_events",
    )

    st.plotly_chart(
        fig_bar,
        use_container_width=True,
    )


# Peta Persebaran Gempa
with col_right:
    st.subheader("Earthquake Epicenter Map")

    if len(filtered) > 0:
        st.map(
            filtered.rename(
                columns={
                    "latitude": "lat",
                    "longitude": "lon",
                }
            )
        )


# ==========================================
# 8. Tabel Data Gempa
# ==========================================

st.subheader("Cleaned Earthquake Records")

st.dataframe(
    filtered,
    use_container_width=True,
)
