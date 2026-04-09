# app/services/qr_service.py
import cv2
import numpy as np
import xml.etree.ElementTree as ET
import os
import time
import subprocess
from typing import Dict, Any, Union, IO

# Optional PIL + pyzbar for extra decoding fallback & image saves
from PIL import Image
try:
    from pyzbar.pyzbar import decode as pyzbar_decode
    HAS_PYZBAR = True
except Exception:
    HAS_PYZBAR = False

# secure decoder that expects the numeric string and returns structured result
from app.services.secure_qr_decoder import decrypt_secure_qr_v1  # existing
try:
    from app.services.secure_qr_decoder import decrypt_secure_qr_v2  # optional
    HAS_DECRYPT_V2 = True
except Exception:
    decrypt_secure_qr_v2 = None
    HAS_DECRYPT_V2 = False

# OCR service for front-side extraction
try:
    from app.services.ocr_service import extract_text_from_image
    HAS_OCR = True
except Exception:
    extract_text_from_image = None
    HAS_OCR = False

# Path to zxing java jar (optional fallback). You can set this to your jar path.
ZXING_JAR_PATH = os.environ.get("ZXING_JAR", "lib/zxing/javase-3.5.1.jar")
# Optional: path to a Java-based UIDAI V2 decoder jar/cli you may provide.
UIDAI_V2_JAR = os.environ.get("UIDAI_V2_JAR", None)


def extract_qr_data(file: Union[str, IO[bytes]]) -> Dict[str, Any]:
    """
    Back-side handler: tries multiple decoding methods; returns:
      - XML parsed if old QR (V1 plain XML)
      - For secure QR: tries v1 decoder, then attempts v2 via available methods
    """
    img = _read_image(file)
    if img is None:
        return {"error": "Image could not be loaded"}

    # Try quick OpenCV decode first
    detector = cv2.QRCodeDetector()
    try:
        data, pts, _ = detector.detectAndDecode(img)
    except Exception:
        data = None
    if data:
        # if xml, parse
        xml_data = _parse_xml_qr(data)
        if xml_data:
            return {"type": "xml", "parsed": xml_data, "raw": data}
        # else treat as secure numeric string (try decode)
        return _decode_secure_from_string(data)

    # OpenCV failed — try more advanced preprocessing (enhanced)
    data = _detect_qr_strong(img)
    if data:
        xml_data = _parse_xml_qr(data)
        if xml_data:
            return {"type": "xml", "parsed": xml_data, "raw": data}
        return _decode_secure_from_string(data)

    # OpenCV fallback failed — try ZXing (Java) if jar available
    saved_path = _save_temp_image(img)  # saves debug original
    zxing_result = _zxing_decode(saved_path)
    if zxing_result:
        xml_data = _parse_xml_qr(zxing_result)
        if xml_data:
            return {"type": "xml", "parsed": xml_data, "raw": zxing_result}
        return _decode_secure_from_string(zxing_result)

    # nothing worked
    return {"error": "QR not detected or unreadable. Try uploading a tight crop of the QR or install ZXing jar for fallback."}


def extract_front_data(file: Union[str, IO[bytes]]) -> Dict[str, Any]:
    """
    Front-side handler: runs OCR to extract name/dob/gender/address/etc.
    Uses app.services.ocr_service.extract_text_from_image if available.
    Returns JSON with parsed fields and raw OCR lines.
    """
    if not HAS_OCR or extract_text_from_image is None:
        return {"error": "OCR service not available. Ensure app.services.ocr_service exists and pytesseract is installed."}
    try:
        # extract_text_from_image accepts file path or file-like object
        ocr_result = extract_text_from_image(file)
        # normalize shape
        parsed = ocr_result.get("parsed", {})
        lines = ocr_result.get("lines", [])
        raw_text = ocr_result.get("raw_text", "")
        return {"type": "front", "parsed": parsed, "lines": lines, "raw_text": raw_text}
    except Exception as e:
        return {"error": f"OCR failed: {e}"}


