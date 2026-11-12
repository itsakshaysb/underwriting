"""One Messages API call, shared by the optional language-model steps. The anthropic package is imported on use."""

import os
from dataclasses import dataclass

MODEL = "claude-opus-5-5"


@dataclass(frozen=True)
class Reply:
    status: str
    text: str | None
    model: str | None
    note: str
    cut_off: bool = False


def ask(system: str, user_text: str, client=None) -> Reply:
    """Send one request and return its text. Never raises for an API failure; the status says what happened."""
    try:
        import anthropic
    except ImportError:
        return Reply("FAILED", None, None, "The anthropic package is not installed.")
    caller = client or anthropic.Anthropic()
    try:
        response = caller.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "medium"},
            system=system,
            messages=[{"role": "user", "content": user_text}],
        )
    except anthropic.AuthenticationError:
        return Reply("FAILED", None, MODEL, "The API credentials were rejected.")
    except anthropic.RateLimitError:
        return Reply("FAILED", None, MODEL, "The API rate limit was reached.")
    except anthropic.APIStatusError as error:
        return Reply("FAILED", None, MODEL, f"The API returned status {error.status_code}.")
    except anthropic.APIConnectionError:
        return Reply("FAILED", None, MODEL, "The API could not be reached.")
    if response.stop_reason == "refusal":
        return Reply("REFUSED", None, response.model, "The model declined the request.")
    text = "\n\n".join(block.text for block in response.content if block.type == "text").strip()
    if not text:
        return Reply("FAILED", None, response.model, "The model returned no text.")
    return Reply("OK", text, response.model, "", cut_off=response.stop_reason == "max_tokens")


def switched_on(variable: str) -> bool:
    return os.environ.get(variable, "").strip().lower() == "anthropic"
