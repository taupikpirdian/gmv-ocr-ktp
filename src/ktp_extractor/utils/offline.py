"""No application HTTP clients are allowed during OCR; provisioning is separate."""
import os
import sys

_installed = False

def install_offline_guard():
    global _installed
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
    if _installed:
        return
    def deny_network(event, args):
        if event in {"socket.connect", "socket.getaddrinfo"}:
            raise PermissionError("network_disabled_during_ocr")
    sys.addaudithook(deny_network)
    _installed = True
