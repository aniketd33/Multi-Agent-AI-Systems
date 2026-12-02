
"""
Documents API Endpoints

Handles document upload, listing, retrieval, deletion,
document indexing, and multi-agent orchestration.
"""

import logging
from pathlib import Path
from typing import Optional

from fastapi import (
    APIRouter,
    BackgroundTasks,
    UploadFile,
    File,
    HTTPException,
    Query,
    status,
)
from fastapi.responses import JSONResponse

from backend.orchestrator.graph import build_orchestrator

from backend.services.upload import process_upload, delete_file

from backend.database import (
    insert_document,
    get_all_documents,
    get_documents_filtered,
    get_document_by_id,
    delete_document as db_delete_document,
)

from backend.database.db import (
    update_document_status,
    get_red_flag_analysis,
)


# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# Create API router
router = APIRouter(
    prefix="/api/documents",
    tags=["documents"],
)


# ============================================================
# DOCUMENT PROCESSING THROUGH MULTI-AGENT ORCHESTRATOR
# ============================================================

async def _run_pipeline(
    file_path: str,
    document_id: str,
    filename: str,
):
    """
    Execute the mandatory sequential multi-agent workflow.

    Workflow:
        1. Document Agent
        2. Extraction Agent
        3. Red Flag Agent

    Responsibilities:
        - Document Agent handles document processing and indexing.
        - Extraction Agent extracts financial information.
        - Red Flag Agent performs risk analysis.

    Failure handling:
        - Document Agent failure stops the workflow.
        - Extraction Agent failure does not stop Red Flag Agent.
        - Red Flag Agent failure does not mark an indexed
          document as failed.

    Existing agent database behavior is preserved.
    """

    logger.info(
        "[pipeline] Starting orchestrated processing for %s (ID: %s)",
        filename,
        document_id,
    )

    try:
        # Set initial document status.
        await update_document_status(
            document_id,
            "processing",
        )

        # Callback invoked by Document Agent after successful indexing.
        async def mark_document_indexed():
            await update_document_status(
                document_id,
                "indexed",
            )

            logger.info(
                "[pipeline] Document indexed successfully: %s",
                document_id,
            )

        # Build the LangGraph orchestration workflow.
        graph = build_orchestrator()

        # Execute the complete workflow.
        final_state = await graph.ainvoke({
            "document_id": document_id,
            "file_path": file_path,
            "filename": filename,
            "metadata": {},
            "results": {},
            "errors": [],
            "status": "processing",
            "on_document_indexed": mark_document_indexed,
        })

        # Retrieve final agent results and workflow errors.
        results = final_state.get("results", {})
        errors = final_state.get("errors", [])
        workflow_status = final_state.get(
            "status",
            "unknown",
        )

        # ----------------------------------------------------
        # DOCUMENT AGENT RESULT
        # ----------------------------------------------------

        document_result = results.get("document", {})

        if workflow_status == "failed":
            # Document Agent failed before successful indexing.
            await update_document_status(
                document_id,
                "failed",
            )

            logger.error(
                "[pipeline] Document processing failed for %s: %s",
                filename,
                document_result.get(
                    "error",
                    "Document processing failed",
                ),
            )

            return

        # ----------------------------------------------------
        # EXTRACTION AGENT RESULT
        # ----------------------------------------------------

        extraction_result = results.get(
            "extraction",
            {},
        )

        if extraction_result.get("success") is False:
            logger.error(
                "[pipeline] Financial extraction failed for %s: %s",
                filename,
                extraction_result.get(
                    "error",
                    "Unknown extraction error",
                ),
            )
        else:
            logger.info(
                "[pipeline] Financial extraction completed for %s",
                filename,
            )

        # ----------------------------------------------------
        # RED FLAG AGENT RESULT
        # ----------------------------------------------------

        red_flag_result = results.get(
            "red_flag",
            {},
        )

        red_flag_summary = red_flag_result.get(
            "summary",
            {},
        )

        if red_flag_summary:
            logger.info(
                "[pipeline] Red Flag analysis completed for %s. "
                "Total findings: %s",
                filename,
                red_flag_summary.get(
                    "total_findings",
                    0,
                ),
            )

        elif red_flag_result.get("error"):
            logger.error(
                "[pipeline] Red Flag analysis failed for %s: %s",
                filename,
                red_flag_result["error"],
            )

        # ----------------------------------------------------
        # FINAL WORKFLOW STATUS
        # ----------------------------------------------------

        if workflow_status == "partial":
            logger.warning(
                "[pipeline] Workflow partially completed for %s. "
                "Errors: %s",
                filename,
                errors,
            )

        elif workflow_status == "completed":
            logger.info(
                "[pipeline] All agents completed successfully for %s",
                filename,
            )

        else:
            logger.warning(
                "[pipeline] Workflow finished with status '%s' "
                "for document %s",
                workflow_status,
                document_id,
            )

    except Exception:
        # Unexpected orchestration/API pipeline failure.
        await update_document_status(
            document_id,
            "failed",
        )

        logger.exception(
            "[pipeline] Unexpected orchestration error for %s",
            filename,
        )


# ============================================================
# UPLOAD DOCUMENT ENDPOINT
# ============================================================