def _decode_secure_from_string(numeric_string: str) -> Dict[str, Any]:
    """
    Primary secure-QR decode flow:
      1) Try v1 decrypt (your existing function)
      2) If v1 says 'not v1' or fails, try v2 (if available)
      3) If no v2 available, try an external Java-based decoder if configured
      4) Return informative error otherwise
    """
    cert_path = os.environ.get("UIDAI_CERT_PATH", "certs/uidai_public.cer")  # adjust if different

    # 1) Try V1
    try:
        dec = decrypt_secure_qr_v1(numeric_string, cert_path)
    except Exception as e:
        dec = {"success": False, "error": f"v1 decoder exception: {e}"}

    # If v1 succeeded, return normalized output
    if dec.get("success"):
        last4 = _extract_last4_from_decoded(dec)
        return {
            "type": "secure",
            "version_tried": "v1",
            "parsed": {"aadhaar_number": last4},
            "raw": numeric_string,
            "signature_valid": dec.get("signature_valid", None),
            "meta": dec.get("data", {}),
        }

    # 2) Try V2 if we have an implementation (preferred)
    if HAS_DECRYPT_V2:
        try:
            dec2 = decrypt_secure_qr_v2(numeric_string, cert_path)
        except Exception as e:
            dec2 = {"success": False, "error": f"v2 decoder exception: {e}"}

        if dec2.get("success"):
            last4 = _extract_last4_from_decoded(dec2)
            return {
                "type": "secure",
                "version_tried": "v2",
                "parsed": {"aadhaar_number": last4},
                "raw": numeric_string,
                "signature_valid": dec2.get("signature_valid", None),
                "meta": dec2.get("data", {}),
            }

    # 3) Try external Java-based V2 decoder tool (if configured)
    if UIDAI_V2_JAR:
        java_try = _attempt_v2_via_java(numeric_string, UIDAI_V2_JAR)
        if java_try.get("success"):
            last4 = java_try.get("data", {}).get("aadhaar_last_4")
            return {
                "type": "secure",
                "version_tried": "v2-java",
                "parsed": {"aadhaar_number": last4},
                "raw": numeric_string,
                "signature_valid": java_try.get("signature_valid", None),
                "meta": java_try.get("data", {}),
            }
        else:
            # include java tool error for debugging
            return {"type": "secure", "error": "v1 decode failed; attempted v2 via Java tool but failed", "details": java_try}

    # 4) Nothing worked — return helpful guidance
    return {
        "type": "secure",
        "error": "Secure QR decode failed for v1. No v2 decoder available.",
        "hint": (
            "To support V2 secure Aadhaar QR you must implement `decrypt_secure_qr_v2` in "
            "`app.services.secure_qr_decoder` or provide an external UIDAI v2 decoder and set UIDAI_V2_JAR env var. "
            "V2 requires UIDAI certificate, signature verification, and decompression per UIDAI spec."
        ),
        "v1_error": dec.get("error"),
        "raw": numeric_string,
    }


def _extract_last4_from_decoded(dec: Dict[str, Any]):
    """helper to pull last4 from decoder output shapes used previously"""
    data = dec.get("data", {}) or {}
    last4 = data.get("aadhaar_last_4") or data.get("aadhaar_last4") or data.get("uid_last_4")
    # some decoders return full uid; don't return full UID here — keep privacy
    if not last4:
        # try to derive from full uid if present (but mask)
        full = data.get("uid") or data.get("aadhaar_number")
        if full and len(full) >= 4:
            last4 = full[-4:]
    return last4


