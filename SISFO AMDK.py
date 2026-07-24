import streamlit as st
from streamlit_folium import st_folium
import gurobipy as gp
from gurobipy import GRB
import pandas as pd
import numpy as np
import math
import folium
from folium.plugins import BeautifyIcon
import io
from datetime import datetime
from time import perf_counter

# ==============================================================================
# 1. ESTETIKA UI & SISTEM LOGIN (ADAPTASI DARI GITHUB REFERENCE)
# ==============================================================================
st.markdown(
    """
    <style>
    @import url('https://api.fontshare.com/v2/css?f[]=switzer@300,400,500,600,700&display=swap');
    
    html, body, [class*="css"], .stText, .stMarkdown, p, h1, h2, h3, h4, h5, h6, button, input, label {
        font-family: 'Switzer', sans-serif !important;
    }
    </style>
    """,
    unsafe_allow_html=True
)

if "authenticated" not in st.session_state:
    st.session_state["authenticated"] = False

if not st.session_state["authenticated"]:
    st.set_page_config(page_title="Login Sisfo Rute AMDK", page_icon="🔐", layout="centered")
    st.title("🔐 Sistem Informasi Optimasi Rute AMDK")
    st.write("Silakan masukkan akun operasional logistik:")
    
    username = st.text_input("Username", value="adminlogistik")
    password = st.text_input("Password", type="password")
    
    if st.button("Login Masuk", type="primary"):
        if username == "adminlogistik" and password == "amdk2026":
            st.session_state["authenticated"] = True
            st.rerun()
        else:
            st.error("Username atau Password salah! Hubungi Admin Sistem.")
    st.stop()

# ==============================================================================
# 2. KONFIGURASI DASHBOARD UTAMA
# ==============================================================================
st.set_page_config(page_title="Dashboard 2E-VRP AMDK", page_icon="🚚", layout="wide")
st.title("Dashboard Optimasi Rute Distribusi AMDK (MILP-Gurobi)")
st.subheader("Sistem Penentuan Lokasi Gudang & Perutean 2 Eselon")

with st.sidebar:
    st.markdown("### 👤 Karyawan Aktif")
    st.info("divisi_logistik@pabrik-amdk.com")
    st.success("🔑 Lisensi Gurobi WLS Aktif")
    
    st.markdown("### 🔑 Kredensial Gurobi WLS")
    wls_access_id = st.text_input("WLS ACCESS ID", value="edd2506c-cc95-4a80-8dc9-a56ae40044e8", type="password")
    wls_secret = st.text_input("WLS SECRET", value="01282c26-f209-481a-9d04-bd5b934fb8d7", type="password")
    license_id = st.number_input("LICENSE ID", value=2806298)
    
    st.divider()
    if st.button("Log Out / Keluar", use_container_width=True):
        st.session_state["authenticated"] = False
        st.rerun()

# ==============================================================================
# 3. PARAMETER INPUT OPERASIONAL
# ==============================================================================
st.markdown("### Parameter Input Operasional 2-Echelon")
col1, col2, col3 = st.columns(3)

with col1:
    with st.container(border=True):
        st.markdown("#### ⏱️ Batasan Waktu Kerja")
        jam_buka = st.number_input("Jam Mulai Operasional (WIB)", min_value=0.0, max_value=24.0, value=7.0, step=0.5)
        jam_tutup = st.number_input("Jam Batas Pulang Gudang (WIB)", min_value=0.0, max_value=24.0, value=16.0, step=0.5)
        service_min = st.number_input("Waktu Bongkar per Toko (Menit)", min_value=5, value=20)

with col2:
    with st.container(border=True):
        st.markdown("#### 🔄 Parameter Eselon 1 (Engkel)")
        siklus_hari = st.number_input("Siklus Pengiriman Hulu (Hari)", min_value=1, max_value=14, value=4)
        maks_ritase = st.number_input("Maksimal Ritase Engkel", min_value=1, max_value=20, value=8)

with col3:
    with st.container(border=True):
        st.markdown("#### 🛠️ Pengaturan Solver Gurobi")
        time_limit = st.number_input("Batas Waktu Komputasi (detik)", min_value=10, max_value=86400, value=120)
        mip_focus = st.selectbox("MIP Focus", options=[1, 2, 3], index=0, help="1: Feasible secepatnya, 2: Optimalitas, 3: Bound")

st.divider()

