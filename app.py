import io
import json
import re
import time
import altair as alt
import pandas as pd
import streamlit as st
from PIL import Image, ImageOps
from google import genai
from google.genai import types

st.set_page_config(
    page_title="Asfalto važtaraščių suvestinė",
    page_icon="🛣️",
    layout="wide",
)

# --- Grafinių stilių pritaikymas ---
st.markdown(
    """
    <style>
    .main-banner {
        background: linear-gradient(90deg, #1E293B 0%, #334155 100%);
        padding: 1.3rem 1.6rem;
        border-radius: 12px;
        color: #F8FAFC;
        margin-bottom: 1.2rem;
        border-left: 6px solid #F59E0B;
    }
    .main-banner h1 {
        margin: 0;
        font-size: 1.85rem;
        color: #FFFFFF;
    }
    .main-banner p {
        margin: 0.35rem 0 0 0;
        color: #CBD5E1;
        font-size: 0.98rem;
    }
    div[data-testid="stMetric"] {
        background-color: #F8FAFC;
        border: 1px solid #E2E8F0;
        padding: 0.85rem 1rem;
        border-radius: 10px;
        box-shadow: 0 1px 2px rgba(0, 0, 0, 0.04);
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown(
    """
    <div class="main-banner">
        <h1>🛣️ Asfalto važtaraščių ir logistikos suvestinė</h1>
        <p>Automatizuotas svėrimo čekių nuskaitymas, svorių bei dublikatų kontrolė, rankraštinių prastovų atpažinimas ir Excel ataskaitos.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

# --- Šoninė juosta ---
with st.sidebar:
    st.header("⚙️ Objekto nustatymai")
    objektas = st.text_input("Objekto pavadinimas", placeholder="Pvz., Vyžuonų g., Utena")
    dienos_planas = st.number_input("Dienos planas (t)", min_value=0.0, value=0.0, step=10.0)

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

# --- Sesijos atmintis ---
if "duomenys" not in st.session_state:
    st.session_state.duomenys = []
if "apdoroti_failai" not in st.session_state:
    st.session_state.apdoroti_failai = set()


def normalizuoti_data(tekstas: str) -> str:
    t = (tekstas or "").strip()
    m = re.match(r"^(\d{1,2})[./-](\d{1,2})[./-](\d{4})$", t)
    if m:
        d, men, metai = m.groups()
        return f"{metai}-{int(men):02d}-{int(d):02d}"
    return t


def paruosti_nuotrauka(failas) -> bytes:
    failas.seek(0)
    img = Image.open(failas)
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((1600, 1600))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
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


def nuskaityti_ceki(img_bytes: bytes, raktas: str, pagrindinis_modelis: str) -> dict:
    client = genai.Client(
        api_key=raktas,
        http_options=types.HttpOptions(timeout=35_000),
    )
    uzklausa = """
    Iš šios lietuviško asfalto svėrimo čekio nuotraukos ištrauk tikslius duomenis.
    Taisyklės:
    - Jei mišinio pavadinimas nukeltas į kitą eilutę (pvz., "50/7" ir kitoje eilutėje "0"), sujunk į vientisą tekstą ("AC 11 AN B 50/70").
    - Jei parašyta "Sverimas 1" ir "Sverimas 2", didesnis svoris yra "bruto_t", mažesnis – "tara_t".
    - Svorius iš kg paversk į tonas (padalink iš 1000).
    - Datą iš "Sverimas 2" visada pateik formatu YYYY-MM-DD (pvz., jei parašyta 10/6/2026, tai reiškia 2026-06-10).
    - Jei ant čekio yra ranka rašytų pastabų (pvz., apie prastovą), nurašyk jas į "pastabos".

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
    if isinstance(rez, list) and rez:
        rez = rez[0]
    return rez


def ikelti_demo_duomenis():
    pavyzdziai = [
        {
            "Failas": "demo_cekis_1.jpg",
            "Svėrimo Nr.": "2734/2026",
            "Data": "2026-06-10",
            "Laikas": "08:16",
            "Auto Nr.": "NUT190",
            "Vežėjas": 'AB "KELIŲ PRIEŽIŪRA"',
            "Objektas": "Vyžuonų g. Utena",
            "Mišinys": "Asfaltbetonis AC 11 AN B 50/70",
            "Tara (t)": 14.16,
            "Bruto (t)": 26.68,
            "Neto (t)": 12.52,
            "Prastova / Pastabos": "",
            "Patikra": "✅ OK",
        },
        {
            "Failas": "demo_cekis_2.jpg",
            "Svėrimo Nr.": "2740/2026",
            "Data": "2026-06-10",
            "Laikas": "09:11",
            "Auto Nr.": "NIY192/JI653",
            "Vežėjas": 'UAB "BALTIKA BUS"',
            "Objektas": "Vyžuonų g. Utena",
            "Mišinys": "Asfaltbetonis AC 11 AN B 50/70",
            "Tara (t)": 14.08,
            "Bruto (t)": 40.74,
            "Neto (t)": 26.66,
            "Prastova / Pastabos": "Obj. Pr. 9:50–12:20",
            "Patikra": "📝 Yra pastabų",
        },
        {
            "Failas": "demo_cekis_3.jpg",
            "Svėrimo Nr.": "2741/2026",
            "Data": "2026-06-10",
            "Laikas": "09:20",
            "Auto Nr.": "MPS038/TI841",
            "Vežėjas": 'UAB "BALTIKA BUS"',
            "Objektas": "Vyžuonų g. Utena",
            "Mišinys": "Asfaltbetonis AC 11 AN B 50/70",
            "Tara (t)": 13.86,
            "Bruto (t)": 40.72,
            "Neto (t)": 26.86,
            "Prastova / Pastabos": "Prastova įsikrovime 10:00–14:30",
            "Patikra": "📝 Yra pastabų",
        },
    ]
    st.session_state.duomenys = pavyzdziai
    st.session_state.apdoroti_failai = {p["Failas"] for p in pavyzdziai}


def sugeneruoti_excel(df_pagrindinis: pd.DataFrame, neto_serija: pd.Series) -> bytes:
    buferis = io.BytesIO()
    eksporto_df = df_pagrindinis.copy()
    eksporto_df["Neto (t)"] = neto_serija

    # Pridedame bendrą sumos eilutę apačioje
    sumos_eilute = {col: "" for col in eksporto_df.columns}
    sumos_eilute["Failas"] = "VISO:"
    sumos_eilute["Neto (t)"] = round(float(neto_serija.sum()), 3)
    if "Bruto (t)" in eksporto_df.columns:
        sumos_eilute["Bruto (t)"] = round(float(pd.to_numeric(eksporto_df["Bruto (t)"], errors="coerce").fillna(0).sum()), 3)
    if "Tara (t)" in eksporto_df.columns:
        sumos_eilute["Tara (t)"] = round(float(pd.to_numeric(eksporto_df["Tara (t)"], errors="coerce").fillna(0).sum()), 3)

    df_su_suma = pd.concat([eksporto_df, pd.DataFrame([sumos_eilute])], ignore_index=True)

    with pd.ExcelWriter(buferis, engine="openpyxl") as writer:
        df_su_suma.to_excel(writer, index=False, sheet_name="Vaztarasciai")

        if "Mišinys" in eksporto_df.columns:
            pagal_misini = (
                eksporto_df.groupby("Mišinys", dropna=False)["Neto (t)"]