def _attempt_v2_via_java(numeric_string: str, jar_path: str) -> Dict[str, Any]:
    """
    If you have a Java CLI tool to decode V2 (or a vendor jar), this function runs it.
    Expected: the tool reads numeric_string on stdin or as an arg and prints JSON to stdout.
    You must supply such a jar and set UIDAI_V2_JAR env var to its path.

    Returns dict {"success": bool, "data": {...}} or {"success": False, "error": "..."}
    """
    try:
        if not os.path.exists(jar_path):
            return {"success": False, "error": f"Configured JAR not found: {jar_path}"}

        # try passing numeric_string as argument (safe fallback)
        cmd = ["java", "-jar", jar_path, numeric_string]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
        out = proc.stdout.strip()
        err = proc.stderr.strip()

        if proc.returncode != 0:
            return {"success": False, "error": "java tool failed", "stderr": err, "returncode": proc.returncode}

        # many vendor tools print JSON; try to parse JSON-like output, else return raw
        try:
            import json
            parsed = json.loads(out)
            return {"success": True, "data": parsed}
        except Exception:
            # fallback: return raw output in data
            return {"success": True, "data": {"raw_output": out}}

    except Exception as e:
        return {"success": False, "error": f"exception running java tool: {e}"}


def _read_image(file: Union[str, IO[bytes]]):
    try:
        if isinstance(file, str):
            return cv2.imread(file)

        try:
            file.seek(0)
        except Exception:
            pass

        content = file.read()
        if not content:
            return None
        arr = np.frombuffer(content, np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        return img
    except Exception as e:
        print("IMAGE LOAD ERROR:", e)
        return None


def _parse_xml_qr(text: str):
    if not text or not text.strip().startswith("<"):
        return None
    try:
        root = ET.fromstring(text)
        return {
            "name": root.attrib.get("name"),
            "dob": root.attrib.get("dob"),
            "gender": root.attrib.get("gender"),
            "aadhaar_number": root.attrib.get("uid"),
        }
    except Exception:
        return None


def _detect_qr_strong(img):
    """
    Enhanced detection pipeline:
      - Try default detector
      - Upscale & sharpen
      - Try grayscale+otsu, adaptive
      - Try inversion
      - Try contour-based crop (largest square-ish contour)
      - Try pyzbar fallback (if installed)
    Saves debug images into debug_qr/ for inspection.
    """
    detector = cv2.QRCodeDetector()

    def save_debug(name, mat):
        p = _save_temp_image(mat, suffix=name)
        print("DEBUG SAVE:", p)

    # 0) quick attempt on original (already tried upstream, but re-run here)
    try:
        data, pts, _ = detector.detectAndDecode(img)
        if data:
            return data
    except Exception:
        pass

    # Prepare grayscale and a sharpen kernel
    try:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    except Exception:
        gray = None

    # 1) Upscale + sharpen
    try:
        h, w = img.shape[:2]
        scale_w = min(3000, max(w, 800))
        scale_h = min(3000, max(h, 800))
        big = cv2.resize(img, (scale_w, scale_h), interpolation=cv2.INTER_CUBIC)
        # simple unsharp mask
        gaussian = cv2.GaussianBlur(big, (0, 0), sigmaX=3)
        sharp = cv2.addWeighted(big, 1.5, gaussian, -0.5, 0)
        save_debug("upscaled_sharp.png", sharp)
        data, pts, _ = detector.detectAndDecode(sharp)
        if data:
            return data
    except Exception:
        pass

    # 2) Otsu threshold on grayscale
    if gray is not None:
        try:
            _, otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            save_debug("otsu.png", otsu)
            data, pts, _ = detector.detectAndDecode(otsu)
            if data:
                return data
        except Exception:
            pass

    # 3) Adaptive threshold
    if gray is not None:
        try:
            th = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                       cv2.THRESH_BINARY, 45, 8)
            save_debug("adaptive.png", th)
            data, pts, _ = detector.detectAndDecode(th)
            if data:
                return data
        except Exception:
            pass

    # 4) Try inversion (white-on-black QR)
    try:
        if gray is not None:
            inv = cv2.bitwise_not(gray)
            save_debug("inverted.png", inv)
            data, pts, _ = detector.detectAndDecode(inv)
            if data:
                return data
    except Exception:
        pass

    # 5) Contour-based cropping: find largest approx-square contour and try decode on cropped region
    try:
        if gray is None:
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edged = cv2.Canny(blurred, 50, 200)
        contours, _ = cv2.findContours(edged.copy(), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        contours = sorted(contours, key=cv2.contourArea, reverse=True)[:10]
        for cnt in contours:
            peri = cv2.arcLength(cnt, True)
            approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)
            if len(approx) >= 4:
                # bounding rect
                x, y, w, h = cv2.boundingRect(approx)
                # require roughly square-ish area and reasonable size
                if w > 50 and h > 50 and 0.4 <= float(w) / (h + 1e-6) <= 2.5:
                    crop = img[y:y + h, x:x + w]
                    save_debug(f"crop_{x}_{y}_{w}_{h}.png", crop)
                    data, pts, _ = detector.detectAndDecode(crop)
                    if data:
                        return data
                    # also try preprocessed crop
                    try:
                        cg = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
                        _, cotsu = cv2.threshold(cg, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
                        data, pts, _ = detector.detectAndDecode(cotsu)
                        if data:
                            return data
                    except Exception:
                        pass
    except Exception as e:
        print("Contour crop error:", e)

    # 6) pyzbar fallback (if installed)
    if HAS_PYZBAR:
        try:
            pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
            decs = pyzbar_decode(pil)
            if decs:
                # return first decoded data string
                d0 = decs[0].data.decode("utf-8", errors="ignore")
                print("pyzbar decoded:", d0[:200])
                return d0
        except Exception as e:
            print("pyzbar error:", e)

    # nothing found
    return None


def _save_temp_image(img, suffix=None):
    """
    Save a debug image to debug_qr/ and return its path.
    Accepts OpenCV ndarray or PIL Image.
    """
    ts = int(time.time() * 1000)
    name = f"zxing_input_{ts}"
    if suffix:
        # sanitize suffix
        name = f"{name}_{suffix}"
    path = os.path.join(os.getcwd(), "debug_qr", f"{name}.png")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        # if input is a PIL Image
        if isinstance(img, Image.Image):
            img.save(path)
        else:
            # allow saving of grayscale images by converting channels if needed
            cv2.imwrite(path, img)
    except Exception as e:
        print("failed to save debug image:", e)
    return path


def _zxing_decode(image_path: str) -> Union[str, None]:
    """
    Call ZXing Java command-line runner as fallback.
    Requires Java and the ZXing javase jar.
    Example command to download jar:
      - download https://repo1.maven.org/maven2/com/google/zxing/javase/3.5.1/javase-3.5.1.jar
      - set env: export ZXING_JAR=/full/path/to/javase-3.5.1.jar

    This function runs:
      java -cp <ZXING_JAR> com.google.zxing.client.j2se.CommandLineRunner <image_path>
    and parses the output for decoded text.
    """
    jar = ZXING_JAR_PATH
    if not os.path.exists(jar):
        # try env absolute path
        jar_env = os.environ.get("ZXING_JAR")
        if jar_env and os.path.exists(jar_env):
            jar = jar_env
        else:
            print("ZXING JAR not found at", jar)
            return None

    cmd = ["java", "-cp", jar, "com.google.zxing.client.j2se.CommandLineRunner", image_path]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        out = proc.stdout.strip()
        err = proc.stderr.strip()
        if err:
            print("ZXING STDERR:", err)
        if out:
            lines = [l.strip() for l in out.splitlines() if l.strip()]
            candidate = max(lines, key=len) if lines else None
            print("ZXING OUT candidate:", candidate and candidate[:200])
            return candidate
        return None
    except Exception as e:
        print("ZXING CALL FAILED:", e)
        return None
