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


def get_logo_b64() -> tuple[str, str] | None:
    candidates = (
        "Screenshot 2026-12-05 060728.png",
        "logo.png",
        "logo.jpg",
        "logo.jpeg",
        "logo.webp",
        "assets/logo.png",
        "assets/logo.jpg",
        "assets/logo.jpeg",
    )
    for name in candidates:
        p = Path(name)
        if p.exists():
            ext = p.suffix.lower()
            mime = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")
            return base64.b64encode(p.read_bytes()).decode("utf-8"), mime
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
    .app-logo-wrap {{
        display: flex;
        justify-content: center;
        margin-bottom: 0.4rem;
    }}
    .app-logo-wrap img {{
        width: 165px;
        max-width: 60%;
        height: auto;
        border-radius: 11 px;
        box-shadow: 0 4px 16px rgba(0, 0, 0, 0.45);
    }}
    .home-title {{
        text-align: center;
        margin: 0.2rem 0 0.35rem 0;
        font-size: 2rem;
        font-weight: 700;
        color: #f3f5f8 !important;
    }}
    .home-status {{
        text-align: center;
        font-size: 0.88rem;
        color: #d1d5db !important;
        margin-bottom: 0.9rem;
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
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        raw_text = re.sub(r"^```json\s*|\s*```$", "", (response.text or "").strip())
        return json.loads(raw_text)
    except Exception as exc:
        st.error(f"Nepavyko atpažinti balso įrašo: {exc}")
        return None


def parse_materials_from_audio(audio_file) -> dict | None:
    client = get_gemini_client()
    if client is None:
        return None
    prompt = f"""
    Išklausyk lietuvišką kelių darbų vadovo balso įrašą apie sunaudotas medžiagas ir grąžink TIK validų JSON:
    {{
      "objektas": "gatvė, kelias arba PK (jei paminėta, kitaip '')",
      "medziagos": [{{
        "medziaga": "vienas iš {MEDZIAGU_SARASAS}, arba 'Kita medžiaga'",
        "kita_pavadinimas": "jei 'Kita medžiaga', trumpas pavadinimas, kitaip ''",
        "kiekis": 0.0,
        "vnt": "vienas iš {VNT_SARASAS}",
        "pastaba": "trumpa detalė arba ''"
      }}]
    }}
    tonų->t, kubų->m³, kvadratų->m², vienetų->vnt., litrų->l, kilogramų->kg.
    """
    try:
        mime_type = getattr(audio_file, "type", None) or "audio/wav"
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=[prompt, types.Part.from_bytes(data=audio_file.getvalue(), mime_type=mime_type)],
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        raw_text = re.sub(r"^```json\s*|\s*```$", "", (response.text or "").strip())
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

# --- PRADINIS EKRANAS ---
if st.session_state.page == "home":
    logo_data = get_logo_b64()
    if logo_data:
        logo_b64, logo_mime = logo_data
        st.markdown(
            f'<div class="app-logo-wrap"><img src="data:{logo_mime};base64,{logo_b64}" alt="I-KI-5"></div>',
            unsafe_allow_html=True,
        )

    st.markdown('<h1 class="home-title">Kelių darbų suvestinė</h1>', unsafe_allow_html=True)
    if sheets_connected:
        st.markdown(
            f'<div class="home-status">🟢 Prijungta prie „Google Sheets“ · {today_str} {current_dt.strftime("%H:%M")}</div>',
            unsafe_allow_html=True,
        )
    else:
        st.warning("🟡 Demo režimas (duomenys laikomi tik sesijoje). Prijunk „Google Sheets“ per Secrets.")

    with st.container(border=True):
        if st.button("📄 Važtaraščių skaitytuvas", type="primary", use_container_width=True):
            go_to("vaztarasciai")
        if st.button("🛠️ Atliktų darbų įvedimas", use_container_width=True):
            go_to("darbai")
        if st.button("🧱 Sunaudotos medžiagos", use_container_width=True):
            go_to("medziagos")
        if st.button("📊 Suvestinė / Ataskaita", use_container_width=True):
            go_to("suvestine")

    df_v = load_records("Vaztarasciai")
    df_d = load_records("Atlikti_darbai")
    df_m = load_records("Sunaudotos_medziagos")

    v_today = df_v[df_v["Data"].astype(str) == today_str] if not df_v.empty and "Data" in df_v.columns else pd.DataFrame()
    d_today = df_d[df_d["Data"].astype(str) == today_str] if not df_d.empty and "Data" in df_d.columns else pd.DataFrame()
    m_today = df_m[df_m["Data"].astype(str) == today_str] if not df_m.empty and "Data" in df_m.columns else pd.DataFrame()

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

    render_undo_banner("Vaztarasciai", "vaz")

    objects_list = get_objects_list()

    with st.container(border=True):
        src_mode = st.radio("Šaltinis", ["📁 Įkelti nuotraukas (galima kelias)", "📷 Kamera"], horizontal=True)
        if src_mode == "📷 Kamera":
            cam_img = st.camera_input("Nufotografuok važtaraštį", key=f"vaz_cam_{st.session_state.vaz_upload_key}")
            uploaded_files = [cam_img] if cam_img is not None else []
        else:
            uploaded_files = st.file_uploader(
                "Pasirink vieną arba kelias važtaraščių nuotraukas",
                type=["jpg", "jpeg", "png", "webp"],
                accept_multiple_files=True,
                key=f"vaz_up_{st.session_state.vaz_upload_key}",
            ) or []

        if uploaded_files and st.button(
            f"✨ Nuskaityti važtaraščius ({len(uploaded_files)})",
            use_container_width=True,
        ):
            prog = st.progress(0)
            new_ids = []
            first_obj = ""
            fallback_time = now_lt().strftime("%H:%M")
            for i, f in enumerate(uploaded_files):
                parsed = parse_waybill_gemini(f)
                prog.progress((i + 1) / len(uploaded_files))
                if parsed:
                    st.session_state.vaz_row_counter += 1
                    rid = st.session_state.vaz_row_counter
                    new_ids.append(rid)
                    if not first_obj and parsed.get("objektas"):
                        first_obj = str(parsed["objektas"]).strip()

                    st.session_state[f"vaz_date_{rid}"] = parse_iso_date(parsed.get("data", ""), today_date)
                    st.session_state[f"vaz_time_{rid}"] = str(parsed.get("laikas", "")).strip() or fallback_time
                    st.session_state[f"vaz_nr_{rid}"] = str(parsed.get("nr", "")).strip()
                    st.session_state[f"vaz_mat_{rid}"] = str(parsed.get("medziaga", "")).strip()
                    try:
                        q_val = float(parsed.get("kiekis", 0.0))
                    except (TypeError, ValueError):
                        q_val = 0.0
                    st.session_state[f"vaz_qty_{rid}"] = max(0.0, q_val)
                    v_u = parsed.get("vnt", "t")
                    st.session_state[f"vaz_vnt_{rid}"] = v_u if v_u in VNT_SARASAS else "t"
                    st.session_state[f"vaz_tr_{rid}"] = str(parsed.get("transportas", "")).strip()
                    st.session_state[f"vaz_note_{rid}"] = str(parsed.get("pastaba", "")).strip()

            if new_ids:
                if first_obj:
                    apply_detected_object("vaz", first_obj, objects_list)
                if len(st.session_state.vaz_rows) == 1:
                    first_id = st.session_state.vaz_rows[0]
                    if not st.session_state.get(f"vaz_nr_{first_id}") and st.session_state.get(f"vaz_qty_{first_id}", 0.0) == 0.0:
                        st.session_state.vaz_rows = new_ids
                    else:
                        st.session_state.vaz_rows.extend(new_ids)
                else:
                    st.session_state.vaz_rows.extend(new_ids)
                st.session_state.vaz_upload_key += 1
                st.session_state.flash_msg = f"Nuskaityta važtaraščių: {len(new_ids)}. Patikrink apačioje ir išsaugok."
                st.rerun()

    df_v = load_records("Vaztarasciai")

    with st.container(border=True):
        objektas = object_selector("vaz", objects_list)

    existing_pairs = set()
    if not df_v.empty and {"Data", "Vaztarascio_nr"}.issubset(df_v.columns):
        for _, r in df_v.iterrows():
            d_val = str(r["Data"]).strip()
            nr_norm = normalize_nr(r["Vaztarascio_nr"])
            if nr_norm:
                existing_pairs.add((d_val, nr_norm))

    collected_vaz = []
    seen_in_batch = set()
    dup_rids = []
    dup_labels = []
    has_unconfirmed_dup = False

    for idx, rid in enumerate(st.session_state.vaz_rows):
        if f"vaz_date_{rid}" not in st.session_state:
            st.session_state[f"vaz_date_{rid}"] = today_date
        if f"vaz_time_{rid}" not in st.session_state:
            st.session_state[f"vaz_time_{rid}"] = now_lt().strftime("%H:%M")

        with st.container(border=True):
            h_col, del_col = st.columns([5, 1], vertical_alignment="center")
            h_col.markdown(f"**Važtaraštis #{idx + 1}**")
            if del_col.button("✖", key=f"rm_vaz_{rid}", use_container_width=True):
                if len(st.session_state.vaz_rows) > 1:
                    st.session_state.vaz_rows.remove(rid)
                else:
                    st.session_state.vaz_row_counter += 1
                    st.session_state.vaz_rows = [st.session_state.vaz_row_counter]
                st.rerun()

            d_col, t_col, nr_col = st.columns([2, 1.3, 2])
            row_date = d_col.date_input("Data", key=f"vaz_date_{rid}")
            row_time = t_col.text_input("Laikas", key=f"vaz_time_{rid}")
            nr = nr_col.text_input("Važtaraščio Nr.", key=f"vaz_nr_{rid}")
            medziaga = st.text_input("Medžiaga", placeholder="Pvz., AC 16 PD B 70/100", key=f"vaz_mat_{rid}")
            c1, c2 = st.columns(2)
            kiekis = c1.number_input("Kiekis (NETO)", min_value=0.0, value=0.0, step=0.1, key=f"vaz_qty_{rid}")
            vnt = c2.selectbox("Vnt.", VNT_SARASAS, key=f"vaz_vnt_{rid}")
            transportas = st.text_input("Transportas / valst. nr.", key=f"vaz_tr_{rid}")
            pastaba = st.text_input("Pastaba", placeholder="Nebūtina", key=f"vaz_note_{rid}")

            row_date_str = row_date.strftime("%Y-%m-%d")
            nr_clean = nr.strip()
            nr_norm = normalize_nr(nr_clean)
            pair_key = (row_date_str, nr_norm)

            dup_reason = ""
            if nr_norm:
                if pair_key in existing_pairs:
                    dup_reason = f"⚠️ Nr. **{nr_clean}** datai **{row_date_str}** jau yra lentelėje!"
                elif pair_key in seen_in_batch:
                    dup_reason = f"⚠️ Dublikatas šiame pakete: Nr. **{nr_clean}** ({row_date_str}) jau yra aukščiau!"
                seen_in_batch.add(pair_key)

            if dup_reason:
                st.warning(dup_reason)
                dup_rids.append(rid)
                dup_labels.append(f"#{idx + 1} ({nr_clean})")
                if not st.checkbox("Vis tiek išsaugoti šį įrašą", key=f"vaz_dup_ok_{rid}"):
                    has_unconfirmed_dup = True

            collected_vaz.append(
                {
                    "Data": row_date_str,
                    "Laikas": row_time.strip() or now_lt().strftime("%H:%M"),
                    "Vaztarascio_nr": nr_clean,
                    "Medziaga": medziaga.strip(),
                    "Kiekis": kiekis,
                    "Vnt": vnt,
                    "Transportas": transportas.strip(),
                    "Pastaba": pastaba.strip(),
                }
            )

    if dup_rids:
        st.warning(f"⚠️ Rasti dublikatai: {', '.join(dup_labels)}")
        if st.button(f"🗑️ Pašalinti visus dublikatus ({len(dup_rids)})", use_container_width=True):
            remaining = [r for r in st.session_state.vaz_rows if r not in dup_rids]
            if not remaining:
                st.session_state.vaz_row_counter += 1
                remaining = [st.session_state.vaz_row_counter]
            st.session_state.vaz_rows = remaining
            st.session_state.flash_msg = f"Pašalinta dublikatų: {len(dup_rids)}"
            st.rerun()

    if st.button("➕ Pridėti dar vieną važtaraštį ranka", use_container_width=True):
        st.session_state.vaz_row_counter += 1
        st.session_state.vaz_rows.append(st.session_state.vaz_row_counter)
        st.rerun()

    if st.button("💾 Išsaugoti visus važtaraščius", type="primary", use_container_width=True):
        valid_vaz = [r for r in collected_vaz if r["Kiekis"] > 0]
        if has_unconfirmed_dup:
            st.error("Yra nepatvirtintų dublikatų – pašalink juos mygtuku aukščiau arba pažymėk varneles.")
        elif not valid_vaz:
            st.warning("Įvesk bent vieną važtaraštį su kiekiu didesniu nei 0.")
        else:
            save_object_if_new(objektas)
            rows_to_save = [
                {
                    "Data": r["Data"],
                    "Laikas": r["Laikas"],
                    "Objektas": objektas,
                    "Vaztarascio_nr": r["Vaztarascio_nr"],
                    "Medziaga": r["Medziaga"],
                    "Kiekis": r["Kiekis"],
                    "Vnt": r["Vnt"],
                    "Transportas": r["Transportas"],
                    "Pastaba": r["Pastaba"],
                }
                for r in valid_vaz
            ]
            if append_records_batch("Vaztarasciai", rows_to_save):
                st.session_state.vaz_row_counter += 1
                st.session_state.vaz_rows = [st.session_state.vaz_row_counter]
                st.session_state.vaz_ed_key += 1
                st.session_state.flash_msg = f"Išsaugota važtaraščių: {len(rows_to_save)}"
                st.rerun()

    render_recent_with_delete(df_v, "Vaztarasciai", "Paskutiniai važtaraščiai", "vaz")

# --- 2. ATLIKTŲ DARBŲ ĮVEDIMAS ---
elif st.session_state.page == "darbai":
    if st.button("← Atgal į pradžią", use_container_width=True):
        go_to("home")

    st.subheader("🛠️ Atliktų darbų įvedimas")
    if st.session_state.flash_msg:
        st.success(st.session_state.flash_msg)
        st.session_state.flash_msg = ""

    render_undo_banner("Atlikti_darbai", "work")

    objects_list = get_objects_list()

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
                        apply_detected_object("work", parsed["objektas"], objects_list)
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
                        st.warning("Įraše nepavyko atpažinti konkrečių darbų.")
            if col_clr.button("🗑️ Ištrinti", key="clr_work_audio", use_container_width=True):
                st.session_state.work_audio_key += 1
                st.rerun()

    with st.container(border=True):
        pasirinkta_data = st.date_input("Data", value=today_date, key="work_date")
        objektas = object_selector("work", objects_list)

    collected_works = []
    for idx, rid in enumerate(st.session_state.work_rows):
        with st.container(border=True):
            h_col, del_col = st.columns([5, 1], vertical_alignment="center")
            h_col.markdown(f"**Darbas #{idx + 1}**")
            if del_col.button("✖", key=f"rm_work_{rid}", use_container_width=True):
                if len(st.session_state.work_rows) > 1:
                    st.session_state.work_rows.remove(rid)
                else:
                    st.session_state.work_row_counter += 1
                    st.session_state.work_rows = [st.session_state.work_row_counter]
                st.rerun()

            darbo_tipas = st.selectbox("Darbo tipas", DARBU_SARASAS, key=f"work_sel_{rid}")
            if darbo_tipas == "Kitas darbas":
                darbo_tipas = st.text_input("Įrašyk darbo pavadinimą", key=f"work_custom_{rid}")
            c1, c2 = st.columns(2)
            kiekis = c1.number_input("Atliktas kiekis", min_value=0.0, value=0.0, step=1.0, key=f"work_qty_{rid}")
            vnt = c2.selectbox("Vnt.", DARBU_VNT_SARASAS, key=f"work_unit_{rid}")
            pastaba = st.text_input("Pastaba", placeholder="Nebūtina", key=f"work_note_{rid}")
            collected_works.append(
                {"Darbo_tipas": darbo_tipas.strip(), "Kiekis": kiekis, "Vnt": vnt, "Pastaba": pastaba.strip()}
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
            save_object_if_new(objektas)
            now_time = now_lt().strftime("%H:%M")
            date_str = pasirinkta_data.strftime("%Y-%m-%d")
            rows_to_save = [
                {
                    "Data": date_str,
                    "Laikas": now_time,
                    "Objektas": objektas,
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
                st.session_state.work_ed_key += 1
                st.session_state.flash_msg = f"Išsaugota darbų eilučių: {len(rows_to_save)}"
                st.rerun()

    df_d = load_records("Atlikti_darbai")
    render_recent_with_delete(df_d, "Atlikti_darbai", "Paskutiniai atlikti darbai", "work")

# --- 3. SUNAUDOTOS MEDŽIAGOS ---
elif st.session_state.page == "medziagos":
    if st.button("← Atgal į pradžią", use_container_width=True):
        go_to("home")

    st.subheader("🧱 Sunaudotos medžiagos")
    if st.session_state.flash_msg:
        st.success(st.session_state.flash_msg)
        st.session_state.flash_msg = ""

    render_undo_banner("Sunaudotos_medziagos", "mat")

    objects_list = get_objects_list()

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
                        apply_detected_object("mat", parsed["objektas"], objects_list)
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
                        st.warning("Įraše nepavyko atpažinti konkrečių medžiagų.")
            if col_clr.button("🗑️ Ištrinti", key="clr_mat_audio", use_container_width=True):
                st.session_state.mat_audio_key += 1
                st.rerun()

    with st.container(border=True):
        pasirinkta_data = st.date_input("Data", value=today_date, key="mat_date")
        objektas = object_selector("mat", objects_list)

    collected_rows = []
    for idx, rid in enumerate(st.session_state.mat_rows):
        with st.container(border=True):
            h_col, del_col = st.columns([5, 1], vertical_alignment="center")
            h_col.markdown(f"**Medžiaga #{idx + 1}**")
            if del_col.button("✖", key=f"rm_row_{rid}", use_container_width=True):
                if len(st.session_state.mat_rows) > 1:
                    st.session_state.mat_rows.remove(rid)
                else:
                    st.session_state.mat_row_counter += 1
                    st.session_state.mat_rows = [st.session_state.mat_row_counter]
                st.rerun()

            medz = st.selectbox("Medžiaga", MEDZIAGU_SARASAS, key=f"mat_sel_{rid}")
            if medz == "Kita medžiaga":
                medz = st.text_input("Įrašyk medžiagos pavadinimą", key=f"mat_custom_{rid}")
            c1, c2 = st.columns(2)
            kiekis = c1.number_input("Kiekis", min_value=0.0, value=0.0, step=0.5, key=f"mat_qty_{rid}")
            vnt = c2.selectbox("Vnt.", VNT_SARASAS, key=f"mat_unit_{rid}")
            pastaba = st.text_input("Pastaba", placeholder="Nebūtina", key=f"mat_note_{rid}")
            collected_rows.append(
                {"Medziaga": medz.strip(), "Kiekis": kiekis, "Vnt": vnt, "Pastaba": pastaba.strip()}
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
            save_object_if_new(objektas)
            now_time = now_lt().strftime("%H:%M")
            date_str = pasirinkta_data.strftime("%Y-%m-%d")
            rows_to_save = [
                {
                    "Data": date_str,
                    "Laikas": now_time,
                    "Objektas": objektas,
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
                st.session_state.mat_ed_key += 1
                st.session_state.flash_msg = f"Išsaugota medžiagų eilučių: {len(rows_to_save)}"
                st.rerun()

    df_m = load_records("Sunaudotos_medziagos")
    render_recent_with_delete(df_m, "Sunaudotos_medziagos", "Paskutiniai medžiagų įrašai", "mat")

# --- 4. FILTRUOJAMA SUVESTINĖ / ATASKAITA ---
elif st.session_state.page == "suvestine":
    if st.button("← Atgal į pradžią", use_container_width=True):
        go_to("home")

    st.subheader("📊 Suvestinė / Ataskaita")
    objects_list = get_objects_list()
    first_of_month = today_date.replace(day=1)

    with st.container(border=True):
        sel_obj = st.selectbox("Objektas", ["Visi objektai"] + objects_list)
        c1, c2 = st.columns(2)
        d_from = c1.date_input("Data nuo", value=first_of_month, key="rep_from")
        d_to = c2.date_input("Data iki", value=today_date, key="rep_to")

    def filter_df(df: pd.DataFrame) -> pd.DataFrame:
        if df.empty or "Data" not in df.columns:
            return pd.DataFrame()
        out = df.copy()
        out["_dt"] = pd.to_datetime(out["Data"], errors="coerce").dt.date
        out = out[(out["_dt"] >= d_from) & (out["_dt"] <= d_to)]
        if sel_obj != "Visi objektai" and "Objektas" in out.columns:
            out = out[out["Objektas"].astype(str).str.strip() == sel_obj]
        return out.drop(columns=["_dt"])

    df_v = filter_df(load_records("Vaztarasciai"))
    df_d = filter_df(load_records("Atlikti_darbai"))
    df_m = filter_df(load_records("Sunaudotos_medziagos"))

    with st.container(border=True):
        st.markdown("**📄 Atvežta pagal važtaraščius**")
        if df_v.empty:
            st.caption("Įrašų pasirinktam laikotarpiui nėra.")
        else:
            df_v["Kiekis"] = pd.to_numeric(df_v["Kiekis"], errors="coerce").fillna(0)
            st.dataframe(df_v.groupby(["Medziaga", "Vnt"], as_index=False)["Kiekis"].sum(), use_container_width=True, hide_index=True)
            st.download_button(
                "⬇️ Atsisiųsti važtaraščius (CSV)",
                df_v.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"vaztarasciai_{d_from}_{d_to}.csv",
                mime="text/csv",
                use_container_width=True,
            )

    with st.container(border=True):
        st.markdown("**🛠️ Atlikti darbai**")
        if df_d.empty:
            st.caption("Įrašų pasirinktam laikotarpiui nėra.")
        else:
            df_d["Kiekis"] = pd.to_numeric(df_d["Kiekis"], errors="coerce").fillna(0)
            st.dataframe(df_d.groupby(["Darbo_tipas", "Vnt"], as_index=False)["Kiekis"].sum(), use_container_width=True, hide_index=True)
            st.download_button(
                "⬇️ Atsisiųsti atliktus darbus (CSV)",
                df_d.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"atlikti_darbai_{d_from}_{d_to}.csv",
                mime="text/csv",
                use_container_width=True,
            )

    with st.container(border=True):
        st.markdown("**🧱 Sunaudotos medžiagos**")
        if df_m.empty:
            st.caption("Įrašų pasirinktam laikotarpiui nėra.")
        else:
            df_m["Kiekis"] = pd.to_numeric(df_m["Kiekis"], errors="coerce").fillna(0)
            st.dataframe(df_m.groupby(["Medziaga", "Vnt"], as_index=False)["Kiekis"].sum(), use_container_width=True, hide_index=True)
            st.download_button(
                "⬇️ Atsisiųsti sunaudotas medžiagas (CSV)",
                df_m.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"sunaudotos_medziagos_{d_from}_{d_to}.csv",
                mime="text/csv",
                use_container_width=True,
            )
