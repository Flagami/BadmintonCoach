# -*- coding: utf-8 -*-
"""
羽毛球动作分析 Web 服务
FastAPI 后端，提供视频上传、处理进度查询和分析结果接口。
"""

import asyncio
import os
import tempfile
import uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles

from web import pose_extractor, llm_analyzer

app = FastAPI(title="羽毛球动作智能分析", version="1.0.0")

# 静态文件
_static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(_static_dir)), name="static")

# 任务状态存储（本地工具，内存即可）
# task_id → {status, progress, message, result, error}
tasks: dict[str, dict] = {}

_executor = ThreadPoolExecutor(max_workers=2)

ALLOWED_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}
MAX_FILE_SIZE_MB = 500


@app.get("/", response_class=HTMLResponse)
async def index():
    html_path = _static_dir / "index.html"
    if not html_path.exists():
        raise HTTPException(status_code=404, detail="前端文件不存在")
    return FileResponse(str(html_path))


@app.post("/api/analyze")
async def start_analyze(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
):
    """接收视频文件，返回任务 ID，后台异步处理。"""
    # 校验文件类型
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件格式 {suffix}，支持: {', '.join(ALLOWED_EXTENSIONS)}",
        )

    # 保存到临时文件
    task_id = str(uuid.uuid4())
    tmp_path = Path(tempfile.mkdtemp()) / f"{task_id}{suffix}"
    content = await file.read()

    if len(content) > MAX_FILE_SIZE_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"文件超过 {MAX_FILE_SIZE_MB}MB 限制")

    tmp_path.write_bytes(content)

    tasks[task_id] = {
        "status": "processing",
        "progress": 0,
        "message": "任务已创建，等待处理...",
        "result": None,
    }

    background_tasks.add_task(_run_analysis, task_id, str(tmp_path))
    return {"task_id": task_id}


@app.get("/api/status/{task_id}")
async def get_status(task_id: str):
    """查询任务状态和进度。"""
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    return task


async def _run_analysis(task_id: str, video_path: str):
    """后台任务：提取骨骼 → LLM 分析 → 写结果。"""
    tmp = Path(video_path)
    try:
        def progress(pct: int, msg: str):
            tasks[task_id]["progress"] = pct
            tasks[task_id]["message"] = msg

        # 第一阶段：骨骼提取（在线程池中跑，避免阻塞事件循环）
        loop = asyncio.get_event_loop()
        pose_stats = await loop.run_in_executor(
            _executor,
            lambda: pose_extractor.process_video(
                video_path,
                sample_interval=8,
                progress_callback=progress,
            ),
        )

        # 第二阶段：LLM 分析
        progress(72, "AI 教练正在分析动作数据...")
        result = await llm_analyzer.analyze(pose_stats)

        # 附带原始统计供调试
        result["_pose_stats"] = {
            "duration_seconds": pose_stats["duration_seconds"],
            "sampled_frames": pose_stats["sampled_frames"],
            "detected_persons_avg": pose_stats["detected_persons_avg"],
            "symmetry_score": pose_stats["symmetry_score"],
        }

        progress(100, "分析完成！")
        tasks[task_id]["status"] = "done"
        tasks[task_id]["result"] = result

    except Exception as e:
        tasks[task_id]["status"] = "error"
        tasks[task_id]["message"] = str(e)
        tasks[task_id]["progress"] = 0

    finally:
        # 清理临时文件
        try:
            tmp.unlink(missing_ok=True)
            tmp.parent.rmdir()
        except Exception:
            pass


def main():
    """uv run badminton-analysis 的入口点。"""
    import uvicorn
    uvicorn.run("web.app:app", host="0.0.0.0", port=8000, reload=True)


if __name__ == "__main__":
    main()