# ==============================================================================
# 4. MANAJEMEN DATA INPUT (EXCEL & EDITOR INTERAKTIF)
# ==============================================================================
st.markdown("### 📂 Input Matriks & Demand Pelanggan")
tab_upload, tab_editor = st.tabs(["📊 Upload File Matriks (Excel)", "✍️ Edit Demand Pelanggan Dinamis"])

with tab_upload:
    st.info("Unggah file `MATRIX TUGAS AKHIR.xlsx` yang memuat sheet `DISTANCE MATRIX` dan `TIME MATRIX`.")
    uploaded_file = st.file_uploader("Upload File Matriks Tugas Akhir (.xlsx)", type=["xlsx"])

with tab_editor:
    st.caption("💡 Anda dapat memodifikasi jumlah demand harian (dalam satuan Box AMDK) untuk simulasi skenario sebelum optimasi dijalankan.")
    default_customers = {
        "Pelanggan": [
            "Customer - Tremas", "Customer - Temon", "Customer - Borang", "Customer - Pagutan",
            "Customer - Arjosari", "Customer - Kasihan", "Customer - Gemaharjo", "Customer - Tegalombo",
            "Customer - Gedangan", "Customer - Pucangombo", "Customer - Glinggangan", "Customer - Ngadirejan",
            "Customer - Candi", "Customer - Dadapan", "Customer - Poko", "Customer - Losari",
            "Customer - Kalikuning", "Customer - Jatigunung", "Customer - Tulakan", "Customer - Bungur",
            "Customer - Purwantoro", "Customer - Tegalrejo", "Customer - Jebres", "Customer - Mojosongo"
        ],
        "Demand (Box)": [204, 5, 1, 2, 11, 10, 5, 6, 4, 7, 11, 17, 6, 8, 2, 32, 29, 19, 92, 32, 62, 61, 59, 52]
    }
    df_demand_editor = st.data_editor(pd.DataFrame(default_customers), hide_index=True, use_container_width=True)
    dict_demand = dict(zip(df_demand_editor["Pelanggan"], df_demand_editor["Demand (Box)"]))
    total_demand = sum(dict_demand.values())
    st.write(f"Total Demand Harian: **{total_demand} box AMDK**")

st.divider()

