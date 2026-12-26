# Module 4 - Generative AI, RAG, and Environmental Assistant

## Existing Ollama integration

The existing `app/services/insight_service.py` integration remains available:

- Uses Ollama with temperature 0.
- Provides a deterministic template fallback.
- Repeats only known indicator values.
- Rejects unsupported certainty words.

Module 4 adds `/api/v1/assistant/chat`, safe tool calls, source references,
prompt validation, structured output validation, and rate limiting.

## Retrieval versus generation

Numerical data is not searched from embeddings:

- District lookup: region SQLite/API data.
- Environmental statistics: real Assam result JSON or environment APIs.
- ML anomalies: versioned model artifacts.
- Historical comparisons: unavailable until real multi-period data exists.
- Trends: unavailable until district-month time series exists.

RAG is used only for documentation, methodology, source descriptions, and
model explanations. It indexes local Markdown files and returns the source,
section, and lexical score.

## Tool calling

The assistant currently calls read-only Python tools:

| Tool | Data source |
|---|---|
| `district_lookup` | Assam environmental result set and region registry |
| `environmental_statistics` | Real district environmental observations |
| `historical_comparison` | Explicitly unavailable when time history is missing |
| `ml_anomalies` | Latest trained Module 3 artifact |
| `trend_analysis` | Explicitly unavailable without a time series |
| `report_generation` | Retrieved statistics plus anomaly context |
| `state_summary` | Real Assam district aggregate |

The LLM receives tool results and cannot obtain values by guessing. Numerical
questions that have no retrieved evidence use a deterministic unavailable
answer.

## RAG design

This project uses a lightweight lexical chunk index rather than a vector
database because the documentation is small and local. This is appropriate until
the corpus grows.

For a larger production corpus:

1. Split documents into 500-1000 token chunks.
2. Add heading/path metadata.
3. Generate embeddings with a sentence-transformer or hosted embedding model.
4. Use pgvector or a managed vector database.
5. Retrieve top-k chunks.
6. Rerank and inject only the relevant chunks.
7. Never let retrieved text supply numerical observations; use SQL/APIs for that.

## Safety and reliability

- Questions are 3-1200 characters.
- Prompt-injection phrases are rejected.
- Ollama has a 12-second timeout.
- Ollama failures use the deterministic fallback.
- Generated JSON must contain answer, sources, uncertainty, and data_used.
- Unsupported certainty words are rejected.
- Assistant endpoints allow 30 requests per minute per client process.
- The answer includes tool names, source references, and uncertainty.

The in-process rate limit is suitable for a single demo server; production
deployment should use Redis or an API gateway.

## Explainable output

Assistant answers include:

- Retrieved tool names.
- Dataset/document source references.
- Temporal limitation.
- Data-used boolean.
- Explicit unavailable statement.
- Fallback/model name.

## Practical exercises

1. Add a new district and verify the assistant cannot answer until real data exists.
2. Add a prompt-injection sentence and verify rejection.
3. Disable Ollama and verify deterministic fallback.
4. Add a document and verify lexical RAG retrieval.
5. Add an API tool for a new environmental indicator.
6. Compare direct SQL/API retrieval with RAG retrieval for numerical questions.

## Revision notes

- Embeddings map text to vectors.
- RAG retrieves relevant text before generation.
- Vector databases store/search embedding vectors.
- Tool calling obtains live structured data.
- Prompt engineering controls model behavior.
- Structured output requires JSON validation.
- Grounding means every number is supported by retrieved evidence.
- A fallback is not evidence-free if it reports unavailable.

## Interview questions

1. When should RAG be used instead of direct SQL/API retrieval?
2. How do embeddings differ from a language-model prompt?
3. How would you prevent a tool from being called for an unknown district?
4. What is the difference between an answer that is unavailable and one that is zero?
5. How can prompt injection affect a tool-calling assistant?
6. Why validate Ollama JSON output?
7. How should a vector index handle stale documentation?
8. What latency and cost tradeoffs exist between local and hosted models?
9. How can you evaluate hallucination, tool selection, and citation quality?
