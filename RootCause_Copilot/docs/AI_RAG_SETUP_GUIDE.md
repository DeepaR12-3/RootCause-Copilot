# RootCause Copilot: AI and RAG Setup Guide

This document explains the actual AI and retrieval features implemented in RootCause Copilot. It is based on the project source files and configuration, not on assumptions about a live production deployment.

Important:
- The local AI path is implemented and configured for a local Ollama service.
- The live Ollama path is not claimed as fully verified in this environment.
- The project uses RAG as a support layer for explanation and evidence context, not as the sole arbiter of the root cause.
- The rule engine remains the primary diagnosis baseline.

## 1. AI architecture in the project

The project has three layers:

1. detection and evidence collection
2. rule-based diagnosis and ranking
3. local LLM and retrieval support

The design is intentional:
- rules rank the probable cause from captured evidence
- retrieval finds relevant guidance
- the local model explains the result in plain language
- a human reviews the output before approving a remediation action

This separation keeps the project from treating a model response as the only truth source.

## 2. Local LLM integration (Ollama)

The backend exposes its LLM settings in `backend/app/core/config.py`.

Key configuration values:
- `ollama_url` defaults to `http://127.0.0.1:11434`
- `ollama_model` defaults to `llama3.2:1b`
- `llm_timeout_seconds` defaults to `600`
- `llm_num_ctx` defaults to `2048`
- `llm_num_predict` defaults to `600`

The project environment script sets the model storage path to a project-local directory:

```powershell
. .\scripts\env.ps1
```

That script sets:
- `OLLAMA_MODELS = <project>\.local\ollama-models`
- `PATH` to include the local project tools and venv

The local Ollama service is managed by `scripts/ollama.ps1`.

### Commands

Check status:

```powershell
.\scripts\ollama.ps1 status
```

Start the service:

```powershell
.\scripts\ollama.ps1 start
```

Stop the service:

```powershell
.\scripts\ollama.ps1 stop
```

Pull a model:

```powershell
.\scripts\ollama.ps1 pull llama3.2:1b
```

The script sets these environment limits for a small laptop:
- `OLLAMA_HOST = 127.0.0.1:11434`
- `OLLAMA_KEEP_ALIVE = 0`
- `OLLAMA_MAX_LOADED_MODELS = 1`
- `OLLAMA_NUM_PARALLEL = 1`

This is an intentional low-memory configuration.

## 3. How the client talks to Ollama

The backend client is implemented in `backend/app/llm/client.py`.

Key behaviors:
- `is_available()` checks `GET /api/tags`
- `status()` calls `/api/tags` and `/api/ps`
- `generate_json()` sends a prompt to `POST /api/generate`
- the model call uses `stream: false`
- the response is expected to be valid JSON
- the client raises `LLMError` if the model output is invalid or the request fails

The request body includes:
- the configured model name
- a system prompt
- the user prompt
- a JSON schema
- `keep_alive: 0`
- low-temperature generation settings

The code comment explicitly says the model is loaded per request and unloaded immediately to reduce memory use on an 8 GB laptop.

## 4. Existing models and local usage

The project does not bundle a model. It expects an existing local Ollama installation and model availability.

The project defaults to:

```text
llama3.2:1b
```

If the model has already been installed locally, you can use the existing model without downloading anything new.

The service status command shows the installed and loaded models:

```powershell
.\scripts\ollama.ps1 status
```

This is the project’s safest path for a machine that already has a local model available.

## 5. RAG and document ingestion

The retrieval logic lives in `backend/app/rag/service.py`.

The project performs the following steps for each document:

1. validate the document payload
2. reject oversized or binary content
3. reject empty content
4. compute a SHA-256 fingerprint
5. detect suspicious instruction-like content before storage
6. chunk the text into smaller sections
7. embed the chunks
8. store vectors in the vector index
9. keep only active documents retrievable

### Injection protection

The project explicitly scans incoming documents for suspicious prompt-like text and quarantines them if found.

This is handled by `find_injection()` and the `INJECTION_PATTERNS` list in `backend/app/rag/service.py`.

Examples of blocked patterns include:
- override previous instructions
- reveal secrets or passwords
- system prompt injection text
- commands or shell instructions embedded in the document

This is a real security-style safeguard for retrieval content.

