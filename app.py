import base64
from datetime import datetime, time
from pathlib import Path
import pandas as pd
import streamlit as st

GAP_THRESHOLD_MINUTES = 40

st.set_page_config(
    page_title="Kelių darbų knygutė ir asfalto suvestinė",
    page_icon="🛣️",
    layout="centered",
    initial_sidebar_state="collapsed",
)


def get_base64_image() -> str | None:
    for name in ("OIG4 (1).jpeg", "bg_road.jpg", "assets/bg_road.jpg", "assets/OIG4 (1).jpeg"):
        p = Path(name)
        if p.exists():
            return base64.b64encode(p.read_bytes()).decode("utf-8")
    return None


bg_b64 = get_base64_image()

if bg_b64:
    bg_layer_css = f"""
    html, body, [data-testid="stAppViewContainer"], [data-testid="stHeader"], .stApp {{
        background-color: transparent !important;
    }}

    [data-testid="stAppViewContainer"]::before {{
        content: "";
        position: fixed;
        inset: 0;
        z-index: -1;
        background-image:
            linear-gradient(180deg, rgba(12, 15, 20, 0.52) 0%, rgba(12, 15, 20, 0.68) 100%),
            url("data:image/jpeg;base64,{bg_b64}");
        background-size: cover;
        background-position: center center;
        background-repeat: no-repeat;
    }}
    """
else:
    bg_layer_css = """
    [data-testid="stAppViewContainer"] {
        background: linear-gradient(180deg, #12151b 0%, #191d24 100%) !important;
    }
    """

st.markdown(
    f"""
    <style>
    {bg_layer_css}

    .block-container {{
        max-width: 540px;
        padding-top: 1.2rem;
        padding-bottom: 4rem;
    }}

    div[data-testid="stVerticalBlockBorderWrapper"] {{
        background-color: rgba(18, 22, 29, 0.72) !important;
        border: 1px solid rgba(255, 255, 255, 0.16) !important;
        border-radius: 14px;
        padding: 0.35rem 0.5rem;
        margin-bottom: 0.75rem;
    }}

    .stButton > button {{
        min-height: 3.2rem;
        border-radius: 12px;
        font-weight: 600;
        font-size: 1rem;
    }}

    button[data-baseweb="tab"] {{
        min-height: 2.9rem;
        font-weight: 600;
    }}

    h1, h2, h3, p, label, span, div {{
        color: #f3f5f8;
    }}
    </style>
    """,
    unsafe_allow_html=True,
)


def init_state() -> None:
    if "deliveries" not in st.session_state:
        st.session_state.deliveries = [
            {
                "laikas": "08:00",
                "masina": "IV-01",
                "misinys": "AC 11 surf",
                "tonos": 24.5,
                "pastaba": "Pradžia, slėgis normalus",
            },
            {
                "laikas": "08:25",
                "masina": "IV-02",
                "misinys": "AC 11 surf",
                "tonos": 25.0,
                "pastaba": "Antras reisas",
            },
            {
                "laikas": "09:15",
                "masina": "IV-03",
                "misinys": "AC 16 bin",
                "tonos": 23.8,
                "pastaba": "Tarpas 50 min – tikrinti tiekimą",
            },
        ]

    if "log_entries" not in st.session_state:
        st.session_state.log_entries = [
            {
                "laikas": "07:45",
                "tipas": "Pasiruošimas",
                "aprasas": "Patikrintas volas, klotuvas ir emulsijos purškimas borto zonoje.",
            },
            {
                "laikas": "09:15",
                "tipas": "Tiekimo tarpas",
                "aprasas": "Fiksuotas >40 min tarpas tarp reisų, koreguotas klotuvo greitis.",
            },
        ]


def parse_hhmm(hhmm: str) -> int:
    parts = hhmm.strip().split(":")
    return int(parts[0]) * 60 + int(parts[1])


def analyze_deliveries(rows: list[dict]) -> tuple[pd.DataFrame, list[dict]]:
    if not rows:
        return pd.DataFrame(), []

    df = pd.DataFrame(rows).copy()
    df["tonos"] = pd.to_numeric(df["tonos"], errors="coerce").fillna(0.0)
    df["_min"] = df["laikas"].apply(parse_hhmm)
    df = df.sort_values("_min").reset_index(drop=True)

    tarpai_min = [None]
    busenos = ["Pirmas reisas"]
    rizikos_irasai = []

    for i in range(1, len(df)):
        diff = int(df.loc[i, "_min"] - df.loc[i - 1, "_min"])
        tarpai_min.append(diff)
        if diff > GAP_THRESHOLD_MINUTES:
            busenos.append(f"⚠️ Tarpas {diff} min (> {GAP_THRESHOLD_MINUTES} min)")
            rizikos_irasai.append(
                {
                    "nuo": df.loc[i - 1, "laikas"],
                    "iki": df.loc[i, "laikas"],
                    "tarpas_min": diff,
                    "masina": df.loc[i, "masina"],
                }
            )
        else:
            busenos.append(f"✅ OK ({diff} min)")

    df["tarpas_min"] = tarpai_min
    df["busena"] = busenos
    return df.drop(columns=["_min"]), rizikos_irasai


