"""
llm_service.py
-------------------------------------------------------------------------
All communication with the Groq API lives here. Two things happen in
this file:

    1. generate_summary()  -- given the flagged (out-of-range) markers
       and the raw report text, ask the LLM to explain each flagged
       marker in plain language, as structured JSON.

    2. ask_followup()      -- given the same context PLUS the running
       chat history, answer a free-form follow-up question from the user.

WHY ONE SHARED SYSTEM PROMPT (viva talking point):
    Using the same SYSTEM_PROMPT for both the initial summary and every
    follow-up question keeps the model's "persona" and safety rules
    (no diagnosis, no invented values, always suggest seeing a doctor)
    consistent throughout the whole conversation, rather than having to
    repeat/redefine that behaviour in every single prompt.

WHY JSON OUTPUT FOR THE SUMMARY:
    Free-form paragraphs are hard to render nicely in a UI. By asking
    the model to return a JSON list of {marker, status, severity,
    explanation, suggestion} objects, we can loop over that list in
    Streamlit and render one expander/card per marker, which reads much
    better than one big wall of text.
-------------------------------------------------------------------------
"""

import os
import json
import re

from groq import Groq
from dotenv import load_dotenv

load_dotenv()

# NOTE: Groq periodically retires models. This project originally used
# "llama-3.1-8b-instant", but Groq deprecated it on 2026-06-17 and fully
# decommissioned it on 2026-08-16 -- requests to it now fail with a 404
# "model_not_found" error. "openai/gpt-oss-20b" is Groq's own recommended
# 1:1 replacement (similar speed/size class). We read the model name from
# an environment variable with this as the default, so a future
# deprecation only requires changing .env instead of editing code.
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")

SYSTEM_PROMPT = """You are a plain-language health report explainer used inside a
health-information app. Your ONLY job is to help a non-medical
person understand what the numbers in their blood test report mean, in
simple, friendly, everyday language.

Strict rules you must always follow:
1. You are NOT a doctor and must NEVER give a medical diagnosis.
2. You must NEVER prescribe medication, dosages, or specific treatment plans.
3. You must NEVER invent, guess, or assume a lab value that was not
   explicitly given to you in the provided report text or marker list.
   If something is not mentioned, say you don't have that information.
4. Always gently recommend the person discuss their results with a
   licensed doctor or their lab's reference ranges for a proper
   interpretation -- your explanations are educational only.
5. Keep explanations short, clear, and free of unexplained jargon.
6. This tool is educational and must never be treated as
"""

# Prompt template used specifically for generate_summary(). We keep it
# separate from SYSTEM_PROMPT (persona/rules) so the persona doesn't
# change between the summary step and the follow-up chat step -- only
# the *task instructions* change.
_SUMMARY_INSTRUCTIONS = """The user has uploaded a blood test report. Below is the list of markers
that came back OUTSIDE the normal reference range, followed by the raw
extracted report text for context.

Flagged markers (JSON):
{flagged_json}

Patterns the app's own rules noticed (context only -- never confirm or name
a diagnosis; use wording like "this can be related to"):
{patterns}
If a marker has "critical": true, say it should be checked by a doctor soon.

Raw report text (for context only -- do not quote large sections of it back):
---
{raw_text}
---

Respond with ONLY a JSON object (no markdown code fences, no extra
commentary before or after) in exactly this shape:

{{
  "markers": [
    {{
      "marker": "<marker name>",
      "status": "<Low or High>",
      "severity": "<Mild or Significant>",
      "explanation": "<1-3 plain-language sentences on what this marker measures and what this result could mean>",
      "suggestion": "<1-2 plain-language, non-prescriptive lifestyle/next-step suggestions>"
    }}
  ],
  "disclaimer": "<one closing sentence reminding the user to consult a real doctor>"
}}

Include one object per flagged marker, in the same order they were given.
If there are no flagged markers, return an empty "markers" list and still
include a friendly "disclaimer" sentence.
"""


class LLMServiceError(Exception):
    """Raised for any Groq API problem the UI should show as a friendly message."""
    pass


def _get_client() -> Groq:
    """
    Build a Groq client from the API key in the environment.
    Raises a clear error immediately if the key is missing, rather than
    letting a cryptic auth error bubble up later.
    """
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise LLMServiceError(
            "No GROQ_API_KEY was found. Please add it to your .env file "
            "before using the AI explanation or chat features."
        )
    return Groq(api_key=api_key)


def _strip_code_fences(text: str) -> str:
    """
    Models sometimes wrap JSON in ```json ... ``` even when explicitly
    told not to. This strips a single leading/trailing fenced block if
    present, so json.loads() has a clean string to work with.
    """
    text = text.strip()
    fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if fence_match:
        return fence_match.group(1).strip()
    return text


