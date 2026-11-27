import os
from dataclasses import asdict

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.config import get_settings
from app.deps import get_extractor, get_import_service
from app.schemas.imports import CommitIn, CommitOut, ImportStatusOut, ManualIn, PreviewOut
from app.services.screenshot_extractor import HoldingsExtractor, Image, OllamaExtractor
from app.services.statement_import import (
    MAX_IMAGE_BYTES,
    CommitRow,
    ManualRow,
    StatementImportService,
)

router = APIRouter(prefix="/imports", tags=["imports"])


@router.get("/status", response_model=ImportStatusOut)
def status(extractor: HoldingsExtractor = Depends(get_extractor)) -> ImportStatusOut:
    settings = get_settings()
    engine = settings.import_extractor
    if isinstance(extractor, OllamaExtractor):
        ready, problem = extractor.status()
        return ImportStatusOut(
            configured=ready, engine=engine, model=settings.ollama_model, problem=problem
        )
    if engine == "claude":
        configured = settings.anthropic_api_key is not None or bool(
            os.environ.get("ANTHROPIC_API_KEY")
        )
        # Plain words on screen; the setting's name is in `.env.example` for whoever sets it up.
        problem = (
            None if configured else "스크린샷을 읽을 Anthropic API 키가 아직 설정되지 않았어요."
        )
        return ImportStatusOut(
            configured=configured, engine=engine, model=settings.import_model, problem=problem
        )
    return ImportStatusOut(configured=True, engine=engine, model="demo", problem=None)


@router.post("/screenshot", response_model=PreviewOut)
async def preview_screenshot(
    files: list[UploadFile] = File(...),
    service: StatementImportService = Depends(get_import_service),
):
    # The app never stores screenshots; Starlette's temporary upload buffer is discarded
    # when the request ends.
    images = [
        Image(data=await f.read(MAX_IMAGE_BYTES + 1), media_type=f.content_type or "")
        for f in files
    ]
    # The Claude call blocks for several seconds; keep it off the event loop.
    return asdict(await run_in_threadpool(service.preview, images))


@router.post("/manual", response_model=PreviewOut)
def preview_manual(body: ManualIn, service: StatementImportService = Depends(get_import_service)):
    """Holdings typed in by hand, reviewed in the same table as screenshot rows. Needs no
    extractor: the service only quotes prices here, so it works without an API key."""
    rows = [ManualRow(**r.model_dump()) for r in body.rows]
    return asdict(service.preview_manual(rows))


@router.post("/commit", response_model=CommitOut)
def commit(body: CommitIn, service: StatementImportService = Depends(get_import_service)):
    rows = [CommitRow(**r.model_dump()) for r in body.rows]
    created = service.commit(rows, body.trade_date, date_estimated=body.date_estimated)
    return CommitOut(created=len(created))
