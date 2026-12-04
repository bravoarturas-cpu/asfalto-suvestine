import io
import json
import re
import time
from datetime import date, datetime
import altair as alt
import pandas as pd
import streamlit as st
from PIL import Image, ImageEnhance, ImageOps
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from google import genai
from google.genai import types

st.set_page_config(
    page_title="Kelių darbų knygutė ir asfalto suvestinė",
    page_icon="🛣️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# --- Standartinės lentelių struktūros ---
STULPELIAI = [
    "Failas",
    "Svėrimo Nr.",
    "Data",
    "Laikas",
    "Auto Nr.",
    "Vežėjas",
    "Objektas",
    "Mišinys",
    "Tara (t)",
    "Bruto (t)",
    "Neto (t)",
    "Prastova (min)",
    "Prastova / Pastabos",
    "DI tikimybė (%)",
    "Patikra",
]

DARBU_STULPELIAI = [
    "Data",
    "Objektas",
    "Darbas",
    "Kiekis",
    "Mato vnt.",
    "Darbuotojų sk.",
    "Prastova",
    "Prastovos priežastis / Pastabos",
]

MEDZIAGU_STULPELIAI = [
    "Data",
    "Objektas",
    "Medžiaga",
    "Kiekis",
    "Mato vnt.",
    "Šaltinis",
    "Pastabos",
]

# --- Nuasmenintas numatytasis objektų sąrašas (kiekvienas naudotojas gali pasikeisti šoninėje juostoje) ---
NUMATYTIEJI_OBJEKTAI = [
    "Objektas Nr. 1 (Miesto gatvė)",
    "Objektas Nr. 2 (Kvartalo remontas)",
    "Rajoninis kelias Nr. 1",
    "Žvyrkelio ruožas Nr. 1",
    "Pralaidų ir nuovažų remontas",
]

# --- Universalus kelių priežiūros ir remonto darbų klasifikatorius (pavadinimas -> mato vnt.) ---
DARBU_KLASIFIKATORIUS = {
    "Asfalto dangų frezavimas": "m²",
    "Asfalto dangų ruošimas (valymas, gruntavimas)": "m²",
    "Išlyginamieji asfalto sluoksniai": "m²",
    "Kiti asfalto sluoksniai": "m²",
    "Prieborčių asfaltavimas": "m²",
    "Kelio bortų įrengimas": "m",
    "Vejos bortų įrengimas": "m",
    "Ardymo darbai – bortai": "vnt.",
    "Ardymo darbai – plytelės, trinkelės": "m²",
    "Ardymo darbai – asfalto dangos": "m²",
    "Trinkelių, plytelių dangų įrengimas": "m²",
    "Šulinių remontas ar naujų įrengimas": "vnt.",
    "Pralaidų d600–d1500 įrengimas": "m",
    "Pralaidų nuovažose įrengimas": "vnt.",
    "Lietaus ar kitų vamzdynų įrengimas": "m",
    "Nuovažų įrengimas": "vnt.",
    "Žvyro dangų įrengimas": "m²",
    "Griovių kasimas": "m",
    "Gruntų planiravimas, vejų įrengimas": "m²",
    "Kitas darbas (įvesti ranka)": "vnt.",
}

# --- Universalus nurašomų medžiagų katalogas (pavadinimas -> mato vnt.) ---
MEDZIAGU_KATALOGAS = {
    "Betonas C16/20 (bortams / pamatams)": "m³",
    "Skalda 0/45": "t",
    "Skalda 0/32": "t",
    "Žvyras / smėlis pasluoksniui": "m³",
    "Kelio bortai (15×30×100)": "vnt.",
    "Vejos bortai (8×20×100)": "vnt.",
    "Pralaidų vamzdis (Ø400–Ø600)": "m",
    "Pralaidų vamzdis (Ø600–Ø1500)": "m",
    "Geotekstilė": "m²",
    "Bitumo emulsija": "kg",
    "Šulinio žiedas / reguliavimo žiedas": "vnt.",
    "Trinkelės / plytelės": "m²",
    "Frezuotas asfaltas (pajamavimui / išvežimui)": "t",
    "Kita medžiaga (įvesti ranka)": "vnt.",
}

# --- Frezuoto asfalto ir kelių inžinerijos grafinis dizainas (CSS + inline SVG) ---
st.markdown(
    """
    <style>
    [data-testid="stAppViewContainer"] {
        background-color: #E5E7EB;
        background-image:
            repeating-linear-gradient(
                -12deg,
                rgba(15, 23, 42, 0.03) 0px,
                rgba(15, 23, 42, 0.03) 2px,
                transparent 2px,
                transparent 8px
            ),
            radial-gradient(ellipse 260px 140px at 88% 22%, rgba(30, 41, 59, 0.05) 0%, rgba(30, 41, 59, 0.02) 60%, transparent 72%),
            radial-gradient(ellipse 320px 170px at 14% 78%, rgba(30, 41, 59, 0.045) 0%, transparent 70%);
    }

    [data-testid="stSidebar"] {
        background-color: #1B1F26;
        background-image:
            repeating-linear-gradient(
                0deg,
                rgba(255, 255, 255, 0.03) 0px,
                rgba(255, 255, 255, 0.03) 1px,
                rgba(0, 0, 0, 0.25) 1px,
                rgba(0, 0, 0, 0.25) 5px
            ),
            radial-gradient(circle at 20% 30%, rgba(255,255,255,0.04) 1px, transparent 1px),
            radial-gradient(circle at 75% 65%, rgba(255,255,255,0.03) 1px, transparent 1px);
        background-size: 100% 6px, 18px 18px, 24px 24px;
        border-right: 3px dashed #F59E0B;
    }

    [data-testid="stSidebar"] * {
        color: #F1F5F9 !important;
    }

    [data-testid="stSidebar"] input,
    [data-testid="stSidebar"] textarea,
    [data-testid="stSidebar"] [data-baseweb="select"] > div {
        background-color: #272D37 !important;
        color: #FFFFFF !important;
        border: 1px solid #475569 !important;
    }

    [data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] {
        background-color: #272D37 !important;
        border: 1px dashed #64748B !important;
    }

    [data-testid="stSidebar"] button {
        background-color: #334155 !important;
        border: 1px solid #475569 !important;
        color: #FFFFFF !important;
    }

    [data-testid="stSidebar"] button:hover {
        background-color: #475569 !important;
    }

    .asphalt-banner {
        position: relative;
        overflow: hidden;
        background-color: #181C22;
        background-image:
            repeating-linear-gradient(
                -8deg,
                rgba(255, 255, 255, 0.035) 0px,
                rgba(255, 255, 255, 0.035) 1.5px,
                rgba(0, 0, 0, 0.35) 1.5px,
                rgba(0, 0, 0, 0.35) 6px
            ),
            radial-gradient(rgba(255, 255, 255, 0.06) 1px, transparent 0),
            radial-gradient(rgba(148, 163, 184, 0.05) 1px, transparent 0);
        background-size: 100% 100%, 14px 14px, 21px 21px;
        background-position: 0 0, 0 0, 7px 7px;
        padding: 1.4rem 1.8rem;
        border-radius: 14px;
        color: #F8FAFC;
        margin-bottom: 1.15rem;
        border: 1px solid #334155;
        border-bottom: 5px dashed #F59E0B;
        box-shadow: 0 10px 24px rgba(15, 23, 42, 0.22);
    }

    .pothole-art {
        position: absolute;
        right: -12px;
        top: -12px;
        width: 270px;
        height: 160px;
        opacity: 0.55;
        pointer-events: none;
    }

    .asphalt-banner h1 {
        position: relative;
        z-index: 2;
        margin: 0;
        font-size: 1.75rem;
        font-weight: 800;
        letter-spacing: 0.25px;
        color: #FFFFFF;
        text-shadow: 0 2px 6px rgba(0, 0, 0, 0.6);
    }

    .asphalt-banner p {
        position: relative;
        z-index: 2;
        margin: 0.4rem 0 0 0;
        color: #CBD5E1;
        font-size: 0.95rem;
        max-width: 840px;
    }

    .badge-row {
        position: relative;
        z-index: 2;
        display: flex;
        flex-wrap: wrap;
        gap: 0.45rem;
        margin-bottom: 0.55rem;
    }

    .road-badge {
        display: inline-block;
        background-color: #F59E0B;
        color: #111827;
        font-weight: 700;
        font-size: 0.72rem;
        text-transform: uppercase;
        letter-spacing: 0.75px;
        padding: 0.2rem 0.65rem;
        border-radius: 5px;
    }

    .road-badge-dark {
        display: inline-block;
        background-color: rgba(15, 118, 110, 0.35);
        border: 1px solid #14B8A6;
        color: #99F6E4;
        font-weight: 600;
        font-size: 0.72rem;
        letter-spacing: 0.4px;
        padding: 0.18rem 0.6rem;
        border-radius: 5px;
    }

    div[data-testid="stMetric"] {
        background: linear-gradient(180deg, #FFFFFF 0%, #F8FAFC 100%);
        border: 1px solid #CBD5E1;
        border-left: 5px solid #F59E0B;
        padding: 0.85rem 1rem;
        border-radius: 10px;
        box-shadow: 0 3px 8px rgba(15, 23, 42, 0.07);
    }

    button[kind="primary"] {
        background-color: #D97706 !important;
        border: 1px solid #B45309 !important;
        color: #FFFFFF !important;
        font-weight: 700 !important;
        box-shadow: 0 3px 8px rgba(217, 119, 6, 0.3) !important;
    }
    button[kind="primary"]:hover {
        background-color: #B45309 !important;
    }

    .road-divider {
        border: none;
        border-top: 3px dashed #94A3B8;
        margin: 1.15rem 0;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown(
    """
    <div class="asphalt-banner">
        <svg class="pothole-art" viewBox="0 0 260 155" xmlns="http://www.w3.org/2000/svg">
            <path d="M45,25 Q95,8 155,18 T242,48 Q252,95 215,128 T110,142 Q42,130 28,85 T45,25 Z"
                  fill="#262B34" stroke="#475569" stroke-width="2" stroke-dasharray="6,4"/>
            <path d="M72,42 Q115,28 162,38 T215,65 Q218,98 185,115 T112,120 Q68,108 62,78 T72,42 Z"
                  fill="#12151A" stroke="#334155" stroke-width="1.5"/>
            <circle cx="115" cy="72" r="2.5" fill="#475569"/>
            <circle cx="142" cy="64" r="3" fill="#334155"/>
            <circle cx="168" cy="82" r="2" fill="#475569"/>
            <circle cx="130" cy="92" r="2.8" fill="#334155"/>
            <circle cx="96" cy="85" r="2" fill="#475569"/>
        </svg>
        <div class="badge-row">
            <span class="road-badge">Universalus įrankis kelių darbų vadovams</span>
            <span class="road-badge-dark">Čekių DI + Darbų užrašų knygutė</span>
            <span class="road-badge-dark">6 lapų Excel su formulėmis</span>
        </div>
        <h1>🛣️ Kelių darbų užrašų knygutė ir asfalto suvestinė</h1>
        <p>Automatizuotas svėrimo čekių nuskaitymas, greitas dienos darbų fiksavimas, medžiagų nurašymų kontrolė, logistikos grafikai ir paruoštos dienos ataskaitos.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

# --- Sesijos atmintis ---
if "duomenys" not in st.session_state:
    st.session_state.duomenys = []
if "apdoroti_failai" not in st.session_state:
    st.session_state.apdoroti_failai = set()
if "darbai_knygute" not in st.session_state:
    st.session_state.darbai_knygute = []
if "medziagos_knygute" not in st.session_state:
    st.session_state.medziagos_knygute = []
if "telemetrija" not in st.session_state:
    st.session_state.telemetrija = []
if "pranesimas" not in st.session_state:
    st.session_state.pranesimas = ""
if "editor_versija" not in st.session_state:
    st.session_state.editor_versija = 0
if "knygutes_versija" not in st.session_state:
    st.session_state.knygutes_versija = 0
if "objektu_tekstas" not in st.session_state:
    st.session_state.objektu_tekstas = "\n".join(NUMATYTIEJI_OBJEKTAI)


# --- Pagalbinės funkcijos ---
def gauti_objektu_sarasa() -> list[str]:
    eilutes = [e.strip() for e in str(st.session_state.objektu_tekstas or "").splitlines() if e.strip()]
    return list(dict.fromkeys(eilutes)) if eilutes else list(NUMATYTIEJI_OBJEKTAI)


def normalizuoti_data(tekstas) -> str:
    t = str(tekstas or "").strip()
    if t.lower() in ("nan", "nat", "none"):
        return ""
    if re.match(r"^\d{4}-\d{2}-\d{2}\s+00:00:00$", t):
        return t.split(" ")[0]
    m = re.match(r"^(\d{1,2})[./-](\d{1,2})[./-](\d{4})$", t)
    if m:
        d, men, metai = m.groups()
        return f"{metai}-{int(men):02d}-{int(d):02d}"
    return t


def isvalyti_teksta(reiksme) -> str:
    if pd.isna(reiksme):
        return ""
    t = str(reiksme).strip()
    return "" if t.lower() in ("nan", "none", "nat") else t


def skaiciuoti_prastova_min(pastaba: str, di_min=None) -> int:
    try:
        if di_min is not None and float(di_min) > 0:
            return int(round(float(di_min)))
    except Exception:
        pass

    tekstas = str(pastaba or "")
    m = re.search(r"(\d{1,2})[:.](\d{2})\s*[-–—]\s*(\d{1,2})[:.](\d{2})", tekstas)
    if m:
        h1, m1, h2, m2 = map(int, m.groups())
        if 0 <= h1 <= 23 and 0 <= h2 <= 23 and 0 <= m1 <= 59 and 0 <= m2 <= 59:
            skirtumas = (h2 * 60 + m2) - (h1 * 60 + m1)
            if skirtumas < 0:
                skirtumas += 24 * 60
            return skirtumas
    return 0


def ivertinti_eilutes_patikra(
    bruto: float,
    tara: float,
    neto: float,
    pastabos: str,
    dublikatas: bool,
    pasitikejimas: int = 100,
) -> str:
    ispejimai = []
    if bruto > 0 and tara > 0 and abs((bruto - tara) - neto) > 0.05:
        ispejimai.append(f"⚠️ Nesutampa ({bruto:.2f}-{tara:.2f}={bruto - tara:.2f})")
    if neto <= 0 or neto > 45:
        ispejimai.append("⚠️ Įtartinas Neto")
    if dublikatas:
        ispejimai.append("🔁 Galimas dublikatas")
    if pastabos:
        ispejimai.append("📝 Prastova / pastaba")
    if 0 < pasitikejimas < 85:
        ispejimai.append(f"🔎 Žemas DI tiksl. ({pasitikejimas}%)")
    return ", ".join(ispejimai) if ispejimai else "✅ OK"


def skaiciuoti_tiekimo_tarpus(df_in: pd.DataFrame) -> pd.DataFrame:
    d = df_in.copy()
    d["_dt"] = pd.to_datetime(
        d["Data"].astype(str).str.strip() + " " + d["Laikas"].astype(str).str.strip(),
        errors="coerce",
    )
    d = d.sort_values(by=["_dt", "Data", "Laikas"], na_position="last").reset_index(drop=True)
    d["Tarpas (min)"] = d["_dt"].diff().dt.total_seconds().div(60).round(0)
    d["Tarpas (min)"] = d["Tarpas (min)"].fillna(0).astype(int)
    d.loc[d["Tarpas (min)"] < 0, "Tarpas (min)"] = 0
    return d


def anonimizuoti_duomenis(df_in: pd.DataFrame) -> pd.DataFrame:
    d = df_in.copy()
    if "Auto Nr." in d.columns:
        d["Auto Nr."] = d["Auto Nr."].astype(str).apply(
            lambda x: re.sub(r"([A-Z]{2,3})\d{2,3}", r"\1***", x)
        )
    return d


def apskaiciuoti_normatyvines_medziagas(
    data_str: str,
    objektas_pav: str,
    darbas: str,
    kiekis: float,
    normos: dict,
) -> list[dict]:
    """Sugeneruoja orientacines nurašomas medžiagas pagal pasirinktą darbą ir išeigos normas."""
    if kiekis <= 0:
        return []
    rez = []
    d_low = darbas.lower()

    if "kelio bort" in d_low and "ardym" not in d_low:
        rez.append({
            "Data": data_str, "Objektas": objektas_pav,
            "Medžiaga": "Kelio bortai (15×30×100)", "Kiekis": round(kiekis, 1), "Mato vnt.": "vnt.",
            "Šaltinis": "Norma (auto)", "Pastabos": f"Pagal: {darbas} ({kiekis:g} m)",
        })
        rez.append({
            "Data": data_str, "Objektas": objektas_pav,
            "Medžiaga": "Betonas C16/20 (bortams / pamatams)", "Kiekis": round(kiekis * normos["kelio_borto_betonas"], 2), "Mato vnt.": "m³",
            "Šaltinis": "Norma (auto)", "Pastabos": f"Norma {normos['kelio_borto_betonas']:.3f} m³/m",
        })
    elif "vejos bort" in d_low and "ardym" not in d_low:
        rez.append({
            "Data": data_str, "Objektas": objektas_pav,
            "Medžiaga": "Vejos bortai (8×20×100)", "Kiekis": round(kiekis, 1), "Mato vnt.": "vnt.",
            "Šaltinis": "Norma (auto)", "Pastabos": f"Pagal: {darbas} ({kiekis:g} m)",
        })
        rez.append({
            "Data": data_str, "Objektas": objektas_pav,
            "Medžiaga": "Betonas C16/20 (bortams / pamatams)", "Kiekis": round(kiekis * normos["vejos_borto_betonas"], 2), "Mato vnt.": "m³",
            "Šaltinis": "Norma (auto)", "Pastabos": f"Norma {normos['vejos_borto_betonas']:.3f} m³/m",
        })
    elif "frezavim" in d_low:
        turis_m3 = kiekis * (normos["frezavimo_gylis_cm"] / 100.0)
        frezatas_t = round(turis_m3 * normos["frezato_tankis"], 2)
        rez.append({
            "Data": data_str, "Objektas": objektas_pav,
            "Medžiaga": "Frezuotas asfaltas (pajamavimui / išvežimui)", "Kiekis": frezatas_t, "Mato vnt.": "t",
            "Šaltinis": "Norma (auto)", "Pastabos": f"Gylis {normos['frezavimo_gylis_cm']:.1f} cm, ρ={normos['frezato_tankis']:.2f} t/m³",
        })
    elif "pralaid" in d_low and "d600" in d_low:
        rez.append({
            "Data": data_str, "Objektas": objektas_pav,
            "Medžiaga": "Pralaidų vamzdis (Ø600–Ø1500)", "Kiekis": round(kiekis, 2), "Mato vnt.": "m",
            "Šaltinis": "Norma (auto)", "Pastabos": f"Pagal: {darbas}",
        })
        rez.append({
            "Data": data_str, "Objektas": objektas_pav,
            "Medžiaga": "Žvyras / smėlis pasluoksniui", "Kiekis": round(kiekis * normos["pralaidos_smelis"], 2), "Mato vnt.": "m³",
            "Šaltinis": "Norma (auto)", "Pastabos": f"Norma {normos['pralaidos_smelis']:.2f} m³/m",
        })
        rez.append({
            "Data": data_str, "Objektas": objektas_pav,
            "Medžiaga": "Geotekstilė", "Kiekis": round(kiekis * normos["pralaidos_geotekstile"], 1), "Mato vnt.": "m²",
            "Šaltinis": "Norma (auto)", "Pastabos": f"Norma {normos['pralaidos_geotekstile']:.1f} m²/m",
        })
    elif "pralaid" in d_low and "nuovaž" in d_low:
        vamzdis_m = round(kiekis * 6.0, 1)
        rez.append({
            "Data": data_str, "Objektas": objektas_pav,
            "Medžiaga": "Pralaidų vamzdis (Ø400–Ø600)", "Kiekis": vamzdis_m, "Mato vnt.": "m",
            "Šaltinis": "Norma (auto)", "Pastabos": "Orientac. 6 m vienai nuovažai",
        })
        rez.append({
            "Data": data_str, "Objektas": objektas_pav,
            "Medžiaga": "Žvyras / smėlis pasluoksniui", "Kiekis": round(vamzdis_m * 0.45, 2), "Mato vnt.": "m³",
            "Šaltinis": "Norma (auto)", "Pastabos": "Pasluoksnis ir apibėrimas",
        })
    elif "ruošimas" in d_low or "gruntavim" in d_low:
        rez.append({
            "Data": data_str, "Objektas": objektas_pav,
            "Medžiaga": "Bitumo emulsija", "Kiekis": round(kiekis * normos["emulsijos_norma"], 1), "Mato vnt.": "kg",
            "Šaltinis": "Norma (auto)", "Pastabos": f"Norma {normos['emulsijos_norma']:.2f} kg/m²",
        })

    return rez


def sujungti_medziagas_nurasymui(asfalto_df: pd.DataFrame, knygutes_medz_df: pd.DataFrame) -> pd.DataFrame:
    """Sujungia rankines/normatyvines knygutės medžiagas su 1 skirtuke nuskaitytu asfaltu."""
    dalys = []
    if not knygutes_medz_df.empty:
        km = knygutes_medz_df.copy()
        km["Kiekis"] = pd.to_numeric(km["Kiekis"], errors="coerce").fillna(0.0)
        dalys.append(km[MEDZIAGU_STULPELIAI])

    if not asfalto_df.empty and "Neto (t)" in asfalto_df.columns:
        ad = asfalto_df.copy()
        ad["Neto (t)"] = pd.to_numeric(ad["Neto (t)"], errors="coerce").fillna(0.0)
        ad["Objektas_norm"] = ad["Objektas"].astype(str).str.strip().replace("", "Nenurodytas objektas")
        ad["Misinys_norm"] = ad["Mišinys"].astype(str).str.strip().replace("", "Asfalto mišinys")
        ad["Data_norm"] = ad["Data"].astype(str).str.strip().replace("", date.today().isoformat())
        sugr = (
            ad.groupby(["Data_norm", "Objektas_norm", "Misinys_norm"], as_index=False)["Neto (t)"]
            .agg(Kiekis="sum", Reisai="count")
        )
        asfalto_eil = pd.DataFrame({
            "Data": sugr["Data_norm"],
            "Objektas": sugr["Objektas_norm"],
            "Medžiaga": sugr["Misinys_norm"],
            "Kiekis": sugr["Kiekis"].round(3),
            "Mato vnt.": "t",
            "Šaltinis": "Asfalto čekiai (auto)",
            "Pastabos": sugr["Reisai"].apply(lambda r: f"Automatiškai iš {r} važtaraščių"),
        })
        dalys.append(asfalto_eil)

    if not dalys:
        return pd.DataFrame(columns=MEDZIAGU_STULPELIAI)
    return pd.concat(dalys, ignore_index=True)


def ikelti_is_excel(xlsx_failas) -> tuple[int, int, int, int]:
    """Atkuria ir asfalto važtaraščius, ir darbų užrašų knygutės bei medžiagų įrašus be dublikatų."""
    prideta_cek = 0
    praleista_cek = 0
    prideta_darb = 0
    prideta_medz = 0

    xl = pd.ExcelFile(xlsx_failas)
    lapai = xl.sheet_names

    # 1. Važtaraščiai
    cek_lapas = "Vaztarasciai" if "Vaztarasciai" in lapai else (lapai[0] if lapai else None)
    if cek_lapas:
        df_xlsx = pd.read_excel(xl, sheet_name=cek_lapas)
        if not df_xlsx.empty and ("Neto (t)" in df_xlsx.columns or "Svėrimo Nr." in df_xlsx.columns):
            for stulp in STULPELIAI:
                if stulp not in df_xlsx.columns:
                    df_xlsx[stulp] = 0.0 if "(t)" in stulp else (0 if stulp in ("Prastova (min)", "DI tikimybė (%)") else "")
            for _, eil in df_xlsx.iterrows():
                failo_pav = isvalyti_teksta(eil.get("Failas", ""))
                nr = isvalyti_teksta(eil.get("Svėrimo Nr.", ""))
                auto = isvalyti_teksta(eil.get("Auto Nr.", "")).upper()
                if failo_pav.upper().startswith("VISO"):
                    continue
                if not failo_pav and not nr and not auto:
                    continue

                tara = round(float(pd.to_numeric(eil.get("Tara (t)", 0), errors="coerce") or 0.0), 3)
                bruto = round(float(pd.to_numeric(eil.get("Bruto (t)", 0), errors="coerce") or 0.0), 3)
                neto = round(float(pd.to_numeric(eil.get("Neto (t)", 0), errors="coerce") or 0.0), 3)
                data_s = normalizuoti_data(eil.get("Data", ""))
                laikas = isvalyti_teksta(eil.get("Laikas", ""))
                pastabos = isvalyti_teksta(eil.get("Prastova / Pastabos", ""))
                prastova_min = skaiciuoti_prastova_min(pastabos, pd.to_numeric(eil.get("Prastova (min)", 0), errors="coerce"))
                tikimybe = int(pd.to_numeric(eil.get("DI tikimybė (%)", 100), errors="coerce") or 100)

                jau_yra = any(
                    (nr and e["Svėrimo Nr."] == nr)
                    or (failo_pav and e["Failas"] == failo_pav and abs(float(e["Neto (t)"]) - neto) < 0.001)
                    for e in st.session_state.duomenys
                )
                if jau_yra:
                    praleista_cek += 1
                    continue

                st.session_state.duomenys.append({
                    "Failas": failo_pav or f"excel_irasas_{len(st.session_state.duomenys) + 1}",
                    "Svėrimo Nr.": nr,
                    "Data": data_s,
                    "Laikas": laikas,
                    "Auto Nr.": auto,
                    "Vežėjas": isvalyti_teksta(eil.get("Vežėjas", "")),
                    "Objektas": isvalyti_teksta(eil.get("Objektas", "")),
                    "Mišinys": isvalyti_teksta(eil.get("Mišinys", "")),
                    "Tara (t)": tara,
                    "Bruto (t)": bruto,
                    "Neto (t)": neto,
                    "Prastova (min)": prastova_min,
                    "Prastova / Pastabos": pastabos,
                    "DI tikimybė (%)": tikimybe,
                    "Patikra": isvalyti_teksta(eil.get("Patikra", "")) or "✅ OK",
                })
                if failo_pav:
                    st.session_state.apdoroti_failai.add(failo_pav)
                prideta_cek += 1

    # 2. Dienos darbai (užrašų knygutė)
    if "Dienos_darbai" in lapai:
        df_d = pd.read_excel(xl, sheet_name="Dienos_darbai")
        for _, eil in df_d.iterrows():
            darb = isvalyti_teksta(eil.get("Darbas", ""))
            obj = isvalyti_teksta(eil.get("Objektas", ""))
            if not darb or darb.upper().startswith("VISO") or isvalyti_teksta(eil.get("Data", "")).upper().startswith("VISO"):
                continue
            data_s = normalizuoti_data(eil.get("Data", ""))
            kiekis = round(float(pd.to_numeric(eil.get("Kiekis", 0), errors="coerce") or 0.0), 3)
            vnt = isvalyti_teksta(eil.get("Mato vnt.", ""))
            darbuot = int(pd.to_numeric(eil.get("Darbuotojų sk.", 0), errors="coerce") or 0)
            prast = isvalyti_teksta(eil.get("Prastova", "NE")) or "NE"
            past = isvalyti_teksta(eil.get("Prastovos priežastis / Pastabos", ""))

            jau_yra = any(
                e["Data"] == data_s and e["Objektas"] == obj and e["Darbas"] == darb and abs(float(e["Kiekis"]) - kiekis) < 0.001
                for e in st.session_state.darbai_knygute
            )
            if not jau_yra:
                st.session_state.darbai_knygute.append({
                    "Data": data_s, "Objektas": obj, "Darbas": darb,
                    "Kiekis": kiekis, "Mato vnt.": vnt, "Darbuotojų sk.": darbuot,
                    "Prastova": prast, "Prastovos priežastis / Pastabos": past,
                })
                prideta_darb += 1

    # 3. Medžiagų nurašymas (tik ne asfalto auto eilutės, kad nesidubliuotų su čekiais)
    if "Medziagu_nurasymas" in lapai:
        df_m = pd.read_excel(xl, sheet_name="Medziagu_nurasymas")
        for _, eil in df_m.iterrows():
            medz = isvalyti_teksta(eil.get("Medžiaga", ""))
            saltinis = isvalyti_teksta(eil.get("Šaltinis", ""))
            if not medz or medz.upper().startswith("VISO") or isvalyti_teksta(eil.get("Data", "")).upper().startswith("VISO"):
                continue
            if "Asfalto čekiai" in saltinis:
                continue
            data_s = normalizuoti_data(eil.get("Data", ""))
            obj = isvalyti_teksta(eil.get("Objektas", ""))
            kiekis = round(float(pd.to_numeric(eil.get("Kiekis", 0), errors="coerce") or 0.0), 3)
            vnt = isvalyti_teksta(eil.get("Mato vnt.", ""))
            past = isvalyti_teksta(eil.get("Pastabos", ""))

            jau_yra = any(
                e["Data"] == data_s and e["Objektas"] == obj and e["Medžiaga"] == medz and abs(float(e["Kiekis"]) - kiekis) < 0.001
                for e in st.session_state.medziagos_knygute
            )
            if not jau_yra:
                st.session_state.medziagos_knygute.append({
                    "Data": data_s, "Objektas": obj, "Medžiaga": medz,
                    "Kiekis": kiekis, "Mato vnt.": vnt, "Šaltinis": saltinis or "Excel",
                    "Pastabos": past,
                })
                prideta_medz += 1

    st.session_state.editor_versija += 1
    st.session_state.knygutes_versija += 1
    return prideta_cek, praleista_cek, prideta_darb, prideta_medz


def ikelti_demo_realus():
    """3 nuasmeninti testiniai čekiai (66,04 t) — atitinka ataskaitos eksperimentą."""
    obj1 = gauti_objektu_sarasa()[0]
    pavyzdziai = [
        {
            "Failas": "cekis2.jpg", "Svėrimo Nr.": "2734/2026", "Data": "2026-06-10", "Laikas": "08:16",
            "Auto Nr.": "AAA190", "Vežėjas": "Vežėjas A (Įmonės transportas)", "Objektas": obj1,
            "Mišinys": "Asfaltbetonis AC 11 AN B 50/70", "Tara (t)": 14.16, "Bruto (t)": 26.68, "Neto (t)": 12.52,
            "Prastova (min)": 0, "Prastova / Pastabos": "", "DI tikimybė (%)": 99, "Patikra": "✅ OK",
        },
        {
            "Failas": "cekis3.jpg", "Svėrimo Nr.": "2740/2026", "Data": "2026-06-10", "Laikas": "09:11",
            "Auto Nr.": "BBB192/PP653", "Vežėjas": "Vežėjas B (Rangovas)", "Objektas": obj1,
            "Mišinys": "Asfaltbetonis AC 11 AN B 50/70", "Tara (t)": 14.08, "Bruto (t)": 40.74, "Neto (t)": 26.66,
            "Prastova (min)": 150, "Prastova / Pastabos": "Obj. Pr. 9:50–12:20", "DI tikimybė (%)": 97,
            "Patikra": "📝 Prastova / pastaba",
        },
        {
            "Failas": "cekis1.jpg", "Svėrimo Nr.": "2741/2026", "Data": "2026-06-10", "Laikas": "09:20",
            "Auto Nr.": "CCC038/PP841", "Vežėjas": "Vežėjas B (Rangovas)", "Objektas": obj1,
            "Mišinys": "Asfaltbetonis AC 11 AN B 50/70", "Tara (t)": 13.86, "Bruto (t)": 40.72, "Neto (t)": 26.86,
            "Prastova (min)": 270, "Prastova / Pastabos": "Prastova įsikrovime 10:00–14:30", "DI tikimybė (%)": 98,
            "Patikra": "📝 Prastova / pastaba",
        },
    ]
    st.session_state.duomenys = pavyzdziai
    st.session_state.apdoroti_failai = {p["Failas"] for p in pavyzdziai}
    st.session_state.telemetrija = [
        {"Failas": "cekis1.jpg", "Modelis": "gemini-3.5-flash-lite", "Trukmė (s)": 2.4, "Dydis (KB)": 214, "Režimas": "Standartinis", "DI tikimybė (%)": 98, "Pastaba (XAI)": "Sujungta 50/70 eilutė, atpažintas mėlynas tušinukas"},
        {"Failas": "cekis2.jpg", "Modelis": "gemini-3.5-flash-lite", "Trukmė (s)": 2.1, "Dydis (KB)": 198, "Režimas": "Standartinis", "DI tikimybė (%)": 99, "Pastaba (XAI)": "Švarus čekis, Bruto-Tara tikslus"},
        {"Failas": "cekis3.jpg", "Modelis": "gemini-3.5-flash-lite", "Trukmė (s)": 2.4, "Dydis (KB)": 226, "Režimas": "Standartinis", "DI tikimybė (%)": 97, "Pastaba (XAI)": "Atpažinta rankraštinė prastova paraštėje"},
    ]
    st.session_state.editor_versija += 1


def ikelti_demo_pamaina():
    """Nuasmenintas 7 reisų pamainos scenarijus su 2 mišiniais, spragomis ir 1 svorio įspėjimu."""
    obj1 = gauti_objektu_sarasa()[0]
    pavyzdziai = [
        {
            "Failas": "pamaina_01.jpg", "Svėrimo Nr.": "2734/2026", "Data": "2026-06-10", "Laikas": "08:16",
            "Auto Nr.": "AAA190", "Vežėjas": "Vežėjas A (Įmonės transportas)", "Objektas": obj1,
            "Mišinys": "Asfaltbetonis AC 16 AS B 50/70", "Tara (t)": 14.16, "Bruto (t)": 26.68, "Neto (t)": 12.52,
            "Prastova (min)": 0, "Prastova / Pastabos": "", "DI tikimybė (%)": 99, "Patikra": "✅ OK",
        },
        {
            "Failas": "pamaina_02.jpg", "Svėrimo Nr.": "2740/2026", "Data": "2026-06-10", "Laikas": "08:42",
            "Auto Nr.": "BBB192/PP653", "Vežėjas": "Vežėjas B (Rangovas)", "Objektas": obj1,
            "Mišinys": "Asfaltbetonis AC 16 AS B 50/70", "Tara (t)": 14.08, "Bruto (t)": 40.74, "Neto (t)": 26.66,
            "Prastova (min)": 0, "Prastova / Pastabos": "", "DI tikimybė (%)": 98, "Patikra": "✅ OK",
        },
        {
            "Failas": "pamaina_03.jpg", "Svėrimo Nr.": "2741/2026", "Data": "2026-06-10", "Laikas": "09:11",
            "Auto Nr.": "CCC038/PP841", "Vežėjas": "Vežėjas B (Rangovas)", "Objektas": obj1,
            "Mišinys": "Asfaltbetonis AC 11 AN B 50/70", "Tara (t)": 13.86, "Bruto (t)": 40.72, "Neto (t)": 26.86,
            "Prastova (min)": 150, "Prastova / Pastabos": "Obj. Pr. 9:50–12:20", "DI tikimybė (%)": 97,
            "Patikra": "📝 Prastova / pastaba",
        },
        {
            "Failas": "pamaina_04.jpg", "Svėrimo Nr.": "2748/2026", "Data": "2026-06-10", "Laikas": "10:15",
            "Auto Nr.": "AAA190", "Vežėjas": "Vežėjas A (Įmonės transportas)", "Objektas": obj1,
            "Mišinys": "Asfaltbetonis AC 11 AN B 50/70", "Tara (t)": 14.18, "Bruto (t)": 27.30, "Neto (t)": 13.12,
            "Prastova (min)": 0, "Prastova / Pastabos": "", "DI tikimybė (%)": 99, "Patikra": "✅ OK",
        },
        {
            "Failas": "pamaina_05.jpg", "Svėrimo Nr.": "2752/2026", "Data": "2026-06-10", "Laikas": "10:48",
            "Auto Nr.": "DDD412/PP209", "Vežėjas": "Vežėjas B (Rangovas)", "Objektas": obj1,
            "Mišinys": "Asfaltbetonis AC 11 AN B 50/70", "Tara (t)": 14.22, "Bruto (t)": 40.50, "Neto (t)": 26.28,
            "Prastova (min)": 90, "Prastova / Pastabos": "Prastova bazėje 11:00–12:30", "DI tikimybė (%)": 96,
            "Patikra": "📝 Prastova / pastaba",
        },
        {
            "Failas": "pamaina_06.jpg", "Svėrimo Nr.": "2760/2026", "Data": "2026-06-10", "Laikas": "12:10",
            "Auto Nr.": "BBB192/PP653", "Vežėjas": "Vežėjas B (Rangovas)", "Objektas": obj1,
            "Mišinys": "Asfaltbetonis AC 11 AN B 50/70", "Tara (t)": 14.10, "Bruto (t)": 40.90, "Neto (t)": 25.80,
            "Prastova (min)": 0, "Prastova / Pastabos": "Blankus termopopierius (patikrinti)", "DI tikimybė (%)": 78,
            "Patikra": "⚠️ Nesutampa (40.90-14.10=26.80), 📝 Prastova / pastaba, 🔎 Žemas DI tiksl. (78%)",
        },
        {
            "Failas": "pamaina_07.jpg", "Svėrimo Nr.": "2764/2026", "Data": "2026-06-10", "Laikas": "12:38",
            "Auto Nr.": "CCC038/PP841", "Vežėjas": "Vežėjas B (Rangovas)", "Objektas": obj1,
            "Mišinys": "Asfaltbetonis AC 11 AN B 50/70", "Tara (t)": 13.90, "Bruto (t)": 40.64, "Neto (t)": 26.74,
            "Prastova (min)": 0, "Prastova / Pastabos": "", "DI tikimybė (%)": 99, "Patikra": "✅ OK",
        },
    ]
    st.session_state.duomenys = pavyzdziai
    st.session_state.apdoroti_failai = {p["Failas"] for p in pavyzdziai}
    st.session_state.telemetrija = [
        {"Failas": "pamaina_01.jpg", "Modelis": "gemini-3.5-flash-lite", "Trukmė (s)": 2.1, "Dydis (KB)": 195, "Režimas": "Standartinis", "DI tikimybė (%)": 99, "Pastaba (XAI)": "Aiškus spausdintas čekis"},
        {"Failas": "pamaina_03.jpg", "Modelis": "gemini-3.5-flash-lite", "Trukmė (s)": 2.5, "Dydis (KB)": 221, "Režimas": "Standartinis", "DI tikimybė (%)": 97, "Pastaba (XAI)": "Ištraukta rankraštinė prastova 150 min."},
        {"Failas": "pamaina_06.jpg", "Modelis": "gemini-3.1-flash-lite (atsarg.)", "Trukmė (s)": 2.8, "Dydis (KB)": 268, "Režimas": "Blankaus čekio", "DI tikimybė (%)": 78, "Pastaba (XAI)": "Pažymėtas Bruto-Tara nesutapimas (-1,00 t) patikrai"},
    ]
    st.session_state.editor_versija += 1


def ikelti_demo_knygute():
    """Nuasmenintas kelių dienų užrašų knygutės pavyzdys su bortais, frezavimu, pralaidomis ir nurašymais."""
    obj_sar = gauti_objektu_sarasa()
    obj1 = obj_sar[0]
    obj2 = obj_sar[1] if len(obj_sar) > 1 else "Objektas Nr. 2 (Kvartalo remontas)"
    obj3 = obj_sar[2] if len(obj_sar) > 2 else "Rajoninis kelias Nr. 1"

    st.session_state.darbai_knygute = [
        {"Data": "2026-06-09", "Objektas": obj1, "Darbas": "Asfalto dangų frezavimas", "Kiekis": 480.0, "Mato vnt.": "m²", "Darbuotojų sk.": 3, "Prastova": "NE", "Prastovos priežastis / Pastabos": "Vid. gylis 5 cm, išvežta į bazę"},
        {"Data": "2026-06-09", "Objektas": obj1, "Darbas": "Kelio bortų įrengimas", "Kiekis": 46.0, "Mato vnt.": "m", "Darbuotojų sk.": 4, "Prastova": "NE", "Prastovos priežastis / Pastabos": "Dešinė gatvės pusė, PK 0+20–0+66"},
        {"Data": "2026-06-10", "Objektas": obj2, "Darbas": "Vejos bortų įrengimas", "Kiekis": 38.0, "Mato vnt.": "m", "Darbuotojų sk.": 4, "Prastova": "Buvo", "Prastovos priežastis / Pastabos": "Laukta betono maišyklės 45 min."},
        {"Data": "2026-06-10", "Objektas": obj2, "Darbas": "Šulinių remontas ar naujų įrengimas", "Kiekis": 3.0, "Mato vnt.": "vnt.", "Darbuotojų sk.": 2, "Prastova": "NE", "Prastovos priežastis / Pastabos": "Pakelti į projektinį aukštį"},
        {"Data": "2026-06-10", "Objektas": obj3, "Darbas": "Pralaidų d600–d1500 įrengimas", "Kiekis": 12.0, "Mato vnt.": "m", "Darbuotojų sk.": 3, "Prastova": "NE", "Prastovos priežastis / Pastabos": "Ø600 vamzdis + 2 antgaliai"},
    ]
    st.session_state.medziagos_knygute = [
        {"Data": "2026-06-09", "Objektas": obj1, "Medžiaga": "Frezuotas asfaltas (pajamavimui / išvežimui)", "Kiekis": 52.8, "Mato vnt.": "t", "Šaltinis": "Norma (auto)", "Pastabos": "480 m² × 5 cm"},
        {"Data": "2026-06-09", "Objektas": obj1, "Medžiaga": "Kelio bortai (15×30×100)", "Kiekis": 46.0, "Mato vnt.": "vnt.", "Šaltinis": "Knygutė", "Pastabos": "Panaudota faktiškai"},
        {"Data": "2026-06-09", "Objektas": obj1, "Medžiaga": "Betonas C16/20 (bortams / pamatams)", "Kiekis": 2.8, "Mato vnt.": "m³", "Šaltinis": "Knygutė", "Pastabos": "Bortų pamatui ir atramai"},
        {"Data": "2026-06-10", "Objektas": obj2, "Medžiaga": "Vejos bortai (8×20×100)", "Kiekis": 38.0, "Mato vnt.": "vnt.", "Šaltinis": "Knygutė", "Pastabos": "Kvartalo šaligatvis"},
        {"Data": "2026-06-10", "Objektas": obj2, "Medžiaga": "Betonas C16/20 (bortams / pamatams)", "Kiekis": 1.4, "Mato vnt.": "m³", "Šaltinis": "Knygutė", "Pastabos": "Vejos bortams ir šuliniams"},
        {"Data": "2026-06-10", "Objektas": obj3, "Medžiaga": "Pralaidų vamzdis (Ø600–Ø1500)", "Kiekis": 12.0, "Mato vnt.": "m", "Šaltinis": "Knygutė", "Pastabos": "2 sekcijos po 6 m"},
        {"Data": "2026-06-10", "Objektas": obj3, "Medžiaga": "Žvyras / smėlis pasluoksniui", "Kiekis": 8.5, "Mato vnt.": "m³", "Šaltinis": "Knygutė", "Pastabos": "Pralaidos pagrindas ir apibėrimas"},
        {"Data": "2026-06-10", "Objektas": obj3, "Medžiaga": "Geotekstilė", "Kiekis": 48.0, "Mato vnt.": "m²", "Šaltinis": "Knygutė", "Pastabos": "Apvyniojimui ir atskyrimui"},
        {"Data": "2026-06-10", "Objektas": obj3, "Medžiaga": "Skalda 0/45", "Kiekis": 18.0, "Mato vnt.": "t", "Šaltinis": "Knygutė", "Pastabos": "Viršutinis pagrindo sluoksnis"},
    ]
    st.session_state.knygutes_versija += 1


# --- Vaizdų paruošimas ir DI funkcijos ---
def apdoroti_paveiksleli(failas, vaizdo_rezimas: str) -> tuple[Image.Image, Image.Image]:
    failas.seek(0)
    orig = Image.open(failas)
    orig = ImageOps.exif_transpose(orig).convert("RGB")
    img = orig.copy()

    if vaizdo_rezimas == "blankus":
        img.thumbnail((2000, 2000))
        img = ImageOps.autocontrast(img, cutoff=1)
        img = ImageEnhance.Brightness(img).enhance(0.92)
        img = ImageEnhance.Contrast(img).enhance(1.55)
        img = ImageEnhance.Sharpness(img).enhance(2.0)
    elif vaizdo_rezimas == "taupus":
        img.thumbnail((1150, 1150))
        img = ImageEnhance.Contrast(img).enhance(1.15)
        img = ImageEnhance.Sharpness(img).enhance(1.25)
    else:
        img.thumbnail((1800, 1800))

    return orig, img


def paruosti_nuotrauka(failas, vaizdo_rezimas: str) -> tuple[bytes, int]:
    _, img = apdoroti_paveiksleli(failas, vaizdo_rezimas=vaizdo_rezimas)
    buf = io.BytesIO()
    kokybe = 92 if vaizdo_rezimas == "blankus" else (72 if vaizdo_rezimas == "taupus" else 88)
    img.save(buf, format="JPEG", quality=kokybe, optimize=True)
    baitai = buf.getvalue()
    return baitai, round(len(baitai) / 1024)


def iskviesti_modeli(client, turinys, modelis: str) -> str:
    paskutine_klaida = None
    for rezimas in ("minimal", "budget0", "default"):
        try:
            baze = {
                "response_mime_type": "application/json",
                "temperature": 0.0,
            }
            if rezimas == "minimal":
                baze["thinking_config"] = types.ThinkingConfig(thinking_level="minimal")
            elif rezimas == "budget0":
                baze["thinking_config"] = types.ThinkingConfig(thinking_budget=0)

            atsakas = client.models.generate_content(
                model=modelis,
                contents=turinys,
                config=types.GenerateContentConfig(**baze),
            )
            return (atsakas.text or "").strip()
        except Exception as e:
            paskutine_klaida = e
            err = str(e).lower()
            if rezimas != "default" and (
                "thinking" in err
                or "invalid_argument" in err
                or "extra_forbidden" in err
                or "validation" in err
                or "400" in err
            ):
                continue
            raise
    raise paskutine_klaida


def vykdyti_per_grandine(raktas: str, pagrindinis_modelis: str, turinys) -> tuple[dict, str]:
    client = genai.Client(
        api_key=raktas,
        http_options=types.HttpOptions(timeout=35_000),
    )
    kandidatai = [
        pagrindinis_modelis,
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3.7-flash",
        "gemini-3.6-flash",
        "gemini-3.8-flash",
    ]
    modeliu_eile = list(dict.fromkeys([m for m in kandidatai if m]))

    tekstas = None
    panaudotas_modelis = pagrindinis_modelis
    paskutine_klaida = None

    for bandymas in range(2):
        for modelis in modeliu_eile:
            try:
                tekstas = iskviesti_modeli(client, turinys, modelis)
                panaudotas_modelis = modelis
                break
            except Exception as e:
                paskutine_klaida = e
                err = str(e).lower()
                laikina = any(
                    k in err
                    for k in ("429", "503", "504", "404", "resource_exhausted", "unavailable", "deadline", "timeout", "not_found")
                )
                if laikina:
                    continue
                raise
        if tekstas is not None:
            break
        if bandymas == 0:
            time.sleep(15)

    if tekstas is None:
        raise paskutine_klaida

    if tekstas.startswith("```"):
        tekstas = tekstas.strip("`")
        if tekstas.startswith("json"):
            tekstas = tekstas[4:].strip()

    rez = json.loads(tekstas)
    if isinstance(rez, list) and rez:
        rez = rez[0]
    return rez, panaudotas_modelis


def nuskaityti_ceki(
    img_bytes: bytes,
    raktas: str,
    pagrindinis_modelis: str,
    vaizdo_rezimas: str = "standartinis",
) -> tuple[dict, str]:
    papildoma_pastaba = (
        "\n    - Čekis gali būti išblukęs, peršviestas arba su šešėliais – atidžiai patikrink skaitmenis (ypač 3/8, 5/6, 1/7) ir pasitikrink, ar Bruto - Tara = Neto."
        if vaizdo_rezimas == "blankus"
        else ""
    )
    uzklausa = f"""
    Iš šios lietuviško asfalto svėrimo čekio nuotraukos ištrauk tikslius duomenis.
    Taisyklės:
    - Jei mišinio pavadinimas nukeltas į kitą eilutę (pvz., "50/7" ir kitoje eilutėje "0"), sujunk į vientisą tekstą ("AC 11 AN B 50/70").
    - Jei parašyta "Sverimas 1" ir "Sverimas 2", didesnis svoris yra "bruto_t", mažesnis – "tara_t".
    - Svorius iš kg paversk į tonas (padalink iš 1000).
    - Datą iš "Sverimas 2" visada pateik formatu YYYY-MM-DD (pvz., jei parašyta 10/6/2026, tai reiškia 2026-06-10).
    - Jei ant čekio yra ranka rašytų pastabų (pvz., apie prastovą), nurašyk jas į "pastabos" ir jei nurodytas laiko intervalas (pvz. 9:50-12:20), apskaičiuok trukmę minutėmis į "prastova_min".{papildoma_pastaba}

    Grąžink TIK JSON objektą su raktais:
    - "vaztarastis_nr": svėrimo ar važtaraščio numeris (tekstas; jei nėra, "")
    - "data": data formatu YYYY-MM-DD (jei nėra, "")
    - "laikas": laikas iš "Sverimas 2" formatu HH:MM (jei nėra, "")
    - "auto_nr": pilnas automobilio numeris, pvz. "MPS038/TI841" arba "NUT190" (jei nėra, "")
    - "vezejas": vežėjas (jei nėra, "")
    - "iskrovimo_vieta": iškrovimo vieta / objektas (jei nėra, "")
    - "misinys": asfalto mišinio markė (jei nėra, "")
    - "bruto_t": bruto svoris tonomis (skaičius)
    - "tara_t": taros svoris tonomis (skaičius)
    - "neto_t": neto svoris tonomis (skaičius)
    - "prastova_min": prastovos trukmė minutėmis (sveikasis skaičius; jei nėra, 0)
    - "pastabos": ranka rašytos pastabos (jei nėra, "")
    - "pasitikejimas": bendras nuskaitymo patikimumas procentais 0-100 (sveikasis skaičius)
    - "paaiskinimas": labai trumpas paaiškinimas lietuviškai
    Jei skaičiaus nėra, įrašyk 0.
    """
    nuotraukos_dalis = types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg")
    return vykdyti_per_grandine(raktas, pagrindinis_modelis, [nuotraukos_dalis, uzklausa])


def isskaidyti_uzrasa_di(
    tekstas: str,
    data_str: str,
    objektas_pav: str,
    raktas: str,
    pagrindinis_modelis: str,
) -> tuple[dict, str]:
    darbu_sarasas = ", ".join([k for k in DARBU_KLASIFIKATORIUS if "Kitas" not in k])
    uzklausa = f"""
    Esi kelių darbų vadovo asistentas. Iš laisvo dienos užrašo išskaidyk atliktus darbus ir sunaudotas medžiagas nurašymams.
    Numatyta data: {data_str}
    Numatytas objektas: {objektas_pav}
    Rekomenduojami darbų pavadinimai (naudok artimiausią, jei tinka): {darbu_sarasas}.

    Darbų vadovo užrašas:
    \"\"\"{tekstas}\"\"\"

    Grąžink TIK JSON objektą su dviem sąrašais:
    {{
      "darbai": [
        {{
          "darbas": "darbo pavadinimas",
          "kiekis": 0.0,
          "mato_vnt": "m / m² / vnt. / t",
          "darbuotoju_sk": 0,
          "prastova": "NE arba Buvo",
          "pastabos": "trumpa pastaba arba prastovos priežastis"
        }}
      ],
      "medziagos": [
        {{
          "medziaga": "medžiagos pavadinimas",
          "kiekis": 0.0,
          "mato_vnt": "m³ / t / vnt. / m / m² / kg",
          "pastabos": "trumpa pastaba"
        }}
      ]
    }}
    Jei tekste paminėtos tik darbų apimtys be medžiagų, "medziagos" grąžink tuščią [].
    """
    return vykdyti_per_grandine(raktas, pagrindinis_modelis, [uzklausa])


# --- Excel 6 lapų generavimas su gyvomis =SUM() formulėmis ---
def sugeneruoti_excel(
    df_cekiai: pd.DataFrame,
    df_darbai: pd.DataFrame,
    df_medziagos_bendra: pd.DataFrame,
    objektas_pav: str,
    vadovas_pav: str,
    dienos_planas_t: float,
    prastovos_ikainis: float,
    asfalt_kaina: float,
    storis_cm: float,
    tankis: float,
) -> bytes:
    buferis = io.BytesIO()
    eksporto_df = df_cekiai.copy() if not df_cekiai.empty else pd.DataFrame(columns=STULPELIAI)
    for col in ("Tara (t)", "Bruto (t)", "Neto (t)"):
        if col in eksporto_df.columns:
            eksporto_df[col] = pd.to_numeric(eksporto_df[col], errors="coerce").fillna(0.0).round(3)
    if "Prastova (min)" in eksporto_df.columns:
        eksporto_df["Prastova (min)"] = pd.to_numeric(eksporto_df["Prastova (min)"], errors="coerce").fillna(0).astype(int)

    n_rows = len(eksporto_df)

    with pd.ExcelWriter(buferis, engine="openpyxl") as writer:
        # 1 lapas: Važtaraščiai
        eksporto_df.to_excel(writer, index=False, sheet_name="Vaztarasciai")
        ws1 = writer.sheets["Vaztarasciai"]
        sum_row_1 = n_rows + 2
        if n_rows > 0:
            ws1.cell(row=sum_row_1, column=1, value="VISO:")
            for idx_col, col_name in enumerate(eksporto_df.columns, start=1):
                col_ltr = get_column_letter(idx_col)
                if col_name in ("Tara (t)", "Bruto (t)", "Neto (t)", "Prastova (min)"):
                    ws1.cell(row=sum_row_1, column=idx_col, value=f"=SUM({col_ltr}2:{col_ltr}{n_rows + 1})")

        # 2 lapas: Dienos darbai (užrašų knygutė)
        darb_df = df_darbai.copy() if not df_darbai.empty else pd.DataFrame(columns=DARBU_STULPELIAI)
        if "Kiekis" in darb_df.columns:
            darb_df["Kiekis"] = pd.to_numeric(darb_df["Kiekis"], errors="coerce").fillna(0.0).round(2)
        darb_df.to_excel(writer, index=False, sheet_name="Dienos_darbai")

        # 3 lapas: Medžiagų nurašymas (detalus + suvestinė)
        medz_df = df_medziagos_bendra.copy() if not df_medziagos_bendra.empty else pd.DataFrame(columns=MEDZIAGU_STULPELIAI)
        if "Kiekis" in medz_df.columns:
            medz_df["Kiekis"] = pd.to_numeric(medz_df["Kiekis"], errors="coerce").fillna(0.0).round(3)
        medz_df.to_excel(writer, index=False, sheet_name="Medziagu_nurasymas")

        # 4 lapas: Pagal mišinį
        if not eksporto_df.empty and "Mišinys" in eksporto_df.columns:
            pagal_misini = (
                eksporto_df.groupby("Mišinys", dropna=False)["Neto (t)"]
                .agg(Reisų_skaičius="count", Viso_tonų="sum")
                .reset_index()
            )
            pagal_misini["Dalis (%)"] = (
                (pagal_misini["Viso_tonų"] / pagal_misini["Viso_tonų"].sum() * 100).round(1)
                if pagal_misini["Viso_tonų"].sum() > 0
                else 0.0
            )
        else:
            pagal_misini = pd.DataFrame(columns=["Mišinys", "Reisų_skaičius", "Viso_tonų", "Dalis (%)"])
        pagal_misini.to_excel(writer, index=False, sheet_name="Pagal_misini")

        # 5 lapas: Pagal transportą
        if not eksporto_df.empty and "Auto Nr." in eksporto_df.columns:
            grup_stulpeliai = ["Auto Nr."] + (["Vežėjas"] if "Vežėjas" in eksporto_df.columns else [])
            pagal_auto = (
                eksporto_df.groupby(grup_stulpeliai, dropna=False)
                .agg(
                    Reisų_skaičius=("Neto (t)", "count"),
                    Viso_tonų=("Neto (t)", "sum"),
                    Prastova_min=("Prastova (min)", "sum"),
                )
                .reset_index()
                .sort_values(by="Viso_tonų", ascending=False)
            )
            pagal_auto["Prastova_val"] = (pagal_auto["Prastova_min"] / 60.0).round(2)
            pagal_auto["Prastovos_kaina_EUR"] = (pagal_auto["Prastova_val"] * prastovos_ikainis).round(2)
        else:
            pagal_auto = pd.DataFrame(columns=["Auto Nr.", "Vežėjas", "Reisų_skaičius", "Viso_tonų", "Prastova_min", "Prastova_val", "Prastovos_kaina_EUR"])
        pagal_auto.to_excel(writer, index=False, sheet_name="Pagal_transporta")

        # 6 lapas: Inžinerinė suvestinė
        viso_neto = float(eksporto_df["Neto (t)"].sum()) if not eksporto_df.empty else 0.0
        viso_prastova_min = int(eksporto_df["Prastova (min)"].sum()) if not eksporto_df.empty else 0
        viso_prastova_val = round(viso_prastova_min / 60.0, 2)
        teorinis_plotas = (viso_neto / tankis) / (storis_cm / 100.0) if (tankis > 0 and storis_cm > 0) else 0.0
        suvestine_rows = [
            ("Darbų vadovas", vadovas_pav or "Nenurodytas"),
            ("Pagrindinis objektas", objektas_pav or "Nenurodytas"),
            ("Ataskaitos sugeneravimo laikas", datetime.now().strftime("%Y-%m-%d %H:%M")),
            ("Asfalto reisų skaičius (vnt.)", n_rows),
            ("Viso atvežta asfalto, Neto (t)", round(viso_neto, 3)),
            ("Dienos asfalto planas (t)", round(dienos_planas_t, 2)),
            ("Plano vykdymas (%)", round(viso_neto / dienos_planas_t * 100, 1) if dienos_planas_t > 0 else "Neįvestas"),
            ("Orientacinė asfalto vertė (€)", round(viso_neto * asfalt_kaina, 2)),
            ("Projektinis sluoksnio storis (cm)", storis_cm),
            ("Teorinis padengiamas plotas (m²)", round(teorinis_plotas, 1)),
            ("Asfalto transporto prastovos (val.)", viso_prastova_val),
            ("Orientaciniai prastovų nuostoliai (€)", round(viso_prastova_val * prastovos_ikainis, 2)),
            ("Užfiksuota darbų eilučių knygutėje (vnt.)", len(darb_df)),
            ("Medžiagų nurašymo eilučių iš viso (vnt.)", len(medz_df)),
        ]
        pd.DataFrame(suvestine_rows, columns=["Rodiklis", "Reikšmė"]).to_excel(
            writer, index=False, sheet_name="Inzinerine_suvestine"
        )

        # --- Profesionalus apipavidalinimas ---
        hdr_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
        hdr_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        sum_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
        sum_font = Font(name="Calibri", size=10, bold=True, color="1E293B")
        zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
        body_font = Font(name="Calibri", size=10, color="1F2937")
        thin_side = Side(style="thin", color="CBD5E1")
        border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

        for lapo_pav, ws in writer.sheets.items():
            ws.freeze_panes = "A2"
            if ws.max_row > 1:
                ws.auto_filter.ref = f"A1:{get_column_letter(ws.max_column)}{ws.max_row}"

            for r_idx in range(1, ws.max_row + 1):
                is_hdr = r_idx == 1
                is_sum = lapo_pav == "Vaztarasciai" and n_rows > 0 and r_idx == sum_row_1
                for c_idx in range(1, ws.max_column + 1):
                    cell = ws.cell(row=r_idx, column=c_idx)
                    cell.border = border
                    if is_hdr:
                        cell.fill = hdr_fill
                        cell.font = hdr_font
                        cell.alignment = Alignment(horizontal="center", vertical="center")
                    elif is_sum:
                        cell.fill = sum_fill
                        cell.font = sum_font
                        if isinstance(cell.value, str) and cell.value.startswith("=SUM"):
                            cell.number_format = "0.00"
                    else:
                        cell.font = body_font
                        if r_idx % 2 == 1:
                            cell.fill = zebra_fill
                        if isinstance(cell.value, float):
                            cell.number_format = "0.00"

            for col in ws.columns:
                max_ilgis = max(len(str(cell.value or "")) for cell in col)
                ws.column_dimensions[col[0].column_letter].width = min(max(max_ilgis + 4, 12), 44)

    return buferis.getvalue()


def paruosti_1630_ataskaita(df_darbai: pd.DataFrame, vadovas_pav: str, pasirinkta_data: str = "") -> str:
    """Paruošia tvarkingą dienos darbų suvestinę perkėlimui į 16:30 įmonės formą ar el. laišką."""
    if df_darbai.empty:
        return "Darbų knygutėje įrašų dar nėra."

    d = df_darbai.copy()
    if pasirinkta_data and pasirinkta_data != "Visos datos":
        d = d[d["Data"].astype(str) == pasirinkta_data]
    if d.empty:
        return "Pasirinktai datai darbų įrašų nerasta."

    blokai = []
    for (dat, obj), grp in d.groupby(["Data", "Objektas"], sort=True):
        eil = [
            f"📋 DIENOS DARBŲ ATASKAITA (iki 16:30)",
            f"📅 Data: {dat}",
            f"📍 Objektas: {obj}",
            f"👷 Darbų vadovas: {vadovas_pav or '[Įrašyti vardą, pavardę]'}",
            "🛠️ Atlikti darbai:",
        ]
        prastovu_priezastys = []
        for idx, (_, r) in enumerate(grp.iterrows(), start=1):
            kiek = float(pd.to_numeric(r["Kiekis"], errors="coerce") or 0)
            darbuot = int(pd.to_numeric(r["Darbuotojų sk."], errors="coerce") or 0)
            eil.append(f"   {idx}. {r['Darbas']} — {kiek:g} {r['Mato vnt.']} (darbuotojų: {darbuot})")
            if str(r.get("Prastova", "NE")).strip().lower() == "buvo":
                prastovu_priezastys.append(str(r.get("Prastovos priežastis / Pastabos", "")).strip() or "Nenurodyta priežastis")
        if prastovu_priezastys:
            eil.append(f"⏱️ Prastovos: Buvo — {'; '.join(prastovu_priezastys)}")
        else:
            eil.append("✅ Prastovos: NE")
        blokai.append("\n".join(eil))

    return "\n\n" + ("\n" + "-" * 42 + "\n").join(blokai)


def paruosti_zinutes_suvestine(
    df_cekiai: pd.DataFrame,
    df_darbai: pd.DataFrame,
    df_medz_bendra: pd.DataFrame,
    objektas_pav: str,
    vadovas_pav: str,
    dienos_planas_t: float,
    prastovos_ikainis: float,
    plotas_m2: float,
    storis_cm: float,
) -> str:
    eilutes = [f"🛣️ PAMAINOS SUVESTINĖ | {datetime.now().strftime('%Y-%m-%d')}"]
    if vadovas_pav:
        eilutes.append(f"👷 Darbų vadovas: {vadovas_pav}")
    if objektas_pav:
        eilutes.append(f"📍 Objektas: {objektas_pav}")

    if not df_cekiai.empty:
        neto = pd.to_numeric(df_cekiai["Neto (t)"], errors="coerce").fillna(0)
        viso_t = float(neto.sum())
        reisai = len(df_cekiai)
        prastova_min = int(pd.to_numeric(df_cekiai["Prastova (min)"], errors="coerce").fillna(0).sum())
        prastova_val = prastova_min / 60.0
        eilutes.append(f"📦 Asfaltas: {viso_t:.2f} t ({reisai} reisai, vid. {viso_t / reisai if reisai else 0:.2f} t/reisas)")
        if dienos_planas_t > 0:
            eilutes.append(f"🎯 Dienos planas: {viso_t:.2f} / {dienos_planas_t:.2f} t ({viso_t / dienos_planas_t * 100:.1f} %)")
        eilutes.append(f"📐 Teorinis plotas ({storis_cm:.1f} cm sluoksniui): ~{plotas_m2:,.0f} m²".replace(",", " "))
        if prastova_min > 0:
            eilutes.append(f"⏱️ Transporto prastovos: {prastova_val:.2f} val. (~{prastova_val * prastovos_ikainis:.0f} €)")

    if not df_darbai.empty:
        eilutes.append("🏗️ Atlikti darbai (knygutė):")
        tmp_d = df_darbai.copy()
        tmp_d["Kiekis"] = pd.to_numeric(tmp_d["Kiekis"], errors="coerce").fillna(0)
        for (darb, vnt), grp in tmp_d.groupby(["Darbas", "Mato vnt."]):
            eilutes.append(f"   • {darb}: {grp['Kiekis'].sum():g} {vnt}")

    if not df_medz_bendra.empty:
        eilutes.append("🧾 Medžiagos nurašymui (suvestinė):")
        tmp_m = df_medz_bendra.copy()
        tmp_m["Kiekis"] = pd.to_numeric(tmp_m["Kiekis"], errors="coerce").fillna(0)
        for (medz, vnt), grp in tmp_m.groupby(["Medžiaga", "Mato vnt."]):
            eilutes.append(f"   • {medz}: {grp['Kiekis'].sum():.2f} {vnt}")

    return "\n".join(eilutes)


# ==============================================================================
# ŠONINĖ JUOSTA (SIDEBAR) — PRITAIKOMA BET KURIAM MIESTUI IR VADOVUI
# ==============================================================================
with st.sidebar:
    st.header("⚙️ Profilis ir objektai")
    darbu_vadovas = st.text_input("Darbų vadovas", placeholder="Vardas Pavardė")
    padalinys = st.text_input("Miestas / Padalinys", placeholder="Pvz., Kauno / Vilniaus / Šiaulių padalinys")

    with st.expander("📍 Mano objektų sąrašas (redaguojamas)"):
        st.caption("Įrašyk savo miesto gatves ar objektus (po vieną eilutėje) – jie iškart atsiras pasirinkimuose.")
        st.session_state.objektu_tekstas = st.text_area(
            "Objektai",
            value=st.session_state.objektu_tekstas,
            height=135,
            label_visibility="collapsed",
        )

    objektu_sarasas = gauti_objektu_sarasa()
    objektas_pasirinktas = st.selectbox(
        "Aktyvus objektas (asfalto suvestinei)",
        options=["— Nenurodytas —"] + objektu_sarasas + ["➕ Įvesti kitą..."],
    )
    if objektas_pasirinktas == "➕ Įvesti kitą...":
        objektas = st.text_input("Įvesk objekto pavadinimą", placeholder="Pvz., Pagrindinė g. (ruožas 1)")
    elif objektas_pasirinktas == "— Nenurodytas —":
        objektas = ""
    else:
        objektas = objektas_pasirinktas

    dienos_planas = st.number_input("Dienos asfalto planas (t)", min_value=0.0, value=0.0, step=10.0)

    with st.expander("💶 Ekonominiai ir logistikos parametrai"):
        prastovos_ikainis = st.number_input("Prastovos įkainis (€/val.)", min_value=0.0, value=45.0, step=5.0)
        asfalto_kaina = st.number_input("Asfalto kaina (€/t)", min_value=0.0, value=90.0, step=5.0)
        klotuvo_tarpo_riba = st.number_input("Tiekimo spragos riba (min.)", min_value=10, max_value=180, value=40, step=5)

    with st.expander("📂 Pratęsti pamainą / atkurti knygutę (.xlsx)"):
        st.caption("Įkelk anksčiau atsisiųstą Excel failą – atkurs tiek asfalto čekius, tiek užrašų knygutės darbus ir medžiagas.")
        excel_failas = st.file_uploader(
            "Pasirink .xlsx suvestinę",
            type=["xlsx"],
            key="excel_pamainos_tesimas",
        )
        if excel_failas is not None:
            if st.button("📥 Užkrauti iš Excel", use_container_width=True):
                try:
                    p_cek, pr_cek, p_darb, p_medz = ikelti_is_excel(excel_failas)
                    st.session_state.pranesimas = (
                        f"Atkurta iš Excel: čekiai +{p_cek} (dublikatų: {pr_cek}), "
                        f"darbai +{p_darb}, medžiagos +{p_medz}."
                    )
                    st.rerun()
                except Exception as e:
                    st.error(f"Nepavyko perskaityti Excel failo: {e}")

    bdar_rezimas = st.toggle(
        "🔒 BDAR / Viešos demonstracijos režimas",
        value=False,
        help="Uždengia valstybinių numerių skaitmenis lentelėje ir eksporte.",
    )

    api_key = ""
    try:
        api_key = st.secrets["GEMINI_API_KEY"]
    except Exception:
        pass

    if not api_key:
        st.divider()
        api_key = st.text_input(
            "Gemini API raktas",
            type="password",
            help="Įvesk raktą arba išsaugok jį Streamlit Secrets nustatymuose.",
        )

    with st.expander("🛠️ DI modelio nustatymai"):
        modelio_pav = st.text_input("Pagrindinis DI modelis", value="gemini-3.5-flash-lite").strip()
        st.caption("Atsarginė grandinė: 3.5-flash-lite → 3.1-flash-lite → 3.7-flash → 3.6-flash → 3.8-flash.")

    st.divider()
    st.markdown(
        "**🎓 Semestro projektas (LIKTECH):**\n"
        "- **Dalykas:** P176B041 Dirbtinis intelektas\n"
        "- **Dėstytojas:** doc. dr. L. Kairiūkštis\n"
        + (f"- **Padalinys:** {padalinys}\n" if padalinys else "")
    )

if st.session_state.pranesimas:
    st.success(st.session_state.pranesimas)
    st.session_state.pranesimas = ""


# ==============================================================================
# 5 PAGRINDINIAI SKIRTUKAI
# ==============================================================================
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "📋 Asfalto čekiai (DI)",
    "📒 Darbų knygutė ir nurašymai",
    "📊 Logistika ir kontrolė",
    "💬 16:30 ataskaita ir Excel",
    "🎓 Techninė analizė",
])

