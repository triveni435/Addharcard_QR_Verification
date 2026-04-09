# app/routes/upload.py
from typing import Any, Dict
from fastapi import APIRouter, UploadFile, File, HTTPException, status
from fastapi.responses import JSONResponse

# QR decode service for back side
from app.services.qr_service import extract_qr_data
# OCR service for front side
from app.services.ocr_service import extract_text_from_image

router = APIRouter(tags=["qr"])



def _make_response(result: Dict[str, Any], side: str) -> Dict[str, Any]:
    return {"side": side, "qr_data": result}


@router.post(
    "/front",
    response_class=JSONResponse,
    status_code=status.HTTP_200_OK,
    summary="Upload Aadhaar front image (photo / visible text) and extract OCR fields",
)
async def upload_front(file: UploadFile = File(...)):
    if not file:
        raise HTTPException(status_code=400, detail="No file uploaded")
    try:
        # file.file is a SpooledTemporaryFile - pass to OCR service
        result = extract_text_from_image(file.file)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to OCR front image: {e}")
    return _make_response(result, "front")


@router.post(
    "/back",
    response_class=JSONResponse,
    status_code=status.HTTP_200_OK,
    summary="Upload Aadhaar back image (QR side) and decode the QR",
)
async def upload_back(file: UploadFile = File(...)):
    if not file:
        raise HTTPException(status_code=400, detail="No file uploaded")
    try:
        result = extract_qr_data(file.file)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to decode back image: {e}")
    return _make_response(result, "back")
