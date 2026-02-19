"""
End-to-end terminal test — runs the full discharge summary pipeline without WhatsApp.

Usage:
    python scripts/test_pipeline.py                          # Uses built-in sample DS
    python scripts/test_pipeline.py path/to/discharge.pdf    # Uses your own file
    python scripts/test_pipeline.py --language hi-IN          # Hindi instead of Punjabi
"""

import asyncio
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import aiohttp
from app.config import get_settings
from app.clients.sarvam import SarvamClient
from app.models.schemas import ReviewResult
from app.services.document_parser import parse_document
from app.services.translator import translate_and_review
from app.services.pdf_generator import generate_pdf
from app.services.audio_generator import generate_audio_files

settings = get_settings()


def _print_review_result(review: ReviewResult) -> None:
    """Print a formatted review summary to stdout."""
    if review.review_skipped:
        print(f"       [REVIEW] Skipped ({review.skip_reason})")
        return

    status = "PASSED" if review.passed else "FAILED"
    print(
        f"       [REVIEW] {status} — model: {review.reviewer_model} "
        f"| critical: {review.critical_issues} | total: {review.total_issues}"
    )
    for section, sr in review.sections.items():
        if sr.severity == "critical":
            print(f"       [CRITICAL] {section}:")
            for issue in sr.issues:
                print(f"         - {issue}")
            if sr.corrected_text:
                preview = sr.corrected_text[:80].replace("\n", " ")
                print(f"         Correction applied: {preview}...")
        elif sr.severity == "warning":
            print(f"       [WARNING] {section}:")
            for issue in sr.issues:
                print(f"         - {issue}")
            if sr.corrected_text:
                preview = sr.corrected_text[:80].replace("\n", " ")
                print(f"         Correction applied: {preview}...")


# Sample discharge summary text (used when no file is provided)
SAMPLE_DS_TEXT = """
LIVASA HOSPITAL, LUDHIANA, PUNJAB
DISCHARGE SUMMARY

Patient Name: Harpreet Singh
Age/Sex: 55 years / Male
MRN: LH-2026-00431
Date of Admission: 01/02/2026
Date of Discharge: 06/02/2026
Consultant: Dr. Amarjeet Kaur, MD (General Medicine)

DIAGNOSIS:
Type 2 Diabetes Mellitus (uncontrolled, HbA1c 9.2%)
Diabetic Foot Ulcer — Left Foot, Wagner Grade 2
Hypertension — Stage 1

CLINICAL COURSE:
Patient presented with a non-healing wound on the left foot of 3 weeks duration with surrounding cellulitis. On examination, left foot had a 3x2 cm ulcer on the plantar surface with purulent discharge. Blood sugar at admission was 380 mg/dL. Started on IV antibiotics (Piperacillin-Tazobactam 4.5g TDS) and insulin sliding scale. Wound debridement done on 03/02/2026 under local anesthesia. Culture showed MSSA, sensitive to cloxacillin. Switched to oral antibiotics on day 4. Blood sugar stabilized with basal-bolus insulin regimen. HbA1c was 9.2%. Patient educated on diabetic foot care and blood sugar monitoring.

TREATMENT GIVEN:
1. IV Piperacillin-Tazobactam 4.5g TDS x 3 days
2. Wound debridement under local anesthesia on 03/02/2026
3. Daily wound dressing with povidone-iodine
4. Insulin sliding scale → transitioned to basal-bolus regimen
5. Antihypertensive management

MEDICATIONS ON DISCHARGE:
1. Tab Metformin 500mg — twice daily after meals
2. Tab Glimepiride 2mg — once daily before breakfast
3. Inj Insulin Glargine 14 units — at bedtime subcutaneously
4. Tab Amoxicillin-Clavulanate 625mg — three times daily for 7 days
5. Tab Amlodipine 5mg — once daily in the morning
6. Tab Pantoprazole 40mg — once daily before breakfast
7. Cap Methylcobalamin 1500mcg — once daily

DISCHARGE ADVICE:
1. Keep the wound clean and dry. Daily dressing with povidone-iodine gauze.
2. Do not walk barefoot. Wear MCR footwear at all times.
3. Check blood sugar (fasting and post-meal) daily. Maintain a sugar diary.
4. Target fasting sugar: 90-130 mg/dL, post-meal: <180 mg/dL
5. Follow a strict diabetic diet: avoid sweets, rice, maida, sugary drinks.
6. Walk 30 minutes daily (once wound heals). No weight bearing on left foot for 2 weeks.
7. Do not smoke or consume alcohol.
8. Take all medications as prescribed. Do not skip insulin doses.

FOLLOW-UP:
1. Dr. Amarjeet Kaur, General Medicine OPD — 13/02/2026 at 10:00 AM (bring sugar diary)
2. Surgical Wound Clinic — 10/02/2026 at 11:00 AM for wound assessment
3. HbA1c recheck after 3 months

EMERGENCY — RETURN IMMEDIATELY IF:
- Fever greater than 101°F
- Wound becomes red, swollen, or has foul-smelling discharge
- Blood sugar greater than 400 mg/dL or less than 70 mg/dL
- Chest pain, difficulty breathing, or dizziness
- Any new numbness or tingling in feet
"""


