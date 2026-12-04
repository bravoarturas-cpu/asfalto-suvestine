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
            linear-gradient(180deg, rgba(12, 15, 20, 0.56) 0%, rgba(12, 15, 20, 0.72) 100%),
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
        background-color: rgba(18, 22, 29, 0.78) !important;
        border: 1px solid rgba(255, 255, 255, 0.16) !important;
        border-radius: 14px;
        padding: 0.45rem 0.6rem;
        margin-bottom: 0.75rem;
    }}

    .stButton > button {{
        min-height: 3.4rem;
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

    h1, h2, h3, label,
    [data-testid="stMetricValue"],
    [data-testid="stMetricLabel"],
    [data-testid="stCaptionContainer"],
    div[data-testid="stVerticalBlockBorderWrapper"] [data-testid="stMarkdownContainer"] p,
    div[data-testid="stVerticalBlockBorderWrapper"] [data-testid="stMarkdownContainer"] li {{
        color: #f3f5f8 !important;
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


def init_local_fallback() -> None:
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
    if "mat_queue" not in st.session_state:
        st.session_state.mat_queue = []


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


def go_to(page_name: str) -> None:
    st.session_state.page = page_name
    st.rerun()


init_local_fallback()
sheets_connected = get_spreadsheet() is not None
today_str = datetime.now().strftime("%Y-%m-%d")

# --- PRADINIS EKRANAS (3 DIDELI MYGTUKAI) ---
if st.session_state.page == "home":
    st.title("🛣️ Kelių darbų knygutė")
    if sheets_connected:
        st.caption(f"🟢 Prijungta prie „Google Sheets“ · {today_str}")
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
        objektas = st.text_input("Objektas / gatvė", placeholder="Pvz., Utena, Aušros g.")
        nr = st.text_input("Važtaraščio Nr.", value=pre.get("nr", ""))
        medziaga = st.text_input("Medžiaga", value=pre.get("medziaga", ""), placeholder="Pvz., AC 11 surf, Skalda 0/32")
        c1, c2 = st.columns(2)
        kiekis = c1.number_input("Kiekis", min_value=0.0, value=float(pre.get("kiekis", 0.0)), step=0.1)
        vnt = c2.selectbox("Vnt.", ["t", "m³", "m²", "vnt.", "l"])
        transportas = st.text_input("Transportas / valst. nr.", value=pre.get("transportas", ""))
        pastaba = st.text_input("Pastaba", placeholder="Nebūtina")

        if st.button("💾 Išsaugoti važtaraštį", type="primary", use_container_width=True):
            now = datetime.now()
            row = {
                "Data": now.strftime("%Y-%m-%d"),
                "Laikas": now.strftime("%H:%M"),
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
                st.success("Važtaraštis išsaugotas.")
                st.rerun()

    df_v = load_records("Vaztarasciai")
    if not df_v.empty:
        with st.container(border=True):
            st.markdown("**Paskutiniai važtaraščiai**")
            st.dataframe(df_v.tail(10).iloc[::-1], use_container_width=True, hide_index=True)

# --- 2. ATLIKTŲ DARBŲ ĮVEDIMAS ---
elif st.session_state.page == "darbai":
    if st.button("← Atgal į pradžią", use_container_width=True):
        go_to("home")

    st.subheader("🛠️ Atliktų darbų įvedimas")

    with st.container(border=True):
        objektas = st.text_input("Objektas / gatvė / PK", placeholder="Pvz., Kelias 111, PK 4+200")
        darbo_tipas = st.selectbox(
            "Darbo tipas",
            [
                "Asfalto frezavimas",
                "Asfaltavimas",
                "Pagrindo įrengimas / stabilizavimas",
                "Bortų keitimas / statymas",
                "Pralaidų montavimas",
                "Duobių remontas",
                "Trinkelių klojimas",
                "Kitas darbas",
            ],
        )
        if darbo_tipas == "Kitas darbas":
            darbo_tipas = st.text_input("Įrašyk darbo pavadinimą")

        c1, c2 = st.columns(2)
        kiekis = c1.number_input("Atliktas kiekis", min_value=0.0, value=0.0, step=1.0)
        vnt = c2.selectbox("Vnt.", ["m²", "m", "m³", "t", "vnt.", "val."])
        pastaba = st.text_area("Pastaba", height=80, placeholder="Trumpa detalė, kliūtis ar technika...")

        if st.button("💾 Išsaugoti darbą", type="primary", use_container_width=True):
            now = datetime.now()
            row = {
                "Data": now.strftime("%Y-%m-%d"),
                "Laikas": now.strftime("%H:%M"),
                "Objektas": objektas.strip(),
                "Darbo_tipas": darbo_tipas.strip(),
                "Kiekis": kiekis,
                "Vnt": vnt,
                "Pastaba": pastaba.strip(),
            }
            if append_record("Atlikti_darbai", row):
                st.success("Darbas įrašytas.")
                st.rerun()

    df_d = load_records("Atlikti_darbai")
    if not df_d.empty:
        with st.container(border=True):
            st.markdown("**Paskutiniai atlikti darbai**")
            st.dataframe(df_d.tail(10).iloc[::-1], use_container_width=True, hide_index=True)

# --- 3. SUNAUDOTOS MEDŽIAGOS (SU DATA IR EILE) ---
elif st.session_state.page == "medziagos":
    if st.button("← Atgal į pradžią", use_container_width=True):
        go_to("home")

    st.subheader("🧱 Sunaudotos medžiagos")

    with st.container(border=True):
        c_date, c_obj = st.columns([1, 2])
        pasirinkta_data = c_date.date_input("Data", value=date.today())
        objektas = c_obj.text_input("Objektas / gatvė", placeholder="Pvz., Utena, Aušros g.")

        medz_pasirinkimas = st.selectbox(
            "Medžiaga",
            [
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
            ],
        )
        if medz_pasirinkimas == "Kita medžiaga":
            medz_pasirinkimas = st.text_input("Įrašyk medžiagos pavadinimą")

        c1, c2 = st.columns(2)
        kiekis = c1.number_input("Sunaudotas kiekis", min_value=0.0, value=0.0, step=0.5)
        vnt = c2.selectbox("Vnt.", ["t", "m³", "m²", "vnt.", "l", "kg"])
        pastaba = st.text_input("Pastaba", placeholder="Nebūtina (pvz., liko objekte)")

        if st.button("➕ Pridėti į eilę", use_container_width=True):
            mat_name = medz_pasirinkimas.strip()
            note_txt = pastaba.strip()
            if not mat_name:
                st.warning("Įrašyk medžiagos pavadinimą.")
            elif kiekis <= 0:
                st.warning("Įvesk kiekį didesnį nei 0.")
            else:
                # Jei ta pati medžiaga ir mato vnt. jau yra eilėje – supliusuojam
                merged = False
                for item in st.session_state.mat_queue:
                    if item["Medziaga"] == mat_name and item["Vnt"] == vnt:
                        item["Kiekis"] = round(item["Kiekis"] + kiekis, 3)
                        if note_txt:
                            item["Pastaba"] = f"{item['Pastaba']}; {note_txt}".strip("; ")
                        merged = True
                        break
                if not merged:
                    st.session_state.mat_queue.append(
                        {
                            "Medziaga": mat_name,
                            "Kiekis": round(kiekis, 3),
                            "Vnt": vnt,
                            "Pastaba": note_txt,
                        }
                    )
                st.rerun()

    # Paruošta eilė išsaugojimui
    if st.session_state.mat_queue:
        with st.container(border=True):
            st.markdown(f"**Paruošta eilė ({pasirinkta_data.strftime('%Y-%m-%d')}):**")
            for idx, item in enumerate(st.session_state.mat_queue):
                col_txt, col_del = st.columns([5, 1])
                note_part = f" · *{item['Pastaba']}*" if item["Pastaba"] else ""
                col_txt.markdown(f"**{idx + 1}. {item['Medziaga']}** — {item['Kiekis']} {item['Vnt']}{note_part}")
                if col_del.button("❌", key=f"del_mat_{idx}"):
                    st.session_state.mat_queue.pop(idx)
                    st.rerun()

            b1, b2 = st.columns([3, 1])
            if b1.button(
                f"💾 Išsaugoti visą eilę ({len(st.session_state.mat_queue)})",
                type="primary",
                use_container_width=True,
            ):
                now_time = datetime.now().strftime("%H:%M")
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
                    for item in st.session_state.mat_queue
                ]
                if append_records_batch("Sunaudotos_medziagos", rows_to_save):
                    st.session_state.mat_queue = []
                    st.success(f"Išsaugota įrašų: {len(rows_to_save)}")
                    st.rerun()

            if b2.button("🗑️ Valyti", use_container_width=True):
                st.session_state.mat_queue = []
                st.rerun()

    df_m = load_records("Sunaudotos_medziagos")
    if not df_m.empty:
        with st.container(border=True):
            st.markdown("**Paskutiniai medžiagų įrašai**")
            st.dataframe(df_m.tail(10).iloc[::-1], use_container_width=True, hide_index=True)
