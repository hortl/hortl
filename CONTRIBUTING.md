# Contributing to hortl

Thanks for your interest in hortl! Every contribution helps, big or small.
*Deutsch weiter unten.*

## Ways to help

- **Try it and tell us.** Install hortl on your Raspberry Pi or Debian box and share
  how it went in [Discussions](https://github.com/hortl/hortl/discussions), even if it just worked.
- **Report bugs** via [Issues](https://github.com/hortl/hortl/issues/new/choose).
  Please include `hortl --version`, your OS (`cat /etc/os-release`) and the hardware.
- **Suggest ideas** in [Discussions → Ideas](https://github.com/hortl/hortl/discussions/categories/ideas)
  before opening a feature request, so we can talk about it first.
- **Translate** hortl into your language (see below).
- **Improve the docs**: README, help texts, the website in `docs/`.
- **Write code**: look for issues labelled
  [`good first issue`](https://github.com/hortl/hortl/labels/good%20first%20issue) or
  [`help wanted`](https://github.com/hortl/hortl/labels/help%20wanted).

Issues and discussions are welcome in **English or German**.

## Development

hortl uses only the Python 3 standard library and `whiptail`. No build step is needed.

```sh
git clone https://github.com/hortl/hortl.git
cd hortl
python3 -m unittest discover -s tests -v   # runs without root, also on Windows
python3 -m hortl --dry-run                 # try the menus without root, nothing is changed
```

`--dry-run` writes everything into a temporary directory instead of `/etc`.

### Pull requests

1. Fork the repository and create a branch from `main`.
2. Keep changes focused: one topic per pull request.
3. Add or adjust tests in `tests/` and make sure all tests pass.
4. New or changed user-facing texts: wrap them in `_("...")` and run
   `python tools/i18n.py update` and `python tools/i18n.py check`.
5. Describe *what* and *why* in the pull request. Screenshots of menus help.

No external dependencies please: hortl must stay installable on a fresh Raspberry Pi OS Lite.

### Translations

Source texts are German. Translations live in `hortl/locale/<lang>.po`,
help texts in `hortl/help_<lang>.py`.

```sh
python tools/i18n.py new fr      # start a new language
python tools/i18n.py update      # pull new texts into all .po files
python tools/i18n.py check       # completeness and placeholders
```

## License

By contributing you agree that your contribution is licensed under the
[GPL-3.0-or-later](LICENSE), like the rest of hortl.

## Code of conduct

Please be friendly and respectful. See [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

---

# Mitmachen bei hortl (Deutsch)

Danke für dein Interesse! Jeder Beitrag hilft.

- **Ausprobieren und berichten:** Erzähl in den
  [Discussions](https://github.com/hortl/hortl/discussions), wie es auf deinem System lief.
- **Fehler melden** über [Issues](https://github.com/hortl/hortl/issues/new/choose),
  bitte mit `hortl --version`, Betriebssystem (`cat /etc/os-release`) und Hardware.
- **Ideen** zuerst in den Discussions vorstellen.
- **Übersetzen, Doku verbessern, Code beitragen**: Issues mit dem Label
  `good first issue` sind ein guter Einstieg.

Deutsch und Englisch sind gleichermaßen willkommen. Entwicklung, Tests und Übersetzung
funktionieren wie oben beschrieben. Beiträge stehen unter der GPL-3.0-or-later.
