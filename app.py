import io
import json
import re
import time
import altair as alt
import pandas as pd
import streamlit as st
from PIL import Image, ImageEnhance, ImageOps
from google import genai
from google.genai import types

st.set_page_config(
    page_title="Asfalto važtaraščių suvestinė",
    page_icon="🛣️",
    layout="wide",
)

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
    "Prastova / Pastabos",
    "Patikra",
]

# --- Frezuoto ir duobėto asfalto grafinis dizainas (CSS + inline SVG) ---
st.markdown(
    """
    <style>
    /* Pagrindinis darbinis fonas: šviesus nufrezuoto pagrindo raštas su subtiliomis frezos vagelėmis */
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

    /* Kairė šoninė juosta: tamsus frezuotas asfaltas */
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

    [data-testid="stSidebar"] input {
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

    /* Viršutinė antraštė: nufrezuota kelio danga su išfrezuotos duobės kontūru ir geltona kelio juosta */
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
        padding: 1.5rem 1.8rem;
        border-radius: 14px;
        color: #F8FAFC;
        margin-bottom: 1.25rem;
        border: 1px solid #334155;
        border-bottom: 5px dashed #F59E0B;
        box-shadow: 0 10px 24px rgba(15, 23, 42, 0.22);
    }

    .pothole-art {
        position: absolute;
        right: -15px;
        top: -15px;
        width: 260px;
        height: 155px;
        opacity: 0.55;
        pointer-events: none;
    }

    .asphalt-banner h1 {
        position: relative;
        z-index: 2;
        margin: 0;
        font-size: 1.85rem;
        font-weight: 800;
        letter-spacing: 0.3px;
        color: #FFFFFF;
        text-shadow: 0 2px 6px rgba(0, 0, 0, 0.6);
    }

    .asphalt-banner p {
        position: relative;
        z-index: 2;
        margin: 0.45rem 0 0 0;
        color: #CBD5E1;
        font-size: 0.98rem;
        max-width: 780px;
    }

    .road-badge {
        position: relative;
        z-index: 2;
        display: inline-block;
        background-color: #F59E0B;
        color: #111827;
        font-weight: 700;
        font-size: 0.75rem;
        text-transform: uppercase;
        letter-spacing: 0.8px;
        padding: 0.2rem 0.65rem;
        border-radius: 5px;
        margin-bottom: 0.55rem;
    }

    /* Metrikų kortelės kaip kelio borteliai su geltonu akcentu */
    div[data-testid="stMetric"] {
        background: linear-gradient(180deg, #FFFFFF 0%, #F8FAFC 100%);
        border: 1px solid #CBD5E1;
        border-left: 5px solid #F59E0B;
        padding: 0.9rem 1.05rem;
        border-radius: 10px;
        box-shadow: 0 3px 8px rgba(15, 23, 42, 0.07);
    }

    /* Pagrindinis veiksmo mygtukas */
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
        margin: 1.2rem 0;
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
        <div class="road-badge">Kelių tiesybos ir remonto kontrolė</div>
        <h1>🛣️ Asfalto važtaraščių ir logistikos suvestinė</h1>
        <p>Automatizuotas svėrimo čekių nuskaitymas, svorių bei dublikatų kontrolė, rankraštinių prastovų atpažinimas ir Excel ataskaitos.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

# --- Sesijos atmintis ---
if "duomenys" not in st.session_state:
    st.session_state.duomenys = []
if "apdoroti_failai" not in st.session_state:
    st.session_state.apdoroti_failai = set()
if "pranesimas" not in st.session_state:
    st.session_state.pranesimas = ""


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


def ikelti_is_excel(xlsx_failas) -> tuple[int, int]:
    try:
        df_xlsx = pd.read_excel(xlsx_failas, sheet_name="Vaztarasciai")
    except Exception:
        xlsx_failas.seek(0)
        df_xlsx = pd.read_excel(xlsx_failas, sheet_name=0)

    if df_xlsx.empty:
        return 0, 0

    for stulp in STULPELIAI:
        if stulp not in df_xlsx.columns:
            df_xlsx[stulp] = 0.0 if "(t)" in stulp else ""

    prideta = 0
    praleista = 0

    for _, eil in df_xlsx.iterrows():
        failo_pav = isvalyti_teksta(eil.get("Failas", ""))
        nr = isvalyti_teksta(eil.get("Svėrimo Nr.", ""))
        auto = isvalyti_teksta(eil.get("Auto Nr.", "")).upper()

        # Atmetame apatinę "VISO:" sumos eilutę ir tuščias eilutes
        if failo_pav.upper().startswith("VISO"):
            continue
        if not failo_pav and not nr and not auto:
            continue

        tara = round(float(pd.to_numeric(eil.get("Tara (t)", 0), errors="coerce") or 0.0), 3)
        bruto = round(float(pd.to_numeric(eil.get("Bruto (t)", 0), errors="coerce") or 0.0), 3)
        neto = round(float(pd.to_numeric(eil.get("Neto (t)", 0), errors="coerce") or 0.0), 3)
        data = normalizuoti_data(eil.get("Data", ""))
        laikas = isvalyti_teksta(eil.get("Laikas", ""))

        jau_yra = any(
            (nr and e["Svėrimo Nr."] == nr)
            or (failo_pav and e["Failas"] == failo_pav and e["Neto (t)"] == neto)
            for e in st.session_state.duomenys
        )
        if jau_yra:
            praleista += 1
            continue

        st.session_state.duomenys.append({
            "Failas": failo_pav or f"excel_irasas_{len(st.session_state.duomenys) + 1}",
            "Svėrimo Nr.": nr,
            "Data": data,
            "Laikas": laikas,
            "Auto Nr.": auto,
            "Vežėjas": isvalyti_teksta(eil.get("Vežėjas", "")),
            "Objektas": isvalyti_teksta(eil.get("Objektas", "")),
            "Mišinys": isvalyti_teksta(eil.get("Mišinys", "")),
            "Tara (t)": tara,
            "Bruto (t)": bruto,
            "Neto (t)": neto,
            "Prastova / Pastabos": isvalyti_teksta(eil.get("Prastova / Pastabos", "")),
            "Patikra": isvalyti_teksta(eil.get("Patikra", "")) or "✅ OK",
        })
        if failo_pav:
            st.session_state.apdoroti_failai.add(failo_pav)
        prideta += 1

    return prideta, praleista


# --- Šoninė juosta ---
with st.sidebar:
    st.header("⚙️ Objekto nustatymai")
    objektas = st.text_input("Objekto pavadinimas", placeholder="Pvz., Vyžuonų g., Utena")
    dienos_planas = st.number_input("Dienos planas (t)", min_value=0.0, value=0.0, step=10.0)

    with st.expander("📂 Pratęsti pamainą (.xlsx)"):
        st.caption("Įkelk anksčiau atsisiųstą Excel failą – programa atkurs įrašus ir leis pridėti naujus čekius.")
        excel_failas = st.file_uploader(
            "Pasirink .xlsx suvestinę",
            type=["xlsx"],
            key="excel_pamainos_tesimas",
        )
        if excel_failas is not None:
            if st.button("📥 Užkrauti į suvestinę", use_container_width=True):
                try:
                    prideta, praleista = ikelti_is_excel(excel_failas)
                    if prideta > 0:
                        papild = f" (praleista dublikatų: {praleista})" if praleista else ""
                        st.session_state.pranesimas = f"Atkurta pamainos įrašų iš Excel: {prideta}{papild}."
                    elif praleista > 0:
                        st.session_state.pranesimas = "Visi šio Excel failo įrašai jau yra dabartinėje suvestinėje."
                    else:
                        st.session_state.pranesimas = "Excel faile tinkamų įrašų nerasta."
                    st.rerun()
                except Exception as e:
                    st.error(f"Nepavyko perskaityti Excel failo: {e}")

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

    with st.expander("🛠️ Techniniai nustatymai"):
        modelio_pav = st.text_input("Pagrindinis DI modelis", value="gemini-3.5-flash-lite").strip()
        st.caption("Esant apkrovai programa automatiškai persijungia į 3.1-flash-lite arba 3.7-flash.")

    st.divider()
    st.markdown("**🎓 Projekto komanda:**\n- Artūras Baltuška\n- *(vieta kitiems komandos nariams)*")


def apdoroti_paveiksleli(failas, blankus_rezimas: bool = False) -> Image.Image:
    failas.seek(0)
    img = Image.open(failas)
    img = ImageOps.exif_transpose(img).convert("RGB")
    maks_dydis = (2000, 2000) if blankus_rezimas else (1800, 1800)
    img.thumbnail(maks_dydis)

    if blankus_rezimas:
        # Ištraukiame kontrastą ir prigesiname peršviestą baltą termopopierių, išlaikant spalvas (pvz., mėlyną tušinuką)
        img = ImageOps.autocontrast(img, cutoff=1)
        img = ImageEnhance.Brightness(img).enhance(0.92)
        img = ImageEnhance.Contrast(img).enhance(1.55)
        img = ImageEnhance.Sharpness(img).enhance(2.0)

    return img


def paruosti_nuotrauka(failas, blankus_rezimas: bool = False) -> bytes:
    img = apdoroti_paveiksleli(failas, blankus_rezimas=blankus_rezimas)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92 if blankus_rezimas else 88)
    return buf.getvalue()


def iskviesti_modeli(client, nuotraukos_dalis, uzklausa: str, modelis: str) -> str:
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
                contents=[nuotraukos_dalis, uzklausa],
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


def nuskaityti_ceki(img_bytes: bytes, raktas: str, pagrindinis_modelis: str, blankus_rezimas: bool = False) -> dict:
    client = genai.Client(
        api_key=raktas,
        http_options=types.HttpOptions(timeout=35_000),
    )
    papildoma_pastaba = (
        "\n    - Čekis gali būti išblukęs, peršviestas arba su šešėliais – atidžiai patikrink skaitmenis (ypač 3/8, 5/6, 1/7) ir pasitikrink, ar Bruto - Tara = Neto."
        if blankus_rezimas
        else ""
    )
    uzklausa = f"""
    Iš šios lietuviško asfalto svėrimo čekio nuotraukos ištrauk tikslius duomenis.
    Taisyklės:
    - Jei mišinio pavadinimas nukeltas į kitą eilutę (pvz., "50/7" ir kitoje eilutėje "0"), sujunk į vientisą tekstą ("AC 11 AN B 50/70").
    - Jei parašyta "Sverimas 1" ir "Sverimas 2", didesnis svoris yra "bruto_t", mažesnis – "tara_t".
    - Svorius iš kg paversk į tonas (padalink iš 1000).
    - Datą iš "Sverimas 2" visada pateik formatu YYYY-MM-DD (pvz., jei parašyta 10/6/2026, tai reiškia 2026-06-10).
    - Jei ant čekio yra ranka rašytų pastabų (pvz., apie prastovą), nurašyk jas į "pastabos".{papildoma_pastaba}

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
    - "pastabos": ranka rašytos pastabos (jei nėra, "")
    Jei skaičiaus nėra, įrašyk 0.0.
    """
    nuotraukos_dalis = types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg")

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
    paskutine_klaida = None

    for bandymas in range(2):
        for modelis in modeliu_eile:
            try:
                tekstas = iskviesti_modeli(client, nuotraukos_dalis, uzklausa, modelis)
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
            time.sleep(20)

    if tekstas is None:
        raise paskutine_klaida

    if tekstas.startswith("```"):
        tekstas = tekstas.strip("`")
        if tekstas.startswith("json"):
            tekstas = tekstas[4:].strip()

    rez = json.loads(tekstas)
    if isinstance(rez,
