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
                        if isinstance(cell.value
