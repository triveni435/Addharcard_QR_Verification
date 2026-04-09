# main.py
import os
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.routes.upload import router as upload_router
from app.routes.verify import router as verify_router

LOG = logging.getLogger("uvicorn.error")

app = FastAPI(
    title="Aadhaar Fraud Detection API",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    description="API for Aadhaar front/back upload, OCR, QR decode and verification"
)

# CORS - permissive for local development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],    # restrict in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount debug folder so you can open saved debug images from qr_service/_save_temp_image
debug_dir = os.path.join(os.getcwd(), "debug_qr")
if not os.path.exists(debug_dir):
    try:
        os.makedirs(debug_dir, exist_ok=True)
    except Exception as e:
        LOG.warning("Could not create debug_qr folder: %s", e)

# Expose debug images at /debug_qr/<filename> only in dev environments
# Remove this in production if you don't want files served.
app.mount("/debug_qr", StaticFiles(directory=debug_dir), name="debug_qr")

@app.on_event("startup")
async def startup_event():
    LOG.info("Starting Aadhaar Fraud Detection API")
    LOG.info("Debug QR folder: %s", debug_dir)

@app.on_event("shutdown")
async def shutdown_event():
    LOG.info("Shutting down Aadhaar Fraud Detection API")

@app.get("/")
def read_root():
    return {"message": "Aadhaar Fraud Detection API Running"}

# include routers under /api
app.include_router(upload_router, prefix="/api")
app.include_router(verify_router, prefix="/api")
