# app/routes/verify.py
import os
import re
import tempfile
import shutil
from typing import Dict, Any, Optional

from fastapi import APIRouter, UploadFile, File, HTTPException, status, Query

from app.models.results import VerificationResult
from app.services.tamper_detection import detect_tampering
from app.services.ocr_service import extract_text_from_image
from app.services.qr_service import extract_qr_data

router = APIRouter(tags=["verify"])


# -------------------------
# Helper utilities (same as before)
# -------------------------
def _save_upload_to_temp(upload: UploadFile) -> str:
    suffix = (os.path.splitext(upload.filename)[1] or ".jpg")
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    try:
        upload.file.seek(0)
        shutil.copyfileobj(upload.file, tmp)
    finally:
        tmp.flush()
        tmp.close()
    return tmp.name


def _norm_str(s: Optional[str]) -> Optional[str]:
    if s is None:
        return None
    out = " ".join(str(s).strip().split())
    out = out.replace("\n", " ").replace("\r", " ")
    out = out.lower()
    out = re.sub(r"[^\w\s]", "", out)
    out = out.strip()
    return out or None


def _address_from_xml_attrs(parsed: Dict[str, Any]) -> Optional[str]:
    if not parsed or not isinstance(parsed, dict):
        return None
    addr_keys = [
        "house", "loc", "street", "lm", "vtc", "po", "dist", "subdist", "state", "pc", "pin", "taluka", "district"
    ]
    parts = []
    for k in addr_keys:
        v = parsed.get(k) or parsed.get(k.upper())
        if v:
            parts.append(str(v).strip())
    if not parts:
        for k, v in parsed.items():
            if k.lower() in ("name", "dob", "gender", "uid", "aadhaar_number"):
                continue
            if v:
                parts.append(str(v).strip())
    if not parts:
        return None
    return ", ".join(parts)


def _address_from_ocr_lines(lines: Optional[list]) -> Optional[str]:
    if not lines or not isinstance(lines, list):
        return None
    clean_lines = [ln.strip() for ln in lines if ln and isinstance(ln, str)]
    if not clean_lines:
        return None
    clean_lines = [ln for ln in clean_lines if len(ln.strip()) > 2]
    pin_idx = None
    for i, ln in enumerate(clean_lines):
        if re.search(r"\b\d{6}\b", ln):
            pin_idx = i
            break
    if pin_idx is not None:
        start = max(0, pin_idx - 3)
        snippet = clean_lines[start: pin_idx + 1]
        return ", ".join(snippet)
    filtered = []
    for ln in clean_lines:
        low = ln.lower()
        if any(tok in low for tok in ("govt", "india", "aadhaar", "unique identification", "uidai", "male", "female", "dob", "dob:")):
            continue
        digit_ratio = sum(c.isdigit() for c in ln) / max(1, len(ln))
        if digit_ratio > 0.6:
            continue
        filtered.append(ln)
    if not filtered:
        snippet = clean_lines[-3:]
        return ", ".join(snippet)
    snippet = filtered[-3:]
    return ", ".join(snippet)


# -------------------------
# Compare only name, dob, address
# -------------------------
def _compare_fields(front: Dict[str, Any], qr: Dict[str, Any]) -> Dict[str, Any]:
    mismatches = {}

    f_name = front.get("name")
    f_dob = front.get("dob")
    f_lines = front.get("lines") or []
    f_address = front.get("address") or _address_from_ocr_lines(f_lines)

    qr_parsed = qr.get("parsed") if isinstance(qr, dict) else None
    if qr_parsed is None and isinstance(qr, dict):
        qr_parsed = qr

    q_name = None
    q_dob = None
    q_address = None

    if qr_parsed:
        q_name = qr_parsed.get("name")
        q_dob = qr_parsed.get("dob") or qr_parsed.get("dateofbirth")
        q_address = _address_from_xml_attrs(qr_parsed)

    if q_name is not None:
        if _norm_str(f_name) != _norm_str(q_name):
            mismatches["name"] = {"front": f_name, "qr": q_name}

    if q_dob is not None:
        if _norm_str(f_dob) != _norm_str(q_dob):
            mismatches["dob"] = {"front": f_dob, "qr": q_dob}

    if q_address is not None:
        if _norm_str(f_address) != _norm_str(q_address):
            mismatches["address"] = {"front": f_address, "qr": q_address}

    return mismatches


