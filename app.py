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
    page_title="Kelių darbų knygutė",
    page_icon="🛣️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

KLOTUVO_TARPO_RIBA_MIN = 40

STULPELIAI = [
    "Failas", "Svėrimo Nr.", "Data", "Laikas", "Auto Nr.", "Vežėjas",
    "Objektas", "Mišinys", "Tara (t)", "Bruto (t)", "Neto (t)",
    "Prastova (min)", "Prastova / Pastabos", "DI tikimybė (%)", "Patikra",
]

DARBU_STULPELIAI = [
    "Data", "Objektas", "Darbas", "Kiekis", "Mato vnt.",
    "Darbuotojų sk.", "Prastova", "Prastovos priežastis / Pastabos",
]

MEDZIAGU_STULPELIAI = [
    "Data", "Objektas", "Medžiaga", "Kiekis", "Mato vnt.", "Šaltinis", "Pastabos",
]

NUMATYTIEJI_OBJEKTAI = [
    "Objektas Nr. 1 (Miesto gatvė)",
    "Objektas Nr. 2 (Kvartalo remontas)",
    "Rajoninis kelias Nr. 1",
    "Žvyrkelio ruožas Nr. 1",
    "Pralaidų ir nuovažų remontas",
]

GREITIEJI_DARBAI = [
    "Asfalto dangų frezavimas",
    "Kelio bortų įrengimas",
    "Vejos bortų įrengimas",
    "Pralaidų d600–d1500 įrengimas",
    "Šulinių remontas ar naujų įrengimas",
    "Visi kiti darbai...",
]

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

GREITOSIOS_MEDZIAGOS = [
    "Betonas C16/20 (bortams / pamatams)",
    "Skalda 0/45",
    "Žvyras / smėlis pasluoksniui",
    "Kelio bortai (15×30×100)",
    "Vejos bortai (8×20×100)",
    "Visos kitos medžiagos...",
]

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

