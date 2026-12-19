"""Shared path constants for the bilingual webpage pipeline."""

from __future__ import annotations

from pathlib import Path

PIPELINE_DIR = Path(__file__).resolve().parent
SCRIPT_DIR = PIPELINE_DIR.parent
PROJECT_ROOT = SCRIPT_DIR.parent
WEB_DIR = PROJECT_ROOT / "web"
PATCHES_DIR = PROJECT_ROOT / "patches"
WRAPPER_JS = SCRIPT_DIR / "single-file-wrapper.mjs"
