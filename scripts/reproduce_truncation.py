"""
Reproduction script for PDF truncation bug.

Generates a PDF with a realistic, long clinical_course section (Punjabi)
that includes extensive investigation data — simulating the real DS where
content cuts off at "Urine R/M: ਪਿਸ਼ਾਬ" and loses everything after.

Usage:
    cd /Users/AJ/Desktop/CC_Experiments/Simran
    source venv/bin/activate
    python scripts/reproduce_truncation.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.models.schemas import TranslatedDS, ParsedDS
from app.services.pdf_generator import generate_pdf

# Realistic long clinical_course in Punjabi — modeled on the real DS
# that triggers the bug. Includes investigations, imaging, and labs.
LONG_CLINICAL_COURSE = """ਮਰੀਜ਼ ਨੂੰ 3 ਦਿਨਾਂ ਤੋਂ ਤੇਜ਼ ਬੁਖਾਰ, ਖੰਘ ਅਤੇ ਸਾਹ ਲੈਣ ਵਿੱਚ ਤਕਲੀਫ਼ ਨਾਲ ਦਾਖ਼ਲ ਕੀਤਾ ਗਿਆ। ਜਾਂਚ ਤੋਂ ਪਤਾ ਲੱਗਾ ਕਿ SpO2 88% ਰੂਮ ਏਅਰ 'ਤੇ ਸੀ। ਸੱਜੇ ਹੇਠਲੇ ਹਿੱਸੇ ਵਿੱਚ crepitations ਸੁਣਾਈ ਦਿੱਤੀਆਂ। CURB-65 Score: 3/5 — ਗੰਭੀਰ ਨਿਮੋਨੀਆ। ICU ਵਿੱਚ ਦਾਖ਼ਲ ਕੀਤਾ ਗਿਆ।

ਇਲਾਜ ਦੀ ਕਾਰਵਾਈ:
IV Piperacillin-Tazobactam 4.5g TDS ਅਤੇ Azithromycin 500mg OD ਸ਼ੁਰੂ ਕੀਤੀ ਗਈ। ਆਕਸੀਜਨ ਨੈਜ਼ਲ ਕੈਨੂਲਾ 4L/min ਨਾਲ ਦਿੱਤੀ ਗਈ। IV fluids ਅਤੇ ਬੁਖਾਰ ਘਟਾਉਣ ਵਾਲੀ ਦਵਾਈ (Paracetamol 1g TDS) ਦਿੱਤੀ ਗਈ। Nebulization ਨਾਲ Levosalbutamol + Ipratropium TDS ਦਿੱਤੀ ਗਈ। DVT prophylaxis ਲਈ Enoxaparin 40mg SC OD ਸ਼ੁਰੂ ਕੀਤੀ।

ਜਾਂਚ ਨਤੀਜੇ (Investigations):

CBC:
Hb: 11.2 g/dL
TLC: 18,500/μL (Neutrophils 85%, Lymphocytes 10%)
Platelets: 1,45,000/μL
ESR: 65 mm/hr

Kidney Function Tests (KFT):
Blood Urea: 52 mg/dL
Serum Creatinine: 1.8 mg/dL (ਵਧਿਆ ਹੋਇਆ)
Sodium: 134 mEq/L
Potassium: 4.2 mEq/L

Liver Function Tests (LFT):
Total Bilirubin: 1.1 mg/dL
SGOT/AST: 48 U/L
SGPT/ALT: 42 U/L
Alkaline Phosphatase: 110 U/L
Total Protein: 5.8 g/dL
Albumin: 2.9 g/dL (ਘੱਟ)

Blood Sugar:
Fasting: 145 mg/dL
Post-Prandial: 220 mg/dL
HbA1c: 7.8%

ABG (ਦਾਖ਼ਲੇ ਸਮੇਂ):
pH: 7.35, pCO2: 32 mmHg, pO2: 58 mmHg, HCO3: 18 mEq/L, SpO2: 88%
ਨਤੀਜਾ: Type 1 Respiratory Failure with compensated metabolic acidosis

CRP: 185 mg/L (ਬਹੁਤ ਵਧਿਆ)
Procalcitonin: 4.2 ng/mL (ਗੰਭੀਰ ਬੈਕਟੀਰੀਅਲ ਇਨਫੈਕਸ਼ਨ)
D-Dimer: 1.8 μg/mL FEU

Blood Culture: ਕੋਈ ਬੈਕਟੀਰੀਆ ਨਹੀਂ ਮਿਲਿਆ (48 ਘੰਟੇ ਬਾਅਦ)
Sputum Culture: Klebsiella pneumoniae — Sensitive to Piperacillin-Tazobactam, Meropenem; Resistant to Ampicillin, Ceftriaxone

Urine R/M: ਪਿਸ਼ਾਬ ਦੀ ਜਾਂਚ
Colour: ਪੀਲਾ, Turbid
pH: 5.5
Protein: Trace
Sugar: 1+
RBC: 8-10/HPF (microscopic haematuria)
WBC: 3-5/HPF
Epithelial Cells: Few