# -------------------------
# Existing endpoint: compare already-parsed dicts (now tamper advisory by default)
# -------------------------
@router.post("/")
def verify_data(front: dict, qr: dict, use_tamper: bool = Query(False, description="If true, include tamper result in final decision")):
    mismatches = _compare_fields(front, qr)

    tamper_score = None
    try:
        tamper_score = detect_tampering(front.get("image_path"))
    except Exception:
        tamper_score = None

    tamper_failed = False
    if tamper_score is not None:
        try:
            tamper_failed = float(tamper_score) < 0.75
        except Exception:
            tamper_failed = False

    # DECISION: by default, tamper is advisory. Only fail on tamper if use_tamper=True.
    is_fake = len(mismatches) > 0 or (tamper_failed and use_tamper)

    result = VerificationResult(
        is_fake=is_fake,
        mismatches=mismatches,
        tamper_score=tamper_score
    )
    return result


# -------------------------
# New: single-request upload endpoint (tamper advisory by default)
# -------------------------
@router.post("/verify-upload", response_model=VerificationResult, status_code=status.HTTP_200_OK,
             summary="Upload front+back images in single request and get verification result")
async def verify_upload(
    front: UploadFile = File(...),
    back: UploadFile = File(...),
    use_tamper: bool = Query(False, description="If true, include tamper result in final decision (default false)"),
):
    front_path = None
    back_path = None
    try:
        front_path = _save_upload_to_temp(front)
        back_path = _save_upload_to_temp(back)

        # OCR front
        try:
            front_result = extract_text_from_image(front_path)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to OCR front image: {e}")

        parsed_front = front_result.get("parsed", {}) if isinstance(front_result, dict) else {}
        parsed_front["lines"] = front_result.get("lines", [])
        parsed_front["image_path"] = front_path

        # QR decode
        try:
            back_result = extract_qr_data(back_path)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to decode back image: {e}")

        if not back_result:
            raise HTTPException(status_code=400, detail="QR decode returned no result")
        if back_result.get("error"):
            raise HTTPException(status_code=400, detail=f"QR decode error: {back_result.get('error')}")

        # Prepare qr_parsed_obj for comparison
        qr_parsed_obj = {}
        if back_result.get("type") == "xml":
            qr_parsed_obj = back_result.get("parsed", {}) or {}
        elif back_result.get("type") == "secure":
            qr_parsed_obj = back_result.get("parsed", {}) or {}
        else:
            qr_parsed_obj = back_result.get("parsed", {}) or {}

        # Compare fields
        mismatches = _compare_fields(parsed_front, qr_parsed_obj)

        # Tamper detection
        tamper_score = None
        try:
            tamper_score = detect_tampering(front_path)
        except Exception:
            tamper_score = None

        tamper_failed = False
        if tamper_score is not None:
            try:
                tamper_failed = float(tamper_score) < 0.75
            except Exception:
                tamper_failed = False

        # DECISION: by default tamper is advisory; only affect decision if use_tamper=True
        is_fake = len(mismatches) > 0 or (tamper_failed and use_tamper)

        result = VerificationResult(
            is_fake=is_fake,
            mismatches=mismatches,
            tamper_score=tamper_score
        )
        return result

    finally:
        try:
            if front_path and os.path.exists(front_path):
                os.remove(front_path)
        except Exception:
            pass
        try:
            if back_path and os.path.exists(back_path):
                os.remove(back_path)
        except Exception:
            pass
