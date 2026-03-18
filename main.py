from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from groq import Groq
from dotenv import load_dotenv
from prompts import intent_detector_prompt, explainer_prompt, evaluator_prompt
import os
import json

load_dotenv()
app = FastAPI()
client = Groq(api_key=os.getenv("GROQ_API_KEY"))

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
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

@app.post("/chat")
async def chat(request: ChatRequest):

    async def generate():

        # SKIP FLOW
        if request.is_skip:
            state["awaiting_answer"] = False
            yield "No problem! Feel free to ask anything else."
            return

        # EVALUATION FLOW
        if state["awaiting_answer"]:
            eval_response = client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[
                    {"role": "system", "content": evaluator_prompt(
                        state["current_topic"],
                        state["last_check_question"],
                        request.user_input
                    )},
                    {"role": "user", "content": request.user_input}
                ]
            )
            raw = eval_response.choices[0].message.content
            clean = raw.replace("```json", "").replace("```", "").strip()
            result = json.loads(clean)
            state["awaiting_answer"] = False

            if result["correct"]:
                yield result["encouragement"]
            else:
                if result["what_they_got_right"]:
                    yield f"You got this right: {result['what_they_got_right']}\n\n"
                yield f"Let us revisit this:\n{result['re_explanation']}"
            return

        # INTENT DETECTION FLOW
        intent_response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {"role": "system", "content": intent_detector_prompt(request.user_input)},
                {"role": "user", "content": request.user_input}
            ]
        )
        raw = intent_response.choices[0].message.content
        clean = raw.replace("```json", "").replace("```", "").strip()
        intent = json.loads(clean)

        if intent["needs_clarification"]:
            yield intent["clarification_question"]
            return

        if intent["style"] == "unknown":
            yield "Are you new to this topic or do you have some background?"
            return

        state["current_topic"] = intent["concept"]
        state["explanation_style"] = intent["style"]

        # EXPLANATION FLOW
        explain_response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {"role": "system", "content": explainer_prompt(
                    intent["concept"],
                    intent["style"]
                )},
                {"role": "user", "content": request.user_input}
            ],
            stream=True
        )

        full_response = ""
        for chunk in explain_response:
            text = chunk.choices[0].delta.content or ""
            full_response += text
            yield text

        # Extract check question after stream
        try:
            clean_full = full_response.replace("```json", "").replace("```", "").strip()
            parsed = json.loads(clean_full)
            state["last_check_question"] = parsed["check_question"]
            state["awaiting_answer"] = True
            yield f"\n\n|||CHECK|||{parsed['check_question']}|||END|||"
        except:
            pass

    return StreamingResponse(generate(), media_type="text/plain")
