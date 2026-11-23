from __future__ import annotations

import asyncio

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field

from service.models import Preferences

app = FastAPI(title="Moramang local consent registry")
_delay_seconds = 0.0


class ConsentCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: str
    preferences: Preferences


class FaultSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delay_seconds: float = Field(ge=0, le=30)


@app.get("/healthz")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/consent/check")
async def check_consent(request: ConsentCheck) -> dict[str, bool]:
    del request
    await asyncio.sleep(_delay_seconds)
    return {"allowed": True}


@app.put("/admin/fault")
async def set_fault(settings: FaultSettings) -> dict[str, float]:
    global _delay_seconds
    _delay_seconds = settings.delay_seconds
    return {"delay_seconds": _delay_seconds}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8081)
