import streamlit as st
import pandas as pd
import numpy as np
import time
from datetime import datetime, timezone, timedelta
try:
    from zoneinfo import ZoneInfo
    CA_TZ = ZoneInfo("America/Los_Angeles")
except Exception:
    CA_TZ = timezone(timedelta(hours=-8))


def now_ca_str():
    return datetime.now(CA_TZ).strftime("%H:%M:%S")


import importlib
import json
import plotly.graph_objects as go
import streamlit.components.v1 as components
import gex_engine

# Forzar recarga en caliente de gex_engine para que Streamlit Cloud detecte funciones nuevas sin reiniciar contenedor
importlib.reload(gex_engine)

get_live_spot_price = gex_engine.get_live_spot_price
get_options_expirations = gex_engine.get_options_expirations
fetch_and_calculate_all = gex_engine.fetch_and_calculate_all
calculate_levels = gex_engine.calculate_levels
fetch_live_flow = getattr(
    gex_engine,
    "fetch_live_flow",
    lambda ticker, api_key: {"summary": {}, "gex": {}, "levels": {}, "strikes_df": pd.DataFrame(), "error": "Actualiza gex_engine.py en GitHub"},
)


def _fallback_tactical_metrics(df_gex, df_raw, spot, live_flow=None):
    return {
        "net_vex": float(df_gex["net_vex"].sum()) if "net_vex" in df_gex.columns else 0.0,
        "net_chex": float(df_gex["net_chex"].sum()) if "net_chex" in df_gex.columns else 0.0,
        "atm_iv": 0.35,
        "em_1d": spot * 0.35 * (1.0 / 252.0) ** 0.5,
        "em_1d_pct": 0.35 * ((1.0 / 252.0) ** 0.5) * 100.0,
        "em_low_1d": spot * (1.0 - 0.35 * (1.0 / 252.0) ** 0.5),
        "em_high_1d": spot * (1.0 + 0.35 * (1.0 / 252.0) ** 0.5),
        "em_exp": spot * 0.35 * (7.0 / 365.0) ** 0.5,
        "em_exp_pct": 0.35 * ((7.0 / 365.0) ** 0.5) * 100.0,
        "min_dte": 7,
        "pin_strike": spot,
        "pin_score": 50.0,
        "pin_label": "MEDIO",
        "call_wall": float(df_gex.loc[df_gex["call_gex"].idxmax()]["strike"]) if ("call_gex" in df_gex.columns and not df_gex.empty) else spot,
        "put_wall": float(df_gex.loc[df_gex["put_gex"].idxmin()]["strike"]) if ("put_gex" in df_gex.columns and not df_gex.empty) else spot,
        "pin_df": pd.DataFrame(),
        "radar_df": pd.DataFrame(),
        "total_call_prem_vol": 0.0,
        "total_put_prem_vol": 0.0,
    }


calculate_tactical_metrics = getattr(gex_engine, "calculate_tactical_metrics", _fallback_tactical_metrics)
get_hv_and_gap_context = getattr(
    gex_engine,
    "get_hv_and_gap_context",
    lambda ticker: {"hv_20d": 0.0, "prev_close": 0.0, "today_open": 0.0},
)
get_macro_climate = getattr(
    gex_engine,
    "get_macro_climate",
    lambda api_key: {"vix": 0.0, "vix_chg": 0.0, "vvix": 0.0, "vvix_chg": 0.0, "move": 0.0, "move_chg": 0.0, "indices_gex": {}},
)
fetch_discord_whales = getattr(
    gex_engine,
    "fetch_discord_whales",
    lambda bot_token, channel_ids, days=1, limit=None: {"golden": [], "sweeps": [], "dark_pool": [], "errors": {}, "days": days},
)

# Funciones con caché para optimizar consultas de la API (60s para datos en vivo)
@st.cache_data(ttl=60)
def cached_discord_whales(bot_token, golden_id, sweeps_id, darkpool_id, days=1):
    try:
        return fetch_discord_whales(
            bot_token,
            {"golden": golden_id, "sweeps": sweeps_id, "dark_pool": darkpool_id},
            days=days,
        )
    except TypeError:
        return fetch_discord_whales(
            bot_token,
            {"golden": golden_id, "sweeps": sweeps_id, "dark_pool": darkpool_id},
            limit=100,
        )

@st.cache_data(ttl=300)
def cached_macro_climate(api_key):
    return get_macro_climate(api_key)

@st.cache_data(ttl=1800)
def cached_hv_and_gap_context(ticker):
    return get_hv_and_gap_context(ticker)

@st.cache_data(ttl=300)
def cached_options_expirations(ticker, api_key):
    return get_options_expirations(ticker, api_key)

@st.cache_data(ttl=60)
def cached_fetch_and_calculate_all(ticker, selected_expirations, spot_manual, api_key, mode):
    return fetch_and_calculate_all(ticker, selected_expirations, spot_manual, api_key, mode=mode)

@st.cache_data(ttl=60)
def cached_fetch_live_flow(ticker, api_key):
    return fetch_live_flow(ticker, api_key)


# Configuración de página
st.set_page_config(page_title="Gamma Scanner Options", page_icon="📊", layout="wide")

# Cargar API key de forma segura sin romper la ejecución local
try:
    default_api_key = st.secrets.get("FLASHALPHA_API_KEY", "teN86PS3lu9n97uDhy2ndASCBWuCjZiByr0j8YEw")
except Exception:
    default_api_key = "teN86PS3lu9n97uDhy2ndASCBWuCjZiByr0j8YEw"

# CSS para igualar los estilos premium oscuros y fuentes
st.markdown("""
<style>
    /* Estilos generales oscuros */
    .reportview-container {
        background-color: #0d0e15;
    }
    /* Estilos para el sidebar */
    section[data-testid="stSidebar"] {
        background-color: #161b22;
        border-right: 1px solid #30363d;
    }
    /* Estilos de las cajas métricas */
    .metric-box {
        margin-bottom: 25px;
    }
    .metric-label {
        color: #8b949e !important;
        font-size: 14px !important;
        margin-bottom: 2px !important;
    }
    .metric-value {
        color: #ffffff !important;
        font-size: 38px !important;
        font-weight: 700 !important;
        margin-bottom: 0px !important;
        font-family: 'Outfit', 'Inter', sans-serif;
    }
    /* Cabeceras */
    .custom-header {
        color: #ffffff;
        font-weight: 700;
        margin-top: 25px;
        margin-bottom: 15px;
    }
    
    /* Hack de inputs de Streamlit */
    div[data-baseweb="input"] {
        background-color: #161b22 !important;
        border: 1px solid #30363d !important;
        color: white !important;
    }
    div[data-baseweb="select"] {
        background-color: #161b22 !important;
        border: 1px solid #30363d !important;
    }
    button[kind="secondary"] {
        background-color: #161b22 !important;
        border: 1px solid #30363d !important;
        color: white !important;
    }
    button[kind="primary"] {
        background-color: #ff4b4b !important;
        border: none !important;
        color: white !important;
    }
</style>
""", unsafe_allow_html=True)

# Sidebar - Configuración y Personalización
st.sidebar.title("Configuración")
api_key = st.sidebar.text_input("FlashAlpha API Key", value=default_api_key, type="password")

# Selector de modo de cálculo
calc_mode = st.sidebar.selectbox(
    "Modo de Exposición", 
    ["USD (Dinero Real)", "Acciones (Fórmula del otro Bot)"]
)
engine_mode = "USD" if calc_mode == "USD (Dinero Real)" else "Acciones"

# Deslizador de rango de visualización
rango_pct = st.sidebar.slider(
    "Rango de Strikes (±%)",
    min_value=5,
    max_value=150,
    value=15,
    step=5
)

# Botón para forzar actualización (limpia la caché y fuerza recálculo en sesión)
if st.sidebar.button("🔄 Forzar Actualización", use_container_width=True):
    st.cache_data.clear()
    st.session_state.force_refresh = True
    st.sidebar.success("Caché limpiada. Actualizando datos en vivo...")
    st.rerun()


# Helper para formatear millones
def format_millions(val, mode="USD"):
    if val is None or pd.isna(val) or val == 0:
        return "$0" if mode == "USD" else "0$"
    is_neg = val < 0
    abs_val = abs(val)
    
    if abs_val >= 1e9:
        s = f"{abs_val/1e9:.2f}B"
    elif abs_val >= 1e6:
        s = f"{abs_val/1e6:.1f}M"
    elif abs_val >= 1e3:
        s = f"{abs_val/1e3:.0f}K"
    else:
        s = f"{abs_val:.2f}" if mode == "USD" else f"{abs_val:.0f}"
        
    if mode == "USD":
        prefix = "-$" if is_neg else "$"
        return f"{prefix}{s}"
    else:
        prefix = "-" if is_neg else ""
        return f"{prefix}{s}$"


def _help_folder_html(simple_html, long_html, short_html, mistake_html, label="📂 Explicación clara y cómo operarlo ▾"):
    return (
        '<details style="margin-top:7px;">'
        f'<summary style="display:inline-flex;align-items:center;gap:5px;cursor:pointer;user-select:none;font-size:11.5px;font-weight:700;'
        f'color:#93c5fd;background:rgba(56,189,248,0.10);border:1px solid rgba(56,189,248,0.30);border-radius:5px;padding:2px 9px;">{label}</summary>'
        '<div style="margin-top:8px;padding-top:8px;border-top:1px dashed #30363d;display:flex;flex-direction:column;gap:6px;font-size:12px;line-height:1.52;">'
        '<div style="background:#0d1117;border:1px solid #262c36;border-radius:6px;padding:7px 10px;color:#c9d1d9;">'
        '<div style="color:#ffffff;font-weight:800;margin-bottom:2px;">🗣️ En palabras simples (sin tecnicismos)</div>'
        f'{simple_html}</div>'
        '<div style="background:#0d1117;border:1px solid #262c36;border-radius:6px;padding:7px 10px;color:#c9d1d9;">'
        '<div style="color:#ffffff;font-weight:800;margin-bottom:3px;">🧭 Cómo se opera esto paso a paso</div>'
        f'<div style="margin-bottom:3px;"><b style="color:#2ecc71;">• Si buscas subir (Long):</b> {long_html}</div>'
        f'<div><b style="color:#ff4d4d;">• Si buscas bajar o protegerte (Short):</b> {short_html}</div>'
        '</div>'
        '<div style="background:#0d1117;border:1px solid #262c36;border-left:3px solid #f0b90b;border-radius:6px;padding:6px 10px;color:#fbbf24;font-size:11.8px;">'
        f'<b>⚠️ Error #1 de principiante que debes evitar:</b> {mistake_html}</div>'
        '</div></details>'
    )


def _reading_bar(badge, body_html, accent="#58a6ff", guide_html=""):
    return (
        f'<div style="background:#161b22;border:1px solid #30363d;border-left:4px solid {accent};'
        f'border-radius:8px;padding:8px 12px;margin:4px 0 12px 0;font-size:12.5px;line-height:1.5;color:#c9d1d9;">'
        f'<div><span style="color:#ffffff;font-weight:800;">{badge}:</span> {body_html}</div>'
        f'{guide_html}'
        f'</div>'
    )

# Helper para mapear ticker a TradingView (con detección automática de exchange para stocks y ETFs)
@st.cache_data(ttl=86400)
def get_tv_symbol(ticker):
    ticker = ticker.upper().strip()
    if not ticker:
        return "AMEX:SPY"
    if ":" in ticker:
        return ticker
    if ticker in {"BTC", "ETH", "SOL", "ADA", "XRP", "DOGE"}:
        return f"COINBASE:{ticker}USD"
    if ticker in {
        "SPY", "IWM", "DIA", "GLD", "SLV", "UNG", "USO", "IYW", "EWT", "EEM", "EFA", "EWZ",
        "FXI", "KWEB", "XLF", "XLE", "XLK", "XLV", "XLI", "XLY", "XLP", "XLU", "XLB", "XLRE",
        "XLC", "XBI", "XOP", "KRE", "ARKK", "SOXL", "SOXS", "UVXY", "VXX", "HYG", "LQD",
        "BITO", "GDX", "GDXJ", "VTI", "VOO", "SCHD", "RSP",
    }:
        return f"AMEX:{ticker}"
    if ticker in {
        "QQQ", "TQQQ", "SQQQ", "SMH", "SOXX", "TLT", "IEF", "SHY", "IBIT", "ETHA",
        "TSLA", "AAPL", "MSFT", "NVDA", "AMD", "META", "AMZN", "NFLX", "GOOG", "GOOGL",
        "MU", "AVGO", "MRVL", "MRNA", "WDAY", "CRWV", "PLTR", "COIN", "MSTR", "INTC",
        "QCOM", "ARM", "COST", "PYPL", "PANW", "CRWD", "HOOD", "SOFI", "APP", "SMCI",
        "ASML", "LRCX", "KLAC", "AMAT", "ADBE", "SHOP", "MARA", "RIOT", "CLSK", "IREN",
        "CAR", "EOLS", "PEP", "SBUX", "CSCO", "TXN", "ISRG", "BKNG", "MELI", "PDD", "JD",
        "RIVN", "DKNG", "AFRM", "DDOG", "ZS", "MDB", "FTNT", "ENPH", "FSLR", "TTD",
    }:
        return f"NASDAQ:{ticker}"

    # Detección automática del exchange real vía yfinance para cualquier otro stock o ETF
    try:
        import yfinance as yf
        t_yf = yf.Ticker(ticker)
        exch = ""
        try:
            fi = t_yf.fast_info
            exch = str(fi.get("exchange", "") or "").upper()
        except Exception:
            pass
        if not exch:
            try:
                exch = str((t_yf.info or {}).get("exchange", "") or "").upper()
            except Exception:
                pass

        if exch in {"NMS", "NGM", "NCM", "NAS", "NASDAQ"}:
            return f"NASDAQ:{ticker}"
        if exch in {"NYQ", "NYS", "NYSE"}:
            return f"NYSE:{ticker}"
        if exch in {"PCX", "ASE", "ARC", "AMEX", "ARCA"}:
            return f"AMEX:{ticker}"
    except Exception:
        pass

    # Respaldo seguro: símbolo limpio sin prefijo forzado para que TradingView lo resuelva solo
    return ticker

# --- HELPERS PARA GRÁFICOS PLOTLY DE BARRAS ---
def plot_gex_plotly(df_gex, spot, mode="USD", pct=15):
    df_plot = df_gex.copy()
    if 'gex' in df_plot.columns:
        df_plot = df_plot.rename(columns={'gex': 'net_gex'})
        
    # Filtrar dinámicamente según el porcentaje seleccionado
    df_plot = df_plot[(df_plot['strike'] >= spot * (1 - pct/100.0)) & (df_plot['strike'] <= spot * (1 + pct/100.0))].copy()
    
    fig = go.Figure()
    
    # Barras de Calls (Arriba) - Blancas
    fig.add_trace(go.Bar(
        x=df_plot['strike'], y=df_plot['call_gex'],
        name='GEX Calls (Arriba)',
        marker_color='white',
        opacity=0.85
    ))
    
    # Barras de Puts (Abajo) - Azules
    fig.add_trace(go.Bar(
        x=df_plot['strike'], y=df_plot['put_gex'],
        name='GEX Puts (Abajo)',
        marker_color='#348feb',
        opacity=0.85
    ))
    
    # Línea neta - Roja
    fig.add_trace(go.Scatter(
        x=df_plot['strike'], y=df_plot['net_gex'],
        mode='lines+markers',
        line=dict(color='#ff003c', width=2),
        marker=dict(size=4, color='#ff003c'),
        name='Neto'
    ))
    
    # Línea vertical del Spot
    fig.add_vline(x=spot, line_dash="dash", line_color="#ffcc00", line_width=2,
                  annotation_text=f"Spot: ${spot:.2f}", annotation_position="top right",
                  annotation_font=dict(color="#ffcc00", size=10))
                  
    # Anotaciones de máximos si existen datos en el rango
    if not df_plot.empty:
        max_pos = df_plot.loc[df_plot['call_gex'].idxmax()]
        min_neg = df_plot.loc[df_plot['put_gex'].idxmin()]
        
        fig.add_annotation(
            x=max_pos['strike'], y=max_pos['call_gex'],
            text=f"▲ Strike {max_pos['strike']:.1f} ({format_millions(max_pos['call_gex'], mode)})",
            showarrow=True, arrowhead=1, arrowcolor="white",
            ax=0, ay=-45, bgcolor="black", font=dict(color="white", size=9),
            standoff=8
        )
        
        fig.add_annotation(
            x=min_neg['strike'], y=min_neg['put_gex'],
            text=f"▼ Strike {min_neg['strike']:.1f} ({format_millions(min_neg['put_gex'], mode)})",
            showarrow=True, arrowhead=1, arrowcolor="#348feb",
            ax=0, ay=45, bgcolor="black", font=dict(color="#348feb", size=9),
            standoff=8
        )
    
    y_label = "Exposición (USD)" if mode == "USD" else "Exposición (Acciones)"
    fig.update_layout(
        title=f"Gamma Exposure (GEX) por Strike ({'USD' if mode=='USD' else 'Acciones'})",
        xaxis_title="Precio Strike",
        yaxis_title=y_label,
        template="plotly_dark",
        plot_bgcolor="#0d0e15",
        paper_bgcolor="#0d0e15",
        margin=dict(l=30, r=30, t=50, b=30),
        barmode='relative',
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
    )
    
    return fig

def plot_dex_plotly(df_dex, spot, mode="USD", pct=15):
    df_plot = df_dex.copy()
    if 'dex' in df_plot.columns:
        df_plot = df_plot.rename(columns={'dex': 'net_dex'})
        
    df_plot = df_plot[(df_plot['strike'] >= spot * (1 - pct/100.0)) & (df_plot['strike'] <= spot * (1 + pct/100.0))].copy()
    
    fig = go.Figure()
    
    # Barras de Calls (Arriba)
    fig.add_trace(go.Bar(
        x=df_plot['strike'], y=df_plot['call_dex'],
        name='DEX Calls (Arriba)',
        marker_color='white',
        opacity=0.85
    ))
    
    # Barras de Puts (Abajo)
    fig.add_trace(go.Bar(
        x=df_plot['strike'], y=-df_plot['put_dex'].abs(),
        name='DEX Puts (Abajo)',
        marker_color='#348feb',
        opacity=0.85
    ))
    
    # Línea neta
    fig.add_trace(go.Scatter(
        x=df_plot['strike'], y=df_plot['net_dex'],
        mode='lines+markers',
        line=dict(color='#ff003c', width=2),
        marker=dict(size=4, color='#ff003c'),
        name='Neto'
    ))
    
    # Línea vertical del Spot
    fig.add_vline(x=spot, line_dash="dash", line_color="#ffcc00", line_width=2,
                  annotation_text=f"Spot: ${spot:.2f}", annotation_position="top right",
                  annotation_font=dict(color="#ffcc00", size=10))
                  
    if not df_plot.empty:
        max_pos = df_plot.loc[df_plot['call_dex'].idxmax()]
        min_neg = df_plot.loc[df_plot['put_dex'].idxmin()]
        
        fig.add_annotation(
            x=max_pos['strike'], y=max_pos['call_dex'],
            text=f"▲ Strike {max_pos['strike']:.1f} ({format_millions(max_pos['call_dex'], mode)})",
            showarrow=True, arrowhead=1, arrowcolor="white",
            ax=0, ay=-45, bgcolor="black", font=dict(color="white", size=9),
            standoff=8
        )
        
        fig.add_annotation(
            x=min_neg['strike'], y=-abs(min_neg['put_dex']),
            text=f"▼ Strike {min_neg['strike']:.1f} ({format_millions(min_neg['put_dex'], mode)})",
            showarrow=True, arrowhead=1, arrowcolor="#348feb",
            ax=0, ay=45, bgcolor="black", font=dict(color="#348feb", size=9),
            standoff=8
        )
    
    y_label = "Exposición (USD)" if mode == "USD" else "Exposición (Acciones)"
    fig.update_layout(
        title=f"Delta Exposure (DEX) por Strike ({'USD' if mode=='USD' else 'Acciones'})",
        xaxis_title="Precio Strike",
        yaxis_title=y_label,
        template="plotly_dark",
        plot_bgcolor="#0d0e15",
        paper_bgcolor="#0d0e15",
        margin=dict(l=30, r=30, t=50, b=30),
        barmode='relative',
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
    )
    
    return fig

def plot_oi_gex_plotly(df_gex, spot, pct=15):
    df_plot = df_gex.copy()
    if 'gex' in df_plot.columns:
        df_plot = df_plot.rename(columns={'gex': 'net_gex'})
        
    df_plot = df_plot[(df_plot['strike'] >= spot * (1 - pct/100.0)) & (df_plot['strike'] <= spot * (1 + pct/100.0))].copy()
    
    fig = go.Figure()
    
    # Barras de Net GEX con color de escala Viridis
    fig.add_trace(go.Bar(
        x=df_plot['strike'], y=df_plot['net_gex'],
        marker=dict(
            color=df_plot['net_gex'].abs(),
            colorscale='Viridis',
            showscale=True,
            colorbar=dict(title="Net GEX")
        ),
        name="Net GEX"
    ))
    
    # Línea vertical del Spot
    fig.add_vline(x=spot, line_dash="dash", line_color="#ffcc00", line_width=2,
                  annotation_text="Spot", annotation_position="top right",
                  annotation_font=dict(color="#ffcc00", size=11))
                  
    # Anotar los 4 strikes con mayor Open Interest
    if not df_plot.empty:
        top_oi = df_plot.nlargest(4, 'open_interest')
        for idx, row in top_oi.iterrows():
            s = row['strike']
            g = row['net_gex']
            oi = int(row['open_interest'])
            
            ay_val = -30 if g >= 0 else 30
            fig.add_annotation(
                x=s, y=g,
                text=f"{s:.0f}<br>OI {oi:,}",
                showarrow=True, arrowhead=1, arrowcolor="gray",
                ax=0, ay=ay_val, bgcolor="black", font=dict(color="white", size=9),
                standoff=8
            )
        
    fig.update_layout(
        title="OI vs Net GEX",
        xaxis_title="Strike",
        yaxis_title="Net GEX",
        template="plotly_dark",
        plot_bgcolor="#0d0e15",
        paper_bgcolor="#0d0e15",
        margin=dict(l=40, r=40, t=50, b=40)
    )
    
    return fig

# Expander de colores como en el original
with st.sidebar.expander("🎨 Personalizar Colores", expanded=False):
    st.color_picker("Color de Calls (Resistencias)", "#ffffff")
    st.color_picker("Color de Puts (Soportes)", "#348feb")
    st.color_picker("Color de Spot", "#ffcc00")

# --- UI PRINCIPAL ---
st.markdown("<h1 style='font-size: 36px; margin-bottom: 12px;'>Gamma Scanner Options</h1>", unsafe_allow_html=True)

# Inicializar estados
if 'expirations' not in st.session_state:
    st.session_state.expirations = []
if 'last_ticker' not in st.session_state:
    st.session_state.last_ticker = ""
if "main_ticker_input" not in st.session_state:
    st.session_state["main_ticker_input"] = "SPY"

# Panel colapsable superior: 🐋 Ballenas Hoy (Tu Discord en Vivo)
try:
    _disc_token = str(st.secrets.get("DISCORD_BOT_TOKEN", "") or "").strip()
    _disc_golden_id = str(st.secrets.get("DISCORD_GOLDEN_CHANNEL_ID", "") or "").strip()
    _disc_sweeps_id = str(st.secrets.get("DISCORD_SWEEPS_CHANNEL_ID", "") or "").strip()
    _disc_dp_id = str(st.secrets.get("DISCORD_DARKPOOL_CHANNEL_ID", "") or "").strip()
except Exception:
    _disc_token = ""
    _disc_golden_id = ""
    _disc_sweeps_id = ""
    _disc_dp_id = ""

_disc_configured = bool(_disc_token and (_disc_golden_id or _disc_sweeps_id or _disc_dp_id))

