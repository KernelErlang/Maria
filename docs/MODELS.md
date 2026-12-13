# Vessels: models, local and free

Maria thinks through a model, which she calls a *vessel*. She can use models running on your own machine, which are
private, and free cloud models, which are convenient. You can switch between them at any moment.

## Model references

A model is written `provider/model`:

```text
ollama/qwen3:8b
lmstudio/qwen2.5-7b-instruct
openrouter/moonshotai/kimi-k2.6:free
gemini/gemini-3.5-flash
```

The part before the first `/` is the provider's id. The rest is the model's name exactly as that provider knows it.
`maria models` lists every vessel and whether it is ready. `maria models --all` also includes providers that are not
set up.

## Providers

### On this machine

| Provider | Id | Default address | Notes |
|---|---|---|---|
| Ollama | `ollama` | `http://localhost:11434` | Run open models locally. Maria sets the context window (`num_ctx`) for you. |
| LM Studio | `lmstudio` | `http://localhost:1234/v1` | Start the local server from LM Studio. |
| llama.cpp server | `llamacpp` | `http://localhost:8080/v1` | `llama-server -m model.gguf`: the lean and fast option. |
| Jan | `jan` | `http://localhost:1337/v1` | Enable Jan's local API server. |
| KoboldCpp | `koboldcpp` | `http://localhost:5001/v1` | Its OpenAI-compatible endpoint. |
| vLLM | `vllm` | `http://localhost:8000/v1` | High-throughput serving on a GPU workstation or LAN server. |
| text-generation-webui | `textgen` | `http://localhost:5000/v1` | Start it with its API enabled. |
| GPT4All | `gpt4all` | `http://localhost:4891/v1` | Enable the local API server in its settings. |

*Workshop → Vessels → Seek local vessels* knocks on each of these ports and fills in the models of every server that
answers. Where the server reports them, it also records context lengths, vision support and embedding models. The
first-night guide does the same.

A server elsewhere on your network counts as **local** when its address is loopback, private or link-local (such as
`192.168.x.x` or `10.x.x.x`), or a host ending in `.local`, `.lan`, `.home.arpa` or `.internal`. Add it with *Add a
provider* (below).

### In the cloud (free tiers)

| Provider | Id | Key variable | Notes |
|---|---|---|---|
| OpenRouter | `openrouter` | `OPENROUTER_API_KEY` | Dozens of `:free` models behind one key. Free tiers have daily request limits. |
| Google Gemini (AI Studio) | `gemini` | `GEMINI_API_KEY` | A generous free tier. Free-tier prompts may be used to improve Google products. |
| Groq | `groq` | `GROQ_API_KEY` | Very fast, with a rate-limited free plan. Check that your plan stays free. |
| Cerebras | `cerebras` | `CEREBRAS_API_KEY` | A free tier with daily token limits. |
| Mistral (La Plateforme) | `mistral` | `MISTRAL_API_KEY` | A free "Experiment" plan. Requests may be used for training on that plan. |
| GitHub Models | `github` | `GITHUB_TOKEN` | Free, rate-limited prototyping with a GitHub token (`models: read`). |
| Hugging Face Inference | `huggingface` | `HF_TOKEN` | Many open models, with a small monthly free credit. |
| NVIDIA NIM | `nvidia` | `NVIDIA_API_KEY` | Hosted NIM endpoints with free developer access. |
| SambaNova Cloud | `sambanova` | `SAMBANOVA_API_KEY` | Fast open models, with rate-limited free tiers. |

Free tiers change often. Each provider's own page is the authority on its limits and on how it treats your data.

### Other

| Provider | Id | Notes |
|---|---|---|
| LiteLLM gateway | `litellm` | `http://localhost:4000/v1`, key `LITELLM_API_KEY`. Your existing LiteLLM config works here. It forwards to cloud providers, so Maria treats it as **cloud** for privacy, although it runs locally. |
| Dream Echo | `demo` | A scripted, offline stand-in, so you can explore the interface before connecting a model. |
| Your own | any | Any OpenAI-compatible server, or an Ollama server elsewhere. |

### Adding a provider

