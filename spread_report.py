"""Spread records by closing spread size and by how the line moved (the spread version of the moneyline price bands).

Every finished game has one favorite and one underdog, so their cover records are mirror images; we show the underdog's
record and the favorite's is the other side of it (pushes left out). Bands and cutoffs were fixed before looking.
"""
import html
import json
import os

STATS_OUT = "docs/spreadstats.json"
SMALL, OK = 30, 100
MOVE_PTS = 1.0     # same size as the spread move rule used by the tags
BANDS = (("0.5-1.5", 2.0), ("2-3", 3.5), ("3.5-4.5", 5.0), ("5-6", 6.5), ("6.5-7.5", 8.0), ("8-9.5", 10.0),
         ("10-12", 12.5), ("12.5-15", 16.0), ("16+", None))
CATS = (("all", "all games in this range"), ("toward_dog", "line moved toward the underdog"),
        ("flat", "line barely moved"), ("toward_fav", "line moved toward the favorite"))


ROLES = (("home_fav", "home favorite"), ("away_fav", "away favorite"))


def role(close):
    """The away line is positive when the away team gets points, so the home team is then the favorite."""
    return "home_fav" if close > 0 else "away_fav"


def band(close):
    x = abs(close)
    for lab, up in BANDS:
        if up is None or x < up:
            return lab


def cat(first, close):
    """Move category from the underdog's point of view; dog line = points the underdog gets."""
    dog_close = abs(close)
    dog_first = first if close > 0 else -first          # away line is +ve for the away dog
    if close < 0:
        dog_first = -first
    d = dog_close - dog_first
    return "toward_dog" if d <= -MOVE_PTS else ("toward_fav" if d >= MOVE_PTS else "flat")


def _cover(margin_dog, line):
    v = margin_dog + line
    return None if v == 0 else v > 0


def records(games):
    """{'band|cat': [dog_close_w, dog_close_l, dog_first_w, dog_first_l]} over finished games with a spread."""
    out = {}
    for g in games:
        cs = g.get("cs")
        if not cs or cs["close"] == 0 or cs.get("first") is None:
            continue
        res = g["res"]
        away_dog = cs["close"] > 0
        margin = (res["a"] - res["h"]) if away_dog else (res["h"] - res["a"])
        dog_close = abs(cs["close"])
        dog_first = cs["first"] if away_dog else -cs["first"]
        cc, cf = _cover(margin, dog_close), _cover(margin, dog_first)
        if cc is None:
            continue
        b, c, ro = band(cs["close"]), cat(cs["first"], cs["close"]), role(cs["close"])
        for k in (f"{b}|all", f"{b}|{c}", f"{ro}|{b}|all", f"{ro}|{b}|{c}"):
            r = out.setdefault(k, [0, 0, 0, 0])
            r[0 if cc else 1] += 1
            if cf is not None:
                r[2 if cf else 3] += 1
    return out


def write_stats(stats):
    os.makedirs(os.path.dirname(STATS_OUT), exist_ok=True)
    json.dump(stats, open(STATS_OUT, "w"))


def read_stats():
    try:
        return json.load(open(STATS_OUT, encoding="utf-8"))
    except Exception:
        return {}


def _txt(r, who_dog, who_fav):
    w, l, fw, fl = r
    n = w + l
    if not n:
        return "no graded games yet"
    s = (f"{who_fav} covered {l}-{w} ({100 * l / n:.0f}%), {who_dog} {w}-{l} ({100 * w / n:.0f}%)"
         f" · vs first line: {who_dog} {fw}-{fl}")
    return s + (" · small sample" if n < SMALL else "")


def game_note(cs, stats):
    """Card lines for an upcoming game, or [] when there is no usable spread."""
    if not cs or cs["close"] == 0 or cs.get("first") is None:
        return []
    away_dog = cs["close"] > 0
    dog, fav = (cs["a"], cs["b"]) if away_dog else (cs["b"], cs["a"])
    b, c = band(cs["close"]), cat(cs["first"], cs["close"])
    dog_line = abs(cs["close"])
    head = f"closing spread {b} ({html.escape(fav)} -{dog_line:g}, {html.escape(dog)} +{dog_line:g})"
    lines = [f"<b>{head}</b>: all games in this range - "
             + _txt(stats.get(f"{b}|all", [0, 0, 0, 0]), html.escape(dog), html.escape(fav))]
    label = dict(CATS)[c]
    lines.append(f"<b>{head}</b>: {label} - " + _txt(stats.get(f"{b}|{c}", [0, 0, 0, 0]), html.escape(dog), html.escape(fav)))
    ro = role(cs["close"])
    rtxt = dict(ROLES)[ro]
    rh = f"closing spread {b} ({html.escape(fav)} {rtxt} -{dog_line:g})"
    lines.append(f"<b>{rh}</b>: all {rtxt}s in this range - "
                 + _txt(stats.get(f"{ro}|{b}|all", [0, 0, 0, 0]), html.escape(dog), html.escape(fav)))
    lines.append(f"<b>{rh}</b>: {rtxt}s, {label} - "
                 + _txt(stats.get(f"{ro}|{b}|{c}", [0, 0, 0, 0]), html.escape(dog), html.escape(fav)))
    return lines


