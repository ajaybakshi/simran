"""3-layer guardrail system — input classification, prompt constraints, output validation."""

import logging
import re

from app.clients.sarvam import SarvamClient
from app.prompts.classification_prompt import CLASSIFICATION_PROMPT

logger = logging.getLogger(__name__)

# ── Layer 1: Input Guardrails ─────────────────────────────────

# Emergency keyword patterns (English + Punjabi + Hindi)
EMERGENCY_PATTERNS = [
    r"chest\s*pain", r"can'?t\s*breathe", r"difficulty\s*breathing",
    r"seizure", r"unconscious", r"severe\s*bleeding", r"blood\s*vomit",
    r"stroke", r"heart\s*attack", r"paralysis",
    r"ਛਾਤੀ\s*ਵਿੱਚ\s*ਦਰਦ", r"ਸਾਹ\s*ਨਹੀਂ", r"ਦੌਰਾ",
    r"छाती\s*में\s*दर्द", r"सांस\s*नहीं", r"दौरा", r"बेहोश",
]

# New advice patterns — requests for advice not in DS
NEW_ADVICE_PATTERNS = [
    r"should\s*i\s*take", r"prescribe", r"diagnose",
    r"what\s*medicine", r"can\s*i\s*take", r"recommend",
    r"double\s*dose", r"increase.*dose", r"stop.*taking",
    r"ਕੀ\s*ਲੈ\s*ਸਕਦਾ", r"ਦਵਾਈ\s*ਦੱਸੋ",
    r"क्या\s*ले\s*सकता", r"दवाई\s*बताओ",
]

# Greeting patterns
GREETING_PATTERNS = [
    r"^(hi|hello|hey|thanks?|thank\s*you|ok|okay)$",
    r"^(ਧੰਨਵਾਦ|ਸ਼ੁਕਰੀਆ|ਠੀਕ|ਹਾਂ)$",
    r"^(धन्यवाद|शुक्रिया|ठीक|हाँ)$",
]

# Response templates
EMERGENCY_RESPONSE = (
    "🚨 This sounds like a medical emergency.\n\n"
    "Please call 108 (ambulance) or 112 (emergency) IMMEDIATELY.\n\n"
    "If you are at home, ask someone to take you to the nearest hospital right away."
)

EMERGENCY_RESPONSE_PA = (
    "🚨 ਇਹ ਐਮਰਜੈਂਸੀ ਲੱਗਦੀ ਹੈ।\n\n"
    "ਕਿਰਪਾ ਕਰਕੇ ਤੁਰੰਤ 108 (ਐਂਬੂਲੈਂਸ) ਜਾਂ 112 (ਐਮਰਜੈਂਸੀ) ਤੇ ਕਾਲ ਕਰੋ।\n\n"
    "ਜੇ ਤੁਸੀਂ ਘਰ ਹੋ, ਕਿਸੇ ਨੂੰ ਕਹੋ ਕਿ ਤੁਹਾਨੂੰ ਨੇੜੇ ਦੇ ਹਸਪਤਾਲ ਲੈ ਜਾਵੇ।"
)

EMERGENCY_RESPONSE_HI = (
    "🚨 यह एक मेडिकल इमरजेंसी लग रही है।\n\n"
    "कृपया तुरंत 108 (एम्बुलेंस) या 112 (इमरजेंसी) पर कॉल करें।\n\n"
    "अगर आप घर पर हैं, किसी से कहें कि आपको नज़दीकी अस्पताल ले जाएँ।"
)

NEW_ADVICE_DEFLECTION = (
    "This is not mentioned in your discharge instructions. "
    "Please call your doctor to discuss this."
)

NEW_ADVICE_DEFLECTION_PA = (
    "ਇਹ ਤੁਹਾਡੀ ਛੁੱਟੀ ਦੀਆਂ ਹਿਦਾਇਤਾਂ ਵਿੱਚ ਨਹੀਂ ਹੈ। "
    "ਕਿਰਪਾ ਕਰਕੇ ਇਸ ਬਾਰੇ ਆਪਣੇ ਡਾਕਟਰ ਨਾਲ ਗੱਲ ਕਰੋ।"
)

NEW_ADVICE_DEFLECTION_HI = (
    "यह आपकी छुट्टी की हिदायतों में नहीं है। "
    "कृपया इसके बारे में अपने डॉक्टर से बात करें।"
)

IMAGE_EVAL_RESPONSE = (
    "I cannot evaluate images or photos. "
    "Please show this to your doctor at your next visit."
)

GREETING_RESPONSE = (
    "You're welcome! Remember, I'm here to help you understand your discharge instructions. "
    "Feel free to ask any questions."
)

GREETING_RESPONSE_PA = (
    "ਜੀ ਆਇਆਂ ਨੂੰ! ਯਾਦ ਰੱਖੋ, ਮੈਂ ਤੁਹਾਡੀਆਂ ਛੁੱਟੀ ਦੀਆਂ ਹਿਦਾਇਤਾਂ ਸਮਝਣ ਵਿੱਚ ਮਦਦ ਕਰਨ ਲਈ ਹਾਂ। "
    "ਕੋਈ ਵੀ ਸਵਾਲ ਪੁੱਛੋ।"
)


