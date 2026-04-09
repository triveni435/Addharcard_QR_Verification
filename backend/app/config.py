import pytesseract

class Settings:
    OCR_ENGINE = "tesseract"
    TESSERACT_PATH = r"C:\Program Files\Tesseract-OCR\tesseract.exe"   # <--- Add this
    QR_DECODER = "pyzbar"
    UIDAI_CERT_PATH = "app/certs/uidai_pub.pem"


settings = Settings()

# Apply the Tesseract path globally
pytesseract.pytesseract.tesseract_cmd = settings.TESSERACT_PATH
