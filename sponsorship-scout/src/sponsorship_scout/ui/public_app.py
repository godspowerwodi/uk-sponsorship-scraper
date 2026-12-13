import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))

import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
from supabase import create_client, Client

st.set_page_config(page_title="UK Sponsorship Job Scout", layout="wide", page_icon="💼")

st.markdown("""

<style>
/* Hide Streamlit header (hamburger menu) and footer (watermark) */
header {visibility: hidden !important;}
footer {visibility: hidden !important;}
button[title="View fullscreen"] {display: none !important;}

/* Cohesive Sponsorship Scout SaaS Surface (explicit contrast even if OS is in Dark Mode) */
[data-testid="stAppViewContainer"],
[data-testid="stMain"],
.stApp {
    background-color: #f8fafc !important;
    color: #0f172a !important;
}
.block-container {
    padding-top: 1.1rem !important;
    padding-bottom: 2rem !important;
    max-width: 1180px !important;
}

/* White Card Container Polish */
[data-testid="stVerticalBlockBorderWrapper"] {
    background-color: #ffffff !important;
    border: 1px solid #e2e8f0 !important;
    border-radius: 14px !important;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
    color: #0f172a !important;
}

/* Explicit high-contrast form labels, inputs, expanders, radios & metrics */
[data-testid="stWidgetLabel"],
[data-testid="stWidgetLabel"] p,
[data-testid="stExpander"] summary,
[data-testid="stExpander"] summary p,
[data-testid="stExpanderDetails"],
[data-testid="stExpanderDetails"] p,
[data-testid="stExpanderDetails"] li,
[data-testid="stRadio"] label,
[data-testid="stRadio"] p,
[data-testid="stMetricLabel"] p,
[data-testid="stCaptionContainer"] p {
    color: #1e293b !important;
}
[data-testid="stExpander"] {
    background-color: #f8fafc !important;
    border: 1px solid #e2e8f0 !important;
    border-radius: 10px !important;
}
[data-testid="stTextInput"] input,
[data-testid="stTextArea"] textarea {
    background-color: #ffffff !important;
    color: #0f172a !important;
    border-color: #cbd5e1 !important;
}
[data-testid="stSelectbox"] div[data-baseweb="select"] > div {
    background-color: #ffffff !important;
    color: #0f172a !important;
    border-color: #cbd5e1 !important;
}

/* Sleek Hero Card */
.scout-hero {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 14px;
    padding: 18px 22px;
    margin-bottom: 14px;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
}
.scout-hero-top {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 14px;
    flex-wrap: wrap;
}
.scout-hero-brand {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
}
.scout-hero-title {
    margin: 0;
    font-size: 22px;
    font-weight: 800;
    color: #0f172a;
    letter-spacing: -0.02em;
    line-height: 1.2;
}
.scout-hero-pill {
    background: #eef2ff;
    color: #4f46e5;
    border: 1px solid #c7d2fe;
    font-size: 11.5px;
    font-weight: 700;
    padding: 3px 9px;
    border-radius: 999px;
    white-space: nowrap;
}
.scout-hero-sub {
    margin: 6px 0 0 0;
    font-size: 13.5px;
    color: #475569;
    line-height: 1.45;
}
.scout-hero-nav {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
}
.scout-nav-btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 7px 12px;
    border-radius: 8px;
    font-size: 12.5px;
    font-weight: 600;
    text-decoration: none !important;
    white-space: nowrap;
}
.scout-nav-ghost {
    background: #f8fafc;
    color: #1e293b !important;
    border: 1px solid #cbd5e1;
}
.scout-nav-ghost:hover { background: #eef2ff; border-color: #a5b4fc; color: #3730a3 !important; }
.scout-nav-primary {
    background: #4f46e5;
    color: #ffffff !important;
    border: 1px solid #4f46e5;
}
.scout-nav-primary:hover { background: #4338ca; }
.scout-nav-statement {
    background: #eef2ff;
    color: #3730a3 !important;
    border: 1px solid #c7d2fe;
}
.scout-nav-statement:hover { background: #e0e7ff; border-color: #a5b4fc; color: #312e81 !important; }
.scout-legend-row {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
    margin-top: 12px;
    padding-top: 10px;
    border-top: 1px solid #f1f5f9;
    font-size: 12px;
    color: #64748b;
}
.scout-legend-pill {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11.5px;
    font-weight: 600;
    white-space: nowrap;
}
.slp-green { background: #ecfdf5; color: #047857; border: 1px solid #a7f3d0; }
.slp-red { background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; }
.slp-amber { background: #fffbeb; color: #b45309; border: 1px solid #fde68a; }
.scout-card-heading {
    font-size: 15.5px;
    font-weight: 700;
    color: #0f172a;
    margin: 0 0 8px 0;
}

/* Buttons & Explicit Disabled Loading State (Mobile + Desktop) */
.stButton>button {
    border-radius: 10px;
    font-weight: 600;
    transition: all 0.2s ease;
    box-shadow: 0 2px 4px rgba(15, 23, 42, 0.06);
}
.stButton>button:hover:not(:disabled) {
    transform: translateY(-1px);
    box-shadow: 0 6px 12px rgba(79, 70, 229, 0.18);
}
.stButton button[kind="primary"]:not(:disabled),
.stButton button[data-testid="baseButton-primary"]:not(:disabled),
.stButton button[data-testid="stBaseButton-primary"]:not(:disabled) {
    background-color: #4f46e5 !important;
    color: #ffffff !important;
    border: none !important;
}
.stButton button[kind="primary"]:hover:not(:disabled),
.stButton button[data-testid="baseButton-primary"]:hover:not(:disabled),
.stButton button[data-testid="stBaseButton-primary"]:hover:not(:disabled) {
    background-color: #4338ca !important;
}
.stButton button:disabled,
.stButton button[disabled] {
    background-color: #cbd5e1 !important;
    color: #475569 !important;
    border: 1px solid #94a3b8 !important;
    cursor: not-allowed !important;
    opacity: 0.85 !important;
    box-shadow: none !important;
    transform: none !important;
}

/* Unmistakable Loading Indicator directly beneath button on Mobile & Desktop */
.scout-loading-bar {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 10px;
    background: #eef2ff;
    border: 1px solid #c7d2fe;
    color: #3730a3;
    border-radius: 10px;
    padding: 10px 14px;
    margin: 10px auto 4px auto;
    max-width: 520px;
    font-size: 13.5px;
    font-weight: 600;
}
.scout-spinner {
    width: 18px;
    height: 18px;
    border: 2.5px solid #c7d2fe;
    border-top-color: #4f46e5;
    border-radius: 50%;
    display: inline-block;
    flex-shrink: 0;
    animation: scout-spin 0.75s linear infinite;
}
@keyframes scout-spin {
    to { transform: rotate(360deg); }
}

h1, h2, h3 {
    color: #0f172a;
}
div[data-testid="stMetricValue"] {
    color: #4f46e5;
}
.scout-banner {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 12px;
    padding: 12px 16px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}
.scout-banner-text {
    flex: 1;
    min-width: 0;
    text-align: left;
}
.scout-banner-actions {
    display: flex;
    gap: 8px;
    align-items: center;
    flex-shrink: 0;
}
@media (max-width: 640px) {
    .block-container {
        padding-top: 0.65rem !important;
        padding-left: 0.75rem !important;
        padding-right: 0.75rem !important;
    }
    .scout-hero {
        padding: 14px 14px;
    }
    .scout-hero-title {
        font-size: 18px;
    }
    .scout-hero-sub {
        font-size: 12.5px;
    }
    .scout-hero-nav {
        width: 100%;
    }
    .scout-nav-btn {
        flex: 1 1 auto;
        justify-content: center;
        font-size: 12px;
        padding: 7px 10px;
    }
    .scout-banner {
        flex-direction: column;
        align-items: stretch;
        gap: 10px;
        padding: 12px 14px;
    }
    .scout-banner-actions {
        width: 100%;
        flex-wrap: wrap;
        justify-content: flex-start;
    }
    .scout-banner-actions a {
        flex: 1 1 auto;
        text-align: center;
    }
}

/* Mobile-First Job Cards */
.job-cards-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(min(100%, 310px), 1fr));
    gap: 12px;
    margin: 10px 0 14px 0;
    width: 100%;
    max-width: 100%;
    box-sizing: border-box;
}
.job-card {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 12px;
    padding: 14px 15px;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
    display: flex;
    flex-direction: column;
    gap: 8px;
    min-width: 0;
    width: 100%;
    max-width: 100%;
    box-sizing: border-box;
    overflow: hidden;
}
.job-card-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    flex-wrap: wrap;
    min-width: 0;
    max-width: 100%;
}
.jc-company {
    font-size: 12.5px;
    font-weight: 700;
    color: #334155;
    background: #f1f5f9;
    padding: 3px 9px;
    border-radius: 999px;
    max-width: 100%;
    min-width: 0;
    box-sizing: border-box;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}
.jc-badges {
    display: flex;
    align-items: center;
    gap: 6px;
    flex-wrap: wrap;
    min-width: 0;
    max-width: 100%;
}
.jc-pill {
    font-size: 11.5px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 999px;
    white-space: nowrap;
    max-width: 100%;
    box-sizing: border-box;
    overflow: hidden;
    text-overflow: ellipsis;
}
.jc-pill-green { background: #ecfdf5; color: #047857; border: 1px solid #a7f3d0; }
.jc-pill-amber { background: #fffbeb; color: #b45309; border: 1px solid #fde68a; }
.jc-pill-red { background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; }
.jc-pill-ats { background: #eef2ff; color: #3730a3; border: 1px solid #c7d2fe; }
.job-card-title {
    font-size: 15.5px;
    font-weight: 700;
    color: #0f172a;
    line-height: 1.35;
    overflow-wrap: anywhere;
    word-break: break-word;
}
.jc-title-link {
    color: #0f172a !important;
    text-decoration: none !important;
}
.jc-title-link:hover {
    color: #4f46e5 !important;
    text-decoration: underline !important;
}
.jc-detail-hint {
    font-size: 12px;
    font-weight: 600;
    color: #4f46e5 !important;
    text-decoration: none !important;
    display: inline-block;
    margin-top: 2px;
}
.jc-detail-hint:hover { text-decoration: underline !important; }
.job-card-meta {
    font-size: 12.5px;
    color: #475569;
    line-height: 1.45;
    overflow-wrap: anywhere;
}
.jc-nudge {
    font-size: 11.5px;
    color: #475569;
    background: #f8fafc;
    border-left: 2.5px solid #6366f1;
    padding: 5px 8px;
    border-radius: 0 6px 6px 0;
    line-height: 1.4;
}
.job-card-actions {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
    margin-top: 4px;
    padding-top: 8px;
    border-top: 1px solid #f1f5f9;
    min-width: 0;
    max-width: 100%;
}
.jc-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 5px;
    padding: 8px 10px;
    border-radius: 8px;
    font-size: 13px;
    font-weight: 600;
    text-decoration: none !important;
    flex: 1 1 auto;
    min-width: 0;
    max-width: 100%;
    min-height: 36px;
    box-sizing: border-box;
    white-space: nowrap;
    text-align: center;
}
.jc-btn-primary { background: #4f46e5; color: #ffffff !important; border: 1px solid #4f46e5; }
.jc-btn-primary:hover { background: #4338ca; }
.jc-btn-save { background: #ffffff; color: #1e293b !important; border: 1px solid #cbd5e1; }
.jc-btn-save:hover { background: #f8fafc; border-color: #94a3b8; }
.jc-btn-ats { background: #eef2ff; color: #3730a3 !important; border: 1px solid #c7d2fe; }
.jc-btn-ats:hover { background: #e0e7ff; }
.jc-btn-warn { background: #fef2f2; color: #b91c1c !important; border: 1px solid #fca5a5; }
.jc-btn-warn:hover { background: #fee2e2; border-color: #f87171; }
details.jc-more {
    margin: 8px 0 14px 0;
}
details.jc-more > summary {
    cursor: pointer;
    list-style: none;
    text-align: center;
    background: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 10px;
    padding: 10px 14px;
    font-size: 13.5px;
    font-weight: 600;
    color: #334155;
    margin-bottom: 10px;
}
details.jc-more > summary::-webkit-details-marker { display: none; }
details.jc-more > summary:hover { background: #f8fafc; border-color: #4f46e5; color: #4f46e5; }
@media (max-width: 640px) {
    .job-cards-grid { grid-template-columns: minmax(0, 1fr); }
    .job-card { padding: 12px 13px; }
    .jc-btn { font-size: 12.5px; padding: 8px 10px; white-space: normal; line-height: 1.25; }
    .jc-btn-primary { flex: 2 1 130px; }
    .jc-btn-save { flex: 1 1 85px; }
    .jc-btn-ats, .jc-btn-warn { flex: 1 1 100%; }
}
</style>
""", unsafe_allow_html=True)

