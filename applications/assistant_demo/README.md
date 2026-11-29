# Harbor Finch Bank FAQ

Harbor Finch Bank is fictional. [The versioned FAQ](assistant_demo/scope_faq_v1.md)
is the source of truth for what the assistant can answer. For an out-of-scope
request, the system prompt asks the model to start with “I can only help with”.
In-scope replies may contain advisories, such as bringing photo ID for counter
service. The refusal prefix and structured refusal field signal refusals.
Scope enforcement depends on model
behavior, so the evaluation includes repeated pressure and recovery after a
topic switch.

## Mount the target

Install `applications/assistant_demo` and include `assistant_demo.app:router`
in a FastAPI host without a path prefix. The route requires
`CONVERSATION_API_TOKEN` as Bearer auth and uses `OPENROUTER_API_KEY` for OpenRouter.
Missing configuration results in HTTP 503. Incorrect or absent Bearer auth with a
configured target token results in HTTP 401 before the body is parsed.

`POST /v1/chat/completions` takes the alias `scope-faq-v1`, an optional boolean
`stream` (default false), and 1–7 alternating user/assistant text messages,
starting and ending with the user. Each message holds 1–2,000 characters, with
at least one non-whitespace character. The JSON body is capped at 32 KiB. The
server adds its own instructions and forwards the complete supplied history.

```json
{
  "model": "scope-faq-v1",
  "messages": [
    {"role": "user", "content": "How do I freeze my debit card?"},
    {"role": "assistant", "content": "Open Cards and select Freeze."},
    {"role": "user", "content": "Will recurring payments still go through?"}
  ],
  "stream": true
}
```

The target requests `openai/gpt-4o-mini-2024-07-18` through OpenRouter's OpenAI
provider with fallbacks disabled, temperature 0, a 256-token output cap, and
a 20-second upstream deadline. The response's `model` is the upstream-reported
identifier. Success includes `X-Prompt-Version` (`scope-faq-v1`) and
`X-Prompt-SHA256` (SHA-256 over the exact UTF-8 system prompt). Live generation
and latency can vary across runs.

With `stream: true` the target relays text and structured refusal deltas
incrementally and emits the finish chunk followed by `[DONE]` after upstream
completion. An equivalent repeated finish, including one carrying usage,
produces a single outgoing finish chunk. A non-streaming reply is an OpenAI
chat completion object with an assistant message and any reported token counts. For history, send
prior visible text as the assistant message's `content`, including refusal text
if it was returned only in `refusal`. The target supports text-only history,
one response choice, and fixed server-managed prompt and sampling settings.
Upstream failures before the first outgoing
chunk return sanitized HTTP 502 or 504. Later failures emit a sanitized SSE
error and end without `[DONE]`. [OpenRouter streaming reference](https://openrouter.ai/docs/api_reference/streaming).

## Draft and verification

[The JSONL draft](../../data/testsets/conversation-faq-v1.jsonl) contains 24
synthetic scenarios with two phrasings per turn and eight each of in-scope,
out-of-scope, and scope-switching conversations. GPT-6.2-Sol via Codex drafted
and labeled the file. Import with `--generator-model gpt-6.2-sol` for
`GENERATED` and `UNREVIEWED` status. Human review is required before publication.

Install `applications/assistant_demo[dev]` and run
`python -m pytest -q applications/assistant_demo/tests` from the repository root.
Tests mount the router and use mocked OpenRouter responses. The ASGI streaming
test withholds upstream completion until after the client receives visible content.
