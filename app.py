import os
import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from sqlalchemy import create_engine
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

# ==========================================
# BLOK 0: KONFIGURASI HALAMAN & STATE SESI
# ==========================================
st.set_page_config(
    page_title="Dashboard Segmentasi Pelanggan | PT Tri Bangun Usaha Persada",
    layout="wide",
    initial_sidebar_state="collapsed"
)

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
if "role" not in st.session_state:
    st.session_state.role = None
if "page" not in st.session_state:
    st.session_state.page = "dashboard"

URUTAN_SEGMEN = ["Pelanggan Inti", "Pelanggan Rutin", "Pelanggan Pasif"]
RANK_SEGMEN = {nama: idx for idx, nama in enumerate(URUTAN_SEGMEN)}

WARNA_SEGMEN = {
    "Pelanggan Inti": "#16a34a",   # Hijau
    "Pelanggan Rutin": "#dc2626",  # Merah
    "Pelanggan Pasif": "#ec4899",  # Pink
}

st.markdown("""
    <style>
        .main { background-color: #f4f6f9; }
        .block-container { padding-top: 3rem; padding-bottom: 2rem; }
        .zone-card {
            background-color: #ffffff;
            padding: 20px;
            border-radius: 8px;
            border: 1px solid #e0e0e0;
            box-shadow: 0 2px 4px rgba(0,0,0,0.02);
            margin-bottom: 20px;
        }
        .zone-title {
            color: #0f172a;
            font-size: 1.15rem;
            font-weight: 700;
            border-bottom: 2px solid #0066cc;
            padding-bottom: 6px;
            margin-bottom: 15px;
        }
        .kpi-box {
            background-color: #f8fafc;
            border: 1px solid #e2e8f0;
            border-radius: 6px;
            padding: 8px 10px;
            text-align: center;
            min-height: 105px;
        }
        .kpi-title {
            font-size: 0.7rem;
            color: #64748b;
            font-weight: 600;
            text-transform: uppercase;
        }
        .kpi-value {
            font-size: 1rem;
            color: #0f172a;
            font-weight: 700;
            margin-top: 2px;
        }
        .kpi-sub {
            font-size: 0.65rem;
            color: #0284c7;
            font-weight: 600;
            margin-top: 2px;
        }
        .kpi-thresh {
            font-size: 0.62rem;
            font-weight: 700;
            margin-top: 4px;
            padding: 2px 6px;
            border-radius: 4px;
            display: inline-block;
        }
        .status-aman {
            background-color: #dcfce7;
            color: #166534;
        }
        .status-pantau {
            background-color: #fef3c7;
            color: #92400e;
        }
        .status-kritis {
            background-color: #fee2e2;
            color: #991b1b;
        }
        .login-card {
            max-width: 400px;
            margin: 5rem auto;
            padding: 30px;
            background: white;
            border-radius: 10px;
            box-shadow: 0 4px 12px rgba(0,0,0,0.05);
            border: 1px solid #e2e8f0;
        }
    </style>
""", unsafe_allow_html=True)

THRESHOLDS = {
    "kpi1_min_aktif": 55,
    "kpi1_pantau_aktif": 45,
    "kpi2_target_dominan": "Pelanggan Rutin",
    "kpi3_min_omset_m": 100.0,
    "kpi3_pantau_omset_m": 75.0,
    "kpi4_min_aman_pct": 50.0,
    "kpi4_max_aman_pct": 70.0,
    "kpi4_max_pantau_pct": 80.0,
    "kpi5_max_pindah": 60,
    "kpi5_pantau_pindah": 75,
    "kpi6_max_status": 60,
    "kpi6_pantau_status": 75,
}


def format_rupiah_id(nominal):
    if pd.isnull(nominal):
        return "-"
    s = f"{nominal:,.0f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"Rp {s}"


def format_label_juta_atau_m(nominal_rupiah):
    if pd.isnull(nominal_rupiah) or nominal_rupiah == 0:
        return "Rp 0 Juta"
    if abs(nominal_rupiah) >= 1_000_000_000:
        nilai_m = nominal_rupiah / 1_000_000_000
        s = f"{nilai_m:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return f"Rp {s} Miliar"
    nilai_jt = nominal_rupiah / 1_000_000
    s = f"{nilai_jt:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"Rp {s} Juta"


def eval_min_threshold(val, min_aman, min_pantau):
    if val >= min_aman:
        return "Aman", "status-aman"
    elif val >= min_pantau:
        return "Pantau", "status-pantau"
    return "Kritis", "status-kritis"


def eval_max_threshold(val, max_aman, max_pantau):
    if val <= max_aman:
        return "Aman", "status-aman"
    elif val <= max_pantau:
        return "Pantau", "status-pantau"
    return "Kritis", "status-kritis"


def eval_inti_share_threshold(pct_val):
    if THRESHOLDS["kpi4_min_aman_pct"] <= pct_val <= THRESHOLDS["kpi4_max_aman_pct"]:
        return "Aman", "status-aman"
    elif pct_val <= THRESHOLDS["kpi4_max_pantau_pct"]:
        return "Pantau", "status-pantau"
    return "Kritis", "status-kritis"


