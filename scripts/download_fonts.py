"""Download Google Noto Sans fonts for Indic scripts."""

import os
import urllib.request
from pathlib import Path

FONTS_DIR = Path(__file__).parent.parent / "app" / "fonts"

# Google Noto Sans fonts — direct download URLs from GitHub
FONTS = {
    "NotoSansGurmukhi-Regular.ttf": "https://github.com/google/fonts/raw/main/ofl/notosansgurmukhi/NotoSansGurmukhi%5Bwght%5D.ttf",
    "NotoSansDevanagari-Regular.ttf": "https://github.com/google/fonts/raw/main/ofl/notosansdevanagari/NotoSansDevanagari%5Bwght%5D.ttf",
    "NotoSans-Regular.ttf": "https://github.com/google/fonts/raw/main/ofl/notosans/NotoSans%5Bwdth,wght%5D.ttf",
    "NotoSansTamil-Regular.ttf": "https://github.com/google/fonts/raw/main/ofl/notosanstamil/NotoSansTamil%5Bwght%5D.ttf",
    "NotoSansKannada-Regular.ttf": "https://github.com/google/fonts/raw/main/ofl/notosanskannada/NotoSansKannada%5Bwght%5D.ttf",
    "NotoSansTelugu-Regular.ttf": "https://github.com/google/fonts/raw/main/ofl/notosanstelugu/NotoSansTelugu%5Bwght%5D.ttf",
    "NotoSansBengali-Regular.ttf": "https://github.com/google/fonts/raw/main/ofl/notosansbengali/NotoSansBengali%5Bwght%5D.ttf",
    "NotoSansGujarati-Regular.ttf": "https://github.com/google/fonts/raw/main/ofl/notosansgujarati/NotoSansGujarati%5Bwght%5D.ttf",
    "NotoSansMalayalam-Regular.ttf": "https://github.com/google/fonts/raw/main/ofl/notosansmalayalam/NotoSansMalayalam%5Bwght%5D.ttf",
}


def main():
    FONTS_DIR.mkdir(parents=True, exist_ok=True)

    for filename, url in FONTS.items():
        filepath = FONTS_DIR / filename
        if filepath.exists():
            print(f"  Already exists: {filename}")
            continue

        print(f"  Downloading {filename}...")
        try:
            urllib.request.urlretrieve(url, filepath)
            size_kb = filepath.stat().st_size / 1024
            print(f"  OK ({size_kb:.0f} KB)")
        except Exception as e:
            print(f"  FAILED: {e}")
            # Try alternative static URL
            alt_url = f"https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/{filename.replace('-Regular.ttf', '').lower()}/{filename}"
            try:
                urllib.request.urlretrieve(alt_url, filepath)
                print(f"  OK (alt source)")
            except Exception:
                print(f"  Could not download {filename}. Please download manually.")

    print(f"\nFonts directory: {FONTS_DIR}")
    print(f"Files: {len(list(FONTS_DIR.glob('*.ttf')))}")


if __name__ == "__main__":
    main()
