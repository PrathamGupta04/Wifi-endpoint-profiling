"""Unit tests for the DHCP fingerprint rules:  python -m pytest test_fingerprint_rules.py -q"""
import pytest

from fingerprint import fingerprint

CASES = [
    ("anonymous", "android-dhcp-17", "Smartphone (probable)"),
    ("Kakul-s-Tab-S6-Lite", "android-dhcp-14", "Tablet (probable)"),
    ("Prathams-iPad", "", "Tablet (probable)"),
    ("iPhone", "", "Smartphone (probable)"),
    ("DESKTOP-DK1TN55", "MSFT 5.0", "Laptop/PC (probable)"),
    ("Pratham-MacBook-Air", "", "Laptop/PC (probable)"),
    ("Riyas-MBP", "", "Laptop/PC (probable)"),
    ("HP3C2AF4", "", "Printer (probable)"),
    ("NPI1A2B3C", "", "Printer (probable)"),
    ("EPSON1234AB", "", "Printer (probable)"),
    ("BRN30055C1A2B3C", "", "Printer (probable)"),
    ("anything", "Canon IJ", "Printer (probable)"),
    ("LGwebOSTV", "", "Smart TV / streaming (probable)"),
    ("MiBOX4", "android-dhcp-9", "Smart TV / streaming (probable)"),
    ("Living-Room-TV", "", "Smart TV / streaming (probable)"),
    ("Chromecast", "", "Smart TV / streaming (probable)"),
    ("amazon-1a2b3c4d5", "", "Smart speaker / IoT (probable)"),
    ("Google-Home-Mini", "", "Smart speaker / IoT (probable)"),
    ("PS5-123", "", "Game console (probable)"),
    ("XboxOne", "", "Game console (probable)"),
    ("", "udhcp 1.30.1", "IoT / embedded device (probable)"),
    ("raspberrypi", "dhcpcd-9.4.1", "Linux / IoT device (probable)"),
    ("", "", "Unknown device"),
    # words that must NOT trigger a rule
    ("Table-Lamp", "", "Unknown device"),
    ("stv-reader", "", "Unknown device"),
    ("hpdesk", "", "Unknown device"),
]


@pytest.mark.parametrize("hostname,vendor,expected", CASES)
def test_rules(hostname, vendor, expected):
    assert fingerprint(hostname, vendor)[0] == expected