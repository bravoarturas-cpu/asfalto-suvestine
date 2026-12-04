import base64
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import gspread
import pandas as pd
import streamlit as st
from google.oauth2.service_account import Credentials
from PIL import Image, ImageOps

try:
    import pytesseract
except ImportError:
    pytesseract = None

try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None
    types = None

st.set_page_config(
    page_title="Kelių darbų knygutė",
    page_icon="🛣️",
    layout="centered",
    initial_sidebar_state="collapsed",
)

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

DARBU_SARASAS = [
    "Asfalto frezavimas",
    "Asfaltavimas",
    "Pagrindo įrengimas / stabilizavimas",
    "Bortų keitimas / statymas",
    "Pralaidų montavimas",
    "Duobių remontas",
    "Trinkelių klojimas",
    "Kitas darbas",
]

DARBU_VNT_SARASAS = ["m²", "m", "m³", "t", "vnt.", "val."]

MEDZIAGU_SARASAS = [
    "AC 11 surf",
    "AC 16 bin",
    "AC 22 base",
    "SMA 11",
    "Skalda 0/32",
    "Skalda 0/45",
    "Bituminė emulsija",
    "Cementas",
    "Kelio bortai",
    "Vejos bortai",
    "Kita medžiaga",
]

VNT_SARASAS = ["t", "m³", "m²", "vnt.", "l", "kg"]


def now_lt() -> datetime:
    try:
        return datetime.now(ZoneInfo("Europe/Vilnius"))
    except Exception:
        return datetime.now(timezone(timedelta(hours=2)))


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
            linear-gradient(180deg, rgba(12, 15, 20, 0.64) 0%, rgba(12, 15, 20, 0.78) 100%),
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
        padding-top: 1.1rem;
        padding-bottom: 4rem;
    }}

    div[data-testid="stVerticalBlockBorderWrapper"] {{
        background-color: rgba(18, 22, 29, 0.80) !important;
        border: 1px solid rgba(255, 255, 255, 0.18) !important;
        border-radius: 14px;
        padding: 0.45rem 0.6rem;
        margin-bottom: 0.75rem;
    }}

    .stButton > button {{
        min-height: 3.3rem;
        border-radius: 14px;
        font-weight: 600;
        font-size: 1.02rem;
    }}

    .stButton > button[kind="secondary"] {{
        background-color: rgba(34, 41, 54, 0.92) !important;
        border: 1px solid rgba(255, 255, 255, 0.25) !important;
        color: #ffffff !important;
    }}
    .stButton > button[kind="secondary"]:hover {{
        background-color: rgba(48, 58, 76, 0.98) !important;
        border-color: rgba(255, 255, 255, 0.45) !important;
    }}
    .stButton > button p {{
        color: #ffffff !important;
    }}

    /* Visas tekstas ant tamsaus fono – ryškiai baltas */
    h1, h2, h3, label,
    [data-testid="stMetricValue"],
    [data-testid="stMetricLabel"],
    [data-testid="stCaptionContainer"],
    [data-testid="stMarkdownContainer"] p,
    [data-testid="stMarkdownContainer"] strong,
    [data-testid="stMarkdownContainer"] em,
    [data-testid="stMarkdownContainer"] li,
    [data-testid="stRadio"] label,
    [data-testid="stExpander"] summary,
    [data-testid="stExpander"] summary p {{
        color: #f3f5f8 !important;
    }}

    /* Įspėjimų ir sėkmės juostelės (šviesus fonas -> tamsus tekstas) */
    [data-testid="stAlert"] p,
    [data-testid="stAlert"] strong,
    [data-testid="stAlert"] span {{
        color: #111827 !important;
    }}
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource(show_spinner=False)
def get_spreadsheet():
    if "gcp_service_account" not in st.secrets or "spreadsheet_url" not in st.secrets:
        return None
    try:
        info = dict(st.secrets["gcp_service_account"])
        if "private_key" in info:
            info["private_key"] = info["private_key"].replace("\\n", "\n")
        creds = Credentials.from_service_account_info(info, scopes=SCOPES)
        client = gspread.authorize(creds)
        return client.open_by_url(st.secrets["spreadsheet_url"])
    except Exception as exc:
        st.error(f"Google Sheets prisijungimo klaida: {exc}")
        return None


