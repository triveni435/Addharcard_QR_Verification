"""
secure_qr_decoder.py (updated to avoid returning raw bytes directly)

This implements:
 - decrypt_secure_qr_v1(numeric_string, cert_path)
 - decrypt_secure_qr_v2(numeric_string, cert_path)

All binary blobs returned are Base64-encoded strings to be JSON-safe:
 - photo_b64
 - signature_b64
 - raw_decompressed_b64
"""

import zlib
import gzip
import binascii
import io
import base64
from typing import Dict, Any
import os

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import load_pem_public_key, load_der_public_key
from cryptography.x509 import load_pem_x509_certificate, load_der_x509_certificate

# ---------- Helpers ----------

def _int_to_bytes_from_base10_str(s: str) -> bytes:
    try:
        n = int(s, 10)
    except Exception as e:
        raise ValueError(f"invalid base10 string: {e}")

    if n == 0:
        return b'\x00'
    length = (n.bit_length() + 7) // 8
    return n.to_bytes(length, 'big')


def _try_decompress_all(b: bytes) -> Dict[str, Any]:
    errors = {}
    try:
        out = zlib.decompress(b)
        return {"ok": True, "method": "zlib", "data": out}
    except Exception as e:
        errors["zlib"] = str(e)

    try:
        out = zlib.decompress(b, -zlib.MAX_WBITS)
        return {"ok": True, "method": "deflate_raw", "data": out}
    except Exception as e:
        errors["deflate_raw"] = str(e)

    try:
        out = gzip.decompress(b)
        return {"ok": True, "method": "gzip", "data": out}
    except Exception as e:
        errors["gzip"] = str(e)

    return {"ok": False, "errors": errors}


def _load_public_key_from_cert(cert_path: str):
    if not os.path.exists(cert_path):
        raise FileNotFoundError(f"cert not found: {cert_path}")

    raw = open(cert_path, "rb").read()
    # try PEM certificate
    try:
        cert = load_pem_x509_certificate(raw)
        return cert.public_key()
    except Exception:
        pass
    # try DER certificate
    try:
        cert = load_der_x509_certificate(raw)
        return cert.public_key()
    except Exception:
        pass
    # try public key PEM/DER directly
    try:
        return load_pem_public_key(raw)
    except Exception:
        pass
    try:
        return load_der_public_key(raw)
    except Exception:
        pass

    raise ValueError("Could not load public key from cert_path (unsupported format)")


def _b64_or_none(b: bytes):
    if b is None:
        return None
    return base64.b64encode(b).decode("ascii")


# ---------- Public API ----------

def decrypt_secure_qr_v1(numeric_string: str, cert_path: str) -> Dict[str, Any]:
    try:
        raw_bytes = _int_to_bytes_from_base10_str(numeric_string)
    except Exception as e:
        return {"success": False, "error": f"base10->bytes failed: {e}"}

    decompr = _try_decompress_all(raw_bytes)
    if not decompr["ok"]:
        return {"success": False, "error": "Decompression failed: payload is not zlib-compressed with tried headers.", "debug": decompr.get("errors")}

    data = decompr["data"]
    try:
        sig = data[-256:]
        signed_part = data[:-256]
        parts = signed_part.split(b'\xFF')
        text_fields = [p.decode("iso-8859-1", errors="ignore") for p in parts]
        last4 = None
        for t in text_fields:
            tstripped = "".join(filter(str.isdigit, t))
            if len(tstripped) >= 4:
                last4 = tstripped[-4:]
                break

        signature_valid = False
        try:
            pub = _load_public_key_from_cert(cert_path)
            pub.verify(
                sig,
                signed_part,
                padding.PKCS1v15(),
                hashes.SHA256()
            )
            signature_valid = True
        except Exception:
            signature_valid = False

        # Return bytes as base64 strings to be JSON-safe
        return {"success": True, "data": {
            "aadhaar_last_4": last4,
            "reference_id": text_fields[0] if len(text_fields)>0 else None,
            "text_fields": text_fields,
            "photo_b64": None,
            "signature_b64": _b64_or_none(sig),
            "raw_decompressed_b64": _b64_or_none(data)
        }, "signature_valid": signature_valid}
    except Exception as e:
        return {"success": False, "error": f"parse failed: {e}", "debug": str(e)}


def decrypt_secure_qr_v2(numeric_string: str, cert_path: str) -> Dict[str, Any]:
    debug = {}
    try:
        raw_bytes = _int_to_bytes_from_base10_str(numeric_string)
        debug["raw_bytes_len"] = len(raw_bytes)
    except Exception as e:
        return {"success": False, "error": f"base10->bytes failed: {e}", "debug": debug}

    decompr = _try_decompress_all(raw_bytes)
    debug["decompress_attempts"] = decompr
    if not decompr["ok"]:
        return {"success": False, "error": "Decompression failed (tried zlib/deflate_raw/gzip).", "debug": decompr.get("errors")}

    data = decompr["data"]
    debug["decompressed_len"] = len(data)
    debug["decompress_method"] = decompr.get("method")

    if len(data) < 256:
        return {"success": False, "error": "Decompressed payload too short to contain 256-byte signature.", "debug": debug}

    signature = data[-256:]
    signed_part = data[:-256]

    try:
        parts = signed_part.split(b'\xFF')
        text_fields = [p.decode("iso-8859-1", errors="ignore") for p in parts]
    except Exception:
        try:
            text_fields = signed_part.decode("utf-8", errors="ignore").split('\xff')
        except Exception:
            text_fields = []

    photo_bytes = None
    photo_offset = None
    idx_jpeg = signed_part.rfind(b'\xff\xd8')
    if idx_jpeg != -1:
        photo_offset = idx_jpeg
    else:
        try:
            idx_jp2 = signed_part.rfind(b'jP  ')
            if idx_jp2 != -1:
                photo_offset = idx_jp2
            else:
                idx_jp2b = signed_part.rfind(b'jp2')
                if idx_jp2b != -1:
                    photo_offset = idx_jp2b
        except Exception:
            photo_offset = None

    if photo_offset is not None:
        photo_bytes = signed_part[photo_offset:]
        cum = 0
        new_texts = []
        for p in parts:
            cum += len(p) + 1
            if cum - 1 <= photo_offset:
                new_texts.append(p.decode("iso-8859-1", errors="ignore"))
            else:
                break
        text_fields = new_texts

    last4 = None
    if text_fields:
        for t in text_fields:
            digits = "".join(filter(str.isdigit, t))
            if len(digits) >= 4:
                last4 = digits[-4:]
                break

    signature_valid = False
    try:
        pub = _load_public_key_from_cert(cert_path)
        pub.verify(
            signature,
            signed_part,
            padding.PKCS1v15(),
            hashes.SHA256()
        )
        signature_valid = True
    except Exception as e:
        debug["signature_verify_error"] = str(e)
        signature_valid = False

    # Convert binary blobs to base64 for safe JSON serialization.
    return {
        "success": True,
        "data": {
            "aadhaar_last_4": last4,
            "reference_id": text_fields[0] if len(text_fields) > 0 else None,
            "text_fields": text_fields,
            "photo_b64": _b64_or_none(photo_bytes),
            "signature_b64": _b64_or_none(signature),
            "raw_decompressed_b64": _b64_or_none(data)
        },
        "signature_valid": signature_valid,
        "debug": debug
    }