Open *Workshop → Vessels → Add a provider* and fill in:

- **Name**: anything you like.
- **Address**: the API root, usually ending in `/v1`. For Ollama, give only the host and port.
- **Speaks**: *OpenAI API* or *Ollama API*.
- **Where it runs**: *Detect* (by address), *Local* or *Cloud*. Choose *Cloud* for any gateway that forwards
  elsewhere.
- **API key**: optional.

Maria then lists the provider's models.

## Keys

Give a key in either of two ways:

- Paste it into the provider's card in *Workshop → Vessels*, or enter it during `maria setup`. It is stored in
  `secrets.json` in her configuration folder, readable only by you (mode 0600), and only ever shown masked.
- Set the provider's environment variable before starting Maria, for example `OPENROUTER_API_KEY=… maria`.

Keys never appear in `settings.json`, in exports or in backups. `maria doctor` tells you which providers lack one.

## Choosing a vessel

- **Default vessel** (*Workshop → Vessels*): used unless a conversation chooses another.
- **Per conversation**: the model chip in the header (its list has a search box: type a few letters to find one among
  hundreds), `/model provider/model` in the composer, or the command palette.
- **Per answer**: *let another vessel answer* on any of her messages regenerates it with a different model, and keeps
  the first answer as a branch.
- **Utility vessel**: an optional small model for titles, follow-up suggestions, summaries and reflection. A small
  local model is ideal. Left blank, the conversation's own vessel does this work, within the same privacy rules.

## Routing and fallbacks

With **routing** set to *Manual*, she always uses the chosen vessel.

With routing set to *Auto*, five **routes** each hold an ordered chain of models, and you can edit them in the
Workshop. For each message, Maria picks a route from the message itself, with no extra model call:

| Route | Chosen when |
|---|---|
| `vision` | Images are attached |
| `fast` | Short small talk ("thanks", "good evening") |
| `agentic` | Code, or a request to use tools, files or the web |
| `reasoning` | Analytical wording ("prove", "compare", "step by step"), or a long message |
| `general` | Everything else, and the fallback when a route is empty |

When a model fails (rate limits, an outage, a missing key), Maria tries the next model **in the same route** and says
so in the conversation. She never jumps to another route. The other rules:

- A vessel chosen for one conversation is used alone, with no fallback.
- In manual mode, your default vessel falls back along any route chain it belongs to.
- A fallback never bypasses the veil. A veiled conversation skips cloud models, and in *Ask* mode each new cloud
  provider asks for consent first.

## Dividing the hunt

For a large, many-sided request, Maria can divide the work among vessels by difficulty. A **planner** splits the
request into self-contained parts and rates each part's complexity and importance (1 to 5). Each part then goes to the
first ready vessel of its **tier**:

| Tier | Parts | Vessels, in order |
|---|---|---|
| strong | complexity ≥ *Strong from complexity* (4) | your *strong* list (or the `reasoning` route), then the standard vessels, then the conversation's |
| standard | everything between | your *standard* list (or the `general` route), then the conversation's |
| light | complexity ≤ 2 | your *light* list (or the `fast` route), then the standard vessels, then the conversation's |

Strong parts run first and one at a time. A part that a more urgent part needs moves up with it. Independent parts
of the same lighter tier run side by side, up to *Side by side*. The conversation's vessel then assembles the answer
from the parts' results. A fallback inside a tier is announced in the part's row, never silent.

The usual set-up is a free tier of an otherwise paid model for *strong*, and something small and local for *light*:

```json
"divide": {
  "enabled": true,
  "auto": true,
  "strong": ["openrouter/nvidia/nemotron-3-ultra-550b-a55b:free", "gemini/gemini-3.7-flash"],
  "standard": [],
  "light": ["ollama/llama3.2:3b"],
  "planner": "",
  "strong_at": 4,
  "max_subtasks": 6,
  "parallel": 2
}
```

*Suggest tiers from my vessels* (in *Workshop → Vessels*) proposes these from what is ready. It suggests the largest
free cloud models (one per provider, so a rate limit can fall to another), and the smallest local model that Maria has
actually seen. A preset's example names never count as installed. Nothing is saved until you agree.

