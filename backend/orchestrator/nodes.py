
from __future__ import annotations

import asyncio
from typing import Any

from .state import OrchestratorState


def _get_results(state: OrchestratorState) -> dict[str, Any]:
    """Return a copy of the current agent results."""
    return dict(state.get("results", {}))


def _get_errors(state: OrchestratorState) -> list[dict[str, Any]]:
    """Return a copy of the current workflow errors."""
    return list(state.get("errors", []))


async def document_node(state: OrchestratorState) -> dict:
    """
    Run Document Agent.

    If document processing succeeds, update the API document status
    through the optional callback and allow the workflow to continue.
    """
    try:
        from backend.document_agent.pipeline import process_document

        result = await asyncio.to_thread(
            process_document,
            state["file_path"],
            state["document_id"],
            state.get("metadata"),
        )

        document_result = {
            "success": result.success,
            "message": result.message,
            "error": result.error,
        }

        results = _get_results(state)
        results["document"] = document_result

        if not result.success:
            errors = _get_errors(state)
            errors.append({
                "agent": "document",
                "error": (
                    result.error
                    or result.message
                    or "Document processing failed"
                ),
            })

            return {
                "results": results,
                "errors": errors,
                "status": "failed",
            }

        # Preserve the existing API behavior:
        # mark the document as indexed before running later agents.
        on_indexed = state.get("on_document_indexed")

        if on_indexed is not None:
            await on_indexed()

        return {
            "results": results,
            "status": "processing",
        }

    except Exception as exc:
        results = _get_results(state)
        errors = _get_errors(state)

        results["document"] = {
            "success": False,
            "error": str(exc),
        }

        errors.append({
            "agent": "document",
            "error": str(exc),
        })

        return {
            "results": results,
            "errors": errors,
            "status": "failed",
        }


async def extraction_node(state: OrchestratorState) -> dict:
    """
    Run Extraction Agent and store its financial extraction result.

    Extraction failure is recorded, but does not stop Red Flag Agent.
    """
    try:
        from backend.extraction_agent import extract_financials

        result = await asyncio.to_thread(
            extract_financials,
            state["file_path"],
            state["document_id"],
        )

        extraction_result = (
            result.to_dict()
            if hasattr(result, "to_dict")
            else result
        )

        results = _get_results(state)
        results["extraction"] = extraction_result

        return {
            "results": results,
        }

    except Exception as exc:
        results = _get_results(state)
        errors = _get_errors(state)

        results["extraction"] = {
            "success": False,
            "error": str(exc),
        }

        errors.append({
            "agent": "extraction",
            "error": str(exc),
        })

        return {
            "results": results,
            "errors": errors,
        }


async def red_flag_node(state: OrchestratorState) -> dict:
    """
    Run Red Flag Agent.

    The agent retains its existing database behavior.
    This node only stores its returned result in orchestrator state.
    """
    try:
        from backend.red_flag_agent.agent import run_red_flag_agent

        result = await run_red_flag_agent(
            file_path=state["file_path"],
            document_id=state["document_id"],
            filename=state.get("filename", ""),
        )

        results = _get_results(state)
        results["red_flag"] = result

        return {
            "results": results,
            "status": (
                "partial"
                if state.get("errors")
                else "completed"
            ),
        }

    except Exception as exc:
        results = _get_results(state)
        errors = _get_errors(state)

        results["red_flag"] = {
            "success": False,
            "error": str(exc),
        }

        errors.append({
            "agent": "red_flag",
            "error": str(exc),
        })

        return {
            "results": results,
            "errors": errors,
            "status": "partial",
        }
