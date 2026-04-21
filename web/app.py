# -*- coding: utf-8 -*-
"""
Badminton action analysis web service.
FastAPI backend providing video upload, processing progress queries, and analysis result endpoints.
"""

import asyncio
import logging
import os
import tempfile
import uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles

from web import pose_extractor, llm_analyzer

app = FastAPI(title="Badminton Action Analysis", version="1.0.0")

# Static files
_static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(_static_dir)), name="static")

# Task state store (local tool, in-memory is sufficient)
# task_id → {status, progress, message, result, error}
tasks: dict[str, dict] = {}

_executor = ThreadPoolExecutor(max_workers=2)

ALLOWED_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}
MAX_FILE_SIZE_MB = 500


@app.get("/", response_class=HTMLResponse)
async def index():
    html_path = _static_dir / "index.html"
    if not html_path.exists():
        raise HTTPException(status_code=404, detail="Frontend file not found")
    return FileResponse(str(html_path))


@app.post("/api/analyze")
async def start_analyze(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
):
    """Accept a video file, return a task ID, and process asynchronously in the background."""
    # Validate file type
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format {suffix}, supported: {', '.join(ALLOWED_EXTENSIONS)}",
        )

    # Save to a temporary file
    task_id = str(uuid.uuid4())
    tmp_path = Path(tempfile.mkdtemp()) / f"{task_id}{suffix}"
    content = await file.read()

    if len(content) > MAX_FILE_SIZE_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File exceeds the {MAX_FILE_SIZE_MB}MB limit")

    tmp_path.write_bytes(content)

    tasks[task_id] = {
        "status": "processing",
        "progress": 0,
        "message": "Task created, waiting to be processed...",
        "result": None,
    }

    background_tasks.add_task(_run_analysis, task_id, str(tmp_path))
    return {"task_id": task_id}


@app.get("/api/status/{task_id}")
async def get_status(task_id: str):
    """Query task status and progress."""
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


async def _run_analysis(task_id: str, video_path: str):
    """Background task: extract skeleton → LLM analysis → write result."""
    tmp = Path(video_path)
    try:
        def progress(pct: int, msg: str):
            tasks[task_id]["progress"] = pct
            tasks[task_id]["message"] = msg

        # Phase 1: skeleton extraction (run in thread pool to avoid blocking the event loop)
        loop = asyncio.get_running_loop()
        pose_stats = await loop.run_in_executor(
            _executor,
            lambda: pose_extractor.process_video(
                video_path,
                sample_interval=8,
                progress_callback=progress,
            ),
        )

        # Phase 2: LLM analysis
        progress(72, "AI coach analyzing movement data...")
        result = await llm_analyzer.analyze(pose_stats)

        # Attach raw stats for debugging
        result["_pose_stats"] = {
            "duration_seconds": pose_stats["duration_seconds"],
            "sampled_frames": pose_stats["sampled_frames"],
            "detected_persons_avg": pose_stats["detected_persons_avg"],
            "symmetry_score": pose_stats["symmetry_score"],
            "avatar_image": pose_stats.get("avatar_image"),
        }

        progress(100, "Analysis complete!")
        tasks[task_id]["status"] = "done"
        tasks[task_id]["result"] = result

    except Exception as e:
        tasks[task_id]["status"] = "error"
        tasks[task_id]["message"] = str(e)
        tasks[task_id]["progress"] = 0

    finally:
        # Clean up temporary files
        try:
            tmp.unlink(missing_ok=True)
            tmp.parent.rmdir()
        except Exception:
            pass


def main():
    """Entry point for `uv run badminton-analysis`."""
    import uvicorn
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
        datefmt="%H:%M:%S",
    )
    uvicorn.run("web.app:app", host="0.0.0.0", port=8000, reload=True)


if __name__ == "__main__":
    main()
