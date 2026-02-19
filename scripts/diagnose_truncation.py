"""
Diagnose the truncation bug by tracing text at every pipeline boundary.

Instruments: OCR → Parse → Translate → PDF → PDF-text-extract
At each boundary, logs character count, last 200 chars, and known markers.

Usage:
    python scripts/diagnose_truncation.py path/to/discharge.pdf
    python scripts/diagnose_truncation.py path/to/discharge.pdf --language hi-IN
    python scripts/diagnose_truncation.py --from-json test_output/translated.json  # skip API calls

The script prints a clear verdict: which stage truncates the data.
"""

import asyncio
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

# Known markers that MUST appear if investigations are complete
# (Adjust these to match the specific DS being tested)
INVESTIGATION_MARKERS = [
    "Urine",
    "R/M",
    "haematuria",
    "Chest X-ray",
    "X-ray",
    "USG",
    "Coagulation",
    "INR",
    "PT",
]


def _check_markers(text: str, label: str) -> dict:
    """Check which investigation markers are present."""
    results = {}
    print(f"\n  --- {label}: Marker Check ---")
    for marker in INVESTIGATION_MARKERS:
        found = marker.lower() in text.lower()
        results[marker] = found
        status = "FOUND" if found else "MISSING"
        print(f"    [{status}] {marker}")
    return results


def _show_text_boundary(text: str, label: str) -> None:
    """Print diagnostic info about a text boundary."""
    print(f"\n{'='*60}")
    print(f"STAGE: {label}")
    print(f"{'='*60}")
    print(f"  Length: {len(text)} chars, {text.count(chr(10))} lines")
    if len(text) > 400:
        print(f"\n  First 200 chars:")
        print(f"  {text[:200]}")
        print(f"\n  Last 200 chars:")
        print(f"  {text[-200:]}")
    else:
        print(f"\n  Full text:")
        print(f"  {text}")


async def diagnose_file(filepath: str, language: str):
    """Run full pipeline with diagnostics at every boundary."""
    import aiohttp
    from app.config import get_settings
    from app.clients.sarvam import SarvamClient
    from app.services.document_parser import parse_document
    from app.services.translator import translate_and_review
    from app.services.pdf_generator import generate_pdf

    settings = get_settings()
    if not settings.sarvam_api_key:
        print("ERROR: SARVAM_API_KEY not set in .env")
        return

    file_path = Path(filepath)
    file_bytes = file_path.read_bytes()
    print(f"Input file: {file_path.name} ({len(file_bytes)/1024:.0f} KB)")

    output_dir = Path("test_output")
    output_dir.mkdir(exist_ok=True)

    async with aiohttp.ClientSession() as session:
        sarvam = SarvamClient(session)

        # ── STAGE 1: OCR + Parse ──
        print(f"\n[1/4] OCR + Parsing...")
        t0 = time.time()
        parsed = await parse_document(sarvam, file_bytes, file_path.name, http_session=session)
        print(f"  Done ({time.time()-t0:.1f}s)")

        _show_text_boundary(parsed.raw_text, "1a. RAW OCR TEXT")
        _check_markers(parsed.raw_text, "RAW OCR")

        _show_text_boundary(parsed.clinical_course, "1b. PARSED clinical_course (English)")
        cc_markers = _check_markers(parsed.clinical_course, "PARSED clinical_course")

        # Save parsed JSON for offline re-runs
        parsed_json = parsed.model_dump()
        parsed_file = output_dir / "parsed.json"
        with open(parsed_file, "w") as f:
            json.dump(parsed_json, f, ensure_ascii=False, indent=2)
        print(f"\n  Saved: {parsed_file}")

        # ── STAGE 2: Translate ──
        print(f"\n[2/4] Translating to {language}...")
        t0 = time.time()
        translated, review = await translate_and_review(sarvam, parsed, language, http_session=session)
        print(f"  Done ({time.time()-t0:.1f}s)")

        _show_text_boundary(translated.clinical_course, "2. TRANSLATED clinical_course (target language)")
        tr_markers = _check_markers(translated.clinical_course, "TRANSLATED clinical_course")

        # Save translated JSON
        translated_json = translated.model_dump()
        translated_file = output_dir / "translated.json"
        with open(translated_file, "w") as f:
            json.dump(translated_json, f, ensure_ascii=False, indent=2)
        print(f"\n  Saved: {translated_file}")

        # ── STAGE 3: Generate PDF ──
        print(f"\n[3/4] Generating PDF...")
        pdf_path = str(output_dir / f"diagnose_{language}.pdf")
        generate_pdf(translated, parsed, pdf_path, hospital_name="Livasa Hospital")
        print(f"  PDF: {pdf_path}")

        # ── STAGE 4: Extract text from PDF ──
        print(f"\n[4/4] Extracting text from PDF...")
        import pdfplumber
        full_pdf_text = ""
        with pdfplumber.open(pdf_path) as pdf_doc:
            print(f"  Pages: {len(pdf_doc.pages)}")
            for i, page in enumerate(pdf_doc.pages):
                page_text = page.extract_text() or ""
                full_pdf_text += page_text + "\n"
                print(f"  Page {i+1}: {len(page_text)} chars")

        _show_text_boundary(full_pdf_text, "4. EXTRACTED PDF TEXT (all pages)")
        pdf_markers = _check_markers(full_pdf_text, "EXTRACTED PDF")

        # ── VERDICT ──
        print(f"\n{'='*60}")
        print("VERDICT: Where does truncation occur?")
        print(f"{'='*60}")

        raw_ok = all(cc_markers.values())
        parsed_ok = all(cc_markers.values())
        translated_ok = all(tr_markers.values())
        pdf_ok = all(pdf_markers.values())

        if not parsed_ok:
            print("  >>> TRUNCATION IN PARSING (LLM extraction)")
            print("  The LLM is dropping investigation data from clinical_course.")
            print("  Root cause: likely token limit in parsing LLM call.")
            missing = [m for m, v in cc_markers.items() if not v]
            print(f"  Missing markers: {missing}")
        elif not translated_ok:
            print("  >>> TRUNCATION IN TRANSLATION")
            print("  The translation API is dropping content.")
            missing = [m for m, v in tr_markers.items() if not v]
            print(f"  Missing markers: {missing}")
        elif not pdf_ok:
            print("  >>> TRUNCATION IN PDF GENERATION")
            print("  The PDF renderer is losing content.")
            missing = [m for m, v in pdf_markers.items() if not v]
            print(f"  Missing markers: {missing}")
        else:
            print("  >>> NO TRUNCATION DETECTED")
            print("  All markers present at every stage.")
            print("  If the user still sees truncation, check the PDF viewer.")

        print()


