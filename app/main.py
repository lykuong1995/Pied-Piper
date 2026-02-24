from __future__ import annotations

import json
from datetime import datetime, UTC
from pathlib import Path
import re
from typing import Annotated
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.services.audio import (
    AudioProcessingError,
    create_ml_instrument_cover,
    download_youtube_audio,
    validate_audio_file,
)

BASE_DIR = Path(__file__).resolve().parent.parent
UPLOAD_DIR = BASE_DIR / "data" / "uploads"
OUTPUT_DIR = BASE_DIR / "data" / "outputs"
SUPPORTED_INSTRUMENTS = {"piano", "pianica", "guitar", "harmonica", "harp", "violin"}

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Pied Piper MVP")
app.mount("/static", StaticFiles(directory=BASE_DIR / "app" / "static"), name="static")
app.mount("/outputs", StaticFiles(directory=OUTPUT_DIR), name="outputs")
templates = Jinja2Templates(directory=str(BASE_DIR / "app" / "templates"))


@app.get("/")
def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.post("/api/covers")
async def create_cover_endpoint(
    file: Annotated[UploadFile | None, File()] = None,
    youtube_url: Annotated[str | None, Form()] = None,
    instrument: str = Form(...),
):
    instrument_slug = re.sub(r"[^a-z0-9_-]", "", instrument.lower())
    if instrument_slug not in SUPPORTED_INSTRUMENTS:
        raise HTTPException(status_code=400, detail="Unsupported instrument")

    if file is not None and not file.filename:
        file = None

    url_value = (youtube_url or "").strip()
    has_file = file is not None
    has_url = bool(url_value)
    if has_file == has_url:
        raise HTTPException(status_code=400, detail="Provide exactly one input: file upload or YouTube URL")

    job_id = uuid4().hex
    if has_file and file is not None:
        try:
            extension = validate_audio_file(file.filename)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        input_path = UPLOAD_DIR / f"{job_id}{extension}"
        output_extension = extension
        source_type = "file"
    else:
        input_path = UPLOAD_DIR / f"{job_id}.wav"
        output_extension = ".mp3"
        source_type = "youtube"

    output_path = OUTPUT_DIR / f"{job_id}-{instrument_slug}{output_extension}"
    metadata_path = OUTPUT_DIR / f"{job_id}.json"

    if has_file and file is not None:
        file_bytes = await file.read()
        if not file_bytes:
            raise HTTPException(status_code=400, detail="Empty audio file")
        input_path.write_bytes(file_bytes)
        original_filename = file.filename
    else:
        try:
            download_youtube_audio(
                youtube_url=url_value,
                output_wav=input_path,
                work_dir=BASE_DIR / "data" / "work" / job_id / "youtube",
            )
        except AudioProcessingError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        original_filename = url_value

    try:
        processing_result = create_ml_instrument_cover(
            source_path=input_path,
            output_path=output_path,
            instrument=instrument_slug,
            job_id=job_id,
            base_dir=BASE_DIR,
        )
    except AudioProcessingError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error

    metadata = {
        "jobId": job_id,
        "mode": "ml-cover",
        "sourceType": source_type,
        "instrument": instrument_slug,
        "originalFilename": original_filename,
        "createdAt": datetime.now(UTC).isoformat(),
        "outputUrl": f"/outputs/{output_path.name}",
        "processingMode": processing_result.mode,
        "warnings": processing_result.warnings,
    }
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    return JSONResponse(metadata)