aktivus_df = pd.DataFrame(st.session_state.duomenys) if st.session_state.duomenys else pd.DataFrame(columns=STULPELIAI)
darbai_df = pd.DataFrame(st.session_state.darbai_knygute) if st.session_state.darbai_knygute else pd.DataFrame(columns=DARBU_STULPELIAI)
medz_knyg_df = pd.DataFrame(st.session_state.medziagos_knygute) if st.session_state.medziagos_knygute else pd.DataFrame(columns=MEDZIAGU_STULPELIAI)


# ==============================================================================
# TAB 1: ASFALTO ČEKIŲ NUSKAITYMAS IR SUVESTINĖ
# ==============================================================================
with tab1:
    failai = st.file_uploader(
        "Pasirink svėrimo čekių nuotraukas iš galerijos arba kompiuterio",
        type=["jpg", "jpeg", "png"],
        accept_multiple_files=True,
    )

    r_col1, r_col2 = st.columns([1.45, 1])
    with r_col1:
        vaizdo_rezimo_etikete = st.radio(
            "Vaizdo paruošimo režimas (Pillow)",
            options=[
                "Standartinis (1800 px)",
                "🔍 Blankaus / peršviesto čekio (2000 px + kontrastas)",
                "📡 Taupaus interneto (1150 px, ~85 KB)",
            ],
            horizontal=True,
        )
    with r_col2:
        naudoti_kamera = st.toggle("📷 Fotografuoti čekį tiesiogiai kamera")

    if "Blankaus" in vaizdo_rezimo_etikete:
        vaizdo_rezimas = "blankus"
    elif "Taupaus" in vaizdo_rezimo_etikete:
        vaizdo_rezimas = "taupus"
    else:
        vaizdo_rezimas = "standartinis"

    kameros_nuotrauka = st.camera_input("Nufotografuok svėrimo čekį") if naudoti_kamera else None

    visi_ikelti = list(failai) if failai else []
    if kameros_nuotrauka is not None:
        visi_ikelti.append(kameros_nuotrauka)

    if visi_ikelti:
        antra = (
            f"🖼️ Peržiūrėti įkeltas nuotraukas ({len(visi_ikelti)} vnt.) – palyginimas PRIEŠ ir PO filtro"
            if vaizdo_rezimas == "blankus"
            else f"🖼️ Peržiūrėti įkeltas nuotraukas ({len(visi_ikelti)} vnt.)"
        )
        with st.expander(antra):
            if vaizdo_rezimas == "blankus":
                for f in visi_ikelti:
                    orig_img, proc_img = apdoroti_paveiksleli(f, vaizdo_rezimas="blankus")
                    p1, p2 = st.columns(2)
                    p1.image(orig_img, caption=f"{f.name} — Originalas", use_container_width=True)
                    p2.image(proc_img, caption=f"{f.name} — Po blankaus čekio filtro", use_container_width=True)
            else:
                stulpeliai = st.columns(min(len(visi_ikelti), 4))
                for idx, f in enumerate(visi_ikelti):
                    _, proc_img = apdoroti_paveiksleli(f, vaizdo_rezimas=vaizdo_rezimas)
                    stulpeliai[idx % 4].image(proc_img, caption=f.name, use_container_width=True)

    c1, c2, c3, c4 = st.columns([2.0, 1.3, 1.4, 0.9])
    with c1:
        paleisti = st.button("🚀 Nuskaityti naujus čekius", type="primary", use_container_width=True)
    with c2:
        if st.button("🧪 Demo: 3 čekiai", use_container_width=True, help="Užkrauna 3 nuasmenintus testinius čekius (66,04 t)"):
            ikelti_demo_realus()
            st.rerun()
    with c3:
        if st.button("🏗️ Demo: Pilna pamaina", use_container_width=True, help="Užkrauna 7 reisus su 2 mišiniais, spragomis ir svorio įspėjimu"):
            ikelti_demo_pamaina()
            st.rerun()
    with c4:
        if st.button("🗑️ Išvalyti", use_container_width=True):
            st.session_state.duomenys = []
            st.session_state.apdoroti_failai = set()
            st.session_state.telemetrija = []
            st.session_state.editor_versija += 1
            st.rerun()

    if paleisti:
        if not api_key:
            st.error("Trūksta Gemini API rakto. Įvesk jį šoninėje juostoje arba naudok Demo mygtukus.")
        elif not visi_ikelti:
            st.warning("Pirmiausia įkelk bent vieną čekio nuotrauką arba paspausk vieną iš Demo mygtukų.")
        else:
            nauji_failai = [f for f in visi_ikelti if f.name not in st.session_state.apdoroti_failai]
            if not nauji_failai:
                st.info("Visi šie failai jau nuskaityti.")
            else:
                progresas = st.progress(0, text="Pradedamas nuskaitymas...")
                sekmingi = 0
                bendras_startas = time.time()

                for i, failas in enumerate(nauji_failai):
                    progresas.progress(
                        i / len(nauji_failai),
                        text=f"Skaitomas čekis: {failas.name} ({i + 1}/{len(nauji_failai)})...",
                    )
                    try:
                        t0 = time.time()
                        img_bytes, dydis_kb = paruosti_nuotrauka(failas, vaizdo_rezimas=vaizdo_rezimas)
                        d, naudotas_modelis = nuskaityti_ceki(img_bytes, api_key, modelio_pav, vaizdo_rezimas=vaizdo_rezimas)
                        trukme_vnt = round(time.time() - t0, 2)

                        bruto = round(float(d.get("bruto_t") or 0.0), 3)
                        tara = round(float(d.get("tara_t") or 0.0), 3)
                        neto = round(float(d.get("neto_t") or 0.0), 3)
                        nr = str(d.get("vaztarastis_nr") or "").strip()
                        data_s = normalizuoti_data(str(d.get("data") or ""))
                        laikas = str(d.get("laikas") or "").strip()
                        auto = str(d.get("auto_nr") or "").strip().upper()
                        vezejas = str(d.get("vezejas") or "").strip()
                        vieta = str(d.get("iskrovimo_vieta") or "").strip() or objektas
                        misinys = str(d.get("misinys") or "").strip()
                        pastabos = str(d.get("pastabos") or "").strip()
                        prastova_min = skaiciuoti_prastova_min(pastabos, d.get("prastova_min"))
                        pasitikejimas = int(d.get("pasitikejimas") or 95)
                        paaiskinimas = str(d.get("paaiskinimas") or "Nuskaityta sėkmingai").strip()

                        dublikatas = any(
                            (nr and e["Svėrimo Nr."] == nr)
                            or (
                                data_s
                                and laikas
                                and auto
                                and e["Data"] == data_s
                                and e["Laikas"] == laikas
                                and e["Auto Nr."] == auto
                            )
                            for e in st.session_state.duomenys
                        )
                        patikra = ivertinti_eilutes_patikra(bruto, tara, neto, pastabos, dublikatas, pasitikejimas)

                        st.session_state.duomenys.append({
                            "Failas": failas.name,
                            "Svėrimo Nr.": nr,
                            "Data": data_s,
                            "Laikas": laikas,
                            "Auto Nr.": auto,
                            "Vežėjas": vezejas,
                            "Objektas": vieta,
                            "Mišinys": misinys,
                            "Tara (t)": tara,
                            "Bruto (t)": bruto,
                            "Neto (t)": neto,
                            "Prastova (min)": prastova_min,
                            "Prastova / Pastabos": pastabos,
                            "DI tikimybė (%)": pasitikejimas,
                            "Patikra": patikra,
                        })
                        st.session_state.telemetrija.append({
                            "Failas": failas.name,
                            "Modelis": naudotas_modelis,
                            "Trukmė (s)": trukme_vnt,
                            "Dydis (KB)": dydis_kb,
                            "Režimas": vaizdo_rezimas.capitalize(),
                            "DI tikimybė (%)": pasitikejimas,
                            "Pastaba (XAI)": paaiskinimas,
                        })
                        st.session_state.apdoroti_failai.add(failas.name)
                        sekmingi += 1
                    except Exception as klaida:
                        st.error(f"Nepavyko nuskaityti failo {failas.name}: {klaida}")

                    progresas.progress((i + 1) / len(nauji_failai))

                progresas.empty()
                st.session_state.editor_versija += 1
                trukme = round(time.time() - bendras_startas, 1)
                if sekmingi > 0:
                    st.success(f"Sėkmingai nuskaityta čekių: {sekmingi} iš {len(nauji_failai)} (per {trukme} s)")

    st.markdown('<hr class="road-divider">', unsafe_allow_html=True)

    if st.session_state.duomenys:
        df_baze = pd.DataFrame(st.session_state.duomenys)
        if bdar_rezimas:
            df_baze = anonimizuoti_duomenis(df_baze)
            st.caption("🔒 Įjungtas BDAR / viešos demonstracijos režimas: valstybiniai numeriai iš dalies uždengti.")

        f1, f2, f3 = st.columns([1.2, 1.2, 1.2])
        with f1:
            filtras_busena = st.selectbox(
                "Filtruoti pagal būseną",
                ["Visi įrašai", "⚠️ Tik su klaidomis / įspėjimais", "📝 Tik su prastovomis"],
            )
        with f2:
            vezejai_list = ["Visi vežėjai"] + sorted([v for v in df_baze["Vežėjas"].astype(str).unique() if v.strip()])
            filtras_vezejas = st.selectbox("Filtruoti pagal vežėją", vezejai_list)
        with f3:
            misiniai_list = ["Visi mišiniai"] + sorted([m for m in df_baze["Mišinys"].astype(str).unique() if m.strip()])
            filtras_misinys = st.selectbox("Filtruoti pagal mišinį", misiniai_list)

        rodyti_df = df_baze.copy()
        if filtras_busena == "⚠️ Tik su klaidomis / įspėjimais":
            rodyti_df = rodyti_df[rodyti_df["Patikra"].astype(str).str.contains("⚠️|🔁|🔎", regex=True)]
        elif filtras_busena == "📝 Tik su prastovomis":
            rodyti_df = rodyti_df[rodyti_df["Prastova / Pastabos"].astype(str).str.strip().ne("")]
        if filtras_vezejas != "Visi vežėjai":
            rodyti_df = rodyti_df[rodyti_df["Vežėjas"] == filtras_vezejas]
        if filtras_misinys != "Visi mišiniai":
            rodyti_df = rodyti_df[rodyti_df["Mišinys"] == filtras_misinys]

        st.subheader("Dienos asfalto suvestinė (duomenis galima koreguoti tiesiogiai)")
        if filtras_busena == "Visi įrašai" and filtras_vezejas == "Visi vežėjai" and filtras_misinys == "Visi mišiniai":
            redaguota_df = st.data_editor(
                rodyti_df,
                key=f"editor_{st.session_state.editor_versija}_{bdar_rezimas}",
                num_rows="dynamic",
                use_container_width=True,
                column_config={
                    "Tara (t)": st.column_config.NumberColumn(format="%.2f t"),
                    "Bruto (t)": st.column_config.NumberColumn(format="%.2f t"),
                    "Neto (t)": st.column_config.NumberColumn(format="%.2f t"),
                    "Prastova (min)": st.column_config.NumberColumn(format="%d min"),
                    "DI tikimybė (%)": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d %%"),
                    "Prastova / Pastabos": st.column_config.TextColumn(width="large"),
                },
            )
            aktivus_df = redaguota_df.copy()
        else:
            st.info("Rodoma išfiltruota lentelė (redagavimas aktyvus pasirinkus „Visi įrašai“).")
            st.dataframe(rodyti_df, use_container_width=True, hide_index=True)
            aktivus_df = df_baze.copy()

        neto_serija = pd.to_numeric(aktivus_df["Neto (t)"], errors="coerce").fillna(0)
        prastova_serija = pd.to_numeric(aktivus_df["Prastova (min)"], errors="coerce").fillna(0)
        viso_neto = float(neto_serija.sum())
        reisu_sk = len(aktivus_df)
        vidutinis = viso_neto / reisu_sk if reisu_sk > 0 else 0.0
        viso_prastova_min = int(prastova_serija.sum())
        viso_prastova_val = viso_prastova_min / 60.0
        prastovu_kaina = viso_prastova_val * prastovos_ikainis
        klaidu_sk = int(aktivus_df["Patikra"].astype(str).str.contains("⚠️|🔁", regex=True).sum())

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Viso atvežta (Neto)", f"{viso_neto:.2f} t", f"~{viso_neto * asfalto_kaina:,.0f} €".replace(",", " "))
        m2.metric("Reisų skaičius", f"{reisu_sk} vnt.", f"Vid. {vidutinis:.2f} t")
        m3.metric("Prastovų trukmė", f"{viso_prastova_val:.2f} val.", f"{viso_prastova_min} min.")
        m4.metric("Prastovų nuostolis", f"{prastovu_kaina:,.0f} €".replace(",", " "), f"po {prastovos_ikainis:.0f} €/val.")
        if dienos_planas > 0:
            likutis = dienos_planas - viso_neto
            m5.metric("Likutis iki plano", f"{likutis:.2f} t", f"{min(viso_neto / dienos_planas * 100, 999):.1f} %")
        else:
            m5.metric("Patikros įspėjimai", f"{klaidu_sk} vnt.", "Visi OK" if klaidu_sk == 0 else "Reikia patikros")

        if dienos_planas > 0:
            procentai = min(max(viso_neto / dienos_planas, 0.0), 1.0)
            st.progress(procentai, text=f"Dienos plano vykdymas: {viso_neto:.2f} t iš {dienos_planas:.2f} t ({viso_neto / dienos_planas * 100:.1f} %)")

        if klaidu_sk > 0:
            st.warning(f"⚠️ Rasta įrašų su svorio neatitikimu arba dublikatu ({klaidu_sk} vnt.). Pataisyk juos tiesiogiai lentelėje.")

        if "Mišinys" in aktivus_df.columns and aktivus_df["Mišinys"].astype(str).str.strip().any():
            st.subheader("Suvestinė pagal asfalto mišinio markę")
            temp_df = aktivus_df.copy()
            temp_df["Neto (t)"] = neto_serija
            pagal_misini = (
                temp_df.groupby("Mišinys", dropna=False)["Neto (t)"]
                .agg(Reisai="count", Viso_tonų="sum")
                .reset_index()
            )
            pagal_misini["Dalis (%)"] = (pagal_misini["Viso_tonų"] / viso_neto * 100).round(1) if viso_neto > 0 else 0.0
            pagal_misini["Vertė (€)"] = (pagal_misini["Viso_tonų"] * asfalto_kaina).round(0)
            st.dataframe(
                pagal_misini,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Viso_tonų": st.column_config.NumberColumn(format="%.2f t"),
                    "Dalis (%)": st.column_config.NumberColumn(format="%.1f %%"),
                    "Vertė (€)": st.column_config.NumberColumn(format="%.0f €"),
                },
            )
    else:
        st.info("Įkelk čekių nuotraukas viršuje, atkurk pamainą iš `.xlsx` kairėje arba paspausk **🧪 Demo: 3 čekiai** / **🏗️ Demo: Pilna pamaina**.")


