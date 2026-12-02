
from typing import Any, Awaitable, Callable, TypedDict


class OrchestratorState(TypedDict, total=False):
    document_id: str
    file_path: str
    filename: str

    metadata: dict[str, Any]

    results: dict[str, Any]
    errors: list[dict[str, Any]]

    status: str

    # API callback: mark document as indexed after Document Agent succeeds.
    on_document_indexed: Callable[[], Awaitable[None]]