import html as _html
import re
import urllib.parse

@st.cache_data(ttl=10800, show_spinner=False)
def fetch_all_jobs_from_db():
    supabase_url = os.environ.get("SUPABASE_URL")
    supabase_key = os.environ.get("SUPABASE_KEY")
    if not supabase_url or not supabase_key:
        return []
    try:
        from supabase import create_client, Client
        supabase: Client = create_client(supabase_url, supabase_key)
        jobs = []
        page_size = 1000
        offset = 0
        while True:
            response = supabase.table("jobs").select("id, title, company, location, url, salary, visa_routes, created_at").range(offset, offset + page_size - 1).execute()
            if not response.data:
                break
            jobs.extend(response.data)
            if len(response.data) < page_size:
                break
            offset += page_size
        # Filter strictly to UK-located jobs and deduplicate by canonical URL
        from sponsorship_scout.core.location_filter import is_uk_location
        deduped_by_url = {}
        for row in jobs:
            raw_url = str(row.get("url") or "").strip()
            if not raw_url:
                continue
            if not is_uk_location(row.get("location") or "", url=raw_url, company=row.get("company") or ""):
                continue
            url_lower = raw_url.lower()
            if "jobs.nhs.uk" in url_lower:
                canon_key = url_lower.split("?", 1)[0].split("#", 1)[0].rstrip("/")
            else:
                canon_key = url_lower.rstrip("/")
            existing = deduped_by_url.get(canon_key)
            if existing is None:
                deduped_by_url[canon_key] = row
            else:
                # Prefer clean canonical URL (no query string) or newer created_at
                existing_has_q = "?" in str(existing.get("url") or "")
                row_has_q = "?" in raw_url
                if existing_has_q and not row_has_q:
                    deduped_by_url[canon_key] = row
                elif existing_has_q == row_has_q and str(row.get("created_at") or "") > str(existing.get("created_at") or ""):
                    deduped_by_url[canon_key] = row
        return list(deduped_by_url.values())
    except Exception as e:
        print(f"Failed to fetch jobs: {e}")
        return []

