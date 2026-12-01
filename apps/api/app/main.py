from fastapi import FastAPI

app = FastAPI(
    title="StoryGlow API",
    version="0.1.0",
    description="Backend, conversation state, and Dify Agent Harness for StoryGlow AI.",
)


@app.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    return {"status": "ok"}

