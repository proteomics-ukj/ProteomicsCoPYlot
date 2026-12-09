from __future__ import annotations

import logging

import shutil
import tempfile
from pathlib import Path
from uuid import uuid4

from typing import Annotated

from fastapi import APIRouter, Form, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.schemas.external import PeptideCollapseRequest
from app.services.external_tools import run_peptide_collapse
from app.api.upload_validation import MultipartUpload, require_upload

LOGGER = logging.getLogger(__name__)


router = APIRouter(prefix="/api/external", tags=["external"])


class PeptideCollapseUpload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file: MultipartUpload
    cutoff: float = Field(default=0.0, ge=0.0, le=1.0)


@router.post("/peptide-collapse/upload")
def upload_peptide_collapse_route(
    payload: Annotated[PeptideCollapseUpload, Form(media_type="multipart/form-data")],
) -> FileResponse:
    file, cutoff = payload.file, payload.cutoff
    filename = require_upload(file, label="Peptide dataset")
    if cutoff < 0 or cutoff > 1:
        raise HTTPException(status_code=400, detail="Localization cutoff must be between 0 and 1.")

    temp_dir = Path(tempfile.mkdtemp(prefix="copylot_peptide_collapse_"))
    safe_name = Path(filename).name
    input_path = temp_dir / f"{uuid4().hex}_{safe_name}"
    output_name = f"{Path(safe_name).stem or 'peptide'}_collapsed.tsv"
    output_path = temp_dir / output_name

    try:
        with input_path.open("wb") as handle:
            shutil.copyfileobj(file.file, handle)
        result = run_peptide_collapse(
            PeptideCollapseRequest(
                inputPath=str(input_path),
                outputPath=str(output_path),
                cutoff=cutoff,
            )
        )
        if not result.success or not output_path.is_file():
            raise ValueError(result.error or "Peptide collapse did not complete successfully.")
        return FileResponse(
            path=str(output_path),
            filename=output_name,
            media_type="text/tab-separated-values",
            background=BackgroundTask(lambda: shutil.rmtree(temp_dir, ignore_errors=True)),
        )
    except ValueError as e:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        shutil.rmtree(temp_dir, ignore_errors=True)
        LOGGER.exception("Peptide collapse failed")
        raise HTTPException(status_code=500, detail="Peptide collapse failed.") from e
