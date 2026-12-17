# SPDX-License-Identifier: GPL-3.0-or-later
"""Lizenz, Haftungsausschluss und Info-Seite."""
from __future__ import annotations

from . import __version__
from .banner import APP_NAME
from .i18n import _

WEBSITE = "https://hortl.de"
LICENSE = "GPL-3.0-or-later"
# Bei inhaltlicher Änderung des Haftungsausschlusses erhöhen: dann muss er
# beim nächsten Start erneut bestätigt werden.
TERMS_VERSION = "1"

DISCLAIMER = _(
    "hortl ist freie Software unter der GNU General Public License,\n"
    "Version 3 oder neuer (GPL-3.0-or-later).\n"
    "\n"
    "Die Software wird OHNE JEDE GEWÄHRLEISTUNG bereitgestellt, auch ohne\n"
    "die Gewährleistung der Marktreife oder der Eignung für einen\n"
    "bestimmten Zweck. Die Nutzung erfolgt auf eigene Verantwortung.\n"
    "\n"
    "hortl ändert Systemdateien (smb.conf, /etc/fstab, Benutzerkonten),\n"
    "formatiert auf Wunsch Datenträger und richtet Datensicherungen ein.\n"
    "Fehler - in hortl, im System oder bei der Bedienung - können zu\n"
    "Datenverlust führen. Deshalb:\n"
    "\n"
    " - Sichere deine Daten, bevor du Platten einbindest oder formatierst.\n"
    " - Prüfe regelmäßig, ob sich deine Sicherungen wiederherstellen lassen.\n"
    " - Bewahre die Schlüssel der Sicherungen getrennt vom Server auf."
)


def terms_text() -> str:
    return (_("Haftungsausschluss") + "\n\n" + DISCLAIMER + "\n\n"
            + _("Mit 'Akzeptieren' bestätigst du, dass du diese Bedingungen\n"
                "gelesen hast und hortl auf eigene Verantwortung nutzt."))


def about_text() -> str:
    return (f"{APP_NAME} {__version__}\n"
            + _("Samba-Fileserver für Debian im Stil von raspi-config") + "\n"
            + WEBSITE + "\n\n"
            + _("Lizenz: {license}  (Copyright © die hortl-Autoren)").format(license=LICENSE)
            + "\n\n" + DISCLAIMER + "\n\n"
            + _("Den vollständigen Lizenztext findest du in der Datei LICENSE\n"
                "des Projekts und unter https://www.gnu.org/licenses/gpl-3.0.html"))


def ask_terms(ui) -> bool:
    """Haftungsausschluss zeigen; True = akzeptiert."""
    return ui.yesno(terms_text(), yes=_("Akzeptieren"), no=_("Beenden"),
                    default_no=False, title=_("Haftungsausschluss"))