def init_state() -> None:
    if "page" not in st.session_state:
        st.session_state.page = "home"
    if "local_db" not in st.session_state:
        st.session_state.local_db = {
            "Vaztarasciai": [],
            "Atlikti_darbai": [],
            "Sunaudotos_medziagos": [],
        }
    if "ocr_prefill" not in st.session_state:
        st.session_state.ocr_prefill = {}
    if "work_row_counter" not in st.session_state:
        st.session_state.work_row_counter = 1
    if "work_rows" not in st.session_state:
        st.session_state.work_rows = [1]
    if "work_obj_input" not in st.session_state:
        st.session_state.work_obj_input = ""
    if "work_audio_key" not in st.session_state:
        st.session_state.work_audio_key = 0
    if "mat_row_counter" not in st.session_state:
        st.session_state.mat_row_counter = 1
    if "mat_rows" not in st.session_state:
        st.session_state.mat_rows = [1]
    if "mat_obj_input" not in st.session_state:
        st.session_state.mat_obj_input = ""
    if "mat_audio_key" not in st.session_state:
        st.session_state.mat_audio_key = 0
    if "flash_msg" not in st.session_state:
        st.session_state.flash_msg = ""


def load_records(sheet_name: str) -> pd.DataFrame:
    sh = get_spreadsheet()
    if sh is not None:
        try:
            ws = sh.worksheet(sheet_name)
            data = ws.get_all_records()
            return pd.DataFrame(data)
        except Exception as exc:
            st.error(f"Nepavyko nuskaityti lapo „{sheet_name}“: {exc}")
            return pd.DataFrame()
    return pd.DataFrame(st.session_state.local_db[sheet_name])


def append_record(sheet_name: str, row_dict: dict) -> bool:
    sh = get_spreadsheet()
    if sh is not None:
        try:
            ws = sh.worksheet(sheet_name)
            ws.append_row(list(row_dict.values()), value_input_option="USER_ENTERED")
            return True
        except Exception as exc:
            st.error(f"Nepavyko įrašyti į „Google Sheets“: {exc}")
            return False
    st.session_state.local_db[sheet_name].append(row_dict)
    return True


def append_records_batch(sheet_name: str, rows: list[dict]) -> bool:
    if not rows:
        return False
    sh = get_spreadsheet()
    if sh is not None:
        try:
            ws = sh.worksheet(sheet_name)
            ws.append_rows([list(r.values()) for r in rows], value_input_option="USER_ENTERED")
            return True
        except Exception as exc:
            st.error(f"Nepavyko įrašyti į „Google Sheets“: {exc}")
            return False
    st.session_state.local_db[sheet_name].extend(rows)
    return True


def parse_waybill_ocr(image_file) -> dict:
    if pytesseract is None:
        return {"raw": "OCR biblioteka neįdiegta."}
    img = Image.open(image_file)
    img = ImageOps.exif_transpose(img).convert("L")
    try:
        text = pytesseract.image_to_string(img, lang="lit+eng")
    except Exception:
        text = pytesseract.image_to_string(img)

    nr_match = re.search(r"(?:Nr\.?|Serija|Važtaraštis)\s*[:#-]?\s*([A-Z0-9/-]{3,20})", text, re.IGNORECASE)
    qty_match = re.search(r"(\d{1,3}[.,]\d{1,3})\s*(?:t\b|ton|kg|m3|m³)", text, re.IGNORECASE)
    plate_match = re.search(r"\b([A-Z]{3}\s?\d{3})\b", text)

    qty_val = 0.0
    if qty_match:
        qty_str = qty_match.group(1).replace(",", ".")
        try:
            qty_val = float(qty_str)
            if "kg" in qty_match.group(0).lower() and qty_val > 100:
                qty_val = round(qty_val / 1000.0, 2)
        except ValueError:
            qty_val = 0.0

    mat_guess = ""
    for candidate in ("AC 11", "AC 16", "AC 22", "SMA 11", "0/32", "0/45", "0/16", "Emulsija", "Cementas"):
        if candidate.lower() in text.lower():
            mat_guess = candidate
            break

    return {
        "raw": text.strip(),
        "nr": nr_match.group(1) if nr_match else "",
        "kiekis": qty_val,
        "transportas": plate_match.group(1).replace(" ", "") if plate_match else "",
        "medziaga": mat_guess,
    }


