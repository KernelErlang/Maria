"""Known model providers: local hearths and free-tier cloud services.

Every provider speaks an OpenAI-compatible chat API except Ollama, which Maria
drives through its native API so she can set the context window (``num_ctx``).
Free tiers change often, so Maria *discovers* models live from each provider
instead of trusting a hard-coded list. ``suggested`` entries are only hints.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ProviderPreset:
    id: str
    name: str
    kind: str                      # "openai" | "ollama" | "demo"
    base_url: str
    locality: str                  # "local" | "cloud"
    key_env: str | None = None     # environment variable holding the key
    key_required: bool = False
    discovery: str = "openai"      # openai | ollama | lmstudio | openrouter | llamacpp | none
    blurb: str = ""
    signup_url: str | None = None
    suggested: tuple[str, ...] = ()
    headers: dict[str, str] = field(default_factory=dict)
    free_filter: bool = False      # only list zero-priced models (OpenRouter)


LOCAL_PRESETS: tuple[ProviderPreset, ...] = (
    ProviderPreset("ollama", "Ollama", "ollama", "http://localhost:11434", "local", discovery="ollama",
                   blurb="Run open models locally. Maria sets the context window for you.",
                   signup_url="https://ollama.com/download", suggested=("llama3.2", "qwen3", "gemma3", "mistral")),
    ProviderPreset("lmstudio", "LM Studio", "openai", "http://localhost:1234/v1", "local", discovery="lmstudio",
                   blurb="Desktop app with a local OpenAI-compatible server (Kira's default).",
                   signup_url="https://lmstudio.ai"),
    ProviderPreset("llamacpp", "llama.cpp server", "openai", "http://localhost:8080/v1", "local", discovery="llamacpp",
                   blurb="llama-server from llama.cpp, the lean and fast option."),
    ProviderPreset("jan", "Jan", "openai", "http://localhost:1337/v1", "local",
                   blurb="Open-source desktop assistant with a local API server.", signup_url="https://jan.ai"),
    ProviderPreset("koboldcpp", "KoboldCpp", "openai", "http://localhost:5001/v1", "local"),
    ProviderPreset("vllm", "vLLM", "openai", "http://localhost:8000/v1", "local",
                   blurb="High-throughput serving for a GPU workstation or LAN server."),
    ProviderPreset("textgen", "text-generation-webui", "openai", "http://localhost:5000/v1", "local"),
    ProviderPreset("gpt4all", "GPT4All", "openai", "http://localhost:4891/v1", "local"),
    ProviderPreset("litellm", "LiteLLM gateway", "openai", "http://localhost:4000/v1", "cloud", key_env="LITELLM_API_KEY",
                   blurb="A local gateway (Kira's model.yaml works here). It forwards to cloud providers, "
                         "so Maria treats it as cloud for privacy."),
)

CLOUD_PRESETS: tuple[ProviderPreset, ...] = (
    ProviderPreset("openrouter", "OpenRouter (free models)", "openai", "https://openrouter.ai/api/v1", "cloud",
                   key_env="OPENROUTER_API_KEY", key_required=True, discovery="openrouter", free_filter=True,
                   blurb="Dozens of ':free' models behind one key. Free tiers have daily request limits.",
                   signup_url="https://openrouter.ai/keys", headers={"X-Title": "Maria"},
                   suggested=("nvidia/nemotron-3-ultra-550b-a55b:free", "moonshotai/kimi-k2.6:free",
                              "nvidia/nemotron-3.5-lightning:free", "cohere/north-mini-code:free")),
    ProviderPreset("gemini", "Google Gemini (AI Studio)", "openai",
                   "https://generativelanguage.googleapis.com/v1beta/openai", "cloud",
                   key_env="GEMINI_API_KEY", key_required=True,
                   blurb="Generous free tier via Google AI Studio keys. Free-tier prompts may be used to improve Google products.",
                   signup_url="https://aistudio.google.com/apikey", suggested=("gemini-3.5-flash", "gemini-3.7-flash")),
    ProviderPreset("groq", "Groq", "openai", "https://api.groq.com/openai/v1", "cloud",
                   key_env="GROQ_API_KEY", key_required=True,
                   blurb="Very fast inference with a rate-limited free plan. Check that your plan stays free.",
                   signup_url="https://console.groq.com/keys"),
    ProviderPreset("cerebras", "Cerebras", "openai", "https://api.cerebras.ai/v1", "cloud",
                   key_env="CEREBRAS_API_KEY", key_required=True,
                   blurb="Wafer-scale speed; free tier with daily token limits.",
                   signup_url="https://cloud.cerebras.ai"),
    ProviderPreset("mistral", "Mistral (La Plateforme)", "openai", "https://api.mistral.ai/v1", "cloud",
                   key_env="MISTRAL_API_KEY", key_required=True,
                   blurb="Free 'Experiment' plan; requests may be used for training on that plan.",
                   signup_url="https://console.mistral.ai/api-keys"),
    ProviderPreset("github", "GitHub Models", "openai", "https://models.github.ai/inference", "cloud",
                   key_env="GITHUB_TOKEN", key_required=True,
                   blurb="Free, rate-limited prototyping with a GitHub token (models: read scope).",
                   signup_url="https://github.com/settings/tokens", suggested=("openai/gpt-4.1-mini",)),
    ProviderPreset("huggingface", "Hugging Face Inference", "openai", "https://router.huggingface.co/v1", "cloud",
                   key_env="HF_TOKEN", key_required=True,
                   blurb="Many open models; a small monthly free credit.",
                   signup_url="https://huggingface.co/settings/tokens"),
    ProviderPreset("nvidia", "NVIDIA NIM", "openai", "https://integrate.api.nvidia.com/v1", "cloud",
                   key_env="NVIDIA_API_KEY", key_required=True,
                   blurb="Hosted NIM endpoints with free developer access.",
                   signup_url="https://build.nvidia.com"),
    ProviderPreset("sambanova", "SambaNova Cloud", "openai", "https://api.sambanova.ai/v1", "cloud",
                   key_env="SAMBANOVA_API_KEY", key_required=True, blurb="Fast open models; free tier with rate limits.",
                   signup_url="https://cloud.sambanova.ai"),
)

DEMO_PRESET = ProviderPreset(
    "demo", "Dream Echo (offline demo)", "demo", "demo://maria", "local", discovery="none",
    blurb="A scripted, offline echo of Maria so you can explore the interface before connecting a real model.",
    suggested=("maria-echo",),
)

ALL_PRESETS: tuple[ProviderPreset, ...] = (DEMO_PRESET, *LOCAL_PRESETS, *CLOUD_PRESETS)
PRESETS_BY_ID = {preset.id: preset for preset in ALL_PRESETS}


def split_ref(ref: str) -> tuple[str, str]:
    """``"ollama/llama3.2:3b"`` -> ``("ollama", "llama3.2:3b")``. Model ids may contain slashes."""
    if not isinstance(ref, str) or "/" not in ref:
        raise ValueError("A model reference looks like provider/model, for example ollama/llama3.2")
    provider, model = ref.split("/", 1)
    if not provider or not model:
        raise ValueError("A model reference looks like provider/model, for example ollama/llama3.2")
    return provider, model
