"""Keep AI model downloads inside the project, because C: is nearly full.

Docling and Hugging Face read these when they are imported, so they are set here,
before any other module of this package loads.
"""

import os
from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parent.parent / "data" / "models"

os.environ.setdefault("HF_HOME", str(MODELS_DIR / "huggingface"))
os.environ.setdefault("DOCLING_CACHE_DIR", str(MODELS_DIR / "docling"))
# Plain downloads resume after a dropped connection; Xet downloads start over.
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