def parse_works_from_audio(audio_file) -> dict | None:
    if genai is None or types is None:
        st.error("Trūksta `google-genai` bibliotekos (`requirements.txt`).")
        return None
    if "GEMINI_API_KEY" not in st.secrets:
        st.error("Nerastas `GEMINI_API_KEY` raktas Streamlit Secrets nustatymuose.")
        return None

    prompt = f"""
    Išklausyk lietuvišką kelių darbų vadovo balso įrašą apie atliktus darbus ir grąžink TIK validų JSON.
    Struktūra:
    {{
      "objektas": "gatvė, kelias arba PK (jei paminėta, kitaip tuščia eilutė)",
      "darbai": [
        {{
          "darbo_tipas": "pasirink tiksliai vieną iš sąrašo {DARBU_SARASAS}, arba jei netinka – 'Kitas darbas'",
          "kitas_pavadinimas": "jei darbo_tipas yra 'Kitas darbas', įrašyk trumpą pavadinimą, kitaip ''",
          "kiekis": 0.0,
          "vnt": "tiksliai vienas iš {DARBU_VNT_SARASAS}",
          "pastaba": "trumpa detalė, jei paminėta, kitaip ''"
        }}
      ]
    }}
    Jei pasakyta 'kvadratų' ar 'kvadratinių metrų' -> vnt: 'm²'.
    Jei 'kubų' -> 'm³'. Jei 'tonų' -> 't'. Jei 'metrų' -> 'm'. Jei 'vienetų' -> 'vnt.'. Jei 'valandų' -> 'val.'.
    """

    try:
        client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
        audio_bytes = audio_file.getvalue()
        mime_type = getattr(audio_file, "type", None) or "audio/wav"

        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[
                prompt,
                types.Part.from_bytes(data=audio_bytes, mime_type=mime_type),
            ],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
            ),
        )
        raw_text = (response.text or "").strip()
        raw_text = re.sub(r"^```json\s*|\s*```$", "", raw_text)
        return json.loads(raw_text)
    except Exception as exc:
        st.error(f"Nepavyko atpažinti balso įrašo: {exc}")
        return None


