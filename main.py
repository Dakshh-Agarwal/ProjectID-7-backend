from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from groq import Groq
from openai import OpenAI
from dotenv import load_dotenv
from prompts import intent_detector_prompt, explainer_prompt, evaluator_prompt
import os
import json
import asyncio


load_dotenv()
app = FastAPI()


def get_provider_and_key():
    configured_provider = os.getenv("API_PROVIDER", "auto").strip().lower()
    groq_key = (os.getenv("GROQ_API_KEY") or "").strip()
    xai_key = (os.getenv("XAI_API_KEY") or "").strip()

    if configured_provider == "groq":
        return "groq", groq_key
    if configured_provider == "xai":
        return "xai", xai_key or groq_key

    if groq_key.startswith("gsk_"):
        return "groq", groq_key
    if xai_key.startswith("xai-"):
        return "xai", xai_key
    if groq_key.startswith("xai-"):
        return "xai", groq_key
    return "groq", groq_key


def create_client(provider: str, api_key: str):
    if provider == "xai":
        return OpenAI(api_key=api_key, base_url="https://api.x.ai/v1")
    return Groq(api_key=api_key)


PROVIDER, API_KEY = get_provider_and_key()
MODEL_NAME = os.getenv(
    "XAI_MODEL" if PROVIDER == "xai" else "GROQ_MODEL",
    "grok-2-latest" if PROVIDER == "xai" else "llama-3.3-70b-versatile",
)
client = create_client(PROVIDER, API_KEY)


def safe_json_loads(raw_text: str):
    clean = raw_text.replace("```json", "").replace("```", "").strip()
    try:
        return json.loads(clean)
    except json.JSONDecodeError:
        start = clean.find("{")
        end = clean.rfind("}")
        if start != -1 and end != -1 and end > start:
            return json.loads(clean[start:end + 1])
        raise


def validate_api_key(provider: str, api_key: str):
    if not api_key:
        if provider == "xai":
            return "Backend configuration error: XAI_API_KEY is missing. Please set it in backend/.env and restart the server."
        return "Backend configuration error: GROQ_API_KEY is missing. Please set it in backend/.env and restart the server."

    if provider == "xai" and not api_key.startswith("xai-"):
        return "Backend configuration error: xAI key must start with 'xai-'."
    if provider == "groq" and not api_key.startswith("gsk_"):
        return "Backend configuration error: Groq key must start with 'gsk_'."
    return None


def extract_delta_text(chunk):
    try:
        delta_content = chunk.choices[0].delta.content
        if isinstance(delta_content, list):
            parts = []
            for item in delta_content:
                text = getattr(item, "text", None)
                if text:
                    parts.append(text)
            return "".join(parts)
        return delta_content or ""
    except Exception:
        return ""


def get_allowed_origins():
    base_origins = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
    frontend_origin = (os.getenv("FRONTEND_ORIGIN") or "").strip()
    if frontend_origin:
        base_origins.append(frontend_origin)
    return base_origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_allowed_origins(),
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_methods=["*"],
    allow_headers=["*"]
)

state = {
    "current_topic": None,
    "explanation_style": None,
    "awaiting_answer": False,
    "last_check_question": None
}

class ChatRequest(BaseModel):
    user_input: str
    conversation_history: list
    is_skip: bool = False


def normalize_history(conversation_history):
    normalized = []
    for msg in conversation_history or []:
        if not isinstance(msg, dict):
            continue
        role = msg.get("role")
        content = msg.get("content")
        if role in {"user", "assistant", "system"} and isinstance(content, str):
            normalized.append({"role": role, "content": content})
    return normalized

@app.post("/chat")
async def chat(request: ChatRequest):

    async def generate():
        try:
            api_key_error = validate_api_key(PROVIDER, API_KEY)
            if api_key_error:
                yield api_key_error
                return

            # SKIP FLOW
            if request.is_skip:
                state["awaiting_answer"] = False
                yield "No problem! Feel free to ask anything else."
                return

            # EVALUATION FLOW
            if state["awaiting_answer"]:
                messages = []
                messages.append({
                    "role": "system",
                    "content": evaluator_prompt(
                        state["current_topic"],
                        state["last_check_question"],
                        request.user_input
                    )
                })
                for msg in normalize_history(request.conversation_history):
                    messages.append({
                        "role": msg["role"],
                        "content": msg["content"]
                    })
                messages.append({
                    "role": "user",
                    "content": request.user_input
                })

                eval_response = client.chat.completions.create(
                    model=MODEL_NAME,
                    messages=messages
                )
                raw = eval_response.choices[0].message.content
                result = safe_json_loads(raw)
                state["awaiting_answer"] = False

                if result.get("correct"):
                    yield result.get("encouragement", "Great job.")
                else:
                    if result.get("what_they_got_right"):
                        yield f"You got this right: {result['what_they_got_right']}\n\n"
                    yield f"Let us revisit this:\n{result.get('re_explanation', 'Let me explain this again in a simpler way.') }"
                return

            # INTENT DETECTION FLOW
            intent_response = client.chat.completions.create(
                model=MODEL_NAME,
                messages=[
                    {"role": "system", "content": intent_detector_prompt(request.user_input)},
                    {"role": "user", "content": request.user_input}
                ]
            )
            raw = intent_response.choices[0].message.content
            intent = safe_json_loads(raw)

            if intent.get("needs_clarification"):
                yield intent.get("clarification_question", "Could you clarify what concept you want to learn?")
                return

            if intent.get("style") == "unknown":
                yield "Are you new to this topic or do you have some background?"
                return

            state["current_topic"] = intent.get("concept", "this topic")
            state["explanation_style"] = intent.get("style", "beginner")

            # EXPLANATION FLOW
            messages = []
            messages.append({
                "role": "system",
                "content": explainer_prompt(
                    state["current_topic"],
                    state["explanation_style"]
                )
            })
            for msg in normalize_history(request.conversation_history):
                messages.append({
                    "role": msg["role"],
                    "content": msg["content"]
                })
            messages.append({
                "role": "user",
                "content": request.user_input
            })

            explain_response = client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=messages,
                stream=False
            )

            raw = explain_response.choices[0].message.content
            clean = raw.replace("```json", "").replace("```", "").strip()
            parsed = json.loads(clean)
            explanation = parsed["explanation"]
            check_question = parsed["check_question"]

            state["last_check_question"] = check_question
            state["awaiting_answer"] = True

            words = explanation.split(" ")
            for word in words:
                yield word + " "
                await asyncio.sleep(0.03)

            yield f"\n\n|||CHECK|||{check_question}|||END|||"
        except Exception as e:
            yield f"Backend error while generating response: {str(e)}"

    return StreamingResponse(generate(), media_type="text/plain")
