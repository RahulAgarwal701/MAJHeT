from fastapi import FastAPI

from app.api.routes import users

app = FastAPI(
    title="MAJHeT",
    description="Multi-Agent Job Helper: autonomous job search & career operations.",
    version="0.1.0",
)
app.include_router(users.router)


@app.get("/health", tags=["meta"])
def health() -> dict:
    return {"status": "ok"}
