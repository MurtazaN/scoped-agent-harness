# Jetstream2 provider: design

**Intent.** Add Jetstream2's free inference service as a model host, so the study no longer depends on the Gemini free tier (500 requests a day).

**Goals.**
- Add four `MODELS` keys, each named exactly as its Jetstream model ID: `gpt-oss-120b`, `qwen-3.8-27b`, `gemma-4-31b-it`, `muse-glimmer`.
- Make `run_eval.py --model` default to `qwen-3.8-27b`.
- Make `JUDGE_MODEL` default to `gpt-oss-120b`.

**Non-goals.** Tests are not touched (the user's instruction). No changes to the retry, trace, or runner logic.

**Constraints.**
- Auth goes through Open WebUI, Jetstream's chat front end. Every request carries `Authorization: Bearer $JETSTREAM_API_KEY`, using the key the user made in Open WebUI and stored in `.env`.
- The endpoint is `https://llm.jetstream-cloud.org/api/chat/completions`, which is OpenAI-compatible. All four models share this one URL, and `model` picks among them.
- The Open WebUI model IDs match the Jetstream IDs. `GET /api/models` returned all four on 2026-12-07.
- A live probe through Open WebUI on 2026-12-07 confirmed three things: `reasoning_effort` and `seed` are accepted; `usage.completion_tokens_details.reasoning_tokens` comes back; and the reply carries `reasoning_content`.

**Approaches.**
1. *Open WebUI proxy with the API key*. **Chosen.** It works from any network, including the user's Mac, and the user already has the key.
2. *Direct vLLM URLs per model, with no key*. Rejected: they work only from a Jetstream2 instance or through a tunnel.
3. *Several providers (LiteLLM, OpenRouter-style routing)*. Rejected: nothing here needs it.

**Decided.**
- There is a new provider value, `"jetstream"`. It is built with `ChatOpenAI`, the OpenAI-compatible LangChain client the Azure entry already uses.
- `base_url = jetstream_base_url()`. It reads `JETSTREAM_BASE_URL` and defaults to `https://llm.jetstream-cloud.org/api`.
- `api_key = os.environ["JETSTREAM_API_KEY"]`; the seed is passed through.
- `reasoning_effort` is set only when the entry has `reasoning.thinking_level`. Only gpt-oss has one, at `"medium"`, which is the documented default.
- Qwen, Gemma, and Muse get `reasoning: {}`, so the server's default thinking applies.
- `timeout_s` is 600, the same as the other hosted models.

**Left to the builder.** Nothing else.
