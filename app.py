
import os
import re
import json
import uuid
import asyncio
import tempfile

import edge_tts
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openai import OpenAI

app = FastAPI(title="KHMER SRT AI")

client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])

OUTPUT_DIR = tempfile.gettempdir()
jobs = {}

VOICES = {
    "male": "km-KH-PisethNeural",
    "female": "km-KH-SreymomNeural"
}


@app.get("/")
def home():
    return FileResponse("index.html")


@app.get("/health")
def health():
    return {"status": "ok"}


def parse_srt(content):
    blocks = re.split(r"\n\s*\n", content.strip())
    entries = []

    for block in blocks:
        lines = block.strip().splitlines()

        if len(lines) < 3:
            continue

        if "-->" not in lines[1]:
            continue

        entries.append({
            "number": lines[0],
            "time": lines[1],
            "text": "\n".join(lines[2:])
        })

    if not entries:
        raise ValueError("Invalid SRT file")

    return entries


def translate_batch(texts):
    response = client.chat.completions.create(
        model="gpt-5.5",
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a professional Chinese to Khmer subtitle translator. "
                    "Translate naturally into clear, conversational Khmer. "
                    "Keep names and meaning accurate. "
                    "Return JSON only with a translations array. "
                    "Keep exactly the same number and order of items."
                )
            },
            {
                "role": "user",
                "content": json.dumps(
                    {"texts": texts},
                    ensure_ascii=False
                )
            }
        ],
        response_format={"type": "json_object"}
    )

    data = json.loads(response.choices[0].message.content)
    translations = data["translations"]

    if len(translations) != len(texts):
        raise ValueError("Translation count mismatch")

    return translations


async def make_audio(text, voice, path):
    chunks = [
        text[i:i + 900]
        for i in range(0, len(text), 900)
    ]

    audio_data = bytearray()

    for chunk in chunks:
        if not chunk.strip():
            continue

        communicate = edge_tts.Communicate(
            chunk,
            voice
        )

        async for item in communicate.stream():
            if item["type"] == "audio":
                audio_data.extend(item["data"])

    if not audio_data:
        raise ValueError("No audio generated")

    with open(path, "wb") as f:
        f.write(audio_data)


@app.post("/process")
async def process_srt(
    file: UploadFile = File(...),
    voice: str = Form("female")
):
    if not file.filename.lower().endswith(".srt"):
        raise HTTPException(400, "Please upload an SRT file")

    if voice not in VOICES:
        raise HTTPException(400, "Invalid voice")

    if not os.getenv("OPENAI_API_KEY"):
        raise HTTPException(500, "OPENAI_API_KEY is missing")

    content = await file.read()

    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(413, "SRT file is too large")

    try:
        srt_text = content.decode("utf-8-sig")
        entries = parse_srt(srt_text)

        translated = []

        # Translate in batches of 25 subtitles
        for start in range(0, len(entries), 25):
            batch = entries[start:start + 25]
            texts = [item["text"] for item in batch]

            results = translate_batch(texts)
            translated.extend(results)

        output_entries = []

        for item, khmer in zip(entries, translated):
            output_entries.append(
                f'{item["number"]}\n'
                f'{item["time"]}\n'
                f'{khmer}'
            )

        translated_srt = "\n\n".join(output_entries) + "\n"

        job_id = uuid.uuid4().hex

        srt_path = os.path.join(
            OUTPUT_DIR, f"{job_id}.srt"
        )

        mp3_path = os.path.join(
            OUTPUT_DIR, f"{job_id}.mp3"
        )

        with open(srt_path, "w", encoding="utf-8") as f:
            f.write(translated_srt)

        narration = "\n".join(translated)

        await make_audio(
            narration,
            VOICES[voice],
            mp3_path
        )

        jobs[job_id] = {
            "srt": srt_path,
            "mp3": mp3_path
        }

        return {
            "success": True,
            "message": "Khmer MP3 generated successfully",
            "srt_url": f"/download/{job_id}/srt",
            "mp3_url": f"/download/{job_id}/mp3"
        }

    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(
            500,
            f"Processing failed: {str(e)}"
        )


@app.get("/download/{job_id}/{file_type}")
def download_file(job_id: str, file_type: str):
    job = jobs.get(job_id)

    if not job:
        raise HTTPException(404, "File not found")

    if file_type == "srt":
        path = job["srt"]
        filename = "Khmer_Subtitles.srt"
        media_type = "text/plain"

    elif file_type == "mp3":
        path = job["mp3"]
        filename = "Khmer_Voice.mp3"
        media_type = "audio/mpeg"

    else:
        raise HTTPException(400, "Invalid file type")

    if not os.path.exists(path):
        raise HTTPException(404, "File expired")

    return FileResponse(
        path,
        media_type=media_type,
        filename=filename
    )