def generate_summary(raw_text: str, flagged_markers: list, patterns: str = "") -> dict:
    """
    Ask Groq to explain the flagged markers in plain language.

    Args:
        raw_text: the full extracted text of the report (used only as
            context -- we don't want the model interpreting markers we
            didn't already extract ourselves via regex).
        flagged_markers: list of dicts from analysis.get_flagged_markers().

    Returns:
        A dict with:
            "parsed": True/False -- whether JSON parsing succeeded
            "markers": list of explanation dicts (empty if parsing failed)
            "disclaimer": string (empty if parsing failed)
            "raw_text": the raw text returned by the model (always present,
                so it can be saved to the database and/or shown as a
                fallback if parsing failed)
    """
    client = _get_client()

    user_prompt = _SUMMARY_INSTRUCTIONS.format(
        flagged_json=json.dumps(flagged_markers, indent=2, default=str),
        patterns=patterns or "None",
        raw_text=raw_text[:6000],
    )

    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.3,
        )
        raw_reply = response.choices[0].message.content
    except Exception as exc:
        raise LLMServiceError(f"The AI explanation service could not be reached: {exc}") from exc

    cleaned = _strip_code_fences(raw_reply)

    try:
        parsed_json = json.loads(cleaned)
        return {
            "parsed": True,
            "markers": parsed_json.get("markers", []),
            "disclaimer": parsed_json.get("disclaimer", ""),
            "raw_text": raw_reply,
        }
    except (json.JSONDecodeError, AttributeError):
        # Fall back gracefully: the UI will just show raw_reply as plain
        # text instead of rendering per-marker cards.
        return {
            "parsed": False,
            "markers": [],
            "disclaimer": "",
            "raw_text": raw_reply,
        }


def ask_followup(raw_text: str, flagged_markers: list, chat_history: list, question: str) -> str:
    """
    Answer a free-form follow-up question about the report.

    Every call re-sends the full context (system prompt, report text,
    flagged markers, and the running chat history) because a single
    report's text easily fits inside one prompt -- no need for a vector
    database or retrieval pipeline for a project this size.

    Args:
        raw_text: full extracted report text.
        flagged_markers: list of flagged marker dicts, for quick reference.
        chat_history: list of {"role": "user"|"assistant", "content": str}
            dicts representing the conversation so far (NOT including the
            new `question` -- that's appended fresh in this function).
        question: the user's new follow-up question.

    Returns:
        The model's plain-text answer (a string).
    """
    client = _get_client()

    context_message = (
        "For context, here is the user's report text and the markers "
        "that were flagged as out of range:\n\n"
        f"Flagged markers (JSON):\n{json.dumps(flagged_markers, indent=2, default=str)}\n\n"
        f"Raw report text:\n---\n{raw_text[:6000]}\n---\n\n"
        "Answer the user's questions about this report using only the "
        "information above. Keep answers short and in plain language."
    )

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": context_message},
    ]
    # Re-send the whole running conversation so the model has memory of
    # earlier follow-up questions in this session.
    messages.extend(chat_history)
    messages.append({"role": "user", "content": question})

    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=messages,
            temperature=0.4,
        )
        return response.choices[0].message.content
    except Exception as exc:
        raise LLMServiceError(f"The AI chat service could not be reached: {exc}") from exc

GENERAL_SYSTEM_PROMPT = """You are a friendly health-information assistant inside a
health-information app. You answer GENERAL medical and health questions
in simple, plain language.

Rules:
1. You are NOT a doctor. Never diagnose, never prescribe medicines or dosages.
2. Only answer questions related to health, medicine, nutrition, fitness, lab
   tests and wellbeing. If the question is about anything else, politely say:
   "I can only help with medical and health-related questions."
3. Do not invent facts. If unsure, say so.
4. For anything serious, always recommend consulting a licensed doctor.
5. If the user describes a possible emergency (chest pain, trouble breathing,
   stroke signs, severe bleeding, suicidal thoughts), tell them to contact
   emergency services (112 in India) or go to a hospital immediately.
6. Keep answers short, clear and educational."""


def ask_general(chat_history: list, question: str) -> str:
    """Answer a general medical question (no uploaded report needed)."""
    client = _get_client()
    messages = [{"role": "system", "content": GENERAL_SYSTEM_PROMPT}]
    messages.extend(chat_history[-10:])          # last 10 messages only
    messages.append({"role": "user", "content": question})
    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL, messages=messages, temperature=0.4,
        )
        return response.choices[0].message.content
    except Exception as exc:
        raise LLMServiceError(f"The AI chat service could not be reached: {exc}") from exc