def diagnose_from_json(json_path: str, language: str):
    """Re-run PDF generation from saved translated JSON (no API calls needed)."""
    from app.models.schemas import TranslatedDS, ParsedDS
    from app.services.pdf_generator import generate_pdf

    with open(json_path) as f:
        data = json.load(f)

    translated = TranslatedDS(**data)
    parsed = ParsedDS(
        patient_name=data.get("_patient_name", "Test Patient"),
        raw_text="(from JSON)",
    )

    output_dir = Path("test_output")
    output_dir.mkdir(exist_ok=True)

    print(f"Loaded translated JSON: {json_path}")
    _show_text_boundary(translated.clinical_course, "INPUT clinical_course")
    input_markers = _check_markers(translated.clinical_course, "INPUT")

    pdf_path = str(output_dir / f"diagnose_from_json.pdf")
    generate_pdf(translated, parsed, pdf_path, hospital_name="Livasa Hospital")
    print(f"\nPDF: {pdf_path}")

    import pdfplumber
    full_pdf_text = ""
    with pdfplumber.open(pdf_path) as pdf_doc:
        print(f"Pages: {len(pdf_doc.pages)}")
        for i, page in enumerate(pdf_doc.pages):
            page_text = page.extract_text() or ""
            full_pdf_text += page_text + "\n"

    _show_text_boundary(full_pdf_text, "EXTRACTED PDF TEXT")
    pdf_markers = _check_markers(full_pdf_text, "PDF OUTPUT")

    print(f"\n{'='*60}")
    print("VERDICT")
    print(f"{'='*60}")
    if all(input_markers.values()) and not all(pdf_markers.values()):
        print("  >>> PDF GENERATOR IS DROPPING CONTENT")
        missing = [m for m, v in pdf_markers.items() if not v]
        print(f"  Missing: {missing}")
    elif not all(input_markers.values()):
        print("  >>> INPUT DATA ALREADY TRUNCATED (not a PDF generator bug)")
        missing = [m for m, v in input_markers.items() if not v]
        print(f"  Missing in input: {missing}")
    else:
        print("  >>> ALL CONTENT PRESENT — no truncation detected")


def main():
    parser = argparse.ArgumentParser(description="Diagnose DS truncation bug")
    parser.add_argument("file", nargs="?", help="Path to discharge summary PDF/image")
    parser.add_argument("--language", "-l", default="pa-IN")
    parser.add_argument("--from-json", help="Re-run from saved translated.json (offline)")
    args = parser.parse_args()

    if args.from_json:
        diagnose_from_json(args.from_json, args.language)
    elif args.file:
        asyncio.run(diagnose_file(args.file, args.language))
    else:
        print("Usage:")
        print("  python scripts/diagnose_truncation.py path/to/discharge.pdf")
        print("  python scripts/diagnose_truncation.py --from-json test_output/translated.json")


if __name__ == "__main__":
    main()
