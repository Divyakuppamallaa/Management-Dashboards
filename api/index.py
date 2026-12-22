"""Vercel serverless entry point for the HireFlow FastAPI application.

Vercel loads this file by path, not as part of a package. Loading
backend/main.py that way breaks its relative imports, so this file puts the
repository root on sys.path and imports the app through the ``backend``
package instead. Local development and Render still use backend.main:app.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.main import app  # noqa: E402

__all__ = ["app"]
