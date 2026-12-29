# [Role 3 - Dashboard & Cloud Deployment] Streamlit multi-filter analytics app
import math

import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

st.set_page_config(page_title="Earthquake Platform", page_icon="🌍", layout="wide")
st.title("🌍 Time-Windowed Earthquake Analytics Platform")
st.caption("USGS API (UTC window) → PySpark quality gates → Supabase PostgreSQL → Streamlit Cloud")

MAG_ORDER = ["Minor", "Light", "Moderate", "Strong"]
DEPTH_ORDER = ["Shallow", "Intermediate", "Deep"]
DOW_ORDER = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DEPTH_COLORS = {"Shallow": "#e4572e", "Intermediate": "#f3a712", "Deep": "#2e5eaa"}
SUMMARY_TABLES = ["earthquakes_summary", "earthquakes_depth_summary", "earthquakes_daily_trend",
                  "earthquakes_hourly_trend", "earthquakes_region_summary"]
RULES_SQL = """
SELECT r AS rule, COUNT(*) AS rejected_events
FROM public.earthquakes_quarantine q, unnest(string_to_array(q.reject_reasons, ';')) AS r
WHERE q.run_id = (SELECT run_id FROM public.pipeline_run_audit
                  WHERE status = 'SUCCESS' ORDER BY started_at DESC LIMIT 1)
GROUP BY r ORDER BY 2 DESC
"""


@st.cache_resource
def get_engine():
    cfg = st.secrets["database"]
    url = URL.create(
        drivername="postgresql+psycopg2", username=cfg["user"], password=cfg["password"],
        host=cfg["host"], port=int(cfg["port"]), database=cfg["dbname"],
        query={"sslmode": "require"})
    return create_engine(url, pool_pre_ping=True)


@st.cache_data(ttl=300)
def load_data():
    with get_engine().connect() as conn:
        fact = pd.read_sql(text("SELECT * FROM public.earthquakes_clean"), conn)
        audit = pd.read_sql(text("SELECT * FROM public.pipeline_run_audit "
                                 "ORDER BY started_at DESC LIMIT 50"), conn)
        rules = pd.read_sql(text(RULES_SQL), conn)
        summaries = {t: pd.read_sql(text(f"SELECT * FROM public.{t}"), conn)
                     for t in SUMMARY_TABLES}
    return fact, audit, rules, summaries


if st.button("🔄 Refresh Data from Supabase"):
    st.cache_data.clear()
df, audit, rules, summaries = load_data()
if df.empty:
    st.warning("Tabel earthquakes_clean masih kosong. Jalankan notebook Colab lebih dulu.")
    st.stop()

# Baris lama (sebelum final project) bisa belum punya fitur baru: isi dari event_time
t = pd.to_datetime(df["event_time"], utc=True)
df["event_time"] = t
df["event_date_utc"] = df["event_date_utc"].fillna(pd.Series(t.dt.date, index=df.index))
df["event_hour_utc"] = df["event_hour_utc"].fillna(t.dt.hour).astype(int)
df["day_of_week"] = df["day_of_week"].fillna(t.dt.strftime("%a"))
df["country_region"] = df["country_region"].fillna("Unknown")
df["alert"] = df["alert"].fillna("none")
df["event_type"] = df["event_type"].fillna("unknown")
TOTAL = len(df)

# ------------------------------ Sidebar filters ------------------------------
sb = st.sidebar
sb.header("Filters")
d_min, d_max = df["event_date_utc"].min(), df["event_date_utc"].max()
rng = sb.date_input("UTC date range", value=(d_min, d_max), min_value=d_min, max_value=d_max)
if isinstance(rng, (tuple, list)):
    d_from, d_to = (rng[0], rng[1]) if len(rng) == 2 else (rng[0], rng[0])
else:
    d_from = d_to = rng
h_from, h_to = sb.slider("UTC hour of day", 0, 23, (0, 23))

regions = sb.multiselect("Country / region (type to search)",
                         df["country_region"].value_counts().index.tolist(),
                         help="Kosong = semua wilayah")

