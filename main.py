import os
from contextlib import asynccontextmanager
from secrets import compare_digest

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from agent import workflow
from db import engine, initialize


@asynccontextmanager
async def lifespan(app):
    if os.getenv("GROQ_API_KEY") and not os.getenv("APP_TOKEN"):
        raise RuntimeError("Set APP_TOKEN before enabling Groq")
    initialize()
    yield


app = FastAPI(lifespan=lifespan)


@app.get("/")
def home():
    return FileResponse("index.html")


@app.get("/health")
def health():
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok", "database": engine.dialect.name}


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=400)


@app.post("/ask")
def ask(body: Question, request: Request):
    token = os.getenv("APP_TOKEN")
    if token and not compare_digest(request.headers.get("authorization", "").encode(),
                                    f"Bearer {token}".encode()):
        raise HTTPException(401, "Enter your access token.")
    try:
        return workflow.invoke({"question": body.question})
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
