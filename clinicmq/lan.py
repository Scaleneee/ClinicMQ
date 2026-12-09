"""Links that a phone on the same Wi-Fi can open (used for QR codes and email links).

A page opened as localhost would put "localhost" in its QR code, which means the
phone itself. So when the page was opened on this computer, the QR code uses the
computer's Wi-Fi IPv4 address instead.
"""

import socket

LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]"}


def lan_ip():
    """This computer's IPv4 address on the current network, or None if offline.

    Connecting a UDP socket sends nothing; it only asks Windows which network
    card it would use, and that card's address is the one the phone can reach.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
    except OSError:
        return None
    return None if ip.startswith("127.") else ip


def phone_host(request):
    """The page's host[:port], with localhost swapped for the Wi-Fi address.

    127.0.0.1:8000 -> 172.20.10.2:8000; any other host is returned unchanged.
    """
    from django.http.request import split_domain_port  # here, not at the top: settings.py imports this file

    current = request.get_host()
    host, port = split_domain_port(current)
    ip = lan_ip()
    if host in LOCAL_HOSTS and ip:
        return f"{ip}:{port}" if port else ip
    return current


def phone_url(request, path):
    """Absolute URL for a QR code, with localhost swapped for the Wi-Fi address."""
    return request.build_absolute_uri(path).replace(request.get_host(), phone_host(request), 1)