def parse_materials_from_audio(audio_file) -> dict | None:
    if genai is None or types is None:
        st.error("Trūksta `google-genai` bibliotekos (`requirements.txt`).")
        return None
    if "GEMINI_API_KEY" not in st.secrets:
        st.error("Nerastas `GEMINI_API_KEY` raktas Streamlit Secrets nustatymuose.")
        return None

    prompt = f"""
    Išklausyk lietuvišką kelių darbų vadovo balso įrašą apie sunaudotas medžiagas ir grąžink TIK validų JSON.
    Struktūra:
    {{
      "objektas": "gatvė, kelias arba PK (jei paminėta, kitaip tuščia eilutė)",
      "medziagos": [
        {{
          "medziaga": "pasirink tiksliai vieną iš sąrašo {MEDZIAGU_SARASAS}, arba jei netinka – 'Kita medžiaga'",
          "kita_pavadinimas": "jei medziaga yra 'Kita medžiaga', įrašyk trumpą pavadinimą, kitaip ''",
          "kiekis": 0.0,
          "vnt": "tiksliai vienas iš {VNT_SARASAS}",
          "pastaba": "trumpa detalė, jei paminėta, kitaip ''"
        }}
      ]
    }}
    Jei pasakyta 'tonų' -> vnt: 't'. Jei 'kubų' -> 'm³'. Jei 'kvadratų' -> 'm²'.
    Jei 'vienetų' -> 'vnt.'. Jei 'litrų' -> 'l'. Jei 'kilogramų' -> 'kg'.
    """

    try:
        client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
        audio_bytes = audio_file.getvalue()
        mime_type = getattr(audio_file, "type", None) or "audio/wav"

        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[
                prompt,
                types.Part.from_bytes(data=audio_bytes, mime_type=mime_type),
            ],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
            ),
        )
        raw_text = (response.text or "").strip()
        raw_text = re.sub(r"^```json\s*|\s*```$", "", raw_text)
        return json.loads(raw_text)
    except Exception as exc:
        st.error(f"Nepavyko atpažinti balso įrašo: {exc}")
        return None


def go_to(page_name: str) -> None:
    st.session_state.page = page_name
    st.rerun()


init_state()
sheets_connected = get_spreadsheet() is not None
current_dt = now_lt()
today_date = current_dt.date()
today_str = current_dt.strftime("%Y-%m-%d")

# --- PRADINIS EKRANAS (3 DIDELI MYGTUKAI) ---
if st.session_state.page == "home":
    st.title("🛣️ Kelių darbų knygutė")
    if sheets_connected:
        st.caption(f"🟢 Prijungta prie „Google Sheets“ · {today_str} {current_dt.strftime('%H:%M')}")
    else:
        st.warning("🟡 Demo režimas (duomenys laikomi tik sesijoje). Prijunk „Google Sheets“ per Secrets.")

    with st.container(border=True):
        if st.button("📄 Važtaraščių skaitytuvas", type="primary", use_container_width=True):
            go_to("vaztarasciai")
        if st.button("🛠️ Atliktų darbų įvedimas", use_container_width=True):
            go_to("darbai")
        if st.button("🧱 Sunaudotos medžiagos", use_container_width=True):
            go_to("medziagos")

    df_v = load_records("Vaztarasciai")
    df_d = load_records("Atlikti_darbai")
    df_m = load_records("Sunaudotos_medziagos")

    v_today = df_v[df_v["Data"] == today_str] if not df_v.empty and "Data" in df_v.columns else pd.DataFrame()
    d_today = df_d[df_d["Data"] == today_str] if not df_d.empty and "Data" in df_d.columns else pd.DataFrame()
    m_today = df_m[df_m["Data"] == today_str] if not df_m.empty and "Data" in df_m.columns else pd.DataFrame()

    with st.container(border=True):
        st.subheader(f"Šiandienos suvestinė ({today_str})")
        c1, c2, c3 = st.columns(3)
        c1.metric("Važtaraščiai", len(v_today))
        c2.metric("Darbai", len(d_today))
        c3.metric("Medžiagos", len(m_today))

        if not v_today.empty and "Kiekis" in v_today.columns:
            v_sum = pd.to_numeric(v_today["Kiekis"], errors="coerce").fillna(0).sum()
            st.caption(f"Atvežta šiandien pagal važtaraščius: **{v_sum:.2f}** (bendras kiekis)")

