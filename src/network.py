"""Network discovery helpers for Wi-Fi LAN URLs."""

from __future__ import annotations

import socket


def get_lan_ips() -> list[str]:
    """Return non-loopback IPv4 addresses for this host, best-guess primary first."""
    ips: list[str] = []

    # Primary outbound interface guess (does not send packets).
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            primary = sock.getsockname()[0]
            if primary and not primary.startswith("127."):
                ips.append(primary)
    except OSError:
        pass

    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            addr = info[4][0]
            if addr and not addr.startswith("127.") and addr not in ips:
                ips.append(addr)
    except OSError:
        pass

    return ips
