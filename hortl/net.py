# SPDX-License-Identifier: GPL-3.0-or-later
"""Netzwerk-Hilfen (ohne Seiteneffekte, testbar)."""
from __future__ import annotations

import ipaddress

LINK_LOCAL_V6 = "fe80::/10"


def home_networks(addresses: list) -> list:
    """Leitet aus den Adressen des Servers die erlaubten Heimnetze ab.

    IPv4: das jeweilige Subnetz (z. B. 192.168.178.0/24).
    IPv6: Link-Local (fe80::/10) und private ULA-Netze (fd00::/8). Öffentliche
    IPv6-Präfixe werden bewusst nicht übernommen, weil Provider sie wechseln.
    """
    nets = []
    for _iface, cidr in addresses:
        try:
            iface = ipaddress.ip_interface(cidr)
        except ValueError:
            continue
        if iface.version == 4:
            if not iface.is_loopback:
                nets.append(str(iface.network))
        elif iface.is_link_local:
            nets.append(LINK_LOCAL_V6)
        elif iface.ip in ipaddress.ip_network("fc00::/7"):
            nets.append(str(iface.network))
    return list(dict.fromkeys(nets))  # Reihenfolge behalten, doppelte raus


def interface_names(addresses: list) -> list:
    return list(dict.fromkeys(iface for iface, _ in addresses))
