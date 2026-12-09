"""The look of the demo frontend: "Canary in the coal mine" (docs/plans/demo_frontend.md, Amendment 2).

Why one file: custom CSS and inline SVG are raw HTML, which Streamlit does not check. Keeping all of it here, as
module-level string constants with no data in them, makes it easy to see (and to test) that no file value, number,
takeaway or label ever goes into raw HTML. Pages show their text and numbers with native Streamlit elements; this
module only puts those elements into keyed containers (Streamlit 1.66.1 gives a container made with `key=k` the CSS
class `st-key-k`) and styles them from the stylesheet below.

How it is injected (checked in the installed Streamlit 1.66.1, Amendment 2 item 5):
- the stylesheet with `st.html`: a body of only `<style>` goes to the event container and takes no space;
- the hero scene with `st.markdown(..., unsafe_allow_html=True)`: `st.html` sanitizes with DOMPurify's HTML profile,
  which drops SVG, while Markdown with raw HTML keeps it. The SVG constant has no blank or indented line, so Markdown
  never cuts it into paragraphs or code blocks;
- the chain links of page 2 (plain spans, no SVG) with `st.html`.

Motion is CSS only (transform and opacity), and `prefers-reduced-motion: reduce` switches all of it off. Nothing here
reads a file or imports a module: Streamlit is passed in as `st`, as in `app/charts.py`. Pages reach this module as
`charts.ui`, so the tested import set of every page stays the same.
"""
from __future__ import annotations

# ---- design tokens (Amendment 2 item 1) ----------------------------------------------------------------------------

ANTHRACITE = "#1A1D24"  # page background
SEAM = "#262A33"  # cards, boxes
CANARY = "#F7D23E"  # brand, primary buttons, links, main chart series
OCHRE = "#C99A1E"  # borders, the shadow side of the bird
LAMP_GLOW = "#FFE9A8"  # glows only
CHALK = "#F4EFE1"  # body text
SLATE = "#9AA0AC"  # captions, muted
SAFE_AIR = "#6FCF97"  # passed, verified
FIREDAMP = "#F2685B"  # limits, cautions
BLUEBELL = "#8FB8F0"  # synthetic, illustration, not data
LINE = "#3A3F4B"  # hairlines and borders (the theme's borderColor)

# ---- the stylesheet ------------------------------------------------------------------------------------------------

TOKENS_CSS = (
    ":root{--cn-anthracite:#1A1D24;--cn-seam:#262A33;--cn-canary:#F7D23E;--cn-ochre:#C99A1E;--cn-glow:#FFE9A8;"
    "--cn-chalk:#F4EFE1;--cn-slate:#9AA0AC;--cn-safe:#6FCF97;--cn-fire:#F2685B;--cn-blue:#8FB8F0;--cn-line:#3A3F4B;"
    "--cn-shadow:0 6px 18px rgba(0,0,0,.45);"
    "--cn-head:'Bahnschrift','Segoe UI',sans-serif;--cn-body:'Segoe UI',sans-serif;"
    "--cn-mono:'Cascadia Mono',Consolas,monospace;}"
)

