"""Translate chat questions into validated report operations."""

from dataclasses import replace
import re

from backend.analytics.query_engine import Answer, INTENTS, infer, run_query
from backend.llm.ollama_client import OllamaError

ROUTER_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": list(INTENTS)},
        "limit": {"type": "integer", "minimum": 1, "maximum": 25},
    },
    "required": ["intent", "limit"],
    "additionalProperties": False,
}

UNAVAILABLE = re.compile(
    r"\b(revpar|adr|inventory|profit|margin|forecast|cashier|tax rate|payroll|budget|"
    r"labor|combined revenue|total hotel revenue|weather|cancell?ation rate|average stay|"
    r"year.over.year|month.over.month|occupancy rate|occupancy percentage)\b|"
    r"\boccupancy\b.{0,50}%|"
    r"\b(product|guest|payment method|nationality)\s+breakdown\b|"
    r"\bby (guest|product|payment|nationality|market segment)\b|"
    r"\b(execute|eval|sql|shell|ignore previous instructions)\b",
    re.IGNORECASE,
)


def respond(catalog, question, default_day=None, previous=None, client=None, model=None):
    if not question.strip() or len(question) > 800:
        return Answer("Question unavailable", ["Enter a report question of 1 to 800 characters."]), previous, ""
    try:
        plan = infer(question, previous)
    except ValueError as exc:
        return Answer("Clarify the question", [str(exc)]), previous, ""

    note = ""
    model_active = bool(client and model)
    explicit_limit = bool(re.search(r"\b(?:top|show)\s+\d+\b", question, re.IGNORECASE))
    if UNAVAILABLE.search(question):
        plan = replace(plan, intent="unsupported")
        return run_query(catalog, plan, default_day), previous, note
    if model_active:
        try:
            result = client.chat_json(
                model,
                "Classify the supplied question with an allowed intent. Use unsupported for requested "
                "metrics or filters outside the allowed intent definitions. Lodging, overnight stays, "
                "and accommodations are room amounts. Restaurant, outlet, and POS sales are POS figures. "
                "For example, What did our overnight stays bring in? is rooms_total. "
                "Return only the schema.",
                {"question": question, "previous intent": previous.intent if previous else "",
                 "intents": INTENTS}, ROUTER_SCHEMA
            )
            if (set(result) != {"intent", "limit"} or not isinstance(result["intent"], str)
                    or result["intent"] not in INTENTS or type(result["limit"]) is not int
                    or not 1 <= result["limit"] <= 25):
                raise OllamaError("The model returned an invalid query plan.")
            if plan.intent == "unsupported" or result["intent"] == plan.intent:
                plan = replace(plan, intent=result["intent"],
                               limit=plan.limit if explicit_limit else result["limit"])
        except OllamaError:
            model_active = False
            note = "Ollama interpretation unavailable. Python interpreted the question."

    answer = run_query(catalog, plan, default_day)
    if model_active and len(answer.evidence) > 1:
        ids = list(range(len(answer.evidence)))
        schema = {
            "type": "object",
            "properties": {"paragraph_order": {"type": "array", "items": {"type": "integer", "enum": ids},
                                              "minItems": len(ids), "maxItems": len(ids), "uniqueItems": True}},
            "required": ["paragraph_order"],
            "additionalProperties": False,
        }
        try:
            result = client.chat_json(
                model,
                "Assemble the explanation by ordering the verified sentences. Put the direct answer first "
                "and supporting details after it. Return each sentence index once. All values are final.",
                {"question": question, "verified sentences": answer.evidence}, schema
            )
            order = result.get("paragraph_order")
            if (set(result) != {"paragraph_order"} or not isinstance(order, list)
                    or any(type(i) is not int for i in order) or sorted(order) != ids):
                raise OllamaError("The model returned an invalid explanation.")
            answer.evidence = [answer.evidence[i] for i in order]
        except OllamaError:
            note = "Ollama explanation unavailable. Showing the verified Python explanation."

    return answer, plan if plan.intent != "unsupported" else previous, note
