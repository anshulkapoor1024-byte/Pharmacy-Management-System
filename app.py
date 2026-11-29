import streamlit as st
import pandas as pd
import mysql.connector
from mysql.connector import Error
from datetime import date, datetime, timedelta
from decimal import Decimal
import inspect
import hashlib
import hmac
import html
import os
import re
import time

# Full-width widgets: new Streamlit uses width="stretch", older versions use use_container_width=True
try:
    _new_width_api = ("width" in inspect.signature(st.button).parameters
                      and "width" in inspect.signature(st.form_submit_button).parameters
                      and "Width" in str(inspect.signature(st.dataframe).parameters["width"].annotation))
except Exception:
    _new_width_api = False
STRETCH = {"width": "stretch"} if _new_width_api else {"use_container_width": True}

st.set_page_config(
    page_title="Pharmacy Management System",
    page_icon="💊",
    layout="wide",
    initial_sidebar_state="expanded"
)

# =====================================================================
#  COLOR THEMES  (all light, all high-contrast: dark text on light cards)
# =====================================================================
PALETTES = {
    "Green": dict(ink="#10281c", muted="#4a6455", accent_main="#177a43", dark="#0f3d26", side2="#17543a",
                  mint="#e5f5ea", page="#f1f7f3", line="#cfe3d6", line2="#b7d0c0", glow="#3ecf7a",
                  hover="#11663a", rgb="23,122,67", herotext="#d4efdc"),
    "Blue": dict(ink="#0f1f38", muted="#4a5d78", accent_main="#1d5fd0", dark="#12305e", side2="#1b4a8a",
                 mint="#e6eefb", page="#f1f5fb", line="#d0dcee", line2="#b5c6e0", glow="#5aa2ff",
                 hover="#154db0", rgb="29,95,208", herotext="#d6e4fb"),
    "Indigo": dict(ink="#1c1840", muted="#5a5478", accent_main="#5b45c9", dark="#2a1f63", side2="#40318f",
                   mint="#eeeafb", page="#f5f3fb", line="#dad5ee", line2="#c3bce0", glow="#9b8cff",
                   hover="#4a36ad", rgb="91,69,201", herotext="#e0dcfa"),
}

# =====================================================================
#  LOGIN SETTINGS, ROLES AND SESSION HELPERS
# =====================================================================
PBKDF2_ITERATIONS = 200_000   # password hashing strength
MAX_FAILED_ATTEMPTS = 5       # wrong passwords before the account is locked
LOCK_MINUTES = 5              # how long the lock lasts
SESSION_MINUTES = 30          # auto logout after this much inactivity
MAX_PENDING_SIGNUPS = 20      # stop sign-up spam: max requests waiting for approval

# What each role is allowed to do. Change this table to change who can do what.
PERMISSIONS = {
    "admin": {"manage_users", "edit_medicines", "record_purchase", "record_sale", "add_customer"},
    "cashier": {"record_sale", "add_customer"},
}


def current_user():
    return st.session_state.get("auth")


def can(action):
    user = current_user()
    return bool(user) and action in PERMISSIONS.get(user["role"], set())


def logout(reason=None):
    st.session_state.pop("auth", None)
    st.session_state.pop("last_active", None)
    if reason:
        st.session_state["logout_notice"] = reason


# =====================================================================
#  SIDEBAR / DATABASE CONNECTION
# =====================================================================
with st.sidebar:
    st.markdown("## 🏥 Pharmacy Desk")
    _me = current_user()
    if _me:
        st.markdown(
            f'<div class="usercard"><div class="uc-name">👤 {html.escape(_me["full_name"])}</div>'
            f'<div class="uc-role">{html.escape(_me["role"].title())} · @{html.escape(_me["username"])}</div></div>',
            unsafe_allow_html=True)
        st.button("🚪 Log out", on_click=logout, key="logout_btn", **STRETCH)
    st.caption("Database connection")
    db_host = st.text_input("MySQL Host", value="localhost")
    db_user = st.text_input("MySQL Username", value="root")
    db_password = st.text_input("MySQL Password", type="password", help="Password stays in this app session.")
    db_name = st.text_input("Database Name", value="pharmacy_management")
    connect_clicked = st.button("🔌 Test Connection", **STRETCH)
    st.markdown("---")
    st.markdown("### How to use")
    st.caption("1. Connect to MySQL\n\n2. Log in to your account\n\n3. Review stock and expiry alerts\n\n4. Record sales or purchases")
    st.markdown("---")
    theme_name = st.selectbox("🎨 Color theme", list(PALETTES.keys()), index=0)
    st.caption("Low-stock threshold: 10 units")

T = PALETTES[theme_name]

# =====================================================================
#  UI THEME
# =====================================================================
st.markdown(f"""
<style>
:root{{
  --ink:{T['ink']}; --muted:{T['muted']}; --teal:{T['accent_main']}; --teal-dark:{T['dark']};
  --side2:{T['side2']}; --mint:{T['mint']}; --page:{T['page']}; --line:{T['line']}; --line2:{T['line2']};
  --glow:{T['glow']}; --hover:{T['hover']}; --rgb:{T['rgb']}; --herotext:{T['herotext']};
  --red:#b42318; --red-bg:#fdecea; --amber:#8a4b00; --amber-bg:#fff1d6; --green:#166534; --green-bg:#dcf5e4;
}}
</style>
""", unsafe_allow_html=True)

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

/* ---------- base ---------- */
.stApp{background:var(--page);}
.stApp, .stApp button, .stApp input, .stApp textarea{font-family:'Plus Jakarta Sans',system-ui,-apple-system,'Segoe UI',sans-serif;}
header[data-testid="stHeader"]{background:transparent;}
.block-container{max-width:1400px; padding-top:1.6rem; padding-bottom:3rem;}

/* all normal text in the main area is dark (works even if the browser/Streamlit is in dark mode) */
.block-container :where(p, li, label, span, div[data-testid="stMarkdownContainer"]){color:var(--ink) !important;}
.block-container :where(h1,h2,h3,h4,h5){color:var(--teal-dark) !important; font-weight:800; letter-spacing:-.01em;}
.block-container [data-testid="stCaptionContainer"],
.block-container [data-testid="stCaptionContainer"] *{color:var(--muted) !important; font-size:.92rem;}
.block-container hr{border-color:var(--line);}

/* ---------- hero ---------- */
.hero{display:flex; justify-content:space-between; align-items:center; gap:24px; flex-wrap:wrap;
  background:radial-gradient(circle at 92% 0%, rgba(255,255,255,.16) 0, rgba(255,255,255,0) 42%),
             linear-gradient(120deg, var(--teal-dark) 0%, var(--side2) 100%);
  border-radius:22px; padding:30px 36px; margin-bottom:24px;
  border-bottom:5px solid var(--glow); box-shadow:0 14px 32px rgba(var(--rgb),.22);}
