#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Baut die Website hortl.de nach dist/site/ / builds the website.

    python tools/build_site.py

Inhalt:
  index.html, en/index.html   Dokumentation (aus docs/*.html) als ganze Seiten
  install, get.sh             One-Click-Installer
  download/hortl-latest.tar.gz, download/hortl-v<version>.tar.gz
  impressum.html, datenschutz.html (aus site/, falls vorhanden)
  .htaccess                   Zeichensatz und Typ für den Installer

Das Archiv enthält nur, was zur Installation gehört (kein deploy.ps1 o. Ä.).
"""
import gzip
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "dist", "site")
ARCHIVE_FILES = ["hortl", "install.sh", "uninstall.sh", "get.sh", "LICENSE",
                 "README.md", "README.de.md"]

sys.path.insert(0, ROOT)
from hortl import __version__  # noqa: E402

PAGE = """<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{description}">
<link rel="canonical" href="{url}">
<link rel="alternate" hreflang="de" href="https://hortl.de/">
<link rel="alternate" hreflang="en" href="https://hortl.de/en/">
<link rel="alternate" hreflang="x-default" href="https://hortl.de/">
<link rel="icon" href="/favicon.ico" sizes="32x32">
<link rel="icon" href="/img/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/img/apple-touch-icon.png">
<meta name="theme-color" content="#0f766e">
<meta property="og:type" content="website">
<meta property="og:site_name" content="hortl">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{url}">
<meta property="og:locale" content="{og_locale}">
<meta property="og:image" content="https://hortl.de/img/{og_image}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{og_alt}">
<meta name="twitter:card" content="summary_large_image">
<style>
body{{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:#fff}}
.site-bar{{max-width:860px;margin:0 auto;padding:14px 16px;display:flex;justify-content:space-between;align-items:center;font-size:.95em}}
.site-bar a{{color:#0f766e;text-decoration:none;font-weight:600;display:flex;align-items:center;gap:8px}}
.site-bar img{{width:22px;height:22px}}
.site-main{{padding:0 16px}}
.site-foot{{max-width:860px;margin:3em auto 0;padding:18px 16px 30px;border-top:1px solid #dfe3e8;color:#5b6472;font-size:.9em;display:flex;flex-wrap:wrap;gap:6px 18px}}
.site-foot a{{color:#5b6472}}
</style>
</head>
<body>
<header class="site-bar"><a href="{home}"><img src="/img/favicon.svg" alt="">hortl</a><a href="{other_href}" hreflang="{other_lang}">{other_label}</a></header>
<main class="site-main">
{body}
</main>
<footer class="site-foot">
<span>hortl {version} · GPL-3.0-or-later</span>
<a href="{home}#hortl-{license_id}">{license_label}</a>
<a href="https://github.com/hortl/hortl">GitHub</a>
<a rel="me" href="https://mastodon.social/@hortl">Mastodon</a>
<a href="{home}#hortl-community">Community</a>
<a href="{home}#hortl-{donate_id}">{donate_label}</a>
<a href="/download/hortl-latest.tar.gz">{source_label}</a>
<a href="/impressum.html">Impressum</a>
<a href="/datenschutz.html">{privacy_label}</a>
</footer>
</body>
</html>
"""

LANGS = {
    "de": dict(src="docs/hortl-dokumentation.html", out="index.html", home="/",
               title="hortl – der schlanke Samba-Fileserver für Debian und Raspberry Pi",
               description="Samba-Freigaben, Benutzer, Platten und verschlüsselte Backups "
                           "über Menüs einrichten. Freie Software für Debian, Ubuntu und "
                           "Raspberry Pi OS.",
               url="https://hortl.de/", og_locale="de_DE", og_image="og-hortl-de.png",
               og_alt="hortl: Hauptmenü im Terminal und Installationsbefehl",
               other_href="/en/", other_lang="en", other_label="English",
               license_id="lizenz", license_label="Lizenz &amp; Haftungsausschluss",
               source_label="Quellcode", privacy_label="Datenschutz",
               donate_id="unterstuetzen", donate_label="Unterstützen"),
    "en": dict(src="docs/hortl-documentation.html", out="en/index.html", home="/en/",
               title="hortl – the lean Samba file server for Debian and Raspberry Pi",
               description="Set up Samba shares, users, disks and encrypted backups "
                           "through menus. Free software for Debian, Ubuntu and "
                           "Raspberry Pi OS.",
               url="https://hortl.de/en/", og_locale="en_US", og_image="og-hortl-en.png",
               og_alt="hortl: main menu in the terminal and install command",
               other_href="/", other_lang="de", other_label="Deutsch",
               license_id="license", license_label="License &amp; disclaimer",
               source_label="Source code", privacy_label="Privacy (German)",
               donate_id="donate", donate_label="Donate"),
}


def fragment(path: str) -> str:
    with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
        text = fh.read()
    return re.sub(r"^<!--.*?-->\s*", "", text, flags=re.S)   # Hinweis für WordPress weg


def write(rel: str, data, binary=False) -> None:
    path = os.path.join(OUT, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb" if binary else "w", **({} if binary else
                                                 {"encoding": "utf-8", "newline": "\n"})) as fh:
        fh.write(data)


def archive() -> bytes:
    """tar.gz des committeten Stands (nur Installationsdateien), Ordner hortl-<version>/."""
    raw = subprocess.run(["git", "archive", "--format=tar", f"--prefix=hortl-{__version__}/",
                          "HEAD", *ARCHIVE_FILES], cwd=ROOT, check=True,
                         capture_output=True).stdout
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(raw)
    data = buf.getvalue()
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:   # Plausibilität
        names = tar.getnames()
    assert f"hortl-{__version__}/install.sh" in names, names[:5]
    return data


def main() -> int:
    dirty = subprocess.run(["git", "status", "--porcelain", "--", *ARCHIVE_FILES], cwd=ROOT,
                           capture_output=True, text=True).stdout.strip()
    if dirty:
        print("Nicht committete Änderungen an Installationsdateien - bitte erst committen:\n"
              + dirty)
        return 1
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    for lang, cfg in LANGS.items():
        write(cfg["out"], PAGE.format(lang=lang, body=fragment(cfg["src"]),
                                      version=__version__, **{k: v for k, v in cfg.items()
                                                              if k not in ("src", "out")}))
    with open(os.path.join(ROOT, "get.sh"), encoding="utf-8") as fh:
        installer = fh.read()
    write("install", installer)
    write("get.sh", installer)
    data = archive()
    write("download/hortl-latest.tar.gz", data, binary=True)
    write(f"download/hortl-v{__version__}.tar.gz", data, binary=True)
    img = os.path.join(ROOT, "docs", "img")
    if os.path.isdir(img):
        os.makedirs(os.path.join(OUT, "img"), exist_ok=True)
        for name in os.listdir(img):
            shutil.copy(os.path.join(img, name), os.path.join(OUT, "img", name))
    site = os.path.join(ROOT, "site")
    if os.path.isdir(site):
        for name in os.listdir(site):
            shutil.copy(os.path.join(site, name), os.path.join(OUT, name))
    write(".htaccess",
          "AddDefaultCharset utf-8\n"
          "<Files \"install\">\n  ForceType text/plain\n</Files>\n"
          "AddType text/plain .sh\n"
          "AddType image/svg+xml .svg\n"
          "AddType image/x-icon .ico\n"
          # Browser duerfen speichern, muessen aber nachfragen, ob es etwas Neues gibt.
          "<IfModule mod_headers.c>\n"
          "  <FilesMatch \"\\.(html|svg|png|ico)$\">\n"
          "    Header set Cache-Control \"no-cache\"\n"
          "  </FilesMatch>\n"
          "</IfModule>\n"
          "Options -Indexes\n")
    write("robots.txt", "User-agent: *\nAllow: /\nSitemap: https://hortl.de/sitemap.xml\n")
    write("sitemap.xml",
          '<?xml version="1.0" encoding="UTF-8"?>\n'
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
          'xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
          + "".join(f'  <url><loc>{u}</loc>'
                    '<xhtml:link rel="alternate" hreflang="de" href="https://hortl.de/"/>'
                    '<xhtml:link rel="alternate" hreflang="en" href="https://hortl.de/en/"/>'
                    '</url>\n' for u in ("https://hortl.de/", "https://hortl.de/en/"))
          + "</urlset>\n")
    for folder, _dirs, files in os.walk(OUT):
        for name in sorted(files):
            path = os.path.join(folder, name)
            print(f"{os.path.relpath(path, OUT):40} {os.path.getsize(path):>8} B")
    return 0


if __name__ == "__main__":
    sys.exit(main())