@router.post("/upload")
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
):
    """
    Upload PDF, DOCX, or TXT documents.

    Workflow:
        1. Read uploaded file.
        2. Validate and save the file.
        3. Insert document metadata.
        4. Schedule multi-agent orchestration.
        5. Return upload response immediately.
    """

    try:
        logger.info(
            "[upload] Upload request received: %s",
            file.filename,
        )

        # Read uploaded file content.
        file_content = await file.read()
        file_size = len(file_content)

        logger.info(
            "[upload] File size: %s bytes",
            file_size,
        )

        # Validate and save uploaded file.
        result = await process_upload(
            file_content=file_content,
            filename=file.filename,
            file_size=file_size,
        )

        if not result.get("success"):
            error_message = result.get(
                "error",
                "Upload processing failed",
            )

            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_message,
            )

        # Extract upload information.
        document_id = result["document_id"]
        filename = result["filename"]
        file_type = result["file_type"]
        file_size = result["file_size"]
        file_path = result["file_path"]
        upload_date = result["upload_date"]

        # Store document metadata.
        db_success = await insert_document(
            document_id=document_id,
            filename=filename,
            file_type=file_type,
            file_size=file_size,
            file_path=file_path,
            status="uploaded",
        )

        if not db_success:
            logger.error(
                "[upload] Database insertion failed. Cleaning up file."
            )

            delete_file(Path(file_path))

            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=(
                    "Failed to store document metadata. File removed."
                ),
            )

        # Schedule the orchestrated workflow in background.
        background_tasks.add_task(
            _run_pipeline,
            file_path,
            document_id,
            filename,
        )

        logger.info(
            "[upload] Upload successful: %s (ID: %s)",
            filename,
            document_id,
        )

        return JSONResponse(
            status_code=status.HTTP_201_CREATED,
            content={
                "status": "success",
                "message": (
                    "Document uploaded successfully. "
                    "Multi-agent analysis started in background."
                ),
                "document": {
                    "document_id": document_id,
                    "filename": filename,
                    "file_type": file_type,
                    "file_size": file_size,
                    "upload_date": upload_date,
                    "status": "uploaded",
                },
            },
        )

    except HTTPException:
        raise

    except Exception as exc:
        logger.exception(
            "[upload] Unexpected upload error"
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error: {str(exc)}",
        )

    finally:
        await file.close()


# ============================================================
# LIST DOCUMENTS ENDPOINT
# ============================================================

@router.get("/")
async def list_documents(
    status_filter: Optional[str] = Query(
        default=None,
        alias="status",
        description="Filter by document status",
    ),
    file_type: Optional[str] = Query(
        default=None,
        description="Filter by file type (PDF, DOCX, TXT)",
    ),
    search: Optional[str] = Query(
        default=None,
        description="Case-insensitive filename search",
    ),
):
    """List uploaded documents with optional filters."""

    try:
        any_filter = (
            status_filter is not None
            or file_type is not None
            or search is not None
        )

        if any_filter:
            documents = await get_documents_filtered(
                status=status_filter,
                file_type=file_type,
                search=search,
            )
        else:
            documents = await get_all_documents()

        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "status": "success",
                "count": len(documents),
                "documents": documents,
            },
        )

    except Exception as exc:
        logger.exception(
            "[documents] Failed to list documents"
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch documents: {str(exc)}",
        )


# ============================================================
# GET DOCUMENT BY ID
# ============================================================

@router.get("/{document_id}")
async def get_document(document_id: str):
    """Retrieve a specific document by its ID."""

    try:
        document = await get_document_by_id(document_id)

        if not document:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document not found: {document_id}",
            )

        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "status": "success",
                "document": document,
            },
        )

    except HTTPException:
        raise

    except Exception as exc:
        logger.exception(
            "[documents] Failed to retrieve document"
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch document: {str(exc)}",
        )


# ============================================================
# GET RED FLAG ANALYSIS
# ============================================================

@router.get("/{document_id}/red-flags")
async def get_document_red_flags(document_id: str):
    """
    Retrieve Red Flag Agent findings and calculate severity summary.
    """

    try:
        document = await get_document_by_id(document_id)

        if not document:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document not found",
            )

        analysis = await get_red_flag_analysis(document_id)

        if not analysis:
            return {
                "document_id": document_id,
                "filename": document["filename"],
                "status": "pending",
                "summary": {
                    "total_findings": 0,
                    "critical": 0,
                    "high": 0,
                    "medium": 0,
                    "low": 0,
                },
                "findings": [],
                "message": (
                    "Red Flag analysis has not completed yet."
                ),
            }

        findings = analysis.get("findings", [])

        if not isinstance(findings, list):
            findings = []

        # Calculate severity counts from saved findings.
        severity_counts = {
            "critical": 0,
            "high": 0,
            "medium": 0,
            "low": 0,
        }

        for finding in findings:
            if not isinstance(finding, dict):
                continue

            severity = str(
                finding.get("severity", "low")
            ).strip().lower()

            if severity in severity_counts:
                severity_counts[severity] += 1

        summary = {
            "total_findings": len(findings),
            **severity_counts,
        }

        return {
            "document_id": document_id,
            "filename": document["filename"],
            **analysis,
            "summary": summary,
            "findings": findings,
        }

    except HTTPException:
        raise

    except Exception:
        logger.exception(
            "[red-flags] Failed to retrieve analysis"
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve Red Flag analysis.",
        )


# ============================================================
# DELETE DOCUMENT ENDPOINT
# ============================================================

@router.delete("/{document_id}")
async def delete_document_endpoint(document_id: str):
    """Delete a document and its database record."""

    try:
        document = await get_document_by_id(document_id)

        if not document:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document not found: {document_id}",
            )

        # Delete metadata from database.
        db_success = await db_delete_document(document_id)

        if not db_success:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to delete document from database",
            )

        # Delete the physical file.
        file_path = Path(document["file_path"])

        if file_path.exists():
            delete_file(file_path)

        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "status": "success",
                "message": (
                    f"Document deleted: {document['filename']}"
                ),
            },
        )

    except HTTPException:
        raise

    except Exception as exc:
        logger.exception(
            "[documents] Failed to delete document"
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete document: {str(exc)}",
        )
