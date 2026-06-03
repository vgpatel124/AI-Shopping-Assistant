"""Input guardrails — block off-topic messages before the shopping agent runs."""

import re

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq

load_dotenv()

_guard_llm = ChatGroq(model="qwen/qwen3-32b", temperature=0)

OFF_TOPIC_REDIRECT = (
    "I can only help with grocery shopping here — finding products, checking ratings, "
    "placing orders, your order history, and saved preferences. "
    "What would you like to shop for?"
)

_ORDER_PROMPT_MARKERS = (
    "would you like to order",
    "just say yes",
    "say the number",
    "give me the number",
    "pick a number",
    "say yes or",
    "order one of these",
    "order it?",
)

_ORDER_CONFIRM_RE = re.compile(
    r"^("
    r"yes|yeah|yep|yup|sure|ok|okay|no|nope|"
    r"\d{1,2}|#\d{1,2}|"
    r"number\s+\d{1,2}|"
    r"(the\s+)?(first|second|third|fourth|fifth|1st|2nd|3rd)\s*(one|option|item)?|"
    r"order\s+(number\s+)?#?\d{1,2}|"
    r"get\s+(me\s+)?#?\d{1,2}|"
    r"i('ll|\s+will)\s+take\s+(#?\d{1,2}|the\s+\w+\s+one)"
    r")\.?$",
    re.IGNORECASE,
)

_PREFERENCE_MARKERS = re.compile(
    r"\b(remember|always|never|preference|preferences|from now on|every time)\b",
    re.IGNORECASE,
)

_SYSTEM = """You classify whether the user's LATEST message belongs in a grocery shopping chat.

Shopping-related includes:
- Finding, comparing, or buying products
- Short replies that answer the assistant (e.g. "2", "yes", "the first one") when context shows a product list or order prompt
- Order history or past purchases
- Saving shopping preferences (organic only, max price, etc.)
- Product image search

OFF_TOPIC: poems, weather, jokes, coding, homework, or anything unrelated to shopping.

Use the conversation context. If the assistant just showed products or asked the user to pick a number or say yes, the user's short reply is SHOPPING.

Reply with exactly one word: SHOPPING or OFF_TOPIC."""


def _last_assistant_text(chat_messages: list) -> str:
    for msg in reversed(chat_messages):
        if msg.get("role") == "assistant":
            return msg.get("content") or ""
    return ""


def assistant_awaiting_order_choice(chat_messages: list) -> bool:
    text = _last_assistant_text(chat_messages).lower()
    if not text:
        return False
    if "(id:" in text and re.search(r"#\d+\.", text):
        return True
    return any(marker in text for marker in _ORDER_PROMPT_MARKERS)


def is_likely_order_confirmation(user_message: str, chat_messages: list | None = None) -> bool:
    text = (user_message or "").strip()
    if not text or not chat_messages:
        return False
    if not assistant_awaiting_order_choice(chat_messages):
        return False
    return bool(_ORDER_CONFIRM_RE.match(text))


def is_preference_related_message(user_message: str) -> bool:
    text = (user_message or "").strip().lower()
    if not text:
        return False
    if _PREFERENCE_MARKERS.search(text):
        return True
    if "organic only" in text or "organic products" in text:
        return True
    if re.search(r"(under|over|less than|more than|max|maximum|never over|nothing over)\s*\$?\s*\d+", text):
        return True
    if re.search(r"\$\s*\d+\s*(max|limit|cap)", text):
        return True
    return False


def _strip_thinking(content: str) -> str:
    text = content or ""
    text = re.sub(
        r"<(?:think|redacted_thinking)[^>]*>.*?</(?:think|redacted_thinking)>",
        "",
        text,
        flags=re.DOTALL | re.IGNORECASE,
    )
    return text.strip()


def _parse_guard_label(content: str) -> str:
    """Extract SHOPPING or OFF_TOPIC from model output (ignore thinking blocks)."""
    text = _strip_thinking(content)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for line in reversed(lines):
        word = line.upper()
        if word in ("SHOPPING", "OFF_TOPIC"):
            return word
    match = re.search(r"\b(SHOPPING|OFF_TOPIC)\b", text, re.IGNORECASE)
    return match.group(1).upper() if match else ""


_OFF_TOPIC_PATTERNS = re.compile(
    r"\b("
    r"poem|poetry|write\s+(me\s+)?a\s+(poem|story|song)|"
    r"what'?s?\s+the\s+weather|tell\s+me\s+a\s+joke|"
    r"help\s+with\s+homework|write\s+code|debug\s+this"
    r")\b",
    re.IGNORECASE,
)


def is_clearly_off_topic(user_message: str) -> bool:
    return bool(_OFF_TOPIC_PATTERNS.search(user_message or ""))


def _format_context(chat_messages: list, max_turns: int = 4) -> str:
    recent = [m for m in chat_messages if m.get("role") in ("user", "assistant")][-max_turns:]
    if not recent:
        return "(no prior context)"
    lines = []
    for msg in recent:
        role = msg["role"].upper()
        content = (msg.get("content") or "").strip()
        if content.startswith("[Saved preferences"):
            continue
        if content.startswith("[Preference update"):
            continue
        lines.append(f"{role}: {content[:500]}")
    return "\n".join(lines) if lines else "(no prior context)"


def is_shopping_related(user_message: str, chat_messages: list | None = None) -> bool:
    """Return True if the message should be handled by the shopping agent."""
    text = (user_message or "").strip()
    if not text:
        return False

    if text.startswith("I uploaded a product image"):
        return True

    messages = chat_messages or []

    if is_likely_order_confirmation(text, messages):
        return True

    if is_preference_related_message(text):
        return True

    if re.search(r"\b(order history|ordered before|past orders|what did i buy)\b", text, re.I):
        return True

    if is_clearly_off_topic(text):
        return False

    context = _format_context(messages)
    payload = f"Recent conversation:\n{context}\n\nLatest user message: {text}"

    response = _guard_llm.invoke(
        [
            SystemMessage(content=_SYSTEM),
            HumanMessage(content=payload),
        ]
    )
    label = _parse_guard_label(response.content or "")
    if label == "OFF_TOPIC":
        return False
    if label == "SHOPPING":
        return True
    return False


def guardrail_response() -> str:
    return OFF_TOPIC_REDIRECT
