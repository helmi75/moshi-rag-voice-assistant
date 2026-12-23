"""Le premier appel après un démarrage n'attend aucun import (ASSISTANTE-211).

Le 23/12/2026, la voix s'est figée 3,5 s sur l'appel 311 : le premier travail confié au
modèle chargeait des centaines de modules dans la boucle d'événements. Joué dans un processus
neuf : dans la suite, d'autres tests ont déjà tout chargé."""
import subprocess
import sys
from pathlib import Path

_SCENARIO = """
import asyncio, sys
import httpx
from fastapi.testclient import TestClient
from app import llm
from app.main import app

with TestClient(app):
    pass
avant = set(sys.modules)

def repondre(_requete):
    return httpx.Response(200, json={"id": "1", "object": "chat.completion", "created": 1, "model": "m",
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": "Bonjour"}}]})

async def premier_travail():
    from app.voice.bot import llm_extra_body
    client = llm.get_client().with_options(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(repondre)))
    await client.chat.completions.create(model="m", tools=llm._openai_tools(), extra_body=None,
                                         messages=[{"role": "user", "content": "x"}])

asyncio.run(premier_travail())
tardifs = sorted(m for m in set(sys.modules) - avant if m.split(".")[0] in ("openai", "app", "pipecat"))
print("TARDIFS", len(tardifs), tardifs[:5])
"""


def test_le_premier_travail_ne_charge_plus_rien():
    rendu = subprocess.run([sys.executable, "-W", "ignore", "-c", _SCENARIO], capture_output=True,
                           text=True, timeout=120, cwd=Path(__file__).parent.parent)
    assert "TARDIFS 0 []" in rendu.stdout, rendu.stdout[-500:] + rendu.stderr[-1500:]
