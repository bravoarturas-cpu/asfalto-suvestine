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

    /* Viršutinė antraštė: nufrezuota kelio danga su išfrezuotos duobės kontūru ir geltona kelio juosta */
    .asphalt-banner {
        position: relative;
        overflow: hidden;
        background-color: #181C22;
        background-image:
            /* Frezos būgno dantų rėžiai */
            repeating-linear-gradient(
                -8deg,
                rgba(255, 255, 255, 0.035) 0px,
                rgba(255, 255, 255, 0.035) 1.5px,
                rgba(0, 0, 0, 0.35) 1.5px,
                rgba(0, 0, 0, 0.35) 6px
            ),
            /* Smulkus mineralinės skaldos grūdėtumas */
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

    /* Stilizuota išfrezuota duobė antraštės dešinėje */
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

    /* Kelio ženklinimo punktyrinis skirtukas */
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
            <!-- Išorinis frezos išėmos kontūras -->
            <path d="M45,25 Q95,8 155,18 T242,48 Q252,95 215,128 T110,142 Q42,130 28,85 T45,25 Z"
                  fill="#262B34" stroke="#475569" stroke-width="2" stroke-dasharray="6,4"/>
            <!-- Giliau išfrezuotos duobės sluoksnis -->
            <path d="M72,42 Q115,28 162,38 T215,65 Q218,98 185,115 T112,120 Q68,108 62,78 T72,42 Z"
                  fill="#12151A" stroke="#334155" stroke-width="1.5"/>
            <!-- Duobės dugno skaldos taškeliai -->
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
    img.thumbnail((1800, 1800))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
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
                .agg(Reisų_skaičius="count", Viso_tonų="sum")
                .reset_index()
            )
            pagal_misini.to_excel(writer, index=False, sheet_name="Pagal_misini")

        if "Auto Nr." in eksporto_df.columns:
            grup_stulpeliai = ["Auto Nr."] + (["Vežėjas"] if "Vežėjas" in eksporto_df.columns else [])
            pagal_auto = (
                eksporto_df.groupby(grup_stulpeliai, dropna=False)["Neto (t)"]
                .agg(Reisų_skaičius="count", Viso_tonų="sum")
                .reset_index()
                .sort_values(by="Viso_tonų", ascending=False)
            )
            pagal_auto.to_excel(writer, index=False, sheet_name="Pagal_transporta")

        for lapo_pav in writer.sheets:
            ws = writer.sheets[lapo_pav]
            for col in ws.columns:
                max_ilgis = max(len(str(cell.value or "")) for cell in col)
                ws.column_dimensions[col[0].column_letter].width = min(max_ilgis + 4, 42)

    return buferis.getvalue()


# --- Pagrindiniai skirtukai ---
tab1, tab2, tab3 = st.tabs([
    "📋 Čekių nuskaitymas ir suvestinė",
    "📊 Grafikai ir logistikos analizė",
    "🎓 Apie projektą (Pristatymui)",
])

