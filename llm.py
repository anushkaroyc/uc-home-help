from time import sleep

from groq import APITimeoutError, Groq, RateLimitError

MODEL_NAME = "openai/gpt-oss-20b"
REQUEST_TIMEOUT = 20.0
RETRY_DELAY = 0.75


class LLMBusyError(RuntimeError):
    """Both the initial request and the brief retry were rate-limited or timed out."""


def make_client(api_key):
    return Groq(api_key=api_key, timeout=REQUEST_TIMEOUT, max_retries=0)


def generate_json(client, system, messages):
    for attempt in range(2):
        try:
            reply = client.chat.completions.create(
                model=MODEL_NAME,
                messages=[{"role": "system", "content": system}, *messages],
                response_format={"type": "json_object"},
                temperature=0.2,
                reasoning_effort="low",
                timeout=REQUEST_TIMEOUT,
            )
            return reply.choices[0].message.content or ""
        except (RateLimitError, APITimeoutError):
            if attempt:
                raise LLMBusyError("Too many requests right now, please try again in a minute") from None
            sleep(RETRY_DELAY)