BASE_CSS = (
    # page: Anthracite with very low-contrast diagonal rock strata (text contrast is measured on Anthracite)
    ".stApp{background-color:var(--cn-anthracite);background-image:"
    "repeating-linear-gradient(118deg,rgba(255,255,255,.016) 0 2px,transparent 2px 86px),"
    "repeating-linear-gradient(118deg,rgba(0,0,0,.14) 0 64px,transparent 64px 210px);"
    "background-attachment:fixed;color:var(--cn-chalk);font-family:var(--cn-body);}"
    "[data-testid='stAppViewContainer'],[data-testid='stMain']{background:transparent;}"
    "[data-testid='stHeader']{background:rgba(26,29,36,.86);}"
    # type
    ".stApp p,.stApp li,.stApp td,.stApp th,.stApp label{font-family:var(--cn-body);}"
    ".stApp h1,.stApp h2,.stApp h3,.stApp h4,.stApp h5{font-family:var(--cn-head);font-weight:600;"
    "letter-spacing:-.005em;color:var(--cn-chalk);}"
    ".stApp code,.stApp pre,.stApp kbd{font-family:var(--cn-mono);}"
    ".stApp a{color:var(--cn-canary);}"
    "[data-testid='stMainBlockContainer'] [data-testid='stMarkdownContainer']>p{max-width:75ch;}"
    "[data-testid='stCaptionContainer'],[data-testid='stCaptionContainer'] p{color:var(--cn-slate);}"
    # metrics as cards: lift and tilt in 3D on hover, a faint lamp glow
    "[data-testid='stMetric']{background:var(--cn-seam);border:1px solid var(--cn-line);border-radius:14px;"
    "padding:.75rem 1rem;box-shadow:var(--cn-shadow);transition:transform .2s ease,box-shadow .2s ease;}"
    "[data-testid='stMetric']:hover{transform:perspective(700px) rotateX(3deg) translateY(-3px);"
    "box-shadow:0 10px 24px rgba(0,0,0,.45),0 0 18px rgba(255,233,168,.14);}"
    "[data-testid='stMetricLabel'] p{color:var(--cn-slate);}"
    "[data-testid='stMetricValue']{font-family:var(--cn-head);color:var(--cn-chalk);}"
    # keyed cards (Home steps and What-works cards, figure cards)
    "[class*='st-key-cn-step-'],[class*='st-key-cn-work-'],[class*='st-key-cn-card']{background:var(--cn-seam);"
    "border:1px solid var(--cn-line);border-radius:14px;padding:.9rem 1rem;box-shadow:var(--cn-shadow);"
    "transition:transform .2s ease,box-shadow .2s ease,border-color .2s ease;}"
    "[class*='st-key-cn-step-']:hover,[class*='st-key-cn-work-']:hover,[class*='st-key-cn-card']:hover{"
    "transform:perspective(800px) rotateX(3deg) translateY(-3px);border-color:var(--cn-ochre);"
    "box-shadow:0 12px 26px rgba(0,0,0,.45),0 0 20px rgba(255,233,168,.14);}"
    # stored figures (light PNGs, not re-drawn) sit in a Seam card
    "[data-testid='stImage']{background:var(--cn-seam);border:1px solid var(--cn-line);border-radius:14px;"
    "padding:.6rem;box-shadow:var(--cn-shadow);}"
    # buttons: Canary, Anthracite text, press in on click with a glow ring, visible keyboard focus
    "[data-testid='stButton'] button{background:var(--cn-canary);color:var(--cn-anthracite);"
    "border:1px solid var(--cn-ochre);border-radius:999px;font-weight:600;padding:.45rem 1.3rem;"
    "transition:transform .12s ease,box-shadow .12s ease;}"
    "[data-testid='stButton'] button p{color:var(--cn-anthracite);font-weight:600;}"
    "[data-testid='stButton'] button:hover{background:var(--cn-canary);color:var(--cn-anthracite);"
    "border-color:var(--cn-glow);box-shadow:0 0 16px rgba(255,233,168,.35);}"
    "[data-testid='stButton'] button:active{transform:scale(.97) translateY(1px);"
    "box-shadow:0 0 0 4px rgba(247,210,62,.45);background:var(--cn-canary);color:var(--cn-anthracite);}"
    ".stApp button:focus-visible,.stApp a:focus-visible{outline:3px solid var(--cn-glow);outline-offset:2px;}"
    # page links (Home cards): Canary text in a quiet pill
    "[data-testid='stPageLink'] a{border:1px solid var(--cn-line);border-radius:999px;padding:.1rem .8rem;"
    "transition:transform .12s ease,border-color .2s ease;}"
    "[data-testid='stPageLink'] a p,[data-testid='stPageLink'] a span{color:var(--cn-canary);}"
    "[data-testid='stPageLink'] a:hover{border-color:var(--cn-canary);background:rgba(247,210,62,.08);}"
    "[data-testid='stPageLink'] a:active{transform:scale(.97) translateY(1px);}"
    # sidebar: a Canary marker slides in on hover and stays on the current page
    "[data-testid='stSidebar']{background:linear-gradient(180deg,var(--cn-seam),var(--cn-anthracite));"
    "border-right:1px solid var(--cn-line);}"
    "[data-testid='stSidebarNavLink']{position:relative;border-radius:10px;transition:background .2s ease;}"
    "[data-testid='stSidebarNavLink'] span{color:var(--cn-chalk);}"
    "[data-testid='stSidebarNavLink']::before{content:'';position:absolute;left:2px;top:22%;bottom:22%;width:4px;"
    "border-radius:999px;background:var(--cn-canary);opacity:0;transform:translateX(-8px);"
    "transition:transform .2s ease,opacity .2s ease;}"
    "[data-testid='stSidebarNavLink']:hover::before{opacity:.65;transform:translateX(0);}"
    "[data-testid='stSidebarNavLink'][aria-current='page']::before{opacity:1;transform:translateX(0);}"
    "[data-testid='stSidebarNavLink'][aria-current='page'] span{color:var(--cn-canary);font-weight:600;}"
    # expanders: rounded boxes whose content reveals smoothly
    "[data-testid='stExpander'] details{background:var(--cn-seam);border:1px solid var(--cn-line);border-radius:14px;}"
    "[data-testid='stExpanderDetails']{animation:cn-rise .28s ease-out;}"
    # sliders: a Canary thumb that glows while dragged
    "[data-testid='stSlider'] [data-dragging]{box-shadow:0 0 0 6px rgba(247,210,62,.28),0 0 18px rgba(255,233,168,.6);}"
    "[data-testid='stSlider'] [data-focus-visible]{outline:3px solid var(--cn-glow);outline-offset:2px;}"
    # Markdown tables: Seam, hairlines, body size
    "[data-testid='stMarkdownContainer'] table{border-collapse:collapse;background:var(--cn-seam);"
    "border:1px solid var(--cn-line);border-radius:10px;}"
    "[data-testid='stMarkdownContainer'] th{background:rgba(247,210,62,.08);color:var(--cn-chalk);"
    "font-family:var(--cn-head);font-weight:600;}"
    "[data-testid='stMarkdownContainer'] th,[data-testid='stMarkdownContainer'] td{border-color:var(--cn-line);}"
)

