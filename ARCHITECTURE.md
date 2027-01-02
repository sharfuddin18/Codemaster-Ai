# Architecture

```text
ai.ps1 / terminal screen / browser / MCP
                 |
              FastAPI  (backend/app/main.py)
                 |
   routes/generation.py: ask, generate, fix, review, explain
      |              |                |
 services/       services/         llm/
 knowledge.py    memory.py         routing.py -> factory.py -> providers/
 (your files)    (conversation)    (choose)      (installed?)  (Ollama)
```

## A code request, step by step

1. `ModelRouter` picks a model. `llm/installed.py` checks that Ollama has it. An automatic choice falls back to an installed model; a model the user named is never swapped.
2. The file library is searched. Only matches above `RELEVANCE_MIN_CODE`, or ones containing a name used in the request, are kept.
3. The prompt is built from short base rules, the detailed rules for that subject, remembered facts, the recent conversation (only when the request refers back to it) and the matching files.
4. The answer's code is taken out of any surrounding text. Python is checked for syntax and undefined names, and one failed check is sent back to the model.
5. The turn is saved to memory. The reply lists the files that were read and which of them were cited.

## File library (RAG)

- `data/sources.json` lists the learned folders. `data/index.db` (SQLite) caches each file's hash and vectors, so only changed files are read again. Changing `EMBED_MODEL` rebuilds it.
- `utils/vector_engine.py` cuts files into overlapping pieces of up to 35 lines and holds their vectors in a FAISS index.
- `utils/embeddings.py` gets the vectors from `nomic-embed-text` in Ollama. An error is reported; there is no silent fallback.
- `services/hybrid_retriever.py` combines meaning (vectors) with exact words (BM25).

## Memory

`data/memory.db` (SQLite) holds conversation turns per session and facts the user asked to keep.

## Design rules

- Everything the program writes goes in `data/`.
- Prompts stay short: a laptop reads about 20 tokens a second.
- Problems are reported, never hidden behind a made-up answer or a success message.
- The server listens on 127.0.0.1. Other addresses need an `API_KEY`.
- Model output is never run.
