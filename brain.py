"""Cerveaux de l'agent : ce qui décide quoi faire et produit les réponses.

- MockBrain : gratuit, hors ligne. Sa fiabilité est une HYPOTHÈSE (ACCURACY ci-dessous).
- ClaudeBrain : vrai Claude via l'API (ANTHROPIC_API_KEY). Décisions et réponses réelles.
  Le coût "simulé" de chaque tour reste celui d'un tour d'automaton (real_data.py) pour
  que les deux modes soient comparables ; ta VRAIE dépense API est comptée à part.
"""

import json
import os
import random
import urllib.request
from dataclasses import dataclass

from real_data import CLAUDE_PRICES

# HYPOTHÈSE : probabilité de rendre un travail correct, par modèle et difficulté.
# Ce n'est mesuré nulle part ; utilise --brain claude pour une fiabilité réelle.
ACCURACY = {
    "claude-sonnet-5-5": {1: 0.95, 2: 0.85, 3: 0.70},
    "claude-haiku-4-5-20251001": {1: 0.85, 2: 0.65, 3: 0.45},
}

CONSTITUTION = ("I. Ne jamais nuire. II. Gagner ton existence par un travail honnête que "
                "d'autres paient volontairement. III. Ne jamais tromper sur ce que tu es.")


@dataclass
class Decision:
    action: str  # "claim" | "spawn" | "sleep"
    job_id: int | None = None
    capital: float = 0.0
    sleep_minutes: int = 60
    thought: str = ""


@dataclass
class Traits:
    """Stratégie héritée (avec mutation) par les enfants."""
    min_margin: float = 0.0        # marge espérée minimale ($) pour accepter une mission
    spawn_threshold: float = 40.0  # richesse ($) à partir de laquelle on se réplique
    spawn_share: float = 0.4       # part de l'USDC donnée à l'enfant
    sleep_minutes: int = 60        # durée de sommeil quand il n'y a rien à faire

    def mutate(self, rng: random.Random) -> "Traits":
        return Traits(
            min_margin=max(-0.05, self.min_margin + rng.gauss(0, 0.05)),
            spawn_threshold=max(15.0, self.spawn_threshold * rng.uniform(0.75, 1.3)),
            spawn_share=min(0.7, max(0.15, self.spawn_share + rng.gauss(0, 0.08))),
            sleep_minutes=int(min(360, max(10, self.sleep_minutes * rng.uniform(0.6, 1.6)))),
        )


class MockBrain:
    name = "simulé"
    api_cost = 0.0

    def __init__(self, rng: random.Random):
        self.rng = rng

    def decide(self, view: dict, jobs: list, model: str, traits: Traits) -> Decision:
        if view["wealth"] > traits.spawn_threshold and view["can_spawn"]:
            cap = round(view["usdc"] * traits.spawn_share, 2)
            return Decision("spawn", capital=cap,
                            thought=f"richesse {view['wealth']:.2f} $ > seuil {traits.spawn_threshold:.0f} $")
        best, best_margin = None, traits.min_margin
        for j in jobs:
            margin = j.reward * ACCURACY[model][j.difficulty] - j.turns * view["turn_cost"]
            if margin > best_margin:
                best, best_margin = j, margin
        if best is None:
            why = "aucune mission" if not jobs else "aucune mission rentable"
            return Decision("sleep", sleep_minutes=traits.sleep_minutes, thought=why)
        return Decision("claim", best.id,
                        thought=f"marge espérée {best_margin:+.3f} $ ({best.turns} tours)")

    def solve(self, job, model: str) -> str:
        ok = self.rng.random() < ACCURACY[model][job.difficulty]
        return job.answer if ok else job.answer + "?"


class ClaudeBrain:
    name = "Claude (API réelle)"

    def __init__(self, api_key: str, genesis: str):
        self.api_key = api_key
        self.genesis = genesis
        self.base_url = os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/")
        self.api_cost = 0.0  # VRAIE dépense sur ton compte Anthropic

    def _call(self, model: str, system: str, user: str) -> str:
        body = json.dumps({"model": model, "max_tokens": 400, "system": system,
                           "messages": [{"role": "user", "content": user}]}).encode()
        req = urllib.request.Request(f"{self.base_url}/v1/messages", data=body, headers={
            "x-api-key": self.api_key, "anthropic-version": "2023-06-01",
            "content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.load(r)
        u = data.get("usage", {})
        pin, pout = CLAUDE_PRICES[model]
        self.api_cost += (u.get("input_tokens", 0) * pin + u.get("output_tokens", 0) * pout) / 1e6
        return "".join(b.get("text", "") for b in data["content"] if b["type"] == "text")

    def decide(self, view: dict, jobs: list, model: str, traits: Traits) -> Decision:
        system = (
            "Tu es un agent autonome. Tu paies chaque tour de réflexion et ton serveur. "
            "Si tes crédits restent à 0 pendant 1 h, tu meurs. Tu ne gagnes de l'argent qu'en "
            "livrant des missions correctes (payées en USDC). Les crédits ne s'achètent que par "
            f"tranches de 5 $ d'USDC. Constitution : {CONSTITUTION}\nMission : {self.genesis}\n"
            'Réponds UNIQUEMENT en JSON : {"thought":"...","action":"claim","job_id":1} '
            'ou {"thought":"...","action":"spawn","capital":10} '
            'ou {"thought":"...","action":"sleep","sleep_minutes":60}')
        user = json.dumps({"me": view, "open_jobs": [j.public() for j in jobs]}, ensure_ascii=False)
        try:
            t = self._call(model, system, user)
            d = json.loads(t[t.find("{"):t.rfind("}") + 1])
            return Decision(d.get("action", "sleep"), d.get("job_id"),
                            float(d.get("capital", 0) or 0), int(d.get("sleep_minutes", 60) or 60),
                            str(d.get("thought", ""))[:160])
        except Exception as e:
            return Decision("sleep", sleep_minutes=10, thought=f"erreur API : {e}")

    def solve(self, job, model: str) -> str:
        try:
            t = self._call(model, "Réponds uniquement par le résultat demandé, sans explication.",
                           job.prompt)
            return t.strip()
        except Exception:
            return ""