# ==============================================================================
# 5. ENGINE OPTIMASI MILP GUROBI 2-ECHELON
# ==============================================================================
def jalankan_optimasi_2e(dist_df, time_df, dict_demand, params_gurobi, p_time_limit, p_siklus, p_ritase, p_buka, p_tutup, p_service):
    env = gp.Env(params=params_gurobi)
    model = gp.Model("Skenario1B_Gudang_EngkelSendiri", env=env)
    
    factory = (-8.220060245349126, 111.30775804103283)
    candidate_depots = {
        1: {"name": "Gudang1 - Pacitan", "coord": (-8.20142320293416, 111.09304348083774), "fixed_cost": 801_282, "capacity": 2880},
        2: {"name": "Gudang2 - Serengan Surakarta", "coord": (-7.584147969170198, 110.82005298335642), "fixed_cost": 592_949, "capacity": 4320},
        3: {"name": "Gudang3 - Banjarsari Surakarta", "coord": (-7.562646675658569, 110.8247209165022), "fixed_cost": 721_154, "capacity": 5760},
        4: {"name": "Gudang4 - Danukusuman Surakarta", "coord": (-7.558125924150458, 110.77168349405898), "fixed_cost": 592_949, "capacity": 4320},
    }
    customer_coords = {
        "Customer - Tremas": (-8.117342575120368, 111.14504584826867), "Customer - Temon": (-8.075262604650861, 111.17554238729123),
        "Customer - Borang": (-8.121758750418731, 111.17551028483511), "Customer - Pagutan": (-8.133262921650742, 111.15247607538075),
        "Customer - Arjosari": (-8.124924691119237, 111.149473700914), "Customer - Kasihan": (-8.11100929211624, 111.29039520425596),
        "Customer - Gemaharjo": (-8.039571610942525, 111.3550548455623), "Customer - Tegalombo": (-8.064398517234938, 111.2976038865164),
        "Customer - Gedangan": (-8.088595281823808, 111.2347281376696), "Customer - Pucangombo": (-8.069923911643565, 111.31905048129423),
        "Customer - Glinggangan": (-8.154106217163328, 111.07107459817114), "Customer - Ngadirejan": (-8.165395381287158, 111.04445697230658),
        "Customer - Candi": (-8.219230071788395, 111.0274111936606), "Customer - Dadapan": (-8.2167535734109569, 111.05797501791801),
        "Customer - Poko": (-8.220726960486058, 111.0429883386672), "Customer - Losari": (-8.166323619535198, 111.27756178182872),
        "Customer - Kalikuning": (-8.14739979007801, 111.22727208519433), "Customer - Jatigunung": (-8.174535645755656, 111.2440429333846),
        "Customer - Tulakan": (-8.172333683995626, 111.27485115193491), "Customer - Bungur": (-8.171716317088102, 111.277498533460945),
        "Customer - Purwantoro": (-7.8428612054938425, 111.26216664618326), "Customer - Tegalrejo": (-7.850023433288208, 111.26886421133886),
        "Customer - Jebres": (-7.558628722096299, 110.84069301489023), "Customer - Mojosongo": (-7.543427310459454, 110.84185417747771),
    }

    vehicles_hilir = {
        1: {"name": "L300-Unit1", "cost_per_km": 850, "capacity": 250, "fixed_cost": 179_487},
        2: {"name": "L300-Unit2", "cost_per_km": 850, "capacity": 250, "fixed_cost": 179_487},
        3: {"name": "L300-Unit3", "cost_per_km": 850, "capacity": 250, "fixed_cost": 179_487},
        4: {"name": "L300-Unit4", "cost_per_km": 850, "capacity": 250, "fixed_cost": 179_487},
        5: {"name": "Suzuki Carry", "cost_per_km": 2000, "capacity": 250, "fixed_cost": 175_128},
    }
    vehicles_hulu = {6: {"name": "Mitsubishi Canter FE 73 N", "cost_per_km": 1_133, "capacity": 500, "fixed_cost": 200_769}}
    vehicles = {**vehicles_hilir, **vehicles_hulu}

    M = list(candidate_depots.keys())
    C = list(dict_demand.keys())
    K_hilir = list(vehicles_hilir.keys())
    K_sup = list(vehicles_hulu.keys())
    
    a = {i: p_buka for i in C}
    b = {i: p_tutup for i in C}
    Smk = p_buka
    U = len(K_hilir)
    service_time = {i: p_service/60 for i in C}
    
    t_mj = {(m, j): time_df.loc[candidate_depots[m]["name"], j] for m in M for j in C}
    t_ij = {(i, j): time_df.loc[i, j] for i in C for j in C if i != j}
    t_jm = {(j, m): time_df.loc[j, candidate_depots[m]["name"]] for j in C for m in M}
    
    fm = {m: candidate_depots[m]["fixed_cost"] for m in M}
    Ok = {k: vehicles[k]["fixed_cost"] for k in K_hilir}
    Qk = {k: vehicles[k]["capacity"] for k in K_hilir}
    Qm = {m: candidate_depots[m]["capacity"] for m in M}
    
    tcpm = {(m, k): vehicles[k]["cost_per_km"] * dist_df.loc["Pabrik", candidate_depots[m]["name"]] * 2 for m in M for k in K_sup}
    c_mj = {(m, j, k): vehicles[k]["cost_per_km"] * dist_df.loc[candidate_depots[m]["name"], j] for m in M for j in C for k in K_hilir}
    c_ih = {(i, h, k): vehicles[k]["cost_per_km"] * dist_df.loc[i, h] for i in C for h in C if i != h for k in K_hilir}
    c_jm = {(j, m, k): vehicles[k]["cost_per_km"] * dist_df.loc[j, candidate_depots[m]["name"]] for j in C for m in M for k in K_hilir}
    
    # Variabel Keputusan
    y = model.addVars(M, vtype=GRB.BINARY, name="y")
    W = model.addVars(M, K_sup, vtype=GRB.INTEGER, lb=0, name="W")
    z = model.addVar(vtype=GRB.BINARY, name="z_engkel_aktif")
    X_mj = model.addVars(M, C, K_hilir, vtype=GRB.BINARY, name="x_mjk")
    X_cust = model.addVars(C, C, K_hilir, vtype=GRB.BINARY, name="x_cust")
    X_jm = model.addVars(C, M, K_hilir, vtype=GRB.BINARY, name="x_jmk")
    S = model.addVars(C, K_hilir, vtype=GRB.CONTINUOUS, name="S")
    
    # Fungsi Objektif
    model.setObjective(
        gp.quicksum(tcpm[m, k] * W[m, k] for m in M for k in K_sup) +  
        gp.quicksum(vehicles_hulu[k]["fixed_cost"] * z for k in K_sup) +  
        gp.quicksum(fm[m] * y[m] for m in M) +
        gp.quicksum(Ok[k] * X_mj[m,j,k] for m in M for j in C for k in K_hilir) +
        gp.quicksum(c_mj[m,j,k] * X_mj[m,j,k] for m in M for j in C for k in K_hilir) +
        gp.quicksum(c_ih[i,h,k] * X_cust[i,h,k] for i in C for h in C if i!=h for k in K_hilir) +
        gp.quicksum(c_jm[j,m,k] * X_jm[j,m,k] for j in C for m in M for k in K_hilir),
        GRB.MINIMIZE
    )
    
    # Constraints (IV-2 hingga IV-21)
    for m in M: model.addConstr(gp.quicksum(W[m, k] for k in K_sup) >= y[m])
    model.addConstr(gp.quicksum(y[m] for m in M) <= len(M))
    for i in C: model.addConstr(gp.quicksum(X_mj[m, i, k] for m in M for k in K_hilir) + gp.quicksum(X_cust[h, i, k] for h in C if h != i for k in K_hilir) == 1)
    for k in K_hilir:
        for m in M: model.addConstr(gp.quicksum(X_mj[m, j, k] for j in C) == gp.quicksum(X_jm[i, m, k] for i in C))
    for h in C:
        for k in K_hilir:
            masuk = gp.quicksum(X_mj[m, h, k] for m in M) + gp.quicksum(X_cust[i, h, k] for i in C if i != h)
            keluar = gp.quicksum(X_cust[h, j, k] for j in C if j != h) + gp.quicksum(X_jm[h, m, k] for m in M)
            model.addConstr(masuk == keluar)
    for k in K_hilir:
        model.addConstr(gp.quicksum(dict_demand[i] * (gp.quicksum(X_mj[m, i, k] for m in M) + gp.quicksum(X_cust[h, i, k] for h in C if h != i)) for i in C) <= Qk[k])
    for m in M: model.addConstr(gp.quicksum(Qk[k] * X_mj[m, j, k] for j in C for k in K_hilir) <= Qm[m] * y[m])
    model.addConstr(gp.quicksum(Qm[m] * y[m] for m in M) >= sum(dict_demand.values()))
    model.addConstr(gp.quicksum(X_mj[m, j, k] for m in M for j in C for k in K_hilir) <= U)
    for m in M:
        kap_m = gp.quicksum(Qk[k] * X_mj[m, j, k] for j in C for k in K_hilir)
        model.addConstr(gp.quicksum(vehicles_hulu[k]["capacity"] * W[m, k] for k in K_sup) >= p_siklus * kap_m)
    model.addConstr(gp.quicksum(W[m, k] for m in M for k in K_sup) <= p_ritase * z)
    for m in M: model.addConstr(gp.quicksum(W[m, k] for k in K_sup) <= p_ritase * y[m])
    for k in K_hilir: model.addConstr(gp.quicksum(X_mj[m, j, k] for m in M for j in C) <= 1)
    for m in M:
        for j in C:
            for k in K_hilir: model.addConstr(Smk + t_mj[m, j] - (b[j] - Smk) * (1 - X_mj[m, j, k]) <= S[j, k])
    for i in C:
        for j in C:
            if i != j:
                for k in K_hilir: model.addConstr(S[i, k] + service_time[i] + t_ij[i, j] - (b[i] + service_time[i] + t_ij[i, j] - a[j]) * (1 - X_cust[i, j, k]) <= S[j, k])
    for i in C:
        for k in K_hilir: model.addConstr(S[i, k] >= a[i]); model.addConstr(S[i, k] <= b[i])
    for j in C:
        for m in M:
            for k in K_hilir: model.addConstr(S[j, k] + service_time[j] + t_jm[j, m] - (p_tutup - a[j]) * (1 - X_jm[j, m, k]) <= p_tutup)
    model.addConstr(gp.quicksum(y[m] for m in M) >= 1)
    min_veh = math.ceil(sum(dict_demand.values()) / max(Qk.values()))
    model.addConstr(gp.quicksum(X_mj[m, j, k] for m in M for j in C for k in K_hilir) >= min_veh)
    
    model.setParam("TimeLimit", p_time_limit)
    model.setParam("Threads", 4)
    model.setParam("MIPFocus", mip_focus)
    
    model.optimize()
    return model, y, W, z, X_mj, X_cust, X_jm, S, candidate_depots, factory, customer_coords, vehicles, vehicles_hilir, vehicles_hulu, M, C, K_hilir, K_sup, t_mj, t_ij, t_jm, Smk, service_time