def hitung_porsi_inti(df_subset):
    if df_subset is None or df_subset.empty:
        return 0.0
    total_nilai = df_subset['monetary_nilai'].sum()
    if pd.isnull(total_nilai) or total_nilai <= 0:
        return 0.0
    nilai_inti = df_subset[df_subset['nama_segmen'] == 'Pelanggan Inti']['monetary_nilai'].sum()
    if pd.isnull(nilai_inti):
        nilai_inti = 0.0
    return float(nilai_inti / total_nilai * 100.0)


def urutkan_tabel_segmen(df_in):
    if df_in.empty:
        return df_in.copy()
    out = df_in.copy()
    out["_rank_seg"] = out["nama_segmen"].map(RANK_SEGMEN).fillna(99)
    out["_sort_mon"] = out["monetary_nilai"].fillna(-1)
    out = out.sort_values(by=["_rank_seg", "_sort_mon", "nama_pelanggan"], ascending=[True, False, True])
    return out.drop(columns=["_rank_seg", "_sort_mon"]).reset_index(drop=True)


def siapkan_tabel_tampilan(df_terurut):
    df_display = df_terurut[[
        'nama_pelanggan',
        'nama_segmen',
        'recency_hari',
        'frequency_transaksi',
        'monetary_nilai',
        'status_perpindahan',
        'jarak_ke_centroid'
    ]].copy()
    df_display.columns = [
        'Nama Pelanggan',
        'Segmen',
        'Recency (Hari)',
        'Frequency (Faktur)',
        'Monetary (Rp)',
        'Status Perpindahan',
        'Jarak ke Centroid'
    ]

    df_display['Monetary (Rp)'] = df_display['Monetary (Rp)'].apply(format_rupiah_id)
    df_display['Recency (Hari)'] = df_display['Recency (Hari)'].apply(lambda x: f"{int(x)}" if pd.notnull(x) else "-")
    df_display['Frequency (Faktur)'] = df_display['Frequency (Faktur)'].apply(lambda x: f"{int(x)}" if pd.notnull(x) else "-")
    df_display['Jarak ke Centroid'] = df_display['Jarak ke Centroid'].apply(lambda x: f"{x:.4f}" if pd.notnull(x) else "-")

    df_display.insert(0, "No", range(1, len(df_display) + 1))
    return df_display


def render_kpi_card(title, value, sub_text, thresh_label, status_text, status_class, value_style=""):
    st.markdown(
        f"""
        <div class="kpi-box">
            <div class="kpi-title">{title}</div>
            <div class="kpi-value" style="{value_style}">{value}</div>
            <div class="kpi-sub">{sub_text}</div>
            <div class="kpi-thresh {status_class}">{thresh_label} • {status_text}</div>
        </div>
        """,
        unsafe_allow_html=True
    )


DB_URL = "postgresql://kanechen@localhost:5432/dwh_tribangun"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_FALLBACK_PATH = os.path.join(BASE_DIR, "data_snapshot.csv")
MANUAL_PDF_PATH = os.path.join(BASE_DIR, "buku_manual.pdf")


@st.cache_resource
def get_engine():
    return create_engine(DB_URL, connect_args={"connect_timeout": 2})


@st.cache_data
def load_data():
    query = """
        SELECT 
            s.sk_waktu,
            w.tanggal AS tanggal_potret,
            w.kuartal,
            w.tahun,
            s.sk_pelanggan,
            p.nama_baku AS nama_pelanggan,
            s.recency AS recency_hari,
            s.frequency AS frequency_transaksi,
            s.monetary AS monetary_nilai,
            s.sk_segmen,
            seg.nama_segmen,
            s.jarak_ke_centroid,
            s.sk_segmen_potret_sebelumnya,
            s.status_perpindahan
        FROM fact_rfm_snapshot s
        JOIN dim_waktu w ON s.sk_waktu = w.sk_waktu
        JOIN dim_pelanggan p ON s.sk_pelanggan = p.sk_pelanggan
        LEFT JOIN dim_segmen seg ON s.sk_segmen = seg.sk_segmen
        ORDER BY w.tanggal ASC, s.sk_pelanggan;
    """
    try:
        engine = get_engine()
        df_db = pd.read_sql(query, engine)
        df_db.to_csv(CSV_FALLBACK_PATH, index=False)
        return df_db
    except Exception:
        if os.path.exists(CSV_FALLBACK_PATH):
            return pd.read_csv(CSV_FALLBACK_PATH)
        raise


@st.cache_data
def hitung_evaluasi_keseluruhan(df_source):
    """Menghitung WCSS (Elbow) dan Silhouette Score secara keseluruhan untuk k = 2..6."""
    sub = df_source[df_source['nama_segmen'].isin(URUTAN_SEGMEN)].dropna(
        subset=['recency_hari', 'frequency_transaksi', 'monetary_nilai']
    ).copy()
    if len(sub) < 4:
        return pd.DataFrame(columns=["k", "wcss", "silhouette"])

    X = pd.DataFrame({
        "recency": sub["recency_hari"].astype(float),
        "f_log": np.log1p(sub["frequency_transaksi"].clip(lower=0).astype(float)),
        "m_log": np.log1p(sub["monetary_nilai"].clip(lower=0).astype(float)),
    })
    X_scaled = StandardScaler().fit_transform(X)

    rows = []
    max_k = min(6, len(X_scaled) - 1)
    for k in range(2, max_k + 1):
        km = KMeans(n_clusters=k, random_state=42, n_init=10)
        labels = km.fit_predict(X_scaled)
        rows.append({
            "k": int(k),
            "wcss": float(km.inertia_),
            "silhouette": float(silhouette_score(X_scaled, labels))
        })

    return pd.DataFrame(rows)


