from pydantic import BaseModel


class VerificationResult(BaseModel):
    is_fake: bool
    mismatches: dict
    tamper_score: float