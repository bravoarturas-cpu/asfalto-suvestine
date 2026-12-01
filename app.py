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
        api_key = st.text_input(
            "Gemini API raktas",
            type="password",
            help="Įvesk raktą arba išsaugok jį Streamlit Secrets nustatymuose.",
        )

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
            for i, failas in enumerate(nauji_failai):
                progresas.progress(
                    (i + 1) / len(nauji_failai),
                    text=f"Skaitomas čekis: {failas.name} ({i + 1}/{len(nauji_failai)})",
                )
                try:
                    img = Image.open(failas).convert("RGB")
                    d = nuskaityti_ceki(img, api_key)

                    bruto = round(float(d.get("bruto_t") or 0.0), 3)
                    tara = round(float(d.get("tara_t") or 0.0), 3)
                    neto = round(float(d.get("neto_t") or 0.0), 3)
                    nr = str(d.get("vaztarastis_nr") or "").strip()
                    data = str(d.get("data") or "").strip()
                    laikas = str(d.get("laikas") or "").strip()
                    auto = str(d.get("auto_nr") or "").strip().upper()
                    misinys = str(d.get("misinys") or "").strip()

                    ispejimai = []
                    if bruto > 0 and tara > 0 and abs((bruto - tara) - neto) > 0.05:
                        ispejimai.append("Nesutampa Bruto-Tara")
                    if neto <= 0 or neto > 40:
                        ispejimai.append("Įtartinas Neto")

                    dublikatas = any(
                        (nr and e["Važtaraštis"] == nr)
                        or (
                            data
                            and laikas
                            and auto
                            and e["Data"] == data
                            and e["Laikas"] == laikas
                            and e["Auto Nr."] == auto
                        )
                        for e in st.session_state.duomenys
                    )
                    if dublikatas:
                        ispejimai.append("Galimas dublikatas")

                    st.session_state.duomenys.append({
                        "Failas": failas.name,
                        "Data": data,
                        "Laikas": laikas,
                        "Važtaraštis": nr,
                        "Auto Nr.": auto,
                        "Mišinys": misinys,
                        "Bruto (t)": bruto,
                        "Tara (t)": tara,
                        "Neto (t)": neto,
                        "Patikra": ", ".join(ispejimai) if ispejimai else "OK",
                    })
                    st.session_state.apdoroti_failai.add(failas.name)
                except Exception as klaida:
                    st.error(f"Nepavyko nuskaityti failo {failas.name}: {klaida}")
            progresas.empty()
            st.success("Nuskaitymas baigtas!")

# --- Suvestinė, redaguojama lentelė ir Excel ---
if st.session_state.duomenys:
    df = pd.DataFrame(st.session_state.duomenys)

    st.subheader("Dienos suvestinė (duomenis lentelėje gali koreguoti tiesiogiai)")
    redaguota_df = st.data_editor(
        df,
        num_rows="dynamic",
        use_container_width=True,
    )

    viso_neto = float(pd.to_numeric(redaguota_df["Neto (t)"], errors="coerce").fillna(0).sum())
    reisu_sk = len(redaguota_df)
    vidutinis = viso_neto / reisu_sk if reisu_sk > 0 else 0.0

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Viso atvežta (Neto)", f"{viso_neto:.2f} t")
    m2.metric("Reisų skaičius", f"{reisu_sk}")
    m3.metric("Vidutinis krovinys", f"{vidutinis:.2f} t")
    if dienos_planas > 0:
        likutis = dienos_planas - viso_neto
        m4.metric("Likutis iki plano", f"{likutis:.2f} t")
    else:
        m4.metric("Dienos planas", "Neįvestas")

    if "Mišinys" in redaguota_df.columns and redaguota_df["Mišinys"].astype(str).str.strip().any():
        st.subheader("Kiekiai pagal asfalto mišinį")
        pagal_misini = (
            redaguota_df.groupby("Mišinys", dropna=False)["Neto (t)"]
            .agg(Reisai="count", Viso_t="sum")
            .reset_index()
        )
        st.dataframe(pagal_misini, use_container_width=True, hide_index=True)

    buferis = io.BytesIO()
    with pd.ExcelWriter(buferis, engine="openpyxl") as writer:
        redaguota_df.to_excel(writer, index=False, sheet_name="Vaztarasciai")
    failo_pav = f"asfalto_suvestine_{objektas.replace(' ', '_')}.xlsx" if objektas else "asfalto_suvestine.xlsx"

    st.download_button(
        label="📥 Atsisiųsti Excel suvestinę (.xlsx)",
        data=buferis.getvalue(),
        file_name=failo_pav,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
    )