With *Decide for me* (`auto`) on, she divides on her own only when a request is large and has several parts, and only
when the tiers lead to different vessels. Otherwise use the Divide mode or `/divide`. She never divides on her
own when a message carries images or attachments. If you ask her to, the parts do not see them; only the final
assembly does. What each part may see is described in [PRIVACY.md](PRIVACY.md#divided-tasks).

## The context window

These are set in *Workshop → Context*:

| Setting | Default | Meaning |
|---|---|---|
| Window when unknown | 8,192 | Used when the server does not report a model's context length |
| Largest window to use | 131,072 | A cap, even if a model reports more |
| Room kept for the answer | 2,048 | Tokens reserved for her reply |
| Always keep the latest | 6 | Messages that are never condensed |
| Condense automatically | on | Fold older pages into a running summary |
| Condense when the window is | 85% | When automatic condensing starts |
| Ollama window (`num_ctx`) | 16,384 | Sent with every Ollama request. Ollama's own default is small and truncates silently. |

Every request is planned against the window in this order:

1. the system prompt: her persona, the situation, the tool list, relevant memories and the chapter summary;
2. tool schemas and the answer reserve;
3. your newest message;
4. pinned messages;
5. history, newest first.

Whatever does not fit is left out of that request and, with condensing on, folded into the summary. The ring in the
header shows how full the window is. If a model's real window turns out smaller than reported, Maria trims once and
retries.

## Tool calling

- **Native**: the model's own tool-calling interface, used when the model supports it.
- **JSON**: a strict JSON action protocol for models without tool support. Each action is validated.
- **Auto** (the default): native first. If the server refuses tools before anything is answered, Maria switches to
  JSON, remembers that for the model, and tries again.

Use `--tool-mode native|json` on the command line, or *Workshop → Tools → Tool calling*, to force one. Invalid
arguments are returned to the model with the reason, so it can repair the call. An identical call repeated more than
twice is refused, so a confused model cannot loop.

## Thinking models

Many models write their reasoning inside `<think>…</think>`, among them Qwen3, DeepSeek-R1 distills and many local
finetunes. Some servers instead send reasoning as a separate field. Either way, Maria shows it in a collapsible *Her
thoughts* panel, apart from the answer. *Workshop → Appearance* can hide it.

Thinking costs time: on a busy computer a model can think for minutes before its first word.

- **Background work never waits for it.** Titles, follow-up suggestions, journal notes, summaries and picture
  judging ask a model that thinks by choice (the first Qwen3 models) to answer at once, with Qwen3's own `/no_think`
  switch. A model that always thinks (DeepSeek-R1 distills, QwQ, *Thinking* models, gpt-oss) is given room to think
  before its short answer, so the answer is not lost.
- **Her answers think unless you say otherwise.** Turn off *Think before answering* in *Workshop → Vessels* and a
  model that thinks by choice answers at once: much faster, sometimes less careful. Models that always think, or
  never do, are not affected.
- A small **utility vessel** takes the background work off the big model altogether.

## Embeddings

An embedding model improves two things: passage search over your notes (*hybrid retrieval*) and memory recall. Set it
in *Archive → Finding passages*, for example `ollama/nomic-embed-text`.

- **Memory recall** uses embeddings only from a **local** model.
- **Notes** are embedded only by a local model, unless you have allowed cloud vessels to see notes in *Workshop →
  Privacy*. Otherwise passage search stays keyword-only, and `maria doctor` says why.

## When things go wrong

| Symptom | Remedy |
|---|---|
| "No vessel is ready" | Start a local server and choose *Seek local vessels*, or add a key. Run `maria doctor`. |
| "This conversation is veiled… none is ready" | Start a local model, or lift the veil from the header. |
| A free model stops answering | You have probably hit its daily limit. Use *Auto* routing with a second model in the route. |
| Answers on Ollama forget the start of long chats | Raise *Ollama window (num_ctx)*. Larger windows need more memory. |
| A model ignores tools | Leave tool calling on *Auto*, or force *JSON*. |
