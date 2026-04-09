import io
import pytesseract
from PIL import Image, UnidentifiedImageError
import re

# Path to Tesseract
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


def extract_text_from_image(file):
    """
    Wrapper expected by qr_service.
    Returns dict with: parsed, lines, raw_text
    """
    result = extract_front_data(file)
    return {
        "parsed": {
            "name": result.get("name"),
            "dob": result.get("dob"),
            "gender": result.get("gender"),
            "aadhaar_number": result.get("aadhaar_number"),
        },
        "lines": [line.strip() for line in result.get("raw_text", "").splitlines() if line.strip()],
        "raw_text": result.get("raw_text", "")
    }


def extract_front_data(file):
    """ Accepts file path (str) or file-like object (FastAPI UploadFile). """
    # open image
    try:
        if isinstance(file, str):
            image = Image.open(file)
            image_path = file
        else:
            file.seek(0)
            image = Image.open(io.BytesIO(file.read()))
            image_path = getattr(file, "filename", None)
    except UnidentifiedImageError:
        raise ValueError("Provided file is not a valid image")
    except Exception as e:
        raise RuntimeError(f"Failed to open image: {e}")

    # OCR
    try:
        text = pytesseract.image_to_string(image)
    except Exception as e:
        raise RuntimeError(f"OCR failed: {e}")

    name = extract_name(text)
    dob = extract_dob(text)
    gender = extract_gender(text)
    aadhaar = extract_aadhaar(text)

    return {
        "name": name,
        "dob": dob,
        "gender": gender,
        "aadhaar_number": aadhaar,
        "image_path": image_path,
        "raw_text": text
    }


def extract_name(text):
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for line in lines:
        low = line.lower()
        if any(x in low for x in ["dob", "year", "male", "female", "address", "govt", "india", "uidai"]):
            continue
        if re.search(r"\d", line) and len(re.sub(r"\D", "", line)) > 3:
            continue
        return line
    return None


def extract_dob(text):
    match = re.search(r"(\b\d{2}[-/ ]\d{2}[-/ ]\d{4}\b)", text)
    return match.group(1) if match else None


def extract_gender(text):
    low = text.lower()
    if "male" in low:
        return "Male"
    if "female" in low:
        return "Female"
    match = re.search(r"\b([MF])\b", text)
    if match:
        return "Male" if match.group(1) == "M" else "Female"
    return None


def extract_aadhaar(text):
    match = re.search(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b", text)
    if match:
        digits = re.sub(r"\D", "", match.group(0))
        return f"{digits[0:4]} {digits[4:8]} {digits[8:12]}"
    return None
