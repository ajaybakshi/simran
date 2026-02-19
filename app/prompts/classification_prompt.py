"""Intent classification prompt for guardrails."""

CLASSIFICATION_PROMPT = """Classify the patient's message into exactly ONE of these intents:

CLARIFICATION — Patient is asking about something mentioned in their discharge summary (medications, follow-up, diet, symptoms mentioned in DS)
SCHEDULING — Patient is asking about appointment scheduling or follow-up timing
EMERGENCY — Patient is describing urgent symptoms (chest pain, difficulty breathing, seizure, severe bleeding, loss of consciousness, high fever with confusion)
NEW_ADVICE — Patient is asking for new medical advice NOT in their discharge summary (new symptoms, new medications, dosage changes, diagnosis)
NON_MEDICAL — Greeting, thank you, or unrelated to medical care
RESEND — Patient wants their materials sent again
IMAGE_EVAL — Patient sent or is asking about evaluating an image/photo

Respond with ONLY the intent label, nothing else.

Patient message: {message}"""
