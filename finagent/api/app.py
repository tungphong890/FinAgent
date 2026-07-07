"""FastAPI application: upload → run analysis → SSE progress → report download."""

from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path
from typing import Optional

import markdown as md
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from finagent.api.service import hub, make_initial_state, run_analysis, store
from finagent.core.config import get_settings

app = FastAPI(title="FinAgent", version="0.1.0",
              description="Hệ thống phân tích BCTC đa tác nhân")

WEB_DIR = Path(__file__).resolve().parents[1] / "web"
app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

ALLOWED_EXTENSIONS = {".pdf", ".xlsx", ".xls", ".xlsm"}
MAX_FILE_MB = 30


@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    return HTMLResponse((WEB_DIR / "index.html").read_text(encoding="utf-8"))


@app.post("/api/analyses")
async def create_analysis(
    background: BackgroundTasks,
    company_name: str = Form(...),
    use_case: str = Form(...),
    company_code: str = Form(""),
    company_industry: str = Form(""),
    user_notes: str = Form(""),
    files: list[UploadFile] = File(default=[]),
) -> JSONResponse:
    if use_case not in ("credit_analysis", "investment_analysis", "health_check"):
        raise HTTPException(400, "use_case không hợp lệ")
    if not files and not company_code.strip():
        raise HTTPException(
            400, "Cần upload ít nhất 1 file BCTC (PDF/Excel) hoặc nhập mã cổ phiếu")

    settings = get_settings()
    documents: list[dict] = []
    if files:
        upload_dir = settings.resolve(settings.upload_dir)
        for f in files:
            suffix = Path(f.filename or "").suffix.lower()
            if suffix not in ALLOWED_EXTENSIONS:
                raise HTTPException(400, f"Định dạng không hỗ trợ: {f.filename}")
            data = await f.read()
            if len(data) > MAX_FILE_MB * 1024 * 1024:
                raise HTTPException(400, f"File quá lớn (> {MAX_FILE_MB} MB): {f.filename}")
            dest = upload_dir / f"{Path(f.filename).stem}_{id(f)}{suffix}"
            dest.write_bytes(data)
            documents.append({"type": suffix.lstrip("."), "path": str(dest),
                              "name": f.filename})

    state = make_initial_state(
        use_case=use_case, company_name=company_name.strip(),
        company_code=company_code.strip().upper(),
        company_industry=company_industry.strip(),
        documents=documents, user_notes=user_notes.strip(),
    )
    background.add_task(_run_safe, state)
    return JSONResponse({"analysis_id": state["analysis_id"]})


async def _run_safe(state) -> None:
    try:
        await run_analysis(state)
    except Exception:
        pass  # already logged & persisted by run_analysis


@app.get("/api/analyses/{analysis_id}/events")
async def stream_events(analysis_id: str) -> StreamingResponse:
    history, queue = hub.subscribe(analysis_id)

    async def gen():
        try:
            for event in history:
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
            if history and history[-1].get("node") == "done":
                return
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=30)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if event is None:
                    break
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        finally:
            hub.unsubscribe(analysis_id, queue)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})


@app.get("/api/analyses/{analysis_id}")
async def get_analysis(analysis_id: str) -> JSONResponse:
    await store.init()
    record = await store.get(analysis_id)
    if not record:
        raise HTTPException(404, "Không tìm thấy phân tích")
    record.pop("state_snapshot", None)
    if record.get("report_paths"):
        record["report_paths"] = json.loads(record["report_paths"])
    return JSONResponse(record)


@app.get("/api/analyses/{analysis_id}/report.html", response_class=HTMLResponse)
async def report_html(analysis_id: str) -> HTMLResponse:
    md_path = await _report_path(analysis_id, "md")
    text = Path(md_path).read_text(encoding="utf-8")
    html = md.markdown(text, extensions=["tables", "sane_lists"])
    return HTMLResponse(html)


@app.get("/api/analyses/{analysis_id}/report.{fmt}")
async def download_report(analysis_id: str, fmt: str) -> FileResponse:
    path = await _report_path(analysis_id, fmt)
    media = {"pdf": "application/pdf",
             "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
             "md": "text/markdown"}.get(fmt, "application/octet-stream")
    # serve under the readable on-disk name (e.g. FPT_dau-tu_2026-07-07_1530.pdf)
    return FileResponse(path, media_type=media, filename=Path(path).name)


async def _report_path(analysis_id: str, fmt: str) -> str:
    """Resolve a report file. Reports are now named readably
    (<ticker>_<loại>_<ngày>_<giờ>), so we look the path up from the stored
    report_paths; fall back to the file's basename in output_dir, then to the
    legacy <analysis_id>.<fmt> name for older analyses."""
    settings = get_settings()
    out_dir = settings.resolve(settings.output_dir)
    await store.init()
    record = await store.get(analysis_id)
    if record and record.get("report_paths"):
        stored = json.loads(record["report_paths"]).get(fmt)
        if stored:
            for cand in (Path(stored), out_dir / Path(stored).name):
                if cand.exists():
                    return str(cand)
    legacy = out_dir / f"{analysis_id}.{fmt}"
    if legacy.exists():
        return str(legacy)
    raise HTTPException(404, f"Chưa có báo cáo .{fmt} cho phân tích này")


@app.get("/api/analyses")
async def list_analyses() -> JSONResponse:
    await store.init()
    return JSONResponse(await store.list_recent())


@app.get("/api/health")
async def health() -> dict:
    settings = get_settings()
    return {"status": "ok", "provider": settings.llm_provider,
            "model_fast": settings.model_fast, "model_smart": settings.model_smart,
            "has_google_key": bool(settings.google_api_key)}