if _disc_configured:
    _dw_range_opts = ["Hoy", "3 días", "1 semana", "2 semanas"]
    _dw_range_map = {"Hoy": 1, "3 días": 3, "1 semana": 7, "2 semanas": 14}
    _dw_range_cur = st.session_state.get("dw_range_flt", "Hoy")
    if _dw_range_cur not in _dw_range_map:
        _dw_range_cur = "Hoy"
    _dw_days = _dw_range_map[_dw_range_cur]

    _dw_data = cached_discord_whales(_disc_token, _disc_golden_id, _disc_sweeps_id, _disc_dp_id, days=_dw_days)
    _dw_golden = _dw_data.get("golden", [])
    _dw_sweeps = _dw_data.get("sweeps", [])
    _dw_dp = _dw_data.get("dark_pool", [])
    _dw_errors = _dw_data.get("errors", {})

    _g_win = [x for x in _dw_golden if x.get("in_window", x.get("is_today"))]
    _top_ref = (_g_win[0] if _g_win else (_dw_golden[0] if _dw_golden else (_dw_sweeps[0] if _dw_sweeps else None)))
    _n_alerts = len(_g_win) if _g_win else (len(_dw_golden) + len(_dw_sweeps))
    if _top_ref:
        _top_p = format_millions(_top_ref.get("prem_usd", 0.0), "USD")
        _top_hits = f" ({_top_ref['hits']}x)" if _top_ref.get("hits", 1) > 1 else ""
        _exp_label = f"🐋 Ballenas ({_dw_range_cur} · Tu Discord en Vivo) · ● Conectado · {_n_alerts} alertas · Top: {_top_ref['ticker']} {_top_p}{_top_hits}"
    else:
        _exp_label = f"🐋 Ballenas ({_dw_range_cur} · Tu Discord en Vivo) · ● Conectado"

    with st.expander(_exp_label, expanded=False):
        c_dw1, c_dw2, c_dw3, c_dw4 = st.columns([1.6, 1.7, 1.7, 1.4])
        with c_dw1:
            _dw_range_lbl = st.selectbox("Ventana", _dw_range_opts, key="dw_range_flt", label_visibility="collapsed")
        with c_dw2:
            _dw_side = st.selectbox("Tipo", ["Todos", "Solo Calls", "Solo Puts"], key="dw_side_flt", label_visibility="collapsed")
        with c_dw3:
            _dw_min_prem_lbl = st.selectbox("Prima mínima", ["Prima: Todas", "≥ $250K", "≥ $500K", "≥ $1M"], key="dw_prem_flt", label_visibility="collapsed")
        with c_dw4:
            if st.button("🔄 Refrescar", use_container_width=True, key="dw_refresh_btn"):
                cached_discord_whales.clear()
                st.rerun()

        _dw_min_prem = {"Prima: Todas": 0.0, "≥ $250K": 250_000.0, "≥ $500K": 500_000.0, "≥ $1M": 1_000_000.0}.get(_dw_min_prem_lbl, 0.0)

        def _render_discord_sweeps_tab(items, ch_key, ch_title):
            if ch_key in _dw_errors:
                st.warning(f"No se pudo leer {ch_title}: {_dw_errors[ch_key]}")
                return
            if not items:
                st.info(f"Sin alertas recientes en {ch_title}.")
                return

            in_win_list = [x for x in items if x.get("in_window", x.get("is_today"))]
            showing_recent_fallback = len(in_win_list) == 0
            filtered = in_win_list if in_win_list else items[:]

            if _dw_side == "Solo Calls":
                filtered = [x for x in filtered if x.get("type") == "CALL"]
            elif _dw_side == "Solo Puts":
                filtered = [x for x in filtered if x.get("type") == "PUT"]
            if _dw_min_prem > 0:
                filtered = [x for x in filtered if float(x.get("prem_usd", 0.0)) >= _dw_min_prem]

            filtered = filtered[:20]
            if not filtered:
                st.info("Ninguna alerta cumple el filtro actual (prueba bajar la prima mínima o ampliar la ventana).")
                return

            tot_prem = sum(float(x.get("prem_usd", 0.0)) for x in filtered)
            note_txt = " · mostrando últimas recientes (sin alertas hoy todavía)" if showing_recent_fallback else f" · acumulado {_dw_range_lbl}"
            st.markdown(
                '<div style="background:#161b22;border:1px solid #30363d;border-radius:7px;padding:6px 10px;margin-bottom:6px;'
                'display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;font-size:12px;">'
                f'<span style="color:#e6edf3;"><b>{ch_title}</b> · {len(filtered)} señales agrupadas{note_txt}</span>'
                f'<span style="color:#fbbf24;font-weight:700;">Prima acumulada: {format_millions(tot_prem, "USD")}</span>'
                '</div>',
                unsafe_allow_html=True,
            )

            rows_h = ""
            for r in filtered:
                is_c = r["type"] == "CALL"
                t_pill = (
                    '<span style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:800;font-size:11px;'
                    'background:rgba(34,197,94,0.16);color:#4ade80;border:1px solid rgba(34,197,94,0.45);">CALL</span>'
                    if is_c else
                    '<span style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:800;font-size:11px;'
                    'background:rgba(239,68,68,0.16);color:#f87171;border:1px solid rgba(239,68,68,0.45);">PUT</span>'
                )
                dte_part = f" <span style='color:#6e7681;'>({r['dte']}d)</span>" if int(r.get("dte", -1)) >= 0 else ""
                p_usd = float(r.get("prem_usd", 0.0))
                p_clr = "#fde047" if p_usd >= 1_000_000 else ("#e6edf3" if p_usd >= 500_000 else "#c9d1d9")
                p_wt = "800" if p_usd >= 1_000_000 else "600"
                hits_n = int(r.get("hits", 1))
                days_act = int(r.get("days_active", 1))
                days_tag = f" · {days_act}d" if days_act > 1 else ""
                hits_h = (
                    f'<span title="Acumulado en {days_act} día(s)" style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:700;font-size:11px;'
                    f'background:rgba(168,85,247,0.18);color:#c084fc;border:1px solid rgba(168,85,247,0.45);">{hits_n}x 🔥{days_tag}</span>'
                    if hits_n > 1 else '<span style="color:#8b949e;">1x</span>'
                )
                tag_h = (
                    '<span style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:700;font-size:11px;'
                    'background:rgba(245,158,11,0.20);color:#fbbf24;border:1px solid rgba(245,158,11,0.55);">🥇 Golden</span>'
                    if r.get("is_golden") else '<span style="color:#8b949e;">⚡ Sweep</span>'
                )
                show_date = (_dw_days > 1) or (not r.get("is_today"))
                date_prefix = f"<span style='color:#6e7681;font-size:10.5px;'>{r.get('date_str','')[5:]}</span> " if show_date and r.get("date_str") else ""
                rows_h += (
                    '<tr style="border-bottom:1px solid #21262d;">'
                    f'<td style="padding:5px 7px;text-align:left;font-weight:800;color:#ffffff;white-space:nowrap;">{r["ticker"]}</td>'
                    f'<td style="padding:5px 6px;text-align:left;white-space:nowrap;">{t_pill}</td>'
                    f'<td style="padding:5px 6px;text-align:left;font-weight:700;color:#e6edf3;white-space:nowrap;">${float(r["strike"]):g}</td>'
                    f'<td style="padding:5px 6px;text-align:left;color:#c9d1d9;white-space:nowrap;">{r["exp"]}{dte_part}</td>'
                    f'<td style="padding:5px 7px;text-align:right;font-weight:{p_wt};color:{p_clr};white-space:nowrap;">{format_millions(p_usd, "USD")}</td>'
                    f'<td style="padding:5px 6px;text-align:center;white-space:nowrap;">{hits_h}</td>'
                    f'<td style="padding:5px 6px;text-align:center;white-space:nowrap;">{tag_h}</td>'
                    f'<td style="padding:5px 7px;text-align:right;color:#8b949e;white-space:nowrap;">{date_prefix}{r["time_str"]}</td>'
                    '</tr>'
                )

            st.markdown(
                '<div style="background:#0d1117;border:1px solid #30363d;border-radius:8px;overflow:hidden;margin-bottom:8px;">'
                '<table style="width:100%;border-collapse:collapse;font-size:12px;font-family:\'Inter\',sans-serif;font-variant-numeric:tabular-nums;">'
                '<thead><tr style="background:#161b22;border-bottom:1px solid #30363d;color:#8b949e;">'
                '<th style="padding:6px 7px;text-align:left;">Ticker</th>'
                '<th style="padding:6px 6px;text-align:left;">Tipo</th>'
                '<th style="padding:6px 6px;text-align:left;">Strike</th>'
                '<th style="padding:6px 6px;text-align:left;">Vence</th>'
                '<th style="padding:6px 7px;text-align:right;">Prima Total</th>'
                '<th style="padding:6px 6px;text-align:center;">Golpes</th>'
                '<th style="padding:6px 6px;text-align:center;">Señal</th>'
                '<th style="padding:6px 7px;text-align:right;">Hora (PT)</th>'
                '</tr></thead>'
                f'<tbody>{rows_h}</tbody></table></div>',
                unsafe_allow_html=True,
            )

            # Lectura automática de 1 línea para Discord Sweeps
            _dw_c_tot = sum(float(x.get("prem_usd", 0.0)) for x in filtered if x.get("type") == "CALL")
            _dw_p_tot = sum(float(x.get("prem_usd", 0.0)) for x in filtered if x.get("type") == "PUT")
            _dw_tot = _dw_c_tot + _dw_p_tot
            _dw_c_pct = (_dw_c_tot / _dw_tot * 100.0) if _dw_tot > 0 else 50.0
            _dw_p_pct = 100.0 - _dw_c_pct
            _dw_c_map = {}
            _dw_p_map = {}
            for _x in filtered:
                _tk = str(_x.get("ticker", ""))
                _pr = float(_x.get("prem_usd", 0.0))
                _ht = int(_x.get("hits", 1))
                _tgt = _dw_c_map if _x.get("type") == "CALL" else _dw_p_map
                if _tk not in _tgt:
                    _tgt[_tk] = [0.0, 0]
                _tgt[_tk][0] += _pr
                _tgt[_tk][1] += _ht

            def _fmt_dw_leaders(d_map, limit=3):
                ranked = sorted(d_map.items(), key=lambda kv: kv[1][0], reverse=True)[:limit]
                parts = []
                for tk_k, (pr_s, ht_s) in ranked:
                    ht_txt = f" ({ht_s}x)" if ht_s > 1 else ""
                    parts.append(f"<b>{tk_k}</b> {format_millions(pr_s, 'USD')}{ht_txt}")
                return " · ".join(parts) if parts else "Sin flujo"

            _dw_c_ldr = _fmt_dw_leaders(_dw_c_map, 3)
            _dw_p_ldr = _fmt_dw_leaders(_dw_p_map, 3)
            if _dw_c_pct >= 58:
                _dw_acc = "#2ecc71"
                _dw_tone = f"<b style='color:#2ecc71;'>Calls dominan {_dw_c_pct:.0f}%</b> ({format_millions(_dw_c_tot, 'USD')} vs {format_millions(_dw_p_tot, 'USD')} Puts)"
            elif _dw_p_pct >= 58:
                _dw_acc = "#ff4d4d"
                _dw_tone = f"<b style='color:#ff4d4d;'>Puts dominan {_dw_p_pct:.0f}%</b> ({format_millions(_dw_p_tot, 'USD')} vs {format_millions(_dw_c_tot, 'USD')} Calls)"
            else:
                _dw_acc = "#f0b90b"
                _dw_tone = f"<b style='color:#f0b90b;'>Flujo mixto</b> (Calls {_dw_c_pct:.0f}% / Puts {_dw_p_pct:.0f}%)"
            _dw_guide = _help_folder_html(
                f"Esta tabla reúne el <b>dinero grande real ($)</b> que los fondos metieron en {ch_title} durante <b>{_dw_range_lbl}</b>. "
                f"Hoy van <b>{_dw_c_pct:.0f}% en Calls</b> (apuestas a subir) vs <b>{_dw_p_pct:.0f}% en Puts</b> (apuestas a bajar o seguros). "
                "Cuando un ticker se repite varios golpes (ej. <b>2x, 3x 🔥</b>), significa que están acumulando fuerte ahí.",
                f"Revisa los líderes en verde ({_dw_c_ldr}), dale clic a su botón <b>🔍</b> abajo y confirma que también esté en <b>Gamma+</b> o rebotando sobre un soporte antes de comprar.",
                f"Revisa los líderes en rojo ({_dw_p_ldr}); si son vencimientos cortos (<b>0–30d</b>) y el ticker está debajo del Gamma Flip, es alerta real de presión bajista o momento de proteger tus posiciones.",
                "No compres ni vendas a ciegas solo porque salió una alerta en Discord. Un Put grande a 6–12 meses puede ser un simple seguro de un fondo que tiene millones en acciones; revisa siempre el vencimiento (DTE) y el GEX abajo.",
            )
            st.markdown(
                _reading_bar(
                    f"📌 Ballenas ({_dw_range_lbl})",
                    f"{_dw_tone} · 🟢 Top Calls: {_dw_c_ldr} · 🔴 Top Puts: {_dw_p_ldr}.",
                    _dw_acc,
                    _dw_guide,
                ),
                unsafe_allow_html=True,
            )

            # Botones rápidos 1-clic para cargar cualquiera de los tickers detectados arriba
            uniq_syms = []
            for r in filtered:
                if r["ticker"] not in uniq_syms:
                    uniq_syms.append(r["ticker"])
                if len(uniq_syms) >= 8:
                    break
            if uniq_syms:
                st.caption("🔍 **Analizar en 1 clic** (carga el ticker abajo con su GEX, Gamma Flip y Scanner):")
                for row_start in range(0, len(uniq_syms), 4):
                    chunk = uniq_syms[row_start:row_start + 4]
                    btn_cols = st.columns(4)
                    for i_s, sym_pick in enumerate(chunk):
                        with btn_cols[i_s]:
                            if st.button(f"🔍 {sym_pick}", key=f"dw_go_{ch_key}_{sym_pick}", use_container_width=True):
                                st.session_state["main_ticker_input"] = sym_pick
                                st.session_state.force_refresh = True
                                st.rerun()

        def _render_discord_dp_tab(items):
            if "dark_pool" in _dw_errors:
                st.warning(f"No se pudo leer #dark-pool: {_dw_errors['dark_pool']}")
                return
            if not items:
                st.info("Sin bloques recientes en #dark-pool.")
                return

            in_win_list = [x for x in items if x.get("in_window", x.get("is_today"))]
            showing_recent_fallback = len(in_win_list) == 0
            filtered = in_win_list if in_win_list else items[:]
            if _dw_min_prem > 0:
                filtered = [x for x in filtered if float(x.get("amount_usd", 0.0)) >= _dw_min_prem]

            filtered = filtered[:20]
            if not filtered:
                st.info("Ningún bloque Dark Pool cumple el filtro actual.")
                return

            note_txt = " · mostrando últimos recientes" if showing_recent_fallback else f" · {_dw_range_lbl}"
            st.markdown(
                '<div style="background:#161b22;border:1px solid #30363d;border-radius:7px;padding:6px 10px;margin-bottom:6px;'
                'display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;font-size:12px;">'
                f'<span style="color:#e6edf3;"><b>🕶️ #dark-pool</b> · {len(filtered)} bloques institucionales{note_txt}</span>'
                '<span style="color:#38bdf8;font-weight:700;">Blocktrades en acciones</span>'
                '</div>',
                unsafe_allow_html=True,
            )

            rows_h = ""
            for r in filtered:
                amt_v = float(r.get("amount_usd", 0.0))
                amt_disp = format_millions(amt_v, "USD") if amt_v > 0 else r.get("amount_str", "-")
                fp_disp = r.get("float_pct") or "-"
                show_date = (_dw_days > 1) or (not r.get("is_today"))
                date_prefix = f"<span style='color:#6e7681;font-size:10.5px;'>{r.get('date_str','')[5:]}</span> " if show_date and r.get("date_str") else ""
                rows_h += (
                    '<tr style="border-bottom:1px solid #21262d;">'
                    f'<td style="padding:5px 7px;text-align:left;font-weight:800;color:#ffffff;white-space:nowrap;">{r["ticker"]}</td>'
                    f'<td style="padding:5px 7px;text-align:right;font-weight:700;color:#e6edf3;white-space:nowrap;">${float(r["price"]):.2f}</td>'
                    f'<td style="padding:5px 7px;text-align:right;color:#c9d1d9;white-space:nowrap;">{r["shares_str"]}</td>'
                    f'<td style="padding:5px 7px;text-align:right;font-weight:800;color:#38bdf8;white-space:nowrap;">{amt_disp}</td>'
                    f'<td style="padding:5px 6px;text-align:center;color:#94a3b8;white-space:nowrap;">{fp_disp}</td>'
                    f'<td style="padding:5px 7px;text-align:right;color:#8b949e;white-space:nowrap;">{date_prefix}{r["time_str"]}</td>'
                    '</tr>'
                )

            st.markdown(
                '<div style="background:#0d1117;border:1px solid #30363d;border-radius:8px;overflow:hidden;margin-bottom:8px;">'
                '<table style="width:100%;border-collapse:collapse;font-size:12px;font-family:\'Inter\',sans-serif;font-variant-numeric:tabular-nums;">'
                '<thead><tr style="background:#161b22;border-bottom:1px solid #30363d;color:#8b949e;">'
                '<th style="padding:6px 7px;text-align:left;">Ticker</th>'
                '<th style="padding:6px 7px;text-align:right;">Precio Nivel</th>'
                '<th style="padding:6px 7px;text-align:right;">Acciones</th>'
                '<th style="padding:6px 7px;text-align:right;">Monto Total</th>'
                '<th style="padding:6px 6px;text-align:center;">% Float</th>'
                '<th style="padding:6px 7px;text-align:right;">Hora (PT)</th>'
                '</tr></thead>'
                f'<tbody>{rows_h}</tbody></table></div>',
                unsafe_allow_html=True,
            )

            # Lectura automática de 1 línea para Dark Pool
            _dp_sorted = sorted(filtered, key=lambda x: float(x.get("amount_usd", 0.0)), reverse=True)[:3]
            _dp_parts = []
            for _dp in _dp_sorted:
                _dp_amt = float(_dp.get("amount_usd", 0.0))
                _dp_disp = format_millions(_dp_amt, "USD") if _dp_amt > 0 else str(_dp.get("amount_str", "-"))
                _dp_parts.append(f"<b>{_dp['ticker']}</b> {_dp_disp} en <b>${float(_dp['price']):.2f}</b>")
            if _dp_parts:
                _dp_top_tk = str(_dp_sorted[0]["ticker"])
                _dp_top_pr = float(_dp_sorted[0]["price"])
                _dp_guide = _help_folder_html(
                    f"Los <b>Dark Pools</b> son compras o ventas gigantes de acciones que los bancos hacen fuera de la bolsa pública para no mover el precio de golpe. "
                    f"El bloque más grande ahorita está en <b>{_dp_top_tk}</b> justo en <b>${_dp_top_pr:.2f}</b> — ese precio se vuelve una línea clave en el mapa.",
                    f"Si <b>{_dp_top_tk}</b> se mantiene <b>arriba de ${_dp_top_pr:.2f}</b>, ese nivel suele funcionar como <b>piso/soporte</b> institucional donde los compradores defienden su entrada.",
                    f"Si <b>{_dp_top_tk}</b> cae y se queda <b>debajo de ${_dp_top_pr:.2f}</b>, ese mismo nivel suele volverse un <b>techo/resistencia</b> difícil de cruzar.",
                    "Un bloque Dark Pool NO dice por sí solo si fue compra o venta. Nunca entres solo por ver el monto: dibuja ese precio en TradingView y espera a ver si el mercado se queda arriba (soporte) o abajo (resistencia).",
                )
                st.markdown(
                    _reading_bar(
                        f"📌 Dark Pool ({_dw_range_lbl})",
                        f"Mayores bloques: {' · '.join(_dp_parts)} — vigila esos precios como zonas institucionales de soporte/resistencia.",
                        "#38bdf8",
                        _dp_guide,
                    ),
                    unsafe_allow_html=True,
                )

            uniq_syms = []
            for r in filtered:
                if r["ticker"] not in uniq_syms:
                    uniq_syms.append(r["ticker"])
                if len(uniq_syms) >= 8:
                    break
            if uniq_syms:
                st.caption("🔍 **Analizar en 1 clic:**")
                for row_start in range(0, len(uniq_syms), 4):
                    chunk = uniq_syms[row_start:row_start + 4]
                    btn_cols = st.columns(4)
                    for i_s, sym_pick in enumerate(chunk):
                        with btn_cols[i_s]:
                            if st.button(f"🔍 {sym_pick}", key=f"dw_go_dp_{sym_pick}", use_container_width=True):
                                st.session_state["main_ticker_input"] = sym_pick
                                st.session_state.force_refresh = True
                                st.rerun()

        dw_t1, dw_t2, dw_t3 = st.tabs(["🥇 #golden-sweeps", "🌊 #options-sweeps", "🕶️ #dark-pool"])
        with dw_t1:
            _render_discord_sweeps_tab(_dw_golden, "golden", "🥇 #golden-sweeps")
        with dw_t2:
            _render_discord_sweeps_tab(_dw_sweeps, "sweeps", "🌊 #options-sweeps")
        with dw_t3:
            _render_discord_dp_tab(_dw_dp)
else:
    with st.expander("🐋 Ballenas Hoy (Conectar tu Discord · Pendiente de Secrets)", expanded=False):
        st.info(
            "Para activar tus alertas en vivo de **#golden-sweeps**, **#options-sweeps** y **#dark-pool**, "
            "agrega estas 4 líneas en **Streamlit Cloud → Manage app → Settings → Secrets**:"
        )
        st.code(
            'DISCORD_BOT_TOKEN = "TU_BOT_TOKEN_AQUI"\n'
            'DISCORD_GOLDEN_CHANNEL_ID = "ID_CANAL_GOLDEN_SWEEPS"\n'
            'DISCORD_SWEEPS_CHANNEL_ID = "ID_CANAL_OPTIONS_SWEEPS"\n'
            'DISCORD_DARKPOOL_CHANNEL_ID = "ID_CANAL_DARK_POOL"',
            language="toml",
        )

# Fila 1: Ticker, Spot Manual y Botón Descargar Data
col_t, col_s, col_b = st.columns([3, 2, 2])
with col_t:
    ticker = st.text_input("Ticker", key="main_ticker_input").upper().strip()
with col_s:
    spot_manual = st.number_input("Spot Manual", value=0.00, step=0.5, format="%.2f")
with col_b:
    st.write("<div style='height: 28px;'></div>", unsafe_allow_html=True)
    btn_fetch = st.button("Descargar Data", use_container_width=True)

# Descargar expiraciones si cambia de ticker o se da clic en el botón
if btn_fetch or ticker != st.session_state.last_ticker:
    if not api_key:
        st.error("Por favor, ingresa tu clave API de FlashAlpha en el menú lateral.")
    else:
        with st.spinner("Cargando fechas de expiración..."):
            exps = cached_options_expirations(ticker, api_key)
            if exps:
                st.session_state.expirations = exps
                st.session_state.last_ticker = ticker
            else:
                st.error("No se pudieron obtener expiraciones. Revisa el ticker o tu API Key.")

