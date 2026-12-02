# Document Agent — Document Processing + AI Pipeline

Part of the **Multi-Agent Financial Research System**.

The Document Agent converts financial documents (PDF, DOCX, and TXT) into searchable vector data so that other AI agents in the system can retrieve relevant passages for financial research and analysis.

---

## 1. Current Status: Core Pipeline Implemented

The Document Agent includes the following capabilities:

- Environment-based configuration.
- Public document-processing and retrieval functions.
- PDF, DOCX, and TXT text extraction.
- Financial-text cleaning and preprocessing.
- Character-based text chunking with overlap.
- Sentence Transformers-based embedding generation.
- Persistent ChromaDB vector indexing.
- Similarity search and document-specific retrieval.
- Metadata management.
- Safe document re-indexing.
- Automated unit and end-to-end tests.

A real offline integration smoke test has passed using `all-MiniLM-L6-v2` and real ChromaDB with a synthetic TXT document.

**Testing note:** This smoke-test result does not claim that PDF or DOCX has passed a real end-to-end integration test.

---

## 2. Folder Structure

```text
backend/document_agent/
│
├── __init__.py             # Package marker and public API exports
├── config.py               # Environment-based configuration
├── exceptions.py           # Custom exception classes
├── models.py               # Dataclasses: Chunk, ChunkMetadata, etc.
├── extractors.py           # PDF/DOCX/TXT text extraction
├── cleaner.py              # Financial text cleaning
├── chunker.py              # Text chunking with overlap
├── embedder.py             # Sentence Transformers embeddings
├── vector_store.py         # ChromaDB setup, storage, retrieval
├── pipeline.py             # Orchestrates process_document()
├── seed_loader.py          # Processes seed financial documents
├── requirements.txt        # Module-local dependencies
├── README.md               # Documentation
├── .gitignore              # Ignore rules
│
├── data/
│   ├── seed_documents/     # Approved seed financial documents
│   └── vector_db/          # Persistent ChromaDB storage
│
└── tests/
    ├── test_chunker.py
    ├── test_cleaner.py
    ├── test_embedder.py
    ├── test_extractors.py
    ├── test_pipeline.py
    └── test_vector_store.py
```

---

## 3. Technology Stack and Dependencies

| Package / Technology | Purpose |
|---|---|
| Python | Core programming language |
| sentence-transformers | Generate vector embeddings |
| all-MiniLM-L6-v2 | Initial embedding model |
| ChromaDB | Persistent vector database and similarity search |
| PyPDF | PDF text extraction |
| python-docx | DOCX extraction, including paragraphs and tables |
| pytest | Automated testing |
| Python built-in open() | TXT file extraction |

### Installation

Install the module dependencies from the project root:

```bash
python -m pip install -r backend/document_agent/requirements.txt
```

The version pins in `requirements.txt` are recommended minimums.

---

## 4. Document Processing Architecture

The Document Agent converts unstructured financial documents into searchable vector representations.

### Processing Workflow

```text
        Financial Document
          (PDF / DOCX / TXT)
                 |
                 v
          Text Extraction
                 |
                 v
       Text Cleaning and Preprocessing
                 |
                 v
           Text Chunking
                 |
                 v
         Embedding Generation
                 |
                 v
          ChromaDB Indexing
                 |
                 v
           Vector Storage
                 |
                 v
          Similarity Search
                 |
                 v
       Relevant Text Retrieval
                 |
                 v
          Other AI Agents
```

### Step 1: Document Extraction

The system supports three document formats:

- **PDF:** Text extraction using PyPDF.
- **DOCX:** Extraction of paragraphs and tables using python-docx.
- **TXT:** Extraction using Python's built-in file handling.

The extracted text is passed to the cleaning and preprocessing stage.

### Step 2: Text Cleaning and Preprocessing

Financial text is cleaned before chunking.

The cleaning process is designed to preserve important financial information, including:

- Revenue and expenses.
- Profit and loss values.
- Financial ratios.
- Reporting periods and dates.
- Company-specific financial terminology.

### Step 3: Text Chunking