def _crow(label, r, bold=False):
    w, l, fw, fl = r
    n = w + l
    if not n:
        return f"<tr><td class='l'>{label}</td><td colspan='4'>no graded games yet</td></tr>"
    if n < SMALL:
        label += " <small>(small sample)</small>"
    t = lambda x: f"<b>{x}</b>" if bold else x
    return (f"<tr><td class='l'>{t(label)}</td><td>{t(n)}</td><td>{t(f'{l}-{w} ({100 * l / n:.0f}%)')}</td>"
            f"<td>{t(f'{w}-{l} ({100 * w / n:.0f}%)')}</td><td>{t(f'{fw}-{fl}')}</td></tr>")


def game_chip(cs, stats):
    """One tap-to-open chip with a small table of the spread groups this game falls in, or ''."""
    if not cs or cs["close"] == 0 or cs.get("first") is None:
        return ""
    away_dog = cs["close"] > 0
    dog, fav = (cs["a"], cs["b"]) if away_dog else (cs["b"], cs["a"])
    b, c, ro = band(cs["close"]), cat(cs["first"], cs["close"]), role(cs["close"])
    rtxt = dict(ROLES)[ro]
    ctxt = dict(CATS)[c]
    dl = abs(cs["close"])
    keys = (("all", f"All games with a closing spread of {b}", f"{b}|all"),
            ("cat", f"...where the {ctxt[0].lower() + ctxt[1:]}".replace("...where the line", "...where the line"), f"{b}|{c}"),
            ("rall", f"{rtxt.capitalize()}s with a closing spread of {b}", f"{ro}|{b}|all"),
            ("rcat", f"...{rtxt}s where the {ctxt}".replace("where the line barely moved", "where the line barely moved"), f"{ro}|{b}|{c}"))
    rows = "".join(_crow(html.escape(lab), stats.get(k, [0, 0, 0, 0]), bold=(i == len(keys) - 1))
                   for i, (_, lab, k) in enumerate(keys))
    w, l, _, _ = stats.get(f"{ro}|{b}|all", [0, 0, 0, 0])
    n = w + l
    head = (f"{rtxt}s in this range: favorite covered {l}-{w} ({100 * l / n:.0f}%)" + (" \u00b7 small sample" if n < SMALL else "")) if n \
        else "no graded games yet"
    return (f'<details class="tgd"><summary class="tg">\U0001F4D0 Spread groups \u00b7 {html.escape(fav)} {rtxt} -{dl:g}'
            f'<small> {head}</small></summary><div class="tgx"><p class="mln" style="margin:0 0 4px">This game is in all four groups below. The bottom row (bold) has the most conditions, so it is the closest match.</p><table class="mlt"><tr><th class="l">Past games in this group</th>'
            f'<th>Games</th><th>{html.escape(fav)}-type covered</th><th>Underdog covered</th><th>Underdog vs first line</th></tr>{rows}</table>'
            '<p class="mln">The favorite is the team laying points and the underdog is getting them. Covered = beat the closing '
            'spread (pushes left out). The line counts as moved at 1+ point. Groups with fewer than 30 games are small samples.</p>'
            '</div></details>')



def section(games):
    stats = records(games)
    write_stats(stats)
    rows = ""
    for lab, _ in BANDS:
        for k, text in CATS:
            r = stats.get(f"{lab}|{k}")
            if not r:
                continue
            w, l, fw, fl = r
            n = w + l
            smp = "small" if n < SMALL else ("growing" if n < OK else "ok")
            cls = "bh" if k == "all" else ""
            name = f"<b>Closing spread {lab}</b> · {text}" if k == "all" else f"&nbsp;&nbsp;{text}"
            fp = f"{100 * fw / (fw + fl):.0f}%" if fw + fl else "-"
            rows += (f"<tr class='{cls}'><td class='l'>{name}</td><td>{n}</td><td>{w}-{l}</td><td>{100 * w / n:.0f}%</td>"
                     f"<td>{100 * l / n:.0f}%</td><td>{fw}-{fl}</td><td>{fp}</td><td>{smp}</td></tr>")
        for ro, rtxt in ROLES:
            for k, text in CATS:
                r = stats.get(f"{ro}|{lab}|{k}")
                if not r:
                    continue
                w, l, fw, fl = r
                n = w + l
                smp = "small" if n < SMALL else ("growing" if n < OK else "ok")
                name = f"&nbsp;&nbsp;<b>{rtxt}s</b> · {text}"
                fp = f"{100 * fw / (fw + fl):.0f}%" if fw + fl else "-"
                rows += (f"<tr><td class='l'>{name}</td><td>{n}</td><td>{w}-{l}</td><td>{100 * w / n:.0f}%</td>"
                         f"<td>{100 * l / n:.0f}%</td><td>{fw}-{fl}</td><td>{fp}</td><td>{smp}</td></tr>")
    head = ("<tr><th class='l'>Group</th><th>Games</th><th>Underdog covered the close</th><th>Underdog %</th>"
            "<th>Favorite %</th><th>Underdog covered the first line</th><th>Underdog % vs first</th><th>Sample</th></tr>")
    return ("<details class='sec' id='spreadbands'><summary class='big'>Spread: by closing spread and line move</summary>"
            "<p class='sub'>Games grouped by how big the closing spread was and by what the line did from the first line the "
            "tracker saw to the close. The line counts as moved at 1+ point. Every game has one favorite and one underdog, so "
            "the favorite's record is the mirror of the underdog's (pushes left out). The break-even at -110 is 52.4%; spread "
            "prices are not saved yet, so that is an assumption.</p>"
            f"<div class='tw'><table>{head}{rows or '<tr><td class=l colspan=8>No graded games yet</td></tr>'}</table></div>"
            "<p class='note'>Small samples jump around. Bands were fixed before looking at results.</p></details>")