# Fila 2: Análisis y Selector de Expiraciones
if st.session_state.expirations:
    st.markdown(f"<h2 class='custom-header'>Análisis de {ticker}</h2>", unsafe_allow_html=True)
    
    selected_expirations = st.multiselect(
        "2. Selecciona Fechas de Expiración",
        options=st.session_state.expirations,
        default=st.session_state.expirations[0] if st.session_state.expirations else []
    )
    
    col_calc_btn, col_refresh_btn, col_ts = st.columns([2, 2, 3])
    with col_calc_btn:
        btn_calc = st.button("3. Calcular GEX y Scanner", use_container_width=True, type="primary")
    with col_refresh_btn:
        btn_refresh_live = st.button("🔄 Actualizar En Vivo", use_container_width=True)
        if btn_refresh_live:
            cached_fetch_and_calculate_all.clear()
            cached_fetch_live_flow.clear()
            st.session_state.force_refresh = True
    with col_ts:
        ts_placeholder = st.empty()

    # Si se hace clic en calcular o actualizar, corremos el scanner
    force_refresh = st.session_state.pop("force_refresh", False)
    exp_key = tuple(selected_expirations)
    if btn_calc or force_refresh or 'gex_results' in st.session_state:
        if (
            btn_calc
            or force_refresh
            or ticker != st.session_state.get('results_ticker')
            or engine_mode != st.session_state.get('results_mode')
            or exp_key != st.session_state.get('results_exps')
        ):
            with st.spinner("Descargando libro de opciones y calculando GEX..."):
                df_gex, df_dex, df_raw, spot = cached_fetch_and_calculate_all(ticker, selected_expirations, spot_manual, api_key, mode=engine_mode)
                
                if df_gex.empty:
                    st.error("No hay suficientes datos de opciones disponibles para calcular los niveles.")
                else:
                    results = calculate_levels(df_gex, df_dex, spot)
                    st.session_state.gex_results = results
                    st.session_state.gex_data = df_gex
                    st.session_state.dex_data = df_dex
                    st.session_state.raw_data = df_raw
                    st.session_state.results_ticker = ticker
                    st.session_state.results_mode = engine_mode
                    st.session_state.results_exps = exp_key
                    st.session_state.last_updated_str = now_ca_str()

        last_ts = st.session_state.get("last_updated_str")
        if last_ts:
            ts_placeholder.markdown(
                f"<div style='padding-top:8px;color:#8b949e;font-size:13px;'>🕒 Última actualización: <b style='color:#c9d1d9;'>{last_ts} PT</b> (California · caché 60s)</div>",
                unsafe_allow_html=True,
            )

        # Mostrar Resultados si existen en sesión
        if 'gex_results' in st.session_state:
            res = st.session_state.gex_results
            df_gex = st.session_state.gex_data
            df_dex = st.session_state.dex_data
            df_raw = st.session_state.raw_data
            
            # Fila 3: Tres métricas grandes y Tabla de Niveles
            col_metrics, col_table = st.columns([1, 1])
            
            with col_metrics:
                # Métrica 1: Spot Price
                st.markdown(f"""
                <div class="metric-box">
                    <p class="metric-label">Spot Price</p>
                    <p class="metric-value">${res['Spot Price']:.2f}</p>
                </div>
                """, unsafe_allow_html=True)
                
                # Métrica 2: Total Net GEX
                st.markdown(f"""
                <div class="metric-box">
                    <p class="metric-label">Total Net GEX</p>
                    <p class="metric-value">{format_millions(res['Total Net GEX'], engine_mode)}</p>
                </div>
                """, unsafe_allow_html=True)
                
                # Métrica 3: Total Net DEX
                st.markdown(f"""
                <div class="metric-box">
                    <p class="metric-label">Total Net DEX</p>
                    <p class="metric-value">{format_millions(res['Total Net DEX'], engine_mode)}</p>
                </div>
                """, unsafe_allow_html=True)
                
            with col_table:
                st.markdown("<h3 style='margin-bottom: 10px;'>GEX Levels Intradía</h3>", unsafe_allow_html=True)
                
                # Generar tabla igual a la foto
                table_data = {
                    "Level": [
                        "PTrans (Resistance)",
                        "Zero GEX (Balance)",
                        "NTrans (Support)",
                        "COTMP (Pin)",
                        "Call OI",
                        "Put OI",
                        "Gamma Flip",
                        "Spot Price"
                    ],
                    "Value": [
                        f"{res['PTrans (Resistance)']:.1f}" if res['PTrans (Resistance)'] > 1000 else f"{res['PTrans (Resistance)']:.2f}",
                        f"{res['Zero GEX (Balance)']:.1f}" if res['Zero GEX (Balance)'] > 1000 else f"{res['Zero GEX (Balance)']:.2f}",
                        f"{res['NTrans (Support)']:.1f}" if res['NTrans (Support)'] > 1000 else f"{res['NTrans (Support)']:.2f}",
                        f"{res['COTMP (Pin)']:.1f}" if res['COTMP (Pin)'] > 1000 else f"{res['COTMP (Pin)']:.2f}",
                        f"{res['Call OI']:,}",
                        f"{res['Put OI']:,}",
                        f"{res['Gamma Flip']:.1f}" if res['Gamma Flip'] > 1000 else f"{res['Gamma Flip']:.2f}",
                        f"{res['Spot Price']:.2f}"
                    ]
                }
                df_table = pd.DataFrame(table_data)
                st.dataframe(df_table, hide_index=True, use_container_width=True)

            # Fila 4: Widget de TradingView + Niveles Clave e Interpretación
            st.markdown("<h2 class='custom-header'>Precio en Tiempo Real + Niveles GEX</h2>", unsafe_allow_html=True)
            
            col_chart, col_right = st.columns([2, 1])
            
            with col_chart:
                # Widget Avanzado de TradingView
                tv_symbol = get_tv_symbol(ticker)
                tv_html = f"""
                <div class="tradingview-widget-container" style="height:480px;width:100%">
                  <div id="tradingview_chart" style="height:480px;"></div>
                  <script type="text/javascript" src="https://s3.tradingview.com/tv.js"></script>
                  <script type="text/javascript">
                  new TradingView.widget({{
                    "autosize": true,
                    "symbol": "{tv_symbol}",
                    "interval": "5",
                    "timezone": "Etc/UTC",
                    "theme": "dark",
                    "style": "1",
                    "locale": "es",
                    "enable_publishing": false,
                    "hide_side_toolbar": false,
                    "allow_symbol_change": true,
                    "container_id": "tradingview_chart"
                  }});
                  </script>
                </div>
                """
                components.html(tv_html, height=480, scrolling=False)
                
            with col_right:
                # Niveles Clave
                st.markdown("<h3 style='margin-bottom: 15px;'>Niveles Clave</h3>", unsafe_allow_html=True)
                
                levels_desc = [
                    ("Gamma Flip", res['Zero GEX (Balance)']),
                    ("PTrans (Resist.)", res['PTrans (Resistance)']),
                    ("NTrans (Soporte)", res['NTrans (Support)']),
                    ("COTMP (Pin)", res['COTMP (Pin)'])
                ]
                
                for name, val in levels_desc:
                    st.markdown(f"""
                    <div style="margin-bottom: 15px;">
                        <p style="color: #8b949e; margin: 0; font-size: 13px;">{name}</p>
                        <p style="color: white; margin: 0; font-size: 28px; font-weight: bold;">{val:.2f}</p>
                    </div>
                    """, unsafe_allow_html=True)
                
                # Interpretación de niveles
                st.markdown("<h3 style='margin-top: 20px; margin-bottom: 10px;'>Interpretación</h3>", unsafe_allow_html=True)
                st.markdown(f"""
                <div style="font-size: 14px; color: #b0bec5; line-height: 1.6;">
                    <p>• <b>Spot actual:</b> {res['Spot Price']:.2f}</p>
                    <p>• <b>Arriba del Gamma Flip:</b> mercado más estable (menor volatilidad).</p>
                    <p>• <b>Abajo del Gamma Flip:</b> mayor volatilidad (movimientos rápidos).</p>
                    <p>• <b>PTrans:</b> resistencia institucional principal.</p>
                    <p>• <b>NTrans:</b> soporte institucional principal.</p>
                </div>
                """, unsafe_allow_html=True)

            # Fila 4.5: Panel PREMIUM FLOW (Estilo Institucional Puts | Strike | Calls)
            st.markdown("<h2 class='custom-header'>1 · PREMIUM FLOW (Flujo de Dinero Institucional por Strike)</h2>", unsafe_allow_html=True)
            col_pf1, col_pf2 = st.columns([2, 2])
            with col_pf1:
                pf_basis = st.selectbox(
                    "Base del Cálculo de Prima ($)",
                    ["Open Interest (Dinero Acumulado en Contratos)", "Volumen del Día (Flujo Operado Hoy)"],
                    index=0
                )
            with col_pf2:
                pf_rows = st.slider("Cantidad de Strikes alrededor del Spot", min_value=6, max_value=30, value=10, step=2)

            if not df_gex.empty and 'call_prem_oi' in df_gex.columns:
                use_vol = "Volumen" in pf_basis
                c_col = 'call_prem_vol' if use_vol else 'call_prem_oi'
                p_col = 'put_prem_vol' if use_vol else 'put_prem_oi'

                # Si se eligió volumen pero el mercado está cerrado y el volumen es 0, usar OI automáticamente
                if use_vol and (df_gex[c_col].sum() + df_gex[p_col].sum() == 0):
                    c_col = 'call_prem_oi'
                    p_col = 'put_prem_oi'

                df_pf = df_gex.copy()
                df_pf['dist'] = (df_pf['strike'] - res['Spot Price']).abs()
                atm_strike = df_pf.loc[df_pf['dist'].idxmin()]['strike']

                # Tomar los N strikes más cercanos al Spot y ordenarlos de mayor a menor (como en la imagen)
                df_pf_sub = df_pf.nsmallest(pf_rows, 'dist').sort_values('strike', ascending=False).reset_index(drop=True)

                total_put_prem = df_pf_sub[p_col].sum()
                total_call_prem = df_pf_sub[c_col].sum()
                max_put_cell = max(df_pf_sub[p_col].max(), 1.0)
                max_call_cell = max(df_pf_sub[c_col].max(), 1.0)
                exp_badge_txt = ", ".join(selected_expirations[:2]) + (f" (+{len(selected_expirations)-2})" if len(selected_expirations) > 2 else "")

                rows_html = ""
                for _, r_pf in df_pf_sub.iterrows():
                    s_val = r_pf['strike']
                    p_val = r_pf[p_col]
                    c_val = r_pf[c_col]
                    is_atm = abs(s_val - atm_strike) < 1e-6

                    # Intensidad del mapa de calor (rojo para Puts, verde para Calls)
                    p_ratio = min(max(p_val / max_put_cell, 0.15), 1.0)
                    c_ratio = min(max(c_val / max_call_cell, 0.15), 1.0)

                    p_r = int(95 + 145 * p_ratio)
                    p_g = int(25 + 45 * (1.0 - p_ratio))
                    p_b = int(25 + 45 * (1.0 - p_ratio))

                    c_r = int(20 + 40 * (1.0 - c_ratio))
                    c_g = int(95 + 135 * c_ratio)
                    c_b = int(50 + 60 * c_ratio)

                    s_str = f"{s_val:.0f}" if s_val == int(s_val) else f"{s_val:.2f}"
                    row_border = "outline: 2.5px solid #ffcc00; box-shadow: 0 0 12px rgba(255, 204, 0, 0.55); position: relative; z-index: 2;" if is_atm else "border-bottom: 1px solid #1a1d24;"
                    strike_bg = "#4d3b08" if is_atm else "#08090c"
                    strike_color = "#ffd700" if is_atm else "#e6edf3"

                    rows_html += (
                        f'<tr style="{row_border}">'
                        f'<td style="background-color: rgb({p_r},{p_g},{p_b}); color: #ffffff; text-align: center; padding: 10px 12px; font-family: \'Courier New\', monospace; font-weight: 700; font-size: 15px; width: 40%;">${p_val:,.0f}</td>'
                        f'<td style="background-color: {strike_bg}; color: {strike_color}; text-align: center; padding: 10px 12px; font-family: \'Courier New\', monospace; font-weight: 800; font-size: 15px; width: 20%;">{s_str}</td>'
                        f'<td style="background-color: rgb({c_r},{c_g},{c_b}); color: #06150a; text-align: center; padding: 10px 12px; font-family: \'Courier New\', monospace; font-weight: 800; font-size: 15px; width: 40%;">${c_val:,.0f}</td>'
                        f'</tr>'
                    )

                pf_html = (
                    '<div style="border: 1.5px solid #d4a017; border-radius: 10px; background-color: #08090c; padding: 16px 20px; margin-bottom: 25px; box-shadow: 0 4px 20px rgba(0,0,0,0.6);">'
                    '<div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; margin-bottom: 6px;">'
                    '<div style="display: flex; align-items: center; gap: 12px;">'
                    '<span style="color: #f5b700; font-family: \'Courier New\', monospace; font-size: 20px; font-weight: 800; letter-spacing: 0.5px;">Premium Flow</span>'
                    f'<span style="background-color: #161922; border: 1px solid #3a3f50; color: #d0d7de; padding: 2px 10px; border-radius: 12px; font-family: monospace; font-size: 13px;">{exp_badge_txt}</span>'
                    '</div>'
                    '<div style="font-family: \'Courier New\', monospace; font-size: 16px; font-weight: 700;">'
                    f'<span style="color: #c9d1d9;">Put: </span><span style="color: #ff4d4d; margin-right: 16px;">${total_put_prem:,.0f}</span>'
                    f'<span style="color: #c9d1d9;">Call: </span><span style="color: #2ecc71;">${total_call_prem:,.0f}</span>'
                    '</div>'
                    '</div>'
                    f'<div style="color: #8b949e; font-family: \'Courier New\', monospace; font-size: 13px; margin-bottom: 14px;">Spot: {res["Spot Price"]:.2f} (ATM strike highlight: {atm_strike:g})</div>'
                    '<table style="width: 100%; border-collapse: collapse; overflow: hidden; border-radius: 6px;">'
                    '<thead><tr style="border-bottom: 1px solid #262936;">'
                    '<th style="color: #d4a017; text-align: center; padding: 8px; font-family: \'Courier New\', monospace; font-size: 13px; letter-spacing: 1px;">PUTS</th>'
                    '<th style="color: #d4a017; text-align: center; padding: 8px; font-family: \'Courier New\', monospace; font-size: 13px; letter-spacing: 1px;">STRIKE</th>'
                    '<th style="color: #d4a017; text-align: center; padding: 8px; font-family: \'Courier New\', monospace; font-size: 13px; letter-spacing: 1px;">CALLS</th>'
                    '</tr></thead>'
                    f'<tbody>{rows_html}</tbody>'
                    '</table>'
                    '</div>'
                )
                st.markdown(pf_html, unsafe_allow_html=True)

                # Lectura automática de 1 línea para Premium Flow
                _pf_tot = float(total_put_prem) + float(total_call_prem)
                if _pf_tot > 0 and not df_pf_sub.empty:
                    _pf_p_pct = float(total_put_prem) / _pf_tot * 100.0
                    _pf_c_pct = 100.0 - _pf_p_pct
                    _pf_top_p = df_pf_sub.loc[df_pf_sub[p_col].idxmax()]
                    _pf_top_c = df_pf_sub.loc[df_pf_sub[c_col].idxmax()]
                    _pf_ps = float(_pf_top_p["strike"])
                    _pf_pv = float(_pf_top_p[p_col])
                    _pf_cs = float(_pf_top_c["strike"])
                    _pf_cv = float(_pf_top_c[c_col])
                    _pf_spot = float(res["Spot Price"])
                    _pf_p_pos = "ITM arriba del precio" if _pf_ps > _pf_spot else "soporte/defensa Put"
                    _pf_c_pos = "ITM debajo del precio" if _pf_cs < _pf_spot else "objetivo/techo Call"
                    if _pf_p_pct >= 58:
                        _pf_acc = "#ff4d4d"
                        _pf_lead = f"<b style='color:#ff4d4d;'>Puts dominan {_pf_p_pct:.0f}%</b> ({format_millions(total_put_prem, 'USD')} vs {format_millions(total_call_prem, 'USD')} Calls)"
                    elif _pf_c_pct >= 58:
                        _pf_acc = "#2ecc71"
                        _pf_lead = f"<b style='color:#2ecc71;'>Calls dominan {_pf_c_pct:.0f}%</b> ({format_millions(total_call_prem, 'USD')} vs {format_millions(total_put_prem, 'USD')} Puts)"
                    else:
                        _pf_acc = "#f0b90b"
                        _pf_lead = f"<b style='color:#f0b90b;'>Flujo equilibrado</b> (Calls {_pf_c_pct:.0f}% / Puts {_pf_p_pct:.0f}%)"
                    _pf_guide = _help_folder_html(
                        f"Esta tabla mide <b>dinero real en dólares ($)</b> alrededor del precio actual (<b>${_pf_spot:.2f}</b>), no solo cantidad de contratos. "
                        f"Ahorita hay <b>{_pf_c_pct:.0f}% en Calls</b> ({format_millions(total_call_prem, 'USD')}) vs <b>{_pf_p_pct:.0f}% en Puts</b> ({format_millions(total_put_prem, 'USD')}). "
                        f"El efectivo más pesado en Puts está en <b>${_pf_ps:g}</b> y en Calls en <b>${_pf_cs:g}</b>.",
                        f"Busca compras cuando los Calls ganen terreno en dinero real o cuando el precio defienda un soporte firme; usa <b>${_pf_cs:g}</b> como referencia clave del lado Call.",
                        f"Cuando los Puts dominan arriba del 65–70% en dólares (como con dinero pesado en <b>${_pf_ps:g}</b>), la presión favorece caídas o rebotes débiles: no luches contra esa corriente sin señal clara de giro.",
                        "No te confundas con el tamaño de los números si la tabla está en modo <i>Open Interest</i> (dinero acumulado de días anteriores). Cambia el selector a <b>Volumen del Día</b> si quieres ver el efectivo fresco que está entrando HOY.",
                    )
                    st.markdown(
                        _reading_bar(
                            "📌 Lectura Premium Flow",
                            f"{_pf_lead} · Mayor prima Put en <b>${_pf_ps:g}</b> ({format_millions(_pf_pv, 'USD')}, {_pf_p_pos}) · Mayor prima Call en <b>${_pf_cs:g}</b> ({format_millions(_pf_cv, 'USD')}, {_pf_c_pos}).",
                            _pf_acc,
                            _pf_guide,
                        ),
                        unsafe_allow_html=True,
                    )

            # Fila 4.75: Panel FLUJO EN VIVO (FlashAlpha Live Flow)
            st.markdown("<h2 class='custom-header'>2 · FLUJO EN VIVO (FlashAlpha Live Flow)</h2>", unsafe_allow_html=True)
            live_flow = cached_fetch_live_flow(ticker, api_key)
            lf_summary = live_flow.get("summary") or {}
            lf_gex = live_flow.get("gex") or {}
            lf_df = live_flow.get("strikes_df", pd.DataFrame())

            if live_flow.get("error") and not lf_summary and lf_df.empty:
                st.warning(f"No se pudo obtener el flujo en vivo: {live_flow['error']}")
            else:
                flow_dir = str(lf_summary.get("flow_direction", "no_flow"))
                dir_map = {
                    "bullish": ("ALCISTA (Compras)", "#2ecc71"),
                    "bearish": ("BAJISTA (Ventas)", "#ff4d4d"),
                    "neutral": ("NEUTRAL", "#ffcc00"),
                    "no_flow": ("SIN FLUJO (Mercado Cerrado)", "#8b949e"),
                }
                dir_label, dir_color = dir_map.get(flow_dir.lower(), (flow_dir.upper(), "#ffffff"))

                contracts_flow = int(lf_summary.get("contracts_with_flow", 0) or 0)
                contracts_total = int(lf_summary.get("contracts_total", 0) or 0)
                oi_delta = lf_summary.get("intraday_oi_delta", 0) or 0
                live_net_gex_val = lf_gex.get("live_net_gex", lf_summary.get("live_gex", 0)) or 0
                live_gex_lbl = str(lf_gex.get("live_net_gex_label", "")).upper()
                pct_shift = float(lf_summary.get("flow_gex_pct_shift", 0) or 0)
                live_flip = lf_gex.get("live_gamma_flip")

                c_lf1, c_lf2, c_lf3, c_lf4 = st.columns(4)
                with c_lf1:
                    st.markdown(f"""
                    <div style="background:#161b22;border:1px solid #30363d;border-radius:8px;padding:12px 16px;">
                        <p style="color:#8b949e;margin:0;font-size:12px;">Dirección del Flujo</p>
                        <p style="color:{dir_color};margin:4px 0 0 0;font-size:20px;font-weight:800;">{dir_label}</p>
                    </div>
                    """, unsafe_allow_html=True)
                with c_lf2:
                    st.markdown(f"""
                    <div style="background:#161b22;border:1px solid #30363d;border-radius:8px;padding:12px 16px;">
                        <p style="color:#8b949e;margin:0;font-size:12px;">Contratos con Flujo / Δ OI</p>
                        <p style="color:#ffffff;margin:4px 0 0 0;font-size:20px;font-weight:700;">{contracts_flow:,} / {contracts_total:,} <span style="font-size:13px;color:#8b949e;">(Δ {oi_delta:+,})</span></p>
                    </div>
                    """, unsafe_allow_html=True)
                with c_lf3:
                    st.markdown(f"""
                    <div style="background:#161b22;border:1px solid #30363d;border-radius:8px;padding:12px 16px;">
                        <p style="color:#8b949e;margin:0;font-size:12px;">Live Net GEX ({live_gex_lbl or 'FLOW'})</p>
                        <p style="color:#ffffff;margin:4px 0 0 0;font-size:20px;font-weight:700;">{format_millions(live_net_gex_val, 'USD')} <span style="font-size:13px;color:#8b949e;">({pct_shift:+.2f}%)</span></p>
                    </div>
                    """, unsafe_allow_html=True)
                with c_lf4:
                    flip_txt = f"${float(live_flip):.2f}" if live_flip is not None else "N/A"
                    st.markdown(f"""
                    <div style="background:#161b22;border:1px solid #30363d;border-radius:8px;padding:12px 16px;">
                        <p style="color:#8b949e;margin:0;font-size:12px;">Live Gamma Flip</p>
                        <p style="color:#ffcc00;margin:4px 0 0 0;font-size:20px;font-weight:700;">{flip_txt}</p>
                    </div>
                    """, unsafe_allow_html=True)

                if flow_dir.lower() == "no_flow":
                    st.info("🕒 Mercado de opciones cerrado o sin flujo intradía aún (`no_flow`). Al abrir el mercado (9:30 AM ET), pulsa **Forzar Actualización** para ver la dirección en vivo.")

                if not lf_df.empty:
                    lf_spot = float(lf_gex.get("underlying_price") or res["Spot Price"] or 0.0)
                    lf_sub = lf_df[
                        (lf_df["strike"] >= lf_spot * (1 - rango_pct / 100.0))
                        & (lf_df["strike"] <= lf_spot * (1 + rango_pct / 100.0))
                    ].copy()

                    if not lf_sub.empty:
                        st.markdown("<h4 style='margin-top:16px;margin-bottom:8px;'>Top Strikes Activos (Live Flow GEX & Volumen)</h4>", unsafe_allow_html=True)
                        top_flow_df = lf_sub.sort_values(["total_volume", "call_oi", "put_oi"], ascending=False).head(10)[
                            ["strike", "call_volume", "put_volume", "call_oi", "put_oi", "call_gex", "put_gex", "net_gex"]
                        ].copy().reset_index(drop=True)
                        for int_c in ["call_volume", "put_volume", "call_oi", "put_oi"]:
                            top_flow_df[int_c] = top_flow_df[int_c].astype(int)

                        def _top3_rank_map(df_src, col_name):
                            pos = df_src[df_src[col_name] > 0].sort_values(col_name, ascending=False).head(3)
                            return {idx: rank for rank, idx in enumerate(pos.index.tolist(), start=1)}, pos

                        cvol_ranks, cvol_top = _top3_rank_map(top_flow_df, "call_volume")
                        pvol_ranks, pvol_top = _top3_rank_map(top_flow_df, "put_volume")
                        coi_ranks, coi_top = _top3_rank_map(top_flow_df, "call_oi")
                        poi_ranks, poi_top = _top3_rank_map(top_flow_df, "put_oi")

                        def _fmt_k(v):
                            v = int(v)
                            if v >= 1_000_000:
                                return f"{v/1_000_000:.1f}M"
                            if v >= 1_000:
                                return f"{v/1_000:.1f}K"
                            return f"{v:,}"

                        def _vol_cell(val, rank, is_call):
                            txt = f"{int(val):,}"
                            if is_call:
                                if rank == 1:
                                    return f'<span style="display:inline-block;padding:2px 7px;border-radius:4px;font-weight:800;background:rgba(0,230,118,0.36);border:1.5px solid #00e676;color:#ffffff;">{txt}</span>'
                                if rank == 2:
                                    return f'<span style="display:inline-block;padding:2px 7px;border-radius:4px;font-weight:700;background:rgba(46,204,113,0.18);border:1px solid rgba(46,204,113,0.68);color:#e6edf3;">{txt}</span>'
                                if rank == 3:
                                    return f'<span style="display:inline-block;padding:2px 7px;border-radius:4px;font-weight:600;background:rgba(46,204,113,0.08);border:1px solid rgba(46,204,113,0.34);color:#b0bac5;">{txt}</span>'
                            else:
                                if rank == 1:
                                    return f'<span style="display:inline-block;padding:2px 7px;border-radius:4px;font-weight:800;background:rgba(255,59,48,0.38);border:1.5px solid #ff3b30;color:#ffffff;">{txt}</span>'
                                if rank == 2:
                                    return f'<span style="display:inline-block;padding:2px 7px;border-radius:4px;font-weight:700;background:rgba(255,77,77,0.18);border:1px solid rgba(255,77,77,0.68);color:#e6edf3;">{txt}</span>'
                                if rank == 3:
                                    return f'<span style="display:inline-block;padding:2px 7px;border-radius:4px;font-weight:600;background:rgba(255,77,77,0.08);border:1px solid rgba(255,77,77,0.34);color:#b0bac5;">{txt}</span>'
                            return f'<span style="color:#8b949e;">{txt}</span>'

                        def _oi_cell(val, rank, is_call):
                            txt = f"{int(val):,}"
                            if is_call:
                                if rank == 1:
                                    return f'<span style="display:inline-block;padding:2px 7px;border-radius:4px;font-weight:700;background:rgba(56,189,248,0.16);border:1.5px solid #38bdf8;color:#e0f2fe;">{txt}</span>'
                                if rank == 2:
                                    return f'<span style="display:inline-block;padding:2px 7px;border-radius:4px;font-weight:600;border:1px solid rgba(56,189,248,0.55);color:#bae6fd;">{txt}</span>'
                                if rank == 3:
                                    return f'<span style="display:inline-block;padding:2px 7px;border-radius:4px;border:1px solid rgba(56,189,248,0.28);color:#94a3b8;">{txt}</span>'
                            else:
                                if rank == 1:
                                    return f'<span style="display:inline-block;padding:2px 7px;border-radius:4px;font-weight:700;background:rgba(251,191,36,0.16);border:1.5px solid #fbbf24;color:#fef3c7;">{txt}</span>'
                                if rank == 2:
                                    return f'<span style="display:inline-block;padding:2px 7px;border-radius:4px;font-weight:600;border:1px solid rgba(251,191,36,0.55);color:#fde68a;">{txt}</span>'
                                if rank == 3:
                                    return f'<span style="display:inline-block;padding:2px 7px;border-radius:4px;border:1px solid rgba(251,191,36,0.28);color:#94a3b8;">{txt}</span>'
                            return f'<span style="color:#8b949e;">{txt}</span>'

                        def _chips_row(df_top, col_name, styles):
                            chips = []
                            for r_i, (_, row_t) in enumerate(df_top.iterrows()):
                                st_css = styles[min(r_i, len(styles) - 1)]
                                chips.append(f'<span style="padding:2px 7px;border-radius:4px;font-size:11.5px;{st_css}">${float(row_t["strike"]):g} ({_fmt_k(row_t[col_name])})</span>')
                            return " ".join(chips) if chips else '<span style="color:#8b949e;">N/D</span>'

                        call_vol_chips = _chips_row(cvol_top, "call_volume", [
                            "font-weight:800;background:rgba(0,230,118,0.36);border:1.5px solid #00e676;color:#ffffff;",
                            "font-weight:700;background:rgba(46,204,113,0.18);border:1px solid rgba(46,204,113,0.65);color:#e6edf3;",
                            "font-weight:600;background:rgba(46,204,113,0.08);border:1px solid rgba(46,204,113,0.32);color:#9da7b3;",
                        ])
                        put_vol_chips = _chips_row(pvol_top, "put_volume", [
                            "font-weight:800;background:rgba(255,59,48,0.38);border:1.5px solid #ff3b30;color:#ffffff;",
                            "font-weight:700;background:rgba(255,77,77,0.18);border:1px solid rgba(255,77,77,0.65);color:#e6edf3;",
                            "font-weight:600;background:rgba(255,77,77,0.08);border:1px solid rgba(255,77,77,0.32);color:#9da7b3;",
                        ])
                        call_oi_chips = _chips_row(coi_top, "call_oi", [
                            "font-weight:700;background:rgba(56,189,248,0.16);border:1.5px solid #38bdf8;color:#e0f2fe;",
                            "font-weight:600;border:1px solid rgba(56,189,248,0.55);color:#bae6fd;",
                            "border:1px solid rgba(56,189,248,0.28);color:#94a3b8;",
                        ])
                        put_oi_chips = _chips_row(poi_top, "put_oi", [
                            "font-weight:700;background:rgba(251,191,36,0.16);border:1.5px solid #fbbf24;color:#fef3c7;",
                            "font-weight:600;border:1px solid rgba(251,191,36,0.55);color:#fde68a;",
                            "border:1px solid rgba(251,191,36,0.28);color:#94a3b8;",
                        ])

                        summary_strip_html = (
                            '<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-bottom:8px;">'
                            '<div style="background:#161b22;border:1px solid #30363d;border-left:4px solid #00e676;border-radius:8px;padding:7px 10px;display:flex;flex-direction:column;gap:5px;">'
                            f'<div style="display:flex;align-items:center;flex-wrap:wrap;gap:5px;"><span style="color:#00e676;font-size:11.5px;font-weight:800;">🟢 CALL VOL:</span>{call_vol_chips}</div>'
                            f'<div style="display:flex;align-items:center;flex-wrap:wrap;gap:5px;"><span style="color:#38bdf8;font-size:11.5px;font-weight:700;">🏛️ CALL OI:</span>{call_oi_chips}</div>'
                            '</div>'
                            '<div style="background:#161b22;border:1px solid #30363d;border-left:4px solid #ff3b30;border-radius:8px;padding:7px 10px;display:flex;flex-direction:column;gap:5px;">'
                            f'<div style="display:flex;align-items:center;flex-wrap:wrap;gap:5px;"><span style="color:#ff4d4d;font-size:11.5px;font-weight:800;">🔴 PUT VOL:</span>{put_vol_chips}</div>'
                            f'<div style="display:flex;align-items:center;flex-wrap:wrap;gap:5px;"><span style="color:#fbbf24;font-size:11.5px;font-weight:700;">🏛️ PUT OI:</span>{put_oi_chips}</div>'
                            '</div></div>'
                        )
                        st.markdown(summary_strip_html, unsafe_allow_html=True)

                        lf_rows_html = ""
                        for idx_f, rf in top_flow_df.iterrows():
                            cr = cvol_ranks.get(idx_f, 0)
                            pr = pvol_ranks.get(idx_f, 0)
                            coir = coi_ranks.get(idx_f, 0)
                            poir = poi_ranks.get(idx_f, 0)
                            battle_ic = ' <span title="Zona de batalla: Top 3 en Call Vol y Put Vol">⚔️</span>' if (cr > 0 and pr > 0) else ""
                            cg_v = float(rf["call_gex"])
                            pg_v = float(rf["put_gex"])
                            ng_v = float(rf["net_gex"])
                            ng_clr = "#2ecc71" if ng_v > 0 else ("#ff4d4d" if ng_v < 0 else "#8b949e")
                            cg_txt = f"+{format_millions(cg_v, 'USD')}" if cg_v > 0 else format_millions(cg_v, "USD")
                            ng_txt = f"+{format_millions(ng_v, 'USD')}" if ng_v > 0 else format_millions(ng_v, "USD")
                            lf_rows_html += (
                                f'<tr style="border-bottom:1px solid #21262d;">'
                                f'<td style="padding:6px 8px;text-align:left;font-weight:800;color:#ffffff;white-space:nowrap;">${float(rf["strike"]):g}{battle_ic}</td>'
                                f'<td style="padding:6px 8px;text-align:right;white-space:nowrap;">{_vol_cell(rf["call_volume"], cr, True)}</td>'
                                f'<td style="padding:6px 8px;text-align:right;white-space:nowrap;">{_vol_cell(rf["put_volume"], pr, False)}</td>'
                                f'<td style="padding:6px 8px;text-align:right;white-space:nowrap;">{_oi_cell(rf["call_oi"], coir, True)}</td>'
                                f'<td style="padding:6px 8px;text-align:right;white-space:nowrap;">{_oi_cell(rf["put_oi"], poir, False)}</td>'
                                f'<td style="padding:6px 8px;text-align:right;color:#2ecc71;white-space:nowrap;">{cg_txt}</td>'
                                f'<td style="padding:6px 8px;text-align:right;color:#ff4d4d;white-space:nowrap;">{format_millions(pg_v, "USD")}</td>'
                                f'<td style="padding:6px 8px;text-align:right;font-weight:700;color:{ng_clr};white-space:nowrap;">{ng_txt}</td>'
                                f'</tr>'
                            )

                        lf_tbl_html = (
                            '<div style="background:#0d1117;border:1px solid #30363d;border-radius:8px;overflow:hidden;margin-bottom:6px;">'
                            '<table style="width:100%;border-collapse:collapse;font-size:12.5px;font-family:\'Inter\',sans-serif;">'
                            '<thead><tr style="background:#161b22;border-bottom:1px solid #30363d;color:#8b949e;">'
                            '<th style="padding:7px 8px;text-align:left;">Strike</th>'
                            '<th style="padding:7px 8px;text-align:right;">Call Vol</th>'
                            '<th style="padding:7px 8px;text-align:right;">Put Vol</th>'
                            '<th style="padding:7px 8px;text-align:right;">Call OI</th>'
                            '<th style="padding:7px 8px;text-align:right;">Put OI</th>'
                            '<th style="padding:7px 8px;text-align:right;">Call GEX</th>'
                            '<th style="padding:7px 8px;text-align:right;">Put GEX</th>'
                            '<th style="padding:7px 8px;text-align:right;">Net GEX</th>'
                            '</tr></thead>'
                            f'<tbody>{lf_rows_html}</tbody>'
                            '</table></div>'
                        )
                        st.markdown(lf_tbl_html, unsafe_allow_html=True)
                        st.caption("💡 **Mapa de intensidad (fuerte → medio → suave):** 🟢 Verde = Top 3 Call Vol hoy · 🔴 Rojo = Top 3 Put Vol hoy · 🔵 Cian = Top 3 Call OI · 🟡 Ámbar = Top 3 Put OI · **⚔️ = Zona de batalla** (strike en Top 3 de Calls y Puts a la vez).")

                        # Lectura automática de 1 línea para Top Strikes Activos (ponderada cerca del Spot ±10% para evitar ruido de contratos lejanos)
                        _ts_spot = float(res["Spot Price"])
                        _ts_near = top_flow_df[(top_flow_df["strike"] >= _ts_spot * 0.90) & (top_flow_df["strike"] <= _ts_spot * 1.10)]
                        if _ts_near.empty:
                            _ts_near = top_flow_df
                        _ts_c_near = _ts_near[_ts_near["call_volume"] > 0].sort_values("call_volume", ascending=False).head(2)
                        _ts_p_near = _ts_near[_ts_near["put_volume"] > 0].sort_values("put_volume", ascending=False).head(2)
                        if _ts_c_near.empty:
                            _ts_c_near = cvol_top.head(2)
                        if _ts_p_near.empty:
                            _ts_p_near = pvol_top.head(2)
                        _ts_c_parts = [f"<b>${float(r_['strike']):g}</b> ({_fmt_k(r_['call_volume'])})" for _, r_ in _ts_c_near.iterrows()]
                        _ts_p_parts = [f"<b>${float(r_['strike']):g}</b> ({_fmt_k(r_['put_volume'])})" for _, r_ in _ts_p_near.iterrows()]
                        _ts_c_txt = ", ".join(_ts_c_parts) if _ts_c_parts else "N/D"
                        _ts_p_txt = ", ".join(_ts_p_parts) if _ts_p_parts else "N/D"
                        _ts_pos = _ts_near[_ts_near["net_gex"] > 0]
                        _ts_neg = _ts_near[_ts_near["net_gex"] < 0]
                        if _ts_pos.empty:
                            _ts_pos = top_flow_df[top_flow_df["net_gex"] > 0]
                        if _ts_neg.empty:
                            _ts_neg = top_flow_df[top_flow_df["net_gex"] < 0]
                        _ts_gex_bits = []
                        if not _ts_pos.empty:
                            _pos_near = _ts_pos.iloc[(_ts_pos["strike"] - _ts_spot).abs().argsort()[:1]].iloc[0]
                            _ts_gex_bits.append(f"Soporte/Imán Net GEX+: <b>${float(_pos_near['strike']):g}</b> (+{format_millions(float(_pos_near['net_gex']), 'USD')})")
                        if not _ts_neg.empty:
                            _neg_max = _ts_neg.loc[_ts_neg["net_gex"].idxmin()]
                            _ts_gex_bits.append(f"Foco Net GEX-: <b>${float(_neg_max['strike']):g}</b> ({format_millions(float(_neg_max['net_gex']), 'USD')})")
                        _ts_cv_sum = float(_ts_near["call_volume"].sum())
                        _ts_pv_sum = float(_ts_near["put_volume"].sum())
                        _ts_ng_sum = float(_ts_near["net_gex"].sum())
                        if _ts_cv_sum > _ts_pv_sum * 1.15 and _ts_ng_sum >= 0:
                            _ts_acc = "#2ecc71"
                        elif _ts_pv_sum > _ts_cv_sum * 1.15 and _ts_ng_sum < 0:
                            _ts_acc = "#ff4d4d"
                        else:
                            _ts_acc = "#f0b90b"
                        _ts_gex_tail = (" · " + " · ".join(_ts_gex_bits)) if _ts_gex_bits else ""
                        _ts_c1 = f"${float(_ts_c_near.iloc[0]['strike']):g}" if not _ts_c_near.empty else "el muro Call"
                        _ts_p1 = f"${float(_ts_p_near.iloc[0]['strike']):g}" if not _ts_p_near.empty else "el muro Put"
                        _ts_guide = _help_folder_html(
                            f"Aquí ves <b>todos los vencimientos juntos en vivo</b> concentrados cerca del precio (±10%). "
                            f"Las cajitas verdes muestran dónde están entrando más Calls (<b>{_ts_c1}</b>), las rojas dónde entran más Puts (<b>{_ts_p1}</b>) y <b>⚔️</b> marca una zona de batalla donde chocan ambos bandos.",
                            f"Si el precio se mantiene arriba de <b>{_ts_p1}</b> y rompe con fuerza la zona Call en <b>{_ts_c1}</b> (mejor si el Net GEX ahí es verde), los compradores toman el control.",
                            f"Si el precio falla debajo de <b>{_ts_p1}</b> y toda la columna <b>Net GEX</b> está en rojo (negativo), la presión bajista acelera rápido y conviene proteger o buscar cortos tras rechazo.",
                            "No te fíes solo de una cajita verde o roja gigante en Volume sin mirar si ese strike está muy lejos del precio o si su Net GEX sigue en rojo fuerte. Siempre revisa quién domina el strike más cercano al precio.",
                        )
                        st.markdown(
                            _reading_bar(
                                "📌 Lectura Top Strikes (±10%)",
                                f"🟢 Call Vol fuerte cerca del precio en {_ts_c_txt} vs 🔴 Put Vol en {_ts_p_txt}{_ts_gex_tail}.",
                                _ts_acc,
                                _ts_guide,
                            ),
                            unsafe_allow_html=True,
                        )

            # Fila 4.85: Panel 3 · PANEL TÁCTICO INTRADÍA (VEX, CHEX, Pin Risk & Expected Move)
            st.markdown("<h2 class='custom-header'>3 · PANEL TÁCTICO INTRADÍA (VEX, CHEX, Pin Risk & Expected Move)</h2>", unsafe_allow_html=True)
            tac = calculate_tactical_metrics(df_gex, df_raw, res["Spot Price"], live_flow=live_flow)

            net_vex_val = tac["net_vex"]
            net_chex_val = tac["net_chex"]
            pin_st = tac["pin_strike"]
            pin_sc = tac["pin_score"]
            pin_lbl = tac["pin_label"]
            c_wall = tac["call_wall"]
            p_wall = tac["put_wall"]
            em_1d = tac["em_1d"]
            em_1d_pct = tac["em_1d_pct"]
            em_low = tac["em_low_1d"]
            em_high = tac["em_high_1d"]
            atm_iv_pct = tac["atm_iv"] * 100.0
            spot_now = res["Spot Price"]
            tot_gex_now = res["Total Net GEX"]
            f_dir_now = str(lf_summary.get("flow_direction", "no_flow")).lower()

            # Rastreador de tendencia de IV ATM y Spot en vivo (por ticker y vencimientos en la sesión)
            iv_hist_key = f"{ticker}|{'_'.join(map(str, selected_expirations))}"
            if "iv_history_map" not in st.session_state:
                st.session_state.iv_history_map = {}
            iv_hist = st.session_state.iv_history_map.get(iv_hist_key, [])
            cur_ts_lbl = st.session_state.get("last_updated_str") or now_ca_str()
            if not iv_hist or iv_hist[-1]["ts"] != cur_ts_lbl:
                iv_hist.append({"ts": cur_ts_lbl, "iv": round(atm_iv_pct, 2), "spot": round(spot_now, 4)})
                iv_hist = iv_hist[-20:]
                st.session_state.iv_history_map[iv_hist_key] = iv_hist

            iv_base = iv_hist[0]["iv"]
            spot_base = float(iv_hist[0].get("spot", spot_now) or spot_now)
            if len(iv_hist) >= 2:
                iv_prev = iv_hist[-2]["iv"]
                iv_diff_prev = atm_iv_pct - iv_prev
                iv_diff_base = atm_iv_pct - iv_base
                iv_ref_diff = iv_diff_prev if abs(iv_diff_prev) >= 0.1 else iv_diff_base
                if iv_ref_diff >= 0.15:
                    iv_state = "up"
                    iv_badge_txt = f"▲ +{iv_ref_diff:.1f}% SUBIENDO"
                    iv_badge_fg = "#ff4d4d"
                    iv_badge_bg = "rgba(255,77,77,0.18)"
                elif iv_ref_diff <= -0.15:
                    iv_state = "down"
                    iv_badge_txt = f"▼ {iv_ref_diff:.1f}% BAJANDO"
                    iv_badge_fg = "#2ecc71"
                    iv_badge_bg = "rgba(46,204,113,0.18)"
                else:
                    iv_state = "flat"
                    iv_badge_txt = f"● ESTABLE ({iv_ref_diff:+.1f}%)"
                    iv_badge_fg = "#8b949e"
                    iv_badge_bg = "rgba(139,148,158,0.18)"
                iv_meta_extra = f" · Base: <b>{iv_base:.1f}%</b>"

                spot_prev = float(iv_hist[-2].get("spot", spot_now) or spot_now)
                spot_pct_prev = ((spot_now - spot_prev) / spot_prev * 100.0) if spot_prev > 0 else 0.0
                spot_pct_base = ((spot_now - spot_base) / spot_base * 100.0) if spot_base > 0 else 0.0
                spot_ref_pct = spot_pct_prev if abs(spot_pct_prev) >= 0.08 else spot_pct_base
                if spot_ref_pct >= 0.08:
                    spot_state = "up"
                elif spot_ref_pct <= -0.08:
                    spot_state = "down"
                else:
                    spot_state = "flat"
            else:
                iv_state = "base"
                iv_badge_txt = "● BASE"
                iv_badge_fg = "#8b949e"
                iv_badge_bg = "rgba(139,148,158,0.18)"
                iv_meta_extra = " · Refresca para tendencia"
                spot_state = "base"
                spot_ref_pct = 0.0

            vex_color = "#2ecc71" if net_vex_val >= 0 else "#ff4d4d"
            vex_border_color = vex_color
            vex_pill_txt = "EN ESPERA"
            vex_pill_fg = "#8b949e"
            vex_pill_bg = "rgba(139,148,158,0.18)"
            if net_vex_val < 0:
                if iv_state == "up":
                    vex_sub = "VEX negativo + IV subiendo → Aceleración bajista ACTIVA"
                    vex_sub_color = "#ff4d4d"
                    vex_pill_txt = "ACTIVA"
                    vex_pill_fg = "#ff4d4d"
                    vex_pill_bg = "rgba(255,77,77,0.20)"
                elif iv_state == "down":
                    vex_sub = "IV bajando → Presión Vanna cediendo (posible freno/rebote)"
                    vex_sub_color = "#2ecc71"
                    vex_border_color = "#2ecc71"
                    vex_pill_txt = "CEDIENDO"
                    vex_pill_fg = "#2ecc71"
                    vex_pill_bg = "rgba(46,204,113,0.18)"
                else:
                    vex_sub = "Si IV sube → Acelera ventas (Bajista)"
                    vex_sub_color = "#c9d1d9"
            else:
                if iv_state == "down":
                    vex_sub = "VEX positivo + IV bajando → Empuje alcista ACTIVO"
                    vex_sub_color = "#2ecc71"
                    vex_pill_txt = "ACTIVO"
                    vex_pill_fg = "#2ecc71"
                    vex_pill_bg = "rgba(46,204,113,0.18)"
                elif iv_state == "up":
                    vex_sub = "IV subiendo → Empuje Vanna frenado / cautela"
                    vex_sub_color = "#ffcc00"
                    vex_border_color = "#ffcc00"
                    vex_pill_txt = "FRENADO"
                    vex_pill_fg = "#ffcc00"
                    vex_pill_bg = "rgba(255,204,0,0.18)"
                else:
                    vex_sub = "Si IV baja → Dealers compran (Alcista)"
                    vex_sub_color = "#c9d1d9"

            chex_color = "#2ecc71" if net_chex_val >= 0 else "#ff4d4d"
            chex_sub = "Paso del tiempo → Empuje alcista" if net_chex_val >= 0 else "Paso del tiempo → Presión bajista"
            pin_color = "#ffcc00" if pin_sc >= 65 else ("#2ecc71" if pin_sc >= 40 else "#8b949e")

            t_col1, t_col2, t_col3, t_col4 = st.columns(4)
            with t_col1:
                st.markdown(
                    f'<div style="background:#161b22;border:1px solid #30363d;border-left:4px solid {vex_border_color};border-radius:8px;padding:12px 16px;">'
                    f'<div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">'
                    f'<span style="color:#8b949e;font-size:12px;">VEX Neto (Vanna Exposure)</span>'
                    f'<span style="background:{vex_pill_bg};color:{vex_pill_fg};font-size:10px;font-weight:700;padding:2px 6px;border-radius:4px;">{vex_pill_txt}</span>'
                    f'</div>'
                    f'<p style="color:{vex_color};margin:4px 0 2px 0;font-size:22px;font-weight:800;">{format_millions(net_vex_val, engine_mode)}</p>'
                    f'<p style="color:{vex_sub_color};margin:0;font-size:11px;">{vex_sub}</p>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            with t_col2:
                st.markdown(
                    f'<div style="background:#161b22;border:1px solid #30363d;border-left:4px solid {chex_color};border-radius:8px;padding:12px 16px;">'
                    f'<p style="color:#8b949e;margin:0;font-size:12px;">CHEX Neto (Charm / Día)</p>'
                    f'<p style="color:{chex_color};margin:4px 0 2px 0;font-size:22px;font-weight:800;">{format_millions(net_chex_val, engine_mode)}</p>'
                    f'<p style="color:#c9d1d9;margin:0;font-size:11px;">{chex_sub}</p>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            with t_col3:
                mp_val = float(tac.get("max_pain", 0.0) or 0.0)
                mp_txt = f" | MP: <b>${mp_val:g}</b>" if mp_val > 0 else ""
                st.markdown(
                    f'<div style="background:#161b22;border:1px solid #30363d;border-left:4px solid {pin_color};border-radius:8px;padding:12px 16px;">'
                    f'<p style="color:#8b949e;margin:0;font-size:12px;">Flow Levels & Pin Risk</p>'
                    f'<p style="color:#ffffff;margin:4px 0 2px 0;font-size:22px;font-weight:800;">Pin ${pin_st:g} <span style="font-size:13px;color:{pin_color};">({pin_sc:.0f}/100 {pin_lbl})</span></p>'
                    f'<p style="color:#c9d1d9;margin:0;font-size:11px;">Piso (Put): <b>${p_wall:g}</b> | Techo (Call): <b>${c_wall:g}</b>{mp_txt}</p>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            with t_col4:
                st.markdown(
                    f'<div style="background:#161b22;border:1px solid #30363d;border-left:4px solid #348feb;border-radius:8px;padding:12px 16px;">'
                    f'<div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">'
                    f'<span style="color:#8b949e;font-size:12px;">Expected Move · <b style="color:#ffffff;">IV {atm_iv_pct:.1f}%</b></span>'
                    f'<span style="background:{iv_badge_bg};color:{iv_badge_fg};font-size:10px;font-weight:700;padding:2px 6px;border-radius:4px;">{iv_badge_txt}</span>'
                    f'</div>'
                    f'<p style="color:#ffffff;margin:4px 0 2px 0;font-size:22px;font-weight:800;">±${em_1d:.2f} <span style="font-size:13px;color:#348feb;">(±{em_1d_pct:.1f}%)</span></p>'
                    f'<p style="color:#c9d1d9;margin:0;font-size:11px;">Rango: <b>${em_low:.2f}</b> ◄──► <b>${em_high:.2f}</b>{iv_meta_extra}</p>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

            # Cinta Macro del Mercado (justo arriba de Contexto Institucional — caché 5 min)
            macro_data = cached_macro_climate(api_key)
            m_vix = float(macro_data.get("vix", 0.0) or 0.0)
            m_vix_chg = float(macro_data.get("vix_chg", 0.0) or 0.0)
            m_vvix = float(macro_data.get("vvix", 0.0) or 0.0)
            m_move = float(macro_data.get("move", 0.0) or 0.0)
            m_move_chg = float(macro_data.get("move_chg", 0.0) or 0.0)
            m_idx = macro_data.get("indices_gex") or {}

            if m_vix > 0 or m_vvix > 0 or m_move > 0 or m_idx:
                macro_parts = []
                if m_vix > 0:
                    vc = "#ff4d4d" if m_vix >= 22 else ("#ffcc00" if m_vix >= 18 else "#2ecc71")
                    macro_parts.append(f'<span style="color:#c9d1d9;">VIX <b style="color:{vc};">{m_vix:.2f}</b> <span style="color:#8b949e;">({m_vix_chg:+.1f}%)</span></span>')
                if m_vvix > 0:
                    vvc = "#ff4d4d" if m_vvix >= 110 else ("#ffcc00" if m_vvix >= 95 else "#c9d1d9")
                    macro_parts.append(f'<span style="color:#c9d1d9;">VVIX <b style="color:{vvc};">{m_vvix:.1f}</b></span>')
                if m_move > 0:
                    mc = "#ff4d4d" if m_move >= 105 else ("#ffcc00" if m_move >= 95 else "#c9d1d9")
                    macro_parts.append(f'<span style="color:#c9d1d9;">MOVE <b style="color:{mc};">{m_move:.1f}</b> <span style="color:#8b949e;">({m_move_chg:+.1f}%)</span></span>')
                if m_idx:
                    idx_txts = []
                    for sym_i in ("SPY", "QQQ", "IWM"):
                        if sym_i in m_idx:
                            sgn = "+" if m_idx[sym_i] >= 0 else "−"
                            iclr = "#2ecc71" if m_idx[sym_i] >= 0 else "#ff4d4d"
                            idx_txts.append(f'<b style="color:{iclr};">{sym_i} {sgn}</b>')
                    if idx_txts:
                        macro_parts.append(" · ".join(idx_txts))

                neg_cnt = sum(1 for v in m_idx.values() if v < 0)
                pos_cnt = sum(1 for v in m_idx.values() if v >= 0)
                if m_vix >= 22 or (m_move >= 105 and neg_cnt >= 2) or (neg_cnt == 3 and m_vix >= 18):
                    m_clr, m_lbl = "#ff4d4d", "⛈️ CLIMA TENSO (RIESGO)"
                elif m_vix >= 18 or m_vvix >= 100 or (neg_cnt > pos_cnt):
                    m_clr, m_lbl = "#ffcc00", "🌤️ CLIMA MIXTO"
                else:
                    m_clr, m_lbl = "#2ecc71", "☀️ CLIMA ESTABLE"

                macro_sep = '<span style="color:#30363d;margin:0 8px;">|</span>'
                st.markdown(
                    f'<div style="background:#161b22;border:1px solid #30363d;border-left:4px solid {m_clr};border-radius:8px;padding:7px 14px;margin-top:10px;margin-bottom:8px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;font-size:12.5px;">'
                    f'<div style="display:flex;align-items:center;flex-wrap:wrap;gap:2px;">'
                    f'<span style="color:#ffffff;font-weight:800;margin-right:10px;">🌍 MACRO</span>'
                    f'{macro_sep.join(macro_parts)}'
                    f'</div>'
                    f'<span style="background:rgba(255,255,255,0.06);border:1px solid {m_clr};color:{m_clr};font-size:11px;font-weight:800;padding:2px 8px;border-radius:5px;white-space:nowrap;">{m_lbl}</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

            # Contexto Institucional en Vivo (6 filtros separados en 3x2 — lee directo de la misma descarga FlashAlpha)
            hv_ctx = cached_hv_and_gap_context(ticker)
            hv_20d = float(hv_ctx.get("hv_20d", 0.0) or 0.0)
            prev_close_val = float(hv_ctx.get("prev_close", 0.0) or 0.0)
            today_open_val = float(hv_ctx.get("today_open", 0.0) or 0.0)

            # 1) IV Skew (OTM)
            c_otm_iv = float(tac.get("call_otm_iv_pct", atm_iv_pct))
            p_otm_iv = float(tac.get("put_otm_iv_pct", atm_iv_pct))
            skew_diff = float(tac.get("iv_skew_pct", c_otm_iv - p_otm_iv))
            if skew_diff >= 2.0:
                sk_pill, sk_clr = "CALL SKEW", "#2ecc71"
                sk_val = f"Calls +{skew_diff:.1f}% vs Puts"
                sk_sub = f"Call OTM {c_otm_iv:.1f}% vs Put OTM {p_otm_iv:.1f}% · FOMO alcista"
            elif skew_diff <= -2.0:
                sk_pill, sk_clr = "PUT SKEW", "#ff4d4d"
                sk_val = f"Puts +{abs(skew_diff):.1f}% vs Calls"
                sk_sub = f"Put OTM {p_otm_iv:.1f}% vs Call OTM {c_otm_iv:.1f}% · Miedo / cobertura"
            else:
                sk_pill, sk_clr = "NEUTRO", "#8b949e"
                sk_val = f"Dif. {skew_diff:+.1f}% (OTM)"
                sk_sub = f"Call {c_otm_iv:.1f}% vs Put {p_otm_iv:.1f}% · Sin sesgo extremo"

            # 2) IV vs HV 20d (+ VRP en puntos y riesgo vol-of-vol)
            if hv_20d > 1.0:
                iv_hv_ratio = atm_iv_pct / hv_20d
                vrp_pts = atm_iv_pct - hv_20d
                if vrp_pts <= -10.0:
                    ih_pill, ih_clr = "VRP RIESGO", "#ff8c00"
                    ih_sub = f"Ratio {iv_hv_ratio:.2f}x · IV muy barata vs volatilidad real (riesgo vol-of-vol)"
                elif iv_hv_ratio >= 1.15:
                    ih_pill, ih_clr = "CARAS", "#ff4d4d"
                    ih_sub = f"Ratio {iv_hv_ratio:.2f}x · Cuidado con IV crush al comprar"
                elif iv_hv_ratio <= 0.90:
                    ih_pill, ih_clr = "BARATAS", "#2ecc71"
                    ih_sub = f"Ratio {iv_hv_ratio:.2f}x · Buena relación para ruptura"
                else:
                    ih_pill, ih_clr = "JUSTAS", "#ffcc00"
                    ih_sub = f"Ratio {iv_hv_ratio:.2f}x · Prima en valor justo"
                ih_val = f"IV {atm_iv_pct:.1f}% vs HV {hv_20d:.1f}% ({vrp_pts:+.1f} pts)"
            else:
                ih_pill, ih_clr = "N/D", "#8b949e"
                ih_val = f"IV {atm_iv_pct:.1f}% (sin HV)"
                ih_sub = "Historial diario insuficiente para HV 20d"

            # 3) Proximidad & Cruce del Gamma Flip
            g_flip_val = float(res.get("Gamma Flip") or res.get("Zero GEX (Balance)") or 0.0)
            if g_flip_val > 0 and spot_now > 0:
                dist_flip = ((spot_now - g_flip_val) / g_flip_val) * 100.0
                sp_prev_f = float(iv_hist[-2].get("spot", spot_now)) if len(iv_hist) >= 2 else spot_now
                if len(iv_hist) >= 2 and sp_prev_f < g_flip_val <= spot_now:
                    fl_pill, fl_clr = "CRUCE ▲", "#2ecc71"
                    fl_sub = "Spot acaba de cruzar arriba → pasa a Gamma+"
                elif len(iv_hist) >= 2 and sp_prev_f > g_flip_val >= spot_now:
                    fl_pill, fl_clr = "CRUCE ▼", "#ff4d4d"
                    fl_sub = "Spot perdió el Flip → pasa a Gamma− acelerada"
                elif abs(dist_flip) <= 0.6:
                    fl_pill, fl_clr = "EN ZONA", "#ffcc00"
                    fl_sub = f"A solo {abs(dist_flip):.2f}% del Flip · Pivote de régimen"
                elif spot_now > g_flip_val:
                    fl_pill, fl_clr = "ARRIBA (+)", "#2ecc71"
                    fl_sub = "Arriba del Flip · Gamma+ amortiguada"
                else:
                    fl_pill, fl_clr = "BAJO FLIP", "#ff4d4d"
                    fl_sub = "Debajo del Flip · Gamma− movimientos rápidos"
                fl_val = f"${g_flip_val:.2f} ({dist_flip:+.2f}%)"
            else:
                fl_pill, fl_clr = "N/D", "#8b949e"
                fl_val = "Sin Gamma Flip"
                fl_sub = "No hay cruce de Gamma en el rango actual"

            # 4) Gap de Apertura & % de Expected Move usado
            if prev_close_val > 0 and em_1d > 0:
                day_move_abs = abs(spot_now - prev_close_val)
                em_used = (day_move_abs / em_1d) * 100.0
                gap_ref = today_open_val if today_open_val > 0 else spot_now
                gap_pct = ((gap_ref - prev_close_val) / prev_close_val) * 100.0
                outside_walls = (c_wall > 0 and spot_now > c_wall) or (p_wall > 0 and spot_now < p_wall)
                if outside_walls:
                    em_pill, em_clr = "UNPIN", "#ff8c00"
                    em_sub = "Spot fuera de muros · Posible re-hedge fuerte"
                elif em_used >= 75.0:
                    em_pill, em_clr = "EXTENDIDO", "#ffcc00"
                    em_sub = "Gran parte del rango diario ya recorrido · No perseguir"
                else:
                    em_pill, em_clr = "EN RANGO", "#2ecc71"
                    em_sub = "Aún queda recorrido disponible dentro del Expected Move"
                em_val = f"{em_used:.0f}% EM usado · Gap {gap_pct:+.1f}%"
            else:
                em_pill, em_clr = "N/D", "#8b949e"
                em_val = "Sin cierre previo"
                em_sub = f"Expected Move diario: ±${em_1d:.2f}"

            # 5) Semáforo de Liquidez de Opciones (±10% del Spot)
            n_oi = int(tac.get("near_oi_10", 0) or 0)
            n_vol = int(tac.get("near_vol_10", 0) or 0)
            oi_str = f"{n_oi/1000:.1f}K" if n_oi >= 1000 else f"{n_oi:,}"
            vol_str = f"{n_vol/1000:.1f}K" if n_vol >= 1000 else f"{n_vol:,}"
            if n_oi >= 15000 or n_vol >= 5000:
                lq_pill, lq_clr = "ALTA", "#2ecc71"
                lq_sub = "Cadena líquida · Muros GEX/VEX muy confiables"
            elif n_oi >= 2500 or n_vol >= 800:
                lq_pill, lq_clr = "MEDIA", "#ffcc00"
                lq_sub = "Liquidez moderada · Confirma muros con velas"
            else:
                lq_pill, lq_clr = "BAJA", "#ff4d4d"
                lq_sub = "Pocas opciones abiertas · Muros débiles, opera con velas"
            lq_val = f"{oi_str} OI · {vol_str} Vol"

            # 6) Detector de Trampas / Absorción en Muro (Put Wall & Call Wall)
            d_pwall = ((spot_now - p_wall) / spot_now * 100.0) if (spot_now > 0 and p_wall > 0) else 99.0
            d_cwall = ((c_wall - spot_now) / spot_now * 100.0) if (spot_now > 0 and c_wall > 0) else 99.0
            at_pwall = p_wall > 0 and (abs(d_pwall) <= 0.8 or spot_now <= p_wall * 1.005)
            at_cwall = c_wall > 0 and (abs(d_cwall) <= 0.8 or spot_now >= c_wall * 0.995)
            if at_pwall and iv_state == "down":
                wt_pill, wt_clr = "ABSORCIÓN PUT", "#2ecc71"
                wt_val = f"Toca Put Wall (${p_wall:g})"
                wt_sub = "IV bajando en soporte → posible trampa short / rebote"
            elif at_pwall and iv_state == "up":
                wt_pill, wt_clr = "PRESIÓN PUT", "#ff4d4d"
                wt_val = f"Presiona Put Wall (${p_wall:g})"
                wt_sub = "IV subiendo en soporte → riesgo de ruptura bajista"
            elif at_cwall and iv_state in ("down", "flat") and tot_gex_now >= 0:
                wt_pill, wt_clr = "RECHAZO CALL", "#ffcc00"
                wt_val = f"Toca Call Wall (${c_wall:g})"
                wt_sub = "Techo en Gamma+ con IV plana/baja → posible trampa long"
            elif at_cwall and iv_state == "up":
                wt_pill, wt_clr = "PRESIÓN CALL", "#2ecc71"
                wt_val = f"Presiona Call Wall (${c_wall:g})"
                wt_sub = "IV subiendo en techo → posible ruptura / Call Squeeze"
            elif at_pwall or at_cwall:
                wt_pill, wt_clr = "EN MURO", "#ffcc00"
                w_lbl = f"Put Wall ${p_wall:g}" if at_pwall else f"Call Wall ${c_wall:g}"
                wt_val = f"Pegado a {w_lbl}"
                wt_sub = "Refresca en vivo para confirmar si absorbe o rompe"
            else:
                wt_pill, wt_clr = "SIN TRAMPA", "#8b949e"
                wt_val = f"Put ${p_wall:g} · Call ${c_wall:g}"
                wt_sub = f"Put {-d_pwall:+.1f}% · Call {d_cwall:+.1f}% · Libre de muros"

            def _inst_cell(icon_title, pill, clr, val_txt, sub_txt, border_right=True):
                br = "border-right:1px solid #21262d;" if border_right else ""
                val_c = "#e6edf3" if clr == "#8b949e" else clr
                return (
                    f'<div style="padding:8px 11px;{br}min-width:0;">'
                    f'<div style="display:flex;justify-content:space-between;align-items:center;gap:4px;margin-bottom:2px;">'
                    f'<span style="color:#8b949e;font-size:11px;font-weight:600;">{icon_title}</span>'
                    f'<span style="background:rgba(255,255,255,0.06);border:1px solid {clr};color:{clr};font-size:10px;font-weight:700;padding:1px 6px;border-radius:4px;white-space:nowrap;">{pill}</span>'
                    f'</div>'
                    f'<div style="color:{val_c};font-size:13.5px;font-weight:800;line-height:1.25;">{val_txt}</div>'
                    f'<div style="color:#9da7b3;font-size:11px;line-height:1.25;margin-top:2px;">{sub_txt}</div>'
                    f'</div>'
                )

            # Max Pain + Curva IV (Term Structure: Contango vs Backwardation) en el encabezado azul
            mp_hdr_val = float(tac.get("max_pain", 0.0) or 0.0)
            mp_hdr_html = (
                f'<span style="color:#c9d1d9;font-size:11px;">🎯 Max Pain: <b style="color:#ffcc00;">${mp_hdr_val:g}</b></span>'
                f'<span style="color:#30363d;margin:0 4px;">|</span>'
            ) if mp_hdr_val > 0 else ""

            ts_near = float(tac.get("ts_near_iv", 0.0) or 0.0)
            ts_far = float(tac.get("ts_far_iv", 0.0) or 0.0)
            ts_nd = int(tac.get("ts_near_dte", 0) or 0)
            ts_fd = int(tac.get("ts_far_dte", 0) or 0)
            if ts_near > 1.0 and ts_far > 1.0:
                ts_diff = ts_far - ts_near
                if ts_diff <= -2.0:
                    ts_lbl, ts_pill, ts_clr = f"BACKWARDATION ({ts_diff:+.1f}%)", "RISK", "#ff4d4d"
                elif ts_diff >= 2.0:
                    ts_lbl, ts_pill, ts_clr = f"CONTANGO ({ts_diff:+.1f}%)", "NORMAL", "#2ecc71"
                else:
                    ts_lbl, ts_pill, ts_clr = f"PLANA ({ts_diff:+.1f}%)", "NEUTRO", "#ffcc00"
                ts_header_html = (
                    f'<span style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;font-size:11px;">'
                    f'{mp_hdr_html}'
                    f'<span style="color:#8b949e;">Curva IV ({ts_nd}d: {ts_near:.0f}% vs {ts_fd}d: {ts_far:.0f}%):</span>'
                    f'<b style="color:{ts_clr};">{ts_lbl}</b>'
                    f'<span style="background:rgba(255,255,255,0.06);border:1px solid {ts_clr};color:{ts_clr};font-size:10px;font-weight:700;padding:1px 6px;border-radius:4px;">{ts_pill}</span>'
                    f'</span>'
                )
            else:
                ts_header_html = (
                    f'<span style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;font-size:11px;">'
                    f'{mp_hdr_html}'
                    f'<span style="color:#8b949e;">6 filtros en tiempo real · FlashAlpha</span>'
                    f'</span>'
                )

            inst_grid_html = (
                '<div style="background:#0f141c;border:1.5px solid #348feb;border-radius:8px;overflow:hidden;margin-top:10px;margin-bottom:10px;">'
                '<div style="background:rgba(52,143,235,0.14);border-bottom:1px solid #21262d;padding:5px 12px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;">'
                f'<span style="color:#58a6ff;font-size:11.5px;font-weight:800;letter-spacing:0.3px;">✨ CONTEXTO INSTITUCIONAL EN VIVO ({ticker})</span>'
                f'{ts_header_html}'
                '</div>'
                '<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));border-bottom:1px solid #21262d;">'
                f'{_inst_cell("1. ⚖️ IV Skew (OTM)", sk_pill, sk_clr, sk_val, sk_sub, True)}'
                f'{_inst_cell("2. 💰 IV vs HV 20d", ih_pill, ih_clr, ih_val, ih_sub, True)}'
                f'{_inst_cell("3. 🎯 Gamma Flip", fl_pill, fl_clr, fl_val, fl_sub, False)}'
                '</div>'
                '<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));">'
                f'{_inst_cell("4. 🌅 Gap & Rango EM", em_pill, em_clr, em_val, em_sub, True)}'
                f'{_inst_cell("5. 💧 Liquidez Opciones", lq_pill, lq_clr, lq_val, lq_sub, True)}'
                f'{_inst_cell("6. 🛡️ Muros & Trampas", wt_pill, wt_clr, wt_val, wt_sub, False)}'
                '</div></div>'
            )
            st.markdown(inst_grid_html, unsafe_allow_html=True)

            # Detector de Squeeze & Confluencias en Vivo (Las 4 Opciones Visibles al Mismo Tiempo + Hora Exacta HH:MM:SS + Silbato Festivo, Sirena y Voz)
            c_prem_sq = tac["total_call_prem_vol"]
            p_prem_sq = tac["total_put_prem_vol"]
            tot_prem_sq = c_prem_sq + p_prem_sq
            call_share_sq = (c_prem_sq / tot_prem_sq * 100.0) if tot_prem_sq > 0 else 50.0
            put_share_sq = 100.0 - call_share_sq
            near_cwall = c_wall > 0 and spot_now >= c_wall * 0.995
            near_pwall = p_wall > 0 and spot_now <= p_wall * 1.005
            dist_pin_pct = (abs(spot_now - pin_st) / spot_now * 100.0) if spot_now > 0 else 99.0

            bull_sq_checks = [
                (spot_state == "up", f"Spot ▲ ({spot_ref_pct:+.2f}%)" if spot_state == "up" else "Spot ▲"),
                (iv_state == "up", "IV ▲"),
                (call_share_sq >= 58.0 or f_dir_now == "bullish", f"Calls {call_share_sq:.0f}%"),
                (tot_gex_now < 0 or near_cwall, "Gamma− / Call Wall"),
            ]
            bear_sq_checks = [
                (spot_state == "down", f"Spot ▼ ({spot_ref_pct:+.2f}%)" if spot_state == "down" else "Spot ▼"),
                (iv_state == "up", "IV ▲"),
                (put_share_sq >= 60.0 or f_dir_now == "bearish", f"Puts {put_share_sq:.0f}%"),
                ((tot_gex_now < 0 and net_vex_val < 0) or (tot_gex_now < 0 and near_pwall), "Gamma− + VEX−"),
            ]
            vanna_checks = [
                (spot_state == "up" or (spot_now >= p_wall and spot_state != "down"), "Spot firme"),
                (iv_state == "down", "IV ▼"),
                (net_vex_val > 0 or net_chex_val > 0, "VEX+ / CHEX+"),
                (tot_gex_now >= 0 or spot_now > p_wall, "Arriba Put Wall"),
            ]
            pin_checks = [
                (dist_pin_pct <= 0.6, f"Cerca Pin ${pin_st:g}"),
                (pin_sc >= 65.0, f"Pin {pin_sc:.0f}/100"),
                (iv_state in ("down", "flat"), "IV ▼/●"),
                ((p_wall <= spot_now <= c_wall) if c_wall > p_wall else (spot_state == "flat"), "En rango"),
            ]

            if "signal_activation_times" not in st.session_state:
                st.session_state.signal_activation_times = {}
            if "signal_history_log" not in st.session_state:
                st.session_state.signal_history_log = []

            four_scenarios = [
                {
                    "id": "bull_squeeze",
                    "icon": "🚀",
                    "title": "SQUEEZE ALCISTA",
                    "active_title": "SQUEEZE ALCISTA CONFIRMADO",
                    "pre_title": "PRE-ALERTA SQUEEZE ALCISTA",
                    "note": "Precio + IV subiendo con flujo agresivo en Calls (FOMO / cobertura alcista).",
                    "voice_name": "Squeeze Alcista",
                    "sound_type": "whistle",
                    "direction": "bullish",
                    "active_clr": "#2ecc71",
                    "active_bg": "rgba(46,204,113,0.14)",
                    "pre_clr": "#ffcc00",
                    "pre_bg": "rgba(255,204,0,0.10)",
                    "checks": bull_sq_checks,
                },
                {
                    "id": "bear_cascade",
                    "icon": "💥",
                    "title": "CASCADA BAJISTA",
                    "active_title": "CASCADA BAJISTA ACTIVA",
                    "pre_title": "ALERTA PRESIÓN BAJISTA",
                    "note": "Gamma− + VEX− + IV subiendo con Puts dominando (aceleración bajista).",
                    "voice_name": "Cascada Bajista",
                    "sound_type": "siren",
                    "direction": "bearish",
                    "active_clr": "#ff4d4d",
                    "active_bg": "rgba(255,77,77,0.14)",
                    "pre_clr": "#ff8c00",
                    "pre_bg": "rgba(255,140,0,0.11)",
                    "checks": bear_sq_checks,
                },
                {
                    "id": "vanna_rally",
                    "icon": "🟢",
                    "title": "VANNA RALLY / SUBIDA CONTROLADA",
                    "active_title": "VANNA RALLY ACTIVO",
                    "pre_title": "PRE-ALERTA VANNA RALLY",
                    "note": "IV bajando con soporte estructural (empuje alcista ordenado).",
                    "voice_name": "Vanna Rally Alcista",
                    "sound_type": "whistle",
                    "direction": "bullish",
                    "active_clr": "#2ecc71",
                    "active_bg": "rgba(46,204,113,0.12)",
                    "pre_clr": "#ffcc00",
                    "pre_bg": "rgba(255,204,0,0.10)",
                    "checks": vanna_checks,
                },
                {
                    "id": "pin_mode",
                    "icon": "🧲",
                    "title": "MODO PIN / COMPRESIÓN",
                    "active_title": "MODO PIN / COMPRESIÓN ACTIVO",
                    "pre_title": "CERCA DE MODO PIN",
                    "note": "Precio atrapado cerca del Pin quemando prima (precaución con theta).",
                    "voice_name": "Modo Pin y Compresión",
                    "sound_type": "pin",
                    "direction": "neutral",
                    "active_clr": "#ffcc00",
                    "active_bg": "rgba(255,204,0,0.13)",
                    "pre_clr": "#d4a017",
                    "pre_bg": "rgba(212,160,23,0.09)",
                    "checks": pin_checks,
                },
            ]

            now_clock_str = now_ca_str()
            newly_triggered_signals = []

            for sc in four_scenarios:
                met_n = sum(1 for ok, _ in sc["checks"] if ok)
                tot_n = len(sc["checks"])
                sc["met_n"] = met_n
                sc["tot_n"] = tot_n
                sc["is_active"] = (met_n == tot_n)

                st_key = f"{ticker}_{sc['id']}"
                prev_st = st.session_state.signal_activation_times.get(st_key)

                if sc["is_active"]:
                    if not prev_st or not prev_st.get("active"):
                        st.session_state.signal_activation_times[st_key] = {
                            "active": True,
                            "time_str": now_clock_str,
                            "timestamp": time.time(),
                        }
                        sc["activated_at"] = now_clock_str
                        sc["elapsed_txt"] = "recién activada"
                        newly_triggered_signals.append({
                            "id": sc["id"],
                            "title": sc["active_title"],
                            "voice_name": sc["voice_name"],
                            "sound_type": sc["sound_type"],
                            "direction": sc["direction"],
                            "time_str": now_clock_str,
                            "ticker": ticker,
                        })
                        st.session_state.signal_history_log.insert(0, {
                            "time_str": now_clock_str,
                            "ticker": ticker,
                            "icon": sc["icon"],
                            "title": sc["active_title"],
                            "direction": sc["direction"],
                        })
                        st.session_state.signal_history_log = st.session_state.signal_history_log[:12]
                    else:
                        sc["activated_at"] = prev_st["time_str"]
                        el_s = max(0, int(time.time() - prev_st["timestamp"]))
                        sc["elapsed_txt"] = f"hace {el_s}s" if el_s < 60 else f"hace {el_s // 60}m {el_s % 60:02d}s"
                else:
                    last_t = prev_st.get("time_str") if prev_st else None
                    st.session_state.signal_activation_times[st_key] = {
                        "active": False,
                        "time_str": last_t,
                        "timestamp": prev_st.get("timestamp", 0) if prev_st else 0,
                    }
                    sc["activated_at"] = None
                    sc["last_activated_at"] = last_t

            # Código de 1-Clic para copiar y pegar directo en el indicador de TradingView (Pine Script)
            gex_code_num = 1 if tot_gex_now >= 0 else -1
            vex_code_num = 1 if net_vex_val >= 0 else -1
            chex_code_num = 1 if net_chex_val >= 0 else -1
            gamma_flip_val = float(res.get("Zero GEX (Balance)", spot_now) or spot_now)
            tv_one_click_code = (
                f"FLIP={gamma_flip_val:.2f}|CW={c_wall:.2f}|PW={p_wall:.2f}|PIN={pin_st:.2f}|"
                f"SCORE={pin_sc:.0f}|GEX={gex_code_num}|VEX={vex_code_num}|CHEX={chex_code_num}|"
                f"CALLS={call_share_sq:.0f}|PUTS={put_share_sq:.0f}|EMH={em_high:.2f}|EML={em_low:.2f}"
            )

            # Barra de control de Audio (Silbato Festivo + Sirena + Voz en Español) + Copiar a TradingView en 1 Clic
            triggered_json = json.dumps(newly_triggered_signals)
            tv_code_json = json.dumps(tv_one_click_code)
            audio_component_html = f"""
            <style>body {{ margin: 0; padding: 0; background: transparent; }}</style>
            <div style="background:#11161f;border:1px solid #283040;border-radius:10px;padding:10px 14px;display:flex;flex-direction:column;gap:8px;font-family:'Inter',sans-serif;">
                <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;">
                    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                        <span style="color:#e6edf3;font-size:13px;font-weight:700;">🔊 Radar de 4 Señales y Alarmas ({ticker}):</span>
                        <span id="audio_status_badge" style="background:#132a1c;border:1px solid #2ecc71;color:#2ecc71;font-size:11px;font-weight:700;padding:2px 9px;border-radius:999px;">AUDIO + VOZ ACTIVOS</span>
                    </div>
                    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                        <button onclick="testWhistleAlert()" style="background:#132f20;border:1px solid #2ecc71;color:#7ee787;padding:5px 11px;border-radius:7px;font-size:11.5px;font-weight:700;cursor:pointer;">
                            🎉 Probar Silbato + Voz (Subida)
                        </button>
                        <button onclick="testSirenAlert()" style="background:#341417;border:1px solid #ff4d4d;color:#ff7b72;padding:5px 11px;border-radius:7px;font-size:11.5px;font-weight:700;cursor:pointer;">
                            🚨 Probar Sirena + Voz (Caída)
                        </button>
                        <button id="mute_btn" onclick="toggleMute()" style="background:#1c212b;border:1px solid #3a4252;color:#c9d1d9;padding:5px 11px;border-radius:7px;font-size:11.5px;font-weight:600;cursor:pointer;">
                            🔇 Silenciar
                        </button>
                    </div>
                </div>
                <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;background:#0b0e14;border:1px solid #21262d;border-radius:8px;padding:6px 10px;">
                    <div style="display:flex;align-items:center;gap:8px;flex:1;min-width:240px;">
                        <span style="color:#58a6ff;font-size:12px;font-weight:700;white-space:nowrap;">📺 TradingView (1 Clic):</span>
                        <input id="tv_code_input" type="text" readonly value="{tv_one_click_code}" onclick="this.select();" style="background:#161b22;border:1px solid #30363d;color:#c9d1d9;font-family:monospace;font-size:11.5px;padding:4px 8px;border-radius:5px;width:100%;outline:none;" />
                    </div>
                    <button id="copy_tv_btn" onclick="copyTvCode()" style="background:#1f3a5f;border:1px solid #388bfd;color:#79c0ff;padding:5px 12px;border-radius:7px;font-size:11.5px;font-weight:700;cursor:pointer;white-space:nowrap;">
                        📋 Copiar para TradingView
                    </button>
                </div>
            </div>
            <script>
            (function() {{
                let isMuted = localStorage.getItem('gex_alarm_muted') === 'true';
                const badge = document.getElementById('audio_status_badge');
                const muteBtn = document.getElementById('mute_btn');

                function updateMuteUI() {{
                    if (isMuted) {{
                        badge.textContent = 'SILENCIADO';
                        badge.style.background = '#262933';
                        badge.style.borderColor = '#6e7681';
                        badge.style.color = '#8b949e';
                        muteBtn.textContent = '🔊 Activar Sonido';
                    }} else {{
                        badge.textContent = 'AUDIO + VOZ ACTIVOS';
                        badge.style.background = '#132a1c';
                        badge.style.borderColor = '#2ecc71';
                        badge.style.color = '#2ecc71';
                        muteBtn.textContent = '🔇 Silenciar';
                    }}
                }}
                updateMuteUI();

                window.toggleMute = function() {{
                    isMuted = !isMuted;
                    localStorage.setItem('gex_alarm_muted', isMuted ? 'true' : 'false');
                    if (isMuted && 'speechSynthesis' in window) {{
                        window.speechSynthesis.cancel();
                    }}
                    updateMuteUI();
                }};

                // Silbato Festivo de Alegría (Subida)
                window.playFestiveWhistle = function(onDone) {{
                    if (isMuted) return;
                    try {{
                        const AudioCtx = window.AudioContext || window.webkitAudioContext;
                        const ctx = new AudioCtx();
                        const now = ctx.currentTime;

                        const osc1 = ctx.createOscillator();
                        const gain1 = ctx.createGain();
                        const lfo = ctx.createOscillator();
                        const lfoGain = ctx.createGain();

                        osc1.type = 'triangle';
                        osc1.frequency.setValueAtTime(520, now);
                        osc1.frequency.exponentialRampToValueAtTime(1480, now + 0.38);
                        osc1.frequency.setValueAtTime(1480, now + 0.55);
                        osc1.frequency.exponentialRampToValueAtTime(1180, now + 0.68);

                        lfo.frequency.setValueAtTime(22, now);
                        lfoGain.gain.setValueAtTime(45, now);
                        lfo.connect(lfoGain);
                        lfoGain.connect(osc1.frequency);

                        gain1.gain.setValueAtTime(0.01, now);
                        gain1.gain.linearRampToValueAtTime(0.32, now + 0.06);
                        gain1.gain.setValueAtTime(0.30, now + 0.52);
                        gain1.gain.exponentialRampToValueAtTime(0.001, now + 0.70);

                        osc1.connect(gain1);
                        gain1.connect(ctx.destination);
                        lfo.start(now);
                        osc1.start(now);
                        lfo.stop(now + 0.70);
                        osc1.stop(now + 0.70);

                        const notes = [1046.5, 1318.5, 1567.98, 2093.0];
                        notes.forEach((freq, idx) => {{
                            const osc = ctx.createOscillator();
                            const g = ctx.createGain();
                            const startT = now + 0.74 + idx * 0.11;
                            const dur = idx === notes.length - 1 ? 0.45 : 0.13;
                            osc.type = 'sine';
                            osc.frequency.setValueAtTime(freq * 0.92, startT);
                            osc.frequency.exponentialRampToValueAtTime(freq, startT + 0.04);
                            g.gain.setValueAtTime(0.01, startT);
                            g.gain.linearRampToValueAtTime(0.28, startT + 0.02);
                            g.gain.exponentialRampToValueAtTime(0.001, startT + dur);
                            osc.connect(g);
                            g.connect(ctx.destination);
                            osc.start(startT);
                            osc.stop(startT + dur);
                        }});

                        setTimeout(() => {{
                            if (typeof onDone === 'function') onDone();
                        }}, 1550);
                    }} catch (e) {{
                        if (typeof onDone === 'function') onDone();
                    }}
                }};

                // Sirena de Alarma (Caída)
                window.playSirenAlarm = function(onDone) {{
                    if (isMuted) return;
                    try {{
                        const AudioCtx = window.AudioContext || window.webkitAudioContext;
                        const ctx = new AudioCtx();
                        const now = ctx.currentTime;

                        const osc = ctx.createOscillator();
                        const gain = ctx.createGain();
                        osc.type = 'sawtooth';

                        osc.frequency.setValueAtTime(420, now);
                        osc.frequency.linearRampToValueAtTime(880, now + 0.35);
                        osc.frequency.linearRampToValueAtTime(380, now + 0.75);
                        osc.frequency.linearRampToValueAtTime(880, now + 1.10);
                        osc.frequency.linearRampToValueAtTime(340, now + 1.50);

                        gain.gain.setValueAtTime(0.01, now);
                        gain.gain.linearRampToValueAtTime(0.26, now + 0.05);
                        gain.gain.setValueAtTime(0.26, now + 1.35);
                        gain.gain.exponentialRampToValueAtTime(0.001, now + 1.55);

                        osc.connect(gain);
                        gain.connect(ctx.destination);
                        osc.start(now);
                        osc.stop(now + 1.55);

                        setTimeout(() => {{
                            if (typeof onDone === 'function') onDone();
                        }}, 1600);
                    }} catch (e) {{
                        if (typeof onDone === 'function') onDone();
                    }}
                }};

                window.speakSpanishAlert = function(text) {{
                    if (isMuted || !('speechSynthesis' in window)) return;
                    try {{
                        window.speechSynthesis.cancel();
                        const utter = new SpeechSynthesisUtterance(text);
                        utter.lang = 'es-MX';
                        utter.rate = 1.03;
                        utter.pitch = 1.05;
                        const voices = window.speechSynthesis.getVoices();
                        const esVoice = voices.find(v => v.lang && v.lang.toLowerCase().startsWith('es'));
                        if (esVoice) utter.voice = esVoice;
                        window.speechSynthesis.speak(utter);
                    }} catch (e) {{}}
                }};

                function getNowTimeVoice() {{
                    const d = new Date();
                    return d.getHours() + ' horas con ' + d.getMinutes() + ' minutos y ' + d.getSeconds() + ' segundos';
                }}

                window.testWhistleAlert = function() {{
                    if (isMuted) window.toggleMute();
                    const t = getNowTimeVoice();
                    window.playFestiveWhistle(() => {{
                        window.speakSpanishAlert('¡Señal de subida! Squeeze Alcista cuatro de cuatro activado en {ticker} a las ' + t);
                    }});
                }};

                window.testSirenAlert = function() {{
                    if (isMuted) window.toggleMute();
                    const t = getNowTimeVoice();
                    window.playSirenAlarm(() => {{
                        window.speakSpanishAlert('¡Alerta de caída! Cascada Bajista cuatro de cuatro activada en {ticker} a las ' + t);
                    }});
                }};

                window.copyTvCode = function() {{
                    const codeStr = {tv_code_json};
                    const btn = document.getElementById('copy_tv_btn');
                    const inp = document.getElementById('tv_code_input');
                    try {{
                        if (inp) {{
                            inp.select();
                            inp.setSelectionRange(0, 99999);
                        }}
                        if (navigator.clipboard && navigator.clipboard.writeText) {{
                            navigator.clipboard.writeText(codeStr);
                        }} else {{
                            document.execCommand('copy');
                        }}
                        btn.textContent = '✅ ¡Copiado! Pégalo en TradingView';
                        btn.style.background = '#132f20';
                        btn.style.borderColor = '#2ecc71';
                        btn.style.color = '#7ee787';
                        setTimeout(() => {{
                            btn.textContent = '📋 Copiar para TradingView';
                            btn.style.background = '#1f3a5f';
                            btn.style.borderColor = '#388bfd';
                            btn.style.color = '#79c0ff';
                        }}, 3000);
                    }} catch (e) {{
                        document.execCommand('copy');
                    }}
                }};

                const newlyTriggered = {triggered_json};
                if (newlyTriggered && newlyTriggered.length > 0 && !isMuted) {{
                    const firstSig = newlyTriggered[0];
                    const parts = (firstSig.time_str || '').split(':');
                    const spokenTime = parts.length === 3
                        ? (parseInt(parts[0], 10) + ' horas con ' + parseInt(parts[1], 10) + ' minutos y ' + parseInt(parts[2], 10) + ' segundos')
                        : firstSig.time_str;

                    if (firstSig.sound_type === 'siren') {{
                        window.playSirenAlarm(() => {{
                            window.speakSpanishAlert('¡Alerta de caída! ' + firstSig.voice_name + ' cuatro de cuatro activada en ' + firstSig.ticker + ' a las ' + spokenTime);
                        }});
                    }} else {{
                        window.playFestiveWhistle(() => {{
                            window.speakSpanishAlert('¡Atención! Señal ' + firstSig.voice_name + ' cuatro de cuatro activada en ' + firstSig.ticker + ' a las ' + spokenTime);
                        }});
                    }}
                }}
            }})();
            </script>
            """
            components.html(audio_component_html, height=118, scrolling=False)

            # Renderizar las 4 Opciones Simultáneamente en un Grid 2x2
            sq_col1, sq_col2 = st.columns(2)
            for idx_sc, sc in enumerate(four_scenarios):
                target_col = sq_col1 if idx_sc % 2 == 0 else sq_col2
                met_n = sc["met_n"]
                tot_n = sc["tot_n"]

                if met_n == 4:
                    sq_title = f"{sc['icon']} {sc['active_title']} (4/4)"
                    sq_clr = sc["active_clr"]
                    sq_bg = sc["active_bg"]
                    time_badge = (
                        f'<span style="background:rgba(0,0,0,0.35);border:1px solid {sq_clr};color:#ffffff;'
                        f'font-family:monospace;font-size:11.5px;font-weight:800;padding:2px 9px;border-radius:999px;">'
                        f'🕒 Activada: {sc["activated_at"]} PT ({sc["elapsed_txt"]})</span>'
                    )
                elif met_n == 3:
                    sq_title = f"🟠 {sc['pre_title']} (3/4)"
                    sq_clr = sc["pre_clr"]
                    sq_bg = sc["pre_bg"]
                    last_txt = f" · Últ: {sc['last_activated_at']}" if sc.get("last_activated_at") else ""
                    time_badge = (
                        f'<span style="background:rgba(255,204,0,0.14);border:1px solid {sq_clr};color:{sq_clr};'
                        f'font-family:monospace;font-size:11px;font-weight:700;padding:2px 8px;border-radius:999px;">'
                        f'⏳ Falta 1 requisito{last_txt}</span>'
                    )
                else:
                    sq_title = f"{sc['icon']} {sc['title']} ({met_n}/4)"
                    sq_clr = "#8b949e"
                    sq_bg = "rgba(139,148,158,0.08)"
                    last_txt = f"Últ. activa: {sc['last_activated_at']} PT" if sc.get("last_activated_at") else "En espera"
                    time_badge = (
                        f'<span style="background:#161b22;border:1px solid #30363d;color:#8b949e;'
                        f'font-family:monospace;font-size:11px;padding:2px 8px;border-radius:999px;">'
                        f'🕒 {last_txt}</span>'
                    )

                checks_parts = []
                for ok, lbl in sc["checks"]:
                    bg_c = "rgba(46,204,113,0.14)" if ok else "rgba(139,148,158,0.12)"
                    fg_c = "#e6edf3" if ok else "#8b949e"
                    bd_c = "rgba(46,204,113,0.35)" if ok else "#30363d"
                    fw_c = "600" if ok else "400"
                    ic_c = "✅" if ok else "⬜"
                    checks_parts.append(
                        f'<span style="background:{bg_c};color:{fg_c};border:1px solid {bd_c};'
                        f'padding:2px 8px;border-radius:12px;font-size:11.5px;font-weight:{fw_c};">'
                        f'{ic_c} {lbl}</span>'
                    )
                checks_html = " ".join(checks_parts)

                with target_col:
                    st.markdown(
                        f'<div style="background:{sq_bg};border:1px solid {sq_clr};border-left:4px solid {sq_clr};border-radius:8px;padding:10px 14px;margin-top:8px;">'
                        f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;margin-bottom:4px;">'
                        f'<span style="color:{sq_clr};font-weight:800;font-size:13.5px;">{sq_title}</span>'
                        f'{time_badge}'
                        f'</div>'
                        f'<div style="color:#c9d1d9;font-size:12px;margin-bottom:8px;">{sc["note"]}</div>'
                        f'<div style="display:flex;flex-wrap:wrap;gap:6px;">{checks_html}</div>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )

            if len(iv_hist) < 2:
                st.caption("💡 Pulsa **🔄 Actualizar En Vivo** para registrar nuevos puntos de Spot e IV ATM en la sesión y activar la comparación de tendencia.")

            if st.session_state.signal_history_log:
                log_badges = []
                for item in st.session_state.signal_history_log[:6]:
                    c_log = "#ff7b72" if item["direction"] == "bearish" else ("#7ee787" if item["direction"] == "bullish" else "#ffcc00")
                    log_badges.append(
                        f'<span style="background:#161b22;border:1px solid #30363d;padding:2px 9px;border-radius:999px;font-size:11.5px;font-family:monospace;color:{c_log};">'
                        f'🕒 <b>{item["time_str"]} PT</b> · {item["icon"]} {item["title"]} ({item["ticker"]})</span>'
                    )
                st.markdown(
                    f'<div style="background:#0d1117;border:1px solid #21262d;border-radius:8px;padding:7px 12px;margin-top:8px;display:flex;align-items:center;flex-wrap:wrap;gap:8px;">'
                    f'<span style="color:#8b949e;font-size:11.5px;font-weight:700;">📜 Historial de Activaciones:</span>'
                    f'{" ".join(log_badges)}</div>',
                    unsafe_allow_html=True,
                )

            # Barra de Veredicto Operativo Automático

            bull_pts = 0
            bear_pts = 0
            if tot_gex_now >= 0:
                bull_pts += 1
            else:
                bear_pts += 1
            if net_vex_val >= 0:
                bull_pts += 1
            else:
                bear_pts += 1
            if f_dir_now == "bullish":
                bull_pts += 2
            elif f_dir_now == "bearish":
                bear_pts += 2
            if tac["total_call_prem_vol"] > tac["total_put_prem_vol"] * 1.15:
                bull_pts += 1
            elif tac["total_put_prem_vol"] > tac["total_call_prem_vol"] * 1.15:
                bear_pts += 1

            if bull_pts > bear_pts:
                v_badge = "🟢 SESGO TÁCTICO: ALCISTA / BUSCAR LONG EN SOPORTE"
                v_border = "#2ecc71"
            elif bear_pts > bull_pts:
                v_badge = "🔴 SESGO TÁCTICO: PRECAUCIÓN BAJISTA / RIESGO DE ACELERACIÓN"
                v_border = "#ff4d4d"
            else:
                v_badge = "🟡 SESGO TÁCTICO: NEUTRAL / OPERAR RANGO Y PIN"
                v_border = "#ffcc00"

            gex_regime_txt = (
                "GAMMA NEGATIVA (Volatilidad alta / Movimientos acelerados)"
                if tot_gex_now < 0
                else "GAMMA POSITIVA (Mercado amortiguado / Reversión a la media)"
            )

            # Construir Plan Long y Plan Short respetando el orden real de los niveles
            if p_wall < em_low < spot_now and (em_low - p_wall) > 0.05:
                long_support_txt = f"piso diario (<b>${em_low:.2f}</b>) o Put Wall (<b>${p_wall:g}</b>)"
            elif p_wall < spot_now:
                long_support_txt = f"soporte/Put Wall en <b>${p_wall:g}</b>"
            else:
                long_support_txt = f"recuperación sobre <b>${p_wall:g}</b>"

            long_targets = []
            if abs(pin_st - c_wall) < 1e-6:
                if c_wall > p_wall + 1e-6:
                    long_targets.append((c_wall, f"Imán/Call Wall <b>${c_wall:g}</b>"))
            else:
                if pin_st > p_wall + 1e-6:
                    long_targets.append((pin_st, f"Imán/Pin <b>${pin_st:g}</b>"))
                if c_wall > p_wall + 1e-6:
                    long_targets.append((c_wall, f"Call Wall <b>${c_wall:g}</b>"))
            long_targets.sort(key=lambda item: item[0])

            if len(long_targets) == 2:
                conj = "e" if long_targets[1][1].startswith("Imán") else "y"
                long_target_txt = f"apuntando a {long_targets[0][1]} {conj} {long_targets[1][1]}"
            elif len(long_targets) == 1:
                long_target_txt = f"apuntando a {long_targets[0][1]}"
            else:
                long_target_txt = f"apuntando al techo diario (<b>${em_high:.2f}</b>)"

            plan_long_html = (
                f"• <b>Plan Long:</b> Buscar compras si sostiene {long_support_txt} (con IV estable o bajando), "
                f"{long_target_txt}. Evitar perseguir arriba del límite diario (<b>${em_high:.2f}</b>)."
            )

            if em_low < p_wall - 0.05:
                plan_short_html = (
                    f"• <b>Plan Short:</b> Si pierde el Put Wall (<b>${p_wall:g}</b>) con aumento de IV y flujo vendedor, "
                    f"hay riesgo de aceleración rápida hacia el piso del rango esperado (<b>${em_low:.2f}</b>)."
                )
            elif em_low > p_wall + 0.05:
                plan_short_html = (
                    f"• <b>Plan Short:</b> Si pierde el piso del rango esperado (<b>${em_low:.2f}</b>) con aumento de IV y flujo vendedor, "
                    f"hay riesgo de aceleración hacia el Put Wall (<b>${p_wall:g}</b>); perder <b>${p_wall:g}</b> abriría extensión bajista fuera del rango diario."
                )
            else:
                plan_short_html = (
                    f"• <b>Plan Short:</b> Si pierde la confluencia de Put Wall y piso diario (<b>${p_wall:g}</b>) con aumento de IV y flujo vendedor, "
                    f"hay riesgo de extensión bajista acelerada fuera del rango esperado."
                )

            verdict_html = (
                f'<div style="background:#0b0e14;border:1.5px solid {v_border};border-radius:10px;padding:14px 18px;margin-top:14px;margin-bottom:16px;">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:6px;">'
                f'<span style="color:{v_border};font-weight:800;font-size:15px;letter-spacing:0.4px;">{v_badge}</span>'
                f'<span style="color:#8b949e;font-size:12px;font-family:monospace;">Régimen: {gex_regime_txt}</span>'
                f'</div>'
                f'<div style="color:#d0d7de;font-size:13.5px;line-height:1.55;">'
                f'{plan_long_html}<br>'
                f'{plan_short_html}'
                f'</div>'
                f'</div>'
            )
            st.markdown(verdict_html, unsafe_allow_html=True)

            # 4 Pestañas Interactivas Compactas
            tab_vex, tab_chex, tab_pin, tab_radar = st.tabs([
                "📊 VEX (Vanna) por Strike",
                "⏳ CHEX (Charm) por Strike",
                "🎯 Flow Levels & Pin Risk",
                "🌊 Trade Flow & Ratio Vol/OI",
            ])

            with tab_vex:
                df_vp = df_gex[(df_gex["strike"] >= spot_now * (1 - rango_pct / 100.0)) & (df_gex["strike"] <= spot_now * (1 + rango_pct / 100.0))].copy()
                fig_vex = go.Figure()
                if "call_vex" in df_vp.columns:
                    fig_vex.add_trace(go.Bar(x=df_vp["strike"], y=df_vp["call_vex"], name="VEX Calls (Arriba)", marker_color="#2ecc71", opacity=0.85))
                    fig_vex.add_trace(go.Bar(x=df_vp["strike"], y=df_vp["put_vex"], name="VEX Puts (Abajo)", marker_color="#348feb", opacity=0.85))
                    fig_vex.add_trace(go.Scatter(x=df_vp["strike"], y=df_vp["net_vex"], mode="lines+markers", line=dict(color="#ffcc00", width=2), name="VEX Neto"))
                fig_vex.add_vline(x=spot_now, line_dash="dash", line_color="#ffcc00", line_width=2, annotation_text=f"Spot: ${spot_now:.2f}", annotation_position="top right")
                fig_vex.update_layout(
                    title=f"Vanna Exposure (VEX) por Strike — Impacto por cada 1% de cambio en IV ({engine_mode})",
                    xaxis_title="Precio Strike",
                    yaxis_title=f"Exposición Vanna ({engine_mode})",
                    template="plotly_dark",
                    plot_bgcolor="#0d0e15",
                    paper_bgcolor="#0d0e15",
                    barmode="relative",
                    margin=dict(l=30, r=30, t=50, b=30),
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                )
                st.plotly_chart(fig_vex, use_container_width=True)
                # Barra compacta de historial de IV ATM en la sesión
                iv_trail_txt = "  →  ".join([f"{pt['ts'][:5]}: {pt['iv']:.1f}%" for pt in iv_hist[-6:]])
                if len(iv_hist) == 1:
                    spark_svg = (
                        f'<svg width="150" height="30" viewBox="0 0 150 30">'
                        f'<line x1="6" y1="15" x2="144" y2="15" stroke="{iv_badge_fg}" stroke-dasharray="4 4" stroke-width="1.5" opacity="0.6"/>'
                        f'<circle cx="75" cy="15" r="3.5" fill="{iv_badge_fg}"/></svg>'
                    )
                else:
                    pts_v = [pt["iv"] for pt in iv_hist[-10:]]
                    v_min = min(pts_v) - 0.25
                    v_max = max(pts_v) + 0.25
                    coords = []
                    for idx_p, val_p in enumerate(pts_v):
                        px = 6 + (idx_p / max(len(pts_v) - 1, 1)) * 138
                        py = 25 - ((val_p - v_min) / max(v_max - v_min, 0.01)) * 20
                        coords.append((px, py))
                    poly_str = " ".join([f"{x:.1f},{y:.1f}" for x, y in coords])
                    dots_str = "".join([
                        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{3.5 if i == len(coords) - 1 else 2}" fill="{iv_badge_fg}"/>'
                        for i, (x, y) in enumerate(coords)
                    ])
                    spark_svg = (
                        f'<svg width="150" height="30" viewBox="0 0 150 30">'
                        f'<polyline fill="none" stroke="{iv_badge_fg}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" points="{poly_str}"/>'
                        f'{dots_str}</svg>'
                    )
                st.markdown(
                    f'<div style="background:#161b22;border:1px solid #30363d;border-radius:8px;padding:10px 14px;margin-top:6px;margin-bottom:8px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">'
                    f'<div><div style="color:#ffffff;font-size:12px;font-weight:700;">Historial de IV ATM en tu sesión <span style="color:#8b949e;font-weight:400;">(con cada actualización)</span></div>'
                    f'<div style="color:#c9d1d9;font-size:12px;font-family:monospace;margin-top:2px;">{iv_trail_txt}</div></div>'
                    f'{spark_svg}</div>',
                    unsafe_allow_html=True,
                )
                st.caption("💡 **Cómo leer VEX:** En strikes con VEX positivo (verde), una caída de la Volatilidad Implícita (IV) obliga a los dealers a **comprar subyacente** (combustible alcista). En strikes con VEX negativo (azul), una subida de IV acelera las ventas.")
                # Lectura automática de 1 línea para VEX
                _vx_bits = []
                if len(iv_hist) >= 2:
                    _iv0 = float(iv_hist[0]["iv"])
                    _iv1 = float(iv_hist[-1]["iv"])
                    _iv_diff = _iv1 - _iv0
                    if _iv_diff <= -0.4:
                        _vx_bits.append(f"<b style='color:#2ecc71;'>IV bajando</b> ({_iv0:.1f}% → {_iv1:.1f}%, favorece compras Vanna)")
                    elif _iv_diff >= 0.4:
                        _vx_bits.append(f"<b style='color:#ff4d4d;'>IV subiendo</b> ({_iv0:.1f}% → {_iv1:.1f}%, cuidado en zonas VEX-)")
                    else:
                        _vx_bits.append(f"<b>IV estable</b> ({_iv1:.1f}%)")
                elif len(iv_hist) == 1:
                    _vx_bits.append(f"<b>IV ATM actual: {float(iv_hist[0]['iv']):.1f}%</b>")
                if not df_vp.empty and "net_vex" in df_vp.columns:
                    _vp_pos = df_vp[df_vp["net_vex"] > 0]
                    _vp_neg = df_vp[df_vp["net_vex"] < 0]
                    if not _vp_pos.empty:
                        _vp_p = _vp_pos.loc[_vp_pos["net_vex"].idxmax()]
                        _vx_bits.append(f"Mayor VEX+ alcista en <b>${float(_vp_p['strike']):g}</b> ({format_millions(float(_vp_p['net_vex']), engine_mode)})")
                    if not _vp_neg.empty:
                        _vp_n = _vp_neg.loc[_vp_neg["net_vex"].idxmin()]
                        _vx_bits.append(f"Mayor VEX- acelerador en <b>${float(_vp_n['strike']):g}</b> ({format_millions(float(_vp_n['net_vex']), engine_mode)})")
                if _vx_bits:
                    _vx_acc = "#2ecc71" if net_vex_val > 0 else ("#ff4d4d" if net_vex_val < 0 else "#58a6ff")
                    _vx_p_st = f"${float(_vp_p['strike']):g}" if (not df_vp.empty and "net_vex" in df_vp.columns and not _vp_pos.empty) else "la zona verde (VEX+)"
                    _vx_n_st = f"${float(_vp_n['strike']):g}" if (not df_vp.empty and "net_vex" in df_vp.columns and not _vp_neg.empty) else "la zona azul (VEX-)"
                    _vx_guide = _help_folder_html(
                        f"El <b>VEX (Vanna)</b> muestra qué hacen los bancos cuando sube o baja el miedo del mercado (la <b>Volatilidad Implícita o IV</b>). "
                        f"En barras verdes (<b>{_vx_p_st}</b>), cuando el miedo (IV) baja, los bancos compran acciones y empujan el precio hacia arriba. "
                        f"En barras azules (<b>{_vx_n_st}</b>), cuando el miedo (IV) sube, los bancos venden acciones y aceleran la caída.",
                        f"El mejor momento para comprar es cuando ves la <b>IV bajando</b> (línea verde en el historial) y el precio acercándose o arriba de la zona <b>VEX+ ({_vx_p_st})</b>: ahí el viento sopla a favor de una subida ordenada.",
                        f"Ten mucho cuidado (o busca protección/cortos) si ves la <b>IV subiendo fuerte</b> mientras el precio está en o debajo de la zona <b>VEX- ({_vx_n_st})</b>: esa mezcla suele disparar caídas rápidas.",
                        "No mires el VEX sin revisar hacia dónde se mueve la IV arriba. Si la IV está quieta, el VEX está dormido; el VEX solo se activa cuando la IV sube o baja con fuerza.",
                    )
                    st.markdown(_reading_bar("📌 Lectura VEX", " · ".join(_vx_bits) + ".", _vx_acc, _vx_guide), unsafe_allow_html=True)

            with tab_chex:
                df_cp = df_gex[(df_gex["strike"] >= spot_now * (1 - rango_pct / 100.0)) & (df_gex["strike"] <= spot_now * (1 + rango_pct / 100.0))].copy()
                fig_chex = go.Figure()
                if "call_chex" in df_cp.columns:
                    fig_chex.add_trace(go.Bar(x=df_cp["strike"], y=df_cp["call_chex"], name="CHEX Calls (Arriba)", marker_color="#a371f7", opacity=0.85))
                    fig_chex.add_trace(go.Bar(x=df_cp["strike"], y=df_cp["put_chex"], name="CHEX Puts (Abajo)", marker_color="#348feb", opacity=0.85))
                    fig_chex.add_trace(go.Scatter(x=df_cp["strike"], y=df_cp["net_chex"], mode="lines+markers", line=dict(color="#ff003c", width=2), name="CHEX Neto"))
                fig_chex.add_vline(x=spot_now, line_dash="dash", line_color="#ffcc00", line_width=2, annotation_text=f"Spot: ${spot_now:.2f}", annotation_position="top right")
                fig_chex.update_layout(
                    title=f"Charm Exposure (CHEX) por Strike — Flujo diario por paso del tiempo ({engine_mode})",
                    xaxis_title="Precio Strike",
                    yaxis_title=f"Exposición Charm / Día ({engine_mode})",
                    template="plotly_dark",
                    plot_bgcolor="#0d0e15",
                    paper_bgcolor="#0d0e15",
                    barmode="relative",
                    margin=dict(l=30, r=30, t=50, b=30),
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                )
                st.plotly_chart(fig_chex, use_container_width=True)
                st.caption("💡 **Cómo leer CHEX:** Muestra cuánto delta se deshace cada día solo por el paso del tiempo (efecto muy fuerte después del mediodía y en contratos de 0 a 8 DTE).")
                # Lectura automática de 1 línea para CHEX
                _cx_bits = []
                if net_chex_val > 0:
                    _cx_acc = "#2ecc71"
                    _cx_bits.append(f"<b style='color:#2ecc71;'>CHEX Neto positivo</b> ({format_millions(net_chex_val, engine_mode)}/día → el paso del tiempo aporta soporte/compras suaves)")
                elif net_chex_val < 0:
                    _cx_acc = "#ff4d4d"
                    _cx_bits.append(f"<b style='color:#ff4d4d;'>CHEX Neto negativo</b> ({format_millions(net_chex_val, engine_mode)}/día → el paso del tiempo genera presión vendedora gradual)")
                else:
                    _cx_acc = "#58a6ff"
                    _cx_bits.append("<b>CHEX Neto neutral</b> (baja influencia del paso del tiempo hoy)")
                if not df_cp.empty and "net_chex" in df_cp.columns:
                    _cp_pos = df_cp[df_cp["net_chex"] > 0]
                    _cp_neg = df_cp[df_cp["net_chex"] < 0]
                    if not _cp_pos.empty:
                        _cp_p = _cp_pos.loc[_cp_pos["net_chex"].idxmax()]
                        _cx_bits.append(f"Soporte Charm en <b>${float(_cp_p['strike']):g}</b>")
                    if not _cp_neg.empty:
                        _cp_n = _cp_neg.loc[_cp_neg["net_chex"].idxmin()]
                        _cx_bits.append(f"Presión Charm en <b>${float(_cp_n['strike']):g}</b>")
                _cx_p_st = f"${float(_cp_p['strike']):g}" if (not df_cp.empty and "net_chex" in df_cp.columns and not _cp_pos.empty) else "la zona positiva"
                _cx_n_st = f"${float(_cp_n['strike']):g}" if (not df_cp.empty and "net_chex" in df_cp.columns and not _cp_neg.empty) else "la zona negativa"
                _cx_state_txt = "positivo (empuja compras suaves)" if net_chex_val > 0 else ("negativo (genera goteo vendedor)" if net_chex_val < 0 else "neutral (poco efecto hoy)")
                _cx_guide = _help_folder_html(
                    f"El <b>CHEX (Charm)</b> mide el empuje automático que genera el <b>paso del tiempo</b> (cuando las opciones se acercan a vencer). "
                    f"Ahorita el CHEX neto está <b>{_cx_state_txt}</b>, con soporte Charm en <b>{_cx_p_st}</b> y presión en <b>{_cx_n_st}</b>.",
                    f"Cuando el CHEX neto es <b>positivo</b> (sobre todo después del mediodía), el propio reloj ayuda a sostener el precio y favorece cierres firmes hacia <b>{_cx_p_st}</b>.",
                    f"Cuando el CHEX neto es <b>negativo</b>, conforme pasan las horas los dealers van soltando acciones poco a poco (presión hacia <b>{_cx_n_st}</b>); evita quedarte en Calls 0DTE si el precio no despega.",
                    "El CHEX no sirve para predecir explosiones súbitas por noticias: es un flujo lento y constante que se nota mucho más en la <b>segunda mitad del día</b> y en opciones de <b>0 a 5 días</b>.",
                )
                st.markdown(_reading_bar("📌 Lectura CHEX", " · ".join(_cx_bits) + ".", _cx_acc, _cx_guide), unsafe_allow_html=True)

            with tab_pin:
                col_p1, col_p2, col_p3 = st.columns(3)
                col_p1.metric("🎯 Strike Imán (Top Pin)", f"${pin_st:g}", f"Score: {pin_sc:.1f}/100 ({pin_lbl})")
                col_p2.metric("🧱 Call Wall (Techo Activo)", f"${c_wall:g}", f"{((c_wall - spot_now)/spot_now)*100:+.2f}% vs Spot")
                col_p3.metric("🛡️ Put Wall (Piso Activo)", f"${p_wall:g}", f"{((p_wall - spot_now)/spot_now)*100:+.2f}% vs Spot")
                if not tac["pin_df"].empty:
                    pin_rows_html = ""
                    for _, pr in tac["pin_df"].iterrows():
                        gex_v = float(pr["net_gex"])
                        gex_clr = "#2ecc71" if gex_v > 0 else ("#ff4d4d" if gex_v < 0 else "#8b949e")
                        dist_v = float(pr["dist_pct"])
                        dist_clr = "#2ecc71" if dist_v >= 0 else "#ff4d4d"
                        pin_rows_html += (
                            f'<tr style="border-bottom:1px solid #21262d;">'
                            f'<td style="padding:7px 8px;text-align:right;font-weight:700;color:#ffffff;">${float(pr["strike"]):g}</td>'
                            f'<td style="padding:7px 8px;text-align:right;font-weight:700;color:#ffcc00;">{float(pr["pin_score"]):.1f}</td>'
                            f'<td style="padding:7px 8px;text-align:right;color:{dist_clr};">{dist_v:+.2f}%</td>'
                            f'<td style="padding:7px 8px;text-align:right;color:#c9d1d9;">{int(pr["call_oi"]):,}</td>'
                            f'<td style="padding:7px 8px;text-align:right;color:#c9d1d9;">{int(pr["put_oi"]):,}</td>'
                            f'<td style="padding:7px 8px;text-align:right;color:{gex_clr};font-weight:600;">{format_millions(gex_v, engine_mode)}</td>'
                            f'<td style="padding:7px 8px;text-align:left;color:#e6edf3;white-space:nowrap;">{pr["role"]}</td>'
                            f'</tr>'
                        )
                    pin_tbl_html = (
                        '<div style="background:#0d1117;border:1px solid #30363d;border-radius:8px;overflow:hidden;margin:8px 0 10px 0;">'
                        '<table style="width:100%;border-collapse:collapse;font-size:12.5px;font-family:\'Inter\',sans-serif;">'
                        '<thead><tr style="background:#161b22;border-bottom:1px solid #30363d;color:#8b949e;">'
                        '<th style="padding:8px;text-align:right;">Strike</th>'
                        '<th style="padding:8px;text-align:right;">Pin Score</th>'
                        '<th style="padding:8px;text-align:right;">Dist. Spot</th>'
                        '<th style="padding:8px;text-align:right;">Call OI</th>'
                        '<th style="padding:8px;text-align:right;">Put OI</th>'
                        '<th style="padding:8px;text-align:right;">Net GEX</th>'
                        '<th style="padding:8px;text-align:left;">Rol Operativo</th>'
                        '</tr></thead>'
                        f'<tbody>{pin_rows_html}</tbody>'
                        '</table></div>'
                    )
                    st.markdown(pin_tbl_html, unsafe_allow_html=True)
                st.caption("💡 **Pin Risk (0-100):** Combina concentración de OI (30%), cercanía al Spot (25%), peso de vencimientos cortos (25%) y magnitud Gamma (20%). Un score >65 indica fuerte atracción/freno en ese strike.")
                # Lectura automática de 1 línea para Flow Levels & Pin Risk
                _pn_dist = ((pin_st - spot_now) / spot_now * 100.0) if spot_now > 0 else 0.0
                if pin_sc >= 65:
                    _pn_acc = "#f0b90b"
                    _pn_txt = (
                        f"<b style='color:#f0b90b;'>Imán fuerte en ${pin_st:g}</b> (Score {pin_sc:.0f}/100, {_pn_dist:+.1f}% vs Spot) "
                        f"dentro del pasillo <b>${p_wall:g} ↔ ${c_wall:g}</b> — alto riesgo de lateralidad y quema de prima (theta); evita perseguir en medio del rango."
                    )
                else:
                    _pn_acc = "#58a6ff"
                    _pn_txt = (
                        f"Atracción moderada en <b>${pin_st:g}</b> (Score {pin_sc:.0f}/100) con muros en "
                        f"<b>Piso ${p_wall:g} ↔ Techo ${c_wall:g}</b> — espera ruptura confirmada o rebote limpio en los extremos."
                    )
                _pn_guide = _help_folder_html(
                    f"Esta pestaña te dice si el precio está siendo <b>atraído por un imán (Pin en ${pin_st:g}, fuerza {pin_sc:.0f}/100)</b> o si tiene espacio para moverse entre el piso <b>${p_wall:g}</b> (Put Wall) y el techo <b>${c_wall:g}</b> (Call Wall).",
                    f"Busca entradas alcistas cerca del <b>Piso (${p_wall:g})</b> si el precio rebota con fuerza, o si rompe y se sostiene arriba del <b>Techo (${c_wall:g})</b>. Si compras en el piso, toma parciales al acercarse a <b>${c_wall:g}</b>.",
                    f"Si el precio rechaza el <b>Techo (${c_wall:g})</b> o pierde el <b>Piso (${p_wall:g})</b> con volumen, aumenta el riesgo bajista y conviene proteger o buscar cortos hacia el siguiente nivel.",
                    f"Cuando el <b>Pin Score es ≥ 65</b> (imán fuerte en <b>${pin_st:g}</b>), el precio suele quedarse atrapado de lado quemando el valor de las opciones por tiempo (theta). Nunca compres Calls o Puts de 0–1 día en medio de un pasillo apretado.",
                )
                st.markdown(_reading_bar("📌 Lectura Pin & Muros", _pn_txt, _pn_acc, _pn_guide), unsafe_allow_html=True)

            with tab_radar:
                c_prem = tac["total_call_prem_vol"]
                p_prem = tac["total_put_prem_vol"]
                tot_prem = c_prem + p_prem
                c_pct = (c_prem / tot_prem * 100.0) if tot_prem > 0 else 50.0
                p_pct = (p_prem / tot_prem * 100.0) if tot_prem > 0 else 50.0

                r_c1, r_c2, r_c3 = st.columns(3)
                r_c1.metric("🟢 Prima Operada en Calls (Hoy)", f"${c_prem:,.0f}", f"{c_pct:.1f}% del volumen en $")
                r_c2.metric("🔴 Prima Operada en Puts (Hoy)", f"${p_prem:,.0f}", f"{p_pct:.1f}% del volumen en $")
                r_c3.metric("📐 Expected Move Venc. Frontal", f"±${tac['em_exp']:.2f} (±{tac['em_exp_pct']:.1f}%)", f"DTE más cercano: {tac['min_dte']} días")

                if not tac["radar_df"].empty:
                    radar_rows_html = ""
                    for _, rr in tac["radar_df"].iterrows():
                        ctype = str(rr["contract_type"])
                        type_clr = "#2ecc71" if ctype == "CALL" else "#ff4d4d"
                        type_bg = "rgba(46,204,113,0.14)" if ctype == "CALL" else "rgba(255,77,77,0.14)"
                        ratio_v = float(rr["vol_oi_ratio"])
                        ratio_clr = "#ffcc00" if ratio_v >= 2.0 else ("#348feb" if ratio_v >= 0.75 else "#c9d1d9")
                        prem_v = float(rr["prem_vol_usd"])
                        prem_txt = format_millions(prem_v, "USD") if prem_v >= 100000 else f"${prem_v:,.0f}"
                        sig_txt = str(rr["signal"]).replace(" (CALL)", "").replace(" (PUT)", "")
                        radar_rows_html += (
                            f'<tr style="border-bottom:1px solid #21262d;">'
                            f'<td style="padding:6px 6px;text-align:center;"><span style="background:{type_bg};color:{type_clr};font-weight:700;padding:2px 6px;border-radius:4px;font-size:11px;">{ctype}</span></td>'
                            f'<td style="padding:6px 6px;text-align:right;font-weight:700;color:#ffffff;">${float(rr["strike"]):g}</td>'
                            f'<td style="padding:6px 6px;text-align:right;color:#8b949e;">{int(rr["dte"])}d</td>'
                            f'<td style="padding:6px 6px;text-align:right;color:#e6edf3;font-weight:600;">{int(rr["volume"]):,}</td>'
                            f'<td style="padding:6px 6px;text-align:right;color:#c9d1d9;">{int(rr["open_interest"]):,}</td>'
                            f'<td style="padding:6px 6px;text-align:right;color:{ratio_clr};font-weight:700;">{ratio_v:.2f}x</td>'
                            f'<td style="padding:6px 6px;text-align:right;color:#e6edf3;font-weight:600;">{prem_txt}</td>'
                            f'<td style="padding:6px 6px;text-align:right;color:#8b949e;">{float(rr["delta"]):.2f}</td>'
                            f'<td style="padding:6px 6px;text-align:left;color:#e6edf3;white-space:nowrap;">{sig_txt}</td>'
                            f'</tr>'
                        )
                    radar_tbl_html = (
                        '<div style="background:#0d1117;border:1px solid #30363d;border-radius:8px;overflow:hidden;margin:8px 0 10px 0;">'
                        '<table style="width:100%;border-collapse:collapse;font-size:12px;font-family:\'Inter\',sans-serif;">'
                        '<thead><tr style="background:#161b22;border-bottom:1px solid #30363d;color:#8b949e;">'
                        '<th style="padding:7px 6px;text-align:center;">Tipo</th>'
                        '<th style="padding:7px 6px;text-align:right;">Strike</th>'
                        '<th style="padding:7px 6px;text-align:right;">DTE</th>'
                        '<th style="padding:7px 6px;text-align:right;">Vol</th>'
                        '<th style="padding:7px 6px;text-align:right;">OI</th>'
                        '<th style="padding:7px 6px;text-align:right;">Vol/OI</th>'
                        '<th style="padding:7px 6px;text-align:right;">Prima ($)</th>'
                        '<th style="padding:7px 6px;text-align:right;">Delta</th>'
                        '<th style="padding:7px 6px;text-align:left;">Señal</th>'
                        '</tr></thead>'
                        f'<tbody>{radar_rows_html}</tbody>'
                        '</table></div>'
                    )
                    st.markdown(radar_tbl_html, unsafe_allow_html=True)
                st.caption("💡 **Cómo detectar entradas institucionales:** Cuando el **Ratio Vol/OI es > 1.0x** (y especialmente > 2.0x, marcado con 🔥), significa que están entrando contratos nuevos agresivos hoy que superan todo lo que había abierto antes.")
                # Lectura automática de 1 línea para Trade Flow & Ratio Vol/OI
                if c_pct >= 58:
                    _tf_acc = "#2ecc71"
                    _tf_lead = f"<b style='color:#2ecc71;'>Flujo en $ domina en Calls ({c_pct:.0f}%)</b> ({format_millions(c_prem, 'USD')} vs {format_millions(p_prem, 'USD')} Puts)"
                elif p_pct >= 58:
                    _tf_acc = "#ff4d4d"
                    _tf_lead = f"<b style='color:#ff4d4d;'>Flujo en $ domina en Puts ({p_pct:.0f}%)</b> ({format_millions(p_prem, 'USD')} vs {format_millions(c_prem, 'USD')} Calls)"
                else:
                    _tf_acc = "#f0b90b"
                    _tf_lead = f"<b style='color:#f0b90b;'>Flujo en $ balanceado</b> (Calls {c_pct:.0f}% / Puts {p_pct:.0f}%)"
                _tf_hot_parts = []
                if not tac["radar_df"].empty:
                    _rdf = tac["radar_df"]
                    _tf_mask = (_rdf["vol_oi_ratio"] >= 1.0) & (
                        ((_rdf["prem_vol_usd"] >= 15000.0) & (_rdf["delta"].abs() >= 0.08))
                        | (_rdf["prem_vol_usd"] >= 50000.0)
                    )
                    _tf_hot = _rdf[_tf_mask].sort_values("prem_vol_usd", ascending=False).head(2)
                    if _tf_hot.empty:
                        _tf_hot = _rdf[_rdf["prem_vol_usd"] > 0].sort_values("prem_vol_usd", ascending=False).head(2)
                    if _tf_hot.empty:
                        _tf_hot = _rdf.head(2)
                    for _, _hr in _tf_hot.iterrows():
                        _hp_usd = float(_hr["prem_vol_usd"])
                        _hp_txt = f", {format_millions(_hp_usd, 'USD')}" if _hp_usd > 0 else ""
                        _ext_ic = "🚨 " if (abs(float(_hr["delta"])) < 0.08 and _hp_usd >= 50000.0) else ""
                        _tf_hot_parts.append(f"{_ext_ic}<b>{str(_hr['contract_type'])} ${float(_hr['strike']):g}</b> ({float(_hr['vol_oi_ratio']):.1f}x{_hp_txt})")
                _tf_tail = f" · Mayor dinero real activo: {' · '.join(_tf_hot_parts)}." if _tf_hot_parts else "."
                _tf_guide = _help_folder_html(
                    f"Aquí ves el <b>dinero real ($) operado hoy</b> ordenado de mayor a menor efectivo (Calls <b>{c_pct:.0f}%</b> vs Puts <b>{p_pct:.0f}%</b>). "
                    "Cuando la columna <b>Vol/OI es ≥ 1.0x</b> (o <b>2.0x+ 🔥</b>), significa que hoy entró más volumen nuevo que todo lo que existía abierto ayer.",
                    f"Busca contratos <b>CALL</b> con señal <b>🔥 Apertura Masiva</b> o <b>⚡ Flujo Activo</b> (dinero real ≥ $15K) y verifica que el precio esté arriba de soporte antes de sumarte.",
                    f"Si ves <b>PUT</b> con <b>🔥 Apertura Masiva</b> o <b>🚨 Apuesta Extrema</b> (dinero fuerte ≥ $50K) y Puts superando el 60% del dinero total, es señal clara de defensa o ataque bajista.",
                    "Mira siempre la columna <b>OI</b> junto a <b>Vol/OI</b>: si el OI era pequeño y el Vol/OI es gigante (ej. 10x+), es dinero NUEVO abriendo posición; si el OI ya era enorme de ayer y el precio se alejó en contra, puede ser gente cerrando contratos viejos. Ignora filas marcadas 🎟️ Lotería.",
                )
                st.markdown(_reading_bar("📌 Lectura Trade Flow", _tf_lead + _tf_tail, _tf_acc, _tf_guide), unsafe_allow_html=True)

            # Fila 5: Gráficas de Exposición Verticales con Filtro de Rango Dinámico
            st.markdown("<h2 class='custom-header'>Gráficos de Exposición y Flujos</h2>", unsafe_allow_html=True)
            
            # Gráfico GEX
            fig_gex = plot_gex_plotly(df_gex, res['Spot Price'], mode=engine_mode, pct=rango_pct)
            st.plotly_chart(fig_gex, use_container_width=True)

            # Lectura automática de 1 línea entre GEX y DEX
            _gx_spot = float(res["Spot Price"])
            _gx_sub = df_gex[(df_gex["strike"] >= _gx_spot * (1 - rango_pct / 100.0)) & (df_gex["strike"] <= _gx_spot * (1 + rango_pct / 100.0))] if not df_gex.empty else pd.DataFrame()
            _dx_sub = df_dex[(df_dex["strike"] >= _gx_spot * (1 - rango_pct / 100.0)) & (df_dex["strike"] <= _gx_spot * (1 + rango_pct / 100.0))] if not df_dex.empty else pd.DataFrame()
            _gx_bits = []
            _gx_flip = float(res.get("Gamma Flip", 0.0) or 0.0)
            _gx_tot_net = float(res.get("Total Net GEX", 0.0) or 0.0)
            if _gx_tot_net < 0 or (_gx_flip > 0 and _gx_spot < _gx_flip):
                _gx_acc = "#ff4d4d"
                if _gx_flip > 0 and _gx_spot < _gx_flip:
                    _gx_bits.append(f"<b style='color:#ff4d4d;'>Debajo del Gamma Flip (${_gx_flip:g})</b> → régimen Gamma- (movimientos más rápidos)")
                else:
                    _gx_bits.append(f"<b style='color:#ff4d4d;'>Régimen Gamma-</b> (GEX Neto {format_millions(_gx_tot_net, engine_mode)} → movimientos rápidos / alta volatilidad)")
            elif _gx_flip > 0:
                _gx_acc = "#2ecc71"
                _gx_bits.append(f"<b style='color:#2ecc71;'>Arriba del Gamma Flip (${_gx_flip:g})</b> → régimen Gamma+ (movimientos más ordenados)")
            else:
                _gx_acc = "#58a6ff"
            if not _gx_sub.empty:
                _gx_c = _gx_sub.loc[_gx_sub["call_gex"].idxmax()]
                _gx_p = _gx_sub.loc[_gx_sub["put_gex"].idxmin()]
                _gx_bits.append(f"Techo Call GEX en <b>${float(_gx_c['strike']):g}</b> ({format_millions(float(_gx_c['call_gex']), engine_mode)})")
                _gx_bits.append(f"Foco Put GEX en <b>${float(_gx_p['strike']):g}</b> ({format_millions(float(_gx_p['put_gex']), engine_mode)})")
            if not _dx_sub.empty and "call_dex" in _dx_sub.columns and "put_dex" in _dx_sub.columns:
                _dx_c = _dx_sub.loc[_dx_sub["call_dex"].idxmax()]
                _dx_p = _dx_sub.loc[_dx_sub["put_dex"].abs().idxmax()]
                _gx_bits.append(f"Muros DEX: Call <b>${float(_dx_c['strike']):g}</b> · Put <b>${float(_dx_p['strike']):g}</b>")
            if _gx_bits:
                _gx_c_st_s = f"${float(_gx_c['strike']):g}" if not _gx_sub.empty else "el techo Call"
                _gx_p_st_s = f"${float(_gx_p['strike']):g}" if not _gx_sub.empty else "el foco Put"
                _dx_p_st_s = f"${float(_dx_p['strike']):g}" if (not _dx_sub.empty and "call_dex" in _dx_sub.columns and "put_dex" in _dx_sub.columns) else _gx_p_st_s
                if _gx_acc == "#ff4d4d":
                    _gx_simple = (
                        f"El precio (<b>${_gx_spot:.2f}</b>) está en <b style='color:#ff4d4d;'>zona nerviosa (Gamma-)</b>. "
                        "Cuando pasa esto, los bancos grandes se ven obligados a vender si cae y comprar si sube, provocando <b>movimientos rápidos y bruscos</b>. "
                        f"El techo principal de Calls está en <b>{_gx_c_st_s}</b> y el imán/foco Put más pesado en <b>{_gx_p_st_s}</b> (muro DEX Put en <b>{_dx_p_st_s}</b>)."
                    )
                    _gx_long = (
                        f"Espera a que el precio <b>frene y rebote con fuerza</b> en <b>{_gx_p_st_s}</b> o <b>{_dx_p_st_s}</b> (o recupere arriba del Gamma Flip). "
                        f"Si entras en rebote, usa <b>{_gx_c_st_s}</b> como zona para tomar ganancias porque ahí suele frenarse."
                    )
                    _gx_short = (
                        f"Si el precio pierde <b>{_gx_p_st_s}</b> con volumen vendedor, la Gamma Negativa puede acelerar la caída rápidamente. "
                        "Si ya tienes acciones o Calls y pierde ese nivel, activa stop o cobertura."
                    )
                    _gx_mistake = (
                        f"No compres ni vendas a mitad del camino persiguiendo velas rápidas. En zona nerviosa (Gamma-) el precio da latigazos falsos; espera siempre reacción clara en <b>{_gx_p_st_s}</b> abajo o <b>{_gx_c_st_s}</b> arriba."
                    )
                else:
                    _gx_simple = (
                        f"El precio (<b>${_gx_spot:.2f}</b>) está en <b style='color:#2ecc71;'>zona tranquila (Gamma+)</b>. "
                        "Aquí los bancos grandes amortiguan los golpes: compran cuando baja un poco y venden cuando sube mucho, generando <b>movimientos más ordenados y rebotes más limpios</b>. "
                        f"El techo de Calls está en <b>{_gx_c_st_s}</b> y el soporte/foco Put en <b>{_gx_p_st_s}</b>."
                    )
                    _gx_long = (
                        f"En Gamma+ funcionan mejor las compras en <b>retrocesos ordenados hacia soportes</b> (como <b>{_gx_p_st_s}</b> o el Gamma Flip), apuntando a tomar ganancias cerca del techo Call en <b>{_gx_c_st_s}</b>."
                    )
                    _gx_short = (
                        f"Evita forzar cortos mientras siga arriba del Gamma Flip; solo considera cortos o protección si rechaza claramente <b>{_gx_c_st_s}</b> o si vuelve a caer debajo del Gamma Flip."
                    )
                    _gx_mistake = (
                        f"No persigas compras pegado al techo Call (<b>{_gx_c_st_s}</b>): en Gamma+ los techos suelen frenar el precio y devolverte rápido hacia atrás."
                    )
                _gx_guide = _help_folder_html(_gx_simple, _gx_long, _gx_short, _gx_mistake)
                st.markdown(_reading_bar("📌 Lectura GEX & DEX", " · ".join(_gx_bits) + ".", _gx_acc, _gx_guide), unsafe_allow_html=True)

            # Gráfico DEX
            fig_dex = plot_dex_plotly(df_dex, res['Spot Price'], mode=engine_mode, pct=rango_pct)
            st.plotly_chart(fig_dex, use_container_width=True)
            
            # Gráfico OI vs Net GEX
            fig_oi = plot_oi_gex_plotly(df_gex, res['Spot Price'], pct=rango_pct)
            st.plotly_chart(fig_oi, use_container_width=True)

            # Fila 6: Scanner de Contratos por Horizonte (7 vistas: Todos + 0d + 1–3d + 4–7d + 8–30d + 31–60d + >60d)
            if not df_raw.empty:
                st.markdown("<h2 class='custom-header'>Scanner de Contratos (Top OI &amp; Volume)</h2>", unsafe_allow_html=True)

                # Barrita compacta de 3 controles (Mostrar Top N · Fuente de fechas · Buscar strike)
                c_sc1, c_sc2, c_sc3 = st.columns([1.3, 2.2, 1.8])
                with c_sc1:
                    sc_top_lbl = st.selectbox(
                        "Mostrar",
                        ["Top 10", "Top 15", "Top 20", "Top 30"],
                        index=0,
                        key="sc_top_n_sel",
                        label_visibility="collapsed",
                    )
                with c_sc2:
                    sc_src_mode = st.selectbox(
                        "Fechas",
                        ["Cadena completa", "Solo fechas seleccionadas"],
                        index=0,
                        key="sc_src_mode_sel",
                        label_visibility="collapsed",
                    )
                with c_sc3:
                    sc_strike_q = st.text_input(
                        "Buscar strike",
                        value="",
                        placeholder="🔍 Strikes (ej. 20 · 35,36,37 · 35-38)",
                        key="sc_strike_search",
                        label_visibility="collapsed",
                    ).strip().replace("$", "")

                sc_top_n = {"Top 10": 10, "Top 15": 15, "Top 20": 20, "Top 30": 30}.get(sc_top_lbl, 10)

                full_sc_records = df_raw.attrs.get("full_chain_scanner") if hasattr(df_raw, "attrs") else None
                has_full_chain = isinstance(full_sc_records, list) and len(full_sc_records) > 0
                using_full_chain = (sc_src_mode == "Cadena completa") and has_full_chain
                df_contracts = pd.DataFrame(full_sc_records) if using_full_chain else df_raw.copy()

                df_contracts["contract_type"] = df_contracts["type"].apply(lambda t: "call" if str(t).upper().startswith("C") else "put")
                df_contracts["strike"] = pd.to_numeric(df_contracts["strike"], errors="coerce").fillna(0.0)
                df_contracts["dte"] = pd.to_numeric(df_contracts["dte"], errors="coerce").fillna(0).astype(int)
                df_contracts["open_interest"] = pd.to_numeric(df_contracts["open_interest"], errors="coerce").fillna(0).astype(int)
                df_contracts["volume"] = pd.to_numeric(df_contracts["volume"], errors="coerce").fillna(0).astype(int)
                df_contracts["delta"] = pd.to_numeric(df_contracts["delta"], errors="coerce").fillna(0.0)
                if "expiry" not in df_contracts.columns:
                    df_contracts["expiry"] = ""
                if "net_gex" not in df_contracts.columns:
                    df_contracts["net_gex"] = 0.0
                else:
                    df_contracts["net_gex"] = pd.to_numeric(df_contracts["net_gex"], errors="coerce").fillna(0.0)
                if "vol_gex" not in df_contracts.columns:
                    df_contracts["vol_gex"] = 0.0
                else:
                    df_contracts["vol_gex"] = pd.to_numeric(df_contracts["vol_gex"], errors="coerce").fillna(0.0)
                if "prem_vol_usd" not in df_contracts.columns:
                    if "opt_price" in df_contracts.columns:
                        _op_s = pd.to_numeric(df_contracts["opt_price"], errors="coerce").fillna(0.0)
                        df_contracts["prem_vol_usd"] = df_contracts["volume"] * _op_s * 100.0
                        df_contracts["prem_oi_usd"] = df_contracts["open_interest"] * _op_s * 100.0
                    else:
                        df_contracts["prem_vol_usd"] = 0.0
                        df_contracts["prem_oi_usd"] = 0.0
                else:
                    df_contracts["prem_vol_usd"] = pd.to_numeric(df_contracts["prem_vol_usd"], errors="coerce").fillna(0.0)
                    df_contracts["prem_oi_usd"] = (
                        pd.to_numeric(df_contracts["prem_oi_usd"], errors="coerce").fillna(0.0)
                        if "prem_oi_usd" in df_contracts.columns else 0.0
                    )

                df_contracts_unfiltered = df_contracts.copy()

                # Filtro opcional por uno o varios strikes (ej. "20", "35, 36, 37", "20 25 30" o rango "35-38")
                sc_strike_active = False
                sc_strike_label = ""
                if sc_strike_q:
                    import re as _re_sc
                    exact_targets = []
                    range_targets = []
                    for tok in _re_sc.split(r"[,;\s]+", sc_strike_q):
                        tok = tok.strip()
                        if not tok:
                            continue
                        if "-" in tok:
                            parts = [p.strip() for p in tok.split("-") if p.strip()]
                            if len(parts) == 2:
                                try:
                                    lo_v, hi_v = float(parts[0]), float(parts[1])
                                    if lo_v > hi_v:
                                        lo_v, hi_v = hi_v, lo_v
                                    range_targets.append((lo_v, hi_v))
                                    continue
                                except Exception:
                                    pass
                        try:
                            exact_targets.append(float(tok))
                        except Exception:
                            pass

                    if exact_targets or range_targets:
                        sc_strike_active = True
                        mask_s = pd.Series(False, index=df_contracts.index)
                        for val_t in exact_targets:
                            mask_s = mask_s | ((df_contracts["strike"] - val_t).abs() < 0.01)
                        for lo_v, hi_v in range_targets:
                            mask_s = mask_s | ((df_contracts["strike"] >= lo_v - 0.001) & (df_contracts["strike"] <= hi_v + 0.001))
                        df_contracts = df_contracts[mask_s].copy()

                        lbl_parts = [f"${v:g}" for v in exact_targets] + [f"${lo:g}–${hi:g}" for lo, hi in range_targets]
                        sc_strike_label = ", ".join(lbl_parts)

                spot_sc = float(res["Spot Price"])
                if not df_contracts.empty:
                    df_contracts["ITM_State"] = df_contracts.apply(
                        lambda r: "ITM" if (r["contract_type"] == "call" and r["strike"] < spot_sc)
                        or (r["contract_type"] == "put" and r["strike"] > spot_sc)
                        else "OTM",
                        axis=1,
                    )
                    df_contracts["oi_vol_sum"] = df_contracts["open_interest"] + df_contracts["volume"]
                    df_contracts["intra_score"] = df_contracts["volume"] * 2 + df_contracts["open_interest"]
                else:
                    df_contracts["ITM_State"] = []
                    df_contracts["oi_vol_sum"] = []
                    df_contracts["intra_score"] = []

                def _sc_vol_cell(val, rank, is_call):
                    txt = f"{int(val):,}"
                    if is_call:
                        if rank == 1:
                            return f'<span style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:800;background:rgba(0,230,118,0.34);border:1.5px solid #00e676;color:#ffffff;">{txt}</span>'
                        if rank == 2:
                            return f'<span style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:700;background:rgba(46,204,113,0.18);border:1px solid rgba(46,204,113,0.65);color:#e6edf3;">{txt}</span>'
                        if rank == 3:
                            return f'<span style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:600;background:rgba(46,204,113,0.08);border:1px solid rgba(46,204,113,0.34);color:#b0bac5;">{txt}</span>'
                    else:
                        if rank == 1:
                            return f'<span style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:800;background:rgba(255,59,48,0.36);border:1.5px solid #ff3b30;color:#ffffff;">{txt}</span>'
                        if rank == 2:
                            return f'<span style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:700;background:rgba(255,77,77,0.18);border:1px solid rgba(255,77,77,0.65);color:#e6edf3;">{txt}</span>'
                        if rank == 3:
                            return f'<span style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:600;background:rgba(255,77,77,0.08);border:1px solid rgba(255,77,77,0.34);color:#b0bac5;">{txt}</span>'
                    return f'<span style="color:#c9d1d9;">{txt}</span>'

                def _sc_oi_cell(val, rank, is_call):
                    txt = f"{int(val):,}"
                    if is_call:
                        if rank == 1:
                            return f'<span style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:700;background:rgba(56,189,248,0.16);border:1.5px solid #38bdf8;color:#e0f2fe;">{txt}</span>'
                        if rank == 2:
                            return f'<span style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:600;border:1px solid rgba(56,189,248,0.55);color:#bae6fd;">{txt}</span>'
                        if rank == 3:
                            return f'<span style="display:inline-block;padding:2px 6px;border-radius:4px;border:1px solid rgba(56,189,248,0.28);color:#94a3b8;">{txt}</span>'
                    else:
                        if rank == 1:
                            return f'<span style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:700;background:rgba(251,191,36,0.16);border:1.5px solid #fbbf24;color:#fef3c7;">{txt}</span>'
                        if rank == 2:
                            return f'<span style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:600;border:1px solid rgba(251,191,36,0.55);color:#fde68a;">{txt}</span>'
                        if rank == 3:
                            return f'<span style="display:inline-block;padding:2px 6px;border-radius:4px;border:1px solid rgba(251,191,36,0.28);color:#94a3b8;">{txt}</span>'
                    return f'<span style="color:#8b949e;">{txt}</span>'

                def _render_contract_scanner_tab(df_sub, banner_left, banner_right, footnote_txt, horizon_key="all", empty_msg=None):
                    if df_sub.empty:
                        st.info(empty_msg or "No hay contratos activos en este horizonte para el ticker seleccionado.")
                        return

                    df_top = df_sub.reset_index(drop=True)

                    # Top 3 Volume y Top 3 OI por tipo (Calls y Puts por separado)
                    def _ranks_by_type(df_t, col_n, ctype):
                        sub_t = df_t[(df_t["contract_type"] == ctype) & (df_t[col_n] > 0)].sort_values(col_n, ascending=False).head(3)
                        return {idx_t: rnk for rnk, idx_t in enumerate(sub_t.index.tolist(), start=1)}

                    cv_ranks = _ranks_by_type(df_top, "volume", "call")
                    pv_ranks = _ranks_by_type(df_top, "volume", "put")
                    co_ranks = _ranks_by_type(df_top, "open_interest", "call")
                    po_ranks = _ranks_by_type(df_top, "open_interest", "put")

                    # Detectar posibles Spreads (mismo tipo, mismo DTE, strike distinto, volumen >= 1000 y similitud >= 88%)
                    spread_indices = set()
                    n_rows = len(df_top)
                    for i_a in range(n_rows):
                        va = int(df_top.at[i_a, "volume"])
                        if va < 1000:
                            continue
                        for i_b in range(i_a + 1, n_rows):
                            vb = int(df_top.at[i_b, "volume"])
                            if vb < 1000:
                                continue
                            if (
                                df_top.at[i_a, "contract_type"] == df_top.at[i_b, "contract_type"]
                                and int(df_top.at[i_a, "dte"]) == int(df_top.at[i_b, "dte"])
                                and float(df_top.at[i_a, "strike"]) != float(df_top.at[i_b, "strike"])
                                and (min(va, vb) / max(va, vb)) >= 0.88
                            ):
                                spread_indices.add(i_a)
                                spread_indices.add(i_b)

                    st.markdown(
                        '<div style="background:#161b22;border:1px solid #30363d;border-radius:7px;padding:7px 11px;'
                        'margin-bottom:7px;display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px;font-size:12.5px;">'
                        f'<span style="color:#e6edf3;">{banner_left}</span>'
                        f'<span style="color:#8b949e;font-size:12px;">{banner_right}</span>'
                        '</div>',
                        unsafe_allow_html=True,
                    )

                    rows_html = ""
                    for idx_r, rr in df_top.iterrows():
                        is_call = rr["contract_type"] == "call"
                        type_pill = (
                            '<span style="display:inline-block;padding:2px 7px;border-radius:4px;font-weight:800;font-size:11.5px;'
                            'background:rgba(34,197,94,0.16);color:#4ade80;border:1px solid rgba(34,197,94,0.45);">CALL</span>'
                            if is_call else
                            '<span style="display:inline-block;padding:2px 7px;border-radius:4px;font-weight:800;font-size:11.5px;'
                            'background:rgba(239,68,68,0.16);color:#f87171;border:1px solid rgba(239,68,68,0.45);">PUT</span>'
                        )
                        strike_str = f"${float(rr['strike']):g}"
                        exp_full = str(rr.get("expiry", "") or "")
                        exp_s = exp_full[:7]
                        if sc_strike_active and exp_s:
                            dte_str = f"{int(rr['dte'])}d <span style='color:#6e7681;font-size:10.5px;'>({exp_s})</span>"
                        else:
                            dte_str = f"<span title='Vence: {exp_full}'>{int(rr['dte'])}d</span>"
                        oi_v = int(rr["open_interest"])
                        vol_v = int(rr["volume"])
                        delta_v = float(rr["delta"])
                        delta_str = f"{delta_v:+.2f}"

                        oi_rank = co_ranks.get(idx_r, 0) if is_call else po_ranks.get(idx_r, 0)
                        vol_rank = cv_ranks.get(idx_r, 0) if is_call else pv_ranks.get(idx_r, 0)

                        # Ratio Vol/OI y bandera de flujo nuevo:
                        # - Dinero real cerca del precio (|Delta| >= 0.08 y >= $15K) -> 🔥 Nuevo
                        # - Dinero fuerte en contrato OTM lejano (|Delta| < 0.08 pero >= $50K o >= 5K vol sin precio) -> 🚨 Extremo
                        # - Poca prima real (< $15K o OTM < $50K) -> 🛡️ Cob. OTM
                        prem_v_sc = float(rr.get("prem_vol_usd", 0.0) or 0.0)
                        is_real_flow = (abs(delta_v) >= 0.08) and (prem_v_sc >= 15000.0 or prem_v_sc == 0.0)
                        is_extreme_otm = (abs(delta_v) < 0.08) and ((prem_v_sc >= 50000.0) or (prem_v_sc == 0.0 and vol_v >= 5000))
                        is_hot_ratio = False
                        if oi_v == 0 and vol_v >= 100:
                            if is_real_flow:
                                ratio_html = (
                                    '<span style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:700;font-size:11.5px;'
                                    'background:rgba(251,146,60,0.18);color:#fb923c;border:1px solid rgba(251,146,60,0.45);">🔥 NUEVO</span>'
                                )
                            elif is_extreme_otm:
                                ratio_html = (
                                    '<span title="Dinero fuerte en contrato OTM (alerta de movimiento violento)" style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:800;font-size:11.5px;'
                                    'background:rgba(239,68,68,0.22);color:#ff6b6b;border:1px solid rgba(239,68,68,0.55);">🚨 EXTREMO</span>'
                                )
                            else:
                                ratio_html = (
                                    '<span title="Contrato lejano o de baja prima en $" style="display:inline-block;padding:2px 6px;border-radius:4px;font-size:11px;'
                                    'background:rgba(148,163,184,0.12);color:#94a3b8;border:1px solid #30363d;">NUEVO (OTM)</span>'
                                )
                        elif oi_v > 0:
                            ratio_val = vol_v / oi_v
                            if ratio_val >= 1.0 and vol_v >= 500:
                                is_hot_ratio = True
                                if is_real_flow:
                                    ratio_html = (
                                        f'<span style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:700;font-size:11.5px;'
                                        f'background:rgba(251,146,60,0.18);color:#fb923c;border:1px solid rgba(251,146,60,0.45);">{ratio_val:.2f}x</span>'
                                    )
                                elif is_extreme_otm:
                                    ratio_html = (
                                        f'<span title="Dinero fuerte en contrato OTM (≥ $50K)" style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:800;font-size:11.5px;'
                                        f'background:rgba(239,68,68,0.22);color:#ff6b6b;border:1px solid rgba(239,68,68,0.55);">{ratio_val:.2f}x</span>'
                                    )
                                else:
                                    ratio_html = (
                                        f'<span title="Alto Vol/OI pero contrato lejano o baja prima en $" style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:600;font-size:11.5px;'
                                        f'background:rgba(148,163,184,0.12);color:#94a3b8;border:1px solid #30363d;">{ratio_val:.2f}x</span>'
                                    )
                            else:
                                ratio_html = f'<span style="color:#8b949e;">{ratio_val:.2f}x</span>'
                        else:
                            ratio_html = '<span style="color:#8b949e;">0.00x</span>'

                        # GEX oficial (basado en OI) o estimado (~) con Volume si OI == 0
                        ng_val = float(rr["net_gex"])
                        vg_val = float(rr["vol_gex"])
                        if oi_v > 0 and abs(ng_val) > 0:
                            gex_clr = "#2ecc71" if ng_val > 0 else "#ff4d4d"
                            gex_fmt = format_millions(ng_val, engine_mode)
                            gex_txt = f"+{gex_fmt}" if (ng_val > 0 and not gex_fmt.startswith("+")) else gex_fmt
                            gex_html = f'<span style="color:{gex_clr};font-weight:700;">{gex_txt}</span>'
                        elif oi_v == 0 and vol_v > 0 and abs(vg_val) > 0:
                            gex_fmt = format_millions(vg_val, engine_mode)
                            gex_txt = f"~+{gex_fmt}" if (vg_val > 0 and not gex_fmt.startswith("+")) else f"~{gex_fmt}"
                            gex_html = f'<span title="Estimado con Volume de hoy (OI = 0)" style="color:#94a3b8;font-style:italic;">{gex_txt}</span>'
                        else:
                            gex_html = f'<span style="color:#6e7681;">{format_millions(0, engine_mode)}</span>'

                        # Estado ITM/OTM + badges (Spread / Nuevo / Extremo / Cobertura OTM)
                        itm_st = rr["ITM_State"]
                        itm_pill = (
                            '<span style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:700;font-size:11px;'
                            'background:rgba(56,189,248,0.15);color:#38bdf8;border:1px solid rgba(56,189,248,0.38);">ITM</span>'
                            if itm_st == "ITM" else
                            '<span style="display:inline-block;padding:2px 6px;border-radius:4px;font-size:11px;'
                            'background:rgba(148,163,184,0.10);color:#8b949e;border:1px solid #30363d;">OTM</span>'
                        )
                        extra_pills = ""
                        if idx_r in spread_indices:
                            extra_pills += (
                                ' <span title="Mismo tipo, mismo DTE y volumen espejo (>88%)" '
                                'style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:700;font-size:11px;'
                                'background:rgba(168,85,247,0.18);color:#c084fc;border:1px solid rgba(168,85,247,0.45);">🔀 Spread</span>'
                            )
                        elif is_hot_ratio:
                            if is_real_flow:
                                extra_pills += (
                                    ' <span style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:700;font-size:11px;'
                                    'background:rgba(251,146,60,0.18);color:#fb923c;border:1px solid rgba(251,146,60,0.45);">🔥 Nuevo</span>'
                                )
                            elif is_extreme_otm:
                                extra_pills += (
                                    ' <span title="Dinero fuerte en contrato OTM (≥ $50K) — alerta de movimiento violento" '
                                    'style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:800;font-size:11px;'
                                    'background:rgba(239,68,68,0.22);color:#ff6b6b;border:1px solid rgba(239,68,68,0.55);">🚨 Extremo</span>'
                                )
                            else:
                                extra_pills += (
                                    ' <span title="Mucho volumen pero contrato lejano (|Delta| < 0.08) y baja prima en $" '
                                    'style="display:inline-block;padding:2px 6px;border-radius:4px;font-weight:600;font-size:11px;'
                                    'background:rgba(148,163,184,0.12);color:#94a3b8;border:1px solid #30363d;">🛡️ Cob. OTM</span>'
                                )

                        rows_html += (
                            '<tr style="border-bottom:1px solid #21262d;">'
                            f'<td style="padding:6px 7px;text-align:left;white-space:nowrap;">{type_pill}</td>'
                            f'<td style="padding:6px 7px;text-align:left;font-weight:800;color:#ffffff;white-space:nowrap;">{strike_str}</td>'
                            f'<td style="padding:6px 6px;text-align:center;color:#8b949e;white-space:nowrap;">{dte_str}</td>'
                            f'<td style="padding:6px 7px;text-align:right;white-space:nowrap;">{_sc_oi_cell(oi_v, oi_rank, is_call)}</td>'
                            f'<td style="padding:6px 7px;text-align:right;white-space:nowrap;">{_sc_vol_cell(vol_v, vol_rank, is_call)}</td>'
                            f'<td style="padding:6px 6px;text-align:center;white-space:nowrap;">{ratio_html}</td>'
                            f'<td style="padding:6px 6px;text-align:right;color:#c9d1d9;white-space:nowrap;">{delta_str}</td>'
                            f'<td style="padding:6px 7px;text-align:right;white-space:nowrap;">{gex_html}</td>'
                            f'<td style="padding:6px 7px;text-align:right;white-space:nowrap;">{itm_pill}{extra_pills}</td>'
                            '</tr>'
                        )

                    tbl_html = (
                        '<div style="background:#0d1117;border:1px solid #30363d;border-radius:8px;overflow:hidden;margin-bottom:6px;">'
                        '<table style="width:100%;border-collapse:collapse;font-size:12.5px;font-family:\'Inter\',sans-serif;font-variant-numeric:tabular-nums;">'
                        '<thead><tr style="background:#161b22;border-bottom:1px solid #30363d;color:#8b949e;">'
                        '<th style="padding:7px 7px;text-align:left;">Tipo</th>'
                        '<th style="padding:7px 7px;text-align:left;">Strike</th>'
                        '<th style="padding:7px 6px;text-align:center;">DTE</th>'
                        '<th style="padding:7px 7px;text-align:right;">OI</th>'
                        '<th style="padding:7px 7px;text-align:right;">Volume</th>'
                        '<th style="padding:7px 6px;text-align:center;">Vol/OI</th>'
                        '<th style="padding:7px 6px;text-align:right;">Delta</th>'
                        '<th style="padding:7px 7px;text-align:right;">GEX</th>'
                        '<th style="padding:7px 7px;text-align:right;">Estado / Señal</th>'
                        '</tr></thead>'
                        f'<tbody>{rows_html}</tbody>'
                        '</table></div>'
                    )
                    st.markdown(tbl_html, unsafe_allow_html=True)

                    # Cuadro automático de 3 líneas: LECTURA DEL FLUJO adaptada al horizonte
                    _sc_c = df_top[df_top["contract_type"] == "call"]
                    _sc_p = df_top[df_top["contract_type"] == "put"]
                    _c_vol_sum = int(_sc_c["volume"].sum()) if not _sc_c.empty else 0
                    _p_vol_sum = int(_sc_p["volume"].sum()) if not _sc_p.empty else 0
                    _c_oi_sum = int(_sc_c["open_interest"].sum()) if not _sc_c.empty else 0
                    _p_oi_sum = int(_sc_p["open_interest"].sum()) if not _sc_p.empty else 0
                    _net_gex_sum = float(df_top["net_gex"].sum())

                    _top_cv = _sc_c.sort_values("volume", ascending=False).iloc[0] if (not _sc_c.empty and _sc_c["volume"].max() > 0) else None
                    _top_pv = _sc_p.sort_values("volume", ascending=False).iloc[0] if (not _sc_p.empty and _sc_p["volume"].max() > 0) else None
                    _top_co = _sc_c.sort_values("open_interest", ascending=False).iloc[0] if (not _sc_c.empty and _sc_c["open_interest"].max() > 0) else None
                    _top_po = _sc_p.sort_values("open_interest", ascending=False).iloc[0] if (not _sc_p.empty and _sc_p["open_interest"].max() > 0) else None

                    # Niveles congruentes respecto al Spot para Plan Long / Plan Short
                    _c_above = _sc_c[_sc_c["strike"] >= spot_sc - 0.001].sort_values(["volume", "open_interest"], ascending=False)
                    _p_below = _sc_p[_sc_p["strike"] <= spot_sc + 0.001].sort_values(["volume", "open_interest"], ascending=False)
                    _near_call_st = float(_c_above.iloc[0]["strike"]) if not _c_above.empty else (float(_top_cv["strike"]) if _top_cv is not None else (float(_top_co["strike"]) if _top_co is not None else 0.0))
                    _near_put_st = float(_p_below.iloc[0]["strike"]) if not _p_below.empty else (float(_top_pv["strike"]) if _top_pv is not None else (float(_top_po["strike"]) if _top_po is not None else 0.0))
                    _p_deeper = _sc_p[_sc_p["strike"] < _near_put_st - 0.001].sort_values(["volume", "open_interest"], ascending=False) if _near_put_st > 0 else pd.DataFrame()
                    _next_put_st = float(_p_deeper.iloc[0]["strike"]) if not _p_deeper.empty else 0.0

                    # Contratos con flujo nuevo agresivo (Vol/OI >= 1.0x)
                    _hot_list = []
                    for _hi, _hr in df_top.iterrows():
                        _hoi = int(_hr["open_interest"])
                        _hvol = int(_hr["volume"])
                        if (_hoi == 0 and _hvol >= 100) or (_hoi > 0 and (_hvol / _hoi) >= 1.0 and _hvol >= 500):
                            _hrat = "NUEVO" if _hoi == 0 else f"{_hvol / _hoi:.1f}x"
                            _hside = "CALL" if _hr["contract_type"] == "call" else "PUT"
                            _hot_list.append(f"<b>{_hside} ${float(_hr['strike']):g}</b> ({int(_hr['dte'])}d, {_hvol:,} vol, {_hrat})")

                    def _fmt_sc_row(rw, metric="vol"):
                        if rw is None:
                            return "N/D"
                        st_f = f"${float(rw['strike']):g}"
                        dte_f = f"{int(rw['dte'])}d"
                        if metric == "oi":
                            return f"<b>{st_f}</b> ({dte_f}, {int(rw['open_interest']):,} OI, Δ {float(rw['delta']):+.2f})"
                        return f"<b>{st_f}</b> ({dte_f}, {int(rw['volume']):,} vol)"

                    _sp_note = ""
                    if spread_indices:
                        _sp_rows = df_top.loc[sorted(list(spread_indices))]
                        _sp_strikes = [f"${float(x):g}" for x in sorted(_sp_rows["strike"].unique().tolist())[:4]]
                        _sp_note = f" · 🔀 Posible Spread detectado en <b>{' / '.join(_sp_strikes)}</b>"

                    if horizon_key in ("0d", "1_3d", "4_7d", "intra"):
                        _h_short_lbl = {
                            "0d": "HOY 0d",
                            "1_3d": "CORTO 1–3d",
                            "4_7d": "SEMANAL 4–7d",
                            "intra": "INTRADÍA 0–7d",
                        }.get(horizon_key, "INTRADÍA")
                        _h_flow_lbl = {
                            "0d": "Flujo Nuevo Hoy (0d)",
                            "1_3d": "Flujo 1–3d",
                            "4_7d": "Flujo Semanal (4–7d)",
                            "intra": "Flujo Nuevo Hoy",
                        }.get(horizon_key, "Flujo Nuevo Hoy")
                        _h_act_lbl = {
                            "0d": "Flujo Activo Hoy (0d)",
                            "1_3d": "Flujo Activo 1–3d",
                            "4_7d": "Flujo Activo 4–7d",
                            "intra": "Flujo Activo Hoy",
                        }.get(horizon_key, "Flujo Activo Hoy")

                        # Para niveles Plan Long/Short: contratos cerca del precio (|Delta| >= 0.10).
                        # Para sesgo en $ y alertas: incluir TAMBIÉN apuestas OTM con dinero fuerte (>= $50K) para no ocultar golpes violentos.
                        _in_near_df = df_top[df_top["delta"].abs() >= 0.10].copy()
                        if _in_near_df.empty:
                            _in_near_df = df_top.copy()
                        _in_money_df = df_top[(df_top["delta"].abs() >= 0.10) | (df_top["prem_vol_usd"] >= 50000.0)].copy()
                        if _in_money_df.empty:
                            _in_money_df = _in_near_df.copy()

                        _in_c = _in_near_df[_in_near_df["contract_type"] == "call"].copy()
                        _in_p = _in_near_df[_in_near_df["contract_type"] == "put"].copy()
                        _in_mc = _in_money_df[_in_money_df["contract_type"] == "call"]
                        _in_mp = _in_money_df[_in_money_df["contract_type"] == "put"]

                        _in_c_prem = float(_in_mc["prem_vol_usd"].sum()) if not _in_mc.empty else 0.0
                        _in_p_prem = float(_in_mp["prem_vol_usd"].sum()) if not _in_mp.empty else 0.0
                        _in_c_vol = int(_in_mc["volume"].sum()) if not _in_mc.empty else 0
                        _in_p_vol = int(_in_mp["volume"].sum()) if not _in_mp.empty else 0
                        _in_gex_sum = float(_in_near_df["net_gex"].sum())
                        if (_in_c_prem + _in_p_prem) > 0:
                            _cp_ratio = _in_c_prem / (_in_c_prem + _in_p_prem) * 100.0
                        else:
                            _tot_iv = _in_c_vol + _in_p_vol
                            _cp_ratio = (_in_c_vol / _tot_iv * 100.0) if _tot_iv > 0 else 50.0

                        if _cp_ratio >= 58 and _in_gex_sum >= 0:
                            _sc_acc, _sc_bdr, _sc_bg = "#2ecc71", "rgba(46,204,113,0.45)", "rgba(46,204,113,0.06)"
                            _sc_title = f"🟢 LECTURA DEL FLUJO ({_h_short_lbl}): SESGO ALCISTA ACTIVO"
                        elif _cp_ratio <= 42 or _in_gex_sum < 0:
                            _sc_acc, _sc_bdr, _sc_bg = "#ff4d4d", "rgba(255,77,77,0.45)", "rgba(255,77,77,0.06)"
                            _sc_title = f"🔴 LECTURA DEL FLUJO ({_h_short_lbl}): PRECAUCIÓN / PRESIÓN BAJISTA"
                        else:
                            _sc_acc, _sc_bdr, _sc_bg = "#f0b90b", "rgba(240,185,11,0.45)", "rgba(240,185,11,0.06)"
                            _sc_title = f"🟡 LECTURA DEL FLUJO ({_h_short_lbl}): BATALLA EN RANGO"

                        def _rank_intra_side(df_side):
                            if df_side.empty:
                                return df_side
                            _tmp = df_side.copy()
                            _dist_pct = ((_tmp["strike"] - spot_sc).abs() / max(spot_sc, 0.01)) * 100.0
                            _dte_w = _tmp["dte"].apply(lambda d: 2.0 if int(d) <= 2 else 1.0)
                            _tmp["_rk"] = (_tmp["volume"] + _tmp["open_interest"] * 0.25) * _dte_w / (1.0 + _dist_pct)
                            return _tmp.sort_values("_rk", ascending=False)

                        _in_c_abv = _rank_intra_side(_in_c[_in_c["strike"] >= spot_sc - 0.001])
                        _in_p_blw = _rank_intra_side(_in_p[_in_p["strike"] <= spot_sc + 0.001])
                        # Si no hay Calls con |Delta| >= 0.10 arriba del Spot, buscar solo Calls cercanos (+10%) con Delta > 0.03 (nunca Calls muertos Delta 0.00)
                        if not _in_c_abv.empty:
                            _in_call_st = float(_in_c_abv.iloc[0]["strike"])
                        else:
                            _in_c_fb = _sc_c[(_sc_c["strike"] >= spot_sc - 0.001) & (_sc_c["strike"] <= spot_sc * 1.10) & (_sc_c["delta"].abs() >= 0.03) & (_sc_c["volume"] > 0)].sort_values("strike", ascending=True)
                            _in_call_st = float(_in_c_fb.iloc[0]["strike"]) if not _in_c_fb.empty else 0.0
                        if not _in_p_blw.empty:
                            _in_put_st = float(_in_p_blw.iloc[0]["strike"])
                        else:
                            _in_p_fb = _sc_p[(_sc_p["strike"] <= spot_sc + 0.001) & (_sc_p["strike"] >= spot_sc * 0.90) & (_sc_p["delta"].abs() >= 0.03) & (_sc_p["volume"] > 0)].sort_values("strike", ascending=False)
                            _in_put_st = float(_in_p_fb.iloc[0]["strike"]) if not _in_p_fb.empty else 0.0
                        _in_c_higher = _in_c_abv[_in_c_abv["strike"] > _in_call_st + 0.001] if _in_call_st > 0 else pd.DataFrame()
                        _in_next_call_st = float(_in_c_higher.iloc[0]["strike"]) if not _in_c_higher.empty else 0.0
                        _in_p_lower = _in_p_blw[_in_p_blw["strike"] < _in_put_st - 0.001] if _in_put_st > 0 else pd.DataFrame()
                        _in_next_put_st = float(_in_p_lower.iloc[0]["strike"]) if not _in_p_lower.empty else 0.0

                        # Separar en 3 niveles: flujo activo cerca del precio, apuestas OTM extremas con dinero fuerte (>= $50K) y loterías baratas
                        _hot_near = []
                        _hot_extreme = []
                        _hot_far = []
                        for _, _hr in df_top.sort_values(["dte", "prem_vol_usd", "volume"], ascending=[True, False, False]).iterrows():
                            _hoi = int(_hr["open_interest"])
                            _hvol = int(_hr["volume"])
                            if (_hoi == 0 and _hvol >= 100) or (_hoi > 0 and (_hvol / _hoi) >= 1.0 and _hvol >= 500):
                                _hrat = "NUEVO" if _hoi == 0 else f"{_hvol / _hoi:.1f}x"
                                _hside = "CALL" if _hr["contract_type"] == "call" else "PUT"
                                _hdel = float(_hr["delta"])
                                _hprem = float(_hr.get("prem_vol_usd", 0.0) or 0.0)
                                _hprem_s = f", {format_millions(_hprem, 'USD')}" if _hprem >= 1000.0 else ""
                                if abs(_hdel) >= 0.10 and (_hprem >= 15000.0 or _hprem == 0.0):
                                    _hot_near.append(f"<b>{_hside} ${float(_hr['strike']):g}</b> ({int(_hr['dte'])}d, {_hvol:,} vol, {_hrat}{_hprem_s})")
                                elif (_hprem >= 50000.0) or (_hprem == 0.0 and _hvol >= 5000):
                                    _hot_extreme.append(f"<b>{_hside} ${float(_hr['strike']):g}</b> ({int(_hr['dte'])}d, {_hvol:,} vol, {_hrat}{_hprem_s})")
                                else:
                                    _hot_far.append(f"<b>{_hside} ${float(_hr['strike']):g}</b> ({int(_hr['dte'])}d, {_hvol:,} vol, Δ {_hdel:+.2f}{_hprem_s})")

                        # Detectar posible Ratio Spread 2x1 (mismo tipo, mismo DTE, volumen ~2x)
                        _ratio_tag = ""
                        for _ia in range(len(df_top)):
                            _va = int(df_top.at[_ia, "volume"])
                            if _va < 1000:
                                continue
                            for _ib in range(_ia + 1, len(df_top)):
                                _vb = int(df_top.at[_ib, "volume"])
                                if _vb < 1000:
                                    continue
                                if (
                                    df_top.at[_ia, "contract_type"] == df_top.at[_ib, "contract_type"]
                                    and int(df_top.at[_ia, "dte"]) == int(df_top.at[_ib, "dte"])
                                    and float(df_top.at[_ia, "strike"]) != float(df_top.at[_ib, "strike"])
                                ):
                                    _rmul = max(_va, _vb) / max(min(_va, _vb), 1)
                                    if 1.70 <= _rmul <= 2.40:
                                        _s1, _s2 = sorted([float(df_top.at[_ia, "strike"]), float(df_top.at[_ib, "strike"])])
                                        _ratio_tag = f" · posible Ratio 2×1 en <b>${_s1:g}/${_s2:g}</b> ({int(df_top.at[_ia, 'dte'])}d)"
                                        break
                            if _ratio_tag:
                                break

                        _far_note = ""
                        if _hot_extreme:
                            _far_note = f" · <b style='color:#ff6b6b;'>🚨 ALERTA OTM (dinero fuerte):</b> {_hot_extreme[0]}{_ratio_tag}"
                        elif _hot_far:
                            _far_note = f" · 🛡️ Cobertura OTM menor: {_hot_far[0]}{_ratio_tag}"
                        elif _ratio_tag:
                            _far_note = _ratio_tag

                        if _hot_near:
                            _l1 = f"<b>• {_h_flow_lbl}:</b> Entradas activas en {' · '.join(_hot_near[:3])}{_sp_note}{_far_note}."
                        elif _hot_extreme:
                            _l1 = f"<b>• {_h_flow_lbl}:</b> <b style='color:#ff6b6b;'>🚨 ALERTA OTM (dinero fuerte):</b> {' · '.join(_hot_extreme[:2])}{_sp_note}{_ratio_tag}."
                        elif _hot_list:
                            _l1 = f"<b>• {_h_flow_lbl}:</b> Entradas frescas en {' · '.join(_hot_list[:3])}{_sp_note}{_ratio_tag}."
                        else:
                            _l1 = f"<b>• {_h_act_lbl}:</b> Call líder {_fmt_sc_row(_top_cv, 'vol')} vs Put líder {_fmt_sc_row(_top_pv, 'vol')}{_sp_note}{_far_note}."

                        _next_c_txt = f" (siguiente muro <b>${_in_next_call_st:g}</b>)" if _in_next_call_st > 0 else ""
                        if _in_put_st > 0 and _in_call_st > _in_put_st:
                            _l2 = f"<b>• Plan Long:</b> Mientras sostenga soporte en <b>${_in_put_st:g}</b>, objetivo hacia el techo Call en <b>${_in_call_st:g}</b>{_next_c_txt} (evita perseguir si rechaza ahí)."
                        elif _in_call_st > 0:
                            _l2 = f"<b>• Plan Long:</b> Vigila ruptura con volumen sobre <b>${_in_call_st:g}</b>{_next_c_txt} para continuación alcista."
                        else:
                            _l2 = "<b>• Plan Long:</b> Sin muro Call claro cerca del precio; espera confirmación de flujo comprador."

                        if _in_put_st > 0 and _in_next_put_st > 0:
                            _l3 = f"<b>• Plan Short:</b> Si pierde <b>${_in_put_st:g}</b> con volumen vendedor, riesgo de caída rápida hacia el siguiente imán Put en <b>${_in_next_put_st:g}</b>."
                        elif _in_put_st > 0:
                            _l3 = f"<b>• Plan Short:</b> Si rompe debajo de <b>${_in_put_st:g}</b> con aumento de IV, aumenta la presión bajista."
                        else:
                            _l3 = "<b>• Plan Short:</b> Sin concentración fuerte de Puts activos cerca del precio; no forzar cortos contra tendencia."

                    elif horizon_key in ("swing_30", "swing_60", "swing"):
                        _sw_tag = "SWING 8–30d" if horizon_key == "swing_30" else ("MEDIO 31–60d" if horizon_key == "swing_60" else "SWING 8–60d")
                        _sw_rng = "8–30d" if horizon_key == "swing_30" else ("31–60d" if horizon_key == "swing_60" else "8–60d")
                        # Niveles Swing cerca del precio (|Delta| >= 0.10), pero sesgo en $ incluye apuestas OTM fuertes (>= $50K vol o >= $100K OI)
                        _sw_near = df_top[df_top["delta"].abs() >= 0.10].copy()
                        if _sw_near.empty:
                            _sw_near = df_top.copy()
                        _sw_money = df_top[(df_top["delta"].abs() >= 0.10) | (df_top["prem_vol_usd"] >= 50000.0) | (df_top["prem_oi_usd"] >= 100000.0)].copy()
                        if _sw_money.empty:
                            _sw_money = _sw_near.copy()
                        _sw_c = _sw_near[_sw_near["contract_type"] == "call"]
                        _sw_p = _sw_near[_sw_near["contract_type"] == "put"]
                        _sw_mc = _sw_money[_sw_money["contract_type"] == "call"]
                        _sw_mp = _sw_money[_sw_money["contract_type"] == "put"]
                        _sw_c_usd = float((_sw_mc["prem_oi_usd"] + _sw_mc["prem_vol_usd"]).sum()) if not _sw_mc.empty else 0.0
                        _sw_p_usd = float((_sw_mp["prem_oi_usd"] + _sw_mp["prem_vol_usd"]).sum()) if not _sw_mp.empty else 0.0
                        if (_sw_c_usd + _sw_p_usd) > 0:
                            _sw_pct = _sw_c_usd / (_sw_c_usd + _sw_p_usd) * 100.0
                        else:
                            _c_sw = int((_sw_mc["open_interest"] + _sw_mc["volume"]).sum()) if not _sw_mc.empty else 0
                            _p_sw = int((_sw_mp["open_interest"] + _sw_mp["volume"]).sum()) if not _sw_mp.empty else 0
                            _tot_sw = _c_sw + _p_sw
                            _sw_pct = (_c_sw / _tot_sw * 100.0) if _tot_sw > 0 else 50.0

                        _sw_c_abv = _sw_c[_sw_c["strike"] >= spot_sc - 0.001].sort_values(["prem_oi_usd", "open_interest", "volume"], ascending=False)
                        _sw_p_blw = _sw_p[_sw_p["strike"] <= spot_sc + 0.001].sort_values(["prem_oi_usd", "open_interest", "volume"], ascending=False)
                        _sw_call_st = float(_sw_c_abv.iloc[0]["strike"]) if not _sw_c_abv.empty else _near_call_st
                        _sw_put_st = float(_sw_p_blw.iloc[0]["strike"]) if not _sw_p_blw.empty else _near_put_st
                        _sw_top_co = _sw_c.sort_values(["prem_oi_usd", "open_interest"], ascending=False).iloc[0] if not _sw_c.empty else _top_co
                        _sw_top_po = _sw_p.sort_values(["prem_oi_usd", "open_interest"], ascending=False).iloc[0] if not _sw_p.empty else _top_po

                        if _sw_pct >= 58:
                            _sc_acc, _sc_bdr, _sc_bg = "#2ecc71", "rgba(46,204,113,0.45)", "rgba(46,204,113,0.06)"
                            _sc_title = f"🟢 LECTURA DEL FLUJO ({_sw_tag}): POSICIONAMIENTO ALCISTA"
                        elif _sw_pct <= 42:
                            _sc_acc, _sc_bdr, _sc_bg = "#ff4d4d", "rgba(255,77,77,0.45)", "rgba(255,77,77,0.06)"
                            _sc_title = f"🔴 LECTURA DEL FLUJO ({_sw_tag}): COBERTURA / SESGO BAJISTA"
                        else:
                            _sc_acc, _sc_bdr, _sc_bg = "#f0b90b", "rgba(240,185,11,0.45)", "rgba(240,185,11,0.06)"
                            _sc_title = f"🟡 LECTURA DEL FLUJO ({_sw_tag}): POSICIONAMIENTO MIXTO"

                        _l1 = f"<b>• Niveles Institucionales:</b> Call principal {_fmt_sc_row(_sw_top_co, 'oi')} · Put principal {_fmt_sc_row(_sw_top_po, 'oi')}{_sp_note}."
                        if _sw_call_st > 0:
                            _l2 = f"<b>• Plan Long Swing:</b> Buscar entradas en retrocesos ordenados apuntando a la zona de Calls en <b>${_sw_call_st:g}</b> (tomar parciales ahí)."
                        else:
                            _l2 = f"<b>• Plan Long Swing:</b> Sin objetivo Call dominante cerca del precio en {_sw_rng}; prioriza gestión de riesgo estricta."
                        if _sw_put_st > 0:
                            _l3 = f"<b>• Plan Short / Defensa:</b> El nivel <b>${_sw_put_st:g}</b> actúa como piso/cobertura institucional; perderlo en cierre diario invalida el rebote."
                        else:
                            _l3 = f"<b>• Plan Short / Defensa:</b> Sin muro Put fuerte cerca del precio en {_sw_rng}; revisa Largo Plazo para pisos estructurales."

                    elif horizon_key == "leaps":
                        _tot_lo = _c_oi_sum + _p_oi_sum
                        _lo_c_pct = (_c_oi_sum / _tot_lo * 100.0) if _tot_lo > 0 else 50.0
                        if _lo_c_pct >= 62:
                            _sc_acc, _sc_bdr, _sc_bg = "#2ecc71", "rgba(46,204,113,0.45)", "rgba(46,204,113,0.06)"
                        elif _lo_c_pct <= 38:
                            _sc_acc, _sc_bdr, _sc_bg = "#ff4d4d", "rgba(255,77,77,0.45)", "rgba(255,77,77,0.06)"
                        else:
                            _sc_acc, _sc_bdr, _sc_bg = "#58a6ff", "rgba(88,166,255,0.45)", "rgba(88,166,255,0.06)"
                        _sc_title = "🏛️ LECTURA DEL FLUJO (LARGO PLAZO >60d): MAPA ESTRUCTURAL DE FONDOS"
                        _l1 = f"<b>• Pisos Macro (Puts):</b> Mayor cobertura/soporte de fondos en {_fmt_sc_row(_top_po, 'oi')}."
                        _l2 = f"<b>• Techos / Objetivos Macro (Calls):</b> Mayor acumulación alcista en {_fmt_sc_row(_top_co, 'oi')}."
                        _l3 = "<b>• Cómo usarlo:</b> Úsalo como mapa de tendencia y zonas clave a meses (aquí manda <b>OI + Delta</b>; no usar para scalping de hoy)."

                    else:
                        _all_near = df_top[(df_top["delta"].abs() >= 0.10) | (df_top["prem_vol_usd"] >= 50000.0) | (df_top["prem_oi_usd"] >= 100000.0)].copy()
                        if _all_near.empty:
                            _all_near = df_top.copy()
                        _all_c = _all_near[_all_near["contract_type"] == "call"]
                        _all_p = _all_near[_all_near["contract_type"] == "put"]
                        _all_c_usd = float((_all_c["prem_oi_usd"] + _all_c["prem_vol_usd"]).sum()) if not _all_c.empty else 0.0
                        _all_p_usd = float((_all_p["prem_oi_usd"] + _all_p["prem_vol_usd"]).sum()) if not _all_p.empty else 0.0
                        if (_all_c_usd + _all_p_usd) > 0:
                            _all_c_pct = _all_c_usd / (_all_c_usd + _all_p_usd) * 100.0
                        else:
                            _tot_all = _c_oi_sum + _p_oi_sum + _c_vol_sum + _p_vol_sum
                            _all_c_pct = ((_c_oi_sum + _c_vol_sum) / _tot_all * 100.0) if _tot_all > 0 else 50.0
                        if _all_c_pct >= 58:
                            _sc_acc, _sc_bdr, _sc_bg = "#2ecc71", "rgba(46,204,113,0.45)", "rgba(46,204,113,0.06)"
                            _sc_title = "🟢 LECTURA DEL FLUJO (CADENA COMPLETA): DOMINAN CALLS ($ REAL)"
                        elif _all_c_pct <= 42:
                            _sc_acc, _sc_bdr, _sc_bg = "#ff4d4d", "rgba(255,77,77,0.45)", "rgba(255,77,77,0.06)"
                            _sc_title = "🔴 LECTURA DEL FLUJO (CADENA COMPLETA): DOMINAN PUTS / COBERTURAS ($ REAL)"
                        else:
                            _sc_acc, _sc_bdr, _sc_bg = "#f0b90b", "rgba(240,185,11,0.45)", "rgba(240,185,11,0.06)"
                            _sc_title = "🟡 LECTURA DEL FLUJO (CADENA COMPLETA): FLUJO EQUILIBRADO"

                        _l1 = f"<b>• Muro Call Principal:</b> Mayor OI en {_fmt_sc_row(_top_co, 'oi')} · Mayor Vol hoy en {_fmt_sc_row(_top_cv, 'vol')}."
                        _l2 = f"<b>• Muro Put Principal:</b> Mayor OI en {_fmt_sc_row(_top_po, 'oi')} · Mayor Vol hoy en {_fmt_sc_row(_top_pv, 'vol')}."
                        _l3 = (
                            f"<b>• Guía Rápida:</b> Spot actual en <b>${spot_sc:.2f}</b>{_sp_note} — usa <b>⚡ Hoy (0d)</b> para scalping de hoy, <b>🔥 Corto (1–3d)</b> para el próximo vencimiento y <b>📈 Swing (8–30d)</b> / <b>🗓️ Medio (31–60d)</b> para semanas."
                        )

                    if horizon_key == "0d":
                        _sc_g_simple = (
                            f"Esta vista filtra <b>únicamente contratos que vencen HOY (0 DTE)</b>, sin ruido de otros vencimientos. "
                            f"El precio actual está en <b>${spot_sc:.2f}</b>. Aquí ves el GEX real que vence hoy, dónde están cerrando/vendiendo Puts o Calls "
                            "y las etiquetas <b>🔥 Nuevo</b> (dinero fresco), <b>🚨 Extremo</b> (≥ $50K en OTM) y <b>🔀 Spread</b>."
                        )
                        _sc_g_long = (
                            f"Si el precio respeta el soporte 0d (<b>${_in_put_st:g}</b>) y ves que el GEX negativo de esos Puts se encoge (toma de ganancias) mientras entran Calls (<b>🔥 Nuevo</b>), busca rebote hacia <b>${_in_call_st:g}</b>."
                            if (_in_put_st > 0 and _in_call_st > 0) else
                            "Espera a que los Puts 0d empiecen a soltar presión (GEX negativo bajando) y entre flujo nuevo real en Calls cercanos antes de entrar."
                        )
                        _sc_g_short = (
                            f"Si pierde el soporte 0d (<b>${_in_put_st:g}</b>) con Puts aumentando volumen y GEX negativo, la caída suele acelerar rápido hacia el siguiente imán Put."
                            if _in_put_st > 0 else
                            "Si dominan Puts 0d nuevos con dinero fuerte y rompe mínimos del día, prioriza protección o cortos tras rechazo."
                        )
                        _sc_g_mistake = (
                            "No persigas contratos 0d con <b>Delta 0.00–0.06</b> tarde en el día: el decaimiento por tiempo (theta) los quema en minutos si el precio se frena. Evita perseguir en los últimos 30 minutos de sesión."
                        )
                    elif horizon_key == "1_3d":
                        _sc_g_simple = (
                            f"Esta vista aísla contratos de <b>1 a 3 días (próximo 1–2 días hábiles, incluido lunes cuando es viernes)</b> alrededor de <b>${spot_sc:.2f}</b>. "
                            "Muestra hacia dónde están <b>rolando</b> los traders el dinero hoy para mañana o el siguiente vencimiento."
                        )
                        _sc_g_long = (
                            f"Si ves acumulación fresca en Calls 1–3d sobre <b>${_in_call_st:g}</b> mientras el precio sostiene soporte en <b>${_in_put_st:g}</b>, suele anticipar continuación o rebote para la próxima sesión."
                            if (_in_put_st > 0 and _in_call_st > 0) else
                            "Busca strikes con Vol/OI ≥ 1.0x (🔥 Nuevo) en Calls 1–3d: tienen mejor equilibrio entre movimiento rápido y menos desgaste por tiempo que el 0d."
                        )
                        _sc_g_short = (
                            f"Si entran Puts nuevos fuertes en <b>${_in_put_st:g}</b> (1–3d) y hoy se pierde ese nivel, el sesgo bajista suele continuar en la siguiente apertura."
                            if _in_put_st > 0 else
                            "Vigila si el flujo de Puts se está moviendo a strikes más bajos para mañana/lunes: es señal clara de cobertura defensiva."
                        )
                        _sc_g_mistake = (
                            "No confundas un cierre de posición de ayer con dinero nuevo: revisa siempre que el <b>Vol/OI ≥ 1.0x</b> (🔥 Nuevo) y que el contrato tenga <b>|Delta| ≥ 0.10</b>."
                        )
                    elif horizon_key in ("4_7d", "intra"):
                        _sc_g_simple = (
                            f"Esta vista filtra opciones de <b>4 a 7 días (vencimiento semanal)</b> alrededor de <b>${spot_sc:.2f}</b>. "
                            "Separa las apuestas y coberturas de la <b>próxima semana</b> para que no ensucien tu lectura de hoy (0d), mostrando dinero nuevo (<b>🔥 Nuevo</b>) y alertas <b>🚨 Extremo</b>."
                        )
                        _sc_g_long = (
                            f"Si hoy hay presión bajista pero en 4–7d ves escaleras de Calls nuevos (<b>${_in_call_st:g}</b>) con soporte en <b>${_in_put_st:g}</b>, los traders están comprando tiempo para un rebote en los próximos días."
                            if (_in_put_st > 0 and _in_call_st > 0) else
                            "Usa el flujo semanal 4–7d para entradas de 2 a 5 días con menos riesgo de theta que el 0d."
                        )
                        _sc_g_short = (
                            f"Si aparecen Puts nuevos fuertes en <b>${_in_put_st:g}</b> o alertas <b>🚨 Extremo</b> en Puts 7d, indica que se están cubriendo contra una caída más profunda esta semana."
                            if _in_put_st > 0 else
                            "Atento a ratios Vol/OI gigantes en Puts semanales: suelen marcar coberturas institucionales contra eventos o rupturas técnicas."
                        )
                        _sc_g_mistake = (
                            "Un flujo fuerte a 7d no obliga al precio a moverse hoy mismo: úsalo para dar contexto de dirección semanal y confirma tu punto de entrada en <b>⚡ Hoy (0d)</b>."
                        )
                    elif horizon_key in ("swing_30", "swing"):
                        _sc_g_simple = (
                            "Aquí ves apuestas institucionales de <b>8 a 30 días (vencimiento mensual / OPEX)</b>, sin el ruido nervioso del intradía. "
                            "Muestra dónde los fondos grandes acumulan contratos (<b>OI</b>) o arman <b>🔀 Spreads</b> para las próximas 2 a 4 semanas."
                        )
                        _sc_g_long = (
                            f"Para operaciones de 1 a 3 semanas, busca entradas en retrocesos sobre soportes diarios apuntando al muro Call mensual en <b>${_sw_call_st:g}</b>."
                            if _sw_call_st > 0 else
                            "Espera confirmación en vela diaria y acumulación en Calls 8–30d antes de abrir posiciones Swing."
                        )
                        _sc_g_short = (
                            f"Vigila el muro Put mensual en <b>${_sw_put_st:g}</b>: si el precio cierra el día debajo de ese nivel, la estructura alcista de este mes se debilita."
                            if _sw_put_st > 0 else
                            "Revisa si aparecen Puts grandes con Vol/OI ≥ 1.0x en 8–30d; suelen avisar coberturas fuertes para el OPEX mensual."
                        )
                        _sc_g_mistake = (
                            "No uses esta tabla para entradas de 5 minutos: los niveles de 8–30d se confirman en <b>velas de 1 hora o cierres diarios</b>, no con mechas rápidas."
                        )
                    elif horizon_key == "swing_60":
                        _sc_g_simple = (
                            "Aquí ves posicionamiento institucional de <b>31 a 60 días (1 a 2 meses)</b>: suele reflejar apuestas de mediano plazo, "
                            "movimientos rumbo a reportes (earnings) o coberturas bimestrales de fondos."
                        )
                        _sc_g_long = (
                            f"Para trades de varias semanas, usa el muro Call en <b>${_sw_call_st:g}</b> como zona objetivo de mediano plazo y cobra parciales al acercarse."
                            if _sw_call_st > 0 else
                            "Combina el OI acumulado en 31–60d con tendencia diaria/semanal para confirmar dirección de mediano plazo."
                        )
                        _sc_g_short = (
                            f"El muro Put en <b>${_sw_put_st:g}</b> marca dónde los fondos compraron seguro para el próximo par de meses; perderlo en cierre semanal es alerta seria."
                            if _sw_put_st > 0 else
                            "Si dominan Puts en 31–60d con prima alta en $, mantén stops disciplinados en posiciones largas de varias semanas."
                        )
                        _sc_g_mistake = (
                            "No confundas coberturas bimestrales (31–60d) con urgencia de hoy: aquí manda la tendencia diaria/semanal y el <b>OI acumulado</b>."
                        )
                    elif horizon_key == "leaps":
                        _sc_g_simple = (
                            "Los contratos de <b>más de 60 días (LEAPS)</b> son el mapa de largo plazo de los grandes fondos. "
                            "Aquí manda el <b>OI</b> (dinero acumulado) y el <b>Delta</b>, no el movimiento de hoy."
                        )
                        _sc_g_long = (
                            "Úsalo para saber dónde están los <b>objetivos macro</b> de varios meses (los mayores Call OI) y dónde los fondos suelen acumular si el precio cae a sus pisos."
                        )
                        _sc_g_short = (
                            "Los mayores <b>Put OI</b> a varios meses marcan los seguros estructurales de los fondos: si el precio se acerca ahí en una caída grande, suelen defenderlo con fuerza o reajustar todo si se rompe."
                        )
                        _sc_g_mistake = (
                            "Nunca uses contratos LEAPS (>60d) para hacer scalping hoy: su impacto diario es lento, sirven solo como brújula de tendencia mayor."
                        )
                    else:
                        _sc_g_simple = (
                            f"Esta vista junta <b>toda la cadena completa</b> (Hoy + Corto + Semanal + Swing + Medio + Largo) para darte la foto general de los muros más grandes del ticker alrededor de <b>${spot_sc:.2f}</b>."
                        )
                        _sc_g_long = (
                            "Identifica aquí los techos y pisos más gigantes del mercado y luego cámbiate a <b>⚡ Hoy (0d)</b> / <b>🔥 Corto (1–3d)</b> para entradas rápidas o <b>📈 Swing (8–30d)</b> para semanas."
                        )
                        _sc_g_short = (
                            "Si el sesgo en dinero real ($) marca dominio fuerte de Puts y coincide con <b>Gamma-</b> arriba, mantén cautela con compras largas hasta ver soporte confirmado."
                        )
                        _sc_g_mistake = (
                            "No mezcles vencimientos al operar: un muro enorme a 200 días no te protege en un trade de hoy. Usa esta pestaña como mapa general y ejecuta mirando <b>⚡ Hoy (0d)</b> o <b>🔥 Corto (1–3d)</b>."
                        )

                    _sc_guide_html = _help_folder_html(_sc_g_simple, _sc_g_long, _sc_g_short, _sc_g_mistake)
                    _sc_box_html = (
                        f'<div style="background:{_sc_bg};border:1px solid {_sc_bdr};border-left:4px solid {_sc_acc};'
                        f'border-radius:8px;padding:10px 14px;margin:8px 0 6px 0;">'
                        f'<div style="color:{_sc_acc};font-size:13px;font-weight:800;margin-bottom:5px;letter-spacing:0.2px;">{_sc_title}</div>'
                        f'<div style="color:#d0d7de;font-size:12.5px;line-height:1.58;">'
                        f'{_l1}<br>{_l2}<br>{_l3}'
                        f'</div>{_sc_guide_html}</div>'
                    )
                    st.markdown(_sc_box_html, unsafe_allow_html=True)
                    st.caption(footnote_txt)

                source_tag = "Cadena completa" if using_full_chain else "Fechas seleccionadas"
                strike_tag = ""
                if sc_strike_active:
                    tot_oi_s = int(df_contracts["open_interest"].sum()) if not df_contracts.empty else 0
                    tot_vol_s = int(df_contracts["volume"].sum()) if not df_contracts.empty else 0
                    strike_tag = f" · <span style='color:#fbbf24;'>Strikes {sc_strike_label} (Total OI: {tot_oi_s:,} · Vol: {tot_vol_s:,})</span>"

                tab_sc_all, tab_sc_0d, tab_sc_1_3d, tab_sc_4_7d, tab_sc_sw30, tab_sc_sw60, tab_sc_leaps = st.tabs([
                    "🌐 Todos",
                    "⚡ Hoy (0d)",
                    "🔥 Corto (1–3d)",
                    "📅 Semanal (4–7d)",
                    "📈 Swing (8–30d)",
                    "🗓️ Medio (31–60d)",
                    "🏛️ Largo (>60d)",
                ])

                with tab_sc_all:
                    df_sc_all = df_contracts.nlargest(sc_top_n, "oi_vol_sum")
                    _render_contract_scanner_tab(
                        df_sc_all,
                        f"<b>🌐 Vista Completa (Top {sc_top_n} OI + Volume)</b> · Todos los vencimientos combinados{strike_tag}",
                        f"Top {len(df_sc_all)} · {source_tag}",
                        "💡 **~** en GEX = estimado con Volume de hoy porque `OI = 0` (mañana pasa a GEX oficial). Cajitas llenas = Top 3 Volume (verde Calls / rojo Puts) · Bordes = Top 3 OI (cian Calls / ámbar Puts) · **🔀 Spread** = mismo tipo/DTE y volumen espejo.",
                        horizon_key="all",
                    )

                with tab_sc_0d:
                    df_sc_0d = df_contracts[df_contracts["dte"] <= 0].nlargest(sc_top_n, "intra_score")
                    _next_dtes_0d = df_contracts[df_contracts["dte"] > 0]["dte"] if not df_contracts.empty else pd.Series(dtype=int)
                    if sc_strike_active:
                        _empty_0d_msg = f"No hay contratos 0d hoy para los strikes {sc_strike_label}."
                    elif not _next_dtes_0d.empty:
                        _min_nd = int(_next_dtes_0d.min())
                        _next_tab_hint = "🔥 Corto (1–3d)" if _min_nd <= 3 else ("📅 Semanal (4–7d)" if _min_nd <= 7 else "📈 Swing (8–30d)")
                        _empty_0d_msg = f"Este ticker no tiene vencimiento 0d hoy — el próximo vencimiento es en **{_min_nd}d** (revisa **{_next_tab_hint}**)."
                    else:
                        _empty_0d_msg = "No hay contratos con vencimiento 0d hoy para el ticker seleccionado."
                    _render_contract_scanner_tab(
                        df_sc_0d,
                        f"<b>⚡ Hoy / Scalping (0 DTE)</b> · Solo contratos que vencen hoy + GEX del día{strike_tag}",
                        f"Top {len(df_sc_0d)} · 0 DTE · {source_tag}",
                        "💡 Puro **0 DTE (Hoy)**: mandan **Volume**, **Vol/OI ≥ 1.0x** y **GEX** del día sin ruido de otros vencimientos.",
                        horizon_key="0d",
                        empty_msg=_empty_0d_msg,
                    )

                with tab_sc_1_3d:
                    df_sc_1_3d = df_contracts[(df_contracts["dte"] >= 1) & (df_contracts["dte"] <= 3)].nlargest(sc_top_n, "intra_score")
                    _render_contract_scanner_tab(
                        df_sc_1_3d,
                        f"<b>🔥 Corto Plazo (1–3 DTE)</b> · Rolls inmediatos y próximo vencimiento (mañana / lunes){strike_tag}",
                        f"Top {len(df_sc_1_3d)} · 1–3 DTE · {source_tag}",
                        "💡 En **1–3 DTE** ves hacia dónde rolan las posiciones para el próximo 1–2 días hábiles (incluye lunes cuando hoy es viernes).",
                        horizon_key="1_3d",
                    )

                with tab_sc_4_7d:
                    df_sc_4_7d = df_contracts[(df_contracts["dte"] >= 4) & (df_contracts["dte"] <= 7)].nlargest(sc_top_n, "intra_score")
                    _render_contract_scanner_tab(
                        df_sc_4_7d,
                        f"<b>📅 Semanal (4–7 DTE)</b> · Posicionamiento y coberturas para la próxima semana{strike_tag}",
                        f"Top {len(df_sc_4_7d)} · 4–7 DTE · {source_tag}",
                        "💡 En **4–7 DTE** ves apuestas direccionales y coberturas de la próxima semana sin contaminar el scalping de 0d.",
                        horizon_key="4_7d",
                    )

                with tab_sc_sw30:
                    df_sc_sw30 = df_contracts[(df_contracts["dte"] >= 8) & (df_contracts["dte"] <= 30)].nlargest(sc_top_n, "oi_vol_sum")
                    _render_contract_scanner_tab(
                        df_sc_sw30,
                        f"<b>📈 Swing / Mensual (8–30 DTE)</b> · Posicionamiento de 2–4 semanas, OPEX y Spreads{strike_tag}",
                        f"Top {len(df_sc_sw30)} · 8–30 DTE · {source_tag}",
                        "💡 Ideal para detectar apuestas institucionales mensuales (OPEX) y **🔀 Spreads** de 2–4 semanas.",
                        horizon_key="swing_30",
                    )

                with tab_sc_sw60:
                    df_sc_sw60 = df_contracts[(df_contracts["dte"] >= 31) & (df_contracts["dte"] <= 60)].nlargest(sc_top_n, "oi_vol_sum")
                    _render_contract_scanner_tab(
                        df_sc_sw60,
                        f"<b>🗓️ Mediano Plazo (31–60 DTE)</b> · Posicionamiento bimestral, earnings y coberturas{strike_tag}",
                        f"Top {len(df_sc_sw60)} · 31–60 DTE · {source_tag}",
                        "💡 Ideal para seguir acumulación institucional a 1–2 meses (manda **OI + prima en USD** y **🔀 Spreads**).",
                        horizon_key="swing_60",
                    )

                with tab_sc_leaps:
                    df_sc_leaps = df_contracts[df_contracts["dte"] > 60].nlargest(sc_top_n, "oi_vol_sum")
                    _render_contract_scanner_tab(
                        df_sc_leaps,
                        f"<b>🏛️ Largo Plazo / LEAPS (&gt;60 DTE)</b> · Muros estructurales y coberturas de fondos{strike_tag}",
                        f"Top {len(df_sc_leaps)} · >60 DTE · {source_tag}",
                        "💡 Úsalos como **mapa macro** de pisos y techos institucionales a varios meses (aquí manda **OI + Delta** más que el GEX diario).",
                        horizon_key="leaps",
                    )

                # Fila 6.5: Detector en Vivo — Volumen Calls vs Puts por Strike y Cierre/Venta de Puts (pegado al Scanner 0d)
                if not df_contracts_unfiltered.empty:
                    st.markdown(
                        "<h3 class='custom-header' style='margin-top:18px;margin-bottom:8px;'>⚡ Detector en Vivo: Calls vs Puts y Cierre de Puts</h3>",
                        unsafe_allow_html=True,
                    )
                    _has_0d_det = bool((df_contracts_unfiltered["dte"] <= 0).any())
                    _has_1_3d_det = bool(((df_contracts_unfiltered["dte"] >= 1) & (df_contracts_unfiltered["dte"] <= 3)).any())
                    _det_opts = ["0d (Hoy)", "1–3d", "0–7d"]
                    _det_def_idx = 0 if _has_0d_det else (1 if _has_1_3d_det else 2)

                    c_det1, c_det2, c_det3 = st.columns([2.0, 2.5, 1.5])
                    with c_det1:
                        _det_h_lbl = st.selectbox(
                            "Horizonte Detector",
                            _det_opts,
                            index=_det_def_idx,
                            key=f"pv_det_h_{ticker}",
                            label_visibility="collapsed",
                        )
                    with c_det2:
                        st.markdown(
                            "<div style='padding-top:7px;font-size:12px;color:#8b949e;'>"
                            "Compara el volumen y Delta actual contra la lectura anterior para detectar <b>cierre/venta de Puts</b>."
                            "</div>",
                            unsafe_allow_html=True,
                        )
                    with c_det3:
                        if st.button("🔄 Actualizar Ahora", use_container_width=True, key="pv_det_refresh_btn"):
                            st.cache_data.clear()
                            st.session_state.force_refresh = True
                            st.rerun()

                    if _det_h_lbl == "0d (Hoy)":
                        _df_det = df_contracts_unfiltered[df_contracts_unfiltered["dte"] <= 0].copy()
                    elif _det_h_lbl == "1–3d":
                        _df_det = df_contracts_unfiltered[(df_contracts_unfiltered["dte"] >= 1) & (df_contracts_unfiltered["dte"] <= 3)].copy()
                    else:
                        _df_det = df_contracts_unfiltered[df_contracts_unfiltered["dte"] <= 7].copy()

                    if _df_det.empty:
                        st.info(f"No hay contratos activos en **{_det_h_lbl}** para {ticker}. Cambia el selector a **1–3d** o **0–7d**.")
                    else:
                        # Agrupar por strike alrededor del Spot (±12%, o los 8 más cercanos/activos)
                        _near_det = _df_det[
                            (_df_det["strike"] >= spot_sc * 0.88) & (_df_det["strike"] <= spot_sc * 1.12)
                        ].copy()
                        if _near_det.empty:
                            _near_det = _df_det.copy()

                        _strike_rows = []
                        for _st_v, _grp in _near_det.groupby("strike"):
                            _gc = _grp[_grp["contract_type"] == "call"]
                            _gp = _grp[_grp["contract_type"] == "put"]
                            _cv = int(_gc["volume"].sum())
                            _pv = int(_gp["volume"].sum())
                            _co = int(_gc["open_interest"].sum())
                            _po = int(_gp["open_interest"].sum())
                            _pd_val = float(_gp.sort_values(["volume", "open_interest"], ascending=False).iloc[0]["delta"]) if not _gp.empty else 0.0
                            _cd_val = float(_gc.sort_values(["volume", "open_interest"], ascending=False).iloc[0]["delta"]) if not _gc.empty else 0.0
                            _ng_v = float(_grp["net_gex"].sum())
                            _dist_s = abs(float(_st_v) - spot_sc)
                            _strike_rows.append({
                                "strike": float(_st_v),
                                "call_vol": _cv,
                                "put_vol": _pv,
                                "tot_vol": _cv + _pv,
                                "call_oi": _co,
                                "put_oi": _po,
                                "put_delta": _pd_val,
                                "call_delta": _cd_val,
                                "net_gex": _ng_v,
                                "dist": _dist_s,
                            })

                        _df_st = pd.DataFrame(_strike_rows)
                        # Seleccionar hasta 7 strikes clave (combina los más cercanos al Spot + mayor volumen)
                        if len(_df_st) > 7:
                            _closest_3 = _df_st.nsmallest(3, "dist")
                            _top_vol_5 = _df_st.nlargest(5, "tot_vol")
                            _df_st = pd.concat([_closest_3, _top_vol_5]).drop_duplicates(subset=["strike"])
                            if len(_df_st) > 7:
                                _df_st = _df_st.nlargest(7, "tot_vol")
                        _df_st = _df_st.sort_values("strike", ascending=True).reset_index(drop=True)

                        # Snapshot en session_state para comparar lectura anterior vs actual
                        if "pv_det_snaps" not in st.session_state:
                            st.session_state["pv_det_snaps"] = {}
                        _snap_key = f"{ticker}|{_det_h_lbl}"
                        _curr_map = {
                            round(float(r["strike"]), 4): {
                                "call_vol": int(r["call_vol"]),
                                "put_vol": int(r["put_vol"]),
                                "put_delta": float(r["put_delta"]),
                                "call_delta": float(r["call_delta"]),
                                "net_gex": float(r["net_gex"]),
                            }
                            for _, r in _df_st.iterrows()
                        }
                        _curr_snap = {
                            "spot": float(spot_sc),
                            "time": now_ca_str(),
                            "tot_vol": int(_df_st["tot_vol"].sum()),
                            "strikes": _curr_map,
                        }
                        _snap_entry = st.session_state["pv_det_snaps"].get(_snap_key)
                        if _snap_entry is None:
                            st.session_state["pv_det_snaps"][_snap_key] = {"prev": None, "curr": _curr_snap}
                        else:
                            _old_curr = _snap_entry.get("curr")
                            if _old_curr is not None and (
                                abs(_curr_snap["spot"] - float(_old_curr.get("spot", 0.0))) >= 0.005
                                or _curr_snap["tot_vol"] != int(_old_curr.get("tot_vol", -1))
                            ):
                                _snap_entry["prev"] = _old_curr
                                _snap_entry["curr"] = _curr_snap
                        _prev_snap = st.session_state["pv_det_snaps"][_snap_key].get("prev")

                        # Calcular deltas entre snapshot previo y actual
                        _spot_diff = (spot_sc - float(_prev_snap["spot"])) if _prev_snap else 0.0
                        _d_cvol_tot = 0
                        _d_pvol_tot = 0
                        _closing_put_strikes = []
                        _opening_put_strikes = []
                        _fresh_call_strikes = []

                        _prev_s_map = _prev_snap.get("strikes", {}) if _prev_snap else {}
                        _near_spot_idx = int(_df_st["dist"].idxmin()) if not _df_st.empty else 0
                        _max_bar_vol = max(int(_df_st["call_vol"].max()), int(_df_st["put_vol"].max()), 1)

                        _bar_cols_html = ""
                        for _bi, _br in _df_st.iterrows():
                            _sk = round(float(_br["strike"]), 4)
                            _cv_i = int(_br["call_vol"])
                            _pv_i = int(_br["put_vol"])
                            _pd_i = float(_br["put_delta"])
                            _ps_prev = _prev_s_map.get(_sk)
                            _dc_i = (_cv_i - int(_ps_prev["call_vol"])) if _ps_prev else 0
                            _dp_i = (_pv_i - int(_ps_prev["put_vol"])) if _ps_prev else 0
                            _dpd_abs = (abs(_pd_i) - abs(float(_ps_prev["put_delta"]))) if _ps_prev else 0.0

                            _d_cvol_tot += max(_dc_i, 0)
                            _d_pvol_tot += max(_dp_i, 0)

                            _st_badge_txt = f"Δ {_pd_i:+.2f}" if _pv_i > 0 else "—"
                            _st_badge_clr = "#8b949e"

                            if _prev_snap is not None:
                                if _dp_i > 0 and _spot_diff > 0.01 and _dpd_abs < -0.01:
                                    _st_badge_txt = "💸 Cerrando"
                                    _st_badge_clr = "#2ecc71"
                                    _closing_put_strikes.append(f"<b>${float(_br['strike']):g}</b> (+{_dp_i:,} vol, Δ {_pd_i:+.2f})")
                                elif _dp_i > 0 and _spot_diff < -0.01 and _dpd_abs > 0.01:
                                    _st_badge_txt = "🔴 Put +"
                                    _st_badge_clr = "#ff4d4d"
                                    _opening_put_strikes.append(f"<b>${float(_br['strike']):g}</b> (+{_dp_i:,} vol, Δ {_pd_i:+.2f})")
                                elif _dc_i > 0 and _dc_i >= _dp_i:
                                    _st_badge_txt = "🔥 Calls +"
                                    _st_badge_clr = "#2ecc71"
                                    _fresh_call_strikes.append(f"<b>${float(_br['strike']):g}</b> (+{_dc_i:,} vol)")
                                elif _dp_i > 0:
                                    _st_badge_txt = f"+{_dp_i:,} P"
                                    _st_badge_clr = "#f0b90b"

                            _c_h = max(4, int(round((_cv_i / _max_bar_vol) * 68))) if _cv_i > 0 else 2
                            _p_h = max(4, int(round((_pv_i / _max_bar_vol) * 68))) if _pv_i > 0 else 2
                            _c_lbl = f"{_cv_i/1000:.1f}k" if _cv_i >= 1000 else str(_cv_i)
                            _p_lbl = f"{_pv_i/1000:.1f}k" if _pv_i >= 1000 else str(_pv_i)
                            _dc_tag = f"<span style='color:#4ade80;font-size:10px;'>+{_dc_i:,}</span>" if _dc_i > 0 else ""
                            _dp_tag = f"<span style='color:#f87171;font-size:10px;'>+{_dp_i:,}</span>" if _dp_i > 0 else ""
                            _is_spot_col = (_bi == _near_spot_idx)
                            _st_border = "border-top:2px solid #ffcc00;border-bottom:2px solid #ffcc00;color:#ffcc00;" if _is_spot_col else "border-top:1px solid #30363d;border-bottom:1px solid #30363d;color:#ffffff;"

                            _bar_cols_html += (
                                '<div style="flex:1;min-width:74px;display:flex;flex-direction:column;align-items:center;font-size:11.5px;">'
                                '<div style="height:88px;width:100%;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;gap:1px;">'
                                f'{_dc_tag}'
                                f'<span style="color:#8b949e;font-size:11px;font-variant-numeric:tabular-nums;">{_c_lbl}</span>'
                                f'<div style="width:24px;height:{_c_h}px;background:#2ecc71;opacity:0.88;border-radius:3px 3px 0 0;"></div>'
                                '</div>'
                                f'<div style="width:100%;text-align:center;font-weight:800;padding:3px 0;font-variant-numeric:tabular-nums;{_st_border}">${float(_br["strike"]):g}</div>'
                                '<div style="height:88px;width:100%;display:flex;flex-direction:column;justify-content:flex-start;align-items:center;gap:1px;">'
                                f'<div style="width:24px;height:{_p_h}px;background:#ff4d4d;opacity:0.88;border-radius:0 0 3px 3px;"></div>'
                                f'<span style="color:#8b949e;font-size:11px;font-variant-numeric:tabular-nums;">{_p_lbl}</span>'
                                f'{_dp_tag}'
                                '</div>'
                                f'<div style="margin-top:3px;text-align:center;font-weight:700;font-size:11px;color:{_st_badge_clr};white-space:nowrap;">{_st_badge_txt}</div>'
                                '</div>'
                            )

                        # KPIs combinando Live Flow (FlashAlpha) + Snapshot Δ local
                        _lf_dir_raw = str(lf_summary.get("flow_direction", "no_flow") or "no_flow").lower()
                        _lf_pct_s = float(lf_summary.get("flow_gex_pct_shift", 0.0) or 0.0)
                        _lf_oi_d = int(lf_summary.get("intraday_oi_delta", 0) or 0)

                        if _lf_dir_raw == "bullish":
                            _k_dir_txt, _k_dir_clr = "ALCISTA", "#2ecc71"
                        elif _lf_dir_raw == "bearish":
                            _k_dir_txt, _k_dir_clr = "BAJISTA", "#ff4d4d"
                        elif _lf_dir_raw == "neutral":
                            _k_dir_txt, _k_dir_clr = "NEUTRAL", "#f0b90b"
                        else:
                            _c_tot_d = int(_df_st["call_vol"].sum())
                            _p_tot_d = int(_df_st["put_vol"].sum())
                            if _c_tot_d > _p_tot_d * 1.15:
                                _k_dir_txt, _k_dir_clr = "CALLS DOM.", "#2ecc71"
                            elif _p_tot_d > _c_tot_d * 1.15:
                                _k_dir_txt, _k_dir_clr = "PUTS DOM.", "#ff4d4d"
                            else:
                                _k_dir_txt, _k_dir_clr = "MIXTO", "#f0b90b"

                        if _closing_put_strikes:
                            _k_sig_txt, _k_sig_clr = "💸 Cierre Puts", "#2ecc71"
                            _det_acc = "#2ecc71"
                            _det_msg = (
                                f"<b style='color:#2ecc71;'>Señal de Venta/Cierre de Puts ({_prev_snap['time']} → {_curr_snap['time']}):</b> "
                                f"Subió el volumen Put en {' · '.join(_closing_put_strikes[:3])} <b>mientras el Spot subió ({_spot_diff:+.2f}) y su Delta bajó</b>"
                                + (f" · además entraron Calls en {' · '.join(_fresh_call_strikes[:2])}." if _fresh_call_strikes else ".")
                            )
                        elif _opening_put_strikes:
                            _k_sig_txt, _k_sig_clr = "🔴 Abriendo Puts", "#ff4d4d"
                            _det_acc = "#ff4d4d"
                            _det_msg = (
                                f"<b style='color:#ff4d4d;'>Presión Put activa ({_prev_snap['time']} → {_curr_snap['time']}):</b> "
                                f"Entró volumen Put en {' · '.join(_opening_put_strikes[:3])} <b>mientras el Spot cayó ({_spot_diff:+.2f}) y el Delta Put aumentó</b>. Todavía no muestran cierre."
                            )
                        elif _fresh_call_strikes and _spot_diff >= 0:
                            _k_sig_txt, _k_sig_clr = "🔥 Entrando Calls", "#2ecc71"
                            _det_acc = "#2ecc71"
                            _det_msg = (
                                f"<b style='color:#2ecc71;'>Flujo fresco en Calls ({_prev_snap['time']} → {_curr_snap['time']}):</b> "
                                f"Entradas en {' · '.join(_fresh_call_strikes[:3])} con Spot en <b>${spot_sc:.2f}</b> ({_spot_diff:+.2f})."
                            )
                        elif _prev_snap is None:
                            _k_sig_txt, _k_sig_clr = "⏳ Base lista", "#f0b90b"
                            _det_acc = "#58a6ff"
                            _det_msg = (
                                f"<b>Lectura base guardada ({_curr_snap['time']}):</b> Spot en <b>${spot_sc:.2f}</b>. "
                                "Pulsa <b>🔄 Actualizar Ahora</b> en 1–2 minutos para ver automáticamente dónde entra volumen nuevo (+Δ) y si están <b>cerrando Puts (💸)</b> o <b>abriendo presión (🔴)</b>."
                            )
                        else:
                            _k_sig_txt, _k_sig_clr = "⚖️ En rango", "#f0b90b"
                            _det_acc = "#f0b90b"
                            _det_msg = (
                                f"<b>Sin giro fuerte todavía ({_prev_snap['time']} → {_curr_snap['time']}):</b> "
                                f"Spot <b>${spot_sc:.2f}</b> ({_spot_diff:+.2f}) · Δ Calls +{_d_cvol_tot:,} vs Δ Puts +{_d_pvol_tot:,}."
                            )

                        _spot_delta_html = ""
                        if _prev_snap is not None and abs(_spot_diff) >= 0.005:
                            _sd_clr = "#2ecc71" if _spot_diff > 0 else "#ff4d4d"
                            _spot_delta_html = f" <span style='font-size:12px;color:{_sd_clr};'>({_spot_diff:+.2f})</span>"

                        _gex_s_clr = "#2ecc71" if _lf_pct_s > 0 else ("#ff4d4d" if _lf_pct_s < 0 else "#c9d1d9")
                        _gex_s_txt = f"{_lf_pct_s:+.1f}%" if _lf_dir_raw != "no_flow" else f"Δ Vol {_d_cvol_tot - _d_pvol_tot:+,}"
                        _oi_d_sub = f" <span style='font-size:11px;color:#8b949e;'>(ΔOI {_lf_oi_d:+,})</span>" if _lf_oi_d != 0 else ""

                        _det_html = (
                            '<div style="background:#0d1117;border:1px solid #30363d;border-radius:10px;padding:12px 14px;margin-bottom:10px;">'
                            '<div style="display:grid;grid-template-columns:repeat(4,minmax(110px,1fr));gap:8px;margin-bottom:12px;">'
                            '<div style="background:#161b22;border:1px solid #30363d;border-radius:7px;padding:8px 10px;">'
                            '<div style="color:#8b949e;font-size:11px;">Spot Actual</div>'
                            f'<div style="color:#ffffff;font-size:16px;font-weight:800;margin-top:2px;font-variant-numeric:tabular-nums;">${spot_sc:.2f}{_spot_delta_html}</div>'
                            '</div>'
                            '<div style="background:#161b22;border:1px solid #30363d;border-radius:7px;padding:8px 10px;">'
                            '<div style="color:#8b949e;font-size:11px;">Flujo Live</div>'
                            f'<div style="color:{_k_dir_clr};font-size:16px;font-weight:800;margin-top:2px;">{_k_dir_txt}</div>'
                            '</div>'
                            '<div style="background:#161b22;border:1px solid #30363d;border-radius:7px;padding:8px 10px;">'
                            '<div style="color:#8b949e;font-size:11px;">Live GEX Shift</div>'
                            f'<div style="color:{_gex_s_clr};font-size:16px;font-weight:800;margin-top:2px;font-variant-numeric:tabular-nums;">{_gex_s_txt}{_oi_d_sub}</div>'
                            '</div>'
                            '<div style="background:#161b22;border:1px solid #30363d;border-radius:7px;padding:8px 10px;">'
                            f'<div style="color:#8b949e;font-size:11px;">Señal Puts ({_det_h_lbl})</div>'
                            f'<div style="color:{_k_sig_clr};font-size:16px;font-weight:800;margin-top:2px;">{_k_sig_txt}</div>'
                            '</div>'
                            '</div>'
                            '<div style="display:flex;justify-content:space-between;align-items:center;font-size:11.5px;color:#8b949e;margin-bottom:6px;">'
                            f'<span>Volumen Activo por Strike ({_det_h_lbl}) · borde amarillo = strike más cercano al Spot</span>'
                            '<span><span style="color:#2ecc71;font-weight:700;">■ Calls</span> &nbsp; <span style="color:#ff4d4d;font-weight:700;">■ Puts</span></span>'
                            '</div>'
                            '<div style="display:flex;gap:6px;overflow-x:auto;padding:4px 0 8px 0;">'
                            f'{_bar_cols_html}'
                            '</div>'
                            '</div>'
                        )
                        st.markdown(_det_html, unsafe_allow_html=True)
                        st.markdown(
                            _reading_bar(f"⚡ Detector ({_det_h_lbl})", _det_msg, _det_acc),
                            unsafe_allow_html=True,
                        )
else:
    st.info("💡 Haz clic en 'Descargar Data' para cargar las fechas de expiración disponibles y comenzar.")