with tab1:
    failai = st.file_uploader(
        "Pasirink čekių nuotraukas iš galerijos arba kompiuterio",
        type=["jpg", "jpeg", "png"],
        accept_multiple_files=True,
    )

    naudoti_kamera = st.toggle("📷 Fotografuoti čekį tiesiogiai įrenginio kamera")
    kameros_nuotrauka = None
    if naudoti_kamera:
        kameros_nuotrauka = st.camera_input("Nufotografuok svėrimo čekį")

    visi_ikelti = list(failai) if failai else []
    if kameros_nuotrauka is not None:
        visi_ikelti.append(kameros_nuotrauka)

    if visi_ikelti:
        with st.expander(f"🖼️ Peržiūrėti įkeltas nuotraukas ({len(visi_ikelti)} vnt.)"):
            stulpeliai = st.columns(min(len(visi_ikelti), 4))
            for idx, f in enumerate(visi_ikelti):
                f.seek(0)
                stulpeliai[idx % 4].image(f, caption=f.name, use_container_width=True)

    c1, c2, c3 = st.columns([2, 1.2, 1])
    with c1:
        paleisti = st.button("🚀 Nuskaityti naujus čekius", type="primary", use_container_width=True)
    with c2:
        if st.button("🧪 Demo pavyzdžiai", use_container_width=True, help="Užkrauna 3 pavyzdinius čekius demonstracijai"):
            ikelti_demo_duomenis()
            st.rerun()
    with c3:
        if st.button("🗑️ Išvalyti", use_container_width=True):
            st.session_state.duomenys = []
            st.session_state.apdoroti_failai = set()
            st.rerun()

    if paleisti:
        if not api_key:
            st.error("Trūksta Gemini API rakto. Įvesk jį šoninėje juostoje arba Streamlit Secrets nustatymuose.")
        elif not visi_ikelti:
            st.warning("Pirmiausia įkelk bent vieną čekio nuotrauką arba paspausk „Demo pavyzdžiai“.")
        else:
            nauji_failai = [f for f in visi_ikelti if f.name not in st.session_state.apdoroti_failai]
            if not nauji_failai:
                st.info("Visi šie failai jau nuskaityti.")
            else:
                progresas = st.progress(0, text="Pradedamas nuskaitymas...")
                sekmingi = 0
                bendras_startas = time.time()

                for i, failas in enumerate(nauji_failai):
                    progresas.progress(
                        i / len(nauji_failai),
                        text=f"Skaitomas čekis: {failas.name} ({i + 1}/{len(nauji_failai)})...",
                    )
                    try:
                        img_bytes = paruosti_nuotrauka(failas)
                        d = nuskaityti_ceki(img_bytes, api_key, modelio_pav)

                        bruto = round(float(d.get("bruto_t") or 0.0), 3)
                        tara = round(float(d.get("tara_t") or 0.0), 3)
                        neto = round(float(d.get("neto_t") or 0.0), 3)
                        nr = str(d.get("vaztarastis_nr") or "").strip()
                        data = normalizuoti_data(str(d.get("data") or ""))
                        laikas = str(d.get("laikas") or "").strip()
                        auto = str(d.get("auto_nr") or "").strip().upper()
                        vezejas = str(d.get("vezejas") or "").strip()
                        vieta = str(d.get("iskrovimo_vieta") or "").strip()
                        misinys = str(d.get("misinys") or "").strip()
                        pastabos = str(d.get("pastabos") or "").strip()

                        ispejimai = []
                        if bruto > 0 and tara > 0 and abs((bruto - tara) - neto) > 0.05:
                            ispejimai.append(f"⚠️ Nesutampa ({bruto:.2f}-{tara:.2f}={bruto - tara:.2f})")
                        if neto <= 0 or neto > 45:
                            ispejimai.append("⚠️ Įtartinas Neto")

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
                            ispejimai.append("🔁 Galimas dublikatas")
                        if pastabos:
                            ispejimai.append("📝 Yra pastabų")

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
                            "Patikra": ", ".join(ispejimai) if ispejimai else "✅ OK",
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

    st.markdown('<hr class="road-divider">', unsafe_allow_html=True)

    # --- Suvestinės lentelė ir rodikliai ---
    if st.session_state.duomenys:
        df = pd.DataFrame(st.session_state.duomenys)

        st.subheader("Dienos suvestinė (duomenis lentelėje gali koreguoti tiesiogiai)")
        redaguota_df = st.data_editor(
            df,
            num_rows="dynamic",
            use_container_width=True,
            column_config={
                "Tara (t)": st.column_config.NumberColumn(format="%.2f t"),
                "Bruto (t)": st.column_config.NumberColumn(format="%.2f t"),
                "Neto (t)": st.column_config.NumberColumn(format="%.2f t"),
                "Prastova / Pastabos": st.column_config.TextColumn(width="large"),
            },
        )

        neto_serija = pd.to_numeric(redaguota_df["Neto (t)"], errors="coerce").fillna(0)
        viso_neto = float(neto_serija.sum())
        reisu_sk = len(redaguota_df)
        vidutinis = viso_neto / reisu_sk if reisu_sk > 0 else 0.0
        prastovu_sk = int(redaguota_df["Prastova / Pastabos"].astype(str).str.strip().ne("").sum())

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Viso atvežta (Neto)", f"{viso_neto:.2f} t")
        m2.metric("Reisų skaičius", f"{reisu_sk} vnt.")
        m3.metric("Vidutinis krovinys", f"{vidutinis:.2f} t")
        if dienos_planas > 0:
            likutis = dienos_planas - viso_neto
            m4.metric("Likutis iki plano", f"{likutis:.2f} t")
            procentai = min(max(viso_neto / dienos_planas, 0.0), 1.0)
            st.progress(procentai, text=f"Dienos plano vykdymas: {viso_neto:.2f} t iš {dienos_planas:.2f} t ({procentai * 100:.1f} %)")
        else:
            m4.metric("Fiksuota prastovų / pastabų", f"{prastovu_sk} vnt.")

        if "Mišinys" in redaguota_df.columns and redaguota_df["Mišinys"].astype(str).str.strip().any():
            st.subheader("Suvestinė pagal asfalto mišinio markę")
            temp_df = redaguota_df.copy()
            temp_df["Neto (t)"] = neto_serija
            pagal_misini = (
                temp_df.groupby("Mišinys", dropna=False)["Neto (t)"]
                .agg(Reisai="count", Viso_tonų="sum")
                .reset_index()
            )
            st.dataframe(
                pagal_misini,
                use_container_width=True,
                hide_index=True,
                column_config={"Viso_tonų": st.column_config.NumberColumn(format="%.2f t")},
            )

        excel_baitai = sugeneruoti_excel(redaguota_df, neto_serija)
        failo_pav = f"asfalto_suvestine_{objektas.replace(' ', '_')}.xlsx" if objektas else "asfalto_suvestine.xlsx"

        st.download_button(
            label="📥 Atsisiųsti pilną Excel ataskaitą (3 lapai, .xlsx)",
            data=excel_baitai,
            file_name=failo_pav,
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
    else:
        st.info("Įkelk čekių nuotraukas viršuje arba paspausk **🧪 Demo pavyzdžiai**, kad pamatytum suvestinę ir grafikus.")

with tab2:
    if not st.session_state.duomenys:
        st.info("Pirmajame skirtuke nuskaityk čekius arba įkelk **Demo pavyzdžius**, kad pasirodytų grafikai.")
    else:
        graf_df = pd.DataFrame(st.session_state.duomenys)
        graf_df["Neto (t)"] = pd.to_numeric(graf_df["Neto (t)"], errors="coerce").fillna(0)
        graf_df = graf_df.sort_values(by=["Data", "Laikas"]).reset_index(drop=True)
        graf_df["Kaupiamasis_t"] = graf_df["Neto (t)"].cumsum()
        graf_df["Reisas_etikete"] = graf_df["Laikas"].replace("", "Be laiko") + " (" + graf_df["Auto Nr."] + ")"

        g1, g2 = st.columns(2)

        with g1:
            st.subheader("⏱️ Tiekimo ritmas pagal laiką")
            st.caption("Rodo kiekvieno reiso svorį (stulpeliai) ir bendrą augantį kiekį (linija).")
            bar = (
                alt.Chart(graf_df)
                .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, color="#334155", opacity=0.9)
                .encode(
                    x=alt.X("Reisas_etikete:N", title="Reisas (Laikas ir Auto Nr.)", sort=None),
                    y=alt.Y("Neto (t):Q", title="Reiso krovinys (t)"),
                    tooltip=["Svėrimo Nr.", "Data", "Laikas", "Auto Nr.", "Neto (t)", "Prastova / Pastabos"],
                )
            )
            line = (
                alt.Chart(graf_df)
                .mark_line(color="#D97706", strokeWidth=3, point=True)
                .encode(
                    x=alt.X("Reisas_etikete:N", sort=None),
                    y=alt.Y("Kaupiamasis_t:Q", title="Kaupiamasis kiekis (t)"),
                    tooltip=["Laikas", "Kaupiamasis_t"],
                )
            )
            st.altair_chart((bar + line).resolve_scale(y="independent").properties(height=340), use_container_width=True)

        with g2:
            st.subheader("🚛 Kiekiai pagal transportą")
            st.caption("Kiek tonų asfalto atvežė kiekvienas savivartis.")
            auto_suvestine = (
                graf_df.groupby("Auto Nr.", as_index=False)
                .agg(Viso_t=("Neto (t)", "sum"), Reisai=("Neto (t)", "count"))
                .sort_values("Viso_t", ascending=False)
            )
            auto_chart = (
                alt.Chart(auto_suvestine)
                .mark_bar(cornerRadiusTopRight=5, cornerRadiusBottomRight=5, color="#D97706")
                .encode(
                    x=alt.X("Viso_t:Q", title="Atvežta viso (t)"),
                    y=alt.Y("Auto Nr.:N", title="Automobilis", sort="-x"),
                    tooltip=["Auto Nr.", "Reisai", "Viso_t"],
                )
                .properties(height=340)
            )
            st.altair_chart(auto_chart, use_container_width=True)

        st.markdown('<hr class="road-divider">', unsafe_allow_html=True)
        st.subheader("📐 Teorinio paklojimo ploto skaičiuoklė")
        s1, s2, s3 = st.columns(3)
        with s1:
            storis_cm = st.number_input("Projektinis sluoksnio storis (cm)", min_value=1.0, max_value=30.0, value=4.0, step=0.5)
        with s2:
            tankis = st.number_input("Sutankinto asfalto tankis (t/m³)", min_value=2.0, max_value=2.7, value=2.40, step=0.02)
        with s3:
            bendras_svoris = float(graf_df["Neto (t)"].sum())
            plotas_m2 = (bendras_svoris / tankis) / (storis_cm / 100.0) if (tankis > 0 and storis_cm > 0) else 0.0
            st.metric("Orientacinis padengiamas plotas", f"{plotas_m2:,.0f} m²".replace(",", " "))

