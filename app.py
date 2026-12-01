import io
import json
import time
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

st.title("🛣️ Asfalto važtaraščių suvestinė")
st.caption("Įkelk arba nufotografuok svėrimo čekius – programa juos nuskaitys, patikrins svorius, atpažins rankraštines pastabas ir paruoš Excel suvestinę.")

# --- Šoninė juosta ---
with st.sidebar:
    st.header("Objekto nustatymai")
    objektas = st.text_input("Objekto pavadinimas (Excel failui)", placeholder="Pvz., Vyžuonų g. Utena")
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

    with st.expander("Techniniai nustatymai"):
        modelio_pav = st.text_input("Gemini modelis", value="gemini-3.8-flash").strip()
        if st.button("Patikrinti pasiekiamus modelius", use_container_width=True):
            if not api_key:
                st.error("Nėra API rakto.")
            else:
                try:
                    test_client = genai.Client(
                        api_key=api_key,
                        http_options=types.HttpOptions(timeout=15_000),
                    )
                    modeliai = [
                        m.name.replace("models/", "")
                        for m in test_client.models.list()
                        if "flash" in (m.name or "").lower()
                    ]
                    if modeliai:
                        st.code("\n".join(modeliai))
                    else:
                        st.info("Flash modelių nerasta.")
                except Exception as e:
                    st.error(f"Klaida: {e}")

    st.divider()
    st.markdown("**Projekto komanda:**\n- Artūras Baltuška\n- *(čia vėliau įrašysim kitus narius)*")

# --- Sesijos atmintis ---
if "duomenys" not in st.session_state:
    st.session_state.duomenys = []
if "apdoroti_failai" not in st.session_state:
    st.session_state.apdoroti_failai = set()


def paruosti_nuotrauka(failas) -> bytes:
    failas.seek(0)
    img = Image.open(failas)
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((1600, 1600))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def nuskaityti_ceki(img_bytes: bytes, raktas: str, modelis: str) -> dict:
    client = genai.Client(
        api_key=raktas,
        http_options=types.HttpOptions(timeout=45_000),
    )
    uzklausa = """
    Iš šios lietuviško asfalto svėrimo čekio nuotraukos ištrauk tikslius duomenis.
    Taisyklės:
    - Jei mišinio pavadinimas nukeltas į kitą eilutę (pvz., "50/7" ir kitoje eilutėje "0"), sujunk į vientisą tekstą ("AC 11 AN B 50/70").
    - Jei parašyta "Sverimas 1" ir "Sverimas 2", didesnis svoris yra "bruto_t", mažesnis – "tara_t".
    - Svorius iš kg paversk į tonas (padalink iš 1000).
    - Jei ant čekio yra ranka rašytų pastabų (pvz., apie prastovą), nurašyk jas į "pastabos".

    Grąžink TIK JSON objektą su raktais:
    - "vaztarastis_nr": svėrimo ar važtaraščio numeris (tekstas; jei nėra, "")
    - "data": data iš "Sverimas 2" (tekstas; jei nėra, "")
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

    atsakas = None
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
            break
        except Exception as e:
            paskutine_klaida = e
            klaidos_tekstas = str(e).lower()
            if rezimas != "default" and (
                "thinking" in klaidos_tekstas
                or "invalid_argument" in klaidos_tekstas
                or "extra_forbidden" in klaidos_tekstas
                or "validation" in klaidos_tekstas
            ):
                continue
            raise

    if atsakas is None:
        raise paskutine_klaida

    tekstas = (atsakas.text or "").strip()
    if tekstas.startswith("```"):
        tekstas = tekstas.strip("`")
        if tekstas.startswith("json"):
            tekstas = tekstas[4:].strip()

    rez = json.loads(tekstas)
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
            sekmingi = 0
            bendras_startas = time.time()

            for i, failas in enumerate(nauji_failai):
                progresas.progress(
                    i / len(nauji_failai),
                    text=f"Paruošiama ir skaitoma: {failas.name} ({i + 1}/{len(nauji_failai)})...",
                )
                try:
                    img_bytes = paruosti_nuotrauka(failas)
                    d = nuskaityti_ceki(img_bytes, api_key, modelio_pav)

                    bruto = round(float(d.get("bruto_t") or 0.0), 3)
                    tara = round(float(d.get("tara_t") or 0.0), 3)
                    neto = round(float(d.get("neto_t") or 0.0), 3)
                    nr = str(d.get("vaztarastis_nr") or "").strip()
                    data = str(d.get("data") or "").strip()
                    laikas = str(d.get("laikas") or "").strip()
                    auto = str(d.get("auto_nr") or "").strip().upper()
                    vezejas = str(d.get("vezejas") or "").strip()
                    vieta = str(d.get("iskrovimo_vieta") or "").strip()
                    misinys = str(d.get("misinys") or "").strip()
                    pastabos = str(d.get("pastabos") or "").strip()

                    ispejimai = []
                    if bruto > 0 and tara > 0 and abs((bruto - tara) - neto) > 0.05:
                        ispejimai.append("Nesutampa Bruto-Tara")
                    if neto <= 0 or neto > 40:
                        ispejimai.append("Įtartinas Neto")

                    dublikatas = any(
                        (nr and e["Svėrimo Nr."] == nr)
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
                        "Svėrimo Nr.": nr,
                        "Data": data,
                        "Laikas": laikas,
                        "Auto Nr.": auto,
                        "Vežėjas": vezejas,
                        "Objektas": vieta,
                        "Mišinys": misinys,
                        "Tara (t)": tara,
                        "Bruto (t)": bruto,
                        "Neto (t)": neto,
                        "Prastova / Pastabos": pastabos,
                        "Patikra": ", ".join(ispejimai) if ispejimai else "OK",
                    })
                    st.session_state.apdoroti_failai.add(failas.name)
                    sekmingi += 1
                except Exception as klaida:
                    st.error(f"Nepavyko nuskaityti failo {failas.name}: {klaida}")

                progresas.progress((i + 1) / len(nauji_failai))

            progresas.empty()
            trukme = round(time.time() - bendras_startas, 1)
            if sekmingi > 0:
                st.success(f"Sėkmingai nuskaityta čekių: {sekmingi} iš {len(nauji_failai)} (per {trukme} s)")

# --- Suvestinė, redaguojama lentelė ir Excel ---
if st.session_state.duomenys:
    df = pd.DataFrame(st.session_state.duomenys)

    st.subheader("Dienos suvestinė (duomenis lentelėje gali koreguoti tiesiogiai)")
    redaguota_df = st.data_editor(
        df,
        num_rows="dynamic",
        use_container_width=True,
    )

    neto_serija = pd.to_numeric(redaguota_df["Neto (t)"], errors="coerce").fillna(0)
    viso_neto = float(neto_serija.sum())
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
        temp_df = redaguota_df.copy()
        temp_df["Neto (t)"] = neto_serija
        pagal_misini = (
            temp_df.groupby("Mišinys", dropna=False)["Neto (t)"]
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
