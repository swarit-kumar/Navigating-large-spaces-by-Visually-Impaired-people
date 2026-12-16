"""Download SegFormer-B0 ADE20K once for offline professor demos.

Run after `pip install -r requirements.txt` while internet is available:
    python scripts/download_wall_model.py

The application automatically prefers this local copy afterwards.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import Config


def main():
    from transformers import AutoImageProcessor, SegformerForSemanticSegmentation

    destination = Path(Config.WALL_SEGFORMER_LOCAL_DIR)
    destination.mkdir(parents=True, exist_ok=True)

    print(f"Downloading {Config.WALL_SEGFORMER_MODEL} ...")
    processor = AutoImageProcessor.from_pretrained(Config.WALL_SEGFORMER_MODEL)
    model = SegformerForSemanticSegmentation.from_pretrained(Config.WALL_SEGFORMER_MODEL)

    processor.save_pretrained(destination)
    model.save_pretrained(destination, safe_serialization=True)
    print(f"Saved wall model to: {destination}")
    print("The web app will now use this local copy and can run the wall model offline.")


if __name__ == '__main__':
    main()