m_lo, m_hi = math.floor(df["magnitude"].min() * 10) / 10, math.ceil(df["magnitude"].max() * 10) / 10
m_hi = max(m_hi, m_lo + 0.1)
mag_rng = sb.slider("Magnitude range", m_lo, m_hi, (m_lo, m_hi), 0.1)
mag_cats = sb.multiselect("Magnitude category", MAG_ORDER, default=MAG_ORDER)
z_lo, z_hi = float(math.floor(df["depth_km"].min())), float(math.ceil(df["depth_km"].max()))
z_hi = max(z_hi, z_lo + 1)
depth_rng = sb.slider("Depth range (km)", z_lo, z_hi, (z_lo, z_hi), 1.0)
depth_cats = sb.multiselect("Depth category", DEPTH_ORDER, default=DEPTH_ORDER)

sb.subheader("Domain risk")
tsu = sb.radio("Tsunami flag", ["All", "Tsunami flagged", "Not flagged"], horizontal=True)
alerts = sb.multiselect("Alert level", sorted(df["alert"].unique()), help="Kosong = semua")
etypes = sb.multiselect("Event type", sorted(df["event_type"].unique()), help="Kosong = semua")

f = df[(df["event_date_utc"] >= d_from) & (df["event_date_utc"] <= d_to)
       & df["event_hour_utc"].between(h_from, h_to)
       & df["magnitude"].between(*mag_rng) & df["depth_km"].between(*depth_rng)
       & df["magnitude_category"].isin(mag_cats) & df["depth_category"].isin(depth_cats)]
if regions:
    f = f[f["country_region"].isin(regions)]
if tsu == "Tsunami flagged":
    f = f[f["tsunami"].fillna(0) == 1]
elif tsu == "Not flagged":
    f = f[f["tsunami"].fillna(0) == 0]
if alerts:
    f = f[f["alert"].isin(alerts)]
if etypes:
    f = f[f["event_type"].isin(etypes)]

if f.empty:
    st.info("Tidak ada data yang cocok dengan kombinasi filter. Longgarkan filter di sidebar.")
    st.stop()

# ------------------------------ KPI cards ------------------------------
k = st.columns(6)
k[0].metric("Filtered events", f"{len(f):,}")
k[1].metric("Total in database", f"{TOTAL:,}")
k[2].metric("Avg magnitude", f"{f['magnitude'].mean():.2f}")
k[3].metric("Max magnitude", f"{f['magnitude'].max():.2f}")
k[4].metric("Tsunami flagged", int((f["tsunami"].fillna(0) == 1).sum()))
k[5].metric("Countries / regions", f["country_region"].nunique())

tab_ov, tab_geo, tab_data, tab_run = st.tabs(
    ["📈 Overview", "🗺️ Geography & Map", "🔎 Data Explorer", "🛠️ Pipeline Runs"])

# ------------------------------ Overview ------------------------------
with tab_ov:
    gran = st.radio("Time granularity (UTC)", ["Daily", "Hourly"], horizontal=True)
    aggs = dict(events=("id", "size"), avg_magnitude=("magnitude", "mean"),
                max_magnitude=("magnitude", "max"))
    if gran == "Daily":
        ts = f.groupby("event_date_utc").agg(**aggs).reset_index().rename(
            columns={"event_date_utc": "time_utc"})
    else:
        ts = f.set_index("event_time").resample("h").agg(**aggs).reset_index().rename(
            columns={"event_time": "time_utc"})
    c1, c2 = st.columns(2)
    c1.subheader("Events over time")
    c1.plotly_chart(px.bar(ts, x="time_utc", y="events"), width="stretch")
    c2.subheader("Magnitude over time")
    c2.plotly_chart(px.line(ts, x="time_utc", y=["avg_magnitude", "max_magnitude"], markers=True),
                    width="stretch")

    st.subheader("Temporal pattern: day of week × UTC hour")
    st.plotly_chart(px.density_heatmap(
        f, x="event_hour_utc", y="day_of_week", nbinsx=24,
        category_orders={"day_of_week": DOW_ORDER}, color_continuous_scale="YlOrRd"),
        width="stretch")

    d1, d2 = st.columns(2)
    d1.subheader("Magnitude distribution")
    d1.plotly_chart(px.histogram(f, x="magnitude", color="magnitude_category", nbins=40,
                                 category_orders={"magnitude_category": MAG_ORDER}),
                    width="stretch")
    d2.subheader("Depth distribution")
    fig = px.histogram(f, x="depth_km", color="depth_category", nbins=50,
                       category_orders={"depth_category": DEPTH_ORDER},
                       color_discrete_map=DEPTH_COLORS)
    for x in (70, 300):
        fig.add_vline(x=x, line_dash="dash", line_color="gray")
    d2.plotly_chart(fig, width="stretch")