# Boxes by meaning: green = passed or verified, coral = limit or caution, blue = synthetic or illustration. Each box
# keeps its own words; the colour never carries the meaning alone. Defaults by kind, then the keyed wrappers.
BOXES_CSS = (
    "[data-testid='stAlertContainer']{background:rgba(38,42,51,.92);color:var(--cn-chalk);border-radius:10px;"
    "border:1px solid var(--cn-line);border-left:4px solid var(--cn-slate);}"
    "[data-testid='stAlertContainer'] p,[data-testid='stAlertContainer'] li,[data-testid='stAlertContainer'] strong"
    "{color:var(--cn-chalk);}"
    "[data-testid='stAlertContainer']:has([data-testid='stAlertContentInfo']){border-color:var(--cn-blue);"
    "background:rgba(143,184,240,.10);}"
    "[data-testid='stAlertContainer']:has([data-testid='stAlertContentWarning']),"
    "[data-testid='stAlertContainer']:has([data-testid='stAlertContentError']){border-color:var(--cn-fire);"
    "background:rgba(242,104,91,.10);}"
    "[data-testid='stAlertContainer']:has([data-testid='stAlertContentSuccess']){border-color:var(--cn-safe);"
    "background:rgba(111,207,151,.10);}"
    "[class*='st-key-cn-limit-'] [data-testid='stAlertContainer']{border-color:var(--cn-fire);"
    "background:rgba(242,104,91,.10);}"
    "[class*='st-key-cn-synthetic-'] [data-testid='stAlertContainer']{border-color:var(--cn-blue);"
    "background:rgba(143,184,240,.10);}"
    "[class*='st-key-cn-passed-'] [data-testid='stAlertContainer']{border-color:var(--cn-safe);"
    "background:rgba(111,207,151,.10);}"
    "[class*='st-key-cn-passed-'] [data-testid='stMetric']{border-color:var(--cn-safe);"
    "box-shadow:var(--cn-shadow),inset 4px 0 0 var(--cn-safe);}"
    "[class*='st-key-cn-passed-'] [data-testid='stMetricValue']{color:var(--cn-safe);}"
    "[class*='st-key-cn-limit-'] [data-testid='stMetric']{border-color:var(--cn-fire);"
    "box-shadow:var(--cn-shadow),inset 4px 0 0 var(--cn-fire);}"
    # limits written as lines (page 6 coverage and rule L1, page 7 drift status): a coral edge beside their words
    "[class*='st-key-cn-limit-notes']{border-left:4px solid var(--cn-fire);background:rgba(242,104,91,.06);"
    "border-radius:10px;padding:.5rem .9rem;}"
    # the takeaway: a lit, Canary-edged box right under the page header
    ".st-key-cn-takeaway{background:linear-gradient(95deg,rgba(247,210,62,.13),rgba(38,42,51,.92) 62%);"
    "border:1px solid rgba(247,210,62,.42);border-left:5px solid var(--cn-canary);border-radius:14px;"
    "padding:.85rem 1.15rem;box-shadow:var(--cn-shadow),0 0 26px rgba(255,233,168,.07);}"
    ".st-key-cn-takeaway p{font-size:1.1rem;color:var(--cn-chalk);}"
    # the Sources table stays visible, in a quiet card at body size
    ".st-key-cn-sources{background:rgba(38,42,51,.5);border:1px dashed var(--cn-line);border-radius:14px;"
    "padding:.5rem 1rem 1rem;}"
    # hashes in the mono font
    "[class*='st-key-cn-mono'] p{font-family:var(--cn-mono);}"
    # status pills (Home): the word is always inside the pill
    "[class*='st-key-cn-pill-']{width:fit-content;}"
    "[class*='st-key-cn-pill-'] p{display:inline-block;margin:0;padding:.08rem .75rem;border-radius:999px;"
    "font-size:.88rem;font-weight:600;border:1.5px solid transparent;}"
    "[class*='st-key-cn-pill-shown-live'] p{background:var(--cn-canary);color:var(--cn-anthracite);}"
    "[class*='st-key-cn-pill-ran-for-real'] p,[class*='st-key-cn-pill-measured'] p{background:transparent;"
    "color:var(--cn-chalk);border-color:var(--cn-chalk);}"
    "[class*='st-key-cn-pill-locked-test-passed'] p{background:var(--cn-safe);color:var(--cn-anthracite);}"
    "[class*='st-key-cn-pill-synthetic-demo-only'] p{background:var(--cn-blue);color:var(--cn-anthracite);}"
    "[class*='st-key-cn-pill-designed-not-run-yet'] p{background:var(--cn-slate);color:var(--cn-anthracite);}"
    ".st-key-cn-legend{flex-wrap:wrap;gap:.5rem;margin-bottom:.35rem;}"
    ".st-key-cn-legend>*{flex:0 0 auto;width:auto;}"
    "[class*='st-key-cn-pill-'] p{white-space:nowrap;}"
    # Home hero text and the compact statements box
    ".st-key-cn-lead p{font-family:var(--cn-head);font-size:1.35rem;color:var(--cn-canary);}"
    ".st-key-cn-idea p{color:var(--cn-glow);font-style:italic;}"
    ".st-key-cn-shows,.st-key-cn-live{background:var(--cn-seam);border:1px solid var(--cn-line);"
    "border-radius:14px;padding:.6rem 1.1rem;box-shadow:var(--cn-shadow);}"
)

