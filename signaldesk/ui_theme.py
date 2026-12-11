"""Streamlit styling that matches the SignalDesk site (cream, navy, mosaic yellow, hard-edged cards)."""

SITE_URL = "https://promptwaves-eta.vercel.app"
REPO_URL = "https://github.com/AnshulAlgoS/signaldesk-promptwaves"

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Oranienbaum&display=swap');
:root{--navy:#33334A;--cream:#EBE8DC;--paper:#F7F3E6;--yellow:#FFC833;--orange:#F59E42;--burnt:#D46500}
html,body,[class*="css"]{font-family:Inter,system-ui,sans-serif}
.stApp{background:var(--cream)}
header[data-testid="stHeader"]{background:transparent}
h1,h2,h3{font-family:Oranienbaum,Georgia,serif!important;font-weight:400!important;letter-spacing:-.01em;color:var(--navy)}
[data-testid="stSidebar"]{background:var(--paper);border-right:3px solid var(--navy)}
.sd-hero{background:var(--yellow);border:3px solid var(--navy);box-shadow:6px 6px 0 var(--navy);padding:26px 28px;margin:4px 0 22px;
  animation:sd-in .5s ease-out both}
.sd-hero h1{font-size:clamp(30px,4.6vw,54px)!important;line-height:1.05;margin:0 0 8px;padding:0}
.sd-hero p{margin:0;max-width:70ch;font-size:15px;color:var(--navy)}
.sd-tag{display:inline-block;background:var(--orange);color:var(--navy);font:700 11px Inter;letter-spacing:.14em;padding:4px 9px;margin-bottom:12px;border:2px solid var(--navy)}
.sd-links{margin-top:14px;display:flex;gap:10px;flex-wrap:wrap}
.sd-links a{display:inline-block;background:var(--paper);color:var(--navy)!important;border:3px solid var(--navy);box-shadow:4px 4px 0 var(--navy);
  padding:8px 14px;font:700 13px Inter;text-decoration:none;transition:transform .14s,box-shadow .14s}
.sd-links a:hover{transform:translate(2px,2px);box-shadow:2px 2px 0 var(--navy)}
@keyframes sd-in{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
.stButton>button,.stDownloadButton>button{border:3px solid var(--navy);border-radius:0;background:var(--paper);color:var(--navy);font-weight:700;
  box-shadow:4px 4px 0 var(--navy);transition:transform .14s,box-shadow .14s}
.stButton>button:hover{transform:translate(2px,2px);box-shadow:2px 2px 0 var(--navy);border-color:var(--navy);color:var(--navy)}
.stButton>button[kind="primary"]{background:var(--orange);color:var(--navy)}
[data-testid="stMetric"],[data-testid="stExpander"],div[data-testid="stVerticalBlockBorderWrapper"]{border-radius:0}
[data-testid="stMetric"]{background:var(--paper);border:3px solid var(--navy);box-shadow:4px 4px 0 var(--navy);padding:12px 14px}
[data-testid="stExpander"]{border:3px solid var(--navy);background:var(--paper)}
.stTabs [data-baseweb="tab-list"]{gap:6px;border-bottom:3px solid var(--navy)}
.stTabs [data-baseweb="tab"]{background:var(--paper);border:3px solid var(--navy);border-bottom:none;border-radius:0;font-weight:700;padding:8px 14px}
.stTabs [aria-selected="true"]{background:var(--orange)}
.stTabs [data-baseweb="tab-highlight"]{display:none}
[data-testid="stAlert"]{border-radius:0;border:3px solid var(--navy)}
[data-testid="stDataFrame"]{border:3px solid var(--navy)}
:focus-visible{outline:3px solid var(--burnt)!important;outline-offset:2px}
.sd-foot{margin-top:40px;background:var(--navy);color:var(--cream);padding:22px 24px;border:3px solid var(--navy);display:flex;justify-content:space-between;gap:14px;flex-wrap:wrap;
  font-size:13px;position:relative;overflow:hidden}
.sd-foot a{color:var(--yellow)!important;font-weight:600}
.sd-foot .sd-bars{position:absolute;right:16px;bottom:0;display:flex;gap:6px;align-items:flex-end;height:46px;opacity:.9}
.sd-foot .sd-bars i{display:block;width:10px;background:var(--yellow);border:2px solid #0f0f1e;animation:sd-bar 2.2s ease-in-out infinite}
.sd-foot .sd-bars i:nth-child(odd){background:var(--orange)}
.sd-foot .sd-bars i:nth-child(1){animation-delay:0s}.sd-foot .sd-bars i:nth-child(2){animation-delay:.2s}.sd-foot .sd-bars i:nth-child(3){animation-delay:.4s}
.sd-foot .sd-bars i:nth-child(4){animation-delay:.6s}.sd-foot .sd-bars i:nth-child(5){animation-delay:.8s}
@keyframes sd-bar{0%,100%{height:12px}50%{height:42px}}
@media (prefers-reduced-motion:reduce){.sd-hero,.sd-foot .sd-bars i{animation:none}.sd-foot .sd-bars i{height:26px}}
</style>
"""


def hero_html() -> str:
    """Branded header block with links back to the site and the repo."""
    return (
        '<div class="sd-hero"><span class="sd-tag">DESK v1.0 · FULL LIVE ANALYSIS</span>'
        "<h1>Find the signal. Ignore the noise.</h1>"
        "<p>Autonomous AI research desk for Indian retail investors: every claim cited word for word, "
        "honest probabilities, hard to fool.</p>"
        f'<div class="sd-links"><a href="{SITE_URL}" target="_blank" rel="noopener">SignalDesk site</a>'
        f'<a href="{REPO_URL}" target="_blank" rel="noopener">GitHub</a></div></div>'
    )


def footer_html() -> str:
    """Footer strip with animated signal bars."""
    return (
        '<div class="sd-foot"><span>SignalDesk · built for promptwaves × jsmyn.labs by team AtenRise</span>'
        f'<span><a href="{SITE_URL}" target="_blank" rel="noopener">Site</a> · '
        f'<a href="{REPO_URL}" target="_blank" rel="noopener">GitHub</a></span>'
        '<div class="sd-bars" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></div></div>'
    )


def minified_css() -> str:
    """The stylesheet on one line (no blank or indented lines), so no markdown parser can mistake it for text."""
    import re

    body = CSS.split("<style>", 1)[1].rsplit("</style>", 1)[0]
    body = re.sub(r"/\*.*?\*/", "", body, flags=re.S)
    return "<style>" + re.sub(r"\s*\n\s*", " ", body).strip() + "</style>"


def inject(st) -> None:
    """Add the theme to a Streamlit page: st.html when available (it never shows CSS as text), else markdown."""
    css = minified_css()
    if hasattr(st, "html"):
        st.html(css)
    else:  # old Streamlit
        st.markdown(css, unsafe_allow_html=True)
