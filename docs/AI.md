# Local AI: behavior, configuration and limits

## Three implemented functions

**Request-to-filter interpretation.** A recruiter enters a request. Ollama receives a constrained JSON schema and returns proposed job-related filters. The server validates the schema, resolves countries/cities/sources against its database and surfaces ambiguous/unrecognized locations. The user reviews the filters before search. The model never sends executable SQL, changes permissions or invokes recruitment actions.

**Semantic retrieval.** The worker embeds the profile search document using the configured 768-dimensional model. PostgreSQL stores the vector and document hash. Similarity retrieval returns up to 50 results subject to the reviewed structured filters. A vector distance is not a calibrated probability of hiring success or candidate quality. Exact skill constraints still require explicit candidate skill membership; merely mentioning a skill somewhere in a file does not silently certify it.

**Resume summary draft.** A ready extracted document can be summarized. Listed skill evidence must be an exact text excerpt from that version; unsupported skill evidence is dropped. This does not prove the narrative summary is entirely correct. Every generated summary is marked for human review and tied to the source version/model/time. The system does not automatically overwrite verified profile data or make a hiring decision.

## No-model fallback

Structured keyword/filter search does not depend on Ollama. When AI is disabled or unavailable, request interpretation uses a limited rule parser for known skill names, some experience ranges, notice days, work mode, locations and source labels. The UI reports the fallback. Complex or multilingual requests may not parse reliably; review/manual filters are mandatory, not optional polish.

## Privacy and security boundaries

Compose runs Ollama with cloud features disabled, without a public port. Application calls reject cloud-labeled model names and use a fixed administrator-configured endpoint. This does not replace VM firewall/egress policy or review of downloaded models. Changing `OLLAMA_URL` to another server changes where data is sent.

Resume content and recruiter prompts are untrusted. Schema validation, explicit task prompts and a deny-pattern check for common protected-attribute requests reduce risk; they are not a proof against every prompt injection or discriminatory proxy, particularly across languages. There is no tool-calling agent, browsing, arbitrary code execution or generated SQL. The product is for human-led recruiting, not autonomous selection/rejection. Avoid using protected or irrelevant personal characteristics; organization policy and legal review remain necessary.

## Deliberate bounds

Input to summary generation is capped at the first 18,000 characters of extracted text. Embedding input is capped at 16,000 characters and allows model truncation. Extraction itself is bounded by file size, page count, text length and subprocess limits. Long resumes can lose context; inspect the original/text and do not assume a generated summary covers every page. Image-only PDFs and binary DOC text are not handled by a hidden paid OCR service.

Changing the embedding model invalidates the index. Reindex explicitly and wait for successful work items before interpreting a sparse semantic result as absence of candidates. Model unavailability, skipped/failed scans, archived profiles and stale vector hashes affect index coverage.

## Operational setup

Default configured model names are `qwen2.5:7b` for structured generation and `nomic-embed-text` for 768-dimensional embeddings. Pull them locally, review their provider licenses and test structured outputs with representative redacted resumes. Models are not included in the ZIP, and this environment did not run them. No paid AI API key is required; VM resources, electricity and model storage are not free. CPU-only latency is workload-dependent and was not benchmarked.

Provider references:
- https://docs.ollama.com/faq
- https://docs.ollama.com/capabilities/structured-outputs
- https://docs.ollama.com/api/embed
- https://ollama.com/library/qwen2.5
- https://ollama.com/library/nomic-embed-text