# The page header: the lamp "switches on" (a soft Lamp-glow sweep, about 500 ms), then the main content rises in one
# short staggered cascade (40 ms apart, 600 ms in total at most). `animation-fill-mode: backwards` holds the start
# state only during the delay, so nothing stays overridden afterwards. Elements that stay on screen when a widget is
# used are not mounted again, so the entrance does not replay on a slider move or a click.
MOTION_CSS = (
    "@keyframes cn-sweep{0%{transform:translateX(-100%);opacity:0;}25%{opacity:1;}"
    "100%{transform:translateX(100%);opacity:0;}}"
    "@keyframes cn-rise{from{opacity:0;transform:translateY(12px);}to{opacity:1;transform:none;}}"
    "@keyframes cn-flip{from{opacity:0;transform:perspective(800px) rotateX(-12deg) translateY(8px);}"
    "to{opacity:1;transform:none;}}"
    ".st-key-cn-header,.st-key-cn-hero{position:relative;overflow:hidden;border-radius:14px;}"
    ".st-key-cn-header::after,.st-key-cn-hero::after{content:'';position:absolute;inset:0;pointer-events:none;"
    "background:linear-gradient(100deg,transparent 15%,rgba(255,233,168,.20) 50%,transparent 85%);"
    "transform:translateX(100%);opacity:0;animation:cn-sweep .5s ease-out;}"
    "[data-testid='stMainBlockContainer']>[data-testid='stVerticalBlock']>*{animation:cn-rise .24s ease-out backwards;}"
    + "".join(f"[data-testid='stMainBlockContainer']>[data-testid='stVerticalBlock']>*:nth-child({n})"
              f"{{animation-delay:{min(n - 1, 9) * 40}ms;}}" for n in range(1, 12))
    + "[data-testid='stMainBlockContainer']>[data-testid='stVerticalBlock']>*:nth-child(n+12){animation-delay:360ms;}"
    "[class*='st-key-cn-work-']{animation:cn-flip .3s ease-out backwards;}"
    + "".join(f".st-key-cn-work-{n}{{animation-delay:{60 + 30 * ((n - 1) % 3)}ms;}}" for n in range(1, 11))
)

