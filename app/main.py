"""
Sam - Personal AI Assistant API and web app

Serves Sam's chat page (an installable web app) and the chat API.

Two modes, chosen by the SAM_MODE setting:
  local (default)  Sam keeps your memories in a database on this computer.
  cloud            Sam runs on a hosted server and keeps nothing about you.
                   Your device sends its chat history and memories with each
                   message and receives the updated copies.
"""

import os
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from app import security
from brain.ai_engine import AIEngine
from brain.assistant import Assistant
from brain.client_state import ClientMemory, run_with_state
from brain.web_search import WebSearch

# One request at a time, because the conversation is shared.
chat_lock = Lock()

MIN_TOKEN_LENGTH = 16
WEB = Path(__file__).parent / "web"


def cloud_mode():
    return os.getenv("SAM_MODE", "local").strip().lower() == "cloud"


def require_token(
    request: Request, authorization: str | None = Header(default=None)
):
    """
    Allow a request only if it carries the secret from SAM_API_TOKEN.

    Without a long enough token configured, the chat is switched off
    instead of being left open. An address that sends too many wrong
    tokens is blocked for a while.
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

    address = security.client_address(request)

    if security.failures.blocked(address):
        raise HTTPException(
            status_code=429,
            detail="Too many wrong tokens. Try again later.",
            headers={"Retry-After": str(security.FAILURE_WINDOW)},
        )

    supplied = ""

    if authorization and authorization.lower().startswith("bearer "):
        supplied = authorization[7:].strip()

    if not secrets.compare_digest(supplied.encode(), expected.encode()):
        security.failures.record(address)
        time.sleep(1)  # slows down guessing
        raise HTTPException(status_code=401, detail="Invalid or missing token.")


def enforce_daily_cap():
    """Stops runaway use. Only requests with a valid token count."""
    if not security.daily_cap.allow():
        raise HTTPException(
            status_code=429,
            detail="Sam's daily request limit has been reached.",
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize one AI engine for the lifetime of the API process."""
    try:
        memory = ClientMemory() if cloud_mode() else None
        app.state.ai_engine = AIEngine(memory=memory)
        app.state.assistant = Assistant(app.state.ai_engine, WebSearch())
        print("Sam API startup completed.")
        yield
    finally:
        app.state.ai_engine = None
        app.state.assistant = None
        print("Sam API shutdown completed.")


# The automatic API documentation pages are switched off.
app = FastAPI(
    title="Sam Personal AI Assistant",
    version="2.0.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


@app.middleware("http")
async def protect(request: Request, call_next):
    length = request.headers.get("content-length", "")

    if length.isdigit() and int(length) > security.MAX_BODY_BYTES:
        response = JSONResponse({"detail": "Request too large."}, status_code=413)
    else:
        response = await call_next(request)

    for name, value in security.SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)

    if request.url.path in ("/chat", "/reset", "/health"):
        response.headers["Cache-Control"] = "no-store"

    if request.headers.get("x-forwarded-proto") == "https":
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000"
        )

    return response


# ----------------------------------------------------------------------
# Data shapes
# ----------------------------------------------------------------------

class HistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., max_length=20000)


class MemoryItem(BaseModel):
    id: int = Field(..., ge=0, le=10**9)
    text: str = Field(..., max_length=500)


class ChatState(BaseModel):
    """What the hosted version keeps on the user's device."""
    history: list[HistoryItem] = Field(default_factory=list, max_length=40)
    memories: list[MemoryItem] = Field(default_factory=list, max_length=200)
    pending: MemoryItem | None = None


class ChatRequest(BaseModel):
    message: str = Field(
        ...,
        min_length=1,
        max_length=10000,
        description="The message you want to send to Sam.",
    )
    # Used by the hosted version only.
    state: ChatState | None = None


class ChatResponse(BaseModel):
    reply: str
    # A shorter version for reading aloud, when there is one.
    spoken: str | None = None
    # A cleaned SVG sketch to show as an image, when Sam drew one.
    svg: str | None = None
    # Hosted version only: the updated state for the device to keep.
    state: ChatState | None = None


# ----------------------------------------------------------------------
# The web app's files
# ----------------------------------------------------------------------

def _serve(path, filename, media_type, extra_headers=None):
    file_path = WEB / filename
    headers = {"Cache-Control": "no-cache", **(extra_headers or {})}

    def handler():
        return FileResponse(file_path, media_type=media_type, headers=headers)

    app.add_api_route(
        path, handler, methods=["GET"], include_in_schema=False,
        name=f"file_{filename}_{path.strip('/') or 'root'}",
    )


_serve("/", "index.html", "text/html")
_serve("/app", "index.html", "text/html")
_serve("/app.js", "app.js", "text/javascript")
_serve("/style.css", "style.css", "text/css")
_serve("/manifest.webmanifest", "manifest.webmanifest",
       "application/manifest+json")
_serve("/sw.js", "sw.js", "text/javascript", {"Service-Worker-Allowed": "/"})
_serve("/icon-192.png", "icon-192.png", "image/png")
_serve("/icon-512.png", "icon-512.png", "image/png")
_serve("/icon-maskable.png", "icon-maskable.png", "image/png")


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
    dependencies=[Depends(require_token), Depends(enforce_daily_cap)],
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

    new_state = None

    with chat_lock:
        if cloud_mode():
            state = (
                request.state.model_dump()
                if request.state
                else {"history": [], "memories": [], "pending": None}
            )
            reply, new_state = run_with_state(assistant, message, state)
        else:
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
        state=new_state,
    )


@app.post("/reset", dependencies=[Depends(require_token)])
def reset():
    """Start a fresh conversation. Hosted mode keeps no chat on the server."""
    assistant = getattr(app.state, "assistant", None)

    if assistant is not None and not cloud_mode():
        with chat_lock:
            assistant.engine.conversation_history = []

    return {"ok": True}
