# Backend Quick Start Guide

## Installation

### With Virtual Environment (Recommended)

```bash
# Create virtual environment
python -m venv venv

# Activate
# Windows:
venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### Without Virtual Environment

```bash
pip install -r requirements.txt
```

## Configuration

### Step 1: Set up `.env` file

Create or update `.env` with your Groq API key:

```env
GROQ_API_KEY=your_actual_api_key_here
```

Get your API key from: https://console.groq.com

## Running the Server

```bash
uvicorn main:app --reload --port 8000
```

Features:
- `--reload`: Auto-restart on code changes
- `--port 8000`: Runs on localhost:8000

Or without reload:
```bash
uvicorn main:app --port 8000
```

## API Endpoints

### POST /chat

**Request:**
```json
{
  "user_input": "Explain photosynthesis for beginners",
  "conversation_history": [],
  "is_skip": false
}
```

**Response:** 
Streaming text response with special markers:
- Normal explanation ending with check question
- `|||CHECK|||question text|||END|||` separator

**Flows:**
1. **Normal**: Detect intent → Generate explanation → Ask check question
2. **Skip**: Skip the check question and ask for new topic
3. **Evaluation**: Evaluate student answer to check question

## Prompts System

All prompts are in `prompts.py`:

### intent_detector_prompt()
- Analyzes user input
- Extracts concept name
- Detects learning style preference
- Identifies if clarification needed

**Output JSON:**
```json
{
  "is_clear": true,
  "concept": "photosynthesis",
  "style": "beginner",
  "needs_clarification": false,
  "clarification_question": null
}
```

### explainer_prompt(concept, style)
- Generates concept explanation
- Tailors to learning style
- Includes check question

**Output JSON:**
```json
{
  "explanation": "...",
  "check_question": "..."
}
```

### evaluator_prompt(concept, question, student_answer)
- Evaluates correctness
- Identifies misconceptions
- Provides targeted feedback

**Output JSON:**
```json
{
  "correct": false,
  "what_they_got_right": "...",
  "misconception": "...",
  "re_explanation": "...",
  "encouragement": null
}
```

## Understanding the Flow

### 1. Intent Detection
```
User Input → LLM → Intent JSON
         ↓
    (with style hint)
         ↓
    Generate Explanation
```

### 2. Explanation Generation
```
Concept + Style → LLM → Explanation JSON
                      ├─ explanation
                      └─ check_question
```

### 3. Evaluation
```
Student Answer + Question → LLM → Evaluation JSON
                                ├─ correct (bool)
                                ├─ what_they_got_right
                                ├─ misconception
                                ├─ re_explanation
                                └─ encouragement
```

## Learning Styles

- **beginner**: Simple language, no jargon, analogies
- **advanced**: Technical depth, complexity, details
- **example**: Real-world examples first, then concept
- **steps**: Numbered step-by-step breakdown
- **analogy**: Real-life comparison, then concept
- **unknown**: Asks user to clarify if beginner or advanced

## State Management

The server maintains per-session state:
- `current_topic`: Latest concept being explained
- `explanation_style`: User's preferred explanation style
- `awaiting_answer`: Whether waiting for answer to check question
- `last_check_question`: The current check question

This allows the evaluation flow to work correctly.

## Error Handling

- JSON parsing errors: Falls back to explaining without structure
- Missing prompt fields: Uses defaults
- API errors: Returns error message to client

## Development Tips

1. **Test endpoints with curl:**
```bash
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{
    "user_input": "What is photosynthesis?",
    "conversation_history": [],
    "is_skip": false
  }'
```

2. **View Groq API docs**: https://console.groq.com/docs

3. **Model used**: `llama-3.3-70b-versatile`
   - Powerful, fast, handles complex reasoning
   - Good for instruction following
   - Supports structured JSON output

4. **Monitor API usage**: Check Groq dashboard

## Customization

### Change the AI Model
Edit `main.py` - model parameter:
```python
model="llama-3.3-70b-versatile"  # Change this
```

Available models: Check Groq console

### Modify Prompts
Edit `prompts.py`:
- Change rules
- Add new styles
- Adjust output format

### Add Logging
```python
import logging
logger = logging.getLogger(__name__)
logger.info(f"User input: {request.user_input}")
```

## Deployment

### Local Deployment
```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```

### Cloud Deployment (Render/Railway)
- Set `GROQ_API_KEY` as environment variable
- Use start command: `gunicorn -w 1 -k uvicorn.workers.UvicornWorker main:app`
- Or: `uvicorn main:app --host 0.0.0.0 --port $PORT`

### With Docker (Optional)
Create `Dockerfile`:
```dockerfile
FROM python:3.9
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
CMD ["uvicorn", "main:app", "--host", "0.0.0.0"]
```

## Troubleshooting

**Issue: "GROQ_API_KEY not found"**
- Create `.env` file in backend directory
- Add valid API key

**Issue: "Connection refused"**
- Make sure server is running on port 8000
- Check firewall settings

**Issue: Empty responses**
- Check API key validity
- Check Groq "usage" in console
- Verify prompt format

**Issue: Invalid JSON in response**
- LLM might not be returning JSON
- Prompt might need adjustment
- Check model output in console
