"""Бэкенды AntivirusBackend ABC."""

from src.backend.infrastructure.antivirus.backends.clamav_tcp import ClamAVTcpBackend
from src.backend.infrastructure.antivirus.backends.clamav_unix import ClamAVUnixBackend
from src.backend.infrastructure.antivirus.backends.http import HttpAntivirusBackend

__all__ = ("ClamAVTcpBackend", "ClamAVUnixBackend", "HttpAntivirusBackend")