# Home: the seven steps as cards on a mine-cart track (a rail segment under each card, drawn in a rotateX plane) and
# a small lamp light that travels along the track from step 1 to step 7 (each card's light runs during its seventh of
# an 8 s loop). Two rows (4 + 3) below 1500 px; one row of seven above.
TRACK_CSS = (
    ".st-key-cn-track{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:2.1rem 1rem;"
    "padding:.4rem 0 1.4rem;}"
    "@media (min-width:1500px){.st-key-cn-track{grid-template-columns:repeat(7,minmax(0,1fr));}}"
    "@media (max-width:760px){.st-key-cn-track{grid-template-columns:repeat(2,minmax(0,1fr));}}"
    # each card fills its grid cell, so the rail segments of one row line up
    ".st-key-cn-track>[data-testid='stLayoutWrapper'],.st-key-cn-works>[data-testid='stLayoutWrapper']"
    "{align-self:stretch;height:auto;}"
    "[class*='st-key-cn-step-'],[class*='st-key-cn-work-']{height:100%;}"
    "[class*='st-key-cn-step-']{position:relative;overflow:visible;}"
    "[class*='st-key-cn-step-'] p{font-size:.98rem;}"
    "[class*='st-key-cn-step-']::after{content:'';position:absolute;left:-.6rem;right:-.6rem;bottom:-1.35rem;"
    "height:.7rem;pointer-events:none;border-top:2px solid var(--cn-slate);border-bottom:2px solid var(--cn-slate);"
    "background:repeating-linear-gradient(90deg,var(--cn-ochre) 0 4px,transparent 4px 16px);opacity:.75;"
    "transform:perspective(260px) rotateX(52deg);}"
    "[class*='st-key-cn-step-']::before{content:'';position:absolute;left:-.6rem;width:calc(100% + 1.2rem);"
    "bottom:-1.6rem;height:1.2rem;pointer-events:none;z-index:2;opacity:0;"
    "background:radial-gradient(circle at .6rem 50%,var(--cn-glow) 0 .22rem,rgba(247,210,62,.55) .38rem,"
    "transparent .8rem);animation:cn-travel 8s linear infinite;}"
    "@keyframes cn-travel{0%{transform:translateX(0);opacity:0;}1.5%{opacity:1;}12.8%{opacity:1;}"
    "14.28%{transform:translateX(100%);opacity:0;}100%{transform:translateX(100%);opacity:0;}}"
    + "".join(f".st-key-cn-step-{n}::before{{animation-delay:{(n - 1) * 8 / 7:.3f}s;}}" for n in range(1, 8))
    + ".st-key-cn-works{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1rem;}"
    "@media (max-width:900px){.st-key-cn-works{grid-template-columns:minmax(0,1fr);}}"
)

