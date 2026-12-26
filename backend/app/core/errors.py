from fastapi import HTTPException


def api_error(status: int, reason_code: str, message: str, **extra) -> HTTPException:
    """Uniform error body: {"detail": {"reason_code": ..., "message": ..., ...}}"""
    return HTTPException(status_code=status, detail={"reason_code": reason_code, "message": message, **extra})