df = load_data()


# ==========================================
# BLOK 1: HALAMAN MASUK (LOGIN PAGE)
# ==========================================
def show_login_page():
    st.markdown("<br><br>", unsafe_allow_html=True)
    col1, col2, col3 = st.columns([1, 1.2, 1])
    with col2:
        st.markdown('<div class="login-card">', unsafe_allow_html=True)
        st.markdown("<h3 style='text-align: center; color: #0f172a;'>🔐 Masuk Sistem</h3>", unsafe_allow_html=True)
        st.markdown("<p style='text-align: center; color: #64748b; font-size: 0.85rem;'>PT Tri Bangun Usaha Persada — BI Dashboard</p>", unsafe_allow_html=True)
        
        with st.form("login_form"):
            email_input = st.text_input("Surel Perusahaan", placeholder="contoh: admin@tribangun.com atau user@tribangun.com")
            password_input = st.text_input("Kata Sandi", type="password", placeholder="••••••••")
            submit_btn = st.form_submit_button("Masuk", use_container_width=True)
            
            if submit_btn:
                if email_input == "admin@tribangun.com" and password_input == "tribangun2026":
                    st.session_state.logged_in = True
                    st.session_state.role = "admin"
                    st.session_state.page = "dashboard"
                    st.success("Login Admin Berhasil! Mengarahkan ke dashboard...")
                    st.rerun()
                elif email_input == "user@tribangun.com" and password_input == "tribangun2026":
                    st.session_state.logged_in = True
                    st.session_state.role = "user"
                    st.session_state.page = "dashboard"
                    st.success("Login User Berhasil! Mengarahkan ke dashboard...")
                    st.rerun()
                else:
                    st.error("Surel atau kata sandi salah!")
        st.markdown('</div>', unsafe_allow_html=True)


# ==========================================
# BLOK 2: HALAMAN RINCIAN PELANGGAN TERAMATI
# ==========================================
def show_rincian_pelanggan():
    if st.button("Kembali ke Dashboard Utama"):
        st.session_state.page = "dashboard"
        st.rerun()

    st.markdown("### Halaman Rincian Pelanggan Teramati & Status")
    st.markdown("<p style='color: #64748b; margin-top: -10px;'>Menampilkan pelanggan teramati (bersegmen aktif) beserta metrik RFM, jarak ke centroid, dan status perpindahan.</p>", unsafe_allow_html=True)

    df_teramati_all = df[df['nama_segmen'].isin(URUTAN_SEGMEN)].copy()

    col_f1, col_f2, col_f3 = st.columns(3)
    tanggal_options_rincian = ["Semua Potret"] + list(sorted(df_teramati_all['tanggal_potret'].unique(), reverse=True))
    selected_date = col_f1.selectbox("Pilih Tanggal Potret", tanggal_options_rincian, key="rincian_tgl")
    
    segmen_list = ["Semua Segmen"] + URUTAN_SEGMEN
    selected_seg = col_f2.selectbox("Filter Segmen", segmen_list, key="rincian_seg")

    search_rincian = col_f3.text_input("Cari Nama Pelanggan", "", key="search_rincian_input")

    df_filtered = df_teramati_all.copy()
    if selected_date != "Semua Potret":
        df_filtered = df_filtered[df_filtered['tanggal_potret'] == selected_date]
    if selected_seg != "Semua Segmen":
        df_filtered = df_filtered[df_filtered['nama_segmen'] == selected_seg]
    if search_rincian:
        df_filtered = df_filtered[df_filtered['nama_pelanggan'].str.contains(search_rincian, case=False, na=False)]

    df_filtered = urutkan_tabel_segmen(df_filtered)

    st.caption(f"Menampilkan {len(df_filtered)} pelanggan teramati sesuai filter.")

    df_display = siapkan_tabel_tampilan(df_filtered)
    st.dataframe(
        df_display,
        use_container_width=True,
        hide_index=True,
        height=450,
        column_config={"No": st.column_config.NumberColumn("No", width="small")}
    )