The extracted text is divided into smaller chunks to make embedding generation and semantic retrieval more efficient.

**Chunking Strategy: Character-Based Chunking with Overlap**

| Parameter | Default Value |
|---|---:|
| Chunk size | 1000 characters |
| Chunk overlap | 200 characters |
| Chunking approach | Character-based |
| Configuration | Environment variables |

**Why is overlap used?**

When a document is divided into separate chunks, important contextual information may otherwise be lost at chunk boundaries.

A 200-character overlap preserves some content from the previous chunk in the next chunk. This helps maintain contextual continuity during retrieval.

### Chunking Example

```text
Chunk 1: Characters 1–1000

Chunk 2: Characters 801–1800

Chunk 3: Characters 1601–2600
```

The overlapping characters help preserve context between consecutive chunks.

### Step 4: Embedding Generation

The system uses Sentence Transformers to convert text chunks into numerical vector representations.

**Initial Embedding Model:** `all-MiniLM-L6-v2`

Key characteristics:

- Generates 384-dimensional embeddings.
- Converts text into numerical vector representations.
- Supports semantic similarity search.
- Can run locally once the model is available.

Each generated embedding is validated against the actual embedding dimension of the loaded model.

### Step 5: Vector Storage

ChromaDB is used as the persistent vector database.

It stores:

- Extracted text chunks.
- Vector embeddings.
- Associated document metadata.

The default collection name is:

```text
financial_documents
```

Persistent storage is configured through the `DA_CHROMA_PERSIST_DIR` environment variable.

### Step 6: Similarity Search and Retrieval

When a query is submitted, the system searches for semantically relevant document chunks.

Example:

```python
hits = search_documents(
    "What was the operating margin in 2024?",
    document_id="doc_2026_0001",
    top_k=5
)
```

The system retrieves the top five relevant results belonging to the specified document.

These retrieved passages can then be used by other AI agents for financial research and analysis.

---

## 5. Configuration

All configuration settings are managed through environment variables with sensible default values.

| Environment Variable | Default Value | Description |
|---|---|---|
| `DA_EMBEDDING_MODEL` | `all-MiniLM-L6-v2` | Sentence Transformers model name |
| `DA_EMBEDDING_DIMENSION` | `384` | Expected embedding dimension |
| `DA_CHROMA_COLLECTION` | `financial_documents` | ChromaDB collection name |
| `DA_CHROMA_PERSIST_DIR` | `.../data/vector_db` | Persistent vector storage path |
| `DA_CHUNK_SIZE` | `1000` | Chunk size in characters |
| `DA_CHUNK_OVERLAP` | `200` | Overlapping characters between chunks |

All settings have default values, so environment variables do not need to be explicitly configured for basic usage.

---

## 6. Public API

The Document Agent exposes two primary public functions:

1. `process_document()`
2. `search_documents()`

### Importing the Functions

```python
from document_agent import process_document, search_documents
```

### A. Process a Document

```python
result = process_document(
    file_path="path/to/report.pdf",
    document_id="doc_2026_0001",
    metadata={
        "company_name": "Acme Corp",
        "document_type": "10-K"
    }
)
```

The processing result contains:

- `success`
- `document_id`
- `pages_extracted`
- `chunks_generated`
- `chunks_indexed`
- `message`
- `error`

### B. Search Documents

```python
hits = search_documents(
    "What was the operating margin in 2024?",
    document_id="doc_2026_0001",
    top_k=5
)
```

The function returns a list of `SearchResult` objects containing:

- Retrieved text.
- Associated metadata.
- Similarity score.

---

## 7. FastAPI Integration

The Document Agent is designed as a standalone Python library.

It does not directly implement HTTP endpoints or import FastAPI.

The main application's FastAPI backend is responsible for:

1. Receiving uploaded documents.
2. Saving uploaded files to disk.
3. Generating unique document IDs.
4. Calling `process_document()` to initiate document processing.
5. Returning processing information through HTTP responses.

### Example Integration

```python
result = process_document(
    file_path=saved_file_path,
    document_id=document_id,
    metadata=document_metadata
)
```