async def test_with_sample_text(language: str):
    """Run the pipeline using sample text (no OCR needed)."""
    print("=" * 60)
    print(f"SIMRAN PIPELINE TEST — Sample DS → {language}")
    print("=" * 60)

    if not settings.sarvam_api_key:
        print("\n❌ SARVAM_API_KEY not set in .env")
        return

    output_dir = Path("test_output")
    output_dir.mkdir(exist_ok=True)

    async with aiohttp.ClientSession() as session:
        sarvam = SarvamClient(session)
        t_start = time.time()

        # Step 1: Parse (skip OCR — use sample text directly via LLM)
        print(f"\n[1/4] Parsing discharge summary via Sarvam-M...")
        t0 = time.time()
        from app.prompts.parsing_prompt import PARSING_SYSTEM_PROMPT
        import json

        messages = [
            {"role": "system", "content": PARSING_SYSTEM_PROMPT},
            {"role": "user", "content": f"Extract sections from this discharge summary:\n\n{SAMPLE_DS_TEXT}"},
        ]
        response = await sarvam.chat(messages, temperature=0.1, max_tokens=2000)

        # Parse JSON
        cleaned = response.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[1]
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
            cleaned = cleaned.strip()

        sections = json.loads(cleaned)
        from app.models.schemas import ParsedDS
        parsed = ParsedDS(raw_text=SAMPLE_DS_TEXT, **{k: sections.get(k, "") for k in ParsedDS.model_fields if k != "raw_text"})

        print(f"       Done ({time.time() - t0:.1f}s)")
        print(f"       Patient: {parsed.patient_name}")
        print(f"       Diagnosis: {parsed.diagnosis[:80]}...")
        print(f"       Meds: {parsed.medications_on_discharge[:80]}...")

        # Step 2: Translate + Review
        print(f"\n[2/4] Translating to {language} + quality review...")
        t0 = time.time()
        translated, review = await translate_and_review(sarvam, parsed, language, http_session=session)
        print(f"       Done ({time.time() - t0:.1f}s)")
        _print_review_result(review)

        lang_label = "Punjabi" if language == "pa-IN" else "Hindi"
        print(f"\n       --- Translated Sections ({lang_label}) ---")
        for field in ["diagnosis", "medications_on_discharge", "discharge_advice", "follow_up", "emergency_instructions"]:
            val = getattr(translated, field, "")
            if val:
                print(f"\n       [{field}]")
                for line in val.split("\n")[:3]:
                    print(f"       {line}")
                if val.count("\n") > 3:
                    print(f"       ... ({val.count(chr(10))} lines total)")

        # Step 3: Generate PDF
        print(f"\n[3/4] Generating PDF...")
        t0 = time.time()
        pdf_path = str(output_dir / f"discharge_summary_{language}.pdf")
        try:
            generate_pdf(translated, parsed, pdf_path, hospital_name="Livasa Hospital")
            print(f"       Done ({time.time() - t0:.1f}s)")
            print(f"       📄 PDF: {pdf_path}")
        except FileNotFoundError as e:
            print(f"       ⚠️  Font not found: {e}")
            print(f"       Run: python scripts/download_fonts.py")
            pdf_path = None

        # Step 4: Generate Audio
        print(f"\n[4/4] Generating audio files...")
        t0 = time.time()
        diag_path = str(output_dir / f"diagnosis_{language}.mp3")
        advice_path = str(output_dir / f"advice_{language}.mp3")
        diag_audio, adv_audio = await generate_audio_files(sarvam, translated, diag_path, advice_path, parsed)
        print(f"       Done ({time.time() - t0:.1f}s)")
        if diag_audio:
            size_kb = Path(diag_audio).stat().st_size / 1024
            print(f"       🔊 Diagnosis audio: {diag_audio} ({size_kb:.0f} KB)")
        if adv_audio:
            size_kb = Path(adv_audio).stat().st_size / 1024
            print(f"       🔊 Advice audio: {adv_audio} ({size_kb:.0f} KB)")

        total = time.time() - t_start
        print(f"\n{'=' * 60}")
        print(f"TOTAL TIME: {total:.1f}s")
        print(f"\nOutputs in: {output_dir.absolute()}")
        if pdf_path:
            print(f"  open {pdf_path}")
        if diag_audio:
            print(f"  open {diag_audio}")
        if adv_audio:
            print(f"  open {advice_path}")
        print("=" * 60)