# --- 1. VAŽTARAŠČIŲ SKAITYTUVAS ---
elif st.session_state.page == "vaztarasciai":
    if st.button("← Atgal į pradžią", use_container_width=True):
        go_to("home")

    st.subheader("📄 Važtaraščių skaitytuvas")

    if st.session_state.flash_msg:
        st.success(st.session_state.flash_msg)
        st.session_state.flash_msg = ""

    with st.container(border=True):
        src_mode = st.radio("Šaltinis", ["📷 Kamera", "📁 Įkelti nuotrauką"], horizontal=True)
        img_file = (
            st.camera_input("Nufotografuok važtaraštį")
            if src_mode == "📷 Kamera"
            else st.file_uploader("Pasirink važtaraščio nuotrauką", type=["jpg", "jpeg", "png"])
        )

        if img_file is not None and st.button("🔍 Nuskaityti tekstą (OCR)", use_container_width=True):
            with st.spinner("Nuskaitoma..."):
                st.session_state.ocr_prefill = parse_waybill_ocr(img_file)
            st.success("Nuskaityta – patikrink laukus apačioje.")

        if st.session_state.ocr_prefill.get("raw"):
            with st.expander("Rodyti pilną nuskaitytą tekstą"):
                st.text(st.session_state.ocr_prefill["raw"])

    pre = st.session_state.ocr_prefill
    with st.container(border=True):
        st.markdown("**Patikrink ir išsaugok važtaraštį**")
        c_date, c_obj = st.columns([1, 2])
        pasirinkta_data = c_date.date_input("Data", value=today_date, key="vaz_date")
        objektas = c_obj.text_input("Objektas / gatvė", placeholder="Pvz., Utena, Aušros g.")
        nr = st.text_input("Važtaraščio Nr.", value=pre.get("nr", ""))
        medziaga = st.text_input("Medžiaga", value=pre.get("medziaga", ""), placeholder="Pvz., AC 11 surf, Skalda 0/32")
        c1, c2 = st.columns(2)
        kiekis = c1.number_input("Kiekis", min_value=0.0, value=float(pre.get("kiekis", 0.0)), step=0.1)
        vnt = c2.selectbox("Vnt.", ["t", "m³", "m²", "vnt.", "l"])
        transportas = st.text_input("Transportas / valst. nr.", value=pre.get("transportas", ""))
        pastaba = st.text_input("Pastaba", placeholder="Nebūtina")

        if st.button("💾 Išsaugoti važtaraštį", type="primary", use_container_width=True):
            row = {
                "Data": pasirinkta_data.strftime("%Y-%m-%d"),
                "Laikas": now_lt().strftime("%H:%M"),
                "Objektas": objektas.strip(),
                "Vaztarascio_nr": nr.strip(),
                "Medziaga": medziaga.strip(),
                "Kiekis": kiekis,
                "Vnt": vnt,
                "Transportas": transportas.strip(),
                "Pastaba": pastaba.strip(),
            }
            if append_record("Vaztarasciai", row):
                st.session_state.ocr_prefill = {}
                st.session_state.flash_msg = "Važtaraštis išsaugotas."
                st.rerun()

    df_v = load_records("Vaztarasciai")
    if not df_v.empty:
        with st.container(border=True):
            st.markdown("**Paskutiniai važtaraščiai**")
            st.dataframe(df_v.tail(10).iloc[::-1], use_container_width=True, hide_index=True)