# The hero scene: perspective, four layers at different depths, the scene turning a few degrees on the Y axis and back
# (12 s) and floating; the lamp's glow breathes.
HERO_CSS = (
    ".cn-scene{perspective:900px;height:330px;display:flex;align-items:center;justify-content:center;}"
    ".cn-rig{position:relative;width:min(100%,400px);height:300px;transform-style:preserve-3d;"
    "animation:cn-sway 12s ease-in-out infinite;}"
    ".cn-layer{position:absolute;inset:0;}.cn-layer svg{width:100%;height:100%;overflow:visible;}"
    ".cn-l1{transform:translateZ(-90px) scale(1.1);}.cn-l2{transform:translateZ(-40px) scale(1.045);}"
    ".cn-l3{transform:translateZ(0);}.cn-l4{transform:translateZ(45px) scale(.95);}"
    ".cn-breath{animation:cn-breathe 4.5s ease-in-out infinite;}"
    "@keyframes cn-sway{0%{transform:rotateY(-6deg) translateY(0);}50%{transform:rotateY(6deg) translateY(-7px);}"
    "100%{transform:rotateY(-6deg) translateY(0);}}"
    "@keyframes cn-breathe{0%,100%{opacity:.55;}50%{opacity:.95;}}"
)

# Page 2: the chain links light up in Safe air one after another, once, when the verify says OK.
CHAIN_CSS = (
    ".cn-chain{display:flex;align-items:center;margin:.2rem 0 .8rem;}"
    ".cn-link{display:inline-block;width:2rem;height:.95rem;border:3px solid var(--cn-safe);border-radius:999px;"
    "opacity:.2;animation:cn-link .32s ease-out forwards;}"
    ".cn-link:nth-child(even){width:1.2rem;height:.55rem;margin:0 -.35rem;}"
    + "".join(f".cn-link:nth-child({n}){{animation-delay:{(n - 1) * 90}ms;}}" for n in range(1, 11))
    + "@keyframes cn-link{from{opacity:.2;transform:scale(.85);}to{opacity:1;transform:none;}}"
)

REDUCED_MOTION_CSS = (
    "@media (prefers-reduced-motion: reduce){*,*::before,*::after{animation:none !important;"
    "transition:none !important;}"
    "[class*='st-key-cn-step-']::before{opacity:0;}.cn-link{opacity:1;}}"
)

CSS = TOKENS_CSS + BASE_CSS + BOXES_CSS + MOTION_CSS + TRACK_CSS + HERO_CSS + CHAIN_CSS + REDUCED_MOTION_CSS

# ---- static inline SVG and HTML (no text, no data) ----------------------------------------------------------------

