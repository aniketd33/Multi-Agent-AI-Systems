
import asyncio
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch


# Add project root to Python import path
PROJECT_ROOT = Path(__file__).resolve().parents[2]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


from backend.orchestrator.graph import build_orchestrator


def fake_modules(
    document_success=True,
    extraction_success=True,
    red_flag_success=True,
):
    """Create mock agent modules for workflow testing."""

    calls = []

    # -------------------------------
    # Mock Document Agent
    # -------------------------------
    document_agent = ModuleType("backend.document_agent")
    document_pipeline = ModuleType(
        "backend.document_agent.pipeline"
    )

    def fake_process_document(*args, **kwargs):
        calls.append("document")

        return SimpleNamespace(
            success=document_success,
            message="Document processed",
            error=(
                None
                if document_success
                else "Document failed"
            ),
        )

    document_pipeline.process_document = fake_process_document

    # -------------------------------
    # Mock Extraction Agent
    # -------------------------------
    extraction_agent = ModuleType(
        "backend.extraction_agent"
    )

    def fake_extract_financials(*args, **kwargs):
        calls.append("extraction")

        if not extraction_success:
            raise RuntimeError("Extraction failed")

        return {
            "revenue": [],
            "expenses": [],
            "net_profit": [],
        }

    extraction_agent.extract_financials = fake_extract_financials

    # -------------------------------
    # Mock Red Flag Agent
    # -------------------------------
    red_flag_agent = ModuleType("backend.red_flag_agent")
    red_flag_module = ModuleType(
        "backend.red_flag_agent.agent"
    )

    async def fake_run_red_flag_agent(**kwargs):
        calls.append("red_flag")

        if not red_flag_success:
            raise RuntimeError("Red Flag failed")

        return {
            "status": "completed",
            "summary": {
                "total_findings": 0,
            },
            "findings": [],
        }

    red_flag_module.run_red_flag_agent = (
        fake_run_red_flag_agent
    )

    modules = {
        "backend.document_agent": document_agent,
        "backend.document_agent.pipeline": document_pipeline,
        "backend.extraction_agent": extraction_agent,
        "backend.red_flag_agent": red_flag_agent,
        "backend.red_flag_agent.agent": red_flag_module,
    }

    return modules, calls


async def run_test(
    test_name,
    document_success=True,
    extraction_success=True,
    red_flag_success=True,
):
    """Execute one isolated orchestrator test."""

    modules, calls = fake_modules(
        document_success=document_success,
        extraction_success=extraction_success,
        red_flag_success=red_flag_success,
    )

    graph = build_orchestrator()

    initial_state = {
        "document_id": "test-document-001",
        "file_path": "dummy.pdf",
        "filename": "dummy.pdf",
        "metadata": {},
        "results": {},
        "errors": [],
        "status": "processing",
    }

    with patch.dict(sys.modules, modules):
        final_state = await graph.ainvoke(initial_state)

    print(f"\n{test_name}")
    print("Calls:", calls)
    print("Status:", final_state.get("status"))
    print("Errors:", final_state.get("errors", []))

    return final_state, calls


async def main():

    # Test 1: All agents succeed
    state, calls = await run_test(
        "SUCCESS",
    )

    assert calls == [
        "document",
        "extraction",
        "red_flag",
    ]

    assert state["status"] == "completed"
    assert state["errors"] == []

    # Test 2: Document Agent fails
    state, calls = await run_test(
        "DOCUMENT FAILURE",
        document_success=False,
    )

    assert calls == ["document"]
    assert state["status"] == "failed"
    assert len(state["errors"]) == 1

    # Test 3: Extraction Agent fails
    state, calls = await run_test(
        "EXTRACTION FAILURE",
        extraction_success=False,
    )

    assert calls == [
        "document",
        "extraction",
        "red_flag",
    ]

    assert state["status"] == "partial"
    assert any(
        error["agent"] == "extraction"
        for error in state["errors"]
    )

    # Test 4: Red Flag Agent fails
    state, calls = await run_test(
        "RED FLAG FAILURE",
        red_flag_success=False,
    )

    assert calls == [
        "document",
        "extraction",
        "red_flag",
    ]

    assert state["status"] == "partial"
    assert any(
        error["agent"] == "red_flag"
        for error in state["errors"]
    )

    print("\n" + "=" * 45)
    print("ALL ORCHESTRATOR TESTS PASSED")
    print("=" * 45)


if __name__ == "__main__":
    asyncio.run(main())