# ==============================================================================
# TAB 2: DARBŲ UŽRAŠŲ KNYGUTĖ IR MEDŽIAGŲ NURAŠYMAI
# ==============================================================================
with tab2:
    top_k1, top_k2, top_k3 = st.columns([2.2, 1.1, 0.9])
    with top_k1:
        st.subheader("📒 Darbų vadovo užrašų knygutė")
        st.caption("Greitas dienos darbų ir medžiagų fiksavimas be ilgų formų — su automatiniu nurašymų perskaičiavimu ir 16:30 suvestine.")
    with top_k2:
        if st.button("🧪 Demo knygutė", use_container_width=True, help="Užkrauna kelių dienų nuasmenintą darbų ir medžiagų pavyzdį"):
            ikelti_demo_knygute()
            st.rerun()
    with top_k3:
        if st.button("🧹 Išvalyti knygutę", use_container_width=True):
            st.session_state.darbai_knygute = []
            st.session_state.medziagos_knygute = []
            st.session_state.knygutes_versija += 1
            st.rerun()

    # Dienos ir objekto antraštė (vieną kartą viršuje — kaip popieriniame bloknote)
    h1, h2, h3 = st.columns([1.0, 1.5, 1.5])
    with h1:
        knyg_data = st.date_input("📅 Data", value=date.today(), key="knyg_data_inp")
        knyg_data_str = knyg_data.isoformat()
    with h2:
        knyg_obj_pas = st.selectbox(
            "📍 Objektas (iš tavo sąrašo šoninėje juostoje)",
            options=objektu_sarasas + ["➕ Įvesti naują objektą..."],
            key="knyg_obj_sel",
        )
    with h3:
        if knyg_obj_pas == "➕ Įvesti naują objektą...":
            knyg_obj = st.text_input("Naujo objekto pavadinimas", placeholder="Pvz., Stoties g. remontas", key="knyg_obj_new").strip()
            if not knyg_obj:
                knyg_obj = "Nenurodytas objektas"
        else:
            knyg_obj = knyg_obj_pas
            st.text_input("Aktyvus objektas knygutėje", value=knyg_obj, disabled=True, key="knyg_obj_ro")

    # Redaguojamos medžiagų išeigos normos
    with st.expander("⚙️ Medžiagų išeigos normos automatiniam nurašymui (galima koreguoti)"):
        n1, n2, n3, n4, n5, n6 = st.columns(6)
        normos = {
            "kelio_borto_betonas": n1.number_input("Kelio bortui betono (m³/m)", min_value=0.01, max_value=0.20, value=0.060, step=0.005, format="%.3f"),
            "vejos_borto_betonas": n2.number_input("Vejos bortui betono (m³/m)", min_value=0.01, max_value=0.15, value=0.030, step=0.005, format="%.3f"),
            "frezavimo_gylis_cm": n3.number_input("Frezavimo gylis (cm)", min_value=1.0, max_value=20.0, value=5.0, step=0.5),
            "frezato_tankis": n4.number_input("Frezato tankis (t/m³)", min_value=1.5, max_value=2.5, value=2.20, step=0.05),
            "pralaidos_smelis": n5.number_input("Pralaidai smėlio (m³/m)", min_value=0.1, max_value=3.0, value=0.70, step=0.1),
            "pralaidos_geotekstile": n6.number_input("Pralaidai geotekst. (m²/m)", min_value=1.0, max_value=10.0, value=4.0, step=0.5),
            "emulsijos_norma": 0.40,
        }

    # --- Du greiti įvedimo būdai ---
    ivedimo_budas = st.radio(
        "Kaip nori užsirašyti į knygutę?",
        ["➕ Greitas rankinis įrašas (darbas + medžiagos)", "✍️ Laisvas užrašas / diktavimas balsu (išskaido DI)"],
        horizontal=True,
    )

    if "Laisvas užrašas" in ivedimo_budas:
        laisvas_tekstas = st.text_area(
            "Parašyk arba padiktuok telefono mikrofonu vienu sakiniu:",
            placeholder="Pvz.: Šiandien 4 vyrai sudėjo 42 m vejos bortų, nufrezavo 240 m2 asfalto, sunaudojom 2,5 m3 betono C16/20 ir 14 t skaldos 0/45, buvo 45 min prastova dėl ekskavatoriaus.",
            height=95,
        )
        b_di1, b_di2 = st.columns([1.6, 1.4])
        with b_di1:
            auto_normos_di = st.checkbox("⚡ Jei nenurodžiau medžiagų, pridėti pagal išeigos normas", value=True)
        with b_di2:
            spausti_di_uzrasa = st.button("✨ Išskaidyti užrašą į knygutę (DI)", type="primary", use_container_width=True)

        if spausti_di_uzrasa:
            if not api_key:
                st.error("Trūksta Gemini API rakto. Įvesk jį šoninėje juostoje arba naudok rankinį įvedimą / Demo knygutę.")
            elif not laisvas_tekstas.strip():
                st.warning("Įrašyk bent vieną sakinį apie dienos darbus.")
            else:
                with st.spinner("DI skaito tavo užrašą ir dėlioja į knygutę..."):
                    try:
                        t0 = time.time()
                        rez_di, naud_mod = isskaidyti_uzrasa_di(laisvas_tekstas, knyg_data_str, knyg_obj, api_key, modelio_pav)
                        pr_d = 0
                        pr_m = 0
                        di_medz = rez_di.get("medziagos") or []
                        for item in rez_di.get("darbai") or []:
                            darb_pav = str(item.get("darbas") or "").strip()
                            if not darb_pav:
                                continue
                            kiek = round(float(item.get("kiekis") or 0.0), 2)
                            vnt = str(item.get("mato_vnt") or DARBU_KLASIFIKATORIUS.get(darb_pav, "vnt.")).strip()
                            st.session_state.darbai_knygute.append({
                                "Data": knyg_data_str,
                                "Objektas": knyg_obj,
                                "Darbas": darb_pav,
                                "Kiekis": kiek,
                                "Mato vnt.": vnt,
                                "Darbuotojų sk.": int(item.get("darbuotoju_sk") or 0),
                                "Prastova": "Buvo" if str(item.get("prastova") or "").lower().startswith("b") else "NE",
                                "Prastovos priežastis / Pastabos": str(item.get("pastabos") or "").strip(),
                            })
                            pr_d += 1
                            if auto_normos_di and not di_medz:
                                for nm in apskaiciuoti_normatyvines_medziagas(knyg_data_str, knyg_obj, darb_pav, kiek, normos):
                                    st.session_state.medziagos_knygute.append(nm)
                                    pr_m += 1

                        for m_item in di_medz:
                            m_pav = str(m_item.get("medziaga") or "").strip()
                            if not m_pav:
                                continue
                            st.session_state.medziagos_knygute.append({
                                "Data": knyg_data_str,
                                "Objektas": knyg_obj,
                                "Medžiaga": m_pav,
                                "Kiekis": round(float(m_item.get("kiekis") or 0.0), 2),
                                "Mato vnt.": str(m_item.get("mato_vnt") or "vnt.").strip(),
                                "Šaltinis": "DI užrašas",
                                "Pastabos": str(m_item.get("pastabos") or "").strip(),
                            })
                            pr_m += 1

                        st.session_state.telemetrija.append({
                            "Failas": f"uzrasas_{knyg_data_str}",
                            "Modelis": naud_mod,
                            "Trukmė (s)": round(time.time() - t0, 2),
                            "Dydis (KB)": 1,
                            "Režimas": "Teksto DI",
                            "DI tikimybė (%)": 98,
                            "Pastaba (XAI)": f"Išskaidyta darbų: {pr_d}, medžiagų: {pr_m}",
                        })
                        st.session_state.knygutes_versija += 1
                        st.session_state.pranesimas = f"Į knygutę pridėta darbų: {pr_d}, medžiagų: {pr_m}."
                        st.rerun()
                    except Exception as e:
                        st.error(f"Nepavyko išskaidyti užrašo: {e}")
    else:
        col_d, col_m = st.columns(2)

        # Kairė kortelė: Greitas darbo pridėjimas
        with col_d:
            st.markdown("**🛠️ Pridėti atliktą darbą**")
            with st.form("forma_darbas", clear_on_submit=True):
                pasirinktas_darbas = st.selectbox("Darbo rūšis", list(DARBU_KLASIFIKATORIUS.keys()))
                kitas_darbas = st.text_input("Jei pasirinkai „Kitas darbas“ — įrašyk pavadinimą", placeholder="Pvz., Kelio ženklų montavimas")
                dc1, dc2, dc3 = st.columns([1.2, 0.9, 1.0])
                darbo_kiekis = dc1.number_input("Kiekis", min_value=0.0, value=0.0, step=1.0)
                darbo_vnt = dc2.text_input("Mato vnt.", value=DARBU_KLASIFIKATORIUS.get(pasirinktas_darbas, "vnt."))
                darbuotoju_sk = dc3.number_input("Darbuotojų sk.", min_value=0, max_value=50, value=3, step=1)
                dp1, dp2 = st.columns([0.8, 1.7])
                prastova_flag = dp1.selectbox("Prastova", ["NE", "Buvo"])
                darbo_pastaba = dp2.text_input("Prastovos priežastis / pastaba", placeholder="Pvz., PK 0+20–0+80 arba laukta technikos")
                prideti_normas = st.checkbox("⚡ Automatiškai priskaičiuoti normatyvines medžiagas nurašymui", value=True)
                submit_darbas = st.form_submit_button("➕ Įrašyti darbą į knygutę", type="primary", use_container_width=True)

            if submit_darbas:
                galutinis_darbas = kitas_darbas.strip() if "Kitas darbas" in pasirinktas_darbas and kitas_darbas.strip() else pasirinktas_darbas
                if darbo_kiekis <= 0:
                    st.warning("Įvesk didesnį nei 0 darbų kiekį.")
                else:
                    st.session_state.darbai_knygute.append({
                        "Data": knyg_data_str,
                        "Objektas": knyg_obj,
                        "Darbas": galutinis_darbas,
                        "Kiekis": round(float(darbo_kiekis), 2),
                        "Mato vnt.": darbo_vnt.strip() or DARBU_KLASIFIKATORIUS.get(pasirinktas_darbas, "vnt."),
                        "Darbuotojų sk.": int(darbuotoju_sk),
                        "Prastova": prastova_flag,
                        "Prastovos priežastis / Pastabos": darbo_pastaba.strip(),
                    })
                    auto_prideta = 0
                    if prideti_normas:
                        for nm in apskaiciuoti_normatyvines_medziagas(knyg_data_str, knyg_obj, galutinis_darbas, float(darbo_kiekis), normos):
                            st.session_state.medziagos_knygute.append(nm)
                            auto_prideta += 1
                    st.session_state.knygutes_versija += 1
                    pap = f" (+ automatiškai pridėta {auto_prideta} nurašymo eil.)" if auto_prideta else ""
                    st.session_state.pranesimas = f"Darbas „{galutinis_darbas}“ įrašytas į knygutę{pap}."
                    st.rerun()

        # Dešinė kortelė: Greitas faktinės medžiagos pridėjimas nurašymui
        with col_m:
            st.markdown("**🧱 Pridėti sunaudotą medžiagą (nurašymui)**")
            with st.form("forma_medziaga", clear_on_submit=True):
                pasirinkta_medz = st.selectbox("Medžiaga", list(MEDZIAGU_KATALOGAS.keys()))
                kita_medz = st.text_input("Jei pasirinkai „Kita medžiaga“ — įrašyk pavadinimą", placeholder="Pvz., Pralaidos galvutė Ø600")
                mc1, mc2 = st.columns([1.3, 1.0])
                medz_kiekis = mc1.number_input("Faktinis kiekis", min_value=0.0, value=0.0, step=0.5)
                medz_vnt = mc2.text_input("Mato vnt.", value=MEDZIAGU_KATALOGAS.get(pasirinkta_medz, "vnt."))
                medz_pastaba = st.text_input("Pastaba / važtaraščio Nr.", placeholder="Pvz., Bortų pamatui, čekis Nr. 142")
                st.caption("Asfalto mišinio tonos iš 1 skirtuko į nurašymo suvestinę įkrenta automatiškai.")
                submit_medz = st.form_submit_button("➕ Įrašyti medžiagą nurašymui", use_container_width=True)

            if submit_medz:
                galutine_medz = kita_medz.strip() if "Kita medžiaga" in pasirinkta_medz and kita_medz.strip() else pasirinkta_medz
                if medz_kiekis <= 0:
                    st.warning("Įvesk didesnį nei 0 medžiagos kiekį.")
                else:
                    st.session_state.medziagos_knygute.append({
                        "Data": knyg_data_str,
                        "Objektas": knyg_obj,
                        "Medžiaga": galutine_medz,
                        "Kiekis": round(float(medz_kiekis), 3),
                        "Mato vnt.": medz_vnt.strip() or MEDZIAGU_KATALOGAS.get(pasirinkta_medz, "vnt."),
                        "Šaltinis": "Knygutė",
                        "Pastabos": medz_pastaba.strip(),
                    })
                    st.session_state.knygutes_versija += 1
                    st.session_state.pranesimas = f"Medžiaga „{galutine_medz}“ pridėta nurašymui."
                    st.rerun()

    st.markdown('<hr class="road-divider">', unsafe_allow_html=True)

    # --- Pačios užrašų knygutės lentelės ir suvestinės pagal objektą ---
    visi_knyg_obj = sorted(
        set(
            [e["Objektas"] for e in st.session_state.darbai_knygute if e.get("Objektas")]
            + [e["Objektas"] for e in st.session_state.medziagos_knygute if e.get("Objektas")]
            + ([str(o) for o in aktivus_df["Objektas"].unique() if str(o).strip()] if not aktivus_df.empty else [])
        )
    )
    kf1, kf2 = st.columns([1.4, 1.0])
    with kf1:
        knyg_filtras_obj = st.selectbox("🔎 Filtruoti knygutę pagal objektą", ["Visi objektai"] + visi_knyg_obj)
    with kf2:
        visos_datos = sorted(
            set([e["Data"] for e in st.session_state.darbai_knygute if e.get("Data")] + [e["Data"] for e in st.session_state.medziagos_knygute if e.get("Data")]),
            reverse=True,
        )
        knyg_filtras_data = st.selectbox("📅 Filtruoti pagal datą", ["Visos datos"] + visos_datos)

    if st.session_state.darbai_knygute:
        st.subheader("📝 Atliktų darbų žurnalas (galima redaguoti / trinti eilutes)")
        d_raw = pd.DataFrame(st.session_state.darbai_knygute)
        d_rod = d_raw.copy()
        if knyg_filtras_obj != "Visi objektai":
            d_rod = d_rod[d_rod["Objektas"] == knyg_filtras_obj]
        if knyg_filtras_data != "Visos datos":
            d_rod = d_rod[d_rod["Data"] == knyg_filtras_data]

        if knyg_filtras_obj == "Visi objektai" and knyg_filtras_data == "Visos datos":
            darbai_df = st.data_editor(
                d_rod,
                key=f"darbai_ed_{st.session_state.knygutes_versija}",
                num_rows="dynamic",
                use_container_width=True,
                column_config={
                    "Kiekis": st.column_config.NumberColumn(format="%.2f"),
                    "Darbuotojų sk.": st.column_config.NumberColumn(format="%d"),
                    "Prastova": st.column_config.SelectboxColumn(options=["NE", "Buvo"]),
                },
            )
        else:
            st.dataframe(d_rod, use_container_width=True, hide_index=True)
            darbai_df = d_raw.copy()
    else:
        st.info("Darbų žurnalas tuščias. Pridėk pirmą įrašą viršuje arba paspausk **🧪 Demo knygutė**.")

    if st.session_state.medziagos_knygute:
        st.subheader("🧱 Užrašytos medžiagos nurašymui (redaguojamos)")
        m_raw = pd.DataFrame(st.session_state.medziagos_knygute)
        m_rod = m_raw.copy()
        if knyg_filtras_obj != "Visi objektai":
            m_rod = m_rod[m_rod["Objektas"] == knyg_filtras_obj]
        if knyg_filtras_data != "Visos datos":
            m_rod = m_rod[m_rod["Data"] == knyg_filtras_data]

        if knyg_filtras_obj == "Visi objektai" and knyg_filtras_data == "Visos datos":
            medz_knyg_df = st.data_editor(
                m_rod,
                key=f"medz_ed_{st.session_state.knygutes_versija}",
                num_rows="dynamic",
                use_container_width=True,
                column_config={"Kiekis": st.column_config.NumberColumn(format="%.2f")},
            )
        else:
            st.dataframe(m_rod, use_container_width=True, hide_index=True)
            medz_knyg_df = m_raw.copy()

    # Bendra nurašymų suvestinė (knygutė + 1 skirtuko asfalto čekiai)
    bendra_medz_df = sujungti_medziagas_nurasymui(aktivus_df, medz_knyg_df)
    if not bendra_medz_df.empty:
        st.subheader("🧾 Bendra medžiagų nurašymo suvestinė (su asfaltu iš čekių)")
        bm_rod = bendra_medz_df.copy()
        if knyg_filtras_obj != "Visi objektai":
            bm_rod = bm_rod[bm_rod["Objektas"] == knyg_filtras_obj]
        if knyg_filtras_data != "Visos datos":
            bm_rod = bm_rod[bm_rod["Data"] == knyg_filtras_data]

        if not bm_rod.empty:
            suvestine_nurasymui = (
                bm_rod.groupby(["Objektas", "Medžiaga", "Mato vnt."], as_index=False)["Kiekis"]
                .agg(Viso_kiekis="sum", Įrašų_sk="count")
                .sort_values(["Objektas", "Medžiaga"])
            )
            st.dataframe(
                suvestine_nurasymui,
                use_container_width=True,
                hide_index=True,
                column_config={"Viso_kiekis": st.column_config.NumberColumn(format="%.2f")},
            )


