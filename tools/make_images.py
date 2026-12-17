#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Erzeugt Vorschaubilder und Favicons in docs/img/ (einmalig, Ergebnis wird committet).

    python tools/make_images.py

Braucht Google Chrome (headless) und Pillow. Quellen: docs/img/favicon.svg,
tools/brand/og.html.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
IMG = ROOT / "docs" / "img"
CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "google-chrome", "chromium", "chromium-browser",
]


def chrome() -> str:
    for c in CHROME_CANDIDATES:
        if os.path.isfile(c) or shutil.which(c):
            return c
    sys.exit("Chrome/Chromium nicht gefunden")


def shoot(url: str, out: Path, width: int, height: int) -> None:
    with tempfile.TemporaryDirectory() as profile:
        subprocess.run([chrome(), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--force-device-scale-factor=1", f"--user-data-dir={profile}",
                        "--allow-file-access-from-files", "--virtual-time-budget=2000",
                        f"--window-size={width},{height}", f"--screenshot={out}", url],
                       check=True, capture_output=True)
    print(f"{out.relative_to(ROOT)}  {Image.open(out).size}")


def main() -> int:
    og = (ROOT / "tools" / "brand" / "og.html").as_uri()
    shoot(og, IMG / "og-hortl-de.png", 1200, 630)
    shoot(og + "?lang=en", IMG / "og-hortl-en.png", 1200, 630)

    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "icon.html"
        page.write_text('<html><body style="margin:0;background:transparent">'
                        f'<img src="{(IMG / "favicon.svg").as_uri()}" '
                        'style="width:512px;height:512px;display:block"></body></html>',
                        encoding="utf-8")
        big = Path(tmp) / "icon.png"
        with tempfile.TemporaryDirectory() as profile:
            subprocess.run([chrome(), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                            "--force-device-scale-factor=1", f"--user-data-dir={profile}",
                            "--allow-file-access-from-files", "--default-background-color=00000000",
                            "--window-size=512,512", f"--screenshot={big}", page.as_uri()],
                           check=True, capture_output=True)
        icon = Image.open(big).convert("RGBA")
        icon.resize((180, 180), Image.LANCZOS).save(IMG / "apple-touch-icon.png")
        icon.resize((192, 192), Image.LANCZOS).save(IMG / "icon-192.png")
        icon.save(ROOT / "site" / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
    print("apple-touch-icon.png, icon-192.png, site/favicon.ico")
    for name in ("og-hortl-de.png", "og-hortl-en.png"):
        im = Image.open(IMG / name).convert("RGB")
        im.save(IMG / name, optimize=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