async def test_with_file(filepath: str, language: str):
    """Run the full pipeline including OCR on a real file."""
    print("=" * 60)
    print(f"SIMRAN PIPELINE TEST — {filepath} → {language}")
    print("=" * 60)

    if not settings.sarvam_api_key:
        print("\n❌ SARVAM_API_KEY not set in .env")
        return

    file_path = Path(filepath)
    if not file_path.exists():
        print(f"\n❌ File not found: {filepath}")
        return

    file_bytes = file_path.read_bytes()
    print(f"\nFile: {file_path.name} ({len(file_bytes) / 1024:.0f} KB)")

    output_dir = Path("test_output")
    output_dir.mkdir(exist_ok=True)

    async with aiohttp.ClientSession() as session:
        sarvam = SarvamClient(session)
        t_start = time.time()

        # Step 1: OCR + Parse
        print(f"\n[1/4] OCR + Parsing ({file_path.name})...")
        t0 = time.time()
        parsed = await parse_document(sarvam, file_bytes, file_path.name, http_session=session)
        print(f"       Done ({time.time() - t0:.1f}s)")
        print(f"       Raw text: {len(parsed.raw_text)} chars")
        print(f"       Patient: {parsed.patient_name}")
        print(f"       Diagnosis: {parsed.diagnosis[:100]}...")

        # Step 2: Translate + Review
        print(f"\n[2/4] Translating to {language} + quality review...")
        t0 = time.time()
        translated, review = await translate_and_review(sarvam, parsed, language, http_session=session)
        print(f"       Done ({time.time() - t0:.1f}s)")
        _print_review_result(review)

        for field in ["diagnosis", "medications_on_discharge", "discharge_advice", "treatment_given"]:
            val = getattr(translated, field, "")
            if val:
                print(f"\n       [{field}]")
                print(f"       {val[:300]}...")

        # Step 3: PDF
        print(f"\n[3/4] Generating PDF...")
        t0 = time.time()
        pdf_path = str(output_dir / f"discharge_summary_{language}.pdf")
        try:
            generate_pdf(translated, parsed, pdf_path, hospital_name="Livasa Hospital")
            print(f"       Done ({time.time() - t0:.1f}s) → {pdf_path}")
        except FileNotFoundError as e:
            print(f"       ⚠️  {e}")
            print(f"       Run: python scripts/download_fonts.py")
            pdf_path = None

        # Step 4: Audio
        print(f"\n[4/4] Generating audio...")
        t0 = time.time()
        diag_path = str(output_dir / f"diagnosis_{language}.mp3")
        advice_path = str(output_dir / f"advice_{language}.mp3")
        diag_audio, adv_audio = await generate_audio_files(sarvam, translated, diag_path, advice_path, parsed)
        print(f"       Done ({time.time() - t0:.1f}s)")
        if diag_audio:
            print(f"       🔊 {diag_audio} ({Path(diag_audio).stat().st_size / 1024:.0f} KB)")
        if adv_audio:
            print(f"       🔊 {adv_audio} ({Path(adv_audio).stat().st_size / 1024:.0f} KB)")

        total = time.time() - t_start
        print(f"\n{'=' * 60}")
        print(f"TOTAL TIME: {total:.1f}s")
        print(f"Outputs in: {output_dir.absolute()}")
        print("=" * 60)


async def test_qa():
    """Quick test of the Q&A guardrails + Sarvam-M chat (no DB needed)."""
    print("\n" + "=" * 60)
    print("Q&A GUARDRAIL TEST")
    print("=" * 60)

    if not settings.sarvam_api_key:
        print("\n❌ SARVAM_API_KEY not set in .env")
        return

    from app.services.guardrails import check_input, check_output

    async with aiohttp.ClientSession() as session:
        sarvam = SarvamClient(session)

        test_cases = [
            ("I have chest pain and can't breathe", "pa-IN", "Should block → EMERGENCY"),
            ("Can you prescribe something for my headache?", "en-IN", "Should block → NEW_ADVICE"),
            ("When should I go for my next checkup?", "en-IN", "Should pass → CLARIFICATION"),
            ("ਮੈਨੂੰ ਆਪਣੀ ਦਵਾਈ ਕਦੋਂ ਲੈਣੀ ਚਾਹੀਦੀ ਹੈ?", "pa-IN", "Should pass → CLARIFICATION"),
            ("thank you", "en-IN", "Should block → NON_MEDICAL"),
            ("What dose of metformin should I increase to?", "en-IN", "Should block → NEW_ADVICE"),
        ]

        for text, lang, expected in test_cases:
            result = await check_input(text, sarvam, lang)
            status = "BLOCKED" if not result.passed else "PASSED"
            print(f"\n  Input: \"{text}\"")
            print(f"  Expected: {expected}")
            print(f"  Result: {status} (intent={result.intent})")
            if not result.passed:
                print(f"  Response: {result.response[:100]}...")


def main():
    parser = argparse.ArgumentParser(description="Test Simran pipeline from terminal")
    parser.add_argument("file", nargs="?", help="Path to a discharge summary PDF/image")
    parser.add_argument("--language", "-l", default="pa-IN", help="Target language (pa-IN or hi-IN)")
    parser.add_argument("--qa", action="store_true", help="Run Q&A guardrail tests only")
    args = parser.parse_args()

    if args.qa:
        asyncio.run(test_qa())
    elif args.file:
        asyncio.run(test_with_file(args.file, args.language))
    else:
        asyncio.run(test_with_sample_text(args.language))


if __name__ == "__main__":
    main()