with tab3:
    st.subheader("Projekto techninė architektūra ir sprendimai")
    st.markdown(
        """
        ### 1. Sprendžiama problema kelių tiesybos objekte
        Asfalto klojimo metu darbų vadovas per pamainą gauna dešimtis popierinių svėrimo čekių iš skirtingų bazės svarstyklių ir vežėjų.
        Rankinis duomenų suvedimas užima daug laiko, padidina klaidų riziką ir apsunkina operatyvų dienos kiekio bei prastovų sekimą.

        ### 2. Kaip veikia sistema
        1. **Duomenų surinkimas:** Nuotraukos įkeliamos arba nufotografuojamos tiesiai telefonu objekte (`Streamlit` sąsaja).
        2. **Vaizdo optimizavimas:** `Pillow` biblioteka ištiesina nuotraukos orientaciją (EXIF) ir sumažina raišką iki optimalios greitam perdavimui.
        3. **Dirbtinio intelekto atpažinimas:** Multimodalinis `Gemini Flash` modelis ištraukia struktūrizuotus JSON duomenis, sujungia į kitas eilutes nukeltus mišinių pavadinimus ir perskaito **rankraštines prastovų pastabas**.
        4. **Automatinė kontrolė:** Sistema tikrina svorių balansą ($Bruto - Tara = Neto$) ir įspėja apie galimus čekio dublikatus.
        5. **Analitika ir eksportas:** Duomenys atvaizduojami grafikuose ir eksportuojami į kelių lapų `.xlsx` ataskaitą apskaitai.
        """
    )

# --- FAILO PABAIGA ---