.block-container .hero h1{color:#ffffff !important; font-size:2.1rem; font-weight:800; margin:0 0 6px 0; padding:0;}
.block-container .hero p{color:var(--herotext) !important; font-size:1.02rem; margin:0;}
.hero-meta{display:flex; flex-direction:column; align-items:flex-end; gap:8px;}
.block-container .hero .hero-date{color:#ffffff !important; font-weight:700; font-size:1rem;}
.block-container .hero .chip{background:rgba(255,255,255,.14); border:1px solid rgba(255,255,255,.38);
  color:#ffffff !important; padding:5px 14px; border-radius:999px; font-size:.88rem; font-weight:600;}

/* ---------- section headings ---------- */
.sec{border-left:5px solid var(--teal); padding-left:14px; margin:36px 0 14px 0;}
.block-container .sec h2{font-size:1.4rem; margin:0; padding:0; line-height:1.3;}
.block-container .sec p{color:var(--muted) !important; margin:2px 0 0 0; font-size:.95rem;}

/* ---------- KPI cards ---------- */
.kpi{background:#ffffff; border:1px solid var(--line); border-left:6px solid var(--teal);
  border-radius:16px; padding:16px 18px; box-shadow:0 6px 16px rgba(var(--rgb),.08); min-height:122px;}
.kpi-danger{border-left-color:var(--red);}
.kpi-warn{border-left-color:#e08a00;}
.kpi-good{border-left-color:#1a9a55;}
.block-container .kpi .kpi-label{color:var(--muted) !important; font-weight:700; font-size:.92rem;}
.block-container .kpi .kpi-value{color:var(--teal-dark) !important; font-weight:800; font-size:2rem; line-height:1.25; margin:2px 0;}
.block-container .kpi-danger .kpi-value{color:var(--red) !important;}
.block-container .kpi-warn .kpi-value{color:var(--amber) !important;}
.block-container .kpi .kpi-note{color:var(--muted) !important; font-size:.85rem;}

/* ---------- welcome card ---------- */
.welcome{background:#ffffff; border:1px solid var(--line); border-radius:18px; padding:26px 30px; max-width:760px;
  box-shadow:0 6px 16px rgba(var(--rgb),.08);}
.block-container .welcome h3{margin:0 0 8px 0;}
.welcome ol{margin:10px 0 14px 0; padding-left:22px;}
.welcome li{margin:5px 0; font-weight:500;}

/* ---------- forms, expanders, tabs ---------- */
.block-container [data-testid="stForm"]{background:#ffffff; border:1px solid var(--line); border-radius:16px; padding:18px 20px;}
.block-container [data-testid="stExpander"]{background:#ffffff; border:1px solid var(--line); border-radius:16px; overflow:hidden;}
.block-container [data-testid="stExpander"] summary,
.block-container [data-testid="stExpander"] summary *{color:var(--teal-dark) !important; font-weight:700;}
.block-container [data-testid="stExpander"] summary svg{fill:var(--teal-dark) !important; color:var(--teal-dark) !important;}

.block-container [data-baseweb="tab-list"]{gap:6px;}
.block-container button[data-baseweb="tab"]{border-radius:10px 10px 0 0; padding:10px 18px;}
.block-container button[data-baseweb="tab"] p{color:var(--muted) !important; font-weight:700; font-size:1rem;}
.block-container button[data-baseweb="tab"][aria-selected="true"]{background:var(--mint) !important;}
.block-container button[data-baseweb="tab"][aria-selected="true"] p{color:var(--teal) !important;}
.block-container [data-baseweb="tab-highlight"]{background-color:var(--teal) !important; height:3px;}
.block-container [data-baseweb="tab-border"]{background-color:var(--line) !important;}

/* ---------- inputs ---------- */
.block-container [data-testid="stWidgetLabel"] *, .block-container label *{color:var(--ink) !important; font-weight:600;}
.block-container [data-baseweb="input"], .block-container [data-baseweb="base-input"],
.block-container [data-baseweb="select"] > div, .block-container [data-baseweb="textarea"]{
  background:#ffffff !important; border-color:var(--line2) !important; border-radius:10px !important;}
.block-container input, .block-container textarea{color:var(--ink) !important; -webkit-text-fill-color:var(--ink) !important; background:#ffffff !important;}
.block-container input::placeholder{color:#7a8c82 !important; -webkit-text-fill-color:#7a8c82 !important;}
.block-container [data-baseweb="select"] *{color:var(--ink) !important;}
.block-container [data-baseweb="select"] svg{fill:var(--muted) !important;}
.block-container [data-testid="stNumberInputContainer"] button{background:var(--mint) !important;}
.block-container [data-testid="stNumberInputContainer"] button svg{fill:var(--ink) !important;}
.block-container input:focus{outline:none;}
.block-container [data-baseweb="input"]:focus-within, .block-container [data-baseweb="select"] > div:focus-within{
  border-color:var(--teal) !important; box-shadow:0 0 0 3px rgba(var(--rgb),.2) !important;}
/* dropdown lists (rendered outside the main container) */
[data-baseweb="popover"] [data-baseweb="menu"], [data-baseweb="popover"] ul{background:#ffffff !important;}
[data-baseweb="popover"] [role="option"], [data-baseweb="popover"] [role="option"] *{color:#1a1a1a !important;}
[data-baseweb="popover"] [role="option"]:hover, [data-baseweb="popover"] [aria-selected="true"]{background:var(--mint) !important;}

/* ---------- buttons ---------- */
.block-container [data-testid="stBaseButton-primary"], .block-container [data-testid="stBaseButton-primaryFormSubmit"],
.block-container .stButton button[kind="primary"], .block-container .stFormSubmitButton button[kind="primary"]{
  background:var(--teal) !important; border:1px solid var(--teal) !important; border-radius:10px; min-height:44px; font-weight:700;}
.block-container [data-testid="stBaseButton-primary"] *, .block-container [data-testid="stBaseButton-primaryFormSubmit"] *,
.block-container .stButton button[kind="primary"] *, .block-container .stFormSubmitButton button[kind="primary"] *{color:#ffffff !important;}
.block-container [data-testid="stBaseButton-primary"]:hover, .block-container [data-testid="stBaseButton-primaryFormSubmit"]:hover{background:var(--hover) !important;}
.block-container [data-testid="stBaseButton-secondary"], .block-container [data-testid="stBaseButton-secondaryFormSubmit"],
.block-container .stButton button[kind="secondary"]{
  background:#ffffff !important; border:1px solid var(--line2) !important; border-radius:10px; min-height:44px; font-weight:700;}
.block-container [data-testid="stBaseButton-secondary"] *, .block-container [data-testid="stBaseButton-secondaryFormSubmit"] *,
.block-container .stButton button[kind="secondary"] *{color:var(--ink) !important;}

/* ---------- date inputs (segmented field, not a normal <input>) ---------- */
.block-container [data-testid="stDateInputField"]{
  background:#ffffff !important; border:1px solid var(--line2) !important; border-radius:10px !important; min-height:42px;}
.block-container [data-testid="stDateInputFieldsScroller"]{background:transparent !important;}
.block-container [data-testid="stDateInputField"] *{
  color:var(--ink) !important; -webkit-text-fill-color:var(--ink) !important; font-weight:600;}
.block-container [data-testid="stDateInputField"] svg{fill:var(--muted) !important;}
.block-container [data-testid="stDateInputField"] [role="spinbutton"]:focus{
  background:var(--mint) !important; border-radius:4px; outline:none;}
.block-container [data-testid="stDateInputField"]:focus-within{
  border-color:var(--teal) !important; box-shadow:0 0 0 3px rgba(var(--rgb),.2) !important;}
.block-container [data-testid="stExpander"] summary,
.block-container [data-testid="stExpander"] [data-testid="stExpanderDetails"]{background:#ffffff !important;}

/* ---------- toolbar + action panels ---------- */
.st-key-toolbar{background:#ffffff; border:1px solid var(--line); border-radius:16px; padding:12px 16px 4px 16px;
  box-shadow:0 6px 16px rgba(var(--rgb),.08); margin-bottom:14px;}
.block-container [data-testid="stVerticalBlockBorderWrapper"]{background:#ffffff; border-radius:16px;}

/* ---------- alerts ---------- */
.block-container [data-testid="stAlert"]{border-radius:12px;}
.block-container [data-testid="stAlert"] *{color:var(--ink) !important; font-weight:500;}

/* ---------- tables ---------- */
.block-container [data-testid="stDataFrame"]{border:1px solid var(--line); border-radius:14px; overflow:hidden; background:#ffffff;
  box-shadow:0 4px 12px rgba(var(--rgb),.06);}

/* ---------- sidebar ---------- */
[data-testid="stSidebar"]{background:linear-gradient(180deg, var(--teal-dark) 0%, var(--side2) 100%); min-width:290px;}
[data-testid="stSidebar"] *{color:#f6fbf8 !important;}
[data-testid="stSidebar"] h2{font-weight:800; font-size:1.35rem;}
[data-testid="stSidebar"] .usercard{background:rgba(255,255,255,.13); border:1px solid rgba(255,255,255,.3); border-radius:12px; padding:10px 14px; margin:6px 0 10px 0;}
[data-testid="stSidebar"] .usercard .uc-name{font-weight:800; font-size:1rem;}
[data-testid="stSidebar"] .usercard .uc-role{font-size:.85rem; opacity:.9;}
[data-testid="stSidebar"] hr{border-color:rgba(255,255,255,.22);}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] *{color:rgba(255,255,255,.8) !important;}
[data-testid="stSidebar"] [data-testid="stWidgetLabel"] *{font-weight:600;}
[data-testid="stSidebar"] input{color:#10181d !important; -webkit-text-fill-color:#10181d !important; background:#ffffff !important;}
[data-testid="stSidebar"] [data-baseweb="input"], [data-testid="stSidebar"] [data-baseweb="base-input"],
[data-testid="stSidebar"] [data-baseweb="select"] > div{background:#ffffff !important; border-radius:10px !important; border-color:#ffffff !important;}
[data-testid="stSidebar"] [data-baseweb="select"] *{color:#10181d !important;}
[data-testid="stSidebar"] [data-baseweb="input"] button svg, [data-testid="stSidebar"] [data-baseweb="select"] svg{fill:#10181d !important; color:#10181d !important;}
[data-testid="stSidebar"] .stButton button,
[data-testid="stSidebar"] [data-testid="stButton"] button,
[data-testid="stSidebar"] [data-testid="stBaseButton-secondary"]{
  background:#ffffff !important; border:2px solid var(--glow) !important; border-radius:10px; min-height:46px; font-weight:800;
  box-shadow:0 2px 8px rgba(0,0,0,.25);}
[data-testid="stSidebar"] .stButton button *,
[data-testid="stSidebar"] [data-testid="stButton"] button *,
[data-testid="stSidebar"] [data-testid="stBaseButton-secondary"] *{
  color:var(--teal-dark) !important; -webkit-text-fill-color:var(--teal-dark) !important;}
[data-testid="stSidebar"] .stButton button:hover,
[data-testid="stSidebar"] [data-testid="stButton"] button:hover,
[data-testid="stSidebar"] [data-testid="stBaseButton-secondary"]:hover{background:var(--mint) !important;}
</style>
""", unsafe_allow_html=True)


# =====================================================================
#  SMALL UI HELPERS
# =====================================================================
def section(title, subtitle=""):
    sub = f"<p>{subtitle}</p>" if subtitle else ""
    st.markdown(f'<div class="sec"><h2>{title}</h2>{sub}</div>', unsafe_allow_html=True)


def kpi(col, label, value, note, tone="neutral"):
    col.markdown(
        f'<div class="kpi kpi-{tone}"><div class="kpi-label">{label}</div>'
        f'<div class="kpi-value">{value}</div><div class="kpi-note">{note}</div></div>',
        unsafe_allow_html=True
    )


def status_css(value):
    """Colour for a status cell. Dark text on a light tint so it is always readable."""
    s = str(value).lower()
    if s.startswith("expired") or s.startswith("out of stock") or s.startswith("disabled"):
        return "background-color:#fdecea;color:#b42318;font-weight:700"
    if s.startswith("low") or s.startswith("pending"):
        return "background-color:#fff1d6;color:#8a4b00;font-weight:700"
    if s.startswith("expires"):
        return "background-color:#fff7e0;color:#8a4b00;font-weight:600"
    if s.startswith("in stock") or s.startswith("active"):
        return "background-color:#dcf5e4;color:#166534;font-weight:600"
    return ""


def show_table(rows, status_col=None, fmt=None):
    """Readable table: white cells, dark text, colour-coded status column."""
    df = pd.DataFrame(rows)
    for col in df.columns:
        if df[col].map(lambda v: isinstance(v, Decimal)).any():
            df[col] = df[col].astype(float)
    styler = df.style.set_properties(**{"background-color": "#ffffff", "color": T["ink"]})
    if fmt:
        styler = styler.format({k: v for k, v in fmt.items() if k in df.columns}, na_rep="—")
    if status_col and status_col in df.columns:
        mapper = getattr(styler, "map", None) or styler.applymap
        styler = mapper(status_css, subset=[status_col])
    st.dataframe(styler, **STRETCH, hide_index=True)


def to_csv_bytes(rows):
    """CSV that opens correctly in Excel (₹ and other symbols stay readable)."""
    return pd.DataFrame(rows).to_csv(index=False).encode("utf-8-sig")


def draw_chart(df, x, y, kind="bar", x_type="N", y_title=None):
    """Light, high-contrast chart that ignores the Streamlit dark theme."""
    import altair as alt
    ax = dict(labelColor=T["ink"], titleColor=T["ink"], gridColor=T["line"], domainColor=T["line2"],
              tickColor=T["line2"], labelFontSize=12, titleFontSize=12)
    if kind == "bar":
        chart = alt.Chart(df).mark_bar(color=T["accent_main"], cornerRadiusTopLeft=6, cornerRadiusTopRight=6).encode(
            x=alt.X(f"{x}:{x_type}", sort="-y", title=None, axis=alt.Axis(labelAngle=-25)),
            y=alt.Y(f"{y}:Q", title=y_title or y),
            tooltip=[x, y])
    else:
        base = alt.Chart(df).encode(
            x=alt.X(f"{x}:T", title=None, axis=alt.Axis(format="%d %b", labelAngle=0, tickCount="day")),
            y=alt.Y(f"{y}:Q", title=y_title or y), tooltip=[alt.Tooltip(f"{x}:T", format="%d %b %Y"), y])
        chart = (base.mark_area(color=T["accent_main"], opacity=0.15) +
                 base.mark_line(color=T["accent_main"], strokeWidth=3, point=alt.OverlayMarkDef(color=T["accent_main"], size=70)))
    chart = (chart.properties(height=280).configure(background="#ffffff")
             .configure_axis(**ax).configure_view(strokeWidth=0))
    try:
        st.altair_chart(chart, theme=None, **STRETCH)
    except Exception:
        st.altair_chart(chart, theme=None, use_container_width=True)


today = date.today()

_hero_role = (current_user() or {}).get("role")
hero_title = {"admin": "💊 Pharmacy Management Console", "cashier": "🧾 Billing Counter"}.get(_hero_role, "💊 Pharmacy Management System")
hero_sub = {"admin": "Stock, purchases, sales, alerts and your team in one place.",
            "cashier": "Look up medicines and bill customers quickly and safely."}.get(
    _hero_role, "Medicines, stock levels, sales, purchases and expiry alerts in one place.")
st.markdown(f"""
<div class="hero">
  <div>
    <h1>{hero_title}</h1>
    <p>{hero_sub}</p>
  </div>
  <div class="hero-meta">
    <span class="hero-date">{today.strftime('%A, %d %B %Y')}</span>
    <span class="chip">{(_hero_role or "Signed out").title()} · {db_name}</span>
  </div>
</div>
""", unsafe_allow_html=True)


def get_connection():
    return mysql.connector.connect(
        host=db_host, user=db_user, password=db_password,
        database=db_name, connection_timeout=5
    )

def fetch_all(query, params=()):
    connection = get_connection()
    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(query, params)
        return cursor.fetchall()
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()

def execute_insert(query, params):
    connection = get_connection()
    cursor = None
    try:
        cursor = connection.cursor()
        cursor.execute(query, params)
        connection.commit()
        return cursor.lastrowid
    except Exception:
        connection.rollback()
        raise
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()

def execute_update(query, params):
    connection = get_connection()
    cursor = None
    try:
        cursor = connection.cursor()
        cursor.execute(query, params)
        connection.commit()
        return cursor.rowcount
    except Exception:
        connection.rollback()
        raise
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()

def money(value):
    return f"₹{float(value or 0):,.2f}"


# =====================================================================
#  AUTHENTICATION (passwords are hashed, never stored as plain text)
# =====================================================================
USERNAME_RE = re.compile(r"^[a-z0-9_.-]{3,30}$")


def hash_password(password):
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password, stored):
    try:
        _algo, iterations, salt_hex, hash_hex = stored.split("$")
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations))
        return hmac.compare_digest(digest.hex(), hash_hex)
    except Exception:
        return False


@st.cache_resource
def dummy_hash():
    return hash_password("not-a-real-password-1")


def password_problem(password):
    if len(password) < 8:
        return "Password must be at least 8 characters."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Password must contain at least one letter and one number."
    return None


def username_problem(username):
    if not USERNAME_RE.match(username):
        return "Username must be 3-30 characters: lowercase letters, numbers, dot, dash or underscore."
    return None


def ensure_users_table():
    execute_update("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INT AUTO_INCREMENT PRIMARY KEY,
            username VARCHAR(30) NOT NULL UNIQUE,
            full_name VARCHAR(100) NOT NULL,
            password_hash VARCHAR(255) NOT NULL,
            role ENUM('admin','cashier') NOT NULL DEFAULT 'cashier',
            is_active TINYINT(1) NOT NULL DEFAULT 1,
            is_approved TINYINT(1) NOT NULL DEFAULT 1,
            failed_attempts INT NOT NULL DEFAULT 0,
            locked_until DATETIME NULL,
            last_login DATETIME NULL,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """, ())
    # tables created by an earlier version of this app do not have is_approved yet
    has_col = fetch_all("SELECT COUNT(*) AS n FROM information_schema.COLUMNS "
                        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='users' AND COLUMN_NAME='is_approved'")
    if int(has_col[0]["n"]) == 0:
        execute_update("ALTER TABLE users ADD COLUMN is_approved TINYINT(1) NOT NULL DEFAULT 1 AFTER is_active", ())
    # earlier versions called the second role "staff"; it is now "cashier"
    role_col = fetch_all("SELECT COLUMN_TYPE AS t FROM information_schema.COLUMNS "
                         "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='users' AND COLUMN_NAME='role'")
    if role_col and "cashier" not in str(role_col[0]["t"]).lower():
        execute_update("ALTER TABLE users MODIFY role ENUM('admin','staff','cashier') NOT NULL DEFAULT 'cashier'", ())
        execute_update("UPDATE users SET role='cashier' WHERE role='staff'", ())
        execute_update("ALTER TABLE users MODIFY role ENUM('admin','cashier') NOT NULL DEFAULT 'cashier'", ())


def create_user(username, full_name, password, role, approved=1):
    return execute_insert(
        "INSERT INTO users (username, full_name, password_hash, role, is_approved) VALUES (%s,%s,%s,%s,%s)",
        (username, full_name, hash_password(password), role, approved))


def attempt_login(username, password):
    """Returns (user_dict, "") on success or (None, message) on failure."""
    rows = fetch_all(
        "SELECT user_id, username, full_name, password_hash, role, is_active, is_approved, failed_attempts, "
        "(locked_until IS NOT NULL AND locked_until > NOW()) AS is_locked FROM users WHERE username=%s", (username,))
    if not rows:
        verify_password(password, dummy_hash())   # same work as a real check, so timing does not reveal usernames
        return None, "Invalid username or password."
    u = rows[0]
    if u["is_locked"]:
        return None, f"Too many wrong attempts. This account is locked for {LOCK_MINUTES} minutes."
    if not verify_password(password, u["password_hash"]):
        fails = int(u["failed_attempts"] or 0) + 1
        if fails >= MAX_FAILED_ATTEMPTS:
            execute_update("UPDATE users SET failed_attempts=0, locked_until=DATE_ADD(NOW(), INTERVAL %s MINUTE) WHERE user_id=%s",
                           (LOCK_MINUTES, u["user_id"]))
            return None, f"Too many wrong attempts. This account is locked for {LOCK_MINUTES} minutes."
        execute_update("UPDATE users SET failed_attempts=%s WHERE user_id=%s", (fails, u["user_id"]))
        return None, "Invalid username or password."
    if not u["is_approved"]:
        return None, "Your account is waiting for admin approval. Please try again later."
    if not u["is_active"]:
        return None, "This account is disabled. Please ask an admin."
    execute_update("UPDATE users SET failed_attempts=0, locked_until=NULL, last_login=NOW() WHERE user_id=%s", (u["user_id"],))
    return {"user_id": u["user_id"], "username": u["username"], "full_name": u["full_name"], "role": u["role"]}, ""

if connect_clicked:
    if not db_password:
        st.sidebar.warning("Enter your MySQL password first.")
    else:
        try:
            conn = get_connection()
            conn.close()
            st.sidebar.success("MySQL connection successful!")
        except Error as e:
            st.sidebar.error(f"Connection failed: {e}")

if not db_password:
    st.markdown(f"""
    <div class="welcome">
      <h3>Welcome to your pharmacy workspace</h3>
      <p>Connect to your MySQL database to see stock levels, expiry alerts and today's sales.</p>
      <ol>
        <li>Open the sidebar on the left</li>
        <li>Enter your MySQL password</li>
        <li>Log in with your pharmacy account</li>
      </ol>
      <p class="muted">Your existing database <b>{db_name}</b> is used as it is. The only table it adds is <b>users</b> (for logins). Your medicine, sales and purchase tables are not touched.</p>
    </div>
    """, unsafe_allow_html=True)
    st.stop()

# =====================================================================
#  LOGIN GATE  (nothing below runs until a valid user is logged in)
# =====================================================================
try:
    ensure_users_table()
    user_count = int(fetch_all("SELECT COUNT(*) AS n FROM users")[0]["n"])
except Error as e:
    st.error("Could not connect to the pharmacy database. Check the host, username, password and database name in the sidebar.")
    st.code(str(e))
    st.stop()

if user_count == 0:
    section("Create the first admin account", "No users exist yet. This first account becomes the administrator.")
    _, mid, _ = st.columns([1, 1.4, 1])
    with mid:
        with st.form("first_admin_form"):
            fa_name = st.text_input("Full name")
            fa_user = st.text_input("Username", placeholder="for example: admin")
            fa_pw = st.text_input("Password", type="password", help="At least 8 characters, with a letter and a number.")
            fa_pw2 = st.text_input("Confirm password", type="password")
            fa_go = st.form_submit_button("Create admin account", type="primary", **STRETCH)
        if fa_go:
            uname = fa_user.strip().lower()
            problem = username_problem(uname) or (None if fa_name.strip() else "Please enter your full name.") \
                or password_problem(fa_pw) or (None if fa_pw == fa_pw2 else "Passwords do not match.")
            if problem:
                st.error(problem)
            else:
                try:
                    new_id = create_user(uname, fa_name.strip(), fa_pw, "admin")
                    st.session_state["auth"] = {"user_id": new_id, "username": uname, "full_name": fa_name.strip(), "role": "admin"}
                    st.session_state["last_active"] = time.time()
                    st.rerun()
                except Error as e:
                    st.error(f"Could not create the account: {e}")
    st.stop()

user = current_user()
if user:
    idle_seconds = time.time() - st.session_state.get("last_active", time.time())
    fresh = fetch_all("SELECT user_id, username, full_name, role, is_active, is_approved FROM users WHERE user_id=%s", (user["user_id"],))
    if not fresh or not fresh[0]["is_active"] or not fresh[0]["is_approved"]:
        logout("Your account is no longer active.")
        st.rerun()
    elif idle_seconds > SESSION_MINUTES * 60:
        logout(f"You were logged out after {SESSION_MINUTES} minutes of inactivity.")
        st.rerun()
    else:
        f0 = fresh[0]   # picks up role or name changes made by an admin
        st.session_state["auth"] = {"user_id": f0["user_id"], "username": f0["username"],
                                    "full_name": f0["full_name"], "role": f0["role"]}
        st.session_state["last_active"] = time.time()
else:
    section("Sign in", "Log in with your pharmacy account to open the dashboard.")
    notice = st.session_state.pop("logout_notice", None)
    if notice:
        st.info(notice)
    _, mid, _ = st.columns([1, 1.4, 1])
    with mid:
        tab_login, tab_signup = st.tabs(["🔑 Log in", "📝 Sign up"])
        with tab_login:
            with st.form("login_form"):
                login_user = st.text_input("Username")
                login_pw = st.text_input("Password", type="password")
                login_go = st.form_submit_button("Log in", type="primary", **STRETCH)
            if login_go:
                if not login_user.strip() or not login_pw:
                    st.error("Enter both username and password.")
                else:
                    try:
                        found, message = attempt_login(login_user.strip().lower(), login_pw)
                    except Error as e:
                        found, message = None, f"Login failed: {e}"
                    if found:
                        st.session_state["auth"] = found
                        st.session_state["last_active"] = time.time()
                        st.rerun()
                    else:
                        st.error(message)
        with tab_signup:
            st.caption("New accounts need an admin's approval before you can log in.")
            with st.form("signup_form", clear_on_submit=True):
                su_name = st.text_input("Your full name")
                su_user = st.text_input("Choose a username", placeholder="lowercase, e.g. ravi.k")
                su_pw = st.text_input("Choose a password", type="password", help="At least 8 characters, with a letter and a number.")
                su_pw2 = st.text_input("Confirm your password", type="password")
                su_go = st.form_submit_button("Request account", type="primary", **STRETCH)
            if su_go:
                uname = su_user.strip().lower()
                problem = username_problem(uname) or (None if su_name.strip() else "Please enter your full name.") \
                    or password_problem(su_pw) or (None if su_pw == su_pw2 else "Passwords do not match.")
                if problem:
                    st.error(problem)
                else:
                    try:
                        waiting = int(fetch_all("SELECT COUNT(*) AS n FROM users WHERE is_approved=0")[0]["n"])
                        if waiting >= MAX_PENDING_SIGNUPS:
                            st.error("Too many sign-up requests are waiting. Please contact an admin.")
                        else:
                            create_user(uname, su_name.strip(), su_pw, "cashier", approved=0)
                            st.success("Request sent! An admin must approve your account before you can log in.")
                    except Error as e:
                        if getattr(e, "errno", None) == 1062:
                            st.error("That username is already taken.")
                        else:
                            st.error(f"Could not send the request: {e}")
    st.stop()

# =====================================================================
#  LOAD CURRENT DATABASE DATA
# =====================================================================
try:
    test_connection = get_connection()
    test_connection.close()
    medicines = fetch_all("""
        SELECT medicine_id, medicine_name, category, manufacturer, batch_no,
               purchase_price, selling_price, quantity, expiry_date
        FROM medicines ORDER BY medicine_id DESC
    """)
except Error as e:
    st.error("Could not connect to the pharmacy database. Check the host, username, password and database name in the sidebar.")
    st.code(str(e))
    st.stop()

expiry_limit = today + timedelta(days=365)
total_types = len(medicines)
total_units = sum(int(m.get("quantity") or 0) for m in medicines)
low_stock_items = [m for m in medicines if int(m.get("quantity") or 0) <= 10]
expired_items = [m for m in medicines if m.get("expiry_date") and m["expiry_date"] < today]
expiring_soon = [m for m in medicines if m.get("expiry_date") and today <= m["expiry_date"] <= expiry_limit]

def stock_status(m):
    expiry = m.get("expiry_date")
    qty = int(m.get("quantity") or 0)
    if expiry and expiry < today:
        return "Expired"
    if qty == 0:
        return "Out of stock"
    if qty <= 10:
        return "Low stock"
    if expiry and expiry <= expiry_limit:
        return "Expires within 1 year"
    return "In stock"

# Sales/purchase totals are optional dashboard details; app continues if query fails.
sales_today_total = 0
sales_today_count = 0
try:
    today_sales = fetch_all("SELECT COUNT(*) AS n, COALESCE(SUM(total_amount),0) AS total FROM sales WHERE sale_date=%s", (today,))
    if today_sales:
        sales_today_count = int(today_sales[0]["n"] or 0)
        sales_today_total = float(today_sales[0]["total"] or 0)
except Error:
    pass

# =====================================================================
#  PAGE HELPERS: flash messages, toolbar and action panels
# =====================================================================
def set_flash(kind, text):
    st.session_state["flash"] = (kind, text)


def show_flash():
    flash = st.session_state.pop("flash", None)
    if flash:
        {"success": st.success, "error": st.error, "warning": st.warning}.get(flash[0], st.info)(flash[1])


def toggle_panel(name):
    st.session_state["panel"] = None if st.session_state.get("panel") == name else name


def close_panel():
    st.session_state["panel"] = None


def finish(kind, text):
    """Close the open panel, remember a message, and refresh the page."""
    set_flash(kind, text)
    st.session_state["panel"] = None
    st.rerun()


def scalar(query, params=()):
    """One number from the database (0 if the table or query is not available)."""
    try:
        rows = fetch_all(query, params)
        return float(rows[0]["v"] or 0) if rows else 0.0
    except Error:
        return 0.0


def is_expired(m):
    return bool(m.get("expiry_date")) and m["expiry_date"] < today


# (panel id, button label, permission needed, panel title)
TOOLBAR_ITEMS = [
    ("add_med",    "➕ Add medicine",  "edit_medicines", "Add a new medicine"),
    ("edit_med",   "✏️ Edit medicine", "edit_medicines", "Edit a medicine"),
    ("delete_med", "🗑️ Delete",        "edit_medicines", "Delete a medicine"),
    ("purchase",   "📦 New purchase",  "record_purchase", "Record a supplier purchase"),
    ("sale",       "🛒 New sale",      "record_sale",    "Record a sale"),
    ("customer",   "👤 New customer",  "add_customer",   "Add a customer"),
]


def toolbar():
    items = [i for i in TOOLBAR_ITEMS if can(i[2])]
    try:
        box = st.container(key="toolbar")
    except TypeError:
        box = st.container()
    with box:
        widths = [1] * len(items) + ([6 - len(items)] if len(items) < 6 else [])
        cols = st.columns(widths)
        for col, (pid, label, _perm, _title) in zip(cols, items):
            col.button(label, key=f"tb_{pid}", on_click=toggle_panel, args=(pid,),
                       type="primary" if st.session_state.get("panel") == pid else "secondary", **STRETCH)


def render_panel():
    pid = st.session_state.get("panel")
    info = {i[0]: i for i in TOOLBAR_ITEMS}
    if not pid or pid not in info or not can(info[pid][2]):
        return
    with st.container(border=True):
        h1, h2 = st.columns([6, 1])
        h1.markdown(f"### {info[pid][3]}")
        h2.button("✖ Close", key="panel_close", on_click=close_panel, **STRETCH)
        PANELS[pid]()


def panel_add_medicine():
    st.caption("Medicine name and batch number are required.")
    with st.form("add_medicine_form", clear_on_submit=True):
        a1, a2 = st.columns(2)
        new_name = a1.text_input("Medicine name *")
        new_category = a2.text_input("Category", placeholder="Tablet, capsule, syrup...")
        new_manufacturer = a1.text_input("Manufacturer")
        new_batch = a2.text_input("Batch number *")
        a3, a4, a5 = st.columns(3)
        new_purchase_price = a3.number_input("Purchase price (₹)", min_value=0.0, step=1.0)
        new_selling_price = a4.number_input("Selling price (₹)", min_value=0.0, step=1.0)
        new_quantity = a5.number_input("Opening stock (units)", min_value=0, step=1)
        new_expiry = st.date_input("Expiry date", value=today + timedelta(days=365))
        add_submitted = st.form_submit_button("Save medicine", type="primary", **STRETCH)
        if add_submitted:
            if not new_name.strip() or not new_batch.strip():
                st.error("Medicine name and batch number are required.")
            elif new_selling_price < new_purchase_price:
                st.warning("Selling price is lower than purchase price. Please verify before saving.")
            else:
                try:
                    execute_insert("""
                        INSERT INTO medicines
                        (medicine_name, category, manufacturer, batch_no, purchase_price, selling_price, quantity, expiry_date)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                    """, (new_name.strip(), new_category.strip(), new_manufacturer.strip(), new_batch.strip(),
                          new_purchase_price, new_selling_price, int(new_quantity), new_expiry))
                    finish("success", f"Medicine '{new_name.strip()}' added.")
                except Error as e:
                    st.error(f"Could not add medicine: {e}")


def _pick_medicine(key):
    options = {f'{m["medicine_id"]} — {m["medicine_name"]} ({m["batch_no"]})': m for m in medicines}
    return options[st.selectbox("Choose a medicine record", list(options.keys()), key=key)]


def panel_edit_medicine():
    if not medicines:
        st.info("No medicine records yet. Add a medicine first.")
        return
    selected = _pick_medicine("edit_pick")
    mid = selected["medicine_id"]   # keys include the id so each medicine shows its own values
    with st.form(f"edit_medicine_form_{mid}"):
        e1, e2 = st.columns(2)
        edit_name = e1.text_input("Medicine name", value=selected["medicine_name"] or "", key=f"en_{mid}")
        edit_category = e2.text_input("Category", value=selected["category"] or "", key=f"ec_{mid}")
        edit_manufacturer = e1.text_input("Manufacturer", value=selected["manufacturer"] or "", key=f"em_{mid}")
        edit_batch = e2.text_input("Batch number", value=selected["batch_no"] or "", key=f"eb_{mid}")
        e3, e4, e5 = st.columns(3)
        edit_purchase_price = e3.number_input("Purchase price (₹)", min_value=0.0, value=float(selected["purchase_price"] or 0), key=f"epp_{mid}")
        edit_selling_price = e4.number_input("Selling price (₹)", min_value=0.0, value=float(selected["selling_price"] or 0), key=f"esp_{mid}")
        edit_quantity = e5.number_input("Quantity", min_value=0, value=int(selected["quantity"] or 0), key=f"eq_{mid}")
        edit_expiry = st.date_input("Expiry date", value=selected["expiry_date"] or today, key=f"ex_{mid}")
        if st.form_submit_button("Update medicine", type="primary", **STRETCH):
            if not edit_name.strip() or not edit_batch.strip():
                st.error("Medicine name and batch number are required.")
            else:
                try:
                    execute_update("""
                        UPDATE medicines SET medicine_name=%s, category=%s, manufacturer=%s,
                        batch_no=%s, purchase_price=%s, selling_price=%s, quantity=%s, expiry_date=%s
                        WHERE medicine_id=%s
                    """, (edit_name.strip(), edit_category.strip(), edit_manufacturer.strip(), edit_batch.strip(),
                          edit_purchase_price, edit_selling_price, int(edit_quantity), edit_expiry, mid))
                    finish("success", "Medicine updated.")
                except Error as e:
                    st.error(f"Update failed: {e}")


def panel_delete_medicine():
    if not medicines:
        st.info("No medicine records to delete.")
        return
    selected = _pick_medicine("delete_pick")
    st.warning("Deleting can fail if sales or purchases reference this medicine. Historical records should normally be preserved.")
    confirm = st.checkbox("I understand and confirm deletion of this medicine.", key=f"del_ok_{selected['medicine_id']}")
    if st.button("Delete selected medicine", key="del_go", type="primary"):
        if not confirm:
            st.warning("Tick the confirmation checkbox first.")
        else:
            try:
                execute_update("DELETE FROM medicines WHERE medicine_id=%s", (selected["medicine_id"],))
                finish("success", f"Medicine '{selected['medicine_name']}' deleted.")
            except Error as e:
                st.error(f"Delete failed: {e}")


def panel_sale():
    st.caption("Only in-date medicines that are in stock can be sold. The database trigger decreases stock automatically.")
    try:
        customers = fetch_all("SELECT customer_id, customer_name FROM customers ORDER BY customer_name")
    except Error as e:
        customers = []
        st.error(f"Could not load customers: {e}")
    sellable = [m for m in medicines if not is_expired(m) and int(m.get("quantity") or 0) > 0]
    if not sellable:
        st.warning("No in-date medicines are in stock right now.")
        return
    if not customers:
        st.warning("No customers yet. Use '👤 New customer' in the toolbar first.")
        return
    medicine_options = {f'{m["medicine_name"]} | Batch {m["batch_no"]} | Stock {m["quantity"]} | {money(m["selling_price"])}': m for m in sellable}
    customer_options = {f'{c["customer_name"]} (ID {c["customer_id"]})': c for c in customers}
    with st.form("sale_form"):
        s1, s2 = st.columns(2)
        sale_medicine_label = s1.selectbox("Medicine", list(medicine_options.keys()))
        sale_customer_label = s2.selectbox("Customer", list(customer_options.keys()))
        sale_quantity = st.number_input("Quantity sold", min_value=1, step=1)
        sale_date = st.date_input("Sale date", value=today)
        chosen = medicine_options[sale_medicine_label]
        sale_total = Decimal(str(chosen["selling_price"] or 0)) * int(sale_quantity)
        st.markdown(f"**Estimated sale total: {money(sale_total)}**")
        if st.form_submit_button("Save sale", type="primary", **STRETCH):
            if int(sale_quantity) > int(chosen["quantity"] or 0):
                st.error(f"Not enough stock. Available: {chosen['quantity']} units.")
            else:
                try:
                    execute_insert("""
                        INSERT INTO sales (medicine_id, customer_id, sale_date, quantity, total_amount)
                        VALUES (%s,%s,%s,%s,%s)
                    """, (chosen["medicine_id"], customer_options[sale_customer_label]["customer_id"],
                          sale_date, int(sale_quantity), float(sale_total)))
                    finish("success", f"Sale saved. Total: {money(sale_total)}")
                except Error as e:
                    st.error(f"Sale could not be saved: {e}")


def panel_purchase():
    st.caption("Record received stock here. The database trigger increases stock automatically.")
    try:
        suppliers = fetch_all("SELECT supplier_id, supplier_name FROM suppliers ORDER BY supplier_name")
    except Error as e:
        suppliers = []
        st.error(f"Could not load suppliers: {e}")
    if not medicines:
        st.warning("Add a medicine before recording a purchase.")
        return
    if not suppliers:
        st.warning("No suppliers found in the suppliers table. Add a supplier in MySQL before recording a purchase.")
        return
    medicine_options = {f'{m["medicine_name"]} | Batch {m["batch_no"]} | Stock {m["quantity"]} | Cost {money(m["purchase_price"])}': m for m in medicines}
    supplier_options = {f'{s["supplier_name"]} (ID {s["supplier_id"]})': s for s in suppliers}
    with st.form("purchase_form"):
        p1, p2 = st.columns(2)
        purchase_medicine_label = p1.selectbox("Medicine received", list(medicine_options.keys()))
        purchase_supplier_label = p2.selectbox("Supplier", list(supplier_options.keys()))
        purchase_quantity = st.number_input("Quantity received", min_value=1, step=1)
        purchase_date = st.date_input("Purchase date", value=today)
        chosen = medicine_options[purchase_medicine_label]
        purchase_total = Decimal(str(chosen["purchase_price"] or 0)) * int(purchase_quantity)
        st.markdown(f"**Estimated purchase total: {money(purchase_total)}**")
        if st.form_submit_button("Save purchase", type="primary", **STRETCH):
            try:
                execute_insert("""
                    INSERT INTO purchases (medicine_id, supplier_id, purchase_date, quantity, total_amount)
                    VALUES (%s,%s,%s,%s,%s)
                """, (chosen["medicine_id"], supplier_options[purchase_supplier_label]["supplier_id"],
                      purchase_date, int(purchase_quantity), float(purchase_total)))
                finish("success", f"Purchase saved. Total: {money(purchase_total)}")
            except Error as e:
                st.error(f"Purchase could not be saved: {e}")


def panel_customer():
    with st.form("customer_form", clear_on_submit=True):
        cust_name = st.text_input("Customer name *")
        if st.form_submit_button("Save customer", type="primary", **STRETCH):
            if not cust_name.strip():
                st.error("Customer name is required.")
            else:
                try:
                    execute_insert("INSERT INTO customers (customer_name) VALUES (%s)", (cust_name.strip(),))
                    finish("success", f"Customer '{cust_name.strip()}' added.")
                except Error as e:
                    st.error(f"Could not add customer: {e}")


PANELS = {"add_med": panel_add_medicine, "edit_med": panel_edit_medicine, "delete_med": panel_delete_medicine,
          "purchase": panel_purchase, "sale": panel_sale, "customer": panel_customer}


# =====================================================================
#  ACCOUNT & USER MANAGEMENT
# =====================================================================
def my_account():
    section("My account", "Change your own password.")
    with st.expander("🔑 Change my password", expanded=False):
        with st.form("change_pw_form", clear_on_submit=True):
            cp_old = st.text_input("Current password", type="password")
            cp_new = st.text_input("New password", type="password", help="At least 8 characters, with a letter and a number.")
            cp_new2 = st.text_input("Confirm new password", type="password")
            cp_go = st.form_submit_button("Update password", type="primary", **STRETCH)
            if cp_go:
                try:
                    row = fetch_all("SELECT password_hash FROM users WHERE user_id=%s", (user["user_id"],))
                    if not row or not verify_password(cp_old, row[0]["password_hash"]):
                        st.error("Current password is incorrect.")
                    elif password_problem(cp_new):
                        st.error(password_problem(cp_new))
                    elif cp_new != cp_new2:
                        st.error("New passwords do not match.")
                    else:
                        execute_update("UPDATE users SET password_hash=%s WHERE user_id=%s", (hash_password(cp_new), user["user_id"]))
                        st.success("Password updated.")
                except Error as e:
                    st.error(f"Could not update password: {e}")

def user_management():
    section("User management", "Add team members, change roles, reset passwords and disable accounts.")
    try:
        all_users = fetch_all("SELECT user_id, username, full_name, role, is_active, is_approved, last_login, created_at FROM users ORDER BY user_id")
    except Error as e:
        all_users = []
        st.error(f"Could not load users: {e}")
    pending_users = [u for u in all_users if not u["is_approved"]]
    if pending_users:
        st.markdown("#### ⏳ Sign-up requests waiting for approval")
        for pu in pending_users:
            pc1, pc2, pc3 = st.columns([3, 1, 1])
            safe_name = re.sub(r"([\\`*_{}\[\]()#+!|<>~$-])", r"\\\1", pu["full_name"])
            pc1.markdown(f"**{safe_name}** · @{pu['username']} · requested {pu['created_at'].strftime('%d %b %Y') if pu['created_at'] else ''}")
            if pc2.button("✅ Approve", key=f"approve_{pu['user_id']}", type="primary", **STRETCH):
                execute_update("UPDATE users SET is_approved=1 WHERE user_id=%s", (pu["user_id"],))
                st.rerun()
            if pc3.button("🗑️ Reject", key=f"reject_{pu['user_id']}", **STRETCH):
                execute_update("DELETE FROM users WHERE user_id=%s AND is_approved=0", (pu["user_id"],))
                st.rerun()
    if all_users:
        show_table([{
            "Username": u["username"], "Name": u["full_name"], "Role": u["role"].title(),
            "Status": "Pending approval" if not u["is_approved"] else ("Active" if u["is_active"] else "Disabled"),
            "Last login": u["last_login"].strftime("%d %b %Y, %H:%M") if u["last_login"] else "Never",
            "Created": u["created_at"].strftime("%d %b %Y") if u["created_at"] else ""
        } for u in all_users], status_col="Status")

    with st.expander("➕ Add a user", expanded=False):
        with st.form("add_user_form", clear_on_submit=True):
            n1, n2 = st.columns(2)
            nu_name = n1.text_input("Full name")
            nu_user = n2.text_input("Username", placeholder="lowercase, e.g. ravi.k")
            nu_role = n1.selectbox("Role", ["cashier", "admin"], help="Cashiers can record sales and add customers. Admins can do everything.")
            nu_pw = n2.text_input("Temporary password", type="password", help="At least 8 characters, with a letter and a number.")
            nu_go = st.form_submit_button("Create user", type="primary", **STRETCH)
            if nu_go:
                uname = nu_user.strip().lower()
                problem = username_problem(uname) or (None if nu_name.strip() else "Please enter the full name.") or password_problem(nu_pw)
                if problem:
                    st.error(problem)
                else:
                    try:
                        create_user(uname, nu_name.strip(), nu_pw, nu_role)
                        st.success(f"User '{uname}' created. Share the temporary password with them privately.")
                        st.rerun()
                    except Error as e:
                        if getattr(e, "errno", None) == 1062:
                            st.error("That username is already taken.")
                        else:
                            st.error(f"Could not create user: {e}")

    with st.expander("🛠️ Edit a user, reset password or unlock", expanded=False):
        if all_users:
            user_options = {f'{u["username"]} — {u["full_name"]} ({u["role"]})': u for u in all_users}
            picked = user_options[st.selectbox("Choose a user", list(user_options.keys()))]
            is_me = picked["user_id"] == user["user_id"]
            with st.form("edit_user_form"):
                eu_role = st.selectbox("Role", ["cashier", "admin"], index=0 if picked["role"] == "cashier" else 1)
                eu_active = st.checkbox("Account is active", value=bool(picked["is_active"]))
                eu_pw = st.text_input("New password (leave empty to keep the current one)", type="password")
                eu_unlock = st.checkbox("Unlock account (clear failed login attempts)")
                eu_go = st.form_submit_button("Save changes", type="primary", **STRETCH)
                if eu_go:
                    other_admins = sum(1 for u in all_users if u["role"] == "admin" and u["is_active"] and u["user_id"] != picked["user_id"])
                    if is_me and (eu_role != "admin" or not eu_active):
                        st.error("You cannot remove your own admin access or disable your own account.")
                    elif picked["role"] == "admin" and (eu_role != "admin" or not eu_active) and other_admins == 0:
                        st.error("At least one active admin must remain.")
                    elif eu_pw and password_problem(eu_pw):
                        st.error(password_problem(eu_pw))
                    else:
                        try:
                            execute_update("UPDATE users SET role=%s, is_active=%s WHERE user_id=%s",
                                           (eu_role, 1 if eu_active else 0, picked["user_id"]))
                            if eu_pw:
                                execute_update("UPDATE users SET password_hash=%s WHERE user_id=%s", (hash_password(eu_pw), picked["user_id"]))
                            if eu_unlock or eu_pw:
                                execute_update("UPDATE users SET failed_attempts=0, locked_until=NULL WHERE user_id=%s", (picked["user_id"],))
                            st.success("User updated.")
                            st.rerun()
                        except Error as e:
                            st.error(f"Could not update user: {e}")

# =====================================================================
#  ADMIN DASHBOARD  (full control: money, stock, alerts, charts, team)
# =====================================================================
def admin_dashboard():
    month_start = today.replace(day=1)

    section("Quick actions", "Add, edit or delete medicines and record purchases and sales.")
    toolbar()
    show_flash()
    render_panel()

    if can("manage_users"):
        pending_total = int(scalar("SELECT COUNT(*) AS v FROM users WHERE is_approved=0"))
        if pending_total:
            st.warning(f"👤 {pending_total} sign-up request(s) are waiting for your approval. Scroll to **User management** to approve or reject.")

    # ---- business numbers
    sales_today = scalar("SELECT COALESCE(SUM(total_amount),0) AS v FROM sales WHERE sale_date=%s", (today,))
    sales_month = scalar("SELECT COALESCE(SUM(total_amount),0) AS v FROM sales WHERE sale_date>=%s", (month_start,))
    purchases_month = scalar("SELECT COALESCE(SUM(total_amount),0) AS v FROM purchases WHERE purchase_date>=%s", (month_start,))
    profit_month = scalar(
        "SELECT COALESCE(SUM(s.total_amount - s.quantity*m.purchase_price),0) AS v FROM sales s "
        "JOIN medicines m ON s.medicine_id=m.medicine_id WHERE s.sale_date>=%s", (month_start,))
    section("Business overview", f"Money in and out · {today.strftime('%B %Y')} so far")
    b1, b2, b3, b4 = st.columns(4)
    kpi(b1, "💰 Sales today", money(sales_today), "All bills recorded today")
    kpi(b2, "📈 Sales this month", money(sales_month), f"Since {month_start.strftime('%d %b')}")
    kpi(b3, "📦 Purchases this month", money(purchases_month), "Stock bought from suppliers")
    kpi(b4, "🏦 Est. profit this month", money(profit_month),
        "Sales minus current purchase price", "good" if profit_month > 0 else "neutral")

    section("Stock health", "What is on the shelves and what needs attention.")
    c1, c2, c3, c4 = st.columns(4)
    kpi(c1, "💊 Medicine types", f"{total_types:,}", "Medicine records in inventory")
    kpi(c2, "📦 Units in stock", f"{total_units:,}", "Total quantity across all medicines")
    kpi(c3, "📉 Low stock", f"{len(low_stock_items):,}", "Medicines with 10 units or fewer",
        "warn" if low_stock_items else "good")
    kpi(c4, "⏳ Expired", f"{len(expired_items):,}", f"{len(expiring_soon):,} more expire within 1 year",
        "danger" if expired_items else "good")

    # ---- alerts
    section("Alerts", "Expired stock, medicines expiring within 12 months, and items that need reordering.")
    alert_left, alert_right = st.columns([1.15, 1])
    with alert_left:
        st.markdown("#### ⏳ Expiry monitoring")
        st.caption("Expired stock and medicines expiring within the next 12 months, soonest first.")
        expiry_alerts = []
        for m in medicines:
            expiry = m.get("expiry_date")
            if expiry and expiry < today:
                status = "Expired – do not sell"
            elif expiry and expiry <= expiry_limit:
                status = "Expires within 1 year"
            else:
                continue
            expiry_alerts.append({"Medicine": m["medicine_name"], "Batch": m["batch_no"], "Stock": m["quantity"],
                                  "Expiry date": expiry, "Days left": (expiry - today).days, "Status": status})
        expiry_alerts.sort(key=lambda r: r["Expiry date"])
        if expiry_alerts:
            show_table(expiry_alerts, status_col="Status")
            st.download_button("⬇️ Download expiry list (CSV)", data=to_csv_bytes(expiry_alerts),
                               file_name=f"expiry_alerts_{today.isoformat()}.csv", mime="text/csv", key="dl_expiry")
        else:
            st.success("No expired or soon-to-expire medicines found.")
        if expired_items:
            st.error("Review expired stock and keep it separate from saleable inventory.")
    with alert_right:
        st.markdown("#### 📉 Reorder watch")
        st.caption("Medicines with 10 units or fewer in stock, lowest first.")
        if low_stock_items:
            reorder_rows = [{"Medicine": m["medicine_name"], "Batch": m["batch_no"], "Units left": int(m["quantity"] or 0),
                             "Status": "Out of stock" if int(m["quantity"] or 0) == 0 else "Low stock"}
                            for m in sorted(low_stock_items, key=lambda x: int(x.get("quantity") or 0))]
            show_table(reorder_rows, status_col="Status")
            st.warning(f"{len(low_stock_items)} medicine record(s) need a stock review.")
        else:
            st.success("All medicine records are above the low-stock threshold.")

    # ---- charts
    section("Insights", "Stock by category, sales over the last 7 days, and best sellers of the last 30 days.")
    ch1, ch2, ch3 = st.columns(3)
    with ch1:
        st.markdown("#### 📦 Stock by category")
        cat_totals = {}
        for m in medicines:
            key = (m.get("category") or "").strip() or "Uncategorised"
            cat_totals[key] = cat_totals.get(key, 0) + int(m.get("quantity") or 0)
        if cat_totals:
            try:
                draw_chart(pd.DataFrame({"Category": list(cat_totals), "Units": list(cat_totals.values())}),
                           "Category", "Units", kind="bar", y_title="Units in stock")
            except Exception as e:
                st.info(f"Chart could not be drawn: {e}")
        else:
            st.info("Add medicines to see stock by category.")
    with ch2:
        st.markdown("#### 💰 Sales, last 7 days")
        try:
            week_start = today - timedelta(days=6)
            week_rows = fetch_all("SELECT sale_date, COALESCE(SUM(total_amount),0) AS total FROM sales "
                                  "WHERE sale_date >= %s GROUP BY sale_date ORDER BY sale_date", (week_start,))
            by_day = {r["sale_date"]: float(r["total"] or 0) for r in week_rows}
            days = [week_start + timedelta(days=i) for i in range(7)]
            if any(by_day.values()):
                draw_chart(pd.DataFrame({"Date": pd.to_datetime(days), "Sales (₹)": [by_day.get(d, 0.0) for d in days]}),
                           "Date", "Sales (₹)", kind="line", y_title="Sales (₹)")
            else:
                st.info("No sales recorded in the last 7 days.")
        except Exception as e:
            st.info(f"Sales chart is not available: {e}")
    with ch3:
        st.markdown("#### 🏆 Best sellers, 30 days")
        try:
            top = fetch_all("SELECT m.medicine_name AS name, SUM(s.quantity) AS units FROM sales s "
                            "JOIN medicines m ON s.medicine_id=m.medicine_id WHERE s.sale_date >= %s "
                            "GROUP BY m.medicine_id, m.medicine_name ORDER BY units DESC LIMIT 6", (today - timedelta(days=29),))
            if top:
                draw_chart(pd.DataFrame({"Medicine": [t["name"] for t in top], "Units sold": [int(t["units"]) for t in top]}),
                           "Medicine", "Units sold", kind="bar", y_title="Units sold")
            else:
                st.info("No sales in the last 30 days.")
        except Exception as e:
            st.info(f"Best-seller chart is not available: {e}")

    # ---- inventory
    section("Medicine inventory", "Search the full inventory, including purchase cost and status.")
    search_term = st.text_input("🔎 Search medicines", key="admin_search",
                                placeholder="Type a name, category, manufacturer or batch number...").strip().lower()
    filtered = medicines
    if search_term:
        filtered = [m for m in medicines if any(search_term in str(m.get(f) or "").lower()
                                                 for f in ["medicine_name", "category", "manufacturer", "batch_no"])]
    if filtered:
        inventory_rows = [{
            "ID": m["medicine_id"], "Medicine": m["medicine_name"], "Category": m["category"],
            "Manufacturer": m["manufacturer"], "Batch": m["batch_no"], "Stock": m["quantity"],
            "Status": stock_status(m), "Cost (₹)": m["purchase_price"], "Price (₹)": m["selling_price"],
            "Expiry date": m["expiry_date"]} for m in filtered]
        show_table(inventory_rows, status_col="Status", fmt={"Cost (₹)": "{:,.2f}", "Price (₹)": "{:,.2f}"})
        st.download_button("⬇️ Download inventory (CSV)", data=to_csv_bytes(inventory_rows),
                           file_name=f"inventory_{today.isoformat()}.csv", mime="text/csv", key="dl_inventory")
    else:
        st.info("No medicines match your search.")
    st.caption(f"Showing {len(filtered)} of {len(medicines)} medicine record(s).")

    # ---- history
    section("Transaction history", "The latest 100 sales and purchases.")
    h1, h2 = st.columns(2)
    with h1:
        st.markdown("#### 🛒 Recent sales")
        try:
            sales_history = fetch_all("""
                SELECT s.sale_id AS 'Sale ID', s.sale_date AS 'Date', m.medicine_name AS 'Medicine',
                       s.quantity AS 'Quantity', s.total_amount AS 'Total (₹)', c.customer_name AS 'Customer'
                FROM sales s LEFT JOIN medicines m ON s.medicine_id=m.medicine_id
                LEFT JOIN customers c ON s.customer_id=c.customer_id
                ORDER BY s.sale_id DESC LIMIT 100""")
            if sales_history:
                show_table(sales_history, fmt={"Total (₹)": "{:,.2f}"})
            else:
                st.info("No sales recorded yet.")
        except Error as e:
            st.error(f"Could not load sales history: {e}")
    with h2:
        st.markdown("#### 📦 Recent purchases")
        try:
            purchases_history = fetch_all("""
                SELECT p.purchase_id AS 'Purchase ID', p.purchase_date AS 'Date', m.medicine_name AS 'Medicine',
                       p.quantity AS 'Quantity', p.total_amount AS 'Total (₹)', s.supplier_name AS 'Supplier'
                FROM purchases p LEFT JOIN medicines m ON p.medicine_id=m.medicine_id
                LEFT JOIN suppliers s ON p.supplier_id=s.supplier_id
                ORDER BY p.purchase_id DESC LIMIT 100""")
            if purchases_history:
                show_table(purchases_history, fmt={"Total (₹)": "{:,.2f}"})
            else:
                st.info("No purchases recorded yet.")
        except Error as e:
            st.error(f"Could not load purchase history: {e}")

    user_management()
    my_account()


# =====================================================================
#  CASHIER DASHBOARD  (billing counter: look up medicines, bill customers)
#  No purchase prices, profit, purchases, charts or user management here.
# =====================================================================
def cashier_status(m):
    qty = int(m.get("quantity") or 0)
    if is_expired(m):
        return "Expired – do not sell"
    if qty == 0:
        return "Out of stock"
    if qty <= 10:
        return "Low stock"
    return "In stock"


def cashier_dashboard():
    hour = datetime.now().hour
    greeting = "Good morning" if hour < 12 else ("Good afternoon" if hour < 17 else "Good evening")
    first_name = (user["full_name"].split() or [user["username"]])[0]
    section(f"{greeting}, {html.escape(first_name)}", "Billing counter · look up medicines and record sales.")
    toolbar()
    show_flash()
    render_panel()

    try:
        todays_bills = fetch_all("""
            SELECT s.sale_id AS 'Bill no.', m.medicine_name AS 'Medicine', s.quantity AS 'Qty',
                   s.total_amount AS 'Total (₹)', c.customer_name AS 'Customer'
            FROM sales s LEFT JOIN medicines m ON s.medicine_id=m.medicine_id
            LEFT JOIN customers c ON s.customer_id=c.customer_id
            WHERE s.sale_date=%s ORDER BY s.sale_id DESC""", (today,))
    except Error:
        todays_bills = []
    bills_total = sum(float(b["Total (₹)"] or 0) for b in todays_bills)
    units_sold = sum(int(b["Qty"] or 0) for b in todays_bills)
    k1, k2, k3 = st.columns(3)
    kpi(k1, "🧾 Bills today", f"{len(todays_bills):,}", "Sales recorded at the counter today")
    kpi(k2, "💰 Sales today", money(bills_total), "Total billed today", "good" if bills_total > 0 else "neutral")
    kpi(k3, "🛍️ Units sold today", f"{units_sold:,}", "Total quantity handed over today")

    left, right = st.columns([1.7, 1])
    with left:
        section("Medicine lookup", "Check price, stock and expiry before you bill a customer.")
        term = st.text_input("🔎 Find a medicine", key="cashier_search",
                             placeholder="Type a medicine name, category or batch number...").strip().lower()
        found = medicines
        if term:
            found = [m for m in medicines if any(term in str(m.get(f) or "").lower()
                                                  for f in ["medicine_name", "category", "manufacturer", "batch_no"])]
        if found:
            lookup_rows = [{"Medicine": m["medicine_name"], "Category": m["category"], "Batch": m["batch_no"],
                            "In stock": m["quantity"], "Price (₹)": m["selling_price"], "Expiry date": m["expiry_date"],
                            "Availability": cashier_status(m)} for m in found[:200]]
            show_table(lookup_rows, status_col="Availability", fmt={"Price (₹)": "{:,.2f}"})
            st.caption(f"Showing {min(len(found), 200)} of {len(found)} medicine(s).")
        else:
            st.info("No medicines match your search.")
    with right:
        section("Today's bills", "Newest first.")
        if todays_bills:
            show_table(todays_bills, fmt={"Total (₹)": "{:,.2f}"})
        else:
            st.info("No bills yet today. Use '🛒 New sale' to record the first one.")
        section("Heads-up", "Tell the admin about these.")
        expired_names = [m["medicine_name"] for m in expired_items]
        if expired_names:
            st.error("Do not sell (expired): " + ", ".join(expired_names[:6]) + (" …" if len(expired_names) > 6 else ""))
        if low_stock_items:
            show_table([{"Medicine": m["medicine_name"], "Units left": int(m["quantity"] or 0)}
                        for m in sorted(low_stock_items, key=lambda x: int(x.get("quantity") or 0))[:8]])
        elif not expired_names:
            st.success("Nothing needs attention right now.")

    my_account()


# =====================================================================
#  SHOW THE RIGHT DASHBOARD FOR THE LOGGED-IN ROLE
# =====================================================================
if user["role"] == "admin":
    admin_dashboard()
else:
    cashier_dashboard()

st.markdown("---")
st.caption("💊 Pharmacy Management System · Streamlit + MySQL · Check expiry dates and verify records before dispensing.")