# --- 2. ATLIKTŲ DARBŲ ĮVEDIMAS (SU BALSO ĮVEDIMU + IŠTRYNIMU) ---
elif st.session_state.page == "darbai":
    if st.button("← Atgal į pradžią", use_container_width=True):
        go_to("home")

    st.subheader("🛠️ Atliktų darbų įvedimas")

    if st.session_state.flash_msg:
        st.success(st.session_state.flash_msg)
        st.session_state.flash_msg = ""

    with st.container(border=True):
        st.markdown("**🎙️ Diktuoti atliktus darbus balsu**")
        audio_val = st.audio_input(
            "Paspausk mikrofoną ir pasakyk, kas atlikta",
            key=f"work_audio_{st.session_state.work_audio_key}",
        )
        if audio_val is not None:
            col_rec, col_clr = st.columns([3, 1])
            if col_rec.button("✨ Atpažinti ir užpildyti", use_container_width=True):
                with st.spinner("Analizuojamas balso įrašas..."):
                    parsed = parse_works_from_audio(audio_val)
                if parsed:
                    if parsed.get("objektas"):
                        st.session_state.work_obj_input = str(parsed["objektas"]).strip()
                    darbai_list = parsed.get("darbai") or []
                    if darbai_list:
                        new_ids = []
                        for item in darbai_list:
                            st.session_state.work_row_counter += 1
                            rid = st.session_state.work_row_counter
                            new_ids.append(rid)

                            d_tipas = item.get("darbo_tipas", "Kitas darbas")
                            if d_tipas not in DARBU_SARASAS:
                                st.session_state[f"work_sel_{rid}"] = "Kitas darbas"
                                st.session_state[f"work_custom_{rid}"] = str(d_tipas)
                            else:
                                st.session_state[f"work_sel_{rid}"] = d_tipas
                                if d_tipas == "Kitas darbas":
                                    st.session_state[f"work_custom_{rid}"] = str(item.get("kitas_pavadinimas", ""))

                            try:
                                qty_f = float(item.get("kiekis", 0.0))
                            except (TypeError, ValueError):
                                qty_f = 0.0
                            st.session_state[f"work_qty_{rid}"] = max(0.0, qty_f)

                            v_unit = item.get("vnt", "m²")
                            st.session_state[f"work_unit_{rid}"] = v_unit if v_unit in DARBU_VNT_SARASAS else "m²"
                            st.session_state[f"work_note_{rid}"] = str(item.get("pastaba", "")).strip()

                        st.session_state.work_rows = new_ids
                        st.session_state.work_audio_key += 1
                        st.session_state.flash_msg = f"Atpažinta darbų: {len(new_ids)}. Patikrink apačioje ir išsaugok."
                        st.rerun()
                    else:
                        st.warning("Įraše nepavyko atpažinti konkrečių darbų – pabandyk pasakyti aiškiau.")

            if col_clr.button("🗑️ Ištrinti", key="clr_work_audio", use_container_width=True):
                st.session_state.work_audio_key += 1
                st.rerun()

    with st.container(border=True):
        c_date, c_obj = st.columns([1, 2])
        pasirinkta_data = c_date.date_input("Data", value=today_date, key="work_date")
        objektas = c_obj.text_input(
            "Objektas / gatvė / PK",
            placeholder="Pvz., Kelias 111, PK 4+200",
            key="work_obj_input",
        )

    collected_works = []
    for idx, rid in enumerate(st.session_state.work_rows):
        with st.container(border=True):
            h_col, del_col = st.columns([5, 1])
            h_col.markdown(f"**Darbas #{idx + 1}**")
            if len(st.session_state.work_rows) > 1:
                if del_col.button("❌", key=f"rm_work_{rid}"):
                    st.session_state.work_rows.remove(rid)
                    st.rerun()

            darbo_tipas = st.selectbox("Darbo tipas", DARBU_SARASAS, key=f"work_sel_{rid}")
            if darbo_tipas == "Kitas darbas":
                darbo_tipas = st.text_input("Įrašyk darbo pavadinimą", key=f"work_custom_{rid}")

            c1, c2 = st.columns(2)
            kiekis = c1.number_input("Atliktas kiekis", min_value=0.0, value=0.0, step=1.0, key=f"work_qty_{rid}")
            vnt = c2.selectbox("Vnt.", DARBU_VNT_SARASAS, key=f"work_unit_{rid}")
            pastaba = st.text_input("Pastaba", placeholder="Nebūtina", key=f"work_note_{rid}")

            collected_works.append(
                {
                    "Darbo_tipas": darbo_tipas.strip(),
                    "Kiekis": kiekis,
                    "Vnt": vnt,
                    "Pastaba": pastaba.strip(),
                }
            )

    if st.button("➕ Pridėti dar vieną darbo eilutę", use_container_width=True):
        st.session_state.work_row_counter += 1
        st.session_state.work_rows.append(st.session_state.work_row_counter)
        st.rerun()

    if st.button("💾 Išsaugoti visus darbus", type="primary", use_container_width=True):
        valid_works = [r for r in collected_works if r["Darbo_tipas"] and r["Kiekis"] > 0]
        if not valid_works:
            st.warning("Įvesk bent vieną darbą su kiekiu didesniu nei 0.")
        else:
            now_time = now_lt().strftime("%H:%M")
            date_str = pasirinkta_data.strftime("%Y-%m-%d")
            obj_str = objektas.strip()
            rows_to_save = [
                {
                    "Data": date_str,
                    "Laikas": now_time,
                    "Objektas": obj_str,
                    "Darbo_tipas": item["Darbo_tipas"],
                    "Kiekis": item["Kiekis"],
                    "Vnt": item["Vnt"],
                    "Pastaba": item["Pastaba"],
                }
                for item in valid_works
            ]
            if append_records_batch("Atlikti_darbai", rows_to_save):
                st.session_state.work_row_counter += 1
                st.session_state.work_rows = [st.session_state.work_row_counter]
                st.session_state.flash_msg = f"Išsaugota darbų eilučių: {len(rows_to_save)}"
                st.rerun()

    df_d = load_records("Atlikti_darbai")
    if not df_d.empty:
        with st.container(border=True):
            st.markdown("**Paskutiniai atlikti darbai**")
            st.dataframe(df_d.tail(10).iloc[::-1], use_container_width=True, hide_index=True)

