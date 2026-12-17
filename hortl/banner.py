# SPDX-License-Identifier: GPL-3.0-or-later
"""Textgrafik-Titel (Figlet-Stil "standard", ohne externe Abhängigkeit)."""
from __future__ import annotations

# Jede Glyphe: 6 Zeilen gleicher Breite.
_FONT = {
    "E": [" _____ ", "| ____|", "|  _|  ", "| |___ ", "|_____|", "       "],
    "S": [" ____  ", "/ ___| ", "\\___ \\ ", " ___) |", "|____/ ", "       "],
    "C": ["  ____ ", " / ___|", "| |    ", "| |___ ", " \\____|", "       "],
    "F": [" _____ ", "|  ___|", "| |_   ", "|  _|  ", "|_|    ", "       "],
    "l": [" _ ", "| |", "| |", "| |", "|_|", "   "],
    "e": ["      ", "  ___ ", " / _ \\", "|  __/", " \\___|", "      "],
    "r": ["      ", " _ __ ", "| '__|", "| |   ", "|_|   ", "      "],
    "v": ["       ", "__   __", "\\ \\ / /", " \\ V / ", "  \\_/  ", "       "],
    "a": ["       ", "  __ _ ", " / _` |", "| (_| |", " \\__,_|", "       "],
    "y": ["       ", " _   _ ", "| | | |", "| |_| |", " \\__, |", " |___/ "],
    "s":["     ", " ___ ", "/ __|", "\\__ \\", "|___/", "     "],
    "m": ["           ", " _ __ ___  ", "| '_ ` _ \\ ", "| | | | | |", "|_| |_| |_|",
          "           "],
    "b": [" _     ", "| |__  ", "| '_ \\ ", "| |_) |", "|_.__/ ", "       "],
    "-": ["       ", "       ", " _____ ", "|_____|", "       ", "       "],
    "c": ["      ", "  ___ ", " / __|", "| (__ ", " \\___|", "      "],
    "o": ["       ", "  ___  ", " / _ \\ ", "| (_) |", " \\___/ ", "       "],
    "n": ["       ", " _ __  ", "| '_ \\ ", "| | | |", "|_| |_|", "       "],
    "f": ["  __ ", " / _|", "| |_ ", "|  _|", "|_|  ", "     "],
    "i": [" _ ", "(_)", "| |", "| |", "|_|", "   "],
    "g": ["       ", "  __ _ ", " / _` |", "| (_| |", " \\__, |", " |___/ "],
    "x": ["      ", "__  __", "\\ \\/ /", " >  < ", "/_/\\_\\", "      "],
    "h": [" _     ", "| |__  ", "| '_ \\ ", "| | | |", "|_| |_|", "       "],
    "t": [" _   ", "| |_ ", "| __|", "| |_ ", " \\__|", "     "],
}


_HIERARCHY = ["|", "/\\", "[]", "{}", "()", "<>"]
_PAIRS = {"[]", "][", "{}", "}{", "()", ")("}


def _smush(left: str, right: str):
    """Figlet-Smushing-Regeln für zwei aufeinandertreffende Zeichen (None = nicht erlaubt)."""
    if left == " ":
        return right
    if right == " ":
        return left
    if left == right:
        return left
    if left == "_" and right in "|/\\[]{}()<>":
        return right
    if right == "_" and left in "|/\\[]{}()<>":
        return left
    cl = next((i for i, c in enumerate(_HIERARCHY) if left in c), None)
    cr = next((i for i, c in enumerate(_HIERARCHY) if right in c), None)
    if cl is not None and cr is not None and cl != cr:
        return left if cl > cr else right
    if left + right in _PAIRS:
        return "|"
    return None


def _append(rows: list, glyph: list) -> list:
    """Hängt eine Glyphe so eng wie möglich an (Kerning + ein Zeichen Smushing)."""
    if not rows[0]:
        return list(glyph)
    # Wie weit lässt sich die Glyphe nach links schieben, ohne dass Zeichen kollidieren?
    gaps = []
    for row, g in zip(rows, glyph):
        trailing = len(row) - len(row.rstrip(" "))
        leading = len(g) - len(g.lstrip(" "))
        gaps.append(trailing + leading)
    overlap = min(gaps)
    # Ein Zeichen weiter, wenn alle aufeinandertreffenden Zeichen smushbar sind.
    candidate = overlap + 1
    ok = True
    for row, g in zip(rows, glyph):
        li, ri = len(row) - candidate, candidate - 1
        lc = row[li] if 0 <= li < len(row) else " "
        rc = g[ri] if ri < len(g) else " "
        if _smush(lc, rc) is None:
            ok = False
            break
    if ok and candidate <= min(len(r) for r in rows):
        overlap = candidate
    result = []
    for row, g in zip(rows, glyph):
        cut = len(row) - overlap
        merged = list(row[:cut])
        for i in range(overlap):
            lc, rc = row[cut + i], g[i] if i < len(g) else " "
            merged.append(_smush(lc, rc) or lc)
        result.append("".join(merged) + g[overlap:])
    return result


def _word(word: str) -> list:
    rows = [""] * 6
    for ch in word:
        rows = _append(rows, _FONT[ch])
    return rows


def big_text(text: str, gap: int = 2) -> list:
    """Setzt Text aus den Glyphen zusammen. Wörter werden mit `gap` Leerzeichen
    Abstand aneinandergereiht (Leerzeichen werden nicht verschmolzen)."""
    words = [_word(w) for w in text.split(" ") if w]
    rows = [""] * 6
    for i, word in enumerate(words):
        width = max(len(r) for r in word)
        for r in range(6):
            rows[r] += (" " * gap if i else "") + word[r].ljust(width)
    return [row.rstrip() for row in rows if row.strip()]


APP_NAME = "hortl"
BANNER = big_text(APP_NAME)
BANNER_WIDTH = max(len(line) for line in BANNER)


def subtitle(version: str) -> str:
    return f"Version {version}"


def banner(sub: str = "") -> str:
    lines = list(BANNER)
    width = max([BANNER_WIDTH] + [len(s) for s in sub.split("\n")])
    lines = [line.center(width).rstrip() if width > BANNER_WIDTH else line for line in lines]
    if sub:
        lines.append("")
        lines += [s.center(width).rstrip() for s in sub.split("\n")]
    return "\n".join(lines)


if __name__ == "__main__":
    from . import __version__
    print(banner(subtitle(__version__)))