# ==============================================================================
# 6. EKSEKUSI OPTIMASI & MANAJEMEN SESI (STATE MANAGEMENT)
# ==============================================================================

# Inisialisasi memori sesi jika belum ada
if "optimasi_selesai" not in st.session_state:
    st.session_state["optimasi_selesai"] = False
if "hasil_model" not in st.session_state:
    st.session_state["hasil_model"] = {}

# Tombol hanya berfungsi sebagai PEMICU komputasi, bukan pengikat tampilan
if st.button("🚀 PROSES OPTIMASI RUTE AMDK", type="primary", use_container_width=True):
    if uploaded_file is None:
        st.error("❌ Harap unggah file `MATRIX TUGAS AKHIR.xlsx` terlebih dahulu pada Tab Upload!")
        st.stop()
        
    with st.spinner("Membaca file matriks Excel..."):
        dist_df = pd.read_excel(uploaded_file, sheet_name="DISTANCE MATRIX", index_col=0)
        time_df = pd.read_excel(uploaded_file, sheet_name="TIME MATRIX", index_col=0)

    params_gurobi = {
        "WLSACCESSID": wls_access_id,
        "WLSSECRET": wls_secret,
        "LICENSEID": int(license_id),
    }

    with st.spinner(f"Mesin Gurobi sedang melakukan optimasi 2-Echelon (Maksimal {time_limit} detik)..."):
        start_t = perf_counter()
        try:
            (model, y, W, z, X_mj, X_cust, X_jm, S, candidate_depots, factory, customer_coords,
             vehicles, vehicles_hilir, vehicles_hulu, M, C, K_hilir, K_sup, 
             t_mj, t_ij, t_jm, Smk, service_time) = jalankan_optimasi_2e(
                dist_df, time_df, dict_demand, params_gurobi, time_limit, siklus_hari, maks_ritase, jam_buka, jam_tutup, service_min
            )
            runtime = perf_counter() - start_t
            
            if model.Status in [GRB.OPTIMAL, GRB.TIME_LIMIT] and model.SolCount > 0:
                # SIMPAN SELURUH HASIL KE DALAM SESSION STATE
                st.session_state["optimasi_selesai"] = True
                st.session_state["hasil_model"] = {
                    "obj_val": model.ObjVal,
                    "mip_gap": model.MIPGap,
                    "runtime": runtime,
                    "y": {m: y[m].X for m in M},
                    "W": {(m, k): W[m, k].X for m in M for k in K_sup},
                    "z": z.X,
                    "X_mj": {(m, j, k): X_mj[m, j, k].X for m in M for j in C for k in K_hilir},
                    "X_cust": {(i, h, k): X_cust[i, h, k].X for i in C for h in C if i != h for k in K_hilir},
                    "X_jm": {(j, m, k): X_jm[j, m, k].X for j in C for m in M for k in K_hilir},
                    "candidate_depots": candidate_depots,
                    "factory": factory,
                    "customer_coords": customer_coords,
                    "vehicles": vehicles,
                    "vehicles_hilir": vehicles_hilir,
                    "vehicles_hulu": vehicles_hulu,
                    "M": M, "C": C, "K_hilir": K_hilir, "K_sup": K_sup,
                    "fm": fm, "Ok": Ok, "c_mj": c_mj, "c_ih": c_ih, "c_jm": c_jm, "tcpm": tcpm
                }
                st.success(f"🎉 OPTIMASI SELESAI! Waktu komputasi: {runtime:.2f} detik")
            else:
                st.session_state["optimasi_selesai"] = False
                st.error("❌ Solusi Tidak Ditemukan (Infeasible). Periksa kembali kapasitas armada terhadap total demand.")
        except gp.GurobiError as e:
            st.session_state["optimasi_selesai"] = False
            st.error(f"❌ Kesalahan Gurobi Engine: {e}")

