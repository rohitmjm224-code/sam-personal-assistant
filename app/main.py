"""
Sam - Personal AI Assistant API

FastAPI application that exposes Sam's existing AI engine
through a simple HTTP interface.
"""

import os
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from brain.ai_engine import AIEngine
from brain.assistant import Assistant
from brain.web_search import WebSearch

# One request at a time, because the conversation is shared.
chat_lock = Lock()

MIN_TOKEN_LENGTH = 16
WEB_PAGE = Path(__file__).parent / "web" / "index.html"


def require_token(authorization: str | None = Header(default=None)):
    """
    Allow a request only if it carries the secret from SAM_API_TOKEN.

    Without a long enough token configured, the chat is switched off
    instead of being left open.
    """
    expected = os.getenv("SAM_API_TOKEN", "")

    if len(expected) < MIN_TOKEN_LENGTH:
        raise HTTPException(
            status_code=503,
            detail=(
                "Chat is switched off: set SAM_API_TOKEN "
                f"(at least {MIN_TOKEN_LENGTH} characters)."
            ),
        )

    supplied = ""

    if authorization and authorization.lower().startswith("bearer "):
        supplied = authorization[7:].strip()

    if not secrets.compare_digest(supplied.encode(), expected.encode()):
        time.sleep(1)  # slows down guessing
        raise HTTPException(status_code=401, detail="Invalid or missing token.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize one AI engine for the lifetime of the API process."""
    try:
        app.state.ai_engine = AIEngine()
        app.state.assistant = Assistant(app.state.ai_engine, WebSearch())
        print("Sam API startup completed.")
        yield
    finally:
        app.state.ai_engine = None
        app.state.assistant = None
        print("Sam API shutdown completed.")


app = FastAPI(
    title="Sam Personal AI Assistant",
    description="API for communicating with Sam's AI engine.",
    version="1.0.0",
    lifespan=lifespan,
)


class ChatRequest(BaseModel):
    message: str = Field(
        ...,
        min_length=1,
        max_length=10000,
        description="The message you want to send to Sam.",
    )


class ChatResponse(BaseModel):
    reply: str
    # A shorter version for reading aloud, when there is one.
    spoken: str | None = None
    # A cleaned SVG sketch to show as an image, when Sam drew one.
    svg: str | None = None


@app.get("/")
def root():
    """Basic API information."""
    return {
        "name": "Sam - Personal AI Assistant",
        "status": "running",
        "message": "Sam's API is ready.",
    }


@app.get("/app", include_in_schema=False)
def phone_page():
    """The chat page for phones. It holds no secrets."""
    return FileResponse(
        WEB_PAGE,
        media_type="text/html",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/health")
def health():
    """Report whether the API and AI engine are initialized."""
    engine_ready = getattr(app.state, "ai_engine", None) is not None

    return {
        "status": "healthy" if engine_ready else "starting",
        "ai_engine_initialized": engine_ready,
    }


@app.post(
    "/chat",
    response_model=ChatResponse,
    dependencies=[Depends(require_token)],
)
def chat(request: ChatRequest):
    """Send a text message to Sam and return its response."""
    assistant = getattr(app.state, "assistant", None)

    if assistant is None:
        raise HTTPException(
            status_code=503,
            detail="Sam's AI engine is not ready. Please try again shortly.",
        )

    message = request.message.strip()

    if not message:
        raise HTTPException(
            status_code=422,
            detail="Message cannot contain only whitespace.",
        )

    with chat_lock:
        reply = assistant.handle(message, screen=True)

    if not reply:
        raise HTTPException(
            status_code=502,
            detail="Sam's AI engine returned an empty response.",
        )

    return ChatResponse(
        reply=reply,
        spoken=getattr(reply, "spoken", None),
        svg=getattr(reply, "svg", None),
    )