# An original geometric canary perched on a lamp bracket in a timbered mine shaft. The bird sits (no wings spread): a
# plump body in profile from ellipses and a circle in Canary and Ochre, a short cone beak, a small dark eye, a tail
# wedge. Layers: rock strata (back), timber frame, lamp with its glow, bracket and bird, foreground rocks (front).
HERO = "".join((
    "<div class='cn-scene' aria-hidden='true'><div class='cn-rig'>",
    "<div class='cn-layer cn-l1'><svg viewBox='0 0 400 300'>",
    "<rect x='0' y='0' width='400' height='300' rx='18' fill='#262A33'/>",
    "<polygon points='0,58 400,6 400,36 0,92' fill='#9AA0AC' opacity='.08'/>",
    "<polygon points='0,128 400,78 400,120 0,176' fill='#C99A1E' opacity='.09'/>",
    "<polygon points='0,214 400,166 400,196 0,250' fill='#9AA0AC' opacity='.07'/>",
    "<polygon points='0,270 400,224 400,236 0,284' fill='#C99A1E' opacity='.06'/>",
    "</svg></div>",
    "<div class='cn-layer cn-l2'><svg viewBox='0 0 400 300'>",
    "<rect x='42' y='22' width='22' height='272' rx='4' fill='#C99A1E' opacity='.42'/>",
    "<rect x='336' y='22' width='22' height='272' rx='4' fill='#C99A1E' opacity='.42'/>",
    "<rect x='28' y='14' width='344' height='24' rx='6' fill='#C99A1E' opacity='.55'/>",
    "<line x1='48' y1='60' x2='48' y2='280' stroke='#1A1D24' stroke-width='2' opacity='.35'/>",
    "<line x1='344' y1='60' x2='344' y2='280' stroke='#1A1D24' stroke-width='2' opacity='.35'/>",
    "<line x1='40' y1='26' x2='360' y2='26' stroke='#1A1D24' stroke-width='2' opacity='.3'/>",
    "</svg></div>",
    "<div class='cn-layer cn-l3'><svg viewBox='0 0 400 300'>",
    "<defs><radialGradient id='cn-hero-glow' cx='50%' cy='50%' r='50%'>",
    "<stop offset='0%' stop-color='#FFE9A8' stop-opacity='.62'/>",
    "<stop offset='45%' stop-color='#F7D23E' stop-opacity='.18'/>",
    "<stop offset='100%' stop-color='#F7D23E' stop-opacity='0'/></radialGradient></defs>",
    "<circle class='cn-breath' cx='224' cy='150' r='118' fill='url(#cn-hero-glow)'/>",
    "<rect x='194' y='90' width='150' height='8' rx='4' fill='#9AA0AC'/>",
    "<line x1='336' y1='146' x2='296' y2='97' stroke='#9AA0AC' stroke-width='5' stroke-linecap='round'/>",
    "<line x1='224' y1='98' x2='224' y2='120' stroke='#9AA0AC' stroke-width='3'/>",
    "<polygon points='209,120 239,120 246,132 202,132' fill='#C99A1E'/>",
    "<rect x='207' y='132' width='34' height='40' rx='8' fill='#FFE9A8' opacity='.92'/>",
    "<line x1='218' y1='133' x2='218' y2='171' stroke='#C99A1E' stroke-width='2'/>",
    "<line x1='230' y1='133' x2='230' y2='171' stroke='#C99A1E' stroke-width='2'/>",
    "<rect x='203' y='171' width='42' height='8' rx='3' fill='#C99A1E'/>",
    "<g transform='translate(294 63) scale(1.3)'>",
    "<polygon points='18,3 45,-7 47,4 22,12' fill='#C99A1E'/>",
    "<ellipse cx='0' cy='0' rx='24' ry='19' fill='#F7D23E'/>",
    "<ellipse cx='-6' cy='7' rx='14' ry='8' fill='#FFE9A8' opacity='.55'/>",
    "<ellipse cx='7' cy='-2' rx='15' ry='10' fill='#C99A1E' transform='rotate(-18 7 -2)'/>",
    "<circle cx='-20' cy='-16' r='13' fill='#F7D23E'/>",
    "<polygon points='-32,-19 -42,-15 -32,-12' fill='#C99A1E'/>",
    "<circle cx='-24' cy='-19' r='2.6' fill='#1A1D24'/>",
    "<circle cx='-23.2' cy='-19.8' r='.8' fill='#F4EFE1'/>",
    "<line x1='-6' y1='17' x2='-8' y2='22' stroke='#C99A1E' stroke-width='2.5' stroke-linecap='round'/>",
    "<line x1='5' y1='17' x2='3' y2='22' stroke='#C99A1E' stroke-width='2.5' stroke-linecap='round'/>",
    "</g></svg></div>",
    "<div class='cn-layer cn-l4'><svg viewBox='0 0 400 300'>",
    "<polygon points='0,300 0,262 48,246 94,266 138,250 176,300' fill='#1A1D24' stroke='#9AA0AC' "
    "stroke-opacity='.25' stroke-width='2'/>",
    "<polygon points='252,300 296,256 348,248 400,266 400,300' fill='#1A1D24' stroke='#9AA0AC' "
    "stroke-opacity='.25' stroke-width='2'/>",
    "</svg></div>",
    "</div></div>",
))