# --- 3. SUNAUDOTOS MEDŽIAGOS (SU BALSO ĮVEDIMU + IŠTRYNIMU) ---
elif st.session_state.page == "medziagos":
    if st.button("← Atgal į pradžią", use_container_width=True):
        go_to("home")

    st.subheader("🧱 Sunaudotos medžiagos")

    if st.session_state.flash_msg:
        st.success(st.session_state.flash_msg)
        st.session_state.flash_msg = ""

    with st.container(border=True):
        st.markdown("**🎙️ Diktuoti sunaudotas medžiagas balsu**")
        mat_audio_val = st.audio_input(
            "Paspausk mikrofoną ir pasakyk, kokios medžiagos sunaudotos",
            key=f"mat_audio_{st.session_state.mat_audio_key}",
        )
        if mat_audio_val is not None:
            col_rec, col_clr = st.columns([3, 1])
            if col_rec.button("✨ Atpažinti ir užpildyti", key="rec_mat_audio", use_container_width=True):
                with st.spinner("Analizuojamas balso įrašas..."):
                    parsed = parse_materials_from_audio(mat_audio_val)
                if parsed:
                    if parsed.get("objektas"):
                        st.session_state.mat_obj_input = str(parsed["objektas"]).strip()
                    medz_list = parsed.get("medziagos") or []
                    if medz_list:
                        new_ids = []
                        for item in medz_list:
                            st.session_state.mat_row_counter += 1
                            rid = st.session_state.mat_row_counter
                            new_ids.append(rid)

                            m_tipas = item.get("medziaga", "Kita medžiaga")
                            if m_tipas not in MEDZIAGU_SARASAS:
                                st.session_state[f"mat_sel_{rid}"] = "Kita medžiaga"
                                st.session_state[f"mat_custom_{rid}"] = str(m_tipas)
                            else:
                                st.session_state[f"mat_sel_{rid}"] = m_tipas
                                if m_tipas == "Kita medžiaga":
                                    st.session_state[f"mat_custom_{rid}"] = str(item.get("kita_pavadinimas", ""))

                            try:
                                qty_f = float(item.get("kiekis", 0.0))
                            except (TypeError, ValueError):
                                qty_f = 0.0
                            st.session_state[f"mat_qty_{rid}"] = max(0.0, qty_f)

                            v_unit = item.get("vnt", "t")
                            st.session_state[f"mat_unit_{rid}"] = v_unit if v_unit in VNT_SARASAS else "t"
                            st.session_state[f"mat_note_{rid}"] = str(item.get("pastaba", "")).strip()

                        st.session_state.mat_rows = new_ids
                        st.session_state.mat_audio_key += 1
                        st.session_state.flash_msg = f"Atpažinta medžiagų: {len(new_ids)}. Patikrink apačioje ir išsaugok."
                        st.rerun()
                    else:
                        st.warning("Įraše nepavyko atpažinti konkrečių medžiagų – pabandyk pasakyti aiškiau.")

            if col_clr.button("🗑️ Ištrinti", key="clr_mat_audio", use_container_width=True):
                st.session_state.mat_audio_key += 1
                st.rerun()

    with st.container(border=True):
        c_date, c_obj = st.columns([1, 2])
        pasirinkta_data = c_date.date_input("Data", value=today_date, key="mat_date")
        objektas = c_obj.text_input(
            "Objektas / gatvė",
            placeholder="Pvz., Utena, Aušros g.",
            key="mat_obj_input",
        )

    collected_rows = []
    for idx, rid in enumerate(st.session_state.mat_rows):
        with st.container(border=True):
            h_col, del_col = st.columns([5, 1])
            h_col.markdown(f"**Medžiaga #{idx + 1}**")
            if len(st.session_state.mat_rows) > 1:
                if del_col.button("❌", key=f"rm_row_{rid}"):
                    st.session_state.mat_rows.remove(rid)
                    st.rerun()

            medz = st.selectbox("Medžiaga", MEDZIAGU_SARASAS, key=f"mat_sel_{rid}")
            if medz == "Kita medžiaga":
                medz = st.text_input("Įrašyk medžiagos pavadinimą", key=f"mat_custom_{rid}")

            c1, c2 = st.columns(2)
            kiekis = c1.number_input("Kiekis", min_value=0.0, value=0.0, step=0.5, key=f"mat_qty_{rid}")
            vnt = c2.selectbox("Vnt.", VNT_SARASAS, key=f"mat_unit_{rid}")
            pastaba = st.text_input("Pastaba", placeholder="Nebūtina", key=f"mat_note_{rid}")

            collected_rows.append(
                {
                    "Medziaga": medz.strip(),
                    "Kiekis": kiekis,
                    "Vnt": vnt,
                    "Pastaba": pastaba.strip(),
                }
            )

    if st.button("➕ Pridėti dar vieną medžiagos eilutę", use_container_width=True):
        st.session_state.mat_row_counter += 1
        st.session_state.mat_rows.append(st.session_state.mat_row_counter)
        st.rerun()

    if st.button("💾 Išsaugoti visas medžiagas", type="primary", use_container_width=True):
        valid_items = [r for r in collected_rows if r["Medziaga"] and r["Kiekis"] > 0]
        if not valid_items:
            st.warning("Įvesk bent vieną medžiagą su kiekiu didesniu nei 0.")
        else:
            now_time = now_lt().strftime("%H:%M")
            date_str = pasirinkta_data.strftime("%Y-%m-%d")
            obj_str = objektas.strip()
            rows_to_save = [
                {
                    "Data": date_str,
                    "Laikas": now_time,
                    "Objektas": obj_str,
                    "Medziaga": item["Medziaga"],
                    "Kiekis": item["Kiekis"],
                    "Vnt": item["Vnt"],
                    "Pastaba": item["Pastaba"],
                }
                for item in valid_items
            ]
            if append_records_batch("Sunaudotos_medziagos", rows_to_save):
                st.session_state.mat_row_counter += 1
                st.session_state.mat_rows = [st.session_state.mat_row_counter]
                st.session_state.flash_msg = f"Išsaugota medžiagų eilučių: {len(rows_to_save)}"
                st.rerun()

    df_m = load_records("Sunaudotos_medziagos")
    if not df_m.empty:
        with st.container(border=True):
            st.markdown("**Paskutiniai medžiagų įrašai**")
            st.dataframe(df_m.tail(10).iloc[::-1], use_container_width=True, hide_index=True)
