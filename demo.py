"""Lance toute la démo en une commande : simulateur + API + dashboard.

    uv run python demo.py                 # reprend la démo là où elle en était
    uv run python demo.py --nouvelle      # repart du 12/01/2009 et avance jusqu'au four oublié (15/01 21 h 40)
    uv run python demo.py --avance "2009-01-14 18:00" --vitesse 5

Ctrl+C arrête les trois programmes. Pour développer une seule brique, il vaut mieux
la lancer seule dans son terminal (voir README) : ses messages sont plus lisibles.
Fonctionne sous Windows, Mac et Linux (pas de script .bat ou .sh à maintenir).
"""

import argparse
import signal
import subprocess
import sys
import time

import httpx

SCENARIO = "2009-01-15 21:40"


def main() -> None:
    p = argparse.ArgumentParser(description="Lance simulateur, API et dashboard ensemble.")
    p.add_argument("--nouvelle", action="store_true", help=f"efface la démo et avance jusqu'au {SCENARIO}")
    p.add_argument("--avance", help="avance vite jusqu'à cette heure simulée")
    p.add_argument("--vitesse", type=float, default=1, help="minutes simulées par seconde (défaut 1)")
    args = p.parse_args()

    py = sys.executable  # le Python du .venv, puisqu'on est lancé par « uv run »
    simu = [py, "-m", "simulateur.rejeu", "--vitesse", str(args.vitesse)]
    if args.nouvelle:
        simu += ["--reinitialiser", "--avance", args.avance or SCENARIO]
    elif args.avance:
        simu += ["--avance", args.avance]

    programmes = []
    try:
        print("1/3 API sur http://localhost:8000 (doc : /docs)")
        programmes.append(subprocess.Popen([py, "-m", "fastapi", "run", "api/main.py", "--port", "8000"]))
        for _ in range(60):  # on attend que l'API réponde avant d'ouvrir le dashboard
            try:
                httpx.get("http://localhost:8000/etat", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.5)
        print("2/3 Simulateur :", " ".join(simu[1:]))
        programmes.append(subprocess.Popen(simu))
        print("3/3 Dashboard sur http://localhost:8501")
        programmes.append(subprocess.Popen([py, "-m", "streamlit", "run", "dashboard/Accueil.py"]))
        print("Tout tourne. Ctrl+C pour tout arrêter.")
        while all(pr.poll() is None for pr in programmes):
            time.sleep(1)
        print("Un des programmes s'est arrêté (voir son message plus haut) : on arrête les autres.")
    except KeyboardInterrupt:
        print("\nArrêt demandé.")
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)  # un 2e Ctrl+C ne doit pas couper le rangement
        for pr in programmes:
            if pr.poll() is None:
                pr.terminate()
        for pr in programmes:
            try:
                pr.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pr.kill()


if __name__ == "__main__":
    main()