CHAIN_LINKS = "<div class='cn-chain' aria-hidden='true'>" + "<span class='cn-link'></span>" * 9 + "</div>"

# ---- status words (Home "What works", Amendment 2 item 6) ---------------------------------------------------------

STATUS_WORDS = ("Shown live", "Ran for real", "Locked test passed", "Measured", "Synthetic demo only",
                "Designed, not run yet")
PASS_WORDS = ("OK", "PASSED", "SOLVABLE")  # file values that mean "passed" (green); anything else stays plain


def slug(word: str) -> str:
    """A status word as part of a container key: 'Designed, not run yet' -> 'designed-not-run-yet'."""
    return "-".join(word.lower().replace(",", " ").split())


# ---- helpers (st passed in) ---------------------------------------------------------------------------------------

def apply_theme(st) -> None:
    """The stylesheet, once per page run, right after the guard. Style only, so it takes no space."""
    st.html("<style>" + CSS + "</style>")


def box(st, name: str):
    """A keyed container (CSS class st-key-cn-<name>) to put native elements in and style them."""
    return st.container(key=f"cn-{name}")


def page_header(st, title: str, question: str = "") -> None:
    """The page title (native st.title, word for word as before) with the lamp sweep, and an optional one-line
    question as a caption. A caption, so the takeaway stays the page's first Markdown line (Amendment 1 item 2)."""
    with box(st, "header"):
        st.title(title)
        if question:
            st.caption(question)


def limit(st, name: str):
    """Firedamp (coral) wrapper for a limit or caution; the element inside keeps its own type and words."""
    return box(st, f"limit-{name}")


def synthetic(st, name: str):
    """Bluebell (blue) wrapper for synthetic data or an illustration; the element inside keeps its type and words."""
    return box(st, f"synthetic-{name}")


def passed(st, name: str):
    """Safe-air (green) wrapper for something passed or verified; the element inside keeps its type and words."""
    return box(st, f"passed-{name}")


def verdict(st, name: str, value):
    """Green when the file's own word says passed (PASS_WORDS), otherwise a plain container."""
    return passed(st, name) if str(value).strip().upper() in PASS_WORDS else box(st, f"plain-{name}")


def status_pill(st, word: str, where: str) -> None:
    """One status word as a pill. Only the fixed words exist; the word is always shown inside the pill."""
    if word not in STATUS_WORDS:
        raise ValueError(f"not a status word: {word!r}")
    with box(st, f"pill-{slug(word)}-{where}"):
        st.markdown(word)


def hero(st) -> None:
    """The Home scene (static SVG constant, no text)."""
    st.markdown(HERO, unsafe_allow_html=True)


def chain_links(st) -> None:
    """Page 2, after a verify that says OK: the chain links light up one after another (static HTML, no text)."""
    st.html(CHAIN_LINKS)