# ==============================================================================
# 7. RENDER OUTPUT BERDASARKAN MEMORI SESI (TIDAK AKAN HILANG SAAT RERUN)
# ==============================================================================
if st.session_state["optimasi_selesai"]:
    # Ekstraksi data dari session state
    res = st.session_state["hasil_model"]
    M = res["M"]
    C = res["C"]
    K_hilir = res["K_hilir"]
    K_sup = res["K_sup"]
    candidate_depots = res["candidate_depots"]
    vehicles = res["vehicles"]
    
    st.divider()
    st.markdown(f"### 📊 Hasil Optimasi Rute (MIP Gap: {res['mip_gap']:.2%})")
    
    # Metrik KPI Utama
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total Biaya Harian (Obj Val)", f"Rp {res['obj_val']:,.0f}")
    depot_terpilih = [m for m in M if res["y"][m] > 0.5]
    col2.metric("Gudang Terpilih", f"{len(depot_terpilih)} Lokasi")
    armada_aktif = [k for k in K_hilir if any(res["X_mj"][m, j, k] > 0.5 for m in M for j in C)]
    col3.metric("Armada Hilir Aktif", f"{len(armada_aktif)} Unit")
    col4.metric("Status Engkel (Hulu)", "Aktif (Milik Sendiri)" if round(res["z"])==1 else "Non-Aktif")

    # Visualisasi Peta
    st.markdown("### 🗺️ Peta Jalur Distribusi Eselon 1 & Eselon 2")
    lat_c = sum(candidate_depots[m]["coord"][0] for m in depot_terpilih)/max(1,len(depot_terpilih))
    lon_c = sum(candidate_depots[m]["coord"][1] for m in depot_terpilih)/max(1,len(depot_terpilih))
    
    peta = folium.Map(location=(lat_c, lon_c), zoom_start=10, tiles='OpenStreetMap')
    folium.Marker(res["factory"], popup="<b>PABRIK AMDK XYZ</b>", icon=folium.Icon(color='black', icon='industry', prefix='fa')).add_to(peta)
    
    for m in M:
        warna = 'red' if m in depot_terpilih else 'gray'
        label = "TERPILIH" if m in depot_terpilih else "KANDIDAT"
        folium.Marker(candidate_depots[m]["coord"], popup=f"<b>[{label}] {candidate_depots[m]['name']}</b>", icon=folium.Icon(color=warna, icon='warehouse', prefix='fa')).add_to(peta)
        if m in depot_terpilih:
            for k in K_sup:
                if res["W"][m, k] > 0.01:
                    folium.PolyLine([res["factory"], candidate_depots[m]["coord"]], color='#8B008B', weight=3, dash_array='10 5', tooltip=f"Eselon 1: {res['W'][m,k]:.0f} ritase").add_to(peta)

    warna_k = {1:'#0000FF', 2:'#008000', 3:'#FF6600', 4:'#CC00CC', 5:'#FF0000'}
    for k in K_hilir:
        gudang_asal = start_cust = None
        for m in M:
            for j in C:
                if res["X_mj"][m, j, k] > 0.5:
                    gudang_asal = m; start_cust = j; break
            if gudang_asal: break
        if not gudang_asal: continue
        
        koord_gudang = candidate_depots[gudang_asal]["coord"]
        konsumen_rute = [start_cust]
        titik_jalan = start_cust
        while True:
            titik_lanjut = next((h for h in C if h != titik_jalan and res["X_cust"][titik_jalan, h, k] > 0.5), None)
            if not titik_lanjut: break
            konsumen_rute.append(titik_lanjut); titik_jalan = titik_lanjut
        
        rute_koord = [koord_gudang]
        for urutan, cust in enumerate(konsumen_rute, 1):
            rute_koord.append(res["customer_coords"][cust])
            ikon = BeautifyIcon(icon_shape='marker', number=urutan, border_color=warna_k[k], text_color=warna_k[k], inner_icon_style='margin-top:0;font-size:13px;font-weight:bold;')
            folium.Marker(res["customer_coords"][cust], popup=f"<b>Stop {urutan}: {cust}</b><br>Armada: {vehicles[k]['name']}", tooltip=f"Stop {urutan}: {cust}", icon=ikon).add_to(peta)
        rute_koord.append(koord_gudang)
        folium.PolyLine(rute_koord, color=warna_k[k], weight=4, opacity=0.8, tooltip=f"Armada {k}: {vehicles[k]['name']}").add_to(peta)

    # PERHATIKAN PENAMBAHAN returned_objects=[] DI SINI:
    st_folium(peta, width=1200, height=550, returned_objects=[])
    
    # Download Peta HTML
    buf_html = io.BytesIO()
    peta.save(buf_html, close_file=False)
    st.download_button(
        label="📥 Download Peta Rute Distribusi (HTML)",
        data=buf_html.getvalue(),
        file_name="Peta_Rute_AMDK_2Echelon.html",
        mime="text/html"
    )

    # Tabel Jadwal & Biaya
    st.markdown("### 📋 Detail Penjadwalan & Biaya Operasional")
    tab_gudang, tab_hilir, tab_biaya = st.tabs(["🏛️ Status Gudang & Suplai Eselon 1", "🚛 Rute & Waktu Tiba Eselon 2", "💰 Rekapitulasi Biaya"])
    
    with tab_gudang:
        df_gudang = pd.DataFrame([{
            "ID": m,
            "Nama Gudang": candidate_depots[m]['name'],
            "Status": "Terpilih" if m in depot_terpilih else "Tidak",
            "Biaya Tetap": f"Rp {candidate_depots[m]['fixed_cost']:,.0f}",
            "Suplai Engkel": f"{round(res['W'][m, 6])} ritase per siklus" if m in depot_terpilih else "-"
        } for m in M])
        st.dataframe(df_gudang, use_container_width=True, hide_index=True)
        
    with tab_hilir:
        data_rute = []
        for k in K_hilir:
            gudang_asal = start_cust = None
            for m in M:
                for j in C:
                    if res["X_mj"][m, j, k] > 0.5:
                        gudang_asal = m; start_cust = j; break
                if gudang_asal: break
            if not gudang_asal: continue
            
            konsumen_rute = [start_cust]
            titik_jalan = start_cust
            while True:
                lanjut = next((h for h in C if h != titik_jalan and res["X_cust"][titik_jalan, h, k] > 0.5), None)
                if not lanjut: break
                konsumen_rute.append(lanjut); titik_jalan = lanjut
                
            rute_str = f"{candidate_depots[gudang_asal]['name']} ➡️ " + " ➡️ ".join([f"{c}" for c in konsumen_rute]) + f" ➡️ {candidate_depots[gudang_asal]['name']}"
            data_rute.append({
                "Armada": vehicles[k]['name'],
                "Jumlah Stop": len(konsumen_rute),
                "Rute Perjalanan": rute_str
            })
        st.dataframe(pd.DataFrame(data_rute), use_container_width=True, hide_index=True)

    with tab_biaya:
        biaya_gudang = sum(res["fm"][m] * res["y"][m] for m in M)
        biaya_tetap_hilir = sum(res["Ok"][k] for k in K_hilir if any(res["X_mj"][m, j, k] > 0.5 for m in M for j in C))
        biaya_bbm_hilir = sum(res["c_mj"][m, j, k] * res["X_mj"][m, j, k] for m in M for j in C for k in K_hilir) + sum(res["c_ih"][i, h, k] * res["X_cust"][i, h, k] for i in C for h in C if i != h for k in K_hilir) + sum(res["c_jm"][j, m, k] * res["X_jm"][j, m, k] for j in C for m in M for k in K_hilir)
        biaya_hulu_siklus = sum(res["vehicles_hulu"][k]["fixed_cost"] * res["z"] + sum(res["tcpm"][m, k] * res["W"][m, k] for m in M) for k in K_sup)
        biaya_hulu_harian = biaya_hulu_siklus / siklus_hari
        
        df_rekap = pd.DataFrame([
            {"Komponen Biaya": "Sewa Gudang Harian", "Total Biaya": f"Rp {biaya_gudang:,.0f}"},
            {"Komponen Biaya": "Biaya Tetap Armada Hilir (Harian)", "Total Biaya": f"Rp {biaya_tetap_hilir:,.0f}"},
            {"Komponen Biaya": "Biaya BBM Armada Hilir (Harian)", "Total Biaya": f"Rp {biaya_bbm_hilir:,.0f}"},
            {"Komponen Biaya": "Amortisasi Suplai Engkel Hulu (Harian)", "Total Biaya": f"Rp {biaya_hulu_harian:,.0f}"},
            {"Komponen Biaya": "TOTAL BIAYA OPERASIONAL HARIAN EFEKTIF", "Total Biaya": f"Rp {res['obj_val']:,.0f}"}
        ])
        st.dataframe(df_rekap, use_container_width=True, hide_index=True)
                # ==============================================================
                # 8. TABEL JADWAL & KRONOLOGI OPERASIONAL
                # ==============================================================
                st.markdown("### 📋 Detail Penjadwalan & Biaya Operasional")
                tab_gudang, tab_hilir, tab_biaya = st.tabs(["🏛️ Status Gudang & Suplai Eselon 1", "🚛 Rute & Waktu Tiba Eselon 2", "💰 Rekapitulasi Biaya"])
                
                with tab_gudang:
                    df_gudang = pd.DataFrame([{
                        "ID": m,
                        "Nama Gudang": candidate_depots[m]['name'],
                        "Status": "Terpilih" if m in depot_terpilih else "Tidak",
                        "Biaya Tetap": f"Rp {candidate_depots[m]['fixed_cost']:,.0f}",
                        "Suplai Engkel (Ritase)": f"{round(W[m, 6].X)} ritase per {siklus_hari} hari" if m in depot_terpilih else "-"
                    } for m in M])
                    st.dataframe(df_gudang, use_container_width=True, hide_index=True)
                    
                with tab_hilir:
                    data_rute = []
                    for k in K_hilir:
                        gudang_asal = start_cust = None
                        for m in M:
                            for j in C:
                                if X_mj[m, j, k].X > 0.5:
                                    gudang_asal = m; start_cust = j; break
                            if gudang_asal: break
                        if not gudang_asal: continue
                        
                        konsumen_rute = [start_cust]
                        titik_jalan = start_cust
                        while True:
                            lanjut = next((h for h in C if h != titik_jalan and X_cust[titik_jalan, h, k].X > 0.5), None)
                            if not lanjut: break
                            konsumen_rute.append(lanjut); titik_jalan = lanjut
                            
                        rute_str = f"{candidate_depots[gudang_asal]['name']} ➡️ " + " ➡️ ".join([f"{c} ({dict_demand[c]} box)" for c in konsumen_rute]) + f" ➡️ {candidate_depots[gudang_asal]['name']}"
                        total_muatan = sum(dict_demand[c] for c in konsumen_rute)
                        data_rute.append({
                            "Armada": vehicles[k]['name'],
                            "Total Muatan": f"{total_muatan} / {vehicles[k]['capacity']} box",
                            "Rute Perjalanan": rute_str
                        })
                    st.dataframe(pd.DataFrame(data_rute), use_container_width=True, hide_index=True)

                with tab_biaya:
                    biaya_gudang = sum(fm[m] * y[m].X for m in M)
                    biaya_tetap_hilir = sum(Ok[k] for k in K_hilir if any(X_mj[m, j, k].X > 0.5 for m in M for j in C))
                    biaya_bbm_hilir = sum(c_mj[m, j, k] * X_mj[m, j, k].X for m in M for j in C for k in K_hilir) + sum(c_ih[i, h, k] * X_cust[i, h, k].X for i in C for h in C if i != h for k in K_hilir) + sum(c_jm[j, m, k] * X_jm[j, m, k].X for j in C for m in M for k in K_hilir)
                    
                    biaya_hulu_siklus = sum(vehicles_hulu[k]["fixed_cost"] * z.X + sum(tcpm[m, k] * W[m, k].X for m in M) for k in K_sup)
                    biaya_hulu_harian = biaya_hulu_siklus / siklus_hari
                    
                    df_rekap = pd.DataFrame([
                        {"Komponen Biaya": "Sewa Gudang Harian", "Total Biaya": f"Rp {biaya_gudang:,.0f}"},
                        {"Komponen Biaya": "Biaya Tetap Armada Hilir (Harian)", "Total Biaya": f"Rp {biaya_tetap_hilir:,.0f}"},
                        {"Komponen Biaya": "Biaya BBM Armada Hilir (Harian)", "Total Biaya": f"Rp {biaya_bbm_hilir:,.0f}"},
                        {"Komponen Biaya": f"Amortisasi Suplai Engkel Hulu (Siklus {siklus_hari} Hari)", "Total Biaya": f"Rp {biaya_hulu_harian:,.0f}"},
                        {"Komponen Biaya": "TOTAL BIAYA OPERASIONAL HARIAN EFEKTIF", "Total Biaya": f"Rp {model.ObjVal:,.0f}"}
                    ])
                    st.dataframe(df_rekap, use_container_width=True, hide_index=True)

            else:
                st.error("❌ Solusi Tidak Ditemukan (Infeasible). Periksa kembali kapasitas armada terhadap total demand atau perbesar batas waktu komputasi.")
        except gp.GurobiError as e:
            st.error(f"❌ Kesalahan Gurobi Engine: {e}")
