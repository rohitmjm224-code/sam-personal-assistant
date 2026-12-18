"""
Sam - Personal AI Assistant API

FastAPI application that exposes Sam's existing AI engine
through a simple HTTP interface.
"""

from contextlib import asynccontextmanager
from threading import Lock

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from brain.ai_engine import AIEngine
from brain.assistant import Assistant
from brain.web_search import WebSearch

# One request at a time, because the conversation is shared.
chat_lock = Lock()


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


@app.get("/")
def root():
    """Basic API information."""
    return {
        "name": "Sam - Personal AI Assistant",
        "status": "running",
        "message": "Sam's API is ready.",
    }


@app.get("/health")
def health():
    """Report whether the API and AI engine are initialized."""
    engine_ready = getattr(app.state, "ai_engine", None) is not None

    return {
        "status": "healthy" if engine_ready else "starting",
        "ai_engine_initialized": engine_ready,
    }


@app.post("/chat", response_model=ChatResponse)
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
        reply = assistant.handle(message)

    if not reply:
        raise HTTPException(
            status_code=502,
            detail="Sam's AI engine returned an empty response.",
        )

    return ChatResponse(reply=reply)