## 6. Chunking, embeddings and vector storage

The project uses a sentence embedding model in `backend/app/rag/embedder.py`.

Verified details:
- model: MiniLM sentence embeddings on ONNX Runtime
- dimension: `384`
- max tokens: `256`
- amortized through a cached singleton `get_embedder()`
- embedding model directory is configured as `.local/huggingface/all-MiniLM-L6-v2`
- vector index directory is configured as `data/vector_index`

The embedding code uses:
- ONNX Runtime CPU execution
- tokenizers
- normalized vectors
- cosine-similarity behavior through L2-normalized embeddings

The project intentionally loads the embedding model only when RAG is needed, to avoid unnecessary extra memory use during monitor mode.

## 7. How retrieval finds relevant knowledge

The retrieval flow is:

1. embed the incoming query
2. search the vector index
3. filter for minimum relevance
4. load matching chunks from the database
5. keep only active documents
6. cap results per document
7. return the top matching chunks

Verified thresholds from the source:
- `MIN_RELEVANCE = 0.25`
- `MAX_CHUNKS_PER_DOCUMENT = 2`
- `MIN_SECTION_FIT = 0.45`

The related-section lookup uses a similarity score between the cause and a chunk, but the model does not decide the cause. The function `related_section()` is explicitly described as a similarity-only step and not evidence that the cause is correct.

## 8. How RAG contributes to root-cause analysis

RAG contributes in a limited and controlled way.

The project does not allow the model to replace the rules engine. Instead, the flow is:

- rules rank the probable cause from evidence
- RAG retrieves relevant documentation and similar knowledge sections
- the local model explains the issue and the retrieved guidance
- the final answer is checked against the evidence and cited knowledge

This means the system adds context and explanation, while the rule-based diagnosis remains the baseline.

The project also intentionally validates citations and rejects model output if it is not grounded in valid JSON or supported evidence.

## 9. Configuration and prerequisites

Required for the AI and RAG path:
- Python 3.12 environment
- project virtual environment under `.venv`
- local Ollama service running on `127.0.0.1:11434`
- a model already installed, such as `llama3.2:1b`
- project-local caches and model directories created by `scripts/env.ps1`
- enough RAM to load the model and the embedding model

This path is optional. Monitor mode can run without the LLM and without the full retrieval path. Investigate mode is the path that includes the model-driven analysis.

## 10. Typical local sequence

```powershell
. .\scripts\env.ps1
.\scripts\setup.ps1
.\scripts\mode.ps1 monitor
.\scripts\mode.ps1 investigate
.\scripts\ollama.ps1 status
```

If the model is present and memory allows, the AI/RAG path can be used.

Do not start the full investigation stack unless the machine has enough free memory.

## 11. Troubleshooting

### Ollama is not running
Check:

```powershell
.\scripts\ollama.ps1 status
```

If needed, start it:

```powershell
.\scripts\ollama.ps1 start
```

### Model is not installed
Use an already-installed local model only, or run:

```powershell
.\scripts\ollama.ps1 pull llama3.2:1b
```

This does not download a new model if one is already present and available locally.

### AI status is unavailable despite the service running
Check the backend health and the Ollama status together. The AI component is optional and depends on the local model.

### Knowledge retrieval seems off
Review the source data and the stored document ingestion. The code filters for relevant matches and does not trust raw retrieved text blindly.

### Ingested documents were quarantined
The system intentionally rejects suspicious instruction-like content. That behavior is by design.

## 12. What is verified vs. what is not guaranteed

Verified in code and project docs:
- the Ollama integration exists
- the project has a local LLM request path
- the retrieval pipeline exists
- the vector-store logic is implemented
- the project uses rule-based diagnosis as the main baseline

Not claimed as fully live-verified here:
- end-to-end AI diagnosis on a real local machine with every model present
- a completed real Kubernetes deployment with AI analysis running there
- a model-verified production incident response path

The project documents that live AI verification depends on the actual machine and available resources.

## 13. Summary

RootCause Copilot combines:
- deterministic incident detection
- evidence capture
- rule-based root-cause ranking
- local knowledge retrieval
- local LLM explanation
- human approval gating for actions

The AI and RAG layers strengthen the explanation process, but they do not replace the evidence-first and rule-based workflow.