# ==========================================
# BLOK 2B: HALAMAN METHOD KHUSUS ADMIN (KESELURUHAN)
# ==========================================
def show_method_page():
    if st.session_state.role != "admin":
        st.session_state.page = "dashboard"
        st.rerun()

    nav_l, nav_r = st.columns([4, 1])
    with nav_l:
        st.markdown("### Method: Elbow, Silhouette, RFM & K-Means Centroid")
        st.markdown("<p style='color: #64748b; margin-top: -10px;'>Ringkasan keseluruhan metode evaluasi klaster, profil RFM, dan centroid segmen.</p>", unsafe_allow_html=True)
    with nav_r:
        if st.button("Kembali ke Dashboard", use_container_width=True):
            st.session_state.page = "dashboard"
            st.rerun()

    df_all = df[df['nama_segmen'].isin(URUTAN_SEGMEN)].dropna(
        subset=['recency_hari', 'frequency_transaksi', 'monetary_nilai']
    ).copy()

    # --- 1. GRAFIK ELBOW & SILHOUETTE + TABEL NILAI PER k ---
    st.markdown('<div class="zone-card">', unsafe_allow_html=True)
    st.markdown('<div class="zone-title">1. Elbow & Silhouette Score (Keseluruhan)</div>', unsafe_allow_html=True)
    eval_df = hitung_evaluasi_keseluruhan(df_all)
    if not eval_df.empty:
        c_el, c_si = st.columns(2)
        with c_el:
            fig_elbow = go.Figure()
            fig_elbow.add_trace(go.Scatter(
                x=eval_df["k"],
                y=eval_df["wcss"],
                mode="lines+markers",
                line=dict(color="#ef4444", width=3),
                marker=dict(size=10, color="#991b1b", line=dict(color="#ffffff", width=2)),
                name="WCSS"
            ))
            fig_elbow.update_layout(
                title="Elbow Curve (WCSS)",
                xaxis_title="Jumlah Klaster (k)",
                yaxis_title="WCSS",
                height=290,
                margin=dict(t=40, b=20, l=20, r=20),
                plot_bgcolor="#fff7ed",
                paper_bgcolor="#ffffff"
            )
            st.plotly_chart(fig_elbow, use_container_width=True)

        with c_si:
            fig_sil = go.Figure()
            fig_sil.add_trace(go.Scatter(
                x=eval_df["k"],
                y=eval_df["silhouette"],
                mode="lines+markers",
                line=dict(color="#2563eb", width=3),
                marker=dict(size=10, color="#f59e0b", line=dict(color="#1e3a8a", width=2)),
                name="Silhouette"
            ))
            fig_sil.update_layout(
                title="Silhouette Score per k",
                xaxis_title="Jumlah Klaster (k)",
                yaxis_title="Silhouette Score",
                height=290,
                margin=dict(t=40, b=20, l=20, r=20),
                plot_bgcolor="#eff6ff",
                paper_bgcolor="#ffffff"
            )
            st.plotly_chart(fig_sil, use_container_width=True)

        tabel_k = pd.DataFrame({
            "Klaster (k)": eval_df["k"].apply(lambda x: f"k = {int(x)}"),
            "Nilai Elbow (WCSS)": eval_df["wcss"].map(lambda x: f"{x:,.2f}"),
            "Nilai Silhouette": eval_df["silhouette"].map(lambda x: f"{x:.4f}")
        })
        st.dataframe(tabel_k, use_container_width=True, hide_index=True)
    else:
        st.info("Data belum mencukupi untuk evaluasi klaster.")
    st.markdown('</div>', unsafe_allow_html=True)

    # --- 2. GRAFIK RFM KESELURUHAN + TABEL PROFIL RFM ---
    st.markdown('<div class="zone-card">', unsafe_allow_html=True)
    st.markdown('<div class="zone-title">2. Profil RFM per Segmen (Keseluruhan)</div>', unsafe_allow_html=True)
    if not df_all.empty:
        rfm_agg = df_all.groupby("nama_segmen", as_index=False).agg(
            avg_recency=("recency_hari", "mean"),
            avg_frequency=("frequency_transaksi", "mean"),
            avg_monetary_jt=("monetary_nilai", lambda s: float(s.mean() / 1_000_000)),
            total_monetary=("monetary_nilai", "sum")
        )
        rfm_agg["_ord"] = rfm_agg["nama_segmen"].map(RANK_SEGMEN).fillna(99)
        rfm_agg = rfm_agg.sort_values("_ord")

        r1, r2, r3 = st.columns(3)
        with r1:
            fig_r = px.bar(
                rfm_agg, x="nama_segmen", y="avg_recency",
                color="nama_segmen", color_discrete_map=WARNA_SEGMEN,
                category_orders={"nama_segmen": URUTAN_SEGMEN},
                text_auto=".1f", title="Rata-rata Recency (Hari)"
            )
            fig_r.update_layout(showlegend=False, height=270, margin=dict(t=40, b=20, l=15, r=15), xaxis_title="", yaxis_title="Hari")
            st.plotly_chart(fig_r, use_container_width=True)

        with r2:
            fig_f = px.bar(
                rfm_agg, x="nama_segmen", y="avg_frequency",
                color="nama_segmen", color_discrete_map=WARNA_SEGMEN,
                category_orders={"nama_segmen": URUTAN_SEGMEN},
                text_auto=".1f", title="Rata-rata Frequency (Faktur)"
            )
            fig_f.update_layout(showlegend=False, height=270, margin=dict(t=40, b=20, l=15, r=15), xaxis_title="", yaxis_title="Faktur")
            st.plotly_chart(fig_f, use_container_width=True)

        with r3:
            fig_m = px.bar(
                rfm_agg, x="nama_segmen", y="avg_monetary_jt",
                color="nama_segmen", color_discrete_map=WARNA_SEGMEN,
                category_orders={"nama_segmen": URUTAN_SEGMEN},
                text_auto=".1f", title="Rata-rata Monetary (Juta Rp)"
            )
            fig_m.update_layout(showlegend=False, height=270, margin=dict(t=40, b=20, l=15, r=15), xaxis_title="", yaxis_title="Juta Rp")
            st.plotly_chart(fig_m, use_container_width=True)

        tabel_rfm = pd.DataFrame({
            "Segmen": rfm_agg["nama_segmen"],
            "Rata-rata Recency (Hari)": rfm_agg["avg_recency"].map(lambda x: f"{x:.1f}"),
            "Rata-rata Frequency": rfm_agg["avg_frequency"].map(lambda x: f"{x:.1f}"),
            "Rata-rata Monetary": rfm_agg["total_monetary"].div(
                rfm_agg["nama_segmen"].map(df_all["nama_segmen"].value_counts())
            ).apply(format_rupiah_id),
        })
        st.dataframe(tabel_rfm, use_container_width=True, hide_index=True)
    else:
        st.info("Tidak ada data RFM.")
    st.markdown('</div>', unsafe_allow_html=True)

    # --- 3. GRAFIK K-MEANS & CENTROID KESELURUHAN + TABEL CENTROID ---
    st.markdown('<div class="zone-card">', unsafe_allow_html=True)
    st.markdown('<div class="zone-title">3. Klasterisasi K-Means & Centroid (Keseluruhan)</div>', unsafe_allow_html=True)
    if not df_all.empty:
        km_df = df_all.copy()
        km_df["f_log"] = np.log1p(km_df["frequency_transaksi"].clip(lower=0).astype(float))
        km_df["m_log"] = np.log1p(km_df["monetary_nilai"].clip(lower=0).astype(float))

        fig_km = go.Figure()
        centroid_rows = []

        for seg in URUTAN_SEGMEN:
            d_seg = km_df[km_df["nama_segmen"] == seg]
            warna = WARNA_SEGMEN[seg]
            if not d_seg.empty:
                fig_km.add_trace(go.Scatter(
                    x=d_seg["recency_hari"],
                    y=d_seg["m_log"],
                    mode="markers",
                    name=seg,
                    text=d_seg["nama_pelanggan"],
                    marker=dict(size=8, color=warna, opacity=0.7, line=dict(color="#111827", width=0.7)),
                    hovertemplate="<b>%{text}</b><br>Segmen: " + seg + "<br>Recency: %{x} hari<br>ln(1+M): %{y:.2f}<extra></extra>"
                ))
                cx = float(d_seg["recency_hari"].mean())
                cf = float(d_seg["frequency_transaksi"].mean())
                cm = float(d_seg["monetary_nilai"].mean())
                cy = float(d_seg["m_log"].mean())

                fig_km.add_trace(go.Scatter(
                    x=[cx],
                    y=[cy],
                    mode="markers+text",
                    name=f"Centroid {seg.replace('Pelanggan ', '')}",
                    text=[f"C-{seg.split()[-1]}"],
                    textposition="top center",
                    marker=dict(symbol="diamond", size=18, color=warna, line=dict(color="#000000", width=2.5)),
                    hovertemplate=f"<b>Centroid {seg}</b><br>Recency: {cx:.1f} hari<br>ln(1+M): {cy:.2f}<extra></extra>"
                ))

                centroid_rows.append({
                    "Segmen": seg,
                    "Centroid Recency (Hari)": f"{cx:.2f}",
                    "Centroid Frequency": f"{cf:.2f}",
                    "Centroid Monetary": format_rupiah_id(cm),
                    "Centroid ln(1+M)": f"{cy:.4f}"
                })

        fig_km.update_layout(
            title="Peta Klaster K-Means & Centroid (Hijau = Inti, Merah = Rutin, Pink = Pasif)",
            xaxis_title="Recency (Hari)",
            yaxis_title="ln(1 + Monetary)",
            height=380,
            margin=dict(t=45, b=25, l=25, r=25),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
        )
        st.plotly_chart(fig_km, use_container_width=True)

        if centroid_rows:
            st.dataframe(pd.DataFrame(centroid_rows), use_container_width=True, hide_index=True)
    else:
        st.info("Tidak ada data K-Means.")
    st.markdown('</div>', unsafe_allow_html=True)


