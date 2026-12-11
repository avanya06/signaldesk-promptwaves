"""The Streamlit theme must be injectable without ever showing CSS as page text."""

from signaldesk import ui_theme


def test_minified_css_is_one_clean_style_block():
    css = ui_theme.minified_css()
    assert css.startswith("<style>") and css.endswith("</style>")
    assert "\n" not in css and "\n\n" not in css
    assert css.count("<style>") == 1 and css.count("</style>") == 1
    assert ".sd-hero" in css and "@keyframes sd-in" in css and "@media (prefers-reduced-motion" in css


def test_inject_prefers_st_html_and_falls_back_to_markdown():
    class New:
        def __init__(self):
            self.got = []

        def html(self, x):
            self.got.append(("html", x))

        def markdown(self, x, unsafe_allow_html=False):
            self.got.append(("md", x, unsafe_allow_html))

    class Old:
        def __init__(self):
            self.got = []

        def markdown(self, x, unsafe_allow_html=False):
            self.got.append(("md", x, unsafe_allow_html))

    n, o = New(), Old()
    ui_theme.inject(n)
    ui_theme.inject(o)
    assert n.got[0][0] == "html" and o.got[0][0] == "md" and o.got[0][2] is True


def test_hero_and_footer_carry_the_links():
    hero = ui_theme.hero_html()
    assert ui_theme.SITE_URL in hero and ui_theme.REPO_URL in hero and "sd-hero" in hero
    assert "sd-foot" in ui_theme.footer_html()
