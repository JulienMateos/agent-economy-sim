"""Marché : les clients qui paient l'agent.

C'est la partie qu'il est IMPOSSIBLE de rendre réelle : aucun automaton n'a publié de
revenus vérifiables (voir real_data.SOURCES). La demande est donc un SCÉNARIO, choisi
avec --scenario, et chaque scénario dit d'où vient son ordre de grandeur.

Les missions elles-mêmes sont de petits exercices vérifiables automatiquement : ils
servent à simuler "réussir ou rater" un travail. Le prix, la fréquence et le nombre de
tours de réflexion nécessaires viennent du scénario.
"""

import math
import random
from dataclasses import dataclass

SCENARIOS = {
    "zero": {
        "label": "Aucun client",
        "jobs_per_hour": 0.0,
        "reward_usd": (0, 0),
        "turns": (1, 1),
        "expiry_minutes": (60, 60),
        "why": "Ce qui est documenté à ce jour : aucun automaton n'a prouvé un revenu "
               "(issue GitHub #335), et une expérience d'un mois avec un agent Claude a "
               "rapporté 0 $.",
    },
    "microtaches": {
        "label": "Micro-tâches",
        "jobs_per_hour": 3.0,
        "reward_usd": (0.05, 0.40),
        "turns": (1, 3),
        "expiry_minutes": (30, 120),
        "why": "HYPOTHÈSE : l'agent accède à des micro-tâches au prix du marché humain "
               "(~2 $/h médian sur Mechanical Turk, Hara et al. 2018), soit quelques "
               "missions de 0,05 à 0,40 $ par heure.",
    },
    "freelance": {
        "label": "Missions freelance",
        "jobs_per_hour": 4 / 24,
        "reward_usd": (5.0, 50.0),
        "turns": (10, 40),
        "expiry_minutes": (12 * 60, 48 * 60),
        "why": "HYPOTHÈSE OPTIMISTE : ~4 petites missions freelance par jour à 5-50 $, "
               "demandant 10 à 40 tours de travail. Aucun agent autonome n'a démontré "
               "décrocher ce genre de mission seul.",
    },
}

VOWELS = set("aeiouy")
WORDS = ["automate", "survie", "portefeuille", "marche", "agent", "lignee", "serveur",
         "energie", "contrat", "client", "facture", "credit", "valeur", "travail"]


@dataclass
class Job:
    id: int
    prompt: str
    answer: str
    reward: float
    turns: int
    difficulty: int  # 1-3, dérivée du nombre de tours
    posted_at: int
    expires_at: int
    claimed_by: str | None = None

    def public(self) -> dict:
        return {"id": self.id, "prompt": self.prompt, "reward_usd": round(self.reward, 2),
                "turns_needed": self.turns, "difficulty": self.difficulty,
                "expires_in_minutes": self.expires_at - self.posted_at}


def normalize(s: str) -> str:
    return "".join(str(s).lower().split()).strip(".")


def _caesar(word: str, shift: int) -> str:
    return "".join(chr((ord(c) - 97 + shift) % 26 + 97) for c in word)


def _exercise(d: int, rng: random.Random) -> tuple[str, str]:
    kind = rng.choice(["calc", "sort", "reverse", "vowels", "caesar"])
    if kind == "calc":
        nums = [rng.randint(2, 10 ** d * 9) for _ in range(2 + d)]
        expr = str(nums[0]) + "".join(f" {rng.choice('+-*' if d > 1 else '+-')} {x}" for x in nums[1:])
        return f"Calcule : {expr}", str(eval(expr))  # expression générée ici, sûre
    if kind == "sort":
        nums = [rng.randint(-50, 999) for _ in range(3 + 3 * d)]
        return f"Trie en ordre croissant, séparé par des virgules : {nums}", ",".join(map(str, sorted(nums)))
    if kind == "reverse":
        w = "".join(rng.sample(WORDS, d))
        return f"Écris ce texte à l'envers : {w}", w[::-1]
    if kind == "vowels":
        t = " ".join(rng.choice(WORDS) for _ in range(2 * d + 1))
        return f"Combien de voyelles (a,e,i,o,u,y) dans '{t}' ?", str(sum(c in VOWELS for c in t))
    w, s = rng.choice(WORDS), rng.randint(1, 3 * d + 2)
    return f"Déchiffre ce code César (décalage +{s}) : {_caesar(w, s)}", w


class Market:
    def __init__(self, scenario: str, rng: random.Random):
        self.s = SCENARIOS[scenario]
        self.rng = rng
        self.jobs: dict[int, Job] = {}
        self._next = 1
        self.posted = 0
        self.total_paid = 0.0
        self.last_post_minute = -1

    def _poisson(self, lam: float) -> int:
        l, k, p = math.exp(-lam), 0, 1.0
        while True:
            p *= self.rng.random()
            if p < l:
                return k
            k += 1

    def tick(self, now: int) -> None:
        self.jobs = {i: j for i, j in self.jobs.items() if j.expires_at >= now or j.claimed_by}
        for _ in range(self._poisson(self.s["jobs_per_hour"] / 60)):
            turns = self.rng.randint(*self.s["turns"])
            lo, hi = self.s["turns"]
            d = 1 if hi == lo else 1 + round(2 * (turns - lo) / (hi - lo))
            prompt, answer = _exercise(d, self.rng)
            lo_r, hi_r = self.s["reward_usd"]
            # mission plus longue → mieux payée
            reward = lo_r + (hi_r - lo_r) * ((turns - lo) / max(1, hi - lo)) * self.rng.uniform(0.6, 1.0)
            self.jobs[self._next] = Job(self._next, prompt, answer, round(reward, 2), turns, d,
                                        now, now + self.rng.randint(*self.s["expiry_minutes"]))
            self._next += 1
            self.posted += 1
            self.last_post_minute = now

    def open_jobs(self) -> list[Job]:
        return [j for j in self.jobs.values() if j.claimed_by is None]

    def claim(self, job_id: int, who: str) -> Job | None:
        j = self.jobs.get(job_id)
        if j is None or j.claimed_by is not None:
            return None
        j.claimed_by = who
        return j

    def deliver(self, job: Job, answer: str) -> bool:
        self.jobs.pop(job.id, None)
        ok = normalize(answer) == normalize(job.answer)
        if ok:
            self.total_paid += job.reward
        return ok
