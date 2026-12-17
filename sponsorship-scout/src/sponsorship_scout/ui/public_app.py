import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))

import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
from supabase import create_client, Client

st.set_page_config(page_title="UK Sponsorship Job Scout", layout="wide")

st.markdown("""

<style>
@font-face {
    font-family: "Newsreader";
    src: url("https://sponsorshipscout.co.uk/assets/fonts/newsreader-500.woff2") format("woff2");
    font-weight: 500;
    font-style: normal;
    font-display: swap;
}
@font-face {
    font-family: "Newsreader";
    src: url("https://sponsorshipscout.co.uk/assets/fonts/newsreader-700.woff2") format("woff2");
    font-weight: 700;
    font-style: normal;
    font-display: swap;
}
@font-face {
    font-family: "IBM Plex Sans";
    src: url("https://sponsorshipscout.co.uk/assets/fonts/ibm-plex-sans-400.woff2") format("woff2");
    font-weight: 400;
    font-style: normal;
    font-display: swap;
}
@font-face {
    font-family: "IBM Plex Sans";
    src: url("https://sponsorshipscout.co.uk/assets/fonts/ibm-plex-sans-600.woff2") format("woff2");
    font-weight: 600;
    font-style: normal;
    font-display: swap;
}
@font-face {
    font-family: "IBM Plex Mono";
    src: url("https://sponsorshipscout.co.uk/assets/fonts/ibm-plex-mono-500.woff2") format("woff2");
    font-weight: 500;
    font-style: normal;
    font-display: swap;
}

:root {
    --bg: #f4f6f9;
    --surface: #ffffff;
    --surface-alt: #e9eef5;
    --text: #0d1b2a;
    --text-muted: #3b4d63;
    --line: #cfd8e3;
    --line-strong: #647a91;
    --accent: #0b4f6c;
    --accent-hover: #083c52;
    --accent-soft: #e7f1f6;
    --verified: #046c4e;
    --verified-bg: #e6f4ef;
    --verified-text: #03543f;
    --caution-bg: #e6f0f8;
    --caution-text: #103b5c;
    --danger: #9f1239;
    --danger-bg: #fdf2f4;
    --danger-text: #881337;
    --font-display: "Newsreader", Georgia, "Times New Roman", serif;
    --font-body: "IBM Plex Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    --font-mono: "IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

/* Hide Streamlit chrome */
header {visibility: hidden !important;}
footer {visibility: hidden !important;}
button[title="View fullscreen"] {display: none !important;}

/* Cohesive Sponsorship Scout British Gazette Surface (explicit contrast even in OS Dark Mode) */
[data-testid="stAppViewContainer"],
[data-testid="stMain"],
.stApp {
    background-color: var(--bg) !important;
    color: var(--text) !important;
    font-family: var(--font-body) !important;
}
.block-container {
    padding-top: 1.1rem !important;
    padding-bottom: 2rem !important;
    max-width: 1120px !important;
}

:focus-visible {
    outline: 2px solid var(--accent) !important;
    outline-offset: 2px !important;
}

/* White Card Container Polish */
[data-testid="stVerticalBlockBorderWrapper"] {
    background-color: var(--surface) !important;
    border: 1px solid var(--line) !important;
    border-radius: 12px !important;
    color: var(--text) !important;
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
    color: var(--text) !important;
    font-family: var(--font-body) !important;
}
[data-testid="stExpander"] {
    background-color: var(--bg) !important;
    border: 1px solid var(--line) !important;
    border-radius: 8px !important;
}
[data-testid="stTextInput"] input,
[data-testid="stTextArea"] textarea {
    background-color: var(--surface) !important;
    color: var(--text) !important;
    border-color: var(--line-strong) !important;
    font-family: var(--font-body) !important;
}
[data-testid="stSelectbox"] div[data-baseweb="select"] > div {
    background-color: var(--surface) !important;
    color: var(--text) !important;
    border-color: var(--line-strong) !important;
}

/* Editorial Hero Panel */
.scout-hero {
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: 12px;
    padding: 18px 22px;
    margin-bottom: 16px;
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
    align-items: baseline;
    gap: 10px;
    flex-wrap: wrap;
}
.scout-hero-title {
    margin: 0;
    font-family: var(--font-display) !important;
    font-size: 1.75rem;
    font-weight: 700;
    color: var(--text);
    letter-spacing: -0.02em;
    line-height: 1.12;
}
.scout-reg-mark {
    font-family: var(--font-mono);
    background: var(--accent-soft);
    color: var(--accent);
    font-size: 0.78rem;
    font-weight: 500;
    padding: 2px 8px;
    border-radius: 4px;
    white-space: nowrap;
}
.scout-hero-sub {
    margin: 6px 0 0 0;
    font-size: 0.92rem;
    color: var(--text-muted);
    line-height: 1.5;
    max-width: 65ch;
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
    justify-content: center;
    min-height: 40px;
    padding: 0 13px;
    border-radius: 8px;
    font-size: 0.84rem;
    font-weight: 600;
    text-decoration: none !important;
    white-space: nowrap;
    cursor: pointer;
    transition: background-color 180ms ease, border-color 180ms ease, color 180ms ease;
}
.scout-nav-ghost {
    background: var(--surface);
    color: var(--text) !important;
    border: 1px solid var(--line-strong);
}
.scout-nav-ghost:hover { background: var(--surface-alt); border-color: var(--text); color: var(--text) !important; }
.scout-nav-primary {
    background: var(--accent);
    color: #ffffff !important;
    border: 1px solid var(--accent);
}
.scout-nav-primary:hover { background: var(--accent-hover); border-color: var(--accent-hover); color: #ffffff !important; }
.scout-nav-statement {
    background: var(--caution-bg);
    color: var(--caution-text) !important;
    border: 1px solid var(--line-strong);
}
.scout-nav-statement:hover { background: var(--surface-alt); color: var(--text) !important; }
.scout-legend-row {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
    margin-top: 12px;
    padding-top: 10px;
    border-top: 1px solid var(--line);
    font-size: 0.8rem;
    color: var(--text-muted);
}
.scout-legend-pill {
    display: inline-flex;
    align-items: center;
    padding: 2px 8px;
    border-radius: 4px;
    font-family: var(--font-mono);
    font-size: 0.76rem;
    font-weight: 500;
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
}
.slp-green { background: var(--verified-bg); color: var(--verified-text); }
.slp-red { background: var(--danger-bg); color: var(--danger-text); }
.slp-caution { background: var(--caution-bg); color: var(--caution-text); }
.scout-card-heading {
    font-family: var(--font-display);
    font-size: 1.2rem;
    font-weight: 700;
    color: var(--text);
    margin: 0 0 8px 0;
}

/* Buttons & Explicit Disabled Loading State (Mobile + Desktop) */
.stButton>button {
    border-radius: 8px;
    min-height: 44px;
    font-family: var(--font-body);
    font-weight: 600;
    cursor: pointer;
    transition: background-color 180ms ease, border-color 180ms ease, transform 150ms ease;
}
.stButton>button:hover:not(:disabled) {
    transform: translateY(-1px);
}
.stButton button[kind="primary"]:not(:disabled),
.stButton button[data-testid="baseButton-primary"]:not(:disabled),
.stButton button[data-testid="stBaseButton-primary"]:not(:disabled) {
    background-color: var(--accent) !important;
    color: #ffffff !important;
    border: 1px solid var(--accent) !important;
}
.stButton button[kind="primary"]:hover:not(:disabled),
.stButton button[data-testid="baseButton-primary"]:hover:not(:disabled),
.stButton button[data-testid="stBaseButton-primary"]:hover:not(:disabled) {
    background-color: var(--accent-hover) !important;
    border-color: var(--accent-hover) !important;
}
.stButton button:disabled,
.stButton button[disabled] {
    background-color: var(--surface-alt) !important;
    color: var(--text-muted) !important;
    border: 1px solid var(--line) !important;
    cursor: not-allowed !important;
    opacity: 0.85 !important;
    transform: none !important;
}

/* Loading Indicator directly beneath button on Mobile & Desktop */
.scout-loading-bar {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 10px;
    background: var(--accent-soft);
    border: 1px solid var(--line);
    color: var(--accent);
    border-radius: 8px;
    padding: 10px 14px;
    margin: 10px auto 4px auto;
    max-width: 520px;
    font-size: 0.88rem;
    font-weight: 600;
}
.scout-spinner {
    width: 16px;
    height: 16px;
    border: 2px solid var(--line);
    border-top-color: var(--accent);
    border-radius: 50%;
    display: inline-block;
    flex-shrink: 0;
    animation: scout-spin 0.75s linear infinite;
}
@keyframes scout-spin {
    to { transform: rotate(360deg); }
}

h1, h2, h3 {
    font-family: var(--font-display) !important;
    color: var(--text);
}
div[data-testid="stMetricValue"] {
    font-family: var(--font-display) !important;
    color: var(--text);
    font-variant-numeric: tabular-nums;
}
.scout-banner {
    background-color: var(--surface);
    border: 1px solid var(--line);
    border-radius: 12px;
    padding: 14px 18px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
}
.scout-banner-text {
    flex: 1;
    min-width: 0;
    text-align: left;
    font-size: 0.88rem;
    color: var(--text-muted);
    line-height: 1.5;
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
        padding: 14px;
    }
    .scout-hero-title {
        font-size: 1.45rem;
    }
    .scout-hero-sub {
        font-size: 0.86rem;
    }
    .scout-hero-nav {
        width: 100%;
    }
    .scout-nav-btn {
        flex: 1 1 auto;
        justify-content: center;
        text-align: center;
        white-space: normal;
        padding: 6px 10px;
        font-size: 0.82rem;
        line-height: 1.25;
    }
    .scout-banner {
        flex-direction: column;
        align-items: stretch;
        gap: 10px;
        padding: 14px;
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
    margin: 12px 0 16px 0;
    width: 100%;
    max-width: 100%;
    box-sizing: border-box;
}
.job-card {
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: 12px;
    padding: 15px 16px;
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
    font-size: 0.8rem;
    font-weight: 600;
    color: var(--text);
    background: var(--surface-alt);
    padding: 3px 9px;
    border-radius: 4px;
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
    font-family: var(--font-mono);
    font-size: 0.74rem;
    font-weight: 500;
    padding: 3px 8px;
    border-radius: 4px;
    white-space: nowrap;
    max-width: 100%;
    box-sizing: border-box;
    overflow: hidden;
    text-overflow: ellipsis;
    font-variant-numeric: tabular-nums;
}
.jc-pill-green { background: var(--verified-bg); color: var(--verified-text); }
.jc-pill-caution { background: var(--caution-bg); color: var(--caution-text); }
.jc-pill-red { background: var(--danger-bg); color: var(--danger-text); }
.jc-pill-ats { background: var(--accent-soft); color: var(--accent); }
.job-card-title {
    font-family: var(--font-display);
    font-size: 1.12rem;
    font-weight: 700;
    color: var(--text);
    line-height: 1.25;
    overflow-wrap: anywhere;
    word-break: break-word;
}
.jc-title-link {
    color: var(--text) !important;
    text-decoration: none !important;
}
.jc-title-link:hover {
    color: var(--accent) !important;
    text-decoration: underline !important;
}
.job-card-meta {
    font-size: 0.84rem;
    color: var(--text-muted);
    line-height: 1.48;
    overflow-wrap: anywhere;
}
.jc-meta-label {
    font-weight: 600;
    color: var(--text);
}
.jc-nudge {
    font-size: 0.78rem;
    color: var(--caution-text);
    background: var(--caution-bg);
    padding: 6px 10px;
    border-radius: 6px;
    line-height: 1.42;
}
.jc-skills {
    font-size: 0.78rem;
    color: var(--verified-text);
    background: var(--verified-bg);
    padding: 6px 10px;
    border-radius: 6px;
    line-height: 1.42;
    overflow-wrap: anywhere;
}
.jc-skills-label {
    font-family: var(--font-mono);
    font-weight: 600;
    margin-right: 4px;
    font-variant-numeric: tabular-nums;
}
.jc-missing {
    font-size: 0.79rem;
    color: var(--text-muted);
    line-height: 1.42;
    overflow-wrap: anywhere;
}
.jc-missing-label {
    font-weight: 600;
    color: var(--danger-text);
    margin-right: 4px;
}
.jc-missing-more {
    color: var(--accent) !important;
    font-weight: 600;
    text-decoration: underline;
    text-underline-offset: 2px;
    margin-left: 4px;
    white-space: nowrap;
}
.jc-missing-more:hover {
    color: var(--accent-hover) !important;
}
.job-card-actions {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
    margin-top: auto;
    padding-top: 8px;
    border-top: 1px solid var(--line);
    min-width: 0;
    max-width: 100%;
}
.jc-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 5px;
    padding: 0 11px;
    border-radius: 8px;
    font-size: 0.82rem;
    font-weight: 600;
    text-decoration: none !important;
    flex: 1 1 auto;
    min-width: 0;
    max-width: 100%;
    min-height: 40px;
    box-sizing: border-box;
    white-space: nowrap;
    text-align: center;
    cursor: pointer;
    transition: background-color 180ms ease, border-color 180ms ease, color 180ms ease;
}
.jc-btn-primary { background: var(--accent); color: #ffffff !important; border: 1px solid var(--accent); }
.jc-btn-primary:hover { background: var(--accent-hover); border-color: var(--accent-hover); color: #ffffff !important; }
.jc-btn-save { background: var(--surface); color: var(--text) !important; border: 1px solid var(--line-strong); }
.jc-btn-save:hover { background: var(--surface-alt); border-color: var(--text); color: var(--text) !important; }
.jc-btn-ats { background: var(--accent-soft); color: var(--accent) !important; border: 1px solid var(--line); }
.jc-btn-ats:hover { background: var(--line); color: var(--text) !important; }
.jc-btn-warn { background: var(--danger-bg); color: var(--danger-text) !important; border: 1px solid var(--line-strong); }
.jc-btn-warn:hover { background: var(--danger); color: #ffffff !important; border-color: var(--danger); }

@media (max-width: 640px) {
    .job-cards-grid { grid-template-columns: minmax(0, 1fr); }
    .job-card { padding: 13px 14px; }
    .jc-btn { font-size: 0.82rem; padding: 6px 10px; white-space: normal; line-height: 1.25; min-height: 44px; }
    .jc-btn-primary { flex: 2 1 130px; }
    .jc-btn-save { flex: 1 1 85px; }
    .jc-btn-ats, .jc-btn-warn { flex: 1 1 100%; }
}

@media (prefers-reduced-motion: reduce) {
    *, *::before, *::after {
        animation-duration: 0.01ms !important;
        animation-iteration-count: 1 !important;
        transition-duration: 0.01ms !important;
    }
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
        return 'Unlisted'
    nums = re.findall(r'\d+(?:,\d{3})*(?:\.\d+)?', salary_str)
    if not nums:
        return 'Unlisted'
    clean_nums = [float(n.replace(',', '')) for n in nums]
    max_sal = max(clean_nums)
    return 'Meets £41.7k' if max_sal >= 41700 else 'Below £41.7k'

# Detect whether we are inside one of the /jobs/ or /sponsors/ SEO hubs (which already render a top nav bar)
is_hub_embed = st.query_params.get("auto_search") == "true"

hero_nav_html = (
    ""
    if is_hub_embed
    else (
        "<div class='scout-hero-nav'>"
        "<a href='https://sponsorshipscout.co.uk/salary-calculator/' target='_blank' class='scout-nav-btn scout-nav-ghost'>Salary Calculator</a>"
        "<a href='https://sponsorshipscout.co.uk/tracker/' target='_blank' class='scout-nav-btn scout-nav-ghost'>Job Tracker</a>"
        "<a href='https://sponsorshipscout.co.uk/ats-optimizer/' target='_blank' class='scout-nav-btn scout-nav-primary'>Career Studio (30 Free Tokens)</a>"
        "<a href='https://sponsorshipscout.co.uk/ats-optimizer/?tool=supporting-statement' target='_blank' class='scout-nav-btn scout-nav-statement'>Supporting Statement</a>"
        "</div>"
    )
)

st.markdown(
    "<div style='display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;"
    "padding:14px 18px;margin-bottom:14px;background:#fff8eb;border:1px solid #f0c36d;border-left:4px solid #b45309;"
    "border-radius:10px;color:#1f2937;font-family:var(--font-body);'>"
    "<div style='flex:1;min-width:240px;'>"
    "<div style='font-weight:700;font-size:0.96rem;color:#78350f;margin-bottom:2px;'>"
    "We&rsquo;ve moved to SponsorshipScout.co.uk"
    "</div>"
    "<div style='font-size:0.88rem;line-height:1.45;color:#3b4d63;'>"
    "This legacy Streamlit app is no longer actively maintained. Visit "
    "<a href='https://sponsorshipscout.co.uk/' target='_blank' rel='noopener noreferrer' "
    "style='color:#0b4f6c;font-weight:600;text-decoration:underline;'>sponsorshipscout.co.uk</a> "
    "for our fastest live UK visa sponsorship search, Sponsorship Confirmed filters, Career Studio, and Job Tracker."
    "</div>"
    "</div>"
    "<a href='https://sponsorshipscout.co.uk/' target='_blank' rel='noopener noreferrer' "
    "style='display:inline-flex;align-items:center;gap:6px;padding:9px 16px;background:#0b4f6c;color:#ffffff;"
    "font-weight:600;font-size:0.88rem;border-radius:8px;text-decoration:none;white-space:nowrap;'>"
    "Open sponsorshipscout.co.uk &rarr;"
    "</a>"
    "</div>",
    unsafe_allow_html=True,
)

st.markdown(
    "<div class='scout-hero'>"
    "<div class='scout-hero-top'>"
    "<div>"
    "<div class='scout-hero-brand'>"
    "<h1 class='scout-hero-title'>Sponsorship Scout</h1>"
    "<span class='scout-reg-mark'>Home Office Register Verified</span>"
    "</div>"
    "<p class='scout-hero-sub'>Search live UK Skilled Worker visa-sponsored vacancies pulled directly from employer ATS boards, NHS Trusts, and UK universities.</p>"
    "</div>"
    f"{hero_nav_html}"
    "</div>"
    "<div class='scout-legend-row'>"
    "<strong>Salary check:</strong>"
    "<span class='scout-legend-pill slp-green'>&ge; &pound;41,700</span>"
    "<span class='scout-legend-pill slp-red'>&lt; &pound;41,700</span>"
    "<span class='scout-legend-pill slp-caution'>Unlisted</span>"
    "<span>Standard Skilled Worker rate. Lower thresholds apply for Health &amp; Care and New Entrants.</span>"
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
if 'scroll_seq' not in st.session_state:
    st.session_state.scroll_seq = 0
if 'should_scroll_results' not in st.session_state:
    st.session_state.should_scroll_results = False
if '_pending_scroll' not in st.session_state:
    st.session_state._pending_scroll = False


def trigger_search():
    st.session_state.is_searching = True
    st.session_state.search_done = False
    st.session_state.search_messages = []
    st.session_state._pending_scroll = True


with st.container(border=True):
    st.markdown("<div class='scout-card-heading'>Filter UK sponsored jobs</div>", unsafe_allow_html=True)

    with st.expander("Search tips & UK salary threshold guide", expanded=False):
        st.markdown("""
        * **Job Title Keywords:** Comma-separated roles (e.g., `Data Engineer, Software Developer, Python, Nurse, Doctor, Lecturer`). Leave blank when filtering by **Company**, **Skills**, or **Role Level** to unlock all matching roles.
        * **Company (Optional):** Filter by one or more licensed UK sponsors (e.g., `Monzo`, `Wise`, `NHS`, `Palantir`, `University of Oxford`).
        * **Skills (Optional):** Comma-separated skills searched across full job descriptions (e.g., `Python, SQL, FastAPI, NMC, Clinical Audit, Kubernetes`). Great for discovering roles whose title differs from your skills.
        * **Location:** Comma-separated UK cities (e.g., `London, Manchester, Bristol`) or `UK` for nationwide.
        * **Salary Check:** Based on the standard **£41,700** UK Skilled Worker threshold. Health & Care Worker visas, PhD STEM roles, and New Entrant graduates often qualify at lower thresholds.
        """)

    role_level_options = ["Any", "Junior / Entry", "Mid Level", "Senior / Lead", "Director / Exec"]
    raw_level = (st.query_params.get("level") or st.query_params.get("role_level") or "").strip().lower()
    level_alias_map = {
        "junior": "Junior / Entry",
        "entry": "Junior / Entry",
        "graduate": "Junior / Entry",
        "junior / entry": "Junior / Entry",
        "junior-entry": "Junior / Entry",
        "entry-level": "Junior / Entry",
        "mid": "Mid Level",
        "mid level": "Mid Level",
        "senior": "Senior / Lead",
        "senior / lead": "Senior / Lead",
        "lead": "Senior / Lead",
        "director": "Director / Exec",
        "director / exec": "Director / Exec",
        "exec": "Director / Exec",
    }
    default_level = level_alias_map.get(raw_level, "Any")

    default_company = st.query_params.get("company", "")
    default_skills = st.query_params.get("skills", "")

    has_explicit_search = "search" in st.query_params
    has_other_filter = bool(default_company or default_skills or default_level != "Any")
    if has_explicit_search:
        default_title = st.query_params.get("search", "")
    else:
        default_title = "" if has_other_filter else "Data Engineer"
    default_loc = st.query_params.get("location", "UK" if has_other_filter else "London")

    row1_col1, row1_col2, row1_col3 = st.columns([2, 1.5, 1.5])
    with row1_col1:
        job_title = st.text_input("Job Title Keywords", default_title, help="Comma-separated keywords for job titles. Leave blank to show all roles matching a specific company, skills, or role level.")
    with row1_col2:
        company_filter = st.text_input("Company (Optional)", default_company, help="Comma-separated sponsor names (e.g. Monzo, Wise, NHS, Palantir).")
    with row1_col3:
        location = st.text_input("Location", default_loc, help="Comma-separated locations (or UK for nationwide).")

    row2_col1, row2_col2, row2_col3 = st.columns([2, 1.5, 1.5])
    with row2_col1:
        skills_filter = st.text_input(
            "Skills (Optional)",
            default_skills,
            placeholder="e.g. Python, SQL, FastAPI, NMC, Clinical Audit",
            help="Comma-separated skills searched across full job descriptions, automatically ranked by highest skill overlap. Leave Job Title blank to find all sponsored roles asking for your skills.",
        )
    with row2_col2:
        role_level = st.selectbox("Role Level", role_level_options, index=role_level_options.index(default_level))
    with row2_col3:
        salary_threshold = st.selectbox("Salary Threshold", ["Any", "Meets Threshold or Unknown", "Strictly Meets Threshold"])

    cv_text = st.text_area("Paste your CV (Optional for keyword match)", help="Paste your CV text to check top-keyword match against full job descriptions.", max_chars=50000, height=110)
    st.markdown(
        "<p style='font-size: 11.5px; color: #3b4d63; margin-top: -6px; margin-bottom: 4px; line-height: 1.45;'>"
        "Runs an instant top-keyword scan against full job descriptions. Use "
        "<a href='https://sponsorshipscout.co.uk/ats-optimizer/' target='_blank' rel='noopener noreferrer' style='color: #0b4f6c; font-weight: 600; text-decoration: underline;'>Career Studio</a> "
        "for a Full CV Audit, impact bullets, UK Cover Letter, and NHS/University Supporting Statement."
        "</p>"
        "<p style='font-size: 11.5px; color: #3b4d63; margin-top: 0; margin-bottom: 10px; line-height: 1.45;'>"
        "Your CV is temporarily securely stored for 24 hours to enable Career Studio handoff, then permanently deleted. Applicant data is never sold. Feel free to omit your name and contact details before pasting."
        "</p>",
        unsafe_allow_html=True,
    )

    btn_label = "Searching UK sponsors..." if st.session_state.is_searching else "Find sponsored jobs"
    btn_col1, btn_col2, btn_col3 = st.columns([1, 2, 1])
    with btn_col2:
        st.button(btn_label, type="primary", use_container_width=True, disabled=st.session_state.is_searching, on_click=trigger_search)

    if st.session_state.is_searching:
        loading_msg = "Scanning live UK sponsored jobs and scoring your CV..." if cv_text.strip() else "Scanning live UK sponsored jobs..."
        st.markdown(
            f"<div class='scout-loading-bar' role='status' aria-live='polite'>"
            f"<span class='scout-spinner'></span>"
            f"<span>{loading_msg}</span>"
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

_GENERIC_TITLE_WORDS = {
    "engineer", "engineering", "manager", "management", "analyst", "analytics",
    "developer", "consultant", "consulting", "specialist", "assistant", "officer",
    "coordinator", "director", "lead", "senior", "junior", "associate", "principal",
    "staff", "head", "architect", "technician", "worker", "advisor", "executive",
    "scientist", "researcher", "administrator", "support", "operations", "services",
}

# Synced 1:1 with sponsorshipscout-web/functions/seo/job-detail-page.js UK_SKILLS_CATALOG
# so Missing from CV on search cards aligns directly with Key skills & requirements on /job/<id>
_UK_SKILLS_CATALOG = [
    ("Python", re.compile(r"\bpython\b", re.I)),
    ("TypeScript", re.compile(r"\btypescript\b", re.I)),
    ("JavaScript", re.compile(r"\bjavascript\b", re.I)),
    ("Java", re.compile(r"\bjava\b", re.I)),
    ("C#", re.compile(r"(?<![a-z0-9])c#(?![a-z0-9])", re.I)),
    ("C++", re.compile(r"(?<![a-z0-9])c\+\+(?![a-z0-9])", re.I)),
    ("Go", re.compile(r"\b(?:golang|go\s+(?:developer|engineer|programming|services|microservices|backend))\b|\bgo\b(?=\s*[,/&|]|\s+and\s+(?:python|rust|java|typescript|kubernetes))", re.I)),
    ("Rust", re.compile(r"\brust\b", re.I)),
    ("Ruby", re.compile(r"\b(?:ruby|ruby on rails)\b", re.I)),
    ("PHP", re.compile(r"\bphp\b", re.I)),
    ("Swift", re.compile(r"\bswift\b", re.I)),
    ("Kotlin", re.compile(r"\bkotlin\b", re.I)),
    ("Scala", re.compile(r"\bscala\b", re.I)),
    ("SQL", re.compile(r"\bsql\b", re.I)),
    ("NoSQL", re.compile(r"\bnosql\b", re.I)),
    ("React", re.compile(r"\breact(?:\.js|js)?\b", re.I)),
    ("Next.js", re.compile(r"\bnext\.?js\b", re.I)),
    ("Angular", re.compile(r"\bangular\b", re.I)),
    ("Vue.js", re.compile(r"\bvue(?:\.js|js)?\b", re.I)),
    ("Node.js", re.compile(r"\bnode\.?js\b", re.I)),
    ("Django", re.compile(r"\bdjango\b", re.I)),
    ("FastAPI", re.compile(r"\bfastapi\b", re.I)),
    ("Flask", re.compile(r"\bflask\b", re.I)),
    ("Spring Boot", re.compile(r"\bspring\s*boot\b", re.I)),
    (".NET", re.compile(r"(?<![a-z0-9])\.net(?:\s*core)?\b", re.I)),
    ("GraphQL", re.compile(r"\bgraphql\b", re.I)),
    ("REST APIs", re.compile(r"\brest(?:ful)?\s*apis?\b", re.I)),
    ("Microservices", re.compile(r"\bmicroservices?\b", re.I)),
    ("Git", re.compile(r"\bgit\b", re.I)),
    ("Linux", re.compile(r"\blinux\b", re.I)),
    ("PostgreSQL", re.compile(r"\bpostgres(?:ql)?\b", re.I)),
    ("MySQL", re.compile(r"\bmysql\b", re.I)),
    ("MongoDB", re.compile(r"\bmongodb\b", re.I)),
    ("Redis", re.compile(r"\bredis\b", re.I)),
    ("Elasticsearch", re.compile(r"\belasticsearch\b", re.I)),
    ("Snowflake", re.compile(r"\bsnowflake\b", re.I)),
    ("Databricks", re.compile(r"\bdatabricks\b", re.I)),
    ("BigQuery", re.compile(r"\bbigquery\b", re.I)),
    ("Redshift", re.compile(r"\bredshift\b", re.I)),
    ("dbt", re.compile(r"\bdbt\b", re.I)),
    ("Apache Spark", re.compile(r"\b(?:apache\s+)?(?:py)?spark\b", re.I)),
    ("Kafka", re.compile(r"\bkafka\b", re.I)),
    ("Airflow", re.compile(r"\bairflow\b", re.I)),
    ("ETL / ELT", re.compile(r"\b(?:etl|elt)\b", re.I)),
    ("Data Warehousing", re.compile(r"\bdata\s+warehous(?:e|ing)\b", re.I)),
    ("Power BI", re.compile(r"\bpower\s*bi\b", re.I)),
    ("Tableau", re.compile(r"\btableau\b", re.I)),
    ("Looker", re.compile(r"\blooker\b", re.I)),
    ("Excel", re.compile(r"\b(?:microsoft\s+)?excel\b", re.I)),
    ("PyTorch", re.compile(r"\bpytorch\b", re.I)),
    ("TensorFlow", re.compile(r"\btensorflow\b", re.I)),
    ("Scikit-learn", re.compile(r"\bscikit-?learn\b", re.I)),
    ("Machine Learning", re.compile(r"\bmachine\s+learning\b", re.I)),
    ("LLMs / GenAI", re.compile(r"\b(?:llms?|large\s+language\s+models?|generative\s+ai|genai)\b", re.I)),
    ("NLP", re.compile(r"\b(?:nlp|natural\s+language\s+processing)\b", re.I)),
    ("Computer Vision", re.compile(r"\bcomputer\s+vision\b", re.I)),
    ("MLOps", re.compile(r"\bmlops\b", re.I)),
    ("Pandas", re.compile(r"\bpandas\b", re.I)),
    ("AWS", re.compile(r"\b(?:aws|amazon\s+web\s+services)\b", re.I)),
    ("Azure", re.compile(r"\b(?:microsoft\s+)?azure\b", re.I)),
    ("Google Cloud (GCP)", re.compile(r"\b(?:gcp|google\s+cloud(?:\s+platform)?)\b", re.I)),
    ("Docker", re.compile(r"\bdocker\b", re.I)),
    ("Kubernetes", re.compile(r"\b(?:kubernetes|k8s)\b", re.I)),
    ("Terraform", re.compile(r"\bterraform\b", re.I)),
    ("Ansible", re.compile(r"\bansible\b", re.I)),
    ("CI/CD", re.compile(r"\bci\s*\/\s*cd\b", re.I)),
    ("GitHub Actions", re.compile(r"\bgithub\s+actions\b", re.I)),
    ("Jenkins", re.compile(r"\bjenkins\b", re.I)),
    ("Prometheus", re.compile(r"\bprometheus\b", re.I)),
    ("Grafana", re.compile(r"\bgrafana\b", re.I)),
    ("Cybersecurity", re.compile(r"\bcyber\s*security\b", re.I)),
    ("ISO 27001", re.compile(r"\biso\s*27001\b", re.I)),
    ("SIEM", re.compile(r"\bsiem\b", re.I)),
    ("Penetration Testing", re.compile(r"\bpenetration\s+testing\b", re.I)),
    ("Networking", re.compile(r"\b(?:tcp\/ip|bgp|firewalls?|cisco|network\s+engineering)\b", re.I)),
    ("NMC Registration", re.compile(r"\bnmc\b", re.I)),
    ("GMC Registration", re.compile(r"\bgmc\b", re.I)),
    ("HCPC Registration", re.compile(r"\bhcpc\b", re.I)),
    ("GPhC Registration", re.compile(r"\bgphc\b", re.I)),
    ("GDC Registration", re.compile(r"\bgdc\b", re.I)),
    ("RCVS Registration", re.compile(r"\brcvs\b", re.I)),
    ("Clinical Audit", re.compile(r"\bclinical\s+audit\b", re.I)),
    ("Safeguarding", re.compile(r"\bsafeguarding\b", re.I)),
    ("Clinical Governance", re.compile(r"\bclinical\s+governance\b", re.I)),
    ("Patient Safety", re.compile(r"\bpatient\s+safety\b", re.I)),
    ("Infection Control", re.compile(r"\binfection\s+(?:prevention\s+and\s+)?control\b", re.I)),
    ("MDT Working", re.compile(r"\b(?:mdt|multidisciplinary\s+team)\b", re.I)),
    ("Electronic Patient Records", re.compile(r"\b(?:electronic\s+patient\s+records?|patients?['’]?\s+electronic\s+records?|epr|cerner|epic\s+ehr|systmone|emis)\b", re.I)),
    ("Patient Administration Systems (PAS)", re.compile(r"\b(?:patient\s+administration\s+systems?|patient\s+management\s+systems?|rio\s+system)\b", re.I)),
    ("CQC Compliance", re.compile(r"\bcqc\b", re.I)),
    ("Triage", re.compile(r"\btriage\b", re.I)),
    ("Phlebotomy", re.compile(r"\bphlebotomy\b", re.I)),
    ("Medical Secretariat", re.compile(r"\b(?:medical\s+secretar(?:y|iat|ial)|audio\s+typing|digital\s+dictation)\b", re.I)),
    ("Medical Records & Filing", re.compile(r"\b(?:medical\s+records?|patient\s+case\s+notes|filing\s+systems?|document\s+archiving)\b", re.I)),
    ("Patient Confidentiality", re.compile(r"\b(?:patient\s+confidentiality|caldicott)\b", re.I)),
    ("Information Governance", re.compile(r"\binformation\s+governance\b", re.I)),
    ("Care Certificate / NVQ", re.compile(r"\b(?:care\s+certificate|nvq\s+level\s*[234]|health\s+and\s+social\s+care\s+diploma)\b", re.I)),
    ("Medication Administration", re.compile(r"\b(?:medication\s+administration|administering\s+medication|emar)\b", re.I)),
    ("First Aid / BLS", re.compile(r"\b(?:first\s+aid|basic\s+life\s+support|resuscitation\s+training)\b", re.I)),
    ("Manual Handling", re.compile(r"\b(?:manual\s+handling|moving\s+and\s+handling)\b", re.I)),
    ("Person-Centred Care", re.compile(r"\bperson[- ]centred\s+care\b", re.I)),
    ("Mental Health Support", re.compile(r"\b(?:mental\s+health\s+act|camhs|iapt|talking\s+therapies)\b", re.I)),
    ("GMP", re.compile(r"\b(?:c?gmp|good\s+manufacturing\s+practice)\b", re.I)),
    ("GCP", re.compile(r"\b(?:ich-?)?gcp\b|good\s+clinical\s+practice\b", re.I)),
    ("MHRA", re.compile(r"\bmhra\b", re.I)),
    ("Pharmacovigilance", re.compile(r"\bpharmacovigilance\b", re.I)),
    ("Clinical Trials", re.compile(r"\bclinical\s+trials?\b", re.I)),
    ("Bioinformatics", re.compile(r"\bbioinformatics\b", re.I)),
    ("Molecular Biology", re.compile(r"\bmolecular\s+biology\b", re.I)),
    ("PCR / qPCR", re.compile(r"\bq?pcr\b", re.I)),
    ("HPLC", re.compile(r"\bhplc\b", re.I)),
    ("Cell Culture", re.compile(r"\bcell\s+culture\b", re.I)),
    ("AutoCAD", re.compile(r"\bautocad\b", re.I)),
    ("Revit", re.compile(r"\brevit\b", re.I)),
    ("SolidWorks", re.compile(r"\bsolidworks\b", re.I)),
    ("MATLAB", re.compile(r"\bmatlab\b", re.I)),
    ("BIM", re.compile(r"\bbim\b", re.I)),
    ("FEA", re.compile(r"\b(?:fea|finite\s+element)\b", re.I)),
    ("CFD", re.compile(r"\b(?:cfd|computational\s+fluid)\b", re.I)),
    ("PLC / SCADA", re.compile(r"\b(?:plc|scada)\b", re.I)),
    ("Embedded Systems", re.compile(r"\bembedded\s+(?:systems?|software|c|firmware)\b", re.I)),
    ("FPGA", re.compile(r"\bfpga\b", re.I)),
    ("PCB Design", re.compile(r"\bpcb\b", re.I)),
    ("Power Systems", re.compile(r"\bpower\s+systems?\b", re.I)),
    ("Quantity Surveying", re.compile(r"\bquantity\s+survey(?:or|ing)\b", re.I)),
    ("RIBA", re.compile(r"\briba\b", re.I)),
    ("Chartered (CEng)", re.compile(r"\bceng\b|chartered\s+engineer\b", re.I)),
    ("NEC Contracts", re.compile(r"\bnec[34]?\s+contracts?\b", re.I)),
    ("PRINCE2", re.compile(r"\bprince2\b", re.I)),
    ("Agile / Scrum", re.compile(r"\b(?:agile|scrum)\b", re.I)),
    ("ACCA", re.compile(r"\bacca\b", re.I)),
    ("ACA / ICAEW", re.compile(r"\b(?:aca|icaew)\b", re.I)),
    ("CIMA", re.compile(r"\bcima\b", re.I)),
    ("CFA", re.compile(r"\bcfa\b", re.I)),
    ("IFRS", re.compile(r"\bifrs\b", re.I)),
    ("UK GAAP", re.compile(r"\buk\s+gaap\b", re.I)),
    ("Financial Modelling", re.compile(r"\bfinancial\s+modell?ing\b", re.I)),
    ("Risk Management", re.compile(r"\brisk\s+management\b", re.I)),
    ("AML / KYC", re.compile(r"\b(?:aml|kyc|anti-?money\s+laundering)\b", re.I)),
    ("FCA Regulation", re.compile(r"\bfca\b", re.I)),
    ("Actuarial", re.compile(r"\bactuarial\b", re.I)),
    ("Underwriting", re.compile(r"\bunderwriting\b", re.I)),
    ("SQE / SRA", re.compile(r"\b(?:sqe|sra)\b", re.I)),
    ("Contract Law", re.compile(r"\bcontract\s+law\b", re.I)),
    ("Compliance", re.compile(r"\bregulatory\s+compliance\b", re.I)),
    ("UK GDPR", re.compile(r"\bgdpr\b", re.I)),
    ("Salesforce", re.compile(r"\bsalesforce\b", re.I)),
    ("SAP", re.compile(r"\bsap\b", re.I)),
    ("Oracle", re.compile(r"\boracle\b", re.I)),
    ("Workday", re.compile(r"\bworkday\b", re.I)),
    ("Jira", re.compile(r"\bjira\b", re.I)),
    ("Figma", re.compile(r"\bfigma\b", re.I)),
    ("Product Management", re.compile(r"\bproduct\s+(?:management|roadmap|strategy)\b", re.I)),
    ("Stakeholder Management", re.compile(r"\bstakeholder\s+management\b", re.I)),
    ("Supply Chain", re.compile(r"\bsupply\s+chain\b", re.I)),
    ("Procurement", re.compile(r"\bprocurement\b", re.I)),
    ("PhD / Doctorate", re.compile(r"\b(?:phd|dphil|doctorate)\b", re.I)),
    ("Peer-Reviewed Publications", re.compile(r"\bpeer-?reviewed\b", re.I)),
    ("Grant Writing", re.compile(r"\bgrant\s+(?:writing|applications?|funding)\b", re.I)),
    ("Higher Education Teaching", re.compile(r"\b(?:higher\s+education\s+teaching|hea\s+fellow|fhea|lecturing)\b", re.I)),
    ("Microsoft Office", re.compile(r"\b(?:microsoft\s+office|ms\s+office|microsoft\s+365|office\s+365)\b", re.I)),
    ("Microsoft Word", re.compile(r"\b(?:microsoft\s+word|ms\s+word)\b", re.I)),
    ("PowerPoint", re.compile(r"\b(?:microsoft\s+)?powerpoint\b", re.I)),
    ("Outlook", re.compile(r"\b(?:microsoft\s+outlook|ms\s+outlook|inbox\s+management)\b", re.I)),
    ("SharePoint", re.compile(r"\bsharepoint\b", re.I)),
    ("ECDL / ICDL", re.compile(r"\b(?:ecdl|icdl|european\s+computer\s+driving\s+licen[cs]e)\b", re.I)),
    ("Clerical & Admin Support", re.compile(r"\b(?:clerical\s+(?:and|&)\s+administrative|administrative\s+support|clerical\s+duties|office\s+administration)\b", re.I)),
    ("Diary Management", re.compile(r"\bdiary\s+management\b", re.I)),
    ("Minute Taking", re.compile(r"\b(?:minute\s+taking|taking\s+minutes)\b", re.I)),
    ("Data Entry", re.compile(r"\b(?:data\s+entry|accurate\s+data\s+input)\b", re.I)),
    ("Customer Service", re.compile(r"\bcustomer\s+(?:service|care|support)\b", re.I)),
    ("Reception & Front Desk", re.compile(r"\b(?:reception\s+duties|front\s+desk|switchboard)\b", re.I)),
    ("Payroll / CIPD", re.compile(r"\b(?:payroll|hris|cipd)\b", re.I)),
    ("QTS (Qualified Teacher Status)", re.compile(r"\b(?:qts|qualified\s+teacher\s+status|pgce)\b", re.I)),
    ("SEN / SEND", re.compile(r"\b(?:sendco|senco|special\s+educational\s+needs|\bsend\b\s+(?:support|provision|students|pupils))\b", re.I)),
    ("Food Hygiene / HACCP", re.compile(r"\b(?:food\s+hygiene|haccp|food\s+safety\s+level)\b", re.I)),
    ("Health & Safety (IOSH / NEBOSH)", re.compile(r"\b(?:iosh|nebosh|coshh|risk\s+assessments?)\b", re.I)),
    ("CSCS / SMSTS", re.compile(r"\b(?:cscs|smsts|sssts)\b", re.I)),
    ("DBS Check", re.compile(r"\b(?:dbs\s+check|enhanced\s+dbs|disclosure\s+and\s+barring\s+service)\b", re.I)),
    ("UK Driving Licence", re.compile(r"\b(?:full\s+uk\s+driving\s+licen[cs]e|clean\s+driving\s+licen[cs]e|valid\s+driving\s+licen[cs]e)\b", re.I)),
    ("GCSE English / Maths", re.compile(r"\b(?:english\s+(?:language\s+)?gcse|gcse\s+(?:in\s+)?(?:english|maths|mathematics))\b", re.I)),
    ("Prioritisation & Time Management", re.compile(r"\b(?:prioriti[sz]e\s+tasks?|prioriti[sz]ation|manage\s+your\s+time|time\s+management|meet\s+deadlines)\b", re.I)),
    ("Problem Solving", re.compile(r"\bproblem[- ]solv(?:e|ing)\b", re.I)),
    ("Communication Skills", re.compile(r"\b(?:excellent\s+communications?\s+skills?|strong\s+communications?\s+skills?|written\s+and\s+verbal\s+communication)\b", re.I)),
    ("Organisational Skills", re.compile(r"\borgani[sz]ational\s+skills?\b", re.I)),
    ("Attention to Detail", re.compile(r"\battention\s+to\s+detail\b", re.I)),
    ("Budget Management", re.compile(r"\bbudget\s+management\b", re.I)),
]


def _extract_catalog_skills(title: str, raw_desc: str, limit: int = 16, min_len: int = 80) -> list:
    haystack = f"{title or ''}\n{raw_desc or ''}"
    if len(haystack.strip()) < min_len:
        return []
    found = []
    for label, regex in _UK_SKILLS_CATALOG:
        if regex.search(haystack):
            found.append(label)
            if len(found) >= limit:
                break
    return found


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
                elif term in title_lower:
                    matches_title = True
                    break
                else:
                    term_words = re.findall(r"[a-z0-9+#]+", term)
                    qualifiers = [w for w in term_words if w not in _GENERIC_TITLE_WORDS and len(w) >= 2]
                    if len(term_words) >= 2 and qualifiers:
                        # Prevent "Data Engineer" from matching unrelated "HVDC Cable Design Engineer"
                        # by requiring domain qualifier word(s) to appear in the job title
                        has_qualifier = any(re.search(r'\b' + re.escape(q) + r'\b', title_lower) for q in qualifiers)
                        if has_qualifier and (fuzz.token_set_ratio(term, title_lower) >= 75 or fuzz.partial_ratio(term, title_lower) >= 82):
                            matches_title = True
                            break
                    else:
                        if fuzz.partial_ratio(term, title_lower) > 78 or fuzz.token_set_ratio(term, title_lower) > 78:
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
                has_junior = any(re.search(rf'\b{re.escape(k)}\b', title_lower) for k in level_keywords_junior)
                has_senior_or_exec = any(re.search(rf'\b{re.escape(k)}\b', title_lower) for k in (level_keywords_senior + level_keywords_director))
                matches_level = has_junior and not has_senior_or_exec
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
                matches_salary = job_copy['Salary Check'] == 'Meets £41.7k'
            elif salary_threshold == "Meets Threshold or Unknown":
                matches_salary = job_copy['Salary Check'] in ['Meets £41.7k', 'Unlisted']

            if matches_salary:
                import urllib.parse
                job_copy['routes'] = job_copy.get('visa_routes', 'Unknown')
                encoded_track_id = urllib.parse.quote_plus(str(job_copy.get('id') or ''))
                job_copy['Track Job'] = f"https://sponsorshipscout.co.uk/tracker/?add_job_id={encoded_track_id}" if encoded_track_id else None
                job_copy['Details'] = f"https://sponsorshipscout.co.uk/job/{encoded_track_id}" if encoded_track_id else job_copy.get('url')
                matched.append(job_copy)
    return matched

def _compile_skill_pattern(skill: str) -> re.Pattern:
    s = skill.strip()
    escaped = re.escape(s)
    start_boundary = r"\b" if s and s[0].isalnum() else r"(?<![a-zA-Z0-9])"
    end_boundary = r"\b" if s and s[-1].isalnum() else r"(?![a-zA-Z0-9])"
    return re.compile(f"{start_boundary}{escaped}{end_boundary}", re.IGNORECASE)


def _fetch_descriptions_for_ids(supabase_client, job_ids: list) -> dict:
    import concurrent.futures

    descriptions_map = {}
    if not job_ids:
        return descriptions_map

    def fetch_chunk(chunk):
        results = []
        try:
            # Keep sub-chunks <= 150 UUIDs to stay safely under PostgREST/Kong's 8KB URL limit
            for i in range(0, len(chunk), 150):
                sub_chunk = chunk[i:i + 150]
                resp = supabase_client.table("jobs").select("id, description").in_("id", sub_chunk).execute()
                if resp.data:
                    results.extend(resp.data)
            return results
        except Exception as e:
            print(f"Failed to fetch chunk: {e}")
            return []

    chunks = [job_ids[i:i + 300] for i in range(0, len(job_ids), 300)]
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
        futures = [executor.submit(fetch_chunk, c) for c in chunks]
        for future in concurrent.futures.as_completed(futures):
            for row in future.result():
                descriptions_map[row['id']] = row.get('description', '') or ''
    return descriptions_map


def _fetch_descriptions_by_skills_server_side(supabase_client, skill_terms: list, candidate_id_set: set) -> dict:
    """Server-side ilike pre-filter on Supabase when candidate pool is large (>1200 jobs)."""
    descriptions_map = {}
    clauses = []
    for raw_skill in skill_terms[:12]:
        safe_s = re.sub(r"[,()*\"'\\]", " ", raw_skill).strip()
        if not safe_s:
            continue
        clauses.append(f"description.ilike.*{safe_s}*")
        clauses.append(f"title.ilike.*{safe_s}*")
    if not clauses:
        return descriptions_map

    or_expr = ",".join(clauses)
    page_size = 500
    max_rows = 2500
    offset = 0
    while offset < max_rows:
        try:
            resp = (
                supabase_client.table("jobs")
                .select("id, description")
                .or_(or_expr)
                .range(offset, offset + page_size - 1)
                .execute()
            )
            batch = resp.data or []
            for row in batch:
                jid = row.get("id")
                if jid in candidate_id_set:
                    descriptions_map[jid] = row.get("description", "") or ""
            if len(batch) < page_size:
                break
            offset += page_size
        except Exception as e:
            print(f"Server-side skills pre-filter failed: {e}")
            break
    return descriptions_map


if st.session_state.is_searching:
    with st.spinner("Searching database and analysing job descriptions..."):
        if 0 < len(cv_text.strip()) < 300:
            cv_text = ""
            st.session_state.search_messages.append(("warning", "The text provided is too short to be a valid CV. Proceeding with standard job search without keyword scoring."))
        
        titles = [t.strip().lower() for t in job_title.split(",") if t.strip()]
        locs = [l.strip().lower() for l in location.split(",") if l.strip()]
        company_terms = [c.strip().lower() for c in company_filter.split(",") if c.strip()]
        raw_skills = [s.strip() for s in skills_filter.split(",") if s.strip()]
        skill_terms = []
        seen_skills = set()
        for sk in raw_skills:
            sk_low = sk.lower()
            if sk_low not in seen_skills:
                seen_skills.add(sk_low)
                skill_terms.append(sk)
    
        all_jobs = fetch_all_jobs_from_db()
        if not all_jobs:
            if not os.environ.get("SUPABASE_URL"):
                st.session_state.search_messages.append(("error", "Database connection missing. Please configure SUPABASE_URL and SUPABASE_KEY."))
            else:
                st.session_state.search_messages.append(("error", "Failed to fetch jobs or database is empty."))
        else:
            st.session_state.search_messages.append(("info", f"Loaded **{len(all_jobs)}** sponsored jobs from the database."))

        st.session_state.strict_empty_notice = ""
        st.session_state.broader_heading = ""

        if all_jobs:
            broad_uk_terms = {"uk", "gb", "united kingdom"}
            is_specific_loc = bool(locs) and not any(l in broad_uk_terms for l in locs)
            has_salary_filter = salary_threshold != "All"
            has_level_filter = role_level != "Any"
            fallback_raw = st.query_params.get("fallback_search", "")
            fallback_titles = titles or [t.strip().lower() for t in fallback_raw.split(",") if t.strip()]

            descriptions_map = {}
            supabase_holder = {"client": None}

            def _get_supabase():
                if supabase_holder["client"] is not None:
                    return supabase_holder["client"]
                supabase_url = os.environ.get("SUPABASE_URL")
                supabase_key = os.environ.get("SUPABASE_KEY")
                if supabase_url and supabase_key:
                    from supabase import create_client
                    supabase_holder["client"] = create_client(supabase_url, supabase_key)
                return supabase_holder["client"]

            def _apply_skills_filter(jobs_pool):
                if not jobs_pool or not skill_terms:
                    return jobs_pool
                sb = _get_supabase()
                missing_ids = [j['id'] for j in jobs_pool if 'id' in j and j['id'] not in descriptions_map]
                if sb and missing_ids:
                    if len(missing_ids) > 1200:
                        descriptions_map.update(
                            _fetch_descriptions_by_skills_server_side(sb, skill_terms, set(missing_ids))
                        )
                    else:
                        descriptions_map.update(_fetch_descriptions_for_ids(sb, missing_ids))

                compiled_skills = [(sk, _compile_skill_pattern(sk)) for sk in skill_terms]
                matched_list = []
                for job in jobs_pool:
                    raw_desc = str(descriptions_map.get(job.get('id')) or '')
                    haystack = f"{job.get('title') or ''}\n{raw_desc}"
                    matched_skills = [sk for sk, pat in compiled_skills if pat.search(haystack)]
                    if not matched_skills:
                        continue
                    job['_matched_skills'] = matched_skills
                    job['_skills_total'] = len(skill_terms)
                    job['Skills Match'] = f"{len(matched_skills)}/{len(skill_terms)} ({', '.join(matched_skills)})"
                    matched_list.append(job)

                matched_list.sort(key=lambda x: len(x.get('_matched_skills') or []), reverse=True)
                return matched_list

            def _tag_relaxed(jobs_list, limit=None):
                out = []
                for j in (jobs_list[:limit] if limit else jobs_list):
                    jc = dict(j)
                    jc['_is_relaxed'] = True
                    out.append(jc)
                return out

            pre_skill_strict = _filter_jobs(all_jobs, titles, locs, company_terms, role_level, salary_threshold)
            strict_jobs = _apply_skills_filter(pre_skill_strict) if (pre_skill_strict and skill_terms) else pre_skill_strict

            if strict_jobs and skill_terms:
                st.session_state.search_messages.append((
                    "info",
                    f"Matched **{len(strict_jobs)}** sponsored jobs mentioning your skills (**{', '.join(skill_terms)}**) in the job description, ranked by highest skill overlap."
                ))

            relaxed_jobs = []
            role_label = job_title.strip() or "your search"
            loc_label = location.strip() or "UK"

            # Case 1: Strict search returned 0 results -> Smart Progressive Relaxation (transparent, never a dead end)
            if not strict_jobs:
                # 1a. If skills filtered out all local/strict jobs, try UK-wide with skills first, then relax skills
                if skill_terms and pre_skill_strict:
                    if is_specific_loc:
                        uk_for_skills = _filter_jobs(all_jobs, titles, ["uk"], company_terms, role_level, salary_threshold)
                        uk_skill_hits = _apply_skills_filter(uk_for_skills)
                        if uk_skill_hits:
                            relaxed_jobs = _tag_relaxed(uk_skill_hits, limit=80)
                            st.session_state.strict_empty_notice = (
                                f"No live sponsored roles mentioning **{', '.join(skill_terms)}** were found specifically in **{loc_label}**. "
                                f"Showing **{len(relaxed_jobs)} matching roles across the UK & Remote** below."
                            )
                    if not relaxed_jobs:
                        relaxed_jobs = _tag_relaxed(pre_skill_strict, limit=80)
                        st.session_state.strict_empty_notice = (
                            f"No live roles matched the skills filter (**{', '.join(skill_terms)}**) within your current filters. "
                            f"Showing **{len(relaxed_jobs)} similar sponsored roles** matching your other criteria below."
                        )

                # 1b. Relax Salary Threshold first (many sponsored adverts leave salary unlisted)
                if not relaxed_jobs and has_salary_filter:
                    cand = _apply_skills_filter(_filter_jobs(all_jobs, titles, locs, company_terms, role_level, "All"))
                    if cand:
                        relaxed_jobs = _tag_relaxed(cand, limit=80)
                        st.session_state.strict_empty_notice = (
                            f"No live openings met the **{salary_threshold}** salary filter for your search. "
                            f"Showing **{len(relaxed_jobs)} similar sponsored roles** across all published and unlisted salaries below."
                        )

                # 1c. Expand specific city/region -> UK-wide & Remote FIRST (keeping Job Title + Role Level + Salary)
                if not relaxed_jobs and is_specific_loc:
                    cand = _apply_skills_filter(_filter_jobs(all_jobs, titles, ["uk"], company_terms, role_level, salary_threshold))
                    if cand:
                        relaxed_jobs = _tag_relaxed(cand, limit=80)
                        lvl_note = f"**{role_level}** " if has_level_filter else ""
                        st.session_state.strict_empty_notice = (
                            f"No live sponsored {lvl_note}**{role_label}** roles were found specifically in **{loc_label}** right now. "
                            f"Showing **{len(relaxed_jobs)} matching roles across the UK & Remote** below."
                        )

                # 1d. Relax Role Level inside the requested Location (keeping real Job Title match)
                if not relaxed_jobs and has_level_filter:
                    cand = _apply_skills_filter(_filter_jobs(all_jobs, titles, locs, company_terms, "Any", salary_threshold))
                    if not cand and has_salary_filter:
                        cand = _apply_skills_filter(_filter_jobs(all_jobs, titles, locs, company_terms, "Any", "All"))
                    if cand:
                        relaxed_jobs = _tag_relaxed(cand, limit=80)
                        st.session_state.strict_empty_notice = (
                            f"No **{role_level}** openings matched **{role_label}** in **{loc_label}**. "
                            f"Showing **{len(relaxed_jobs)} matching roles in {loc_label}** across all experience levels below."
                        )

                # 1e. Relax Company filter (preserves sponsor hub fallback behaviour)
                if not relaxed_jobs and company_terms:
                    eff_titles = fallback_titles or titles
                    cand = _apply_skills_filter(_filter_jobs(all_jobs, eff_titles, locs, [], role_level, salary_threshold))
                    if not cand and is_specific_loc:
                        cand = _apply_skills_filter(_filter_jobs(all_jobs, eff_titles, ["uk"], [], role_level, "All"))
                    if cand:
                        titles = eff_titles
                        relaxed_jobs = _tag_relaxed(cand, limit=80)
                        st.session_state.strict_empty_notice = (
                            f"No live openings directly from **{company_filter}** were detected in today's public ATS snapshot. "
                            f"Showing **{len(relaxed_jobs)} similar roles** from other verified UK licensed sponsors below."
                        )

                # 1f. Multi-filter combo (e.g. Data Engineer + York + Junior/Entry) -> keep Job Title across UK & all levels
                if not relaxed_jobs and titles:
                    cand = _filter_jobs(all_jobs, titles, ["uk"], [], "Any", "All")
                    if cand:
                        relaxed_jobs = _tag_relaxed(cand, limit=80)
                        st.session_state.strict_empty_notice = (
                            f"No live openings matched every filter combination in **{loc_label}**. "
                            f"Showing **{len(relaxed_jobs)} UK-wide sponsored roles** matching **{role_label}** across all levels and salaries below."
                        )

                # 1g. Rare/misspelled title + valid UK location -> show other live sponsored jobs in that location
                if not relaxed_jobs and is_specific_loc:
                    cand = _filter_jobs(all_jobs, [], locs, [], "Any", "All")
                    if cand:
                        relaxed_jobs = _tag_relaxed(cand, limit=80)
                        st.session_state.strict_empty_notice = (
                            f"No live roles matching **{role_label}** were found anywhere in the UK right now. "
                            f"Showing **{len(relaxed_jobs)} other verified UK sponsored openings in {loc_label}** below."
                        )

                new_jobs = relaxed_jobs

            # Case 2: Strict search found 1–5 results -> keep exact results pure on top AND populate secondary broader section
            else:
                strict_ids = {j.get('id') for j in strict_jobs if j.get('id')}
                extra_broad = []
                if len(strict_jobs) <= 5:
                    if is_specific_loc:
                        uk_cand = _filter_jobs(all_jobs, titles, ["uk"], company_terms, role_level, salary_threshold)
                        if not uk_cand and (has_level_filter or has_salary_filter):
                            uk_cand = _filter_jobs(all_jobs, titles, ["uk"], company_terms, "Any", "All")
                        extra_broad = [j for j in uk_cand if j.get('id') not in strict_ids]
                        if extra_broad:
                            st.session_state.broader_heading = (
                                f"Need more options outside **{loc_label}**? Found **{len(extra_broad[:60])}** similar sponsored roles across other UK locations & Remote:"
                            )
                    elif has_level_filter:
                        lvl_cand = _filter_jobs(all_jobs, titles, locs, company_terms, "Any", salary_threshold)
                        extra_broad = [j for j in lvl_cand if j.get('id') not in strict_ids]
                        if extra_broad:
                            st.session_state.broader_heading = (
                                f"Need more options? Found **{len(extra_broad[:60])}** similar sponsored roles across other experience levels:"
                            )
                    elif has_salary_filter:
                        sal_cand = _filter_jobs(all_jobs, titles, locs, company_terms, role_level, "All")
                        extra_broad = [j for j in sal_cand if j.get('id') not in strict_ids]
                        if extra_broad:
                            st.session_state.broader_heading = (
                                f"Need more options? Found **{len(extra_broad[:60])}** similar sponsored roles including unlisted or Health & Care / New Entrant salaries:"
                            )
                    elif company_terms and (fallback_titles or titles):
                        co_cand = _filter_jobs(all_jobs, fallback_titles or titles, locs, [], role_level, salary_threshold)
                        extra_broad = [j for j in co_cand if j.get('id') not in strict_ids]
                        if extra_broad:
                            st.session_state.broader_heading = (
                                f"Need more options? Found **{len(extra_broad[:60])}** similar roles at other verified UK licensed sponsors:"
                            )

                new_jobs = strict_jobs + _tag_relaxed(extra_broad, limit=60)
        
            if new_jobs:
                if cv_text.strip():
                    try:
                        import math
                        from collections import Counter

                        # Unified Unigram + Bigram Keyword Match scorer (kept identical to Career Studio)
                        _ATS_STOP_WORDS = {
                            "a","about","above","across","after","again","against","all","along","also","although","am","among","amp","an","and","another","any","apos","appropriate","are","arent","around","as","associated","at","be","because","been","before","behind","being","below","beside","best","between","beyond","both","building","business","but","by","can","candidate","candidates","cannot","cant","career","careers","class","click","closely","closing","collaborate","collaborating","collaboration","company","competitive","confident","contact","contract","could","culture","currently","date","day","deliver","delivering","delivery","demonstrate","demonstrated","desirable","detail","details","development","did","didnt","directly","disability","diversity","do","does","doesnt","doing","done","dont","drive","driven","driving","during","dynamic","each","effectively","efficiently","either","eligible","eligibility","email","employer","end","ensure","environment","equal","equivalent","essential","etc","even","every","excellent","exciting","experience","fast","few","first","fixed","flexible","for","from","full","further","future","get","global","good","great","growing","gt","had","hands","has","have","having","he","help","her","here","hers","herself","high","highly","him","himself","his","holiday","hours","how","however","hybrid","ideal","ideally","if","in","including","inclusion","information","inside","interpersonal","interview","into","is","isnt","it","its","itself","job","jobs","join","just","key","kingdom","know","knowledge","lead","leading","learning","least","leave","less","level","like","location","london","looking","lt","made","make","making","many","may","me","might","more","most","motivated","much","must","my","myself","nbsp","necessary","need","neither","new","next","no","nor","not","note","now","of","off","offer","office","on","once","one","only","onto","opportunity","or","organisational","organizational","oriented","other","others","our","ours","ourselves","out","outside","over","own","paced","package","part","passionate","pension","people","per","permanent","please","plus","position","post","prefer","preferred","previously","proactive","project","projects","proven","provide","quot","range","record","recruiter","recruitment","regularly","related","relevant","remote","required","responsibilities","responsibility","right","role","salary","same","see","self","send","shall","she","should","since","skills","so","solutions","some","sponsorship","starter","step","steps","still","strong","submit","successful","such","support","take","team","term","than","that","the","their","theirs","them","themselves","then","there","therefore","these","they","this","those","though","through","throughout","thus","time","to","today","too","toward","towards","track","two","uk","under","understanding","united","until","up","upon","use","using","vacancies","vacancy","values","various","verbal","very","via","visa","visit","want","was","wasnt","way","we","website","week","well","were","werent","what","when","where","whether","which","while","whilst","who","whom","whose","why","wide","will","with","within","without","wont","work","working","world","would","written","years","you","your","yours","yourself","yourselves"
                        }
                        _SHORT_TECH_TERMS = {"c#", "go", "ai", "ml", "bi", "qa", "ui", "ux", "ci", "cd", "js", "ts"}
                        _CLAUSE_SPLIT_RE = re.compile(r"\.(?=\s|$)|[,;:!?()\[\]{}\n\r\t|•·–—]+")
                        _HTML_TAG_RE = re.compile(r"<[^>]+>")

                        def _clean_jd_plain(jd_str: str) -> str:
                            unesc = _html.unescape(jd_str or "")
                            unesc = unesc.replace("\u00a0", " ")
                            return _HTML_TAG_RE.sub(" ", unesc)

                        def _strip_jd_meta_header(jd_str: str) -> str:
                            lines = _clean_jd_plain(jd_str).splitlines()
                            idx = 0
                            while idx < len(lines) and re.match(r"^(Role|Company|Location|Salary):\s*", lines[idx], re.I):
                                idx += 1
                            if idx > 0:
                                while idx < len(lines) and not lines[idx].strip():
                                    idx += 1
                                return "\n".join(lines[idx:])
                            return "\n".join(lines)

                        def _extract_ats_terms(text: str, extra_stops: set = None):
                            unigrams = []
                            bigrams = []
                            stops = _ATS_STOP_WORDS | extra_stops if extra_stops else _ATS_STOP_WORDS
                            for clause in _CLAUSE_SPLIT_RE.split((text or "").lower()):
                                cleaned = re.sub(r"[^a-z0-9+#.\s-]", " ", clause)
                                prev_valid = None
                                for raw_tok in cleaned.split():
                                    tok = re.sub(r"[.-]+$", "", re.sub(r"^-+", "", raw_tok))
                                    if not tok or tok.isdigit() or tok in stops or (len(tok) <= 2 and tok not in _SHORT_TECH_TERMS):
                                        prev_valid = None
                                        continue
                                    unigrams.append(tok)
                                    if prev_valid is not None and prev_valid != tok:
                                        bigrams.append(f"{prev_valid} {tok}")
                                    prev_valid = tok
                            return unigrams, bigrams

                        cv_plain = _clean_jd_plain(cv_text)
                        cv_unigrams, cv_bigrams = _extract_ats_terms(cv_plain)
                        cv_unigram_set = set(cv_unigrams)
                        cv_bigram_set = set(cv_bigrams)
                        cv_catalog_skills = set(_extract_catalog_skills("", cv_plain, limit=250, min_len=0))

                        # LAZY FETCH DESCRIPTIONS FOR MATCHED JOBS ONLY (reusing any already fetched for Skills search)
                        job_ids = [j['id'] for j in new_jobs if 'id' in j]
                        cv_uuid = ""
                        if job_ids:
                            supabase = _get_supabase()
                            if supabase:
                                try:
                                    cv_insert = supabase.table("temp_cvs").insert({"cv_text": cv_text.strip()}).execute()
                                    if cv_insert.data:
                                        cv_uuid = cv_insert.data[0].get("id", "")
                                except Exception as e:
                                    st.session_state.search_messages.append(("warning", f"Failed to store CV temporarily: {e}"))

                                missing_desc_ids = [jid for jid in job_ids if jid not in descriptions_map]
                                if missing_desc_ids:
                                    descriptions_map.update(_fetch_descriptions_for_ids(supabase, missing_desc_ids))

                        st.session_state.last_cv_uuid = cv_uuid
                        encoded_cv_uuid = urllib.parse.quote_plus(str(cv_uuid)) if cv_uuid else ""
                        for job in new_jobs:
                            raw_desc = str(descriptions_map.get(job.get('id')) or '').strip()
                            encoded_job_id = urllib.parse.quote_plus(str(job.get('id') or ''))
                            if encoded_cv_uuid:
                                opt_qs = f"cv_id={encoded_cv_uuid}&job_id={encoded_job_id}"
                                if encoded_job_id:
                                    job['Details'] = f"https://sponsorshipscout.co.uk/job/{encoded_job_id}?cv_id={encoded_cv_uuid}"
                            else:
                                opt_qs = f"job_id={encoded_job_id}"
                            job['Boost ATS Score'] = f"https://sponsorshipscout.co.uk/ats-optimizer/?{opt_qs}"

                            if len(raw_desc) < 200:
                                job['CV Match Score'] = "-"
                                job['_raw_score'] = None
                                job['_missing_terms'] = []
                                job['ATS Status'] = "JD Preview"
                                continue

                            clean_jd = _strip_jd_meta_header(raw_desc)
                            # Exclude employer name tokens (e.g. "bakerhicks", "monzo", "barclays") from ATS keywords
                            company_tokens = {
                                t for t in re.findall(r"[a-z0-9]+", str(job.get('company') or '').lower())
                                if len(t) >= 3
                            }
                            jd_uni, jd_bi = _extract_ats_terms(clean_jd, extra_stops=company_tokens)
                            missing_clean = []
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

                                # Prefer synced UK_SKILLS_CATALOG (1:1 with /job/<id> Key Skills panel) for Missing from CV
                                jd_catalog_skills = _extract_catalog_skills(job.get('title') or '', clean_jd, limit=16)
                                if len(jd_catalog_skills) >= 3:
                                    missing_clean = [sk for sk in jd_catalog_skills if sk not in cv_catalog_skills]
                                else:
                                    raw_missing = [
                                        term for term, is_bi in top_terms
                                        if not (term in cv_bigram_set if is_bi else term in cv_unigram_set)
                                    ]
                                    covered_words = set()
                                    for term in raw_missing:
                                        parts = term.split()
                                        if len(parts) == 1 and term in covered_words:
                                            continue
                                        if any(p in covered_words for p in parts) and len(parts) > 1 and all(p in covered_words for p in parts):
                                            continue
                                        missing_clean.append(term)
                                        covered_words.update(parts)
                            else:
                                score = 0

                            job['CV Match Score'] = f"{score}%"
                            job['_raw_score'] = float(score)
                            job['_missing_terms'] = missing_clean
                            if score >= 95:
                                job['ATS Status'] = "Strong Match"
                            else:
                                job['ATS Status'] = "Low Score (Fails ATS)"

                        new_jobs.sort(
                            key=lambda x: (
                                x.get('_raw_score') is not None,
                                x.get('_raw_score') if x.get('_raw_score') is not None else -1.0,
                                len(x.get('_matched_skills') or []),
                            ),
                            reverse=True,
                        )
                    except Exception as e:
                        st.session_state.search_messages.append(("warning", f"Could not calculate CV match score: {e}"))
                else:
                    st.session_state.last_cv_uuid = ""

                exact_matches = []
                broader_matches = []
                for job in new_jobs:
                    if job.get('_is_relaxed'):
                        broader_matches.append(job)
                        continue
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
        if st.session_state.pop("_pending_scroll", False):
            st.session_state.should_scroll_results = True
            st.session_state.scroll_seq = st.session_state.get("scroll_seq", 0) + 1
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
    salary_check = str(job.get("Salary Check") or "Unlisted")

    if "Meets" in salary_check or "Green" in salary_check:
        pill_cls = "jc-pill-green"
        pill_txt = _html.escape(salary_raw) if salary_raw else "Meets £41.7k"
    elif "Below" in salary_check or "Red" in salary_check:
        pill_cls = "jc-pill-red"
        pill_txt = _html.escape(salary_raw) if salary_raw else "Below £41.7k"
    else:
        pill_cls = "jc-pill-caution"
        pill_txt = _html.escape(salary_raw) if salary_raw else "Salary unlisted"

    ats_badge = ""
    match_tier = "none"
    score_val_str = str(job.get("CV Match Score") or "").strip()
    if score_val_str and score_val_str not in ("—", "-"):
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
                ats_badge = f"<span class='jc-pill jc-pill-green'>Top Keywords: {score_txt}</span>"
            elif raw_score >= 65:
                match_tier = "medium"
                ats_badge = f"<span class='jc-pill jc-pill-caution'>Caution: Top Keywords {score_txt}</span>"
            else:
                match_tier = "low"
                ats_badge = f"<span class='jc-pill jc-pill-red'>Low Match: {score_txt}</span>"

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
        actions.append(f"<a href='{primary_href}' target='_blank' rel='noopener noreferrer' class='jc-btn jc-btn-primary'>View &amp; Apply &rarr;</a>")
    if track_href:
        actions.append(f"<a href='{track_href}' target='_blank' rel='noopener noreferrer' class='jc-btn jc-btn-save'>Save</a>")
    if ats_href:
        if is_supporting_role:
            sep = "&amp;" if "?" in ats_href else "?"
            stmt_href = f"{ats_href}{sep}tool=supporting-statement"
            if match_tier in ("low", "medium"):
                actions.append(f"<a href='{stmt_href}' target='_blank' rel='noopener noreferrer' class='jc-btn jc-btn-warn'>Supporting Statement</a>")
            elif match_tier == "high":
                actions.append(f"<a href='{stmt_href}' target='_blank' rel='noopener noreferrer' class='jc-btn jc-btn-ats'>Draft Supporting Statement</a>")
            else:
                actions.append(f"<a href='{stmt_href}' target='_blank' rel='noopener noreferrer' class='jc-btn jc-btn-ats'>Supporting Statement</a>")
        elif match_tier == "low":
            actions.append(f"<a href='{ats_href}' target='_blank' rel='noopener noreferrer' class='jc-btn jc-btn-warn'>Fix Missing Keywords</a>")
        elif match_tier == "medium":
            actions.append(f"<a href='{ats_href}' target='_blank' rel='noopener noreferrer' class='jc-btn jc-btn-warn'>Boost CV Match</a>")
        elif match_tier == "high":
            actions.append(f"<a href='{ats_href}' target='_blank' rel='noopener noreferrer' class='jc-btn jc-btn-ats'>Full CV Audit &amp; Cover Letter</a>")
        else:
            actions.append(f"<a href='{ats_href}' target='_blank' rel='noopener noreferrer' class='jc-btn jc-btn-ats'>Tailor CV for Role</a>")

    skills_html = ""
    matched_skills = job.get("_matched_skills") or []
    skills_total = int(job.get("_skills_total") or len(matched_skills) or 0)
    if matched_skills:
        safe_skills = ", ".join(_clean_inline(sk) for sk in matched_skills)
        skills_html = (
            f"<div class='jc-skills'><span class='jc-skills-label'>Skills matched ({len(matched_skills)}/{skills_total}):</span>"
            f"{safe_skills}</div>"
        )

    missing_html = ""
    if match_tier in ("low", "medium"):
        missing_terms = job.get("_missing_terms") or []
        if missing_terms:
            shown = missing_terms[:4]
            extra = len(missing_terms) - len(shown)
            safe_terms = ", ".join(_clean_inline(t) for t in shown)
            if extra > 0 and detail_href:
                skills_anchor = f"{detail_href}#skills-heading"
                more_suffix = f"<a href='{skills_anchor}' target='_blank' rel='noopener noreferrer' class='jc-missing-more'>(+{extra} more)</a>"
            elif extra > 0:
                more_suffix = f" (+{extra} more)"
            else:
                more_suffix = ""
            missing_html = (
                f"<div class='jc-missing'><span class='jc-missing-label'>Missing from CV:</span>"
                f"{safe_terms}{more_suffix}</div>"
            )

    nudge_html = ""
    if match_tier == "high":
        if is_supporting_role:
            nudge_html = "<div class='jc-nudge'>CV keywords match. Shortlisting panels still score your Supporting Statement.</div>"
        else:
            nudge_html = "<div class='jc-nudge'>Top keywords match. Full CV Audit, impact bullets &amp; UK Cover Letter not done yet.</div>"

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
        f"<div class='job-card-meta'><span class='jc-meta-label'>Location:</span> {loc}<br><span class='jc-meta-label'>Visa routes:</span> {routes}</div>"
        f"{skills_html}"
        f"{missing_html}"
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
            if st.button("Previous", key=f"{state_key}_prev", disabled=(page <= 1), use_container_width=True):
                st.session_state[state_key] = page - 1
                st.rerun()
        with p2:
            st.markdown(
                f"<div style='text-align:center; padding-top:10px; font-size:0.86rem; color:#3b4d63; font-weight:600; font-variant-numeric: tabular-nums;'>"
                f"Showing {start + 1} to {end} of {total} (Page {page} of {total_pages})</div>",
                unsafe_allow_html=True,
            )
        with p3:
            if st.button("Next", key=f"{state_key}_next", disabled=(page >= total_pages), use_container_width=True):
                st.session_state[state_key] = page + 1
                st.rerun()


if st.session_state.search_done:
    st.markdown(
        "<div id='results-anchor' style='height: 1px; width: 100%; scroll-margin-top: 12px;'></div>",
        unsafe_allow_html=True,
    )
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
        "<div class='scout-banner' style='margin-bottom: 14px;'>"
        "<div class='scout-banner-text'><strong style='color: #0d1b2a;'>Audit your CV before applying to a UK sponsor</strong><br>Run a <b>Full CV Audit</b>, draft an <b>NHS or University Supporting Statement</b>, or prepare a <b>UK Cover Letter</b> grounded in your real experience. <b>30 free welcome tokens included</b>, no subscription.</div>"
        "<div class='scout-banner-actions'>"
        f"<a href='{studio_banner_href}' target='_blank' class='scout-nav-btn scout-nav-primary'>Open Career Studio</a>"
        "<a href='https://sponsorshipscout.co.uk/tracker/' target='_blank' class='scout-nav-btn scout-nav-ghost'>Job Tracker</a>"
        "</div>"
        "</div>"
    )

    table_col_config = {
        "Track Job": st.column_config.LinkColumn("Track Job", display_text="Save", width="small"),
        "Details": st.column_config.LinkColumn("View & Apply", display_text="View & Apply", width="small"),
        "Salary Check": st.column_config.TextColumn("Salary Check"),
        "Skills Match": st.column_config.TextColumn("Skills Match"),
        "Boost ATS Score": st.column_config.LinkColumn("Career Studio", display_text="Audit CV")
    }
    ordered_cols = ['Track Job', 'company', 'title', 'Details', 'Salary Check', 'salary', 'location', 'Skills Match', 'CV Match Score', 'ATS Status', 'Boost ATS Score', 'routes', 'created_at']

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

    def _collect_card_cta_labels(jobs_list: list) -> list:
        seen = set()
        for j in jobs_list:
            raw_url = str(j.get("url") or "").lower()
            raw_co = str(j.get("company") or "").lower()
            is_supp = (
                "jobs.nhs.uk" in raw_url
                or "jobs.ac.uk" in raw_url
                or any(tok in raw_co for tok in ("nhs", "university", "college", "council", "trust"))
            )
            score_str = str(j.get("CV Match Score") or "").strip()
            raw_score = j.get("_raw_score") if (score_str and score_str not in ("—", "-")) else None
            if raw_score is None and score_str and score_str not in ("—", "-"):
                try:
                    raw_score = float(score_str.replace("%", "").strip())
                except ValueError:
                    raw_score = None
            if raw_score is None:
                tier = "none"
            elif raw_score >= 95:
                tier = "high"
            elif raw_score >= 65:
                tier = "medium"
            else:
                tier = "low"

            if is_supp:
                seen.add("Draft Supporting Statement" if tier == "high" else "Supporting Statement")
            elif tier == "low":
                seen.add("Fix Missing Keywords")
            elif tier == "medium":
                seen.add("Boost CV Match")
            elif tier == "high":
                seen.add("Full CV Audit & Cover Letter")
            else:
                seen.add("Tailor CV for Role")

        preferred_order = [
            "Fix Missing Keywords",
            "Boost CV Match",
            "Tailor CV for Role",
            "Supporting Statement",
            "Draft Supporting Statement",
            "Full CV Audit & Cover Letter",
        ]
        return [lbl for lbl in preferred_order if lbl in seen]

    def _format_cta_choices(labels: list) -> str:
        quoted = [f"'{lbl}'" for lbl in labels]
        if not quoted:
            return "'Audit CV'"
        if len(quoted) == 1:
            return quoted[0]
        if len(quoted) == 2:
            return f"{quoted[0]} or {quoted[1]}"
        return f"{', '.join(quoted[:-1])}, or {quoted[-1]}"

    def _build_low_match_alert(jobs_list: list) -> str:
        if not jobs_list:
            return ""
        cta_text = _format_cta_choices(_collect_card_cta_labels(jobs_list))
        if _is_supporting_majority(jobs_list):
            return (
                "**Your CV is scoring low against the shortlisting criteria for some of these roles.** "
                "NHS Trusts, UK universities, and public-sector panels score your **Supporting Statement** against every Essential criterion in the specification. "
                f"**Select {cta_text} below to tailor your application for that role.**"
            )
        return (
            "**Your CV is failing the automated ATS screen for some of these jobs.** "
            "Your CV is missing critical keywords from the job description. "
            f"**Select {cta_text} below to audit your application for that role.**"
        )

    def _build_high_match_tip(jobs_list: list) -> str:
        if not jobs_list:
            return ""
        cta_text = _format_cta_choices(_collect_card_cta_labels(jobs_list))
        if _is_supporting_majority(jobs_list):
            return (
                "**Strong CV keyword overlap. Your CV is already pre-loaded.** "
                "NHS Trusts, UK universities, and public-sector panels still shortlist on your **Supporting Statement**. "
                f"**Select {cta_text} on any role below (30 free tokens included).**"
            )
        return (
            "**Top keywords match. Your CV is already pre-loaded.** "
            "Full CV Audit, impact bullets & UK Cover Letter not done yet. "
            f"**Select {cta_text} on any role below (30 free tokens included).**"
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
            st.success(f"Found {len(exact_matches)} exact matches.")
            df_exact = pd.DataFrame(exact_matches)
            df_exact = df_exact[[c for c in ordered_cols if c in df_exact.columns] + [c for c in df_exact.columns if c not in ordered_cols and c not in ('description', 'id', 'visa_routes', 'url') and not str(c).startswith('_')]]
        
            col1, col2 = st.columns(2)
            with col1:
                st.metric("Total Exact Matches", len(df_exact))
            with col2:
                st.metric("Unique Companies", df_exact['company'].nunique())
            
            st.markdown(ats_cta_banner_html, unsafe_allow_html=True)
            
            if 'ATS Status' in df_exact.columns and (df_exact['ATS Status'] == "Low Score (Fails ATS)").any():
                st.error(_build_low_match_alert(exact_matches))
            elif 'ATS Status' in df_exact.columns and (df_exact['ATS Status'] == "Strong Match").any():
                st.info(_build_high_match_tip(exact_matches))
            
            if view_mode == "Table":
                st.dataframe(df_exact, use_container_width=True, column_config=table_col_config, hide_index=True)
            else:
                _render_paginated_cards(exact_matches, "exact_cards_page", page_size=24)
        else:
            empty_notice = st.session_state.get("strict_empty_notice") or "No exact title match was found for your search. Showing similar sponsored roles below."
            st.warning(empty_notice)
        
        if broader_matches:
            if exact_matches:
                custom_broad_heading = st.session_state.get("broader_heading") or f"Found {len(broader_matches)} broader matches similar to your search:"
                st.info(custom_broad_heading)
            df_broad = pd.DataFrame(broader_matches)
            df_broad = df_broad[[c for c in ordered_cols if c in df_broad.columns] + [c for c in df_broad.columns if c not in ordered_cols and c not in ('description', 'id', 'visa_routes', 'url') and not str(c).startswith('_')]]
        
            st.markdown(ats_cta_banner_html, unsafe_allow_html=True)

            if 'ATS Status' in df_broad.columns and (df_broad['ATS Status'] == "Low Score (Fails ATS)").any():
                st.error(_build_low_match_alert(broader_matches))
            elif 'ATS Status' in df_broad.columns and (df_broad['ATS Status'] == "Strong Match").any():
                st.info(_build_high_match_tip(broader_matches))
            
            if view_mode == "Table":
                st.dataframe(df_broad, use_container_width=True, column_config=table_col_config, hide_index=True)
            else:
                _render_paginated_cards(broader_matches, "broad_cards_page", page_size=24)
    else:
        st.warning("No sponsored jobs found matching your criteria. Try broadening your job title, clearing Skills, or setting Location to UK.")

    if st.session_state.pop("should_scroll_results", False):
        scroll_seq = st.session_state.get("scroll_seq", 0)
        scroll_html = (
            f"<!-- scroll-seq:{scroll_seq} -->\n"
            + """<script>
            (function() {
                var win = window.parent;
                var doc = win && win.document;
                if (!doc) return;

                if (typeof win.__scoutScrollCancel === 'function') {
                    try { win.__scoutScrollCancel(); } catch (e) {}
                }

                try {
                    if (doc.activeElement && doc.activeElement !== doc.body && typeof doc.activeElement.blur === 'function') {
                        doc.activeElement.blur();
                    }
                } catch (e) {}

                var reducedMotion = false;
                try {
                    reducedMotion = !!(win.matchMedia && win.matchMedia('(prefers-reduced-motion: reduce)').matches);
                } catch (e) {}

                var cancelled = false;
                var timers = [];
                var boundTargets = [];

                function cancel() {
                    cancelled = true;
                    for (var i = 0; i < timers.length; i++) {
                        win.clearTimeout(timers[i]);
                    }
                    timers = [];
                }
                win.__scoutScrollCancel = cancel;

                function bindCancel(el) {
                    if (!el || boundTargets.indexOf(el) !== -1) return;
                    boundTargets.push(el);
                    try {
                        el.addEventListener('touchstart', cancel, { passive: true, once: true });
                        el.addEventListener('wheel', cancel, { passive: true, once: true });
                    } catch (e) {}
                }
                bindCancel(win);
                bindCancel(doc);

                function findTarget() {
                    return (
                        doc.getElementById('results-anchor') ||
                        doc.querySelector('.job-cards-grid, [data-testid="stDataFrame"], .stDataFrame')
                    );
                }

                function isScrollable(el) {
                    if (!el || el === doc || el === win) return false;
                    var style = win.getComputedStyle ? win.getComputedStyle(el) : null;
                    if (!style) return false;
                    var oy = style.overflowY || style.overflow || '';
                    if (!/(auto|scroll|overlay)/.test(oy)) return false;
                    return (el.scrollHeight - el.clientHeight) > 20;
                }

                function findScrollContainer(target) {
                    var node = target ? target.parentElement : null;
                    while (node && node !== doc.body && node !== doc.documentElement) {
                        if (isScrollable(node)) return node;
                        node = node.parentElement;
                    }
                    var selectors = [
                        'section[data-testid="stMain"]',
                        '[data-testid="stMain"]',
                        '[data-testid="stAppViewContainer"]',
                        'section.main',
                        '.main'
                    ];
                    for (var i = 0; i < selectors.length; i++) {
                        var cand = doc.querySelector(selectors[i]);
                        if (cand && (cand.scrollHeight - cand.clientHeight) > 20) return cand;
                    }
                    var se = doc.scrollingElement || doc.documentElement || doc.body;
                    if (se && (se.scrollHeight - se.clientHeight) > 20) return se;
                    return null;
                }

                function scrollToResults(useSmooth) {
                    if (cancelled) return;
                    var target = findTarget();
                    if (!target) return;

                    var container = findScrollContainer(target);
                    var behavior = (useSmooth && !reducedMotion) ? 'smooth' : 'auto';
                    var padTop = 12;

                    if (container && container !== doc.documentElement && container !== doc.body && container !== doc.scrollingElement) {
                        bindCancel(container);
                        var cRect = container.getBoundingClientRect();
                        var tRect = target.getBoundingClientRect();
                        var delta = tRect.top - cRect.top - padTop;
                        if (Math.abs(delta) < 18) return;
                        var nextTop = Math.max(0, Math.round(container.scrollTop + delta));
                        try {
                            if (typeof container.scrollTo === 'function') {
                                container.scrollTo({ top: nextTop, behavior: behavior });
                            } else {
                                container.scrollTop = nextTop;
                            }
                        } catch (e) {
                            container.scrollTop = nextTop;
                        }
                        if (!useSmooth) {
                            container.scrollTop = nextTop;
                        }
                        return;
                    }

                    var currentY = win.pageYOffset || doc.documentElement.scrollTop || doc.body.scrollTop || 0;
                    var rect = target.getBoundingClientRect();
                    var deltaY = rect.top - padTop;
                    if (Math.abs(deltaY) < 18) return;
                    var targetY = Math.max(0, Math.round(currentY + deltaY));
                    try {
                        win.scrollTo({ top: targetY, behavior: behavior });
                    } catch (e) {
                        win.scrollTo(0, targetY);
                    }
                    if (!useSmooth) {
                        win.scrollTo(0, targetY);
                    }

                    if (!useSmooth && !container && rect.top > (win.innerHeight || 600) * 0.7) {
                        try { target.scrollIntoView({ behavior: 'auto', block: 'start' }); } catch (e) {}
                    }
                }

                timers.push(win.setTimeout(function() { scrollToResults(true); }, 120));
                timers.push(win.setTimeout(function() { scrollToResults(true); }, 380));
                timers.push(win.setTimeout(function() { scrollToResults(false); }, 750));
            })();
            </script>"""
        )
        components.html(scroll_html, height=0)

st.markdown(
    """
    <div class="scout-banner" style="margin-top: 28px;">
        <div class="scout-banner-text">
            <div style="color: #0d1b2a; font-family: var(--font-display); font-size: 1.05rem; font-weight: 700; margin-bottom: 3px;">Built free and open-source by TinyToolzHub</div>
            <div style="color: #3b4d63; font-size: 0.84rem; line-height: 1.5;">
                If Sponsorship Scout helped you find licensed sponsors or prepare applications, support hosting on Ko-fi or explore our other productivity micro-tools on <b>TinyToolz</b>.
            </div>
        </div>
        <div class="scout-banner-actions">
            <a href="https://ko-fi.com/sponsorshipscout" target="_blank" class="scout-nav-btn scout-nav-ghost">Support on Ko-fi</a>
            <a href="https://tinytoolzhub.org/?utm_source=sponsorship_scouter" target="_blank" class="scout-nav-btn scout-nav-statement">Explore TinyToolz</a>
        </div>
    </div>
    <div style="height: 65px;"></div>
    """,
    unsafe_allow_html=True
)