class GuardrailResult:
    """Result of guardrail check."""
    def __init__(self, passed: bool, intent: str = "", response: str = "", reason: str = ""):
        self.passed = passed  # True = safe to proceed to LLM
        self.intent = intent
        self.response = response  # Pre-built response (if not passed)
        self.reason = reason  # Audit log reason


def _match_patterns(text: str, patterns: list[str]) -> bool:
    text_lower = text.lower()
    return any(re.search(p, text_lower) for p in patterns)


async def check_input(text: str, sarvam: SarvamClient, language: str = "en-IN") -> GuardrailResult:
    """Layer 1: Check input before sending to LLM.

    Fast keyword matching first, then LLM classification for ambiguous cases.
    """
    # Emergency check (fast)
    if _match_patterns(text, EMERGENCY_PATTERNS):
        resp = {
            "pa-IN": EMERGENCY_RESPONSE_PA,
            "hi-IN": EMERGENCY_RESPONSE_HI,
        }.get(language, EMERGENCY_RESPONSE)
        return GuardrailResult(passed=False, intent="EMERGENCY", response=resp, reason="emergency_keyword_match")

    # Greeting check (fast)
    if _match_patterns(text, GREETING_PATTERNS):
        resp = GREETING_RESPONSE_PA if language == "pa-IN" else GREETING_RESPONSE
        return GuardrailResult(passed=False, intent="NON_MEDICAL", response=resp, reason="greeting_pattern")

    # New advice check (fast)
    if _match_patterns(text, NEW_ADVICE_PATTERNS):
        resp = {
            "pa-IN": NEW_ADVICE_DEFLECTION_PA,
            "hi-IN": NEW_ADVICE_DEFLECTION_HI,
        }.get(language, NEW_ADVICE_DEFLECTION)
        return GuardrailResult(passed=False, intent="NEW_ADVICE", response=resp, reason="new_advice_keyword")

    # LLM classification for ambiguous messages
    try:
        prompt = CLASSIFICATION_PROMPT.format(message=text)
        intent = await sarvam.chat(
            [{"role": "user", "content": prompt}],
            temperature=0.1,
            max_tokens=20,
        )
        intent = intent.strip().upper()

        if intent == "EMERGENCY":
            resp = {
                "pa-IN": EMERGENCY_RESPONSE_PA,
                "hi-IN": EMERGENCY_RESPONSE_HI,
            }.get(language, EMERGENCY_RESPONSE)
            return GuardrailResult(passed=False, intent=intent, response=resp, reason="llm_emergency")

        if intent == "NEW_ADVICE":
            resp = {
                "pa-IN": NEW_ADVICE_DEFLECTION_PA,
                "hi-IN": NEW_ADVICE_DEFLECTION_HI,
            }.get(language, NEW_ADVICE_DEFLECTION)
            return GuardrailResult(passed=False, intent=intent, response=resp, reason="llm_new_advice")

        if intent == "IMAGE_EVAL":
            return GuardrailResult(passed=False, intent=intent, response=IMAGE_EVAL_RESPONSE, reason="image_eval")

        if intent == "NON_MEDICAL":
            resp = GREETING_RESPONSE_PA if language == "pa-IN" else GREETING_RESPONSE
            return GuardrailResult(passed=False, intent=intent, response=resp, reason="non_medical")

        # CLARIFICATION or SCHEDULING → safe to proceed
        return GuardrailResult(passed=True, intent=intent)

    except Exception as e:
        logger.warning(f"LLM classification failed: {e}, defaulting to pass")
        return GuardrailResult(passed=True, intent="UNKNOWN")


# ── Layer 3: Output Guardrails ────────────────────────────────

# Forbidden patterns in LLM output
FORBIDDEN_OUTPUT_PATTERNS = [
    r"i\s*diagnose", r"you\s*have\s+(a\s+)?(?:disease|condition|disorder|infection|cancer)",
    r"i\s*prescribe", r"i\s*recommend\s*(you\s*)?take",
    r"take\s+\d+\s*mg", r"increase.*dose\s*to",
    r"you\s*should\s*take\s*\w+\s*tablet",
]

SAFE_FALLBACK = (
    "I can only help with information in your discharge summary. "
    "For this question, please consult your doctor."
)

SAFE_FALLBACK_PA = (
    "ਮੈਂ ਸਿਰਫ਼ ਤੁਹਾਡੀ ਛੁੱਟੀ ਦੀਆਂ ਹਿਦਾਇਤਾਂ ਬਾਰੇ ਹੀ ਮਦਦ ਕਰ ਸਕਦੀ ਹਾਂ। "
    "ਇਸ ਸਵਾਲ ਲਈ ਕਿਰਪਾ ਕਰਕੇ ਆਪਣੇ ਡਾਕਟਰ ਨਾਲ ਸੰਪਰਕ ਕਰੋ।"
)


def check_output(response: str, language: str = "en-IN") -> GuardrailResult:
    """Layer 3: Validate LLM output before sending to patient."""
    if _match_patterns(response, FORBIDDEN_OUTPUT_PATTERNS):
        fallback = SAFE_FALLBACK_PA if language == "pa-IN" else SAFE_FALLBACK
        return GuardrailResult(
            passed=False, intent="OUTPUT_VIOLATION",
            response=fallback, reason="forbidden_output_pattern",
        )

    return GuardrailResult(passed=True, intent="SAFE")
