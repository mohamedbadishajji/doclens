"""Free model APIs, tried in order until one gives an acceptable reply."""

from collections.abc import Callable
from dataclasses import dataclass

from doclens.store import Store

TIMEOUT_SECONDS = 25


class RateLimited(Exception):
    """The provider refused the request because a free limit was reached."""


class ModelError(Exception):
    """The request failed for any other reason. The message never holds the key."""


class NoModelAvailable(Exception):
    """No model gave an acceptable reply."""

    def __init__(self, reasons: list[str], limits_only: bool):
        super().__init__("; ".join(reasons))
        self.limits_only = limits_only  # True when used-up free limits are the only cause


@dataclass
class Model:
    name: str
    daily_limit: int
    sees_images: bool
    call: Callable[[str, list[bytes]], str]  # prompt and PNG images to JSON text


@dataclass
class Reply:
    text: str
    model: str
    saw_images: bool


class ModelChain:
    def __init__(self, models: list[Model], store: Store):
        self._models = models
        self._store = store

    def ask(
        self, prompt: str, images: list[bytes], accept: Callable[[str], bool] = lambda text: True
    ) -> Reply:
        reasons: list[str] = []
        limits_only = bool(self._models)
        for model in self._models:
            if not self._store.try_spend(model.name, model.daily_limit):
                reasons.append(f"{model.name}: daily limit reached")
                continue
            try:
                text = model.call(prompt, images if model.sees_images else [])
            except RateLimited:
                reasons.append(f"{model.name}: rate limited")
                continue
            except ModelError as e:
                reasons.append(f"{model.name}: {e}")
                limits_only = False
                continue
            if accept(text):
                return Reply(text, model.name, model.sees_images)
            reasons.append(f"{model.name}: the reply was not usable")
            limits_only = False
        raise NoModelAvailable(reasons or ["no model is set up"], limits_only)


def gemini_model(name: str, daily_limit: int, api_key: str, base_url: str | None = None) -> Model:
    from google import genai
    from google.genai import errors, types

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            base_url=base_url,
            timeout=int(TIMEOUT_SECONDS * 1000),
            # No hidden retries: each one would spend a free request that is not counted.
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )

    def call(prompt: str, images: list[bytes]) -> str:
        parts = [types.Part.from_text(text=prompt)]
        parts += [types.Part.from_bytes(data=png, mime_type="image/png") for png in images]
        try:
            text = client.models.generate_content(
                model=name,
                contents=[types.Content(role="user", parts=parts)],
                config=types.GenerateContentConfig(response_mime_type="application/json"),
            ).text
        except Exception as e:
            limited = isinstance(e, errors.APIError) and e.code == 429
            raise _translate(e, limited, api_key) from None
        return _not_empty(text)

    return Model(name, daily_limit, True, call)


def groq_model(name: str, daily_limit: int, api_key: str, base_url: str | None = None) -> Model:
    """Text only. Groq's JSON mode needs the word JSON somewhere in the prompt."""
    import groq

    client = groq.Groq(
        api_key=api_key, base_url=base_url, timeout=TIMEOUT_SECONDS, max_retries=0
    )

    def call(prompt: str, images: list[bytes]) -> str:
        try:
            text = (
                client.chat.completions.create(
                    model=name,
                    messages=[{"role": "user", "content": prompt}],
                    response_format={"type": "json_object"},
                )
                .choices[0]
                .message.content
            )
        except Exception as e:
            raise _translate(e, isinstance(e, groq.RateLimitError), api_key) from None
        return _not_empty(text)

    return Model(name, daily_limit, False, call)


def _translate(error: Exception, limited: bool, api_key: str) -> Exception:
    message = str(error) or type(error).__name__
    if api_key:
        message = message.replace(api_key, "[key]")
    return RateLimited(message) if limited else ModelError(message)


def _not_empty(text: str | None) -> str:
    if not text:
        raise ModelError("the model sent an empty reply")
    return text
