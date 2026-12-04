import base64
import re
from datetime import date, datetime
from pathlib import Path

import gspread
import pandas as pd
import streamlit as st
from google.oauth2.service_account import Credentials
from PIL import Image, ImageOps

try:
    import pytesseract
except ImportError:
    pytesseract = None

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
    if "mat_row_counter" not in st.session_state:
        st.session_state.mat_row_counter = 1
    if "mat_rows" not in st.session_state:
        st.session_state.mat_rows = [1]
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
