# backend/app/utils/cert_utils.py
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import serialization

def ensure_pem(cert_path: str) -> str:
    p = Path(cert_path)
    data = p.read_bytes()
    try:
        text = data.decode('utf-8')
        if "-----BEGIN" in text:
            return cert_path
    except Exception:
        pass

    cert = x509.load_der_x509_certificate(data)
    pubkey = cert.public_key()
    pem = pubkey.public_bytes(encoding=serialization.Encoding.PEM,
                              format=serialization.PublicFormat.SubjectPublicKeyInfo)
    pem_path = str(p.with_suffix('.pem'))
    Path(pem_path).write_bytes(pem)
    return pem_path
