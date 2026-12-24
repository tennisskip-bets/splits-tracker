"""The tab bar shared by every page."""
TABS = (("home", "index.html", "Home"), ("nba", "nba.html", "NBA"), ("ncaab", "ncaab.html", "NCAAB"), ("nhl", "nhl1p.html", "NHL"))
STYLE = ("<style>.nav{position:sticky;top:0;z-index:20;display:flex;gap:4px;background:var(--bg,Canvas);padding:8px 0;margin:-6px 0 10px;"
         "border-bottom:1px solid color-mix(in srgb,currentColor 14%,transparent)}.nav a{flex:1;text-align:center;padding:9px 4px;border-radius:9px;font-size:14px;"
         "text-decoration:none!important;color:inherit;border:0}.nav a.on{background:var(--accent,#2f6fd6);color:#fff;font-weight:600}[id]{scroll-margin-top:64px}"
         "@media (prefers-color-scheme:dark){.nav a.on{color:#10131a}}</style>")


def tabs(active):
    return STYLE + '<nav class="nav" aria-label="Trackers">' + "".join(
        f'<a href="{u}"{" class=on aria-current=page" if k == active else ""}>{n}</a>' for k, u, n in TABS) + "</nav>"