# --- Mobile-First ir ergonomiškas CSS dizainas ---
st.markdown(
    """
    <style>
    /* Pagrindinis fonas ir tvarkingas tarpas viršuje telefonui */
    [data-testid="stAppViewContainer"] {
        background-color: #EEF2F6;
    }
    .block-container {
        padding-top: 1.1rem !important;
        padding-bottom: 3rem !important;
        max-width: 1180px;
    }

    /* Kompaktiška antraštė */
    .road-header {
        background: linear-gradient(135deg, #181C22 0%, #27303F 100%);
        padding: 1rem 1.3rem;
        border-radius: 14px;
        color: #FFFFFF;
        margin-bottom: 0.9rem;
        border-bottom: 4px dashed #F59E0B;
        box-shadow: 0 6px 16px rgba(15, 23, 42, 0.16);
    }
    .road-header h1 {
        margin: 0;
        font-size: 1.45rem;
        font-weight: 800;
        color: #FFFFFF;
        line-height: 1.25;
    }
    .road-header p {
        margin: 0.25rem 0 0 0;
        color: #CBD5E1;
        font-size: 0.9rem;
    }

    /* Dideli, nykščiui patogūs mygtukai (>= 48 px) */
    .stButton > button,
    .stDownloadButton > button,
    [data-testid="stFormSubmitButton"] > button {
        min-height: 48px !important;
        border-radius: 10px !important;
        font-size: 1rem !important;
        font-weight: 600 !important;
        padding: 0.55rem 1rem !important;
    }
    button[kind="primary"] {
        background-color: #D97706 !important;
        border: 1px solid #B45309 !important;
        color: #FFFFFF !important;
        box-shadow: 0 3px 8px rgba(217, 119, 6, 0.28) !important;
    }
    button[kind="primary"]:hover {
        background-color: #B45309 !important;
    }

    /* 16px šriftas įvesties laukuose — apsaugo iOS/Android nuo nepageidaujamo priartinimo */
    input, textarea, select {
        font-size: 16px !important;
    }

    /* Navigacijos skirtukai (patogūs spausti telefonu) */
    button[data-baseweb="tab"] {
        padding: 0.65rem 0.95rem !important;
        font-size: 0.96rem !important;
        font-weight: 700 !important;
        border-radius: 8px 8px 0 0 !important;
    }

    /* Horizontalūs radio pasirinkimai kaip mygtukai-kortelės */
    div[role="radiogroup"][aria-orientation="horizontal"] {
        gap: 0.4rem;
        flex-wrap: wrap;
    }
    div[role="radiogroup"][aria-orientation="horizontal"] > label {
        background-color: #FFFFFF;
        border: 1px solid #CBD5E1;
        border-radius: 9px;
        padding: 0.42rem 0.78rem !important;
        margin: 0 !important;
        min-height: 40px;
        display: flex;
        align-items: center;
    }

    /* Metrikų kortelės */
    div[data-testid="stMetric"] {
        background-color: #FFFFFF;
        border: 1px solid #CBD5E1;
        border-left: 5px solid #F59E0B;
        padding: 0.75rem 0.9rem;
        border-radius: 10px;
        box-shadow: 0 2px 6px rgba(15, 23, 42, 0.05);
    }

    /* Mobiliosios įrašų kortelės (skaitomos be slinkimo į šoną!) */
    .mob-card {
        background-color: #FFFFFF;
        border: 1px solid #CBD5E1;
        border-left: 5px solid #334155;
        border-radius: 10px;
        padding: 0.75rem 0.95rem;
        margin-bottom: 0.55rem;
        box-shadow: 0 2px 5px rgba(15, 23, 42, 0.04);
    }
    .mob-card.warn { border-left-color: #DC2626; background-color: #FEF2F2; }
    .mob-card.note { border-left-color: #D97706; }
    .mob-card.ok   { border-left-color: #0D9488; }
    .mob-card-top {
        display: flex;
        justify-content: space-between;
        align-items: baseline;
        gap: 0.5rem;
        font-weight: 700;
        color: #0F172A;
        font-size: 1rem;
    }
    .mob-card-val {
        color: #B45309;
        font-weight: 800;
        font-size: 1.05rem;
        white-space: nowrap;
    }
    .mob-card-sub {
        color: #475569;
        font-size: 0.87rem;
        margin-top: 0.2rem;
        line-height: 1.35;
    }
    .mob-pill {
        display: inline-block;
        padding: 0.12rem 0.48rem;
        border-radius: 5px;
        font-size: 0.78rem;
        font-weight: 600;
        margin-top: 0.3rem;
        background-color: #F1F5F9;
        color: #334155;
    }
    .mob-pill.warn { background-color: #FEE2E2; color: #991B1B; }
    .mob-pill.note { background-color: #FEF3C7; color: #92400E; }

    /* Prisitaikymas prie mažo telefono ekrano */
    @media (max-width: 768px) {
        .block-container {
            padding-left: 0.7rem !important;
            padding-right: 0.7rem !important;
            padding-top: 0.6rem !important;
        }
        .road-header {
            padding: 0.8rem 1rem;
            border-radius: 10px;
        }
        .road-header h1 { font-size: 1.2rem; }
        .road-header p  { font-size: 0.82rem; }
        button[data-baseweb="tab"] {
            padding: 0.55rem 0.65rem !important;
            font-size: 0.88rem !important;
        }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# --- Sesijos atmintis ---
defaults = {
    "duomenys": [],
    "apdoroti_failai": set(),
    "darbai_knygute": [],
    "medziagos_knygute": [],
    "telemetrija": [],
    "pranesimas": "",
    "editor_versija": 0,
    "knygutes_versija": 0,
    "objektu_tekstas": "\n".join(NUMATYTIEJI_OBJEKTAI),
    "darbu_vadovas": "",
    "padalinys": "",
    "bdar_rezimas": False,
    "modelio_pav": "gemini-3.5-flash-lite",
    "normos": {
        "kelio_borto_betonas": 0.060,
        "vejos_borto_betonas": 0.030,
        "frezavimo_gylis_cm": 5.0,
        "frezato_tankis": 2.20,
        "pralaidos_smelis": 0.70,
        "pralaidos_geotekstile": 4.0,
        "emulsijos_norma": 0.40,
    },
    "user_api_key": "",
}
for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v


# --- Pagalbinės funkcijos ---
def gauti_api_rakta() -> str:
    try:
        r = st.secrets["GEMINI_API_KEY"]
        if r:
            return r
    except Exception:
        pass
    return st.session_state.get("user_api_key", "")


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
    m = re.search(r"(\d{1,2})[:.](\d{2})\s*[-–—]\s*(\d{1,2})[:.](\d{2})", str(pastaba or ""))
    if m:
        h1, m1, h2, m2 = map(int, m.groups())
        if 0 <= h1 <= 23 and 0 <= h2 <= 23 and 0 <= m1 <= 59 and 0 <= m2 <= 59:
            sk = (h2 * 60 + m2) - (h1 * 60 + m1)
            return sk + 24 * 60 if sk < 0 else sk
    return 0


def ivertinti_eilutes_patikra(
    bruto: float, tara: float, neto: float, pastabos: str, dublikatas: bool, pasitikejimas: int = 100
) -> str:
    isp = []
    if bruto > 0 and tara > 0 and abs((bruto - tara) - neto) > 0.05:
        isp.append(f"⚠️ Nesutampa ({bruto:.2f}-{tara:.2f}={bruto - tara:.2f})")
    if neto <= 0 or neto > 45:
        isp.append("⚠️ Įtartinas Neto")
    if dublikatas:
        isp.append("🔁 Dublikatas")
    if pastabos:
        isp.append("📝 Prastova / pastaba")
    if 0 < pasitikejimas < 85:
        isp.append(f"🔎 Žemas DI tiksl. ({pasitikejimas}%)")
    return ", ".join(isp) if isp else "✅ OK"


def skaiciuoti_tiekimo_tarpus(df_in: pd.DataFrame) -> pd.DataFrame:
    d = df_in.copy()
    d["_dt"] = pd.to_datetime(
        d["Data"].astype(str).str.strip() + " " + d["Laikas"].astype(str).str.strip(),
        errors="coerce",
    )
    d = d.sort_values(by=["_dt", "Data", "Laikas"], na_position="last").reset_index(drop=True)
    d["Tarpas (min)"] = d["_dt"].diff().dt.total_seconds().div(60).round(0).fillna(0).astype(int)
    d.loc[d["Tarpas (min)"] < 0, "Tarpas (min)"] = 0
    return d


def anonimizuoti_duomenis(df_in: pd.DataFrame) -> pd.DataFrame:
    d = df_in.copy()
    if "Auto Nr." in d.columns:
        d["Auto Nr."] = d["Auto Nr."].astype(str).apply(lambda x: re.sub(r"([A-Z]{2,3})\d{2,3}", r"\1***", x))
    return d


def apskaiciuoti_normatyvines_medziagas(data_str: str, objektas_pav: str, darbas: str, kiekis: float, normos: dict) -> list[dict]:
    if kiekis <= 0:
        return []
    rez = []
    d_low = darbas.lower()
    if "kelio bort" in d_low and "ardym" not in d_low:
        rez.append({"Data": data_str, "Objektas": objektas_pav, "Medžiaga": "Kelio bortai (15×30×100)", "Kiekis": round(kiekis, 1), "Mato vnt.": "vnt.", "Šaltinis": "Norma (auto)", "Pastabos": f"Pagal: {darbas}"})
        rez.append({"Data": data_str, "Objektas": objektas_pav, "Medžiaga": "Betonas C16/20 (bortams / pamatams)", "Kiekis": round(kiekis * normos["kelio_borto_betonas"], 2), "Mato vnt.": "m³", "Šaltinis": "Norma (auto)", "Pastabos": f"{normos['kelio_borto_betonas']:.3f} m³/m"})
    elif "vejos bort" in d_low and "ardym" not in d_low:
        rez.append({"Data": data_str, "Objektas": objektas_pav, "Medžiaga": "Vejos bortai (8×20×100)", "Kiekis": round(kiekis, 1), "Mato vnt.": "vnt.", "Šaltinis": "Norma (auto)", "Pastabos": f"Pagal: {darbas}"})
        rez.append({"Data": data_str, "Objektas": objektas_pav, "Medžiaga": "Betonas C16/20 (bortams / pamatams)", "Kiekis": round(kiekis * normos["vejos_borto_betonas"], 2), "Mato vnt.": "m³", "Šaltinis": "Norma (auto)", "Pastabos": f"{normos['vejos_borto_betonas']:.3f} m³/m"})
    elif "frezavim" in d_low:
        frezatas_t = round(kiekis * (normos["frezavimo_gylis_cm"] / 100.0) * normos["frezato_tankis"], 2)
        rez.append({"Data": data_str, "Objektas": objektas_pav, "Medžiaga": "Frezuotas asfaltas (pajamavimui / išvežimui)", "Kiekis": frezatas_t, "Mato vnt.": "t", "Šaltinis": "Norma (auto)", "Pastabos": f"Gylis {normos['frezavimo_gylis_cm']:.1f} cm"})
    elif "pralaid" in d_low and "d600" in d_low:
        rez.append({"Data": data_str, "Objektas": objektas_pav, "Medžiaga": "Pralaidų vamzdis (Ø600–Ø1500)", "Kiekis": round(kiekis, 2), "Mato vnt.": "m", "Šaltinis": "Norma (auto)", "Pastabos": f"Pagal: {darbas}"})
        rez.append({"Data": data_str, "Objektas": objektas_pav, "Medžiaga": "Žvyras / smėlis pasluoksniui", "Kiekis": round(kiekis * normos["pralaidos_smelis"], 2), "Mato vnt.": "m³", "Šaltinis": "Norma (auto)", "Pastabos": f"{normos['pralaidos_smelis']:.2f} m³/m"})
        rez.append({"Data": data_str, "Objektas": objektas_pav, "Medžiaga": "Geotekstilė", "Kiekis": round(kiekis * normos["pralaidos_geotekstile"], 1), "Mato vnt.": "m²", "Šaltinis": "Norma (auto)", "Pastabos": f"{normos['pralaidos_geotekstile']:.1f} m²/m"})
    elif "pralaid" in d_low and "nuovaž" in d_low:
        vamzdis_m = round(kiekis * 6.0, 1)
        rez.append({"Data": data_str, "Objektas": objektas_pav, "Medžiaga": "Pralaidų vamzdis (Ø400–Ø600)", "Kiekis": vamzdis_m, "Mato vnt.": "m", "Šaltinis": "Norma (auto)", "Pastabos": "~6 m vienai nuovažai"})
        rez.append({"Data": data_str, "Objektas": objektas_pav, "Medžiaga": "Žvyras / smėlis pasluoksniui", "Kiekis": round(vamzdis_m * 0.45, 2), "Mato vnt.": "m³", "Šaltinis": "Norma (auto)", "Pastabos": "Pasluoksnis ir apibėrimas"})
    elif "ruošimas" in d_low or "gruntavim" in d_low:
        rez.append({"Data": data_str, "Objektas": objektas_pav, "Medžiaga": "Bitumo emulsija", "Kiekis": round(kiekis * normos["emulsijos_norma"], 1), "Mato vnt.": "kg", "Šaltinis": "Norma (auto)", "Pastabos": f"{normos['emulsijos_norma']:.2f} kg/m²"})
    return rez


def sujungti_medziagas_nurasymui(asfalto_df: pd.DataFrame, knygutes_medz_df: pd.DataFrame) -> pd.DataFrame:
    dalys = []
    if not knygutes_medz_df.empty:
        km = knygutes_medz_df.copy()
        km["Kiekis"] = pd.to_numeric(km["Kiekis"], errors="coerce").fillna(0.0)
        dalys.append(km[MEDZIAGU_STULPELIAI])
    if not asfalto_df.empty and "Neto (t)" in asfalto_df.columns:
        ad = asfalto_df.copy()
        ad["Neto (t)"] = pd.to_numeric(ad["Neto (t)"], errors="coerce").fillna(0.0)
        ad["Obj_n"] = ad["Objektas"].astype(str).str.strip().replace("", "Nenurodytas objektas")
        ad["Mis_n"] = ad["Mišinys"].astype(str).str.strip().replace("", "Asfalto mišinys")
        ad["Dat_n"] = ad["Data"].astype(str).str.strip().replace("", date.today().isoformat())
        sugr = ad.groupby(["Dat_n", "Obj_n", "Mis_n"], as_index=False)["Neto (t)"].agg(Kiekis="sum", Reisai="count")
        dalys.append(pd.DataFrame({
            "Data": sugr["Dat_n"],
            "Objektas": sugr["Obj_n"],
            "Medžiaga": sugr["Mis_n"],
            "Kiekis": sugr["Kiekis"].round(3),
            "Mato vnt.": "t",
            "Šaltinis": "Asfalto čekiai (auto)",
            "Pastabos": sugr["Reisai"].apply(lambda r: f"Iš {r} važtaraščių"),
        }))
    return pd.concat(dalys, ignore_index=True) if dalys else pd.DataFrame(columns=MEDZIAGU_STULPELIAI)


def ikelti_is_excel(xlsx_failas) -> tuple[int, int, int, int]:
    p_cek = pr_cek = p_darb = p_medz = 0
    xl = pd.ExcelFile(xlsx_failas)
    lapai = xl.sheet_names

    cek_lapas = "Vaztarasciai" if "Vaztarasciai" in lapai else (lapai[0] if lapai else None)
    if cek_lapas:
        df_x = pd.read_excel(xl, sheet_name=cek_lapas)
        if not df_x.empty and ("Neto (t)" in df_x.columns or "Svėrimo Nr." in df_x.columns):
            for s in STULPELIAI:
                if s not in df_x.columns:
                    df_x[s] = 0.0 if "(t)" in s else (0 if s in ("Prastova (min)", "DI tikimybė (%)") else "")
            for _, eil in df_x.iterrows():
                fp = isvalyti_teksta(eil.get("Failas", ""))
                nr = isvalyti_teksta(eil.get("Svėrimo Nr.", ""))
                auto = isvalyti_teksta(eil.get("Auto Nr.", "")).upper()
                if fp.upper().startswith("VISO") or (not fp and not nr and not auto):
                    continue
                neto = round(float(pd.to_numeric(eil.get("Neto (t)", 0), errors="coerce") or 0.0), 3)
                if any((nr and e["Svėrimo Nr."] == nr) or (fp and e["Failas"] == fp and abs(float(e["Neto (t)"]) - neto) < 0.001) for e in st.session_state.duomenys):
                    pr_cek += 1
                    continue
                past = isvalyti_teksta(eil.get("Prastova / Pastabos", ""))
                st.session_state.duomenys.append({
                    "Failas": fp or f"excel_{len(st.session_state.duomenys) + 1}",
                    "Svėrimo Nr.": nr,
                    "Data": normalizuoti_data(eil.get("Data", "")),
                    "Laikas": isvalyti_teksta(eil.get("Laikas", "")),
                    "Auto Nr.": auto,
                    "Vežėjas": isvalyti_teksta(eil.get("Vežėjas", "")),
                    "Objektas": isvalyti_teksta(eil.get("Objektas", "")),
                    "Mišinys": isvalyti_teksta(eil.get("Mišinys", "")),
                    "Tara (t)": round(float(pd.to_numeric(eil.get("Tara (t)", 0), errors="coerce") or 0.0), 3),
                    "Bruto (t)": round(float(pd.to_numeric(eil.get("Bruto (t)", 0), errors="coerce") or 0.0), 3),
                    "Neto (t)": neto,
                    "Prastova (min)": skaiciuoti_prastova_min(past, pd.to_numeric(eil.get("Prastova (min)", 0), errors="coerce")),
                    "Prastova / Pastabos": past,
                    "DI tikimybė (%)": int(pd.to_numeric(eil.get("DI tikimybė (%)", 100), errors="coerce") or 100),
                    "Patikra": isvalyti_teksta(eil.get("Patikra", "")) or "✅ OK",
                })
                if fp:
                    st.session_state.apdoroti_failai.add(fp)
                p_cek += 1

    if "Dienos_darbai" in lapai:
        for _, eil in pd.read_excel(xl, sheet_name="Dienos_darbai").iterrows():
            darb = isvalyti_teksta(eil.get("Darbas", ""))
            obj = isvalyti_teksta(eil.get("Objektas", ""))
            if not darb or darb.upper().startswith("VISO"):
                continue
            ds = normalizuoti_data(eil.get("Data", ""))
            kiek = round(float(pd.to_numeric(eil.get("Kiekis", 0), errors="coerce") or 0.0), 3)
            if not any(e["Data"] == ds and e["Objektas"] == obj and e["Darbas"] == darb and abs(float(e["Kiekis"]) - kiek) < 0.001 for e in st.session_state.darbai_knygute):
                st.session_state.darbai_knygute.append({
                    "Data": ds, "Objektas": obj, "Darbas": darb, "Kiekis": kiek,
                    "Mato vnt.": isvalyti_teksta(eil.get("Mato vnt.", "")),
                    "Darbuotojų sk.": int(pd.to_numeric(eil.get("Darbuotojų sk.", 0), errors="coerce") or 0),
                    "Prastova": isvalyti_teksta(eil.get("Prastova", "NE")) or "NE",
                    "Prastovos priežastis / Pastabos": isvalyti_teksta(eil.get("Prastovos priežastis / Pastabos", "")),
                })
                p_darb += 1

    if "Medziagu_nurasymas" in lapai:
        for _, eil in pd.read_excel(xl, sheet_name="Medziagu_nurasymas").iterrows():
            medz = isvalyti_teksta(eil.get("Medžiaga", ""))
            salt = isvalyti_teksta(eil.get("Šaltinis", ""))
            if not medz or medz.upper().startswith("VISO") or "Asfalto čekiai" in salt:
                continue
            ds = normalizuoti_data(eil.get("Data", ""))
            obj = isvalyti_teksta(eil.get("Objektas", ""))
            kiek = round(float(pd.to_numeric(eil.get("Kiekis", 0), errors="coerce") or 0.0), 3)
            if not any(e["Data"] == ds and e["Objektas"] == obj and e["Medžiaga"] == medz and abs(float(e["Kiekis"]) - kiek) < 0.001 for e in st.session_state.medziagos_knygute):
                st.session_state.medziagos_knygute.append({
                    "Data": ds, "Objektas": obj, "Medžiaga": medz, "Kiekis": kiek,
                    "Mato vnt.": isvalyti_teksta(eil.get("Mato vnt.", "")),
                    "Šaltinis": salt or "Excel",
                    "Pastabos": isvalyti_teksta(eil.get("Pastabos", "")),
                })
                p_medz += 1

    st.session_state.editor_versija += 1
    st.session_state.knygutes_versija += 1
    return p_cek, pr_cek, p_darb, p_medz


def ikelti_demo_realus():
    obj1 = gauti_objektu_sarasa()[0]
    pav = [
        {"Failas": "cekis2.jpg", "Svėrimo Nr.": "2734/2026", "Data": "2026-06-10", "Laikas": "08:16", "Auto Nr.": "AAA190", "Vežėjas": "Vežėjas A (Įmonės)", "Objektas": obj1, "Mišinys": "Asfaltbetonis AC 11 AN B 50/70", "Tara (t)": 14.16, "Bruto (t)": 26.68, "Neto (t)": 12.52, "Prastova (min)": 0, "Prastova / Pastabos": "", "DI tikimybė (%)": 99, "Patikra": "✅ OK"},
        {"Failas": "cekis3.jpg", "Svėrimo Nr.": "2740/2026", "Data": "2026-06-10", "Laikas": "09:11", "Auto Nr.": "BBB192/PP653", "Vežėjas": "Vežėjas B (Rangovas)", "Objektas": obj1, "Mišinys": "Asfaltbetonis AC 11 AN B 50/70", "Tara (t)": 14.08, "Bruto (t)": 40.74, "Neto (t)": 26.66, "Prastova (min)": 150, "Prastova / Pastabos": "Obj. Pr. 9:50–12:20", "DI tikimybė (%)": 97, "Patikra": "📝 Prastova / pastaba"},
        {"Failas": "cekis1.jpg", "Svėrimo Nr.": "2741/2026", "Data": "2026-06-10", "Laikas": "09:20", "Auto Nr.": "CCC038/PP841", "Vežėjas": "Vežėjas B (Rangovas)", "Objektas": obj1, "Mišinys": "Asfaltbetonis AC 11 AN B 50/70", "Tara (t)": 13.86, "Bruto (t)": 40.72, "Neto (t)": 26.86, "Prastova (min)": 270, "Prastova / Pastabos": "Prastova įsikrovime 10:00–14:30", "DI tikimybė (%)": 98, "Patikra": "📝 Prastova / pastaba"},
    ]
    st.session_state.duomenys = pav
    st.session_state.apdoroti_failai = {p["Failas"] for p in pav}
    st.session_state.telemetrija = [
        {"Failas": "cekis1.jpg", "Modelis": "gemini-3.5-flash-lite", "Trukmė (s)": 2.4, "Dydis (KB)": 214, "Režimas": "Standartinis", "DI tikimybė (%)": 98, "Pastaba (XAI)": "Sujungta 50/70 eilutė, atpažintas tušinukas"},
        {"Failas": "cekis2.jpg", "Modelis": "gemini-3.5-flash-lite", "Trukmė (s)": 2.1, "Dydis (KB)": 198, "Režimas": "Standartinis", "DI tikimybė (%)": 99, "Pastaba (XAI)": "Švarus čekis, Bruto-Tara tikslus"},
        {"Failas": "cekis3.jpg", "Modelis": "gemini-3.5-flash-lite", "Trukmė (s)": 2.4, "Dydis (KB)": 226, "Režimas": "Standartinis", "DI tikimybė (%)": 97, "Pastaba (XAI)": "Atpažinta rankraštinė prastova paraštėje"},
    ]
    st.session_state.editor_versija += 1


def ikelti_demo_pamaina():
    obj1 = gauti_objektu_sarasa()[0]
    pav = [
        {"Failas": "pamaina_01.jpg", "Svėrimo Nr.": "2734/2026", "Data": "2026-06-10", "Laikas": "08:16", "Auto Nr.": "AAA190", "Vežėjas": "Vežėjas A (Įmonės)", "Objektas": obj1, "Mišinys": "Asfaltbetonis AC 16 AS B 50/70", "Tara (t)": 14.16, "Bruto (t)": 26.68, "Neto (t)": 12.52, "Prastova (min)": 0, "Prastova / Pastabos": "", "DI tikimybė (%)": 99, "Patikra": "✅ OK"},
        {"Failas": "pamaina_02.jpg", "Svėrimo Nr.": "2740/2026", "Data": "2026-06-10", "Laikas": "08:42", "Auto Nr.": "BBB192/PP653", "Vežėjas": "Vežėjas B (Rangovas)", "Objektas": obj1, "Mišinys": "Asfaltbetonis AC 16 AS B 50/70", "Tara (t)": 14.08, "Bruto (t)": 40.74, "Neto (t)": 26.66, "Prastova (min)": 0, "Prastova / Pastabos": "", "DI tikimybė (%)": 98, "Patikra": "✅ OK"},
        {"Failas": "pamaina_03.jpg", "Svėrimo Nr.": "2741/2026", "Data": "2026-06-10", "Laikas": "09:11", "Auto Nr.": "CCC038/PP841", "Vežėjas": "Vežėjas B (Rangovas)", "Objektas": obj1, "Mišinys": "Asfaltbetonis AC 11 AN B 50/70", "Tara (t)": 13.86, "Bruto (t)": 40.72, "Neto (t)": 26.86, "Prastova (min)": 150, "Prastova / Pastabos": "Obj. Pr. 9:50–12:20", "DI tikimybė (%)": 97, "Patikra": "📝 Prastova / pastaba"},
        {"Failas": "pamaina_04.jpg", "Svėrimo Nr.": "2748/2026", "Data": "2026-06-10", "Laikas": "10:15", "Auto Nr.": "AAA190", "Vežėjas": "Vežėjas A (Įmonės)", "Objektas": obj1, "Mišinys": "Asfaltbetonis AC 11 AN B 50/70", "Tara (t)": 14.18, "Bruto (t)": 27.30, "Neto (t)": 13.12, "Prastova (min)": 0, "Prastova / Pastabos": "", "DI tikimybė (%)": 99, "Patikra": "✅ OK"},
        {"Failas": "pamaina_05.jpg", "Svėrimo Nr.": "2752/2026", "Data": "2026-06-10", "Laikas": "10:48", "Auto Nr.": "DDD412/PP209", "Vežėjas": "Vežėjas B (Rangovas)", "Objektas": obj1, "Mišinys": "Asfaltbetonis AC 11 AN B 50/70", "Tara (t)": 14.22, "Bruto (t)": 40.50, "Neto (t)": 26.28, "Prastova (min)": 90, "Prastova / Pastabos": "Prastova bazėje 11:00–12:30", "DI tikimybė (%)": 96, "Patikra": "📝 Prastova / pastaba"},
        {"Failas": "pamaina_06.jpg", "Svėrimo Nr.": "2760/2026", "Data": "2026-06-10", "Laikas": "12:10", "Auto Nr.": "BBB192/PP653", "Vežėjas": "Vežėjas B (Rangovas)", "Objektas": obj1, "Mišinys": "Asfaltbetonis AC 11 AN B 50/70", "Tara (t)": 14.10, "Bruto (t)": 40.90, "Neto (t)": 25.80, "Prastova (min)": 0, "Prastova / Pastabos": "Blankus čekis (patikrinti)", "DI tikimybė (%)": 78, "Patikra": "⚠️ Nesutampa (40.90-14.10=26.80), 🔎 Žemas DI tiksl. (78%)"},
        {"Failas": "pamaina_07.jpg", "Svėrimo Nr.": "2764/2026", "Data": "2026-06-10", "Laikas": "12:38", "Auto Nr.": "CCC038/PP841", "Vežėjas": "Vežėjas B (Rangovas)", "Objektas": obj1, "Mišinys": "Asfaltbetonis AC 11 AN B 50/70", "Tara (t)": 13.90, "Bruto (t)": 40.64, "Neto (t)": 26.74, "Prastova (min)": 0, "Prastova / Pastabos": "", "DI tikimybė (%)": 99, "Patikra": "✅ OK"},
    ]
    st.session_state.duomenys = pav
    st.session_state.apdoroti_failai = {p["Failas"] for p in pav}
    st.session_state.telemetrija = [
        {"Failas": "pamaina_01.jpg", "Modelis": "gemini-3.5-flash-lite", "Trukmė (s)": 2.1, "Dydis (KB)": 195, "Režimas": "Standartinis", "DI tikimybė (%)": 99, "Pastaba (XAI)": "Aiškus spausdintas čekis"},
        {"Failas": "pamaina_03.jpg", "Modelis": "gemini-3.5-flash-lite", "Trukmė (s)": 2.5, "Dydis (KB)": 221, "Režimas": "Standartinis", "DI tikimybė (%)": 97, "Pastaba (XAI)": "Ištraukta rankraštinė prastova 150 min."},
        {"Failas": "pamaina_06.jpg", "Modelis": "gemini-3.1-flash-lite (atsarg.)", "Trukmė (s)": 2.8, "Dydis (KB)": 268, "Režimas": "Blankus", "DI tikimybė (%)": 78, "Pastaba (XAI)": "Pažymėtas Bruto-Tara nesutapimas (-1,00 t)"},
    ]
    st.session_state.editor_versija += 1


def ikelti_demo_knygute():
    objs = gauti_objektu_sarasa()
    o1 = objs[0]
    o2 = objs[1] if len(objs) > 1 else "Objektas Nr. 2 (Kvartalo remontas)"
    o3 = objs[2] if len(objs) > 2 else "Rajoninis kelias Nr. 1"
    st.session_state.darbai_knygute = [
        {"Data": "2026-06-09", "Objektas": o1, "Darbas": "Asfalto dangų frezavimas", "Kiekis": 480.0, "Mato vnt.": "m²", "Darbuotojų sk.": 3, "Prastova": "NE", "Prastovos priežastis / Pastabos": "Gylis 5 cm"},
        {"Data": "2026-06-09", "Objektas": o1, "Darbas": "Kelio bortų įrengimas", "Kiekis": 46.0, "Mato vnt.": "m", "Darbuotojų sk.": 4, "Prastova": "NE", "Prastovos priežastis / Pastabos": "PK 0+20–0+66"},
        {"Data": "2026-06-10", "Objektas": o2, "Darbas": "Vejos bortų įrengimas", "Kiekis": 38.0, "Mato vnt.": "m", "Darbuotojų sk.": 4, "Prastova": "Buvo", "Prastovos priežastis / Pastabos": "Laukta betono 45 min."},
        {"Data": "2026-06-10", "Objektas": o2, "Darbas": "Šulinių remontas ar naujų įrengimas", "Kiekis": 3.0, "Mato vnt.": "vnt.", "Darbuotojų sk.": 2, "Prastova": "NE", "Prastovos priežastis / Pastabos": "Pakelti į aukštį"},
        {"Data": "2026-06-10", "Objektas": o3, "Darbas": "Pralaidų d600–d1500 įrengimas", "Kiekis": 12.0, "Mato vnt.": "m", "Darbuotojų sk.": 3, "Prastova": "NE", "Prastovos priežastis / Pastabos": "Ø600 + 2 antgaliai"},
    ]
    st.session_state.medziagos_knygute = [
        {"Data": "2026-06-09", "Objektas": o1, "Medžiaga": "Frezuotas asfaltas (pajamavimui / išvežimui)", "Kiekis": 52.8, "Mato vnt.": "t", "Šaltinis": "Norma (auto)", "Pastabos": "480 m² × 5 cm"},
        {"Data": "2026-06-09", "Objektas": o1, "Medžiaga": "Kelio bortai (15×30×100)", "Kiekis": 46.0, "Mato vnt.": "vnt.", "Šaltinis": "Knygutė", "Pastabos": "Faktiškai"},
        {"Data": "2026-06-09", "Objektas": o1, "Medžiaga": "Betonas C16/20 (bortams / pamatams)", "Kiekis": 2.8, "Mato vnt.": "m³", "Šaltinis": "Knygutė", "Pastabos": "Bortų pamatui"},
        {"Data": "2026-06-10", "Objektas": o2, "Medžiaga": "Vejos bortai (8×20×100)", "Kiekis": 38.0, "Mato vnt.": "vnt.", "Šaltinis": "Knygutė", "Pastabos": "Šaligatvis"},
        {"Data": "2026-06-10", "Objektas": o2, "Medžiaga": "Betonas C16/20 (bortams / pamatams)", "Kiekis": 1.4, "Mato vnt.": "m³", "Šaltinis": "Knygutė", "Pastabos": "Vejos bortams"},
        {"Data": "2026-06-10", "Objektas": o3, "Medžiaga": "Pralaidų vamzdis (Ø600–Ø1500)", "Kiekis": 12.0, "Mato vnt.": "m", "Šaltinis": "Knygutė", "Pastabos": "2 × 6 m"},
        {"Data": "2026-06-10", "Objektas": o3, "Medžiaga": "Žvyras / smėlis pasluoksniui", "Kiekis": 8.5, "Mato vnt.": "m³", "Šaltinis": "Knygutė", "Pastabos": "Apibėrimui"},
        {"Data": "2026-06-10", "Objektas": o3, "Medžiaga": "Geotekstilė", "Kiekis": 48.0, "Mato vnt.": "m²", "Šaltinis": "Knygutė", "Pastabos": "Atskyrimui"},
        {"Data": "2026-06-10", "Objektas": o3, "Medžiaga": "Skalda 0/45", "Kiekis": 18.0, "Mato vnt.": "t", "Šaltinis": "Knygutė", "Pastabos": "Pagrindui"},
    ]
    st.session_state.knygutes_versija += 1


# --- Vaizdai ir Gemini DI grandinė ---
def apdoroti_paveiksleli(failas, vaizdo_rezimas: str) -> tuple[Image.Image, Image.Image]:
    failas.seek(0)
    orig = ImageOps.exif_transpose(Image.open(failas)).convert("RGB")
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
    _, img = apdoroti_paveiksleli(failas, vaizdo_rezimas)
    buf = io.BytesIO()
    q = 92 if vaizdo_rezimas == "blankus" else (72 if vaizdo_rezimas == "taupus" else 88)
    img.save(buf, format="JPEG", quality=q, optimize=True)
    b = buf.getvalue()
    return b, round(len(b) / 1024)


def iskviesti_modeli(client, turinys, modelis: str) -> str:
    pask = None
    for rezimas in ("minimal", "budget0", "default"):
        try:
            cfg = {"response_mime_type": "application/json", "temperature": 0.0}
            if rezimas == "minimal":
                cfg["thinking_config"] = types.ThinkingConfig(thinking_level="minimal")
            elif rezimas == "budget0":
                cfg["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
            ats = client.models.generate_content(model=modelis, contents=turinys, config=types.GenerateContentConfig(**cfg))
            return (ats.text or "").strip()
        except Exception as e:
            pask = e
            err = str(e).lower()
            if rezimas != "default" and any(k in err for k in ("thinking", "invalid_argument", "extra_forbidden", "validation", "400")):
                continue
            raise
    raise pask


def vykdyti_per_grandine(raktas: str, pagr_modelis: str, turinys) -> tuple[dict, str]:
    client = genai.Client(api_key=raktas, http_options=types.HttpOptions(timeout=35_000))
    eile = list(dict.fromkeys([m for m in [
        pagr_modelis, "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.8-flash"
    ] if m]))

    tekstas = None
    naudotas = pagr_modelis
    pask = None
    for bandymas in range(2):
        for m in eile:
            try:
                tekstas = iskviesti_modeli(client, turinys, m)
                naudotas = m
                break
            except Exception as e:
                pask = e
                if any(k in str(e).lower() for k in ("429", "503", "504", "404", "resource_exhausted", "unavailable", "deadline", "timeout", "not_found")):
                    continue
                raise
        if tekstas is not None:
            break
        if bandymas == 0:
            time.sleep(15)

    if tekstas is None:
        raise pask
    if tekstas.startswith("```"):
        tekstas = tekstas.strip("`")
        if tekstas.startswith("json"):
            tekstas = tekstas[4:].strip()
    rez = json.loads(tekstas)
    return (rez[0] if isinstance(rez, list) and rez else rez), naudotas


def nuskaityti_ceki(img_bytes: bytes, raktas: str, pagr_modelis: str, vaizdo_rezimas: str = "standartinis") -> tuple[dict, str]:
    pap = "\n- Čekis blankus — atidžiai patikrink skaitmenis ir ar Bruto - Tara = Neto." if vaizdo_rezimas == "blankus" else ""
    uzklausa = f"""
    Iš lietuviško asfalto svėrimo čekio ištrauk duomenis. Taisyklės:
    - Sujunk perkeltą mišinio eilutę (pvz. "50/7" + "0" -> "AC 11 AN B 50/70").
    - "Sverimas 1/2": didesnis = bruto_t, mažesnis = tara_t. Kg paversk į tonas (/1000).
    - Data iš "Sverimas 2" formatu YYYY-MM-DD.
    - Ranka rašytas prastovas nurašyk į "pastabos" ir paskaičiuok trukmę į "prastova_min".{pap}
    Grąžink TIK JSON:
    {{"vaztarastis_nr":"","data":"","laikas":"","auto_nr":"","vezejas":"","iskrovimo_vieta":"","misinys":"","bruto_t":0,"tara_t":0,"neto_t":0,"prastova_min":0,"pastabos":"","pasitikejimas":95,"paaiskinimas":""}}
    """
    return vykdyti_per_grandine(raktas, pagr_modelis, [types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"), uzklausa])


def isskaidyti_uzrasa_di(tekstas: str, data_str: str, objektas_pav: str, raktas: str, pagr_modelis: str) -> tuple[dict, str]:
    darbai_txt = ", ".join([k for k in DARBU_KLASIFIKATORIUS if "Kitas" not in k])
    uzklausa = f"""
    Iš kelių darbų vadovo dienos užrašo ({data_str}, {objektas_pav}) išskaidyk atliktus darbus ir medžiagas nurašymams.
    Darbų sąrašas: {darbai_txt}.
    Užrašas: \"\"\"{tekstas}\"\"\"
    Grąžink TIK JSON:
    {{"darbai":[{{"darbas":"","kiekis":0,"mato_vnt":"m","darbuotoju_sk":0,"prastova":"NE","pastabos":""}}],"medziagos":[{{"medziaga":"","kiekis":0,"mato_vnt":"m³","pastabos":""}}]}}
    """
    return vykdyti_per_grandine(raktas, pagr_modelis, [uzklausa])


# --- Excel eksportas (6 lapai, gyvos =SUM() formulės) ir ataskaitų tekstai ---
def sugeneruoti_excel(df_cekiai, df_darbai, df_medz_bendra, vadovas_pav, padalinys_pav, storis_cm, tankis) -> bytes:
    buf = io.BytesIO()
    eks = df_cekiai.copy() if not df_cekiai.empty else pd.DataFrame(columns=STULPELIAI)
    for col in ("Tara (t)", "Bruto (t)", "Neto (t)"):
        if col in eks.columns:
            eks[col] = pd.to_numeric(eks[col], errors="coerce").fillna(0.0).round(3)
    if "Prastova (min)" in eks.columns:
        eks["Prastova (min)"] = pd.to_numeric(eks["Prastova (min)"], errors="coerce").fillna(0).astype(int)
    n_rows = len(eks)

    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        eks.to_excel(writer, index=False, sheet_name="Vaztarasciai")
        ws1 = writer.sheets["Vaztarasciai"]
        sum_row_1 = n_rows + 2
        if n_rows > 0:
            ws1.cell(row=sum_row_1, column=1, value="VISO:")
            for ic, cname in enumerate(eks.columns, start=1):
                if cname in ("Tara (t)", "Bruto (t)", "Neto (t)", "Prastova (min)"):
                    ltr = get_column_letter(ic)
                    ws1.cell(row=sum_row_1, column=ic, value=f"=SUM({ltr}2:{ltr}{n_rows + 1})")

        d_df = df_darbai.copy() if not df_darbai.empty else pd.DataFrame(columns=DARBU_STULPELIAI)
        if "Kiekis" in d_df.columns:
            d_df["Kiekis"] = pd.to_numeric(d_df["Kiekis"], errors="coerce").fillna(0.0).round(2)
        d_df.to_excel(writer, index=False, sheet_name="Dienos_darbai")

        m_df = df_medz_bendra.copy() if not df_medz_bendra.empty else pd.DataFrame(columns=MEDZIAGU_STULPELIAI)
        if "Kiekis" in m_df.columns:
            m_df["Kiekis"] = pd.to_numeric(m_df["Kiekis"], errors="coerce").fillna(0.0).round(3)
        m_df.to_excel(writer, index=False, sheet_name="Medziagu_nurasymas")

        if not eks.empty and "Mišinys" in eks.columns:
            pm = eks.groupby("Mišinys", dropna=False)["Neto (t)"].agg(Reisų_skaičius="count", Viso_tonų="sum").reset_index()
            pm["Dalis (%)"] = (pm["Viso_tonų"] / pm["Viso_tonų"].sum() * 100).round(1) if pm["Viso_tonų"].sum() > 0 else 0.0
        else:
            pm = pd.DataFrame(columns=["Mišinys", "Reisų_skaičius", "Viso_tonų", "Dalis (%)"])
        pm.to_excel(writer, index=False, sheet_name="Pagal_misini")

        if not eks.empty and "Auto Nr." in eks.columns:
            grp_c = ["Auto Nr."] + (["Vežėjas"] if "Vežėjas" in eks.columns else [])
            pa = eks.groupby(grp_c, dropna=False).agg(Reisų_skaičius=("Neto (t)", "count"), Viso_tonų=("Neto (t)", "sum"), Prastova_min=("Prastova (min)", "sum")).reset_index().sort_values(by="Viso_tonų", ascending=False)
            pa["Prastova_val"] = (pa["Prastova_min"] / 60.0).round(2)
        else:
            pa = pd.DataFrame(columns=["Auto Nr.", "Vežėjas", "Reisų_skaičius", "Viso_tonų", "Prastova_min", "Prastova_val"])
        pa.to_excel(writer, index=False, sheet_name="Pagal_transporta")

        v_neto = float(eks["Neto (t)"].sum()) if not eks.empty else 0.0
        v_pmin = int(eks["Prastova (min)"].sum()) if not eks.empty else 0
        t_plot = (v_neto / tankis) / (storis_cm / 100.0) if (tankis > 0 and storis_cm > 0) else 0.0
        pd.DataFrame([
            ("Darbų vadovas", vadovas_pav or "Nenurodytas"),
            ("Miestas / Padalinys", padalinys_pav or "Nenurodytas"),
            ("Sugeneruota", datetime.now().strftime("%Y-%m-%d %H:%M")),
            ("Asfalto reisai (vnt.)", n_rows),
            ("Viso asfalto, Neto (t)", round(v_neto, 3)),
            ("Teorinis plotas (m²)", round(t_plot, 1)),
            ("Prastovos (val.)", round(v_pmin / 60.0, 2)),
            ("Darbų įrašai knygutėje", len(d_df)),
            ("Medžiagų eilutės nurašymui", len(m_df)),
        ], columns=["Rodiklis", "Reikšmė"]).to_excel(writer, index=False, sheet_name="Inzinerine_suvestine")

        hdr_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
        hdr_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        sum_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
        sum_font = Font(name="Calibri", size=10, bold=True, color="1E293B")
        zebra = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
        body_font = Font(name="Calibri", size=10, color="1F2937")
        side = Side(style="thin", color="CBD5E1")
        bdr = Border(left=side, right=side, top=side, bottom=side)

        for lp, ws in writer.sheets.items():
            ws.freeze_panes = "A2"
            if ws.max_row > 1:
                ws.auto_filter.ref = f"A1:{get_column_letter(ws.max_column)}{ws.max_row}"
            for r in range(1, ws.max_row + 1):
                is_sum = lp == "Vaztarasciai" and n_rows > 0 and r == sum_row_1
                for c in range(1, ws.max_column + 1):
                    cell = ws.cell(row=r, column=c)
                    cell.border = bdr
                    if r == 1:
                        cell.fill, cell.font, cell.alignment = hdr_fill, hdr_font, Alignment(horizontal="center", vertical="center")
                    elif is_sum:
                        cell.fill, cell.font = sum_fill, sum_font
                        if isinstance(cell.value, str) and cell.value.startswith("=SUM"):
                            cell.number_format = "0.00"
                    else:
                        cell.font = body_font
                        if r % 2 == 1:
                            cell.fill = zebra
                        if isinstance(cell.value, float):
                            cell.number_format = "0.00"
            for col in ws.columns:
                w = max(len(str(cell.value or "")) for cell in col)
                ws.column_dimensions[col[0].column_letter].width = min(max(w + 4, 12), 42)
    return buf.getvalue()


def paruosti_1630_ataskaita(df_darbai: pd.DataFrame, vadovas_pav: str, pasirinkta_data: str = "") -> str:
    if df_darbai.empty:
        return "Darbų knygutėje įrašų dar nėra."
    d = df_darbai.copy()
    if pasirinkta_data and pasirinkta_data != "Visos datos":
        d = d[d["Data"].astype(str) == pasirinkta_data]
    if d.empty:
        return "Pasirinktai datai įrašų nerasta."
    blokai = []
    for (dat, obj), grp in d.groupby(["Data", "Objektas"], sort=True):
        eil = [f"📋 DIENOS DARBŲ ATASKAITA (16:30)", f"📅 Data: {dat}", f"📍 Objektas: {obj}", f"👷 Vadovas: {vadovas_pav or '[Įrašyti]'}", "🛠️ Atlikti darbai:"]
        prast = []
        for idx, (_, r) in enumerate(grp.iterrows(), 1):
            kiek = float(pd.to_numeric(r["Kiekis"], errors="coerce") or 0)
            darbuot = int(pd.to_numeric(r["Darbuotojų sk."], errors="coerce") or 0)
            eil.append(f"   {idx}. {r['Darbas']} — {kiek:g} {r['Mato vnt.']} (žm.: {darbuot})")
            if str(r.get("Prastova", "NE")).strip().lower() == "buvo":
                prast.append(str(r.get("Prastovos priežastis / Pastabos", "")).strip() or "Nenurodyta")
        eil.append(f"⏱️ Prastovos: Buvo — {'; '.join(prast)}" if prast else "✅ Prastovos: NE")
        blokai.append("\n".join(eil))
    return ("\n" + "-" * 38 + "\n").join(blokai)


def paruosti_zinutes_suvestine(df_cek, df_darb, df_medz, vadovas_pav, padalinys_pav, plotas_m2, storis_cm) -> str:
    eil = [f"🛣️ PAMAINOS SUVESTINĖ | {date.today().isoformat()}"]
    if vadovas_pav:
        eil.append(f"👷 Vadovas: {vadovas_pav}")
    if padalinys_pav:
        eil.append(f"📍 Padalinys: {padalinys_pav}")
    if not df_cek.empty:
        neto = pd.to_numeric(df_cek["Neto (t)"], errors="coerce").fillna(0)
        pmin = int(pd.to_numeric(df_cek["Prastova (min)"], errors="coerce").fillna(0).sum())
        eil.append(f"📦 Asfaltas: {neto.sum():.2f} t ({len(df_cek)} reisai)")
        eil.append(f"📐 Teor. plotas ({storis_cm:.1f} cm): ~{plotas_m2:,.0f} m²".replace(",", " "))
        if pmin > 0:
            eil.append(f"⏱️ Transporto prastovos: {pmin / 60.0:.2f} val. ({pmin} min.)")
    if not df_darb.empty:
        eil.append("🏗️ Darbai:")
        td = df_darb.copy()
        td["Kiekis"] = pd.to_numeric(td["Kiekis"], errors="coerce").fillna(0)
        for (darb, vnt), g in td.groupby(["Darbas", "Mato vnt."]):
            eil.append(f"   • {darb}: {g['Kiekis'].sum():g} {vnt}")
    if not df_medz.empty:
        eil.append("🧾 Nurašymui:")
        tm = df_medz.copy()
        tm["Kiekis"] = pd.to_numeric(tm["Kiekis"], errors="coerce").fillna(0)
        for (medz, vnt), g in tm.groupby(["Medžiaga", "Mato vnt."]):
            eil.append(f"   • {medz}: {g['Kiekis'].sum():.2f} {vnt}")
    return "\n".join(eil)


# ==============================================================================
# VIRŠUTINĖ ANTRAŠTĖ IR GREITA NAVIGACIJA (BE PRIVALOMOS ŠONINĖS JUOSTOS!)
# ==============================================================================
pad_txt = f" • {st.session_state.padalinys}" if st.session_state.padalinys else ""
st.markdown(
    f"""
    <div class="road-header">
        <h1>🛣️ Kelių darbų knygutė{pad_txt}</h1>
        <p>Asfalto čekiai telefonu, dienos darbų užrašai, medžiagų nurašymai ir 16:30 ataskaita.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

if st.session_state.pranesimas:
    st.success(st.session_state.pranesimas)
    st.session_state.pranesimas = ""

api_key = gauti_api_rakta()
objektu_sarasas = gauti_objektu_sarasa()
bdar_rezimas = st.session_state.bdar_rezimas
modelio_pav = st.session_state.modelio_pav
normos = st.session_state.normos

# Trumpi, telefonui pritaikyti skirtukų pavadinimai (viskas pasiekiama nykščiu!)
tab_cek, tab_knyg, tab_analize, tab_siusti, tab_nust = st.tabs([
    "📷 Čekiai",
    "📒 Knygutė",
    "📊 Analizė",
    "📤 Siųsti",
    "⚙️ Daugiau",
])

aktivus_df = pd.DataFrame(st.session_state.duomenys) if st.session_state.duomenys else pd.DataFrame(columns=STULPELIAI)
darbai_df = pd.DataFrame(st.session_state.darbai_knygute) if st.session_state.darbai_knygute else pd.DataFrame(columns=DARBU_STULPELIAI)
medz_knyg_df = pd.DataFrame(st.session_state.medziagos_knygute) if st.session_state.medziagos_knygute else pd.DataFrame(columns=MEDZIAGU_STULPELIAI)


# ==============================================================================
# 1 SKIRTUKAS: ASFALTO ČEKIAI (1-2-3 TELEFONO EIGA + MOBILIOSIOS KORTELĖS)
# ==============================================================================
with tab_cek:
    saltinis_img = st.radio(
        "1. Kaip įkelsi svėrimo čekį?",
        ["📁 Iš telefono galerijos", "📷 Fotografuoti kamera"],
        horizontal=True,
    )
    visi_ikelti = []
    if "galerijos" in saltinis_img:
        ik = st.file_uploader("Pasirink vieną ar kelis čekius", type=["jpg", "jpeg", "png"], accept_multiple_files=True, label_visibility="collapsed")
        if ik:
            visi_ikelti = list(ik)
    else:
        cam = st.camera_input("Nukreipk kamerą į čekį ir nufotografuok")
        if cam is not None:
            visi_ikelti = [cam]

    with st.expander("🔧 Nuotraukos kokybė (jei čekis blankus arba silpnas internetas)"):
        v_et = st.radio(
            "Režimas",
            ["Standartinis (1800 px)", "🔍 Blankus / peršviestas čekis", "📡 Silpnas internetas (~85 KB)"],
            horizontal=True,
            label_visibility="collapsed",
        )
    vaizdo_rezimas = "blankus" if "Blankus" in v_et else ("taupus" if "Silpnas" in v_et else "standartinis")

    if visi_ikelti:
        with st.expander(f"🖼️ Peržiūrėti įkeltas nuotraukas ({len(visi_ikelti)} vnt.)"):
            for f in visi_ikelti:
                orig_img, proc_img = apdoroti_paveiksleli(f, vaizdo_rezimas)
                if vaizdo_rezimas == "blankus":
                    p1, p2 = st.columns(2)
                    p1.image(orig_img, caption="Originalas", use_container_width=True)
                    p2.image(proc_img, caption="Po paryškinimo", use_container_width=True)
                else:
                    st.image(proc_img, caption=f.name, use_container_width=True)

    # Pagrindinis didelis mygtukas
    paleisti = st.button("🚀 2. Nuskaityti čekius", type="primary", use_container_width=True)

    if paleisti:
        if not api_key:
            st.error("Nėra Gemini API rakto — įvesk jį skirtuke **⚙️ Daugiau** arba naudok Demo pavyzdį.")
        elif not visi_ikelti:
            st.warning("Pirmiausia pasirink arba nufotografuok bent vieną čekį viršuje.")
        else:
            nauji = [f for f in visi_ikelti if f.name not in st.session_state.apdoroti_failai]
            if not nauji:
                st.info("Visi šie čekiai jau nuskaityti.")
            else:
                prog = st.progress(0, text="Skaitomi čekiai...")
                sekm = 0
                t_start = time.time()
                for i, failas in enumerate(nauji):
                    prog.progress(i / len(nauji), text=f"Skaitoma {i + 1}/{len(nauji)}: {failas.name}")
                    try:
                        t0 = time.time()
                        img_b, kb = paruosti_nuotrauka(failas, vaizdo_rezimas)
                        d, mod = nuskaityti_ceki(img_b, api_key, modelio_pav, vaizdo_rezimas)
                        bruto = round(float(d.get("bruto_t") or 0.0), 3)
                        tara = round(float(d.get("tara_t") or 0.0), 3)
                        neto = round(float(d.get("neto_t") or 0.0), 3)
                        nr = str(d.get("vaztarastis_nr") or "").strip()
                        ds = normalizuoti_data(str(d.get("data") or ""))
                        laik = str(d.get("laikas") or "").strip()
                        auto = str(d.get("auto_nr") or "").strip().upper()
                        past = str(d.get("pastabos") or "").strip()
                        pmin = skaiciuoti_prastova_min(past, d.get("prastova_min"))
                        tik = int(d.get("pasitikejimas") or 95)
                        dubl = any((nr and e["Svėrimo Nr."] == nr) or (ds and laik and auto and e["Data"] == ds and e["Laikas"] == laik and e["Auto Nr."] == auto) for e in st.session_state.duomenys)
                        pat = ivertinti_eilutes_patikra(bruto, tara, neto, past, dubl, tik)

                        st.session_state.duomenys.append({
                            "Failas": failas.name, "Svėrimo Nr.": nr, "Data": ds, "Laikas": laik,
                            "Auto Nr.": auto, "Vežėjas": str(d.get("vezejas") or "").strip(),
                            "Objektas": str(d.get("iskrovimo_vieta") or "").strip(),
                            "Mišinys": str(d.get("misinys") or "").strip(),
                            "Tara (t)": tara, "Bruto (t)": bruto, "Neto (t)": neto,
                            "Prastova (min)": pmin, "Prastova / Pastabos": past,
                            "DI tikimybė (%)": tik, "Patikra": pat,
                        })
                        st.session_state.telemetrija.append({
                            "Failas": failas.name, "Modelis": mod, "Trukmė (s)": round(time.time() - t0, 2),
                            "Dydis (KB)": kb, "Režimas": vaizdo_rezimas.capitalize(),
                            "DI tikimybė (%)": tik, "Pastaba (XAI)": str(d.get("paaiskinimas") or "OK").strip(),
                        })
                        st.session_state.apdoroti_failai.add(failas.name)
                        sekm += 1
                    except Exception as err:
                        st.error(f"Klaida skaitant {failas.name}: {err}")
                    prog.progress((i + 1) / len(nauji))
                prog.empty()
                st.session_state.editor_versija += 1
                if sekm > 0:
                    st.session_state.pranesimas = f"Nuskaityta čekių: {sekm} (per {time.time() - t_start:.1f} s)."
                    st.rerun()

    # Rezultatai arba draugiškas pradinis langas
    if st.session_state.duomenys:
        df_b = pd.DataFrame(st.session_state.duomenys)
        if bdar_rezimas:
            df_b = anonimizuoti_duomenis(df_b)

        neto_s = pd.to_numeric(df_b["Neto (t)"], errors="coerce").fillna(0)
        pmin_s = pd.to_numeric(df_b["Prastova (min)"], errors="coerce").fillna(0)
        viso_t = float(neto_s.sum())
        reisai = len(df_b)
        klaidos = int(df_b["Patikra"].astype(str).str.contains("⚠️|🔁", regex=True).sum())

        # 2×2 KPI tinklas — idealiai telpa telefone be suspaudimo
        k_a, k_b = st.columns(2)
        k_a.metric("Viso atvežta", f"{viso_t:.2f} t", f"{reisai} reis. (vid. {viso_t / reisai:.2f} t)")
        k_b.metric("Prastovos", f"{pmin_s.sum() / 60.0:.1f} val.", "Visi svoriai OK" if klaidos == 0 else f"⚠️ Įspėjimų: {klaidos}")

        if klaidos > 0:
            st.warning(f"⚠️ Rasta įrašų su svorio neatitikimu arba dublikatu ({klaidos} vnt.) — pasitikrink žemiau.")

        rodymo_tipas = st.radio(
            "Peržiūra",
            ["📱 Kortelės (patogu telefone)", "✏️ Redaguoti visą lentelę"],
            horizontal=True,
            label_visibility="collapsed",
        )

        if "Kortelės" in rodymo_tipas:
            for _, r in df_b.iterrows():
                pat = str(r["Patikra"])
                cls = "warn" if ("⚠️" in pat or "🔁" in pat) else ("note" if "📝" in pat else "ok")
                p_badge = f'<div class="mob-pill {cls}">{pat}</div>' if pat != "✅ OK" else '<div class="mob-pill">✅ Svoriai tikslūs</div>'
                past_html = f"<br>📝 {r['Prastova / Pastabos']} ({int(r['Prastova (min)'])} min.)" if str(r["Prastova / Pastabos"]).strip() else ""
                st.markdown(
                    f"""
                    <div class="mob-card {cls}">
                        <div class="mob-card-top">
                            <span>🚛 {r['Auto Nr.'] or 'Be Nr.'} • {r['Laikas'] or '—'}</span>
                            <span class="mob-card-val">{float(r['Neto (t)']):.2f} t</span>
                        </div>
                        <div class="mob-card-sub">
                            Nr. {r['Svėrimo Nr.'] or '—'} | {r['Mišinys'] or '—'}<br>
                            {r['Vežėjas'] or '—'} • Bruto {float(r['Bruto (t)']):.2f} / Tara {float(r['Tara (t)']):.2f} t{past_html}
                        </div>
                        {p_badge}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            aktivus_df = df_b.copy()
        else:
            st.caption("Pataisęs skaičius lentelėje, paspausk **💾 Išsaugoti pakeitimus**.")
            red_df = st.data_editor(
                df_b,
                key=f"editor_{st.session_state.editor_versija}_{bdar_rezimas}",
                num_rows="dynamic",
                use_container_width=True,
                column_config={
                    "Tara (t)": st.column_config.NumberColumn(format="%.2f"),
                    "Bruto (t)": st.column_config.NumberColumn(format="%.2f"),
                    "Neto (t)": st.column_config.NumberColumn(format="%.2f"),
                    "DI tikimybė (%)": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d %%"),
                },
            )
            if st.button("💾 Išsaugoti lentelės pakeitimus", use_container_width=True):
                st.session_state.duomenys = red_df.to_dict("records")
                st.session_state.editor_versija += 1
                st.session_state.pranesimas = "Čekių lentelė atnaujinta."
                st.rerun()
            aktivus_df = red_df.copy()

        # Kompaktiška suvestinė pagal mišinį
        if aktivus_df["Mišinys"].astype(str).str.strip().any():
            with st.expander("🧱 Suvestinė pagal asfalto mišinį"):
                tdf = aktivus_df.copy()
                tdf["Neto (t)"] = pd.to_numeric(tdf["Neto (t)"], errors="coerce").fillna(0)
                pm = tdf.groupby("Mišinys", dropna=False)["Neto (t)"].agg(Reisai="count", Tonos="sum").reset_index()
                st.dataframe(pm, use_container_width=True, hide_index=True)

        if st.button("🗑️ Išvalyti čekių sąrašą", use_container_width=True):
            st.session_state.duomenys = []
            st.session_state.apdoroti_failai = set()
            st.session_state.telemetrija = []
            st.session_state.editor_versija += 1
            st.rerun()
    else:
        st.info("👆 Nufotografuok arba įkelk asfalto svėrimo čekį — programa pati suskaičiuos tonas, patikrins svorius ir perskaitys prastovas.")
        d1, d2 = st.columns(2)
        if d1.button("🧪 Demo: 3 čekiai", use_container_width=True):
            ikelti_demo_realus()
            st.rerun()
        if d2.button("🏗️ Demo: Pilna pamaina", use_container_width=True):
            ikelti_demo_pamaina()
            st.rerun()


# ==============================================================================
# 2 SKIRTUKAS: DARBŲ UŽRAŠŲ KNYGUTĖ IR NURAŠYMAI (GREITAS ĮVEDIMAS TELEFONU)
# ==============================================================================
with tab_knyg:
    # 1. Data ir Objektas vienoje švarioje eilutėje
    h1, h2 = st.columns([1, 1.6])
    with h1:
        knyg_data_str = st.date_input("📅 Data", value=date.today(), key="knyg_data").isoformat()
    with h2:
        knyg_obj_pas = st.selectbox("📍 Objektas", options=objektu_sarasas + ["➕ Įvesti naują..."], key="knyg_obj")
    if knyg_obj_pas == "➕ Įvesti naują...":
        knyg_obj = st.text_input("Įrašyk objekto pavadinimą", placeholder="Pvz., Pagrindinė g.").strip() or "Nenurodytas objektas"
    else:
        knyg_obj = knyg_obj_pas

    # 2. Pasirinkimas vienu paspaudimu: Darbas / Medžiaga / Laisvas sakinys (DI)
    knyg_rež = st.radio(
        "Ką nori įrašyti?",
        ["🛠️ Darbas", "🧱 Medžiaga", "🎙️ Sakiniu (DI)"],
        horizontal=True,
    )

    if "Darbas" in knyg_rež:
        greitas = st.radio("Dažniausi darbai (1 paspaudimas):", GREITIEJI_DARBAI, horizontal=True)
        if greitas == "Visi kiti darbai...":
            pas_darbas = st.selectbox("Pasirink iš pilno sąrašo", list(DARBU_KLASIFIKATORIUS.keys()))
        else:
            pas_darbas = greitas

        kitas_darb = ""
        if "Kitas darbas" in pas_darbas:
            kitas_darb = st.text_input("Įrašyk darbo pavadinimą", placeholder="Pvz., Kelio ženklų montavimas")

        with st.form("mob_darbas_form", clear_on_submit=True):
            q1, q2 = st.columns([1.3, 1])
            d_kiekis = q1.number_input(f"Kiekis ({DARBU_KLASIFIKATORIUS.get(pas_darbas, 'vnt.')})", min_value=0.0, value=0.0, step=1.0)
            d_zm = q2.number_input("Darbuotojų sk.", min_value=0, max_value=50, value=3, step=1)
            p1, p2 = st.columns([0.9, 1.8])
            d_prast = p1.selectbox("Prastova", ["NE", "Buvo"])
            d_past = p2.text_input("Pastaba / prastovos priežastis", placeholder="Pvz., PK 0+20–0+60")
            auto_m = st.checkbox("⚡ Automatiškai priskaičiuoti medžiagas nurašymui", value=True)
            ok_d = st.form_submit_button("✅ Įrašyti darbą į knygutę", type="primary", use_container_width=True)

        if ok_d:
            gal_d = kitas_darb.strip() if ("Kitas darbas" in pas_darbas and kitas_darb.strip()) else pas_darbas
            if d_kiekis <= 0:
                st.warning("Įvesk kiekį didesnį nei 0.")
            else:
                st.session_state.darbai_knygute.append({
                    "Data": knyg_data_str, "Objektas": knyg_obj, "Darbas": gal_d,
                    "Kiekis": round(float(d_kiekis), 2), "Mato vnt.": DARBU_KLASIFIKATORIUS.get(pas_darbas, "vnt."),
                    "Darbuotojų sk.": int(d_zm), "Prastova": d_prast,
                    "Prastovos priežastis / Pastabos": d_past.strip(),
                })
                auto_sk = 0
                if auto_m:
                    for nm in apskaiciuoti_normatyvines_medziagas(knyg_data_str, knyg_obj, gal_d, float(d_kiekis), normos):
                        st.session_state.medziagos_knygute.append(nm)
                        auto_sk += 1
                st.session_state.knygutes_versija += 1
                st.session_state.pranesimas = f"Įrašyta: {gal_d} — {d_kiekis:g} {DARBU_KLASIFIKATORIUS.get(pas_darbas, '')}" + (f" (+{auto_sk} nurašymo eil.)" if auto_sk else "")
                st.rerun()

    elif "Medžiaga" in knyg_rež:
        gr_m = st.radio("Dažniausios medžiagos:", GREITOSIOS_MEDZIAGOS, horizontal=True)
        if gr_m == "Visos kitos medžiagos...":
            pas_m = st.selectbox("Pasirink iš katalogo", list(MEDZIAGU_KATALOGAS.keys()))
        else:
            pas_m = gr_m

        kita_m = ""
        if "Kita medžiaga" in pas_m:
            kita_m = st.text_input("Įrašyk medžiagos pavadinimą", placeholder="Pvz., Pralaidos galvutė Ø600")

        with st.form("mob_medz_form", clear_on_submit=True):
            mc1, mc2 = st.columns([1.3, 1])
            m_kiekis = mc1.number_input("Faktinis kiekis", min_value=0.0, value=0.0, step=0.5)
            m_vnt = mc2.text_input("Mato vnt.", value=MEDZIAGU_KATALOGAS.get(pas_m, "vnt."))
            m_past = st.text_input("Pastaba / čekio Nr.", placeholder="Pvz., Bortų pamatui")
            ok_m = st.form_submit_button("✅ Įrašyti medžiagą nurašymui", type="primary", use_container_width=True)

        if ok_m:
            gal_m = kita_m.strip() if ("Kita medžiaga" in pas_m and kita_m.strip()) else pas_m
            if m_kiekis <= 0:
                st.warning("Įvesk kiekį didesnį nei 0.")
            else:
                st.session_state.medziagos_knygute.append({
                    "Data": knyg_data_str, "Objektas": knyg_obj, "Medžiaga": gal_m,
                    "Kiekis": round(float(m_kiekis), 3), "Mato vnt.": m_vnt.strip() or "vnt.",
                    "Šaltinis": "Knygutė", "Pastabos": m_past.strip(),
                })
                st.session_state.knygutes_versija += 1
                st.session_state.pranesimas = f"Medžiaga įrašyta: {gal_m} — {m_kiekis:g} {m_vnt}"
                st.rerun()

    else:
        st.caption("Telefono klaviatūroje spausk 🎙️ mikrofoną ir tiesiog pasakyk, ką padarėte per dieną:")
        uzrasas = st.text_area(
            "Laisvas užrašas",
            placeholder="Pvz.: 4 vyrai sudėjo 42 m vejos bortų, nufrezavo 240 m2, sunaudojom 2,5 m3 betono ir 14 t skaldos, buvo 45 min prastova dėl technikos.",
            height=95,
            label_visibility="collapsed",
        )
        auto_di = st.checkbox("⚡ Jei nepaminėjau medžiagų, pridėti pagal normas", value=True)
        if st.button("✨ Išskaidyti į knygutę (DI)", type="primary", use_container_width=True):
            if not api_key:
                st.error("Trūksta Gemini API rakto — įvesk jį skirtuke **⚙️ Daugiau**.")
            elif not uzrasas.strip():
                st.warning("Įrašyk arba padiktuok sakinį.")
            else:
                with st.spinner("DI tvarko užrašą..."):
                    try:
                        t0 = time.time()
                        rez, mod = isskaidyti_uzrasa_di(uzrasas, knyg_data_str, knyg_obj, api_key, modelio_pav)
                        pd_cnt = pm_cnt = 0
                        di_medz = rez.get("medziagos") or []
                        for it in rez.get("darbai") or []:
                            dp = str(it.get("darbas") or "").strip()
                            if not dp:
                                continue
                            kk = round(float(it.get("kiekis") or 0.0), 2)
                            st.session_state.darbai_knygute.append({
                                "Data": knyg_data_str, "Objektas": knyg_obj, "Darbas": dp, "Kiekis": kk,
                                "Mato vnt.": str(it.get("mato_vnt") or DARBU_KLASIFIKATORIUS.get(dp, "vnt.")),
                                "Darbuotojų sk.": int(it.get("darbuotoju_sk") or 0),
                                "Prastova": "Buvo" if str(it.get("prastova") or "").lower().startswith("b") else "NE",
                                "Prastovos priežastis / Pastabos": str(it.get("pastabos") or "").strip(),
                            })
                            pd_cnt += 1
                            if auto_di and not di_medz:
                                for nm in apskaiciuoti_normatyvines_medziagas(knyg_data_str, knyg_obj, dp, kk, normos):
                                    st.session_state.medziagos_knygute.append(nm)
                                    pm_cnt += 1
                        for mi in di_medz:
                            mp = str(mi.get("medziaga") or "").strip()
                            if not mp:
                                continue
                            st.session_state.medziagos_knygute.append({
                                "Data": knyg_data_str, "Objektas": knyg_obj, "Medžiaga": mp,
                                "Kiekis": round(float(mi.get("kiekis") or 0.0), 2),
                                "Mato vnt.": str(mi.get("mato_vnt") or "vnt."),
                                "Šaltinis": "DI užrašas", "Pastabos": str(mi.get("pastabos") or "").strip(),
                            })
                            pm_cnt += 1
                        st.session_state.telemetrija.append({
                            "Failas": f"uzrasas_{knyg_data_str}", "Modelis": mod, "Trukmė (s)": round(time.time() - t0, 2),
                            "Dydis (KB)": 1, "Režimas": "Teksto DI", "DI tikimybė (%)": 98, "Pastaba (XAI)": f"Darbai: {pd_cnt}, medž.: {pm_cnt}",
                        })
                        st.session_state.knygutes_versija += 1
                        st.session_state.pranesimas = f"Pridėta darbų: {pd_cnt}, medžiagų: {pm_cnt}."
                        st.rerun()
                    except Exception as e:
                        st.error(f"Nepavyko išskaidyti: {e}")

    st.divider()

    # 3. Užrašų knygutės peržiūra (kortelės + bendra nurašymų suvestinė)
    bendra_medz_df = sujungti_medziagas_nurasymui(aktivus_df, medz_knyg_df)
    if st.session_state.darbai_knygute or not bendra_medz_df.empty:
        visi_obj_f = sorted(set([e["Objektas"] for e in st.session_state.darbai_knygute if e.get("Objektas")] + (bendra_medz_df["Objektas"].unique().tolist() if not bendra_medz_df.empty else [])))
        f_obj = st.selectbox("🔎 Rodyti pagal objektą", ["Visi objektai"] + visi_obj_f)

        if st.session_state.darbai_knygute:
            st.subheader("📝 Mano dienos darbai")
            d_all = pd.DataFrame(st.session_state.darbai_knygute)
            d_show = d_all if f_obj == "Visi objektai" else d_all[d_all["Objektas"] == f_obj]
            for _, r in d_show.iloc[::-1].iterrows():
                cls = "note" if str(r["Prastova"]).lower() == "buvo" else "ok"
                pr_txt = f"<div class='mob-pill note'>⏱️ Prastova: {r['Prastovos priežastis / Pastabos'] or 'Buvo'}</div>" if cls == "note" else (f"<div class='mob-pill'>💬 {r['Prastovos priežastis / Pastabos']}</div>" if str(r["Prastovos priežastis / Pastabos"]).strip() else "")
                st.markdown(
                    f"""
                    <div class="mob-card {cls}">
                        <div class="mob-card-top">
                            <span>{r['Darbas']}</span>
                            <span class="mob-card-val">{float(r['Kiekis']):g} {r['Mato vnt.']}</span>
                        </div>
                        <div class="mob-card-sub">📅 {r['Data']} • 📍 {r['Objektas']} • 👷 {int(r['Darbuotojų sk.'])} žm.</div>
                        {pr_txt}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with st.expander("✏️ Redaguoti arba trinti darbų eilutes"):
                ed_d = st.data_editor(d_all, key=f"ed_d_{st.session_state.knygutes_versija}", num_rows="dynamic", use_container_width=True)
                if st.button("💾 Išsaugoti darbų pakeitimus", use_container_width=True):
                    st.session_state.darbai_knygute = ed_d.to_dict("records")
                    st.session_state.knygutes_versija += 1
                    st.rerun()
                darbai_df = ed_d.copy()

        if not bendra_medz_df.empty:
            st.subheader("🧾 Medžiagos nurašymui (su asfaltu iš čekių)")
            bm = bendra_medz_df if f_obj == "Visi objektai" else bendra_medz_df[bendra_medz_df["Objektas"] == f_obj]
            if not bm.empty:
                suv = bm.groupby(["Objektas", "Medžiaga", "Mato vnt."], as_index=False)["Kiekis"].sum().sort_values(["Objektas", "Medžiaga"])
                for _, r in suv.iterrows():
                    st.markdown(
                        f"""
                        <div class="mob-card">
                            <div class="mob-card-top">
                                <span>🧱 {r['Medžiaga']}</span>
                                <span class="mob-card-val">{float(r['Kiekis']):.2f} {r['Mato vnt.']}</span>
                            </div>
                            <div class="mob-card-sub">📍 {r['Objektas']}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
            if st.session_state.medziagos_knygute:
                with st.expander("✏️ Redaguoti rankines medžiagų eilutes"):
                    ed_m = st.data_editor(pd.DataFrame(st.session_state.medziagos_knygute), key=f"ed_m_{st.session_state.knygutes_versija}", num_rows="dynamic", use_container_width=True)
                    if st.button("💾 Išsaugoti medžiagų pakeitimus", use_container_width=True):
                        st.session_state.medziagos_knygute = ed_m.to_dict("records")
                        st.session_state.knygutes_versija += 1
                        st.rerun()
                    medz_knyg_df = ed_m.copy()

        if st.button("🧹 Išvalyti visą knygutę", use_container_width=True):
            st.session_state.darbai_knygute = []
            st.session_state.medziagos_knygute = []
            st.session_state.knygutes_versija += 1
            st.rerun()
    else:
        st.info("👆 Užsirašyk pirmą dienos darbą ar medžiagą viršuje — arba paspausk **🧪 Demo knygutė**, kad pamatytum pavyzdį.")
        if st.button("🧪 Demo knygutė (pavyzdys)", use_container_width=True):
            ikelti_demo_knygute()
            st.rerun()


# ==============================================================================
# 3 SKIRTUKAS: LOGISTIKA IR STORIO SKAIČIUOKLĖ
# ==============================================================================
with tab_analize:
    if aktivus_df.empty:
        st.info("Skirtuke **📷 Čekiai** nuskaityk čekius arba užkrauk Demo, kad matytum grafikus ir storio skaičiuoklę.")
        storis_cm, tankis, teorinis_plotas_m2 = 4.0, 2.40, 0.0
    else:
        graf_df = skaiciuoti_tiekimo_tarpus(aktivus_df)
        graf_df["Neto (t)"] = pd.to_numeric(graf_df["Neto (t)"], errors="coerce").fillna(0)
        graf_df["Prastova (min)"] = pd.to_numeric(graf_df["Prastova (min)"], errors="coerce").fillna(0)
        graf_df["Kaupiamasis_t"] = graf_df["Neto (t)"].cumsum()
        graf_df["Reisas"] = graf_df["Laikas"].replace("", "—") + " " + graf_df["Auto Nr."]
        graf_df["Ritmas"] = graf_df["Tarpas (min)"].apply(lambda m: f"Spraga >{KLOTUVO_TARPO_RIBA_MIN} min" if m > KLOTUVO_TARPO_RIBA_MIN else "Sklandus")

        spragos = graf_df[graf_df["Tarpas (min)"] > KLOTUVO_TARPO_RIBA_MIN]
        if not spragos.empty:
            st.warning(f"⏱️ Užfiksuotos **{len(spragos)}** tiekimo spragos >{KLOTUVO_TARPO_RIBA_MIN} min. (maks. **{int(spragos['Tarpas (min)'].max())} min.**).")

        st.subheader("⏱️ Asfalto tiekimo ritmas")
        bar = alt.Chart(graf_df).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
            x=alt.X("Reisas:N", sort=None, title="Reisas"),
            y=alt.Y("Neto (t):Q", title="Krovinys (t)"),
            color=alt.Color("Ritmas:N", scale=alt.Scale(domain=["Sklandus", f"Spraga >{KLOTUVO_TARPO_RIBA_MIN} min"], range=["#334155", "#DC2626"]), legend=alt.Legend(orient="top")),
            tooltip=["Laikas", "Auto Nr.", "Neto (t)", "Tarpas (min)", "Prastova / Pastabos"],
        )
        line = alt.Chart(graf_df).mark_line(color="#D97706", strokeWidth=3, point=True).encode(
            x=alt.X("Reisas:N", sort=None),
            y=alt.Y("Kaupiamasis_t:Q", title="Iš viso (t)"),
        )
        st.altair_chart((bar + line).resolve_scale(y="independent").properties(height=300), use_container_width=True)

        st.subheader("🚛 Kiekiai pagal transportą")
        auto_suv = graf_df.groupby(["Auto Nr.", "Vežėjas"], as_index=False).agg(Viso_t=("Neto (t)", "sum"), Reisai=("Neto (t)", "count")).sort_values("Viso_t", ascending=False)
        st.altair_chart(
            alt.Chart(auto_suv).mark_bar(cornerRadiusTopRight=5, cornerRadiusBottomRight=5).encode(
                x=alt.X("Viso_t:Q", title="Tonos (t)"),
                y=alt.Y("Auto Nr.:N", sort="-x", title="Auto"),
                color=alt.Color("Vežėjas:N", legend=alt.Legend(orient="top")),
                tooltip=["Auto Nr.", "Vežėjas", "Reisai", "Viso_t"],
            ).properties(height=250),
            use_container_width=True,
        )

        st.divider()
        st.subheader("📐 Ploto ir faktinio storio skaičiuoklė")
        bendras_sv = float(graf_df["Neto (t)"].sum())
        s1, s2 = st.columns(2)
        storis_cm = s1.number_input("Projektinis storis (cm)", min_value=1.0, max_value=30.0, value=4.0, step=0.5)
        tankis = s2.number_input("Asfalto tankis (t/m³)", min_value=2.0, max_value=2.7, value=2.40, step=0.02)
        s3, s4 = st.columns(2)
        ilgis_m = s3.number_input("Faktinis paklotas ilgis (m)", min_value=0.0, value=100.0, step=10.0)
        plotis_m = s4.number_input("Faktinis plotis (m)", min_value=0.0, value=6.5, step=0.5)

        teorinis_plotas_m2 = (bendras_sv / tankis) / (storis_cm / 100.0) if (tankis > 0 and storis_cm > 0) else 0.0
        fakt_plotas = ilgis_m * plotis_m
        r1, r2 = st.columns(2)
        r1.metric("Teorinis plotas", f"{teorinis_plotas_m2:,.0f} m²".replace(",", " "), f"esant {storis_cm:.1f} cm")
        if fakt_plotas > 0:
            fakt_storis = (bendras_sv / tankis) / fakt_plotas * 100.0
            proj_t = fakt_plotas * (storis_cm / 100.0) * tankis
            sk_t = bendras_sv - proj_t
            r2.metric("Faktinis vid. storis", f"{fakt_storis:.2f} cm", f"{fakt_storis - storis_cm:+.2f} cm ({sk_t:+.2f} t)", delta_color="inverse")
        else:
            r2.metric("Faktinis storis", "Įvesk ilgį ir plotį")


# ==============================================================================
# 4 SKIRTUKAS: SIŲSTI (16:30 ATASKAITA, ŽINUTĖ, EXCEL IR PAMAINOS ATKŪRIMAS)
# ==============================================================================
with tab_siusti:
    bendra_medz_df = sujungti_medziagas_nurasymui(aktivus_df, medz_knyg_df)

    # 1. Excel eksportas (svarbiausias mygtukas viršuje!)
    if not aktivus_df.empty or not darbai_df.empty or not bendra_medz_df.empty:
        excel_b = sugeneruoti_excel(
            aktivus_df, darbai_df, bendra_medz_df,
            st.session_state.darbu_vadovas, st.session_state.padalinys,
            storis_cm, tankis,
        )
        st.download_button(
            "📥 Atsisiųsti pilną Excel ataskaitą (6 lapai, .xlsx)",
            data=excel_b,
            file_name=f"keliu_darbu_suvestine_{date.today().isoformat()}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
            use_container_width=True,
        )
        st.caption("Išsisaugok šį failą vakare — rytoj galėsi jį įkelti žemiau ir tęsti darbą be dublikatų.")

        st.subheader("🕓 16:30 dienos darbų ataskaita")
        datos_1630 = ["Visos datos"] + sorted(darbai_df["Data"].astype(str).unique().tolist(), reverse=True) if not darbai_df.empty else ["Visos datos"]
        pas_d = st.selectbox("Data", datos_1630, label_visibility="collapsed")
        st.code(paruosti_1630_ataskaita(darbai_df, st.session_state.darbu_vadovas, pas_d), language="text")

        st.subheader("💬 Žinutė į Messenger / Viber / El. paštą")
        st.code(
            paruosti_zinutes_suvestine(aktivus_df, darbai_df, bendra_medz_df, st.session_state.darbu_vadovas, st.session_state.padalinys, teorinis_plotas_m2, storis_cm),
            language="text",
        )
    else:
        st.info("Dar nėra įrašų eksportui. Nuskaityk čekius (📷) arba įrašyk darbus knygutėje (📒).")

    st.divider()
    st.subheader("📂 Pratęsti ankstesnę dieną (įkelti išsaugotą .xlsx)")
    xlsx_up = st.file_uploader("Pasirink anksčiau atsisiųstą .xlsx failą", type=["xlsx"], key="restore_xlsx")
    if xlsx_up is not None and st.button("📥 Atkurti įrašus iš Excel", use_container_width=True):
        try:
            pc, prc, pd_c, pm_c = ikelti_is_excel(xlsx_up)
            st.session_state.pranesimas = f"Atkurta: čekiai +{pc} (praleista dubl.: {prc}), darbai +{pd_c}, medžiagos +{pm_c}."
            st.rerun()
        except Exception as e:
            st.error(f"Nepavyko perskaityti failo: {e}")


# ==============================================================================
# 5 SKIRTUKAS: NUSTATYMAI, OBJEKTŲ SĄRAŠAS IR TECHNINĖ ANALIZĖ GYNIMUI
# ==============================================================================
with tab_nust:
    st.subheader("👤 Mano profilis ir objektai")
    c_p1, c_p2 = st.columns(2)
    st.session_state.darbu_vadovas = c_p1.text_input("Darbų vadovas", value=st.session_state.darbu_vadovas, placeholder="Vardas Pavardė")
    st.session_state.padalinys = c_p2.text_input("Miestas / Padalinys", value=st.session_state.padalinys, placeholder="Pvz., Kauno padalinys")

    st.session_state.objektu_tekstas = st.text_area(
        "📍 Mano objektų sąrašas (po vieną eilutėje — kiekvienas kolega įsirašo savo)",
        value=st.session_state.objektu_tekstas,
        height=130,
    )

    st.session_state.bdar_rezimas = st.toggle(
        "🔒 BDAR / Viešos demonstracijos režimas (uždengia automobilių numerius)",
        value=st.session_state.bdar_rezimas,
    )

    with st.expander("⚙️ Medžiagų išeigos normos nurašymams"):
        n1, n2 = st.columns(2)
        st.session_state.normos["kelio_borto_betonas"] = n1.number_input("Kelio bortui betono (m³/m)", 0.01, 0.20, float(normos["kelio_borto_betonas"]), 0.005, format="%.3f")
        st.session_state.normos["vejos_borto_betonas"] = n2.number_input("Vejos bortui betono (m³/m)", 0.01, 0.15, float(normos["vejos_borto_betonas"]), 0.005, format="%.3f")
        n3, n4 = st.columns(2)
        st.session_state.normos["frezavimo_gylis_cm"] = n3.number_input("Frezavimo gylis (cm)", 1.0, 20.0, float(normos["frezavimo_gylis_cm"]), 0.5)
        st.session_state.normos["frezato_tankis"] = n4.number_input("Frezato tankis (t/m³)", 1.5, 2.5, float(normos["frezato_tankis"]), 0.05)
        n5, n6 = st.columns(2)
        st.session_state.normos["pralaidos_smelis"] = n5.number_input("Pralaidai smėlio (m³/m)", 0.1, 3.0, float(normos["pralaidos_smelis"]), 0.1)
        st.session_state.normos["pralaidos_geotekstile"] = n6.number_input("Pralaidai geotekstilės (m²/m)", 1.0, 10.0, float(normos["pralaidos_geotekstile"]), 0.5)

    with st.expander("🔑 DI ir API nustatymai"):
        if not gauti_api_rakta():
            st.session_state.user_api_key = st.text_input("Gemini API raktas", value=st.session_state.user_api_key, type="password")
        else:
            st.success("✅ Gemini API raktas prijungtas (Streamlit Secrets).")
        st.session_state.modelio_pav = st.text_input("Pagrindinis DI modelis", value=st.session_state.modelio_pav).strip()
        st.caption("Atsarginė grandinė: 3.5-flash-lite → 3.1-flash-lite → 3.7-flash → 3.6-flash → 3.8-flash.")

    with st.expander("🧪 Demo scenarijai pristatymui / bandymams"):
        dm1, dm2, dm3 = st.columns(3)
        if dm1.button("3 čekiai (66 t)", use_container_width=True):
            ikelti_demo_realus()
            st.rerun()
        if dm2.button("7 reisai + klaida", use_container_width=True):
            ikelti_demo_pamaina()
            st.rerun()
        if dm3.button("Darbų knygutė", use_container_width=True):
            ikelti_demo_knygute()
            st.rerun()

    st.divider()
    st.subheader("🎓 Techninė analizė ir gynimo rodikliai")
    palyg = pd.DataFrame([
        {"Metrika": "Baziniai 4 laukai", "EasyOCR + OpenCV (offline)": "83,3 %", "Gemini 3.5 Flash-Lite": "100,0 %"},
        {"Metrika": "Pilna 11 laukų schema", "EasyOCR + OpenCV (offline)": "30,3 %", "Gemini 3.5 Flash-Lite": "100,0 %"},
        {"Metrika": "F1 balas (33 laukai)", "EasyOCR + OpenCV (offline)": "0,444", "Gemini 3.5 Flash-Lite": "1,000"},
        {"Metrika": "Rankraštinės prastovos", "EasyOCR + OpenCV (offline)": "0 %", "Gemini 3.5 Flash-Lite": "100 %"},
        {"Metrika": "Laikas 1 čekiui", "EasyOCR + OpenCV (offline)": "~12,0 s", "Gemini 3.5 Flash-Lite": "2,3 s"},
    ])
    st.dataframe(palyg, use_container_width=True, hide_index=True)

    if st.session_state.telemetrija:
        st.markdown("**🔍 DI sesijos telemetrija (XAI)**")
        st.dataframe(pd.DataFrame(st.session_state.telemetrija), use_container_width=True, hide_index=True)

    st.caption("LIKTECH semestro projektas | Dalykas: P176B041 Dirbtinis intelektas | Dėstytojas: doc. dr. L. Kairiūkštis")

# --- FAILO PABAIGA ---