def parse_salary_and_check(salary_str: str) -> str:
    if not salary_str or not isinstance(salary_str, str):
        return '🟠 Amber'
    nums = re.findall(r'\d+(?:,\d{3})*(?:\.\d+)?', salary_str)
    if not nums:
        return '🟠 Amber'
    clean_nums = [float(n.replace(',', '')) for n in nums]
    max_sal = max(clean_nums)
    return '🟢 Green' if max_sal >= 41700 else '🔴 Red'

# Detect whether we are inside one of the 80 /jobs/ or /sponsors/ SEO hubs (which already render a top nav bar)
is_hub_embed = st.query_params.get("auto_search") == "true"

hero_nav_html = (
    ""
    if is_hub_embed
    else (
        "<div class='scout-hero-nav'>"
        "<a href='https://sponsorshipscout.co.uk/tracker/' target='_blank' class='scout-nav-btn scout-nav-ghost'>📋 Free Job Tracker</a>"
        "<a href='https://sponsorshipscout.co.uk/ats-optimizer/' target='_blank' class='scout-nav-btn scout-nav-primary'>🎯 AI CV Optimizer · 30 Free Tokens</a>"
        "<a href='https://sponsorshipscout.co.uk/ats-optimizer/?tool=supporting-statement' target='_blank' class='scout-nav-btn scout-nav-statement'>📝 Supporting Statement</a>"
        "</div>"
    )
)

st.markdown(
    "<div class='scout-hero'>"
    "<div class='scout-hero-top'>"
    "<div>"
    "<div class='scout-hero-brand'>"
    "<h1 class='scout-hero-title'>💼 Sponsorship Scout</h1>"
    "<span class='scout-hero-pill'>100% Free · Latest Licensed Sponsor Jobs</span>"
    "</div>"
    "<p class='scout-hero-sub'><strong>UK Sponsorship Job Scout</strong> — Search 20,000+ live UK visa-sponsored roles pulled directly from employer ATS boards, NHS Trusts, and UK Universities.</p>"
    "</div>"
    f"{hero_nav_html}"
    "</div>"
    "<div class='scout-legend-row'>"
    "<strong>Salary Threshold Checker:</strong>"
    "<span class='scout-legend-pill slp-green'>🟢 ≥ £41,700</span>"
    "<span class='scout-legend-pill slp-red'>🔴 &lt; £41,700</span>"
    "<span class='scout-legend-pill slp-amber'>🟠 Unlisted / Varies</span>"
    "<span>Standard Skilled Worker rate (lower thresholds apply for Health &amp; Care and New Entrants)</span>"
    "</div>"
    "</div>",
    unsafe_allow_html=True,
)

if 'is_searching' not in st.session_state:
    st.session_state.is_searching = False
if 'auto_triggered' not in st.session_state:
    if st.query_params.get("auto_search") == "true":
        st.session_state.is_searching = True
    st.session_state.auto_triggered = True
if 'search_done' not in st.session_state:
    st.session_state.search_done = False
if 'search_messages' not in st.session_state:
    st.session_state.search_messages = []


def trigger_search():
    st.session_state.is_searching = True
    st.session_state.search_done = False
    st.session_state.search_messages = []


with st.container(border=True):
    st.markdown("<div class='scout-card-heading'>🎯 Filter UK Sponsored Jobs</div>", unsafe_allow_html=True)

    with st.expander("ℹ️ Search tips & UK salary threshold guide", expanded=False):
        st.markdown("""
        * **Job Title Keywords:** Comma-separated roles (e.g., `Data Engineer, Software Developer, Python, Nurse, Doctor, Lecturer`). Leave blank when filtering by **Company** to see all roles at that sponsor.
        * **Company (Optional):** Filter by one or more licensed UK sponsors (e.g., `Monzo`, `Wise`, `NHS`, `Palantir`, `University of Oxford`).
        * **Location:** Comma-separated UK cities (e.g., `London, Manchester, Bristol`) or `UK` for nationwide.
        * **Salary Traffic Light:** Based on the standard **£41,700** UK Skilled Worker threshold. Health & Care Worker visas, PhD STEM roles, and New Entrant graduates often qualify at lower thresholds.
        """)

    default_company = st.query_params.get("company", "")
    default_title = st.query_params.get("search", "" if default_company else "Data Engineer")
    default_loc = st.query_params.get("location", "UK" if default_company else "London")

    row1_col1, row1_col2, row1_col3 = st.columns([2, 1.5, 1.5])
    with row1_col1:
        job_title = st.text_input("Job Title Keywords", default_title, help="Comma-separated keywords for job titles. Leave blank to show all roles for a specific company.")
    with row1_col2:
        company_filter = st.text_input("Company (Optional)", default_company, help="Comma-separated sponsor names (e.g. Monzo, Wise, NHS, Palantir).")
    with row1_col3:
        location = st.text_input("Location", default_loc, help="Comma-separated locations (or UK for nationwide).")

    row2_col1, row2_col2 = st.columns(2)
    with row2_col1:
        role_level = st.selectbox("Role Level", ["Any", "Junior / Entry", "Mid Level", "Senior / Lead", "Director / Exec"])
    with row2_col2:
        salary_threshold = st.selectbox("Salary Threshold", ["Any", "Meets Threshold or Unknown", "Strictly Meets Threshold"])

    cv_text = st.text_area("Paste your CV (Optional for ATS Match)", help="Paste your CV text to get a match score against full job descriptions.", max_chars=50000, height=110)
    st.markdown(
        "<p style='font-size: 11px; color: #64748b; margin-top: -6px; margin-bottom: 4px; line-height: 1.45;'>"
        "Runs an instant top-keyword scan against full job descriptions — use "
        "<a href='https://sponsorshipscout.co.uk/ats-optimizer/' target='_blank' rel='noopener noreferrer' style='color: #4f46e5; font-weight: 600; text-decoration: underline;'>Career Studio</a> "
        "for a Full CV Audit, impact bullets, UK Cover Letter, and NHS/University Supporting Statement."
        "</p>"
        "<p style='font-size: 11px; color: #64748b; margin-top: 0; margin-bottom: 10px; line-height: 1.45;'>"
        "Your CV is temporarily securely stored for 24 hours to enable AI ATS Optimization, then permanently deleted. We never sell applicant data — feel free to omit your name and contact details before pasting."
        "</p>",
        unsafe_allow_html=True,
    )

    btn_label = "⏳ Searching UK Sponsors..." if st.session_state.is_searching else "🚀 Find Sponsored Jobs"
    btn_col1, btn_col2, btn_col3 = st.columns([1, 2, 1])
    with btn_col2:
        st.button(btn_label, type="primary", use_container_width=True, disabled=st.session_state.is_searching, on_click=trigger_search)

    if st.session_state.is_searching:
        loading_msg = "Scanning 20,000+ UK sponsored jobs & scoring your CV..." if cv_text.strip() else "Scanning 20,000+ live UK sponsored jobs..."
        st.markdown(
            f"<div class='scout-loading-bar' role='status' aria-live='polite'>"
            f"<span class='scout-spinner'></span>"
            f"<span>{loading_msg} Please wait…</span>"
            f"</div>",
            unsafe_allow_html=True,
        )

