"""Zorg dat de repo-root op sys.path staat, zodat `wp_seo_audit` en `tests`
importeerbaar zijn ongeacht van waaruit pytest wordt gestart."""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
