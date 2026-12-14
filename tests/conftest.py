"""Réglages communs des tests.

Par défaut, les tests tournent en mode FACTICE : on vide DATABASE_URL avant que l'API soit
importée, pour ne jamais toucher à la vraie base Neon même si un .env existe sur le poste.
Les tests d'intégration (tests/test_integration.py) utilisent DATABASE_URL_TEST s'il existe.
"""

import os
import sys
from pathlib import Path

os.environ["DATABASE_URL"] = ""
sys.path.insert(0, str(Path(__file__).parent))  # pour « from fabrique import fabriquer »
