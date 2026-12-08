import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

MODEL = "claude-sonnet-5-5"
PROMPT = Path(__file__).with_name("prompts").joinpath("system_prompt.md").read_text()
SAFE_STEPS = {
    "gas": [
        "Leave the affected area and warn others to stay away.",
        "Avoid flames and do not operate electrical switches or use a phone near the smell.",
        "From a safe location, contact your gas supplier. For domestic LPG in India call 1906. For immediate danger call 112.",
    ],
    "electrical": [
        "Keep away from wet or damaged electrical equipment and do not touch wires or switches in the affected area.",
        "Move to safety. If there is fire, smoke, injury or immediate danger, call 112 from a safe location.",
        "Have a qualified electrician assess the area before using the affected equipment again.",
    ],
    "general": [
        "Move away from the source of danger and keep others clear.",
        "For smoke, fire, injury or immediate danger, call 112 from a safe location.",
    ],
}
HAZARDS = [
    ("gas", r"gas\s*(?:leak|smell|odou?r|ki (?:smell|badbu|gandh))|(?:smell|reek|odou?r)\s+(?:of\s+|like\s+)?(?:lpg|gas)|lpg\s+leak|गैस.{0,12}(?:गंध|लीक)"),
    ("electrical", r"spark(?:s|ing)?|short circuit|chingaari|chingari|electr\w* shock|live wire|exposed wire|water.{0,45}(?:socket|electrical|switch|outlet)|(?:socket|switch|outlet).{0,40}(?:wet|water)|चिंगारी|करंट"),
    ("general", r"\bsmoke\b|burning smell|smells? burnt|jalne ki (?:smell|badbu)|\bon fire\b|धुआँ|धुआं"),
]


class Match(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category_key: str
    service_name: str
    why: str = Field(max_length=200)


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["clarify", "answer", "safety", "out_of_scope"]
    clarifying_question: str | None = Field(default=None, max_length=150)
    quick_replies: list[str] = Field(default_factory=list, max_length=4)
    safety_steps: list[str] | None = None
    match: Match | None = None
    alternatives: list[Match] = Field(default_factory=list, max_length=2)
    what_to_expect: str = ""
    cost_drivers: list[str] = Field(default_factory=list)
    tell_the_pro: list[str] = Field(default_factory=list)
    prep_tips: list[str] = Field(default_factory=list)
    confidence: Literal["high", "medium", "low"] = "low"

    @model_validator(mode="after")
    def enforce_required_content(self):
        if self.type == "answer" and not self.match:
            raise ValueError("An answer requires a match")
        if self.type == "clarify" and not self.clarifying_question:
            raise ValueError("A clarification requires a question")
        if any(len(reply) > 55 for reply in self.quick_replies):
            raise ValueError("Quick replies must be short")
        return self


class AgentError(RuntimeError):
    pass


def scrub(text):
    text = re.sub(r"\b[^\s@]+@[^\s@]+\.[^\s@]+\b", "[removed email]", text)
    return re.sub(r"(?<!\w)(?:\+91[\s-]?)?\d(?:[\s-]?\d){9}(?!\d)", "[removed number]", text)[:300]


def safety_kind(text):
    return next((kind for kind, pattern in HAZARDS if re.search(pattern, text, re.I)), None)


def safety_answer(kind, catalogue):
    service = next((s for s in catalogue if s.service_name == "Wiring fault inspection"), None)
    match = service_match(service) if kind == "electrical" and service else None
    return Answer(type="safety", safety_steps=SAFE_STEPS[kind], match=match)


def service_match(service):
    return Match(category_key=service.category_key, service_name=service.service_name,
                 why=f"This is the closest match in the {service.category_name.lower()} catalogue.")


def grounded(answer, catalogue, remaining):
    if answer.type == "safety":
        kind = safety_kind(answer.match.why) if answer.match else None
        if answer.match and answer.match.category_key == "electrical" and kind is None:
            kind = "electrical"
        return safety_answer(kind or "general", catalogue)
    if answer.type == "clarify":
        if remaining == 0:
            raise ValueError("Question budget exhausted")
        return Answer(type="clarify", clarifying_question=scrub(answer.clarifying_question),
                      quick_replies=[scrub(x) for x in dict.fromkeys(answer.quick_replies)])
    if answer.type == "out_of_scope":
        return Answer(type="out_of_scope")
    options = {(s.category_key, s.service_name): s for s in catalogue}
    service = options[(answer.match.category_key, answer.match.service_name)]
    alternatives = []
    seen = {(service.category_key, service.service_name)}
    for alt in answer.alternatives:
        key = (alt.category_key, alt.service_name)
        if key not in seen:
            alternatives.append(service_match(options[key]))
            seen.add(key)
    return Answer(type="answer", match=service_match(service), alternatives=alternatives,
                  what_to_expect=service.what_pro_does, cost_drivers=service.cost_drivers,
                  prep_tips=service.prep_tips, tell_the_pro=["Describe when the need started and what you noticed."],
                  confidence=answer.confidence)


def local_match(text, catalogue):
    tokens = set(re.findall(r"\w+", text.lower()))
    def score(service):
        phrases = [set(re.findall(r"\w+", s.lower())) for s in service.typical_problems]
        return max(len(tokens & p) / max(len(p), 1) for p in phrases)
    best = max(catalogue, key=score)
    if score(best) < 0.55:
        return Answer(type="out_of_scope")
    return grounded(Answer(type="answer", match=service_match(best),
                            confidence="medium"), catalogue, remaining=0)


def interpret(conversation_history, catalogue, *, client=None, local=False):
    """Return a Pydantic-validated result using no model-generated URLs or service facts."""
    history = conversation_history[-6:]
    customer_text = " ".join(x["content"] for x in history if x["role"] == "user")
    kind = safety_kind(customer_text)
    if kind:
        return safety_answer(kind, catalogue)
    if local:
        return local_match(customer_text, catalogue)
    if client is None:
        raise AgentError("Live service matching is temporarily unavailable.")
    remaining = max(0, 2 - sum(m["role"] == "assistant" for m in history))
    scope = [s.model_dump(include={"category_key", "service_name", "typical_problems"}) for s in catalogue]
    system = f"{PROMPT}\nQuestions remaining: {remaining}\nCatalogue: {json.dumps(scope, ensure_ascii=False)}"
    system += f"\nJSON schema: {json.dumps(Answer.model_json_schema())}"
    messages = [{"role": m["role"], "content": scrub(m["content"])} for m in history]
    for attempt in range(2):
        try:
            response = client.messages.create(
                model=MODEL, max_tokens=850, system=system, messages=messages,
                thinking={"type": "between_tools"}, output_config={"effort": "low"},
            )
            raw = "".join(block.text for block in response.content if block.type == "text").strip()
            if raw.startswith("```") and raw.endswith("```"):
                raw = raw.partition("\n")[2][:-3].strip()
            return grounded(Answer.model_validate_json(raw), catalogue, remaining)
        except (ValidationError, ValueError, KeyError):
            system += "\nThe prior output was invalid. Return valid JSON and exact catalogue names only."
        except Exception as exc:
            raise AgentError("Service matching is temporarily unavailable. Please try again.") from exc
    raise AgentError("We couldn’t match this request reliably. Please try a shorter description.")