Chest X-ray (PA view):
ਸੱਜੇ ਹੇਠਲੇ ਲੋਬ ਵਿੱਚ consolidation ਦਿਖਾਈ ਦਿੱਤੀ। ਸੱਜੇ ਪਾਸੇ ਥੋੜ੍ਹਾ pleural effusion। ਕੋਈ pneumothorax ਨਹੀਂ। ਦਿਲ ਦਾ ਆਕਾਰ ਆਮ।

USG Abdomen (Day 6):
ਦੋਵੇਂ ਗੁਰਦੇ ਆਮ ਆਕਾਰ ਦੇ। ਜਿਗਰ ਅਤੇ ਤਿੱਲੀ ਆਮ। Pelvis ਵਿੱਚ ਥੋੜ੍ਹਾ free fluid ਮਿਲਿਆ। ਪੱਥਰੀ ਨਹੀਂ ਮਿਲੀ।

Coagulation Profile:
INR: 1.4
PT: 16 sec (control 12 sec)
aPTT: 34 sec

ਇਲਾਜ ਦੀ ਪ੍ਰਗਤੀ:
ਦਿਨ 3 ਤੱਕ ਬੁਖਾਰ ਘੱਟ ਹੋ ਗਿਆ। SpO2 94% ਰੂਮ ਏਅਰ 'ਤੇ ਸੁਧਰ ਗਈ। ਦਿਨ 4 'ਤੇ ਐਂਟੀਬਾਇਓਟਿਕ ਬਦਲ ਕੇ oral Amoxicillin-Clavulanate ਕੀਤੀ। ਕਿਡਨੀ ਫੰਕਸ਼ਨ ਸੁਧਰ ਕੇ Creatinine 1.2 mg/dL ਹੋ ਗਈ। ਮਰੀਜ਼ ਦੀ ਹਾਲਤ ਵਿੱਚ ਲਗਾਤਾਰ ਸੁਧਾਰ ਹੋਇਆ।"""

DIAGNOSIS = "ਗੰਭੀਰ Community-Acquired Pneumonia (ਸੱਜੇ ਹੇਠਲੇ ਲੋਬ) — Klebsiella pneumoniae\nType 2 Diabetes Mellitus (ਬੇਕਾਬੂ, HbA1c 7.8%)\nAcute Kidney Injury (ਹੱਲ ਹੋ ਗਈ)"

TREATMENT = """1. IV Piperacillin-Tazobactam 4.5g TDS x 4 ਦਿਨ
2. Tab Azithromycin 500mg OD x 5 ਦਿਨ
3. ਆਕਸੀਜਨ ਥੈਰੇਪੀ — ਨੈਜ਼ਲ ਕੈਨੂਲਾ 2-4 L/min
4. Nebulization — Levosalbutamol + Ipratropium TDS
5. IV Paracetamol 1g TDS (ਬੁਖਾਰ ਲਈ)
6. Enoxaparin 40mg SC OD (DVT ਰੋਕਥਾਮ)
7. Insulin ਸਲਾਈਡਿੰਗ ਸਕੇਲ"""

DISCHARGE_CONDITION = "ਮਰੀਜ਼ ਸਥਿਰ ਹਾਲਤ ਵਿੱਚ ਹੈ। ਬੁਖਾਰ ਨਹੀਂ। SpO2 96% ਰੂਮ ਏਅਰ 'ਤੇ।"

MEDS = """1. Tab Amoxicillin-Clavulanate 625mg — ਦਿਨ ਵਿੱਚ ਤਿੰਨ ਵਾਰ, 7 ਦਿਨ
2. Tab Metformin 500mg — ਖਾਣੇ ਤੋਂ ਬਾਅਦ ਦਿਨ ਵਿੱਚ ਦੋ ਵਾਰ
3. Tab Pantoprazole 40mg — ਸਵੇਰੇ ਖਾਲੀ ਪੇਟ
4. Tab Amlodipine 5mg — ਦਿਨ ਵਿੱਚ ਇੱਕ ਵਾਰ
5. Syp Ambrodil-S — 10ml ਦਿਨ ਵਿੱਚ ਤਿੰਨ ਵਾਰ, 5 ਦਿਨ
6. Cap Methylcobalamin 1500mcg — ਰੋਜ਼ਾਨਾ"""

ADVICE = """1. ਪੂਰਾ ਆਰਾਮ ਕਰੋ। ਘੱਟੋ-ਘੱਟ 1 ਹਫ਼ਤਾ ਭਾਰੀ ਕੰਮ ਨਾ ਕਰੋ।
2. ਸਾਰੀਆਂ ਦਵਾਈਆਂ ਸਮੇਂ ਸਿਰ ਲਵੋ। ਐਂਟੀਬਾਇਓਟਿਕ ਦਾ ਪੂਰਾ ਕੋਰਸ ਖ਼ਤਮ ਕਰੋ।
3. ਰੋਜ਼ਾਨਾ ਬਲੱਡ ਸ਼ੂਗਰ ਚੈੱਕ ਕਰੋ। ਸ਼ੂਗਰ ਡਾਇਰੀ ਬਣਾਓ।
4. ਡਾਇਬਿਟੀਜ਼ ਡਾਈਟ ਫ਼ਾਲੋ ਕਰੋ — ਮਿੱਠਾ, ਚੌਲ, ਮੈਦਾ ਬੰਦ।
5. ਪਾਣੀ ਖੂਬ ਪੀਓ — ਘੱਟੋ-ਘੱਟ 2-3 ਲੀਟਰ ਰੋਜ਼ਾਨਾ।"""

FOLLOW_UP = """1. Dr. Amarjeet Kaur, Medicine OPD — 15/02/2026, ਸਵੇਰੇ 10 ਵਜੇ
2. Chest X-ray ਦੁਬਾਰਾ — 20/02/2026
3. KFT ਅਤੇ CBC — 1 ਹਫ਼ਤੇ ਬਾਅਦ
4. HbA1c — 3 ਮਹੀਨੇ ਬਾਅਦ"""

EMERGENCY = """- 101°F ਤੋਂ ਵੱਧ ਬੁਖਾਰ
- ਸਾਹ ਲੈਣ ਵਿੱਚ ਤਕਲੀਫ਼ ਜਾਂ ਛਾਤੀ ਵਿੱਚ ਦਰਦ
- ਖੰਘ ਵਿੱਚ ਖ਼ੂਨ
- ਬਲੱਡ ਸ਼ੂਗਰ > 400 mg/dL ਜਾਂ < 70 mg/dL
- ਚੱਕਰ ਆਉਣਾ ਜਾਂ ਬੇਹੋਸ਼ੀ"""


def main():
    translated = TranslatedDS(
        language="pa-IN",
        diagnosis=DIAGNOSIS,
        clinical_course=LONG_CLINICAL_COURSE,
        treatment_given=TREATMENT,
        discharge_condition=DISCHARGE_CONDITION,
        medications_on_discharge=MEDS,
        discharge_advice=ADVICE,
        follow_up=FOLLOW_UP,
        emergency_instructions=EMERGENCY,
    )

    parsed = ParsedDS(
        patient_name="Harpreet Singh",
        age="55 years",
        gender="Male",
        admission_date="01/02/2026",
        discharge_date="06/02/2026",
        diagnosis="Severe CAP, T2DM, AKI",
        raw_text="(test reproduction)",
    )

    output = Path("test_output")
    output.mkdir(exist_ok=True)
    pdf_path = str(output / "truncation_test.pdf")

    print(f"Clinical course text length: {len(LONG_CLINICAL_COURSE)} chars")
    print(f"Clinical course line count: {LONG_CLINICAL_COURSE.count(chr(10))} lines")
    print()

    generate_pdf(translated, parsed, pdf_path, hospital_name="Livasa Hospital")
    print(f"PDF generated: {pdf_path}")

    # Check page count by reading the PDF
    with open(pdf_path, "rb") as f:
        content = f.read()
    # Quick page count: count "/Type /Page" occurrences (excluding /Pages)
    import re
    pages = len(re.findall(rb'/Type\s*/Page(?!s)', content))
    print(f"Page count: {pages}")

    # Check if key strings that should appear AFTER the truncation point are in the PDF
    # These are the items the user says are being lost:
    markers = [
        ("Urine R/M", "Before truncation point"),
        ("microscopic haematuria", "LOST — after truncation"),
        ("Chest X-ray", "LOST — after truncation"),
        ("USG", "LOST — after truncation"),
        ("Coagulation", "LOST — after truncation"),
        ("INR", "LOST — after truncation"),
        ("PT: 16", "LOST — after truncation"),
    ]

    # Extract text from PDF using pdfplumber for reliable text extraction
    try:
        import pdfplumber
        full_text = ""
        with pdfplumber.open(pdf_path) as pdf_doc:
            for i, page in enumerate(pdf_doc.pages):
                page_text = page.extract_text() or ""
                full_text += page_text + "\n"
                print(f"  Page {i+1}: {len(page_text)} chars extracted")

        print()
        print("=== MARKER CHECK ===")
        for marker, label in markers:
            found = marker in full_text
            status = "FOUND" if found else "MISSING"
            print(f"  [{status}] '{marker}' — {label}")

        # Show last 200 chars of extracted text to see where it cuts off
        print()
        print("=== LAST 300 CHARS OF EXTRACTED TEXT ===")
        print(full_text[-300:])
    except ImportError:
        print("\npdfplumber not installed — open the PDF manually to check")
        print(f"  open {pdf_path}")


if __name__ == "__main__":
    main()
