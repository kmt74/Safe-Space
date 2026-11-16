import asyncio
import os
import secrets
from typing import Literal

import httpx
import uvicorn
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

app = FastAPI(title="SafeSpace integration ML fault proxy")
mode = "forward"
CONTROL_TOKEN = os.getenv("ML_TEST_CONTROL_TOKEN", "integration-test-control-token")
UPSTREAM_URL = os.getenv("ML_UPSTREAM_URL", "http://ml:8001")
SERVICE_TOKEN = os.getenv("ML_SERVICE_TOKEN", "integration-test-token")


class Control(BaseModel):
    mode: Literal["forward", "down", "slow", "invalid-schema"]


def authorize(token: str):
    if not secrets.compare_digest(token, CONTROL_TOKEN):
        raise HTTPException(status_code=401, detail="Invalid test control token")


@app.get("/health")
async def health():
    async with httpx.AsyncClient(timeout=2) as client:
        response = await client.get(f"{UPSTREAM_URL}/health")
        if response.is_error:
            raise HTTPException(status_code=503, detail="Upstream ML is unhealthy")
    return {"status": "ok"}


@app.get("/__control")
def get_control(x_test_control_token: str = Header(default="")):
    authorize(x_test_control_token)
    return {"mode": mode}


@app.put("/__control")
def set_control(control: Control, x_test_control_token: str = Header(default="")):
    authorize(x_test_control_token)
    global mode
    mode = control.mode
    return {"mode": mode}


@app.post("/predict")
async def predict(request: Request):
    if mode == "down":
        return JSONResponse(status_code=503, content={"detail": "Injected ML outage"})
    if mode == "slow":
        await asyncio.sleep(5)
    if mode == "invalid-schema":
        return {"scores": {"toxic": "not-a-score"}}

    payload = await request.json()
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.post(
            f"{UPSTREAM_URL}/predict",
            json=payload,
            headers={"Authorization": f"Bearer {SERVICE_TOKEN}"},
        )
    return JSONResponse(status_code=response.status_code, content=response.json())


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8001)
