# Architecture

```mermaid
flowchart LR
    U[User] <--> UI[Local web UI]
    UI <--> API[FastAPI orchestrator]
    API <--> STT[Speech in and out]
    API <--> K["Hey Jarvis: local, off by default"]
    API <--> M["Model: Groq for synthetic data, local Ollama for private data"]
    API --> P{Policy layer}
    P -->|allowed read| T[Typed tools]
    P -->|write or send| A[Approval screen]
    A -->|approved| T
    T --> F[Files and apps]
    T --> W["Web search: Tavily, only when the user asks"]
    T -.->|planned| G[Email and calendar]
    API --> DB[(SQLite and audit log)]
```

Data sent to a hosted provider (Groq) includes your prompts and any file or email text used to answer them, so only synthetic data goes there. With the local model, web search sends only the user's search words to Tavily. If the user also turns on Groq for search answers, those words and the public results go to Groq. Web text reaches a model without tools, files or chat history.

Real email, client data and private files go only to the local model (Ollama). Keep sensitive folders off the allow list.

## Proposed layout (created phase by phase)
```
backend/app/    api, model, policy, tools, voice, web, audit
frontend/       chat page
tests/          unit, permission, prompt-injection
docs/
```
