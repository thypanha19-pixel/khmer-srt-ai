
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

app = FastAPI(title="KHMER SRT AI")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def home():
    return {
        "name": "KHMER SRT AI",
        "status": "online",
        "version": "1.0"
    }

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/upload-srt")
async def upload_srt(file: UploadFile = File(...)):
    if not file.filename.lower().endswith(".srt"):
        raise HTTPException(400, "Please upload an SRT file")

    content = await file.read()

    if len(content) > 20 * 1024 * 1024:
        raise HTTPException(413, "File too large")

    text = content.decode("utf-8-sig")

    return JSONResponse({
        "filename": file.filename,
        "characters": len(text),
        "subtitle": text,
        "status": "uploaded"
    })
