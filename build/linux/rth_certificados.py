"""Roda antes do programa, no pacote para Linux: acha os certificados de internet do sistema.

O Python que vai no pacote procura os certificados no lugar usado pelo Ubuntu. Fedora, openSUSE e
outros os guardam em outra pasta, e sem eles a consulta ao aulete.com.br falharia.
"""
import os
import ssl

LUGARES = (
    "/etc/ssl/certs/ca-certificates.crt",                 # Debian, Ubuntu, Mint, Arch
    "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",  # Fedora, RHEL
    "/etc/pki/tls/certs/ca-bundle.crt",                   # Fedora e RHEL mais antigos
    "/var/lib/ca-certificates/ca-bundle.pem",             # openSUSE
    "/etc/ssl/cert.pem",                                  # Alpine e outros
)

if not os.environ.get("SSL_CERT_FILE") and not os.environ.get("SSL_CERT_DIR"):
    if ssl.get_default_verify_paths().cafile is None:
        achado = next((c for c in LUGARES if os.path.isfile(c)), None)
        if achado:
            os.environ["SSL_CERT_FILE"] = achado