The FastAPI application handles the HTTP layer, while the Document Agent handles document extraction, preprocessing, chunking, embeddings, indexing, and retrieval.

This separation makes the Document Agent independently testable and reusable.

---

## 8. Key Design Decisions

### 8.1 Metadata None-Stripping

`ChunkMetadata.to_storage_dict()` removes fields with `None` values before a record is written to ChromaDB.

Only available metadata fields are stored, while the in-memory metadata retains `None` values for traceability.

### 8.2 Safe Re-Indexing

When a document is processed again:

- Replacement chunks are prepared and inserted first.
- Existing chunks belonging to the same `document_id` are removed afterward.
- Chunks belonging to other documents are never deleted.

This prevents accidental deletion of unrelated document data during re-indexing.

### 8.3 Embedding Dimension Validation

Embedding dimensions are validated at two levels:

**Primary validation:**

The actual embedding dimension is obtained at runtime from the loaded Sentence Transformers model using:

```python
model.get_sentence_embedding_dimension()
```

Every generated embedding is validated against this actual dimension.

**Additional validation:**

The configured `DA_EMBEDDING_DIMENSION` is checked against the model's actual dimension to identify configuration or model-name mismatches early.

If either validation fails, an `EmbeddingDimensionError` is raised.

### 8.4 Page Information

Page information is preserved wherever available, particularly for PDF documents.

When page information is unavailable, such as for DOCX documents, the page field remains `None` rather than containing fabricated information.

### 8.5 Single ChromaDB Collection

The system uses a single ChromaDB collection for financial documents.

Document-specific isolation is achieved through metadata filtering:

```python
where={"document_id": document_id}
```

Separate collections are not created for individual documents.

### 8.6 No Fabricated Metadata

Optional metadata fields remain `None` when the information genuinely does not exist.

The system does not generate artificial metadata values.

### 8.7 Seed Documents

Seed documents are not downloaded or created without explicit approval.

---

## 9. Verification and Testing

Automated tests are present for:

- Text chunking.
- Text cleaning.
- Embedding generation.
- Document extraction.
- Processing pipeline.
- Vector storage and retrieval.

### Offline Integration Smoke Test

A real offline integration smoke test was performed using:

- `sentence-transformers/all-MiniLM-L6-v2`
- Real Sentence Transformers embeddings.
- Real ChromaDB.
- A synthetic TXT document.
- Temporary persistent storage.
- Document-ID-filtered similarity search.

The smoke test successfully verified:

1. TXT document extraction.
2. Text chunk generation.
3. 384-dimensional embedding generation.
4. Chunk indexing in ChromaDB.
5. Retrieval of synthetic revenue-related content.

**Testing limitation:** PDF and DOCX extraction are implemented, but this smoke-test result does not establish successful real end-to-end integration testing for those formats.

---

## 10. Phase Roadmap

| Phase | Description | Status |
|---|---|---|
| 1 | Skeleton and architecture | Completed |
| 2 | Dependency selection and project setup | Completed |
| 3 | PDF/DOCX/TXT extraction | Implemented |
| 4 | Text cleaning and preprocessing | Implemented |
| 5 | Text chunking | Implemented |
| 6 | Embedding generation | Implemented |
| 7 | ChromaDB setup and persistent storage | Implemented |
| 8 | Chunk, embedding, and metadata indexing | Implemented |
| 9 | Similarity search and retrieval | Implemented |
| 10 | Seed company document processing | Planned |
| 11 | Unit and end-to-end testing | Tests present; further integration verification required |
| 12 | Documentation and integration instructions | In progress |

---

## 11. Conclusion

The Document Agent provides the document ingestion and retrieval foundation for the Multi-Agent Financial Research System.

By combining document extraction, financial-text preprocessing, character-based chunking, Sentence Transformers embeddings, and persistent ChromaDB storage, it converts unstructured financial documents into searchable information.

The retrieved document passages can be consumed by downstream AI agents to support financial analysis, research, and business insights.

The module is designed to remain independent of the main application's HTTP layer, making it reusable, testable, and easier to integrate with different application components.