# ------------------------------ Geography ------------------------------
with tab_geo:
    g1, g2 = st.columns([1, 1.4])
    with g1:
        st.subheader("Most affected countries / regions")
        rank_by = st.selectbox("Rank by", ["Number of events", "Max magnitude",
                                           "Avg magnitude (min 3 events)"])
        reg = f.groupby("country_region").agg(events=("id", "size"),
                                              avg_magnitude=("magnitude", "mean"),
                                              max_magnitude=("magnitude", "max")).reset_index()
        col = {"Number of events": "events", "Max magnitude": "max_magnitude"}.get(
            rank_by, "avg_magnitude")
        if col == "avg_magnitude":
            reg = reg[reg["events"] >= 3]
        top = reg.nlargest(15, col).sort_values(col)
        st.plotly_chart(px.bar(top, x=col, y="country_region", orientation="h",
                               hover_data=["events", "avg_magnitude", "max_magnitude"]),
                        width="stretch")
        st.subheader("Depth vs severity")
        dd = f.groupby("depth_category").agg(
            events=("id", "size"), avg_significance=("significance", "mean"),
            tsunami_share=("tsunami", lambda s: (s.fillna(0) == 1).mean())).reindex(
            DEPTH_ORDER).dropna().reset_index()
        st.dataframe(dd.round(3), hide_index=True, width="stretch")
    with g2:
        st.subheader("Epicenter map")
        pts = f.nlargest(8000, "magnitude").copy()
        if len(f) > len(pts):
            st.caption(f"Menampilkan 8.000 event dengan magnitudo terbesar dari {len(f):,}.")
        pts["marker_size"] = pts["magnitude"].clip(lower=0) + 1
        st.plotly_chart(px.scatter_map(
            pts, lat="latitude", lon="longitude", color="magnitude", size="marker_size",
            size_max=16, zoom=1, height=620, hover_name="place",
            hover_data={"magnitude": True, "depth_km": True, "marker_size": False,
                        "latitude": False, "longitude": False},
            color_continuous_scale="YlOrRd", map_style="open-street-map"), width="stretch")

# ------------------------------ Data explorer ------------------------------
with tab_data:
    q = st.text_input("Search place, event id, or country/region")
    view = f
    if q:
        view = f[f["place"].str.contains(q, case=False, na=False, regex=False)
                 | f["id"].str.contains(q, case=False, na=False, regex=False)
                 | f["country_region"].str.contains(q, case=False, na=False, regex=False)]
    cols = ["id", "event_time", "place", "country_region", "magnitude", "magnitude_category",
            "depth_km", "depth_category", "tsunami", "alert", "significance", "event_type",
            "magnitude_type", "event_status", "run_id"]
    view = view.sort_values("event_time", ascending=False)[cols]
    st.caption(f"{len(view):,} rows")
    st.dataframe(view, hide_index=True, width="stretch")
    st.download_button("⬇️ Download CSV", view.to_csv(index=False), "earthquakes_filtered.csv")

# ------------------------------ Pipeline runs ------------------------------
with tab_run:
    st.subheader("Run history (pipeline_run_audit)")
    if audit.empty:
        st.info("Belum ada run tercatat.")
    else:
        last = audit.iloc[0]
        r = st.columns(4)
        r[0].metric("Last status", last["status"])
        r[1].metric("Raw / clean", f"{int(last['raw_count'] or 0):,} / {int(last['clean_count'] or 0):,}")
        r[2].metric("Rejected", int(last["rejected_count"] or 0))
        r[3].metric("Duration (s)", f"{last['execution_duration_sec'] or 0:.1f}")
        st.dataframe(audit, hide_index=True, width="stretch")
    st.subheader("Quarantine: failures per rule (latest successful run)")
    if rules.empty:
        st.success("Tidak ada record yang ditolak pada run terakhir.")
    else:
        st.dataframe(rules, hide_index=True, width="stretch")
    with st.expander("Pre-aggregated summary tables (computed by PySpark, latest window)"):
        for name, tbl in summaries.items():
            st.markdown(f"**{name}**")
            st.dataframe(tbl, hide_index=True, width="stretch")