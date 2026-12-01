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
        <p>Automatizuotas svėrimo čekių nuskaitymas, svorių