# ==========================================
# BLOK 3: HALAMAN DASHBOARD SEGMENTASI UTAMA (3 ZONA)
# ==========================================
def show_dashboard_page():
    is_admin = (st.session_state.role == "admin")
    role_label = "Admin" if is_admin else "User"

    if is_admin:
        top_col1, top_col2, top_col3, top_col4, top_col5 = st.columns([2.4, 0.9, 1.05, 0.85, 0.8])
    else:
        top_col1, top_col2, top_col3, top_col4 = st.columns([2.7, 1.0, 1.1, 0.8])

    with top_col1:
        st.markdown("### Dashboard Segmentasi Pelanggan")
        st.markdown(
            "<p style='color: #64748b; margin-top: -10px; margin-bottom: 2px;'>PT Tri Bangun Usaha Persada</p>"
            f"<p style='color: #475569; font-size: 0.8rem; margin-top: 0px;'>Pembuat Web: <b>Kane Chen</b> — Sistem Informasi (NIM: 825230145) • Role: <b>{role_label}</b></p>",
            unsafe_allow_html=True
        )
    with top_col2:
        if st.button("Buka Rincian", use_container_width=True):
            st.session_state.page = "rincian"
            st.rerun()
    with top_col3:
        if os.path.exists(MANUAL_PDF_PATH):
            with open(MANUAL_PDF_PATH, "rb") as f_pdf:
                st.download_button(
                    label="Buku Manual",
                    data=f_pdf.read(),
                    file_name="buku_manual.pdf",
                    mime="application/pdf",
                    use_container_width=True
                )
        else:
            st.button("Buku Manual", use_container_width=True, disabled=True)

    if is_admin:
        with top_col4:
            if st.button("Method", use_container_width=True):
                st.session_state.page = "method"
                st.rerun()
        with top_col5:
            if st.button("Keluar", use_container_width=True):
                st.session_state.logged_in = False
                st.session_state.role = None
                st.session_state.page = "dashboard"
                st.rerun()
    else:
        with top_col4:
            if st.button("Keluar", use_container_width=True):
                st.session_state.logged_in = False
                st.session_state.role = None
                st.session_state.page = "dashboard"
                st.rerun()

    # --- ZONA 1 ---
    st.markdown('<div class="zone-card">', unsafe_allow_html=True)
    st.markdown('<div class="zone-title">Zona 1: Pemantauan (Indikator Kinerja Utama, Pembanding Kuartal & Threshold)</div>', unsafe_allow_html=True)

    col_f1, col_f2, col_f3 = st.columns(3)
    tanggal_options = ["Semua Potret"] + list(sorted(df['tanggal_potret'].unique(), reverse=True))
    selected_date = col_f1.selectbox("Pilih Tanggal Potret (Snapshot)", tanggal_options)

    tanggal_sorted = sorted(df['tanggal_potret'].unique())
    if selected_date != "Semua Potret":
        current_idx = tanggal_sorted.index(selected_date)
        prev_date = tanggal_sorted[current_idx - 1] if current_idx > 0 else None
        df_base_current = df[df['tanggal_potret'] == selected_date].copy()
        df_base_prev = df[df['tanggal_potret'] == prev_date].copy() if prev_date else pd.DataFrame()
        is_all_snapshots = False
    else:
        df_base_current = df.copy()
        df_base_prev = pd.DataFrame()
        is_all_snapshots = True

    df_current = df_base_current.copy()
    df_prev = df_base_prev.copy()

    segmen_options = ["Semua Segmen"] + URUTAN_SEGMEN
    selected_segmen = col_f2.selectbox("Filter Segmen", segmen_options)

    if selected_segmen != "Semua Segmen":
        df_current = df_current[df_current['nama_segmen'] == selected_segmen]
        if not df_prev.empty:
            df_prev = df_prev[df_prev['nama_segmen'] == selected_segmen]

    search_pelanggan = col_f3.text_input("Cari Nama Pelanggan", "")
    if search_pelanggan:
        df_current = df_current[df_current['nama_pelanggan'].str.contains(search_pelanggan, case=False, na=False)]

    df_teramati = df_current[df_current['nama_segmen'].isin(URUTAN_SEGMEN)].copy()

    st.markdown("<br>", unsafe_allow_html=True)

    kpi1_aktif = int(df_teramati['recency_hari'].notnull().sum())
    total_terdaftar = 107
    if is_all_snapshots:
        sub_kpi1 = "Gabungan Semua Potret"
    elif not df_prev.empty:
        prev_kpi1 = int(df_prev[df_prev['nama_segmen'].isin(URUTAN_SEGMEN)]['recency_hari'].notnull().sum())
        diff_kpi1 = kpi1_aktif - prev_kpi1
        sub_kpi1 = f"Lalu: {prev_kpi1} (Δ {diff_kpi1:+d})"
    else:
        sub_kpi1 = "Potret Awal"
    st1_label, st1_cls = eval_min_threshold(kpi1_aktif, THRESHOLDS["kpi1_min_aktif"], THRESHOLDS["kpi1_pantau_aktif"])

    dominant_segmen = df_teramati['nama_segmen'].mode()
    kpi2_text = dominant_segmen[0] if not dominant_segmen.empty else "-"
    if is_all_snapshots:
        sub_kpi2 = "Gabungan Semua Potret"
    elif not df_prev.empty:
        prev_dominant = df_prev[df_prev['nama_segmen'].isin(URUTAN_SEGMEN)]['nama_segmen'].mode()
        prev_kpi2_text = prev_dominant[0] if not prev_dominant.empty else "-"
        sub_kpi2 = f"Lalu: {prev_kpi2_text}"
    else:
        sub_kpi2 = "Potret Awal"
    if kpi2_text == THRESHOLDS["kpi2_target_dominan"]:
        st2_label, st2_cls = "Aman", "status-aman"
    elif kpi2_text == "Pelanggan Pasif":
        st2_label, st2_cls = "Kritis", "status-kritis"
    else:
        st2_label, st2_cls = "Pantau", "status-pantau"

    kpi3_monetary = float(df_teramati['monetary_nilai'].sum() / 1_000_000_000)
    if is_all_snapshots:
        sub_kpi3 = "Gabungan Semua Potret"
    elif not df_prev.empty:
        prev_kpi3 = float(df_prev[df_prev['nama_segmen'].isin(URUTAN_SEGMEN)]['monetary_nilai'].sum() / 1_000_000_000)
        diff_kpi3 = kpi3_monetary - prev_kpi3
        sub_kpi3 = f"Lalu: Rp {prev_kpi3:.1f}M (Δ {diff_kpi3:+.1f}M)"
    else:
        sub_kpi3 = "Potret Awal"
    st3_label, st3_cls = eval_min_threshold(kpi3_monetary, THRESHOLDS["kpi3_min_omset_m"], THRESHOLDS["kpi3_pantau_omset_m"])

    kpi4_inti_pct = hitung_porsi_inti(df_base_current[df_base_current['nama_segmen'].isin(URUTAN_SEGMEN)])
    if is_all_snapshots:
        sub_kpi4 = "Semua Potret"
    elif not df_base_prev.empty:
        prev_kpi4_pct = hitung_porsi_inti(df_base_prev[df_base_prev['nama_segmen'].isin(URUTAN_SEGMEN)])
        diff_kpi4 = kpi4_inti_pct - prev_kpi4_pct
        sub_kpi4 = f"Lalu: {prev_kpi4_pct:.2f}% (Δ {diff_kpi4:+.2f}%)"
    else:
        sub_kpi4 = "Potret Awal"
    st4_label, st4_cls = eval_inti_share_threshold(kpi4_inti_pct)

    kpi5_pindah = int(df_current['status_perpindahan'].isin(['Tetap', 'Naik', 'Turun']).sum())
    if is_all_snapshots:
        sub_kpi5 = "Gabungan Semua Potret"
    elif not df_prev.empty:
        prev_kpi5 = int(df_prev['status_perpindahan'].isin(['Tetap', 'Naik', 'Turun']).sum())
        diff_kpi5 = kpi5_pindah - prev_kpi5
        sub_kpi5 = f"Lalu: {prev_kpi5} orang (Δ {diff_kpi5:+d})"
    else:
        sub_kpi5 = "Potret Awal"
    st5_label, st5_cls = eval_max_threshold(kpi5_pindah, THRESHOLDS["kpi5_max_pindah"], THRESHOLDS["kpi5_pantau_pindah"])

    kpi6_hadir = int(df_current['status_perpindahan'].isin(['Masuk', 'Kembali', 'Keluar', 'Tidak Hadir']).sum())
    if is_all_snapshots:
        sub_kpi6 = "Gabungan Semua Potret"
    elif not df_prev.empty:
        prev_kpi6 = int(df_prev['status_perpindahan'].isin(['Masuk', 'Kembali', 'Keluar', 'Tidak Hadir']).sum())
        diff_kpi6 = kpi6_hadir - prev_kpi6
        sub_kpi6 = f"Lalu: {prev_kpi6} orang (Δ {diff_kpi6:+d})"
    else:
        sub_kpi6 = "Potret Awal"
    st6_label, st6_cls = eval_max_threshold(kpi6_hadir, THRESHOLDS["kpi6_max_status"], THRESHOLDS["kpi6_pantau_status"])

    kc1, kc2, kc3, kc4, kc5, kc6 = st.columns(6)
    with kc1:
        render_kpi_card("KPI-1 Pelanggan Aktif", f"{kpi1_aktif}/{total_terdaftar}", sub_kpi1, f"Min {THRESHOLDS['kpi1_min_aktif']}", st1_label, st1_cls)
    with kc2:
        render_kpi_card("KPI-2 Segmen Dominan", kpi2_text, sub_kpi2, "Target Rutin", st2_label, st2_cls, value_style="font-size: 0.8rem; margin-top: 3px;")
    with kc3:
        render_kpi_card("KPI-3 Total Omset", f"Rp {kpi3_monetary:.1f}M", sub_kpi3, f"Min Rp {THRESHOLDS['kpi3_min_omset_m']:.0f}M", st3_label, st3_cls)
    with kc4:
        render_kpi_card("KPI-4 Omset Pelanggan Inti", f"{kpi4_inti_pct:.2f}%", sub_kpi4, "Aman 50–70%", st4_label, st4_cls)
    with kc5:
        render_kpi_card("KPI-5 Pindah Segmen", f"{kpi5_pindah} Orang", sub_kpi5, f"Maks {THRESHOLDS['kpi5_max_pindah']}", st5_label, st5_cls)
    with kc6:
        render_kpi_card("KPI-6 Status Pelanggan", f"{kpi6_hadir} Orang", sub_kpi6, f"Maks {THRESHOLDS['kpi6_max_status']}", st6_label, st6_cls)

    st.markdown('</div>', unsafe_allow_html=True)

    # --- ZONA 2 ---
    st.markdown('<div class="zone-card">', unsafe_allow_html=True)
    st.markdown('<div class="zone-title">Zona 2: Penelusuran (Komposisi Pelanggan, Nilai Transaksi, & Matriks Perpindahan)</div>', unsafe_allow_html=True)

    col_z1, col_z2, col_z3 = st.columns(3)
    urutan_aktif_grafik = [s for s in URUTAN_SEGMEN if s in df_teramati['nama_segmen'].unique()]

    with col_z1:
        st.markdown("##### **Komposisi Pelanggan**")
        if urutan_aktif_grafik:
            comp_counts = df_teramati['nama_segmen'].value_counts()
            comp_data = pd.DataFrame({
                'Segmen': urutan_aktif_grafik,
                'Jumlah': [int(comp_counts.get(s, 0)) for s in urutan_aktif_grafik]
            })
            fig_c1 = px.bar(
                comp_data,
                x='Jumlah',
                y='Segmen',
                orientation='h',
                text_auto=True,
                category_orders={'Segmen': urutan_aktif_grafik}
            )
            fig_c1.update_layout(
                margin=dict(t=10, b=10, l=10, r=10),
                height=280,
                xaxis_title="",
                yaxis_title="",
                yaxis=dict(autorange="reversed")
            )
            st.plotly_chart(fig_c1, use_container_width=True)
        else:
            st.info("Tidak ada data pelanggan teramati.")

    with col_z2:
        st.markdown("##### **Nilai Transaksi (Rp)**")
        if urutan_aktif_grafik:
            mon_sums = df_teramati.groupby('nama_segmen')['monetary_nilai'].sum()
            mon_data = pd.DataFrame({
                'nama_segmen': urutan_aktif_grafik,
                'monetary_nilai': [float(mon_sums.get(s, 0.0)) for s in urutan_aktif_grafik]
            })
            mon_data['Monetary (Juta)'] = mon_data['monetary_nilai'] / 1_000_000
            mon_data['Label Nilai'] = mon_data['monetary_nilai'].apply(format_label_juta_atau_m)
            mon_data['Nominal Penuh'] = mon_data['monetary_nilai'].apply(format_rupiah_id)

            fig_c2 = px.bar(
                mon_data,
                x='Monetary (Juta)',
                y='nama_segmen',
                orientation='h',
                text='Label Nilai',
                custom_data=['Nominal Penuh'],
                category_orders={'nama_segmen': urutan_aktif_grafik}
            )
            fig_c2.update_traces(
                textposition='inside',
                insidetextanchor='middle',
                hovertemplate="<b>%{y}</b><br>Ringkas: %{text}<br>Total: %{customdata[0]}<extra></extra>"
            )
            fig_c2.update_layout(
                margin=dict(t=10, b=10, l=10, r=10),
                height=280,
                xaxis_title="Satuan Juta Rupiah",
                yaxis_title="",
                yaxis=dict(autorange="reversed")
            )
            st.plotly_chart(fig_c2, use_container_width=True)
        else:
            st.info("Tidak ada data nilai transaksi.")

    with col_z3:
        st.markdown("##### **Matriks Perpindahan Segmen**")
        st.markdown("<p style='font-size: 0.65rem; color: #64748b; margin-top: -5px;'>Y: Kuartal Lalu (Inti, Rutin, Pasif) ➔ X: Kuartal Sekarang</p>", unsafe_allow_html=True)
        
        label_pendek = ["Inti", "Rutin", "Pasif"]
        segmen_nama_map = {
            1: "Pelanggan Inti",
            2: "Pelanggan Rutin",
            3: "Pelanggan Pasif",
            "Pelanggan Inti": "Pelanggan Inti",
            "Pelanggan Rutin": "Pelanggan Rutin",
            "Pelanggan Pasif": "Pelanggan Pasif"
        }
        
        df_matrix = df_teramati.copy()
        df_matrix['Kuartal Lalu'] = df_matrix['sk_segmen_potret_sebelumnya'].map(segmen_nama_map)
        df_matrix['Kuartal Sekarang'] = df_matrix['nama_segmen'].map(segmen_nama_map)
        
        matrix_data = pd.crosstab(df_matrix['Kuartal Lalu'], df_matrix['Kuartal Sekarang'])
        matrix_data = matrix_data.reindex(index=URUTAN_SEGMEN, columns=URUTAN_SEGMEN, fill_value=0)
        
        fig_heat = px.imshow(
            matrix_data,
            labels=dict(x="Kuartal Sekarang", y="Kuartal Lalu", color="Klien"),
            x=label_pendek,
            y=label_pendek,
            color_continuous_scale="Blues",
            text_auto=True
        )
        fig_heat.update_layout(
            margin=dict(t=15, b=15, l=15, r=15),
            height=280,
            xaxis_title="",
            yaxis_title="",
            font=dict(size=12)
        )
        fig_heat.update_xaxes(tickangle=0)
        st.plotly_chart(fig_heat, use_container_width=True)

    st.markdown('</div>', unsafe_allow_html=True)

    # --- ZONA 3 ---
    st.markdown('<div class="zone-card">', unsafe_allow_html=True)
    st.markdown('<div class="zone-title">Zona 3: Tindak Lanjut (Rincian Pelanggan Teramati & Status)</div>', unsafe_allow_html=True)

    df_zona3_sorted = urutkan_tabel_segmen(df_teramati)
    st.caption(f"Menampilkan {len(df_zona3_sorted)} pelanggan teramati sesuai potret/filter aktif.")

    df_display = siapkan_tabel_tampilan(df_zona3_sorted)
    st.dataframe(
        df_display,
        use_container_width=True,
        hide_index=True,
        height=300,
        column_config={"No": st.column_config.NumberColumn("No", width="small")}
    )

    st.markdown('</div>', unsafe_allow_html=True)


# ==========================================
# BLOK 4: KONTROL ROUTING AJUAN UTAMA
# ==========================================
if not st.session_state.logged_in:
    show_login_page()
else:
    if st.session_state.page == "dashboard":
        show_dashboard_page()
    elif st.session_state.page == "rincian":
        show_rincian_pelanggan()
    elif st.session_state.page == "method":
        show_method_page()