def _matches_company(company_lower: str, company_terms: list) -> bool:
    if not company_terms:
        return True
    for term in company_terms:
        if len(term) <= 4:
            # Strict word-boundary match for short company names (e.g. arm, ey, meta, wise, gsk, nhs)
            if re.search(r'\b' + re.escape(term) + r'\b', company_lower):
                return True
        else:
            if term in company_lower:
                return True
    return False

def _filter_jobs(all_jobs, titles, locs, company_terms, role_level, salary_threshold):
    broad_uk_terms = {"uk", "gb", "united kingdom"}
    user_searched_broad_loc = any(l in broad_uk_terms for l in locs) if locs else False
    uk_terms = set()
    if user_searched_broad_loc:
        uk_terms = {"uk", "united kingdom", "gb", "england", "scotland", "wales", "northern ireland", "london", "manchester", "birmingham", "leeds", "glasgow", "liverpool", "newcastle", "sheffield", "belfast", "bristol", "edinburgh", "cardiff", "cambridge", "oxford", "reading", "derby", "southampton", "stevenage", "bournemouth", "farnborough"}

    matched = []
    for job in all_jobs:
        title_lower = str(job.get('title') or '').lower()
        loc_lower = str(job.get('location') or '').lower()
        company = str(job.get('company') or '')
        company_lower = company.lower()

        if company_terms and not _matches_company(company_lower, company_terms):
            continue

        matches_title = True
        if titles:
            from rapidfuzz import fuzz
            matches_title = False
            for term in titles:
                if len(term) <= 3:
                    # Require strict word boundary for short acronyms like "AI", "HR", "UX" to prevent "Trainee" matching "ai"
                    if re.search(r'\b' + re.escape(term) + r'\b', title_lower):
                        matches_title = True
                        break
                else:
                    if fuzz.partial_ratio(term, title_lower) > 75 or fuzz.token_set_ratio(term, title_lower) > 75:
                        matches_title = True
                        break

        matches_loc = True
        if locs:
            url_lower = (job.get('url') or '').lower()
            is_nhs = "jobs.nhs.uk" in url_lower or "nhs" in company_lower

            if is_nhs and user_searched_broad_loc:
                matches_loc = True
            else:
                if user_searched_broad_loc:
                    matches_loc = any(re.search(r'\b' + re.escape(uk_term) + r'\b', loc_lower) for uk_term in uk_terms)
                else:
                    def _check_loc(user_loc, job_loc):
                        if re.search(r'\b' + re.escape(user_loc) + r'\b', job_loc):
                            if user_loc == 'york' and 'new york' in job_loc:
                                return False
                            return True
                        return False
                    matches_loc = any(_check_loc(l, loc_lower) for l in locs)

        matches_level = True
        if role_level != "Any":
            level_keywords_junior = [
                "junior", "jr", "entry", "entry-level", "entry level",
                "graduate", "grad", "new grad", "trainee",
                "intern", "internship", "apprentice", "apprenticeship",
                "placement", "early career", "early careers", "summer analyst"
            ]
            level_keywords_senior = ["senior", "sr", "lead", "principal", "head", "staff", "manager", "architect"]
            level_keywords_director = ["director", "vp", "vice president", "svp", "evp", "chief", "cto", "cfo", "cio", "ciso", "coo", "ceo"]
            if role_level == "Junior / Entry":
                matches_level = any(re.search(rf'\b{re.escape(k)}\b', title_lower) for k in level_keywords_junior)
            elif role_level == "Senior / Lead":
                matches_level = any(re.search(rf'\b{re.escape(k)}\b', title_lower) for k in level_keywords_senior)
            elif role_level == "Director / Exec":
                matches_level = any(re.search(rf'\b{re.escape(k)}\b', title_lower) for k in level_keywords_director)
            elif role_level == "Mid Level":
                matches_level = not any(re.search(rf'\b{re.escape(k)}\b', title_lower) for k in (level_keywords_junior + level_keywords_senior + level_keywords_director))

        if matches_title and matches_loc and matches_level:
            salary = " ".join(str(job.get('salary') or '').split())
            job_copy = dict(job)
            job_copy['salary'] = salary
            job_copy['Salary Check'] = parse_salary_and_check(salary)

            matches_salary = True
            if salary_threshold == "Strictly Meets Threshold":
                matches_salary = job_copy['Salary Check'] == '🟢 Green'
            elif salary_threshold == "Meets Threshold or Unknown":
                matches_salary = job_copy['Salary Check'] in ['🟢 Green', '🟠 Amber']

            if matches_salary:
                import urllib.parse
                job_copy['routes'] = job_copy.get('visa_routes', 'Unknown')
                encoded_track_id = urllib.parse.quote_plus(str(job_copy.get('id') or ''))
                job_copy['Track Job'] = f"https://sponsorshipscout.co.uk/tracker/?add_job_id={encoded_track_id}" if encoded_track_id else None
                job_copy['Details'] = f"https://sponsorshipscout.co.uk/job/{encoded_track_id}" if encoded_track_id else job_copy.get('url')
                matched.append(job_copy)
    return matched

if st.session_state.is_searching:
    with st.spinner("🚀 Searching database and analyzing CV..."):
        if 0 < len(cv_text.strip()) < 300:
            cv_text = ""
            st.session_state.search_messages.append(("warning", "⚠️ The text provided is too short to be a valid CV. Proceeding with standard job search without ATS scoring."))
        
        titles = [t.strip().lower() for t in job_title.split(",") if t.strip()]
        locs = [l.strip().lower() for l in location.split(",") if l.strip()]
        company_terms = [c.strip().lower() for c in company_filter.split(",") if c.strip()]
    
        all_jobs = fetch_all_jobs_from_db()
        if not all_jobs:
            if not os.environ.get("SUPABASE_URL"):
                st.session_state.search_messages.append(("error", "Database connection missing. Please configure SUPABASE_URL and SUPABASE_KEY."))
            else:
                st.session_state.search_messages.append(("error", "Failed to fetch jobs or database is empty."))
        else:
            st.session_state.search_messages.append(("info", f"Loaded **{len(all_jobs)}** sponsored jobs from the database."))

        if all_jobs:
            new_jobs = _filter_jobs(all_jobs, titles, locs, company_terms, role_level, salary_threshold)

            # If a sponsor hub filtered by company has 0 openings in the current public ATS snapshot,
            # fall back transparently to similar roles across verified UK licensed sponsors so the user never hits a dead end.
            if company_terms and not new_jobs:
                fallback_raw = st.query_params.get("fallback_search", "")
                fallback_titles = titles or [t.strip().lower() for t in fallback_raw.split(",") if t.strip()]
                if fallback_titles:
                    fallback_jobs = _filter_jobs(all_jobs, fallback_titles, locs, [], role_level, salary_threshold)
                    if fallback_jobs:
                        st.session_state.search_messages.append((
                            "warning",
                            f"ℹ️ No live openings directly from **{company_filter}** were detected in today's public ATS snapshot (some employers post exclusively on private portals or update on our next daily scan). Showing **{len(fallback_jobs)} verified UK licensed sponsor openings** for similar roles below — or clear the Company filter to browse all jobs."
                        ))
                        titles = fallback_titles
                        new_jobs = fallback_jobs
        
            if new_jobs:
                if cv_text.strip():
                    try:
                        import math
                        from collections import Counter

                        # Unified Unigram + Bigram Keyword Match scorer (kept identical to Career Studio)
                        _ATS_STOP_WORDS = {
                            "a","about","above","across","after","again","against","all","along","also","although","am","among","an","and","another","any","appropriate","are","arent","around","as","associated","at","be","because","been","before","behind","being","below","beside","best","between","beyond","both","building","business","but","by","can","candidate","candidates","cannot","cant","career","careers","class","click","closely","closing","collaborate","collaborating","collaboration","company","competitive","confident","contact","contract","could","culture","currently","date","day","deliver","delivering","delivery","demonstrate","demonstrated","desirable","detail","details","development","did","didnt","directly","disability","diversity","do","does","doesnt","doing","done","dont","drive","driven","driving","during","dynamic","each","effectively","efficiently","either","eligible","eligibility","email","employer","end","ensure","environment","equal","equivalent","essential","etc","even","every","excellent","exciting","experience","fast","few","first","fixed","flexible","for","from","full","further","future","get","global","good","great","growing","had","hands","has","have","having","he","help","her","here","hers","herself","high","highly","him","himself","his","holiday","hours","how","however","hybrid","ideal","ideally","if","in","including","inclusion","information","inside","interpersonal","interview","into","is","isnt","it","its","itself","job","jobs","join","just","key","kingdom","know","knowledge","lead","leading","learning","least","leave","less","level","like","location","london","looking","made","make","making","many","may","me","might","more","most","motivated","much","must","my","myself","necessary","need","neither","new","next","no","nor","not","note","now","of","off","offer","office","on","once","one","only","onto","opportunity","or","organisational","organizational","oriented","other","others","our","ours","ourselves","out","outside","over","own","paced","package","part","passionate","pension","people","per","permanent","please","plus","position","post","prefer","preferred","previously","proactive","project","projects","proven","provide","range","record","recruiter","recruitment","regularly","related","relevant","remote","required","responsibilities","responsibility","right","role","salary","same","see","self","send","shall","she","should","since","skills","so","solutions","some","sponsorship","starter","step","steps","still","strong","submit","successful","such","support","take","team","term","than","that","the","their","theirs","them","themselves","then","there","therefore","these","they","this","those","though","through","throughout","thus","time","to","today","too","toward","towards","track","two","uk","under","understanding","united","until","up","upon","use","using","vacancies","vacancy","values","various","verbal","very","via","visa","visit","want","was","wasnt","way","we","website","week","well","were","werent","what","when","where","whether","which","while","whilst","who","whom","whose","why","wide","will","with","within","without","wont","work","working","world","would","written","years","you","your","yours","yourself","yourselves"
                        }
                        _SHORT_TECH_TERMS = {"c#", "go", "ai", "ml", "bi", "qa", "ui", "ux", "ci", "cd", "js", "ts"}
                        _CLAUSE_SPLIT_RE = re.compile(r"\.(?=\s|$)|[,;:!?()\[\]{}\n\r\t|•·–—]+")

                        def _strip_jd_meta_header(jd_str: str) -> str:
                            lines = (jd_str or "").splitlines()
                            idx = 0
                            while idx < len(lines) and re.match(r"^(Role|Company|Location|Salary):\s*", lines[idx], re.I):
                                idx += 1
                            if idx > 0:
                                while idx < len(lines) and not lines[idx].strip():
                                    idx += 1
                                return "\n".join(lines[idx:])
                            return jd_str or ""

                        def _extract_ats_terms(text: str):
                            unigrams = []
                            bigrams = []
                            for clause in _CLAUSE_SPLIT_RE.split((text or "").lower()):
                                cleaned = re.sub(r"[^a-z0-9+#.\s-]", " ", clause)
                                prev_valid = None
                                for raw_tok in cleaned.split():
                                    tok = re.sub(r"[.-]+$", "", re.sub(r"^-+", "", raw_tok))
                                    if not tok or tok.isdigit() or tok in _ATS_STOP_WORDS or (len(tok) <= 2 and tok not in _SHORT_TECH_TERMS):
                                        prev_valid = None
                                        continue
                                    unigrams.append(tok)
                                    if prev_valid is not None and prev_valid != tok:
                                        bigrams.append(f"{prev_valid} {tok}")
                                    prev_valid = tok
                            return unigrams, bigrams

                        cv_unigrams, cv_bigrams = _extract_ats_terms(cv_text)
                        cv_unigram_set = set(cv_unigrams)
                        cv_bigram_set = set(cv_bigrams)

                        # LAZY FETCH DESCRIPTIONS FOR MATCHED JOBS ONLY
                        job_ids = [j['id'] for j in new_jobs if 'id' in j]
                        descriptions_map = {}
                        cv_uuid = ""
                        if job_ids:
                            supabase_url = os.environ.get("SUPABASE_URL")
                            supabase_key = os.environ.get("SUPABASE_KEY")
                            if supabase_url and supabase_key:
                                from supabase import create_client, Client
                                import concurrent.futures
                                supabase: Client = create_client(supabase_url, supabase_key)
                            
                                try:
                                    cv_insert = supabase.table("temp_cvs").insert({"cv_text": cv_text.strip()}).execute()
                                    if cv_insert.data:
                                        cv_uuid = cv_insert.data[0].get("id", "")
                                except Exception as e:
                                    st.session_state.search_messages.append(("warning", f"Failed to store CV temporarily: {e}"))
                                
                                def fetch_chunk(chunk):
                                    results = []
                                    try:
                                        # Split the 300-item chunk internally into 150-item sub-chunks 
                                        # to avoid hitting Kong's 8KB URI limit with 300 UUIDs (~11KB)
                                        for i in range(0, len(chunk), 150):
                                            sub_chunk = chunk[i:i+150]
                                            resp = supabase.table("jobs").select("id, description").in_("id", sub_chunk).execute()
                                            if resp.data:
                                                results.extend(resp.data)
                                        return results
                                    except Exception as e:
                                        print(f"Failed to fetch chunk: {e}")
                                        return []

                                chunks = [job_ids[i:i+300] for i in range(0, len(job_ids), 300)]
                                with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
                                    futures = [executor.submit(fetch_chunk, c) for c in chunks]
                                    for future in concurrent.futures.as_completed(futures):
                                        for row in future.result():
                                            descriptions_map[row['id']] = row.get('description', '')

                        st.session_state.last_cv_uuid = cv_uuid
                        for job in new_jobs:
                            raw_desc = str(descriptions_map.get(job.get('id')) or '').strip()
                            encoded_job_id = urllib.parse.quote_plus(str(job.get('id') or ''))
                            if cv_uuid:
                                opt_qs = f"cv_id={urllib.parse.quote_plus(str(cv_uuid))}&job_id={encoded_job_id}"
                            else:
                                opt_qs = f"job_id={encoded_job_id}"
                            job['Boost ATS Score'] = f"https://sponsorshipscout.co.uk/ats-optimizer/?{opt_qs}"

                            if len(raw_desc) < 200:
                                job['CV Match Score'] = "—"
                                job['_raw_score'] = None
                                job['ATS Status'] = "📄 JD Preview"
                                continue

                            jd_uni, jd_bi = _extract_ats_terms(_strip_jd_meta_header(raw_desc))
                            if jd_uni:
                                uni_counts = Counter(jd_uni)
                                bi_counts = Counter(jd_bi)
                                candidates = [(c * 2, c, w, False) for w, c in uni_counts.items()]
                                candidates.extend((c * 3, c, p, True) for p, c in bi_counts.items() if c >= 2)
                                candidates.sort(key=lambda item: (-item[0], -item[1], item[2]))
                                top_terms = []
                                bi_selected = 0
                                for _, _, term, is_bi in candidates:
                                    if is_bi:
                                        if bi_selected >= 12:
                                            continue
                                        bi_selected += 1
                                    top_terms.append((term, is_bi))
                                    if len(top_terms) >= 30:
                                        break
                                matches = sum(1 for term, is_bi in top_terms if (term in cv_bigram_set if is_bi else term in cv_unigram_set))
                                score = int(math.floor((matches / len(top_terms)) * 100.0 + 0.5)) if top_terms else 0
                            else:
                                score = 0

                            job['CV Match Score'] = f"{score}%"
                            job['_raw_score'] = float(score)
                            if score >= 95:
                                job['ATS Status'] = "✅ Strong Match"
                            else:
                                job['ATS Status'] = "⚠️ Low Score (Fails ATS)"

                        new_jobs.sort(key=lambda x: (x.get('_raw_score') is not None, x.get('_raw_score') if x.get('_raw_score') is not None else -1.0), reverse=True)
                    except Exception as e:
                        st.session_state.search_messages.append(("warning", f"Could not calculate CV match score: {e}"))
                else:
                    st.session_state.last_cv_uuid = ""

                exact_matches = []
                broader_matches = []
                for job in new_jobs:
                    title_lower = str(job.get('title') or '').lower()
                    is_exact = any(term in title_lower for term in titles) if titles else True
                    if is_exact:
                        exact_matches.append(job)
                    else:
                        broader_matches.append(job)
            
                st.session_state.exact_matches = exact_matches
                st.session_state.broader_matches = broader_matches
            else:
                st.session_state.exact_matches = []
                st.session_state.broader_matches = []
        else:
            st.session_state.exact_matches = []
            st.session_state.broader_matches = []

        st.session_state.is_searching = False
        st.session_state.search_done = True
        st.rerun()

def _clean_inline(val, fallback: str = "") -> str:
    txt = " ".join(str(val or "").split())
    return _html.escape(txt if txt else fallback)


def _safe_http_url(url_val) -> str:
    s = " ".join(str(url_val or "").split())
    if s.startswith("https://") or s.startswith("http://"):
        return _html.escape(s, quote=True)
    return ""


def _build_single_card_html(job: dict) -> str:
    company = _clean_inline(job.get("company"), "Verified Sponsor")
    title = _clean_inline(job.get("title"), "UK Sponsored Role")
    loc = _clean_inline(job.get("location"), "United Kingdom")
    routes = _clean_inline(job.get("routes") or job.get("visa_routes"), "Skilled Worker")
    salary_raw = " ".join(str(job.get("salary") or "").split())
    salary_check = str(job.get("Salary Check") or "🟠 Amber")

    if "Green" in salary_check:
        pill_cls = "jc-pill-green"
        pill_txt = f"🟢 {_html.escape(salary_raw) if salary_raw else 'Meets £41.7k'}"
    elif "Red" in salary_check:
        pill_cls = "jc-pill-red"
        pill_txt = f"🔴 {_html.escape(salary_raw) if salary_raw else 'Below £41.7k'}"
    else:
        pill_cls = "jc-pill-amber"
        pill_txt = f"🟠 {_html.escape(salary_raw) if salary_raw else 'Salary unlisted'}"

    ats_badge = ""
    match_tier = "none"
    score_val_str = str(job.get("CV Match Score") or "").strip()
    if score_val_str and score_val_str != "—":
        raw_score = job.get("_raw_score")
        if raw_score is None:
            try:
                raw_score = float(score_val_str.replace("%", "").strip())
            except ValueError:
                raw_score = None
        if raw_score is not None:
            score_txt = _clean_inline(score_val_str)
            if raw_score >= 95:
                match_tier = "high"
                ats_badge = f"<span class='jc-pill jc-pill-green'>✅ Top Keywords: {score_txt}</span>"
            elif raw_score >= 65:
                match_tier = "medium"
                ats_badge = f"<span class='jc-pill jc-pill-amber'>⚠️ Top Keywords: {score_txt}</span>"
            else:
                match_tier = "low"
                ats_badge = f"<span class='jc-pill jc-pill-red'>⚠️ Top Keywords: {score_txt}</span>"

    apply_href = _safe_http_url(job.get("url"))
    track_href = _safe_http_url(job.get("Track Job"))
    detail_href = _safe_http_url(job.get("Details"))
    if not detail_href and job.get("id"):
        detail_href = f"https://sponsorshipscout.co.uk/job/{urllib.parse.quote_plus(str(job.get('id')))}"

    ats_href = _safe_http_url(job.get("Boost ATS Score"))
    if not ats_href and job.get("id"):
        enc_id = urllib.parse.quote_plus(str(job.get("id")))
        ats_href = f"https://sponsorshipscout.co.uk/ats-optimizer/?job_id={enc_id}"

    raw_url_lower = str(job.get("url") or "").lower()
    raw_company_lower = str(job.get("company") or "").lower()
    is_supporting_role = (
        "jobs.nhs.uk" in raw_url_lower
        or "jobs.ac.uk" in raw_url_lower
        or any(tok in raw_company_lower for tok in ("nhs", "university", "college", "council", "trust"))
    )

    primary_href = detail_href or apply_href
    actions = []
    if primary_href:
        actions.append(f"<a href='{primary_href}' target='_blank' rel='noopener noreferrer' class='jc-btn jc-btn-primary'>View &amp; Apply →</a>")
    if track_href:
        actions.append(f"<a href='{track_href}' target='_blank' rel='noopener noreferrer' class='jc-btn jc-btn-save'>📌 Save</a>")
    if ats_href:
        if is_supporting_role:
            sep = "&amp;" if "?" in ats_href else "?"
            stmt_href = f"{ats_href}{sep}tool=supporting-statement"
            if match_tier in ("low", "medium"):
                actions.append(f"<a href='{stmt_href}' target='_blank' rel='noopener noreferrer' class='jc-btn jc-btn-warn'>⚠️ Supporting Statement</a>")
            elif match_tier == "high":
                actions.append(f"<a href='{stmt_href}' target='_blank' rel='noopener noreferrer' class='jc-btn jc-btn-ats'>📝 Draft Supporting Statement</a>")
            else:
                actions.append(f"<a href='{stmt_href}' target='_blank' rel='noopener noreferrer' class='jc-btn jc-btn-ats'>📝 Supporting Statement</a>")
        elif match_tier == "low":
            actions.append(f"<a href='{ats_href}' target='_blank' rel='noopener noreferrer' class='jc-btn jc-btn-warn'>⚠️ Fix Missing Keywords</a>")
        elif match_tier == "medium":
            actions.append(f"<a href='{ats_href}' target='_blank' rel='noopener noreferrer' class='jc-btn jc-btn-warn'>⚠️ Boost CV Match</a>")
        elif match_tier == "high":
            actions.append(f"<a href='{ats_href}' target='_blank' rel='noopener noreferrer' class='jc-btn jc-btn-ats'>✨ Full CV Audit &amp; Cover Letter</a>")
        else:
            actions.append(f"<a href='{ats_href}' target='_blank' rel='noopener noreferrer' class='jc-btn jc-btn-ats'>🎯 Tailor CV for Role</a>")

    nudge_html = ""
    if match_tier == "high":
        if is_supporting_role:
            nudge_html = "<div class='jc-nudge'>CV keywords match — panels still shortlist on your Supporting Statement.</div>"
        else:
            nudge_html = "<div class='jc-nudge'>Top keywords match — Full AI Audit, impact bullets &amp; UK Cover Letter not done yet.</div>"

    title_html = (
        f"<a href='{primary_href}' target='_blank' rel='noopener noreferrer' class='jc-title-link'>{title}</a>"
        if primary_href
        else title
    )

    return (
        "<div class='job-card'>"
        f"<div class='job-card-top'><span class='jc-company'>{company}</span>"
        f"<div class='jc-badges'><span class='jc-pill {pill_cls}'>{pill_txt}</span>{ats_badge}</div></div>"
        f"<div class='job-card-title'>{title_html}</div>"
        f"<div class='job-card-meta'>📍 {loc}<br>🛂 {routes}</div>"
        f"{nudge_html}"
        f"<div class='job-card-actions'>{''.join(actions)}</div>"
        "</div>"
    )


def _render_paginated_cards(jobs_list: list, state_key: str, page_size: int = 20):
    total = len(jobs_list)
    if not total:
        return
    total_pages = max(1, (total + page_size - 1) // page_size)
    if state_key not in st.session_state or st.session_state[state_key] > total_pages:
        st.session_state[state_key] = 1
    page = st.session_state[state_key]
    start = (page - 1) * page_size
    end = min(start + page_size, total)

    cards_html = "".join(_build_single_card_html(j) for j in jobs_list[start:end]).replace("\n", " ")
    st.markdown(f"<div class='job-cards-grid'>{cards_html}</div>", unsafe_allow_html=True)

    if total_pages > 1:
        p1, p2, p3 = st.columns([1, 2, 1])
        with p1:
            if st.button("⬅️ Previous", key=f"{state_key}_prev", disabled=(page <= 1), use_container_width=True):
                st.session_state[state_key] = page - 1
                st.rerun()
        with p2:
            st.markdown(
                f"<div style='text-align:center; padding-top:8px; font-size:13px; color:#475569; font-weight:600;'>"
                f"Showing {start + 1}–{end} of {total} (Page {page} / {total_pages})</div>",
                unsafe_allow_html=True,
            )
        with p3:
            if st.button("Next ➡️", key=f"{state_key}_next", disabled=(page >= total_pages), use_container_width=True):
                st.session_state[state_key] = page + 1
                st.rerun()


if st.session_state.search_done:
    st.markdown("<div id='results-anchor'></div>", unsafe_allow_html=True)
    for msg_type, msg in st.session_state.get('search_messages', []):
        if msg_type == "warning":
            st.warning(msg)
        elif msg_type == "error":
            st.error(msg)
        elif msg_type == "info":
            st.info(msg)
            
    exact_matches = st.session_state.get('exact_matches', [])
    broader_matches = st.session_state.get('broader_matches', [])
    last_cv_uuid = st.session_state.get('last_cv_uuid', '')
    studio_banner_href = (
        f"https://sponsorshipscout.co.uk/ats-optimizer/?cv_id={urllib.parse.quote_plus(str(last_cv_uuid))}"
        if last_cv_uuid
        else "https://sponsorshipscout.co.uk/ats-optimizer/"
    )
    
    ats_cta_banner_html = (
        "<div class='scout-banner' style='margin-bottom: 12px; font-size: 13px; color: #475569;'>"
        "<div class='scout-banner-text'><strong style='color: #0f172a;'>🎯 Stop Getting Filtered Out by ATS &amp; Shortlisting Panels</strong><br>Tailor your <b>Full CV</b>, draft a <b>Supporting Statement</b> (NHS &amp; UK Universities), or generate a <b>UK Cover Letter</b> for any role below in seconds — <b>30 free tokens included, no subscription</b>.</div>"
        "<div class='scout-banner-actions'>"
        f"<a href='{studio_banner_href}' target='_blank' style='display: inline-block; background-color: #4f46e5; color: #ffffff; padding: 8px 14px; border-radius: 8px; text-decoration: none; font-weight: 600; font-size: 13px; white-space: nowrap; box-shadow: 0 2px 4px rgba(79,70,229,0.2);'>🎯 Open Career Studio</a>"
        "<a href='https://sponsorshipscout.co.uk/tracker/' target='_blank' style='display: inline-block; background-color: #ffffff; color: #1e293b; border: 1px solid #cbd5e1; padding: 8px 14px; border-radius: 8px; text-decoration: none; font-weight: 600; font-size: 13px; white-space: nowrap;'>📋 Free Job Tracker</a>"
        "</div>"
        "</div>"
    )

    table_col_config = {
        "Track Job": st.column_config.LinkColumn("Track Job", display_text="📌 Save", width="small"),
        "Details": st.column_config.LinkColumn("View & Apply", display_text="View & Apply →", width="small"),
        "Salary Check": st.column_config.TextColumn("Salary Threshold Checker"),
        "Boost ATS Score": st.column_config.LinkColumn("Boost ATS Score", display_text="🎯 Tailor / Optimize")
    }
    ordered_cols = ['Track Job', 'company', 'title', 'Details', 'Salary Check', 'salary', 'location', 'CV Match Score', 'ATS Status', 'Boost ATS Score', 'routes', 'created_at']

    def _is_supporting_majority(jobs_list: list) -> bool:
        if not jobs_list:
            return False
        supporting_count = sum(
            1
            for j in jobs_list
            if "jobs.nhs.uk" in str(j.get("url") or "").lower()
            or "jobs.ac.uk" in str(j.get("url") or "").lower()
            or any(tok in str(j.get("company") or "").lower() for tok in ("nhs", "university", "college", "council", "trust"))
        )
        return supporting_count >= max(1, len(jobs_list) // 2)

    def _build_low_match_alert(jobs_list: list) -> str:
        if not jobs_list:
            return ""
        if _is_supporting_majority(jobs_list):
            return (
                "🚨 **Your CV is scoring low against the shortlisting criteria for some of these roles.** "
                "NHS Trusts, UK universities, and public-sector panels score your **Supporting Statement** against every Essential criterion in the Person Specification — missing key evidence means missing the shortlist. "
                "👉 **Click '⚠️ Supporting Statement' (or '⚠️ Boost CV Match') below to tailor your application for that exact role.**"
            )
        return (
            "🚨 **Your CV is failing the automated ATS screen for some of these jobs.** "
            "Your CV is missing critical keywords. Companies use Applicant Tracking Systems to automatically reject CVs that don't match the Job Description. "
            "👉 **Click '⚠️ Fix Missing Keywords' / '⚠️ Boost CV Match' (or '⚠️ Supporting Statement' for NHS & University roles) below to tailor your application for that specific role.**"
        )

    def _build_high_match_tip(jobs_list: list) -> str:
        if not jobs_list:
            return ""
        if _is_supporting_majority(jobs_list):
            return (
                "✅ **Strong CV keyword overlap — your CV is already pre-loaded!** "
                "NHS Trusts, UK universities, and public-sector panels still shortlist on your **Supporting Statement**. "
                "👉 **Click '📝 Draft Supporting Statement' on any role below to stand out (30 free tokens included).**"
            )
        return (
            "✅ **Top keywords match — your CV is already pre-loaded!** "
            "Full AI Audit, impact bullets & UK Cover Letter not done yet. "
            "👉 **Click '✨ Full CV Audit & Cover Letter' on any role below (30 free tokens included).**"
        )

    if exact_matches or broader_matches:
        view_mode = st.radio(
            "Display Mode",
            ["Cards", "Table"],
            index=0,
            horizontal=True,
            label_visibility="collapsed",
        )

        if exact_matches:
            st.success(f"Found {len(exact_matches)} exact matches!")
            df_exact = pd.DataFrame(exact_matches)
            df_exact = df_exact[[c for c in ordered_cols if c in df_exact.columns] + [c for c in df_exact.columns if c not in ordered_cols and c not in ('description', '_raw_score', 'id', 'visa_routes', 'url')]]
        
            col1, col2 = st.columns(2)
            with col1:
                st.metric("Total Exact Matches", len(df_exact))
            with col2:
                st.metric("Unique Companies", df_exact['company'].nunique())
            
            st.markdown(ats_cta_banner_html, unsafe_allow_html=True)
            
            if 'ATS Status' in df_exact.columns and (df_exact['ATS Status'] == "⚠️ Low Score (Fails ATS)").any():
                st.error(_build_low_match_alert(exact_matches))
            elif 'ATS Status' in df_exact.columns and (df_exact['ATS Status'] == "✅ Strong Match").any():
                st.info(_build_high_match_tip(exact_matches))
            
            if view_mode == "Table":
                st.dataframe(df_exact, use_container_width=True, column_config=table_col_config, hide_index=True)
            else:
                _render_paginated_cards(exact_matches, "exact_cards_page", page_size=24)
        else:
            st.warning("We couldn't find an exact match for your search, but here are other roles like it:")
        
        if broader_matches:
            if exact_matches:
                st.info(f"Found {len(broader_matches)} broader matches similar to your search:")
            df_broad = pd.DataFrame(broader_matches)
            df_broad = df_broad[[c for c in ordered_cols if c in df_broad.columns] + [c for c in df_broad.columns if c not in ordered_cols and c not in ('description', '_raw_score', 'id', 'visa_routes', 'url')]]
        
            st.markdown(ats_cta_banner_html, unsafe_allow_html=True)

            if 'ATS Status' in df_broad.columns and (df_broad['ATS Status'] == "⚠️ Low Score (Fails ATS)").any():
                st.error(_build_low_match_alert(broader_matches))
            elif 'ATS Status' in df_broad.columns and (df_broad['ATS Status'] == "✅ Strong Match").any():
                st.info(_build_high_match_tip(broader_matches))
            
            if view_mode == "Table":
                st.dataframe(df_broad, use_container_width=True, column_config=table_col_config, hide_index=True)
            else:
                _render_paginated_cards(broader_matches, "broad_cards_page", page_size=24)
    else:
        st.warning("No sponsored jobs found matching your criteria.")

    components.html(
        """
        <script>
        const target = window.parent.document.querySelector('#results-anchor, .stDataFrame, [data-testid="stDataFrame"]');
        if(target) {
            target.scrollIntoView({behavior: 'smooth', block: 'start'});
        }
        </script>
        """,
        height=0
    )

st.markdown(
    """
    <div class="scout-banner" style="padding: 14px 18px; border-radius: 12px; margin-top: 28px;">
        <div class="scout-banner-text">
            <div style="color: #0f172a; font-size: 14px; font-weight: 700; margin-bottom: 3px;">💼 Built Free &amp; Open-Source by TinyToolzHub</div>
            <div style="color: #64748b; font-size: 12.5px; line-height: 1.5;">
                If Sponsorship Scout helped you discover sponsors or land interviews, feel free to buy the maker a coffee — or explore our other productivity micro-tools on <b>TinyToolz</b>.
            </div>
        </div>
        <div class="scout-banner-actions">
            <a href="https://ko-fi.com/sponsorshipscout" target="_blank" style="display: inline-block; background-color: #ffffff; color: #334155; border: 1px solid #cbd5e1; padding: 8px 14px; border-radius: 8px; text-decoration: none; font-weight: 600; font-size: 13px; white-space: nowrap;">☕ Buy Me a Coffee</a>
            <a href="https://tinytoolzhub.org/?utm_source=sponsorship_scouter" target="_blank" style="display: inline-block; background-color: #eef2ff; color: #4f46e5; border: 1px solid #c7d2fe; padding: 8px 14px; border-radius: 8px; text-decoration: none; font-weight: 600; font-size: 13px; white-space: nowrap;">🧰 Explore TinyToolz</a>
        </div>
    </div>
    <div style="height: 65px;"></div>
    """,
    unsafe_allow_html=True
)