# ==============================================================================
# TAB 3: LOGISTIKA IR INŽINERINĖ KONTROLĖ
# ==============================================================================
with tab3:
    if aktivus_df.empty:
        st.info("Pirmajame skirtuke nuskaityk asfalto čekius arba užkrauk **Demo** duomenis, kad pasirodytų grafikai ir skaičiuoklės.")
        storis_cm = 4.0
        tankis = 2.40
        teorinis_plotas_m2 = 0.0
    else:
        graf_df = skaiciuoti_tiekimo_tarpus(aktivus_df)
        graf_df["Neto (t)"] = pd.to_numeric(graf_df["Neto (t)"], errors="coerce").fillna(0)
        graf_df["Prastova (min)"] = pd.to_numeric(graf_df["Prastova (min)"], errors="coerce").fillna(0)
        graf_df["Kaupiamasis_t"] = graf_df["Neto (t)"].cumsum()
        graf_df["Reisas_etikete"] = graf_df["Laikas"].replace("", "Be laiko") + " (" + graf_df["Auto Nr."] + ")"
        graf_df["Tiekimo_spraga"] = graf_df["Tarpas (min)"].apply(
            lambda m: f"Spraga >{klotuvo_tarpo_riba} min" if m > klotuvo_tarpo_riba else "Sklandus tiekimas"
        )

        spragos_df = graf_df[graf_df["Tarpas (min)"] > klotuvo_tarpo_riba]
        if not spragos_df.empty:
            st.warning(
                f"⏱️ Užfiksuotos **{len(spragos_df)}** tiekimo pertraukos, viršijančios {klotuvo_tarpo_riba} min. ribą "
                f"(maks. tarpas tarp mašinų: **{int(spragos_df['Tarpas (min)'].max())} min.** — rizika klotuvui sustoti ir mišiniui atvėsti)."
            )

        g1, g2 = st.columns(2)
        with g1:
            st.subheader("⏱️ Tiekimo ritmas ir kaupiamasis kiekis")
            st.caption("Stulpeliai rodo reiso svorį (raudona spalva — tiekimo spraga > ribos), oranžinė linija — bendrą augantį kiekį.")
            bar = (
                alt.Chart(graf_df)
                .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, opacity=0.92)
                .encode(
                    x=alt.X("Reisas_etikete:N", title="Reisas (Laikas ir Auto Nr.)", sort=None),
                    y=alt.Y("Neto (t):Q", title="Reiso krovinys (t)"),
                    color=alt.Color(
                        "Tiekimo_spraga:N",
                        scale=alt.Scale(
                            domain=["Sklandus tiekimas", f"Spraga >{klotuvo_tarpo_riba} min"],
                            range=["#334155", "#DC2626"],
                        ),
                        legend=alt.Legend(title="Ritmas", orient="top"),
                    ),
                    tooltip=["Svėrimo Nr.", "Data", "Laikas", "Auto Nr.", "Neto (t)", "Tarpas (min)", "Prastova / Pastabos"],
                )
            )
            line = (
                alt.Chart(graf_df)
                .mark_line(color="#D97706", strokeWidth=3, point=True)
                .encode(
                    x=alt.X("Reisas_etikete:N", sort=None),
                    y=alt.Y("Kaupiamasis_t:Q", title="Kaupiamasis kiekis (t)"),
                    tooltip=["Laikas", "Kaupiamasis_t"],
                )
            )
            st.altair_chart((bar + line).resolve_scale(y="independent").properties(height=340), use_container_width=True)

        with g2:
            st.subheader("🚛 Kiekiai ir prastovos pagal transportą")
            st.caption("Atvežtos tonos pagal automobilį ir vežėją.")
            auto_suvestine = (
                graf_df.groupby(["Auto Nr.", "Vežėjas"], as_index=False)
                .agg(
                    Viso_t=("Neto (t)", "sum"),
                    Reisai=("Neto (t)", "count"),
                    Prastova_val=("Prastova (min)", lambda s: round(s.sum() / 60.0, 2)),
                )
                .sort_values("Viso_t", ascending=False)
            )
            auto_chart = (
                alt.Chart(auto_suvestine)
                .mark_bar(cornerRadiusTopRight=5, cornerRadiusBottomRight=5)
                .encode(
                    x=alt.X("Viso_t:Q", title="Atvežta viso (t)"),
                    y=alt.Y("Auto Nr.:N", title="Automobilis", sort="-x"),
                    color=alt.Color("Vežėjas:N", legend=alt.Legend(orient="top")),
                    tooltip=["Auto Nr.", "Vežėjas", "Reisai", "Viso_t", "Prastova_val"],
                )
                .properties(height=340)
            )
            st.altair_chart(auto_chart, use_container_width=True)

        st.markdown('<hr class="road-divider">', unsafe_allow_html=True)

        st.subheader("📐 Kelių inžinerijos skaičiuoklė: teorinis plotas, faktinis storis ir pereikvojimas")
        bendras_svoris = float(graf_df["Neto (t)"].sum())

        k1, k2, k3, k4 = st.columns(4)
        with k1:
            storis_cm = st.number_input("Projektinis storis h_proj (cm)", min_value=1.0, max_value=30.0, value=4.0, step=0.5)
        with k2:
            tankis = st.number_input("Sutankinto asfalto tankis ρ (t/m³)", min_value=2.0, max_value=2.7, value=2.40, step=0.02)
        with k3:
            ruozo_ilgis = st.number_input("Faktinis pakloto ruožo ilgis (m)", min_value=0.0, value=100.0, step=10.0)
        with k4:
            ruozo_plotis = st.number_input("Faktinis pakloto ruožo plotis (m)", min_value=0.0, value=6.5, step=0.5)

        teorinis_plotas_m2 = (bendras_svoris / tankis) / (storis_cm / 100.0) if (tankis > 0 and storis_cm > 0) else 0.0
        faktinis_plotas_m2 = ruozo_ilgis * ruozo_plotis
        projektinis_kiekis_t = faktinis_plotas_m2 * (storis_cm / 100.0) * tankis

        r1, r2, r3, r4 = st.columns(4)
        r1.metric("Teorinis padengiamas plotas", f"{teorinis_plotas_m2:,.0f} m²".replace(",", " "), f"esant {storis_cm:.1f} cm")

        if faktinis_plotas_m2 > 0:
            faktinis_storis_cm = (bendras_svoris / tankis) / faktinis_plotas_m2 * 100.0
            storio_nuokrypis_cm = faktinis_storis_cm - storis_cm
            pereikvojimas_t = bendras_svoris - projektinis_kiekis_t
            pereikvojimas_eur = pereikvojimas_t * asfalto_kaina

            r2.metric("Faktinis paklotas plotas", f"{faktinis_plotas_m2:,.0f} m²".replace(",", " "), f"Proj. kiekis: {projektinis_kiekis_t:.2f} t")
            r3.metric(
                "Faktinis vid. sluoksnio storis",
                f"{faktinis_storis_cm:.2f} cm",
                f"{storio_nuokrypis_cm:+.2f} cm ({storio_nuokrypis_cm / storis_cm * 100:+.1f} %)",
                delta_color="inverse",
            )
            r4.metric(
                "Mišinio pereikvojimas / taupymas",
                f"{pereikvojimas_t:+.2f} t",
                f"{pereikvojimas_eur:+,.0f} €".replace(",", " "),
                delta_color="inverse",
            )
        else:
            r2.metric("Faktinis plotas", "Neįvestas")
            r3.metric("Faktinis storis", "—")
            r4.metric("Pereikvojimas", "—")


# ==============================================================================
# TAB 4: 16:30 ATASKAITA, ŽINUTĖ VADOVYBEI IR 6 LAPŲ EXCEL
# ==============================================================================
with tab4:
    bendra_medz_df = sujungti_medziagas_nurasymui(aktivus_df, medz_knyg_df)
    if aktivus_df.empty and darbai_df.empty and bendra_medz_df.empty:
        st.info("Įkelk asfalto čekius (1 skirtukas) arba užpildyk darbų knygutę (2 skirtukas), kad galėtum eksportuoti ataskaitas.")
    else:
        col_ex1, col_ex2 = st.columns([1.15, 1])

        with col_ex1:
            st.subheader("🕓 Paruošta 16:30 dienos darbų ataskaita")
            st.caption("Struktūra suderinta su įmonės dienos darbų forma — patogu greitai persikelti skaičius.")
            ataskaitos_datos = ["Visos datos"] + sorted(darbai_df["Data"].astype(str).unique().tolist(), reverse=True) if not darbai_df.empty else ["Visos datos"]
            pasirinkta_atask_data = st.selectbox("Pasirink datą 16:30 ataskaitai", ataskaitos_datos)
            st.code(paruosti_1630_ataskaita(darbai_df, darbu_vadovas, pasirinkta_atask_data), language="text")

            st.subheader("💬 Bendra pamainos žinutė (Messenger / El. paštui)")
            zinute = paruosti_zinutes_suvestine(
                aktivus_df, darbai_df, bendra_medz_df, objektas, darbu_vadovas, dienos_planas, prastovos_ikainis, teorinis_plotas_m2, storis_cm
            )
            st.code(zinute, language="text")

        with col_ex2:
            st.subheader("📥 Pilna 6 lapų Excel ataskaita (.xlsx)")
            st.markdown(
                """
                Sugeneruotame faile įtraukta:
                - **`Vaztarasciai`** — visi asfalto čekiai su gyvomis `=SUM(...)` formulėmis ir filtrais.
                - **`Dienos_darbai`** — visa užrašų knygutės darbų istorija su darbuotojų skaičiumi ir prastovomis.
                - **`Medziagu_nurasymas`** — visos knygutės medžiagos + automatiškai prijungtos asfalto tonos.
                - **`Pagal_misini`** — tonų pasiskirstymas ir dalis (%) pagal markes.
                - **`Pagal_transporta`** — savivarčių našumas, prastovų valandos ir nuostoliai (€).
                - **`Inzinerine_suvestine`** — plano vykdymas, teorinis plotas ($m^2$) ir bendri pamainos KPI.

                *Šį patį failą vėliau gali įkelti atgal per šoninę juostą ir tęsti darbą kitą dieną be dublikatų.*
                """
            )
            excel_baitai = sugeneruoti_excel(
                aktivus_df,
                darbai_df,
                bendra_medz_df,
                objektas,
                darbu_vadovas,
                dienos_planas,
                prastovos_ikainis,
                asfalto_kaina,
                storis_cm,
                tankis,
            )
            saugi_obj = re.sub(r"[^\w\-]+", "_", objektas).strip("_") if objektas else "knygute"
            failo_pav = f"keliu_darbu_suvestine_{saugi_obj}_{date.today().isoformat()}.xlsx"
            st.download_button(
                label="📥 Atsisiųsti pilną Excel ataskaitą (6 lapai, .xlsx)",
                data=excel_baitai,
                file_name=failo_pav,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
                use_container_width=True,
            )


# ==============================================================================
# TAB 5: TECHNINĖ ANALIZĖ, EKSPERIMENTAI IR GYNIMAS
# ==============================================================================
with tab5:
    st.subheader("🎓 Eksperimentų palyginimas (Bazinis offline vs. Patobulintas VLM)")
    st.caption("Ataskaitoje dokumentuotas palyginimas su 3 realiais nuasmenintais lauko svėrimo čekiais (33 tiksliniai laukai).")

    palyginimo_df = pd.DataFrame([
        {"Metrika": "Baziniai 4 laukai (12 laukų)", "Bazinis (EasyOCR + OpenCV, offline)": "83,3 % (10/12)", "Patobulintas (Gemini 3.5 Flash-Lite)": "100,0 % (12/12)"},
        {"Metrika": "Pilna 11 laukų schema (33 laukai)", "Bazinis (EasyOCR + OpenCV, offline)": "30,3 % (10/33)", "Patobulintas (Gemini 3.5 Flash-Lite)": "100,0 % (33/33)"},
        {"Metrika": "Laukų F1 balas (pilna schema)", "Bazinis (EasyOCR + OpenCV, offline)": "0,444", "Patobulintas (Gemini 3.5 Flash-Lite)": "1,000"},
        {"Metrika": "Rankraštinės prastovos (2 įrašai)", "Bazinis (EasyOCR + OpenCV, offline)": "0 % (ištrina HSV filtras)", "Patobulintas (Gemini 3.5 Flash-Lite)": "100 % (2/2)"},
        {"Metrika": "Perkeltas mišinio kodas (50/70)", "Bazinis (EasyOCR + OpenCV, offline)": "0 % (lūžta)", "Patobulintas (Gemini 3.5 Flash-Lite)": "100 % (3/3)"},
        {"Metrika": "Vidutinis laikas 1 čekiui", "Bazinis (EasyOCR + OpenCV, offline)": "~12,0 s (CPU)", "Patobulintas (Gemini 3.5 Flash-Lite)": "2,3 s (3 per 6,9 s)"},
    ])

    t5_c1, t5_c2 = st.columns([1.25, 1])
    with t5_c1:
        st.dataframe(palyginimo_df, use_container_width=True, hide_index=True)
    with t5_c2:
        exp_chart_df = pd.DataFrame([
            {"Kategorija": "Baziniai 4 laukai", "Metodas": "Bazinis (EasyOCR)", "Tikslumas (%)": 83.3},
            {"Kategorija": "Baziniai 4 laukai", "Metodas": "Gemini 3.5 Flash-Lite", "Tikslumas (%)": 100.0},
            {"Kategorija": "Pilna 11 laukų schema", "Metodas": "Bazinis (EasyOCR)", "Tikslumas (%)": 30.3},
            {"Kategorija": "Pilna 11 laukų schema", "Metodas": "Gemini 3.5 Flash-Lite", "Tikslumas (%)": 100.0},
            {"Kategorija": "Rankraštinės prastovos", "Metodas": "Bazinis (EasyOCR)", "Tikslumas (%)": 0.0},
            {"Kategorija": "Rankraštinės prastovos", "Metodas": "Gemini 3.5 Flash-Lite", "Tikslumas (%)": 100.0},
        ])
        exp_chart = (
            alt.Chart(exp_chart_df)
            .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
            .encode(
                x=alt.X("Kategorija:N", title="Vertinimo kategorija"),
                xOffset="Metodas:N",
                y=alt.Y("Tikslumas (%):Q", scale=alt.Scale(domain=[0, 108])),
                color=alt.Color(
                    "Metodas:N",
                    scale=alt.Scale(domain=["Bazinis (EasyOCR)", "Gemini 3.5 Flash-Lite"], range=["#64748B", "#0D9488"]),
                    legend=alt.Legend(orient="top"),
                ),
                tooltip=["Kategorija", "Metodas", "Tikslumas (%)"],
            )
            .properties(height=265)
        )
        st.altair_chart(exp_chart, use_container_width=True)

    st.markdown('<hr class="road-divider">', unsafe_allow_html=True)

    st.subheader("🔍 DI modelio telemetrija ir paaiškinamumas (XAI) šioje sesijoje")
    if st.session_state.telemetrija:
        st.dataframe(pd.DataFrame(st.session_state.telemetrija), use_container_width=True, hide_index=True)
    else:
        st.info("Nuskaičius čekius, išskaidžius tekstinį užrašą arba užkrovus Demo pavyzdžius, čia rodoma modelio sparta, dydis (KB) ir XAI paaiškinimas.")

    st.markdown('<hr class="road-divider">', unsafe_allow_html=True)

    a1, a2 = st.columns(2)
    with a1:
        st.markdown(
            """
            ### ⚙️ Sistemos architektūra ir moduliškumas
            1. **Vaizdų apdorojimas (`Pillow`):** EXIF ištiesinimas, 3 režimai (Standartinis, Blankaus čekio, Taupaus interneto ~85 KB).
            2. **Atspari DI grandinė (`google-genai`):** `gemini-3.5-flash-lite` + 5 modelių automatinis perjungimas tiek čekių OCR, tiek laisvo teksto užrašų išskaidymui.
            3. **Darbų knygutė ir nurašymai:** universalus kelių priežiūros darbų klasifikatorius, redaguojamas objektų sąrašas bet kuriam miestui, automatinės išeigos normos ir sujungimas su asfalto čekiais.
            4. **6 lapų Excel ir tęstinumas:** gyvos `=SUM()` formulės ir pilnas sesijos atkūrimas be dublikatų.
            """
        )
    with a2:
        st.markdown(
            """
            ### 🔒 Etika, BDAR ir universalumas
            - **Nuasmeninimas:** jokių pririštų konkretaus miesto gatvių ar privačių čekių viešame kode; kiekvienas darbų vadovas savo objektus įsiveda šoninėje juostoje.
            - **Informacinė klasifikacija:** sistema nevaldo technikos ir netvirtina aktų automatiškai (*Human-in-the-Loop*).
            - **BDAR apsauga:** integruotas numerių maskavimo jungiklis demonstracijai; realiam įmonės diegimui numatytas mokamas API (*Zero Data Retention*) arba lokalus modelis.
            """
        )

# --- FAILO PABAIGA ---
