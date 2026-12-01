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
                rgba(0, 0,
