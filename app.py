import io
import json
import pandas as pd
import streamlit as st
from PIL import Image
from google import genai
from google.genai import types

st.set_page_config(
    page_title="Asfalto važtaraščių suvestinė",
    page_icon="🛣️",
    layout="wide",
)

st.title("🛣️ Asfalto važtaraščių suvestinė")
st.caption("Įkelk arba nufotografuok svėrimo čekius – programa juos nuskaitys, patikrins svorius ir paruoš Excel suvestinę.")

# --- Šoninė juosta (nustatymai ir komanda) ---
with st.sidebar:
    st.header("Objekto nustatymai")
    objektas = st.text_input("Objekto pavadinimas", placeholder="Pvz., Molėtų g. remontas")
    dienos_planas = st.number_input("Dienos planas (t)", min_value=0.0, value=0.0, step=10.0)

    api_key = ""
    try:
        api_key = st.secrets["GEMINI_API_KEY"]
    except Exception:
        pass

    if not api_key:
        st.divider()
        api_key = st.text_input("Gemini API raktas", type="password", help="Įvesk raktą arba išsaugok jį Streamlit Secrets nustatymuose.")

    st.divider()
    st.markdown("**Projekto komanda:**\n- Artūras Baltuška\n- *(čia vėliau įrašysim kitus narius)*")

# --- Sesijos atmintis, kad duomenys nedingtų koreguojant ---
if "duomenys" not in st.session_state:
    st.session_state.duomenys = []
if "apdoroti_failai" not in st.session_state:
    st.session_state.apdoroti_failai = set()


def nuskaityti_ceki(nuotrauka: Image.Image, raktas: str) -> dict:
    client = genai.Client(api_key=raktas)
    uzklausa = """
    Iš šios asfalto važtaraščio arba svėrimo čekio nuotraukos ištrauk duomenis.
    Grąžink TIK JSON objektą su šiais raktais:
    - "vaztarastis_nr": važtaraščio ar čekio numeris (tekstas; jei nėra, "")
    - "data": data formatu YYYY-MM-DD (jei nėra, "")
    - "laikas": laikas formatu HH:MM (jei nėra, "")
    - "auto_nr": automobilio valstybinis numeris be tarpų, didžiosiomis raidėmis (pvz., ABC123; jei nėra, "")
    - "misinys": asfalto mišinio markė (pvz., AC 16 AS; jei nėra, "")
    - "bruto_t": bruto svoris tonomis (skaičius; jei čekyje kilogramais, padalink iš 1000)
    - "tara_t": taros svoris tonomis (skaičius; jei čekyje kilogramais, padalink iš 1000)
    - "neto_t": neto svoris tonomis (skaičius; jei čekyje kilogramais, padalink iš 1000)
    Jei kurio nors skaičiaus nepavyksta rasti, įrašyk 0.0.
    """
    atsakas = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=[nuotrauka, uzklausa],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.0,
        ),
    )
    rez = json.loads(atsakas.text)
    if isinstance(rez, list) and rez:
        rez = rez[0]
    return rez


# --- Nuotraukų įkėlimas ---
failai = st.file_uploader(
    "Pasirink čekių nuotraukas arba fotografuok telefonu",
    type=["jpg", "jpeg", "png"],
    accept_multiple_files=True,
)

col_btn1, col_btn2 = st.columns([2, 1])
with col_btn1:
    paleisti = st.button("Nuskaityti naujus čekius", type="primary", use_container_width=True)
with col_btn2:
    if st.button("Išvalyti suvestinę", use_container_width=True):
        st.session_state.duomenys = []
        st.session_state.apdoroti_failai = set()
        st.rerun()

if paleisti:
    if not api_key:
        st.error("Trūksta Gemini API rakto. Įvesk jį šoninėje juostoje arba Streamlit Secrets nustatymuose.")
    elif not failai:
        st.warning("Pirmiausia įkelk bent vieną čekio nuotrauką.")
    else:
        nauji_failai = [f for f in failai if f.name not in st.session_state.apdoroti_failai]
        if not nauji_failai:
            st.info("Visi šie failai jau nuskaityti.")
        else:
            progresas = st.progress(0, text="Pradedamas nuskaitymas...")
            for i, failas in enumerate(nauji_fail
