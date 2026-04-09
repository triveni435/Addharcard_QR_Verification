from pydantic import BaseModel


class AadhaarFront(BaseModel):
    name: str | None
    dob: str | None
    gender: str | None
    aadhaar_number: str | None