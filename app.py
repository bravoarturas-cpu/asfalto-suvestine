import base64
import json
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import gspread
import pandas as pd
import streamlit as st
from google.oauth2.service_account import Credentials

try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None
    types = None

st.set_page_config(
    page_title="Kelių darbų suvestinė",
    page_icon="🛣️",
    layout="centered",
    initial_sidebar_state="collapsed",
)

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]
GEMINI_MODEL = "gemini-3.5-flash-lite"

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


def parse_iso_date(val: str, fallback: date) -> date:
    if not val:
        return fallback
    try:
        return datetime.strptime(str(val).strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return fallback


def normalize_nr(val: str) -> str:
    s = str(val or "").strip().lower()
    s = re.sub(r"^nr\.?\s*", "", s)
    return re.sub(r"[\s\-]+", "", s)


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
    .stButton > button, .stDownloadButton > button {{
        min-height: 3.3rem;
        border-radius: 14px;
        font-weight: 600;
        font-size: 1.02rem;
    }}
    .stButton > button[kind="secondary"], .stDownloadButton > button {{
        background-color: rgba(34, 41, 54, 0.92) !important;
        border: 1px solid rgba(255, 255, 255, 0.25) !important;
        color: #ffffff !important;
    }}
    .stButton > button[kind="secondary"]:hover, .stDownloadButton > button:hover {{
        background-color: rgba(48, 58, 76, 0.98) !important;
        border-color: rgba(255, 255, 255, 0.45) !important;
    }}
    .stButton > button p, .stDownloadButton > button p {{
        color: #ffffff !important;
    }}
    div[class*="st-key-rm_"] button {{
        background-color: rgba(220, 38, 38, 0.88) !important;
        border: 1px solid #f87171 !important;
        color: #ffffff !important;
        min-height: 2.6rem !important;
        padding: 0.25rem 0.5rem !important;
    }}
    div[class*="st-key-rm_"] button:hover {{
        background-color: rgba(239, 68, 68, 1) !important;
        border-color: #fca5a5 !important;
    }}
    div[class*="st-key-rm_"] button p {{
        color: #ffffff !important;
        font-size: 1.2rem !important;
        font-weight: 800 !important;
        line-height: 1 !important;
    }}
    h1, h2, h3, label,
    [data-testid="stMetricValue"],
    [data-testid="stMetricLabel"],
    [data-testid="stCaptionContainer"],
    [data-testid="stMarkdownContainer"] p,
    [data-testid="stMarkdownContainer"] strong,
    [data-testid="stMarkdownContainer"] em,
    [data-testid="stMarkdownContainer"] li,
    [data-testid="stRadio"] label,
    [data-testid="stCheckbox"] label,
    [data-testid="stExpander"] summary,
    [data-testid="stExpander"] summary p {{
        color: #f3f5f8 !important;
    }}
    [data-testid="stAlert"] p,
    [data-testid="stAlert"] strong,
    [data-testid="stAlert"] span,
    [data-testid="stTooltipContent"],
    [data-testid="stTooltipContent"] p {{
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
        return gspread.authorize(creds).open_by_url(st.secrets["spreadsheet_url"])
    except Exception as exc:
        st.error(f"Google Sheets prisijungimo klaida: {exc}")
        return None


def init_state() -> None:
    defaults = {
        "page": "home",
        "local_db": {
            "Vaztarasciai": [],
            "Atlikti_darbai": [],
            "Sunaudotos_medziagos": [],
            "Objektai": [],
        },
        "vaz_row_counter": 1,
        "vaz_rows": [1],
        "vaz_upload_key": 0,
        "vaz_ed_key": 0,
        "work_row_counter": 1,
        "work_rows": [1],
        "work_audio_key": 0,
        "work_ed_key": 0,
        "mat_row_counter": 1,
        "mat_rows": [1],
        "mat_audio_key": 0,
        "mat_ed_key": 0,
        "last_saved": {},
        "flash_msg": "",
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


@st.cache_data(ttl=60, show_spinner=False)
def _fetch_sheet_records(sheet_name: str) -> pd.DataFrame:
    sh = get_spreadsheet()
    if sh is None:
        return pd.DataFrame()
    ws = sh.worksheet(sheet_name)
    data = ws.get_all_records(numericise_ignore=["all"])
    df = pd.DataFrame(data)
    if not df.empty and "Kiekis" in df.columns:
        df["Kiekis"] = (
            df["Kiekis"]
            .astype(str)
            .str.replace("\u00a0", "", regex=False)
            .str.replace(" ", "", regex=False)
            .str.replace(",", ".", regex=False)
        )
        df["Kiekis"] = pd.to_numeric(df["Kiekis"], errors="coerce")
    return df


def load_records(sheet_name: str) -> pd.DataFrame:
    if get_spreadsheet() is not None:
        try:
            return _fetch_sheet_records(sheet_name).copy()
        except gspread.WorksheetNotFound:
            return pd.DataFrame()
        except Exception as exc:
            st.error(f"Nepavyko nuskaityti lapo „{sheet_name}“: {exc}")
            return pd.DataFrame()
    return pd.DataFrame(st.session_state.local_db.get(sheet_name, []))


def append_records_batch(sheet_name: str, rows: list[dict]) -> bool:
    if not rows:
        return False
    sh = get_spreadsheet()
    if sh is not None:
        try:
            ws = sh.worksheet(sheet_name)
            ws.append_rows([list(r.values()) for r in rows], value_input_option="RAW")
            _fetch_sheet_records.clear()
            st.session_state.last_saved[sheet_name] = len(rows)
            return True
        except Exception as exc:
            st.error(f"Nepavyko įrašyti į „Google Sheets“: {exc}")
            return False
    st.session_state.local_db[sheet_name].extend(rows)
    st.session_state.last_saved[sheet_name] = len(rows)
    return True


def delete_sheet_rows(sheet_name: str, sheet_row_indices: list[int]) -> bool:
    clean_rows = sorted(set(int(r) for r in sheet_row_indices if int(r) >= 2), reverse=True)
    if not clean_rows:
        return False

    ranges = []
    start = end = clean_rows[0]
    for r in clean_rows[1:]:
        if r == start - 1:
            start = r
        else:
            ranges.append((start, end))
            start = end = r
    ranges.append((start, end))

    sh = get_spreadsheet()
    if sh is not None:
        try:
            ws = sh.worksheet(sheet_name)
            for s, e in ranges:
                ws.delete_rows(s, e)
            _fetch_sheet_records.clear()
            st.session_state.last_saved.pop(sheet_name, None)
            return True
        except Exception as exc:
            st.error(f"Nepavyko ištrinti eilučių iš „Google Sheets“: {exc}")
            return False

    db_list = st.session_state.local_db.get(sheet_name, [])
    for r in clean_rows:
        idx = r - 2
        if 0 <= idx < len(db_list):
            db_list.pop(idx)
    st.session_state.last_saved.pop(sheet_name, None)
    return True


def undo_last_save(sheet_name: str) -> bool:
    count = st.session_state.last_saved.get(sheet_name, 0)
    if count <= 0:
        return False

    sh = get_spreadsheet()
    if sh is not None:
        try:
            ws = sh.worksheet(sheet_name)
            total_rows = len(ws.get_all_values())
            if total_rows <= 1:
                st.session_state.last_saved.pop(sheet_name, None)
                return False
            start_row = max(2, total_rows - count + 1)
            ws.delete_rows(start_row, total_rows)
            _fetch_sheet_records.clear()
            st.session_state.last_saved.pop(sheet_name, None)
            return True
        except Exception as exc:
            st.error(f"Nepavyko atšaukti paskutinio išsaugojimo: {exc}")
            return False

    db_list = st.session_state.local_db.get(sheet_name, [])
    del db_list[-count:]
    st.session_state.last_saved.pop(sheet_name, None)
    return True


def render_undo_banner(sheet_name: str, key_prefix: str) -> None:
    count = st.session_state.last_saved.get(sheet_name, 0)
    if count > 0:
        if st.button(
            f"↩️ Atšaukti paskutinį išsaugojimą ({count} eil.)",
            key=f"undo_{key_prefix}",
            use_container_width=True,
        ):
            if undo_last_save(sheet_name):
                st.session_state[f"{key_prefix}_ed_key"] += 1
                st.session_state.flash_msg = f"Paskutinis išsaugojimas atšauktas (ištrinta eilučių: {count})."
                st.rerun()


def render_recent_with_delete(df: pd.DataFrame, sheet_name: str, title: str, key_prefix: str, limit: int = 20) -> None:
    if df.empty:
        return
    with st.container(border=True):
        st.markdown(f"**{title}**")
        st.caption("Pažymėk varneles stulpelyje „Pažymėti“, tada paspausk mygtuką apačioje.")

        tail_df = df.tail(limit).copy()
        row_map = (tail_df.index + 2).tolist()[::-1]

        display_df = tail_df.iloc[::-1].reset_index(drop=True)
        display_df.insert(0, "Pažymėti", False)

        disabled_cols = [c for c in display_df.columns if c != "Pažymėti"]
        ed_key = f"ed_{key_prefix}_{st.session_state[f'{key_prefix}_ed_key']}"

        edited_df = st.data_editor(
            display_df,
            use_container_width=True,
            hide_index=True,
            disabled=disabled_cols,
            column_config={"Pažymėti": st.column_config.CheckboxColumn("Pažymėti", default=False)},
            key=ed_key,
        )

        to_delete = [row_map[i] for i, checked in enumerate(edited_df["Pažymėti"].tolist()) if checked]
        if to_delete:
            if st.button(
                f"🗑️ Ištrinti pažymėtas eilutes ({len(to_delete)})",
                key=f"del_btn_{key_prefix}",
                use_container_width=True,
            ):
                if delete_sheet_rows(sheet_name, to_delete):
                    st.session_state[f"{key_prefix}_ed_key"] += 1
                    st.session_state.flash_msg = f"Ištrinta eilučių: {len(to_delete)}"
                    st.rerun()


def get_objects_list() -> list[str]:
    objs = set()
    for sheet in ("Objektai", "Vaztarasciai", "Atlikti_darbai", "Sunaudotos_medziagos"):
        df = load_records(sheet)
        if not df.empty and "Objektas" in df.columns:
            objs.update(str(x).strip() for x in df["Objektas"].dropna() if str(x).strip())
    return sorted(objs)


def save_object_if_new(obj_name: str) -> None:
    clean = obj_name.strip()
    if not clean or clean in get_objects_list():
        return
    sh = get_spreadsheet()
    if sh is not None:
        try:
            try:
                ws = sh.worksheet("Objektai")
            except gspread.WorksheetNotFound:
                ws = sh.add_worksheet(title="Objektai", rows=200, cols=2)
                ws.append_row(["Objektas"])
            ws.append_row([clean], value_input_option="RAW")
            _fetch_sheet_records.clear()
        except Exception:
            pass
    else:
        st.session_state.local_db["Objektai"].append({"Objektas": clean})


def object_selector(key_prefix: str, objects_list: list[str]) -> str:
    options = ["— Pasirink objektą —"] + objects_list + ["➕ Naujas objektas..."]
    choice = st.selectbox("Objektas / gatvė", options, key=f"{key_prefix}_obj_sel")
    if choice == "➕ Naujas objektas...":
        return st.text_input(
            "Įrašyk naujo objekto pavadinimą",
            placeholder="Pvz., Utena, Aušros g.",
            key=f"{key_prefix}_obj_new",
        ).strip()
    return "" if choice == "— Pasirink objektą —" else choice


def apply_detected_object(key_prefix: str, detected_obj: str, objects_list: list[str]) -> None:
    clean = (detected_obj or "").strip()
    if not clean:
        return
    for existing in objects_list:
        if existing.lower() == clean.lower() or clean.lower() in existing.lower():
            st.session_state[f"{key_prefix}_obj_sel"] = existing
            return
    st.session_state[f"{key_prefix}_obj_sel"] = "➕ Naujas objektas..."
    st.session_state[f"{key_prefix}_obj_new"] = clean


def get_gemini_client():
    if genai is None or types is None:
        st.error("Trūksta `google-genai` bibliotekos (`requirements.txt`).")
        return None
    if "GEMINI_API_KEY" not in st.secrets:
        st.error("Nerastas `GEMINI_API_KEY` raktas Streamlit Secrets nustatymuose.")
        return None
    return genai.Client(api_key=st.secrets["GEMINI_API_KEY"])


def guess_mime_type(filename: str, fallback: str = "image/jpeg") -> str:
    low = (filename or "").lower()
    if low.endswith(".png"):
        return "image/png"
    if low.endswith(".webp"):
        return "image/webp"
    return "image/jpeg" if low.endswith((".jpg", ".jpeg")) else fallback


def parse_waybill_gemini(image_file) -> dict | None:
    client = get_gemini_client()
    if client is None:
        return None

    prompt = f"""
    Išanalizuok lietuviško kelių statybos / asfalto / skaldos važtaraščio arba svėrimo kvito nuotrauką ir grąžink TIK validų JSON.
    SVARBU:
    1) Kiekį imk TIK NETO (grynąjį krovinio svorį, NE bruto ir NE tarą). Jei svoris kilogramais (pvz. 27380 kg), paversk į tonas (27.38) ir nurodyk vnt "t".
    2) Datą paversk į ISO formatą "YYYY-MM-DD" (svėrimo kvituose data dažnai būna MM/DD/YYYY, pvz. 11/26/2026 -> 2026-11-26).
    3) Laiką imk galutinio (antrojo) svėrimo, formatu "HH:MM" (pvz. "08:46").
    4) Jei produkto pavadinimas ar bitumo markė nukelta į kitą eilutę (pvz. "B 70/1" ir kitoje eilutėje "00"), sujunk į "B 70/100".
    Struktūra:
    {{
      "data": "YYYY-MM-DD (jei matosi kvite, kitaip '')",
      "laikas": "HH:MM (galutinio svėrimo laikas, jei matosi, kitaip '')",
      "nr": "važtaraščio arba svėrimo numeris (jei matosi, kitaip '')",
      "medziaga": "medžiagos pavadinimas ar mišinio markė, pvz. AC 16 PD B 70/100, Skalda 0/32 (jei matosi, kitaip '')",
      "kiekis": 0.0,
      "vnt": "vienas iš {VNT_SARASAS}",
      "transportas": "automobilio valstybinis numeris be tarpų, pvz. NBN954 (jei matosi, kitaip '')",
      "objektas": "iškrovimo / pristatymo vieta (jei matosi, kitaip '')",
      "pastaba": "trumpa pastaba, pvz. vežėjas (jei matosi, kitaip '')"
    }}
    """
    mime_type = getattr(image_file, "type", None) or guess_mime_type(getattr(image_file, "name", ""))
    img_bytes = image_file.getvalue()

    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=[prompt, types.Part.from_bytes(data=img_bytes, mime_type=mime_type)],
                config=types.GenerateContentConfig(response_mime_type="application/json"),
            )
            raw_text = re.sub(r"^```json\s*|\s*```$", "", (response.text or "").strip())
            time.sleep(0.5)
            return json.loads(raw_text)
        except Exception as exc:
            err_str = str(exc)
            if ("503" in err_str or "429" in err_str or "UNAVAILABLE" in err_str) and attempt < 2:
                time.sleep(2.5 * (attempt + 1))
                continue
            st.error(f"Nepavyko nuskaityti ({getattr(image_file, 'name', 'nuotrauka')}): {exc}")
            return None


def parse_works_from_audio(audio_file) -> dict | None:
    client = get_gemini_client()
    if client is None:
        return None
    prompt = f"""
    Išklausyk lietuvišką kelių darbų vadovo balso įrašą apie atliktus darbus ir grąžink TIK validų JSON:
    {{
      "objektas": "gatvė, kelias arba PK (jei paminėta, kitaip '')",
      "darbai": [{{
        "darbo_tipas": "vienas iš {DARBU_SARASAS}, arba 'Kitas darbas'",
        "kitas_pavadinimas": "jei 'Kitas darbas', trumpas pavadinimas, kitaip ''",
        "kiekis": 0.0,
        "vnt": "vienas iš {DARBU_VNT_SARASAS}",
        "pastaba": "trumpa detalė arba ''"
      }}]
    }}
    kvadratų->m², kubų->m³, tonų->t, metrų->m, vienetų->vnt., valandų->val.
    """
    try:
        mime_type = getattr(audio_file, "type", None) or "audio/wav"
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=[prompt, types.Part.from_bytes(data=audio_file.getvalue(), mime_type=mime_type)],
            config=types.GenerateContentConfig(response_mime_