init_state()

st.title("🛣️ Kelių darbų knygutė")
st.caption("Asfalto tiekimas, reisų intervalai (>40 min riba) ir pamainos įrašai")

df_reisai, tarpai_virš_ribos = analyze_deliveries(st.session_state.deliveries)
viso_tonu = float(df_reisai["tonos"].sum()) if not df_reisai.empty else 0.0
viso_reisu = len(df_reisai)
max_tarpas = (
    int(df_reisai["tarpas_min"].dropna().max())
    if not df_reisai.empty and not df_reisai["tarpas_min"].dropna().empty
    else 0
)

with st.container(border=True):
    c1, c2, c3 = st.columns(3)
    c1.metric("Viso tonų", f"{viso_tonu:.1f} t")
    c2.metric("Reisai", f"{viso_reisu}")
    c3.metric("Max tarpas", f"{max_tarpas} min")

    if tarpai_virš_ribos:
        for item in tarpai_virš_ribos:
            st.warning(
                f"Tiekimo tarpas **{item['tarpas_min']} min** ({item['nuo']} → {item['iki']}, "
                f"mašina: {item['masina']}) viršija **{GAP_THRESHOLD_MINUTES} min** ribą."
            )
    else:
        st.success(f"Visi tarpai tarp reisų neviršija {GAP_THRESHOLD_MINUTES} min ribos.")

tab_suvestine, tab_reisas, tab_knygute = st.tabs(
    ["📊 Suvestinė", "🚛 Naujas reisas", "📒 Knygutė"]
)

with tab_suvestine:
    if df_reisai.empty:
        st.info("Kol kas reisų nėra. Pridėkite pirmą reisą „Naujas reisas“ kortelėje.")
    else:
        for idx, row in df_reisai.iterrows():
            with st.container(border=True):
                st.markdown(
                    f"**#{idx + 1} · {row['laikas']} · {row['masina']}** — **{row['tonos']:.1f} t**"
                )
                st.caption(f"Mišinys: {row['misinys']} · {row['busena']}")
                if row.get("pastaba"):
                    st.write(row["pastaba"])

        with st.container(border=True):
            st.subheader("Suvestinė lentelė")
            st.dataframe(df_reisai, use_container_width=True, hide_index=True)

with tab_reisas:
    with st.container(border=True):
        st.subheader("Įvesti asfalto reisą")
        laikas_val = st.time_input("Atvykimo laikas", value=datetime.now().time().replace(second=0, microsecond=0))
        masina_val = st.text_input("Transporto priemonė / Nr.", placeholder="Pvz., IV-04 arba ABC-123")
        misinys_val = st.selectbox(
            "Mišinys",
            ["AC 11 surf", "AC 16 bin", "AC 22 base", "SMA 11", "Kitas"],
        )
        tonos_val = st.number_input("Tonažas (t)", min_value=0.0, max_value=100.0, value=24.0, step=0.5)
        pastaba_val = st.text_input("Pastaba", placeholder="Pvz., sklandus tiekimas, temperatūra OK")

        if st.button("➕ Išsaugoti reisą", type="primary", use_container_width=True):
            hhmm = laikas_val.strftime("%H:%M")
            st.session_state.deliveries.append(
                {
                    "laikas": hhmm,
                    "masina": masina_val.strip() or "Nenurodyta",
                    "misinys": misinys_val,
                    "tonos": float(tonos_val),
                    "pastaba": pastaba_val.strip(),
                }
            )
            st.success(f"Reisas ({hhmm}, {tonos_val:.1f} t) pridėtas.")
            st.rerun()

with tab_knygute:
    with st.container(border=True):
        st.subheader("Naujas įrašas knygutėje")
        ir_laikas = st.time_input("Įrašo laikas", value=time(10, 0), key="log_time")
        ir_tipas = st.selectbox(
            "Įrašo tipas",
            ["Darbų eiga", "Tiekimo tarpas", "Technika / įranga", "Pastaba"],
        )
        ir_aprasas = st.text_area("Aprašymas", height=90, placeholder="Trumpas įrašas apie situaciją objekte...")

        if st.button("📝 Įrašyti į knygutę", type="primary", use_container_width=True):
            if ir_aprasas.strip():
                st.session_state.log_entries.insert(
                    0,
                    {
                        "laikas": ir_laikas.strftime("%H:%M"),
                        "tipas": ir_tipas,
                        "aprasas": ir_aprasas.strip(),
                    },
                )
                st.success("Įrašas išsaugotas.")
                st.rerun()
            else:
                st.warning("Įveskite įrašo aprašymą.")

    for entry in st.session_state.log_entries:
        with st.container(border=True):
            st.markdown(f"**{entry['laikas']} · {entry['tipas']}**")
            st.write(entry["aprasas"])
