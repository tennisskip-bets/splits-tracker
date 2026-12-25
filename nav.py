"""The tab bar shared by every page."""
TABS = (("home", "index.html", "Home"), ("nba", "nba.html", "NBA"), ("ncaab", "ncaab.html", "NCAAB"), ("ncaaw", "ncaaw.html", "NCAAW"), ("nhl", "nhl.html", "NHL"), ("tennis", "tennis.html", "Tennis"))
STYLE = ("<style>.nav{position:sticky;top:0;z-index:20;display:flex;gap:4px;background:var(--bg,Canvas);padding:8px 0;margin:-6px 0 10px;"
         "border-bottom:1px solid color-mix(in srgb,currentColor 14%,transparent)}.nav a{flex:1;text-align:center;padding:9px 2px;border-radius:9px;font-size:13px;"
         "text-decoration:none!important;color:inherit;border:0}.nav a.on{background:var(--accent,#2f6fd6);color:#fff;font-weight:600}[id]{scroll-margin-top:64px}"
         "@media (prefers-color-scheme:dark){.nav a.on{color:#10131a}}</style>")


# Pages that say when they were built (data-ts) fetch a fresh copy when opened or reopened more than 16 minutes later,
# because GitHub can keep serving a saved copy for about 10 minutes. The time in the address stops it from looping.
FRESH = ("<script>(function(){function f(){var b=document.body&&+document.body.dataset.ts,n=Date.now()/1000,t=+new URLSearchParams(location.search).get('t')||0;"
         "if(b&&!document.hidden&&n-b>960&&n-t>300)location.replace(location.pathname+'?t='+Math.floor(n)+location.hash)}"
         "addEventListener('DOMContentLoaded',f);addEventListener('pageshow',f);document.addEventListener('visibilitychange',f);setInterval(f,60000)})()</script>")


def tabs(active):
    return STYLE + FRESH + '<nav class="nav" aria-label="Trackers">' + "".join(
        f'<a href="{u}"{" class=on aria-current=page" if k == active else ""}>{n}</a>' for k, u, n in TABS) + "</nav>"
