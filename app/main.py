import sys
import os
from fastapi import FastAPI
import uvicorn
from dotenv import load_dotenv

# Absolute imports for the mirrored app
from app.routers import csv_uploads

load_dotenv()

app = FastAPI(
    title="Waafir High-Fidelity Demo API",
    description="Mirrored production logic for CSV uploads",
    version="1.0.0"
)

# Include mirrored router
app.include_router(csv_uploads.router)

@app.get("/")
async def root():
    return {"message": "High-Fidelity Demo API is running", "endpoints": ["/csv-uploads/loan", "/csv-uploads/payment", "..."]}

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8001)
