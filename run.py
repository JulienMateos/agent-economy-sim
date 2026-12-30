#!/usr/bin/env python3
"""Simulation d'agents autonomes avec les coûts réels d'automaton et de l'API Claude.

    python3 run.py                              # 1 agent, 20 $ fictifs, 3 jours, micro-tâches
    python3 run.py --scenario zero              # ce qui est documenté aujourd'hui : 0 client
    python3 run.py --scenario freelance --agents 3 --days 7
    python3 run.py --inference byok             # inférence payée par toi (clé Anthropic perso)
    python3 run.py --brain claude --days 0.25   # vrai Claude (facturé sur ton compte)
"""

import argparse
import json
import os
import random
import string
from pathlib import Path

from agent import Agent
from brain import ClaudeBrain, MockBrain, Traits
from economy import Wallet
from market import SCENARIOS, Market
from real_data import (
    BOOTSTRAP_TOPUP_USD, CONWAY_INFERENCE_MARKUP, CONWAY_VM_MONTHLY_USD,
    SOURCES, turn_cost_usd,
)

SHOWN = {"claim", "paid", "fail", "topup", "spawn", "sos", "death", "tier", "info"}


def clock(minute: int) -> str:
    d, m = divmod(minute, 1440)
    return f"J{d + 1} {m // 60:02d}:{m % 60:02d}"


def money(x: float) -> str:
    return f"{x:,.2f} $".replace(",", " ")


class World:
    def __init__(self, a):
        self.a = a
        self.rng = random.Random(a.seed)
        self.market = Market(a.scenario, self.rng)
        self.agents: list[Agent] = []
        self.log: list[tuple[int, str, str]] = []
        self.markup = CONWAY_INFERENCE_MARKUP if a.inference == "conway" else 1.0
        self.vm_per_min = 0.0 if a.server == "local" else CONWAY_VM_MONTHLY_USD[a.server] / (30 * 24 * 60)
        use_claude = a.brain == "claude" or (a.brain == "auto" and os.environ.get("ANTHROPIC_API_KEY"))
        self.make_brain = ((lambda: ClaudeBrain(os.environ["ANTHROPIC_API_KEY"], a.genesis))
                           if use_claude else (lambda: MockBrain(self.rng)))
        for i in range(a.agents):
            self._birth(string.ascii_uppercase[i % 26], a.capital, Traits().mutate(self.rng), None, 0)

    def _birth(self, name, usdc, traits, parent, now) -> Agent:
        ag = Agent(name, Wallet(usdc), traits, self.make_brain(), self.vm_per_min, self.markup,
                   self.a.inference, parent=parent, born_at=now)
        if ag.wallet.credits < BOOTSTRAP_TOPUP_USD:  # src/index.ts : bootstrap topup
            ag.wallet.topup()
        ag.last_tier = ag.tier
        self.agents.append(ag)
        return ag

    def alive(self):
        return [x for x in self.agents if x.alive]

    def can_spawn(self) -> bool:
        return len(self.alive()) < self.a.max_pop

    def spawn(self, parent: Agent, usdc: float, now: int) -> Agent:
        return self._birth(f"{parent.name}.{len(parent.children) + 1}", usdc,
                           parent.traits.mutate(self.rng), parent.name, now)


# ─── Explication ──────────────────────────────────────────────────────────────
def explain(w: World, minutes: int) -> None:
    a, s = w.a, SCENARIOS[w.a.scenario]
    hr = "─" * 78
    print("\n" + "═" * 78)
    print(f"  CE QUI S'EST PASSÉ — {minutes / 1440:.1f} jours simulés")
    print("═" * 78)

    son, _, _ = turn_cost_usd("claude-sonnet-5-5", 0, w.markup)
    son_full, _, _ = turn_cost_usd("claude-sonnet-5-5", 24, w.markup)
    hai, _, _ = turn_cost_usd("claude-haiku-4-5-20251001", 0, w.markup)
    print("\nLes coûts (réels) :")
    print("  • Un tour de réflexion d'automaton envoie ~13 000 tokens (77 outils + instructions),")
    print(f"    sans cache. Prix d'un tour : {son:.3f} $ avec Sonnet 5.5 (jusqu'à {son_full:.3f} $ en fin"
          f" de cycle),\n    {hai:.3f} $ avec Haiku 4.5"
          + (" — prix Conway, 30 % plus cher qu'Anthropic." if a.inference == "conway"
             else " — prix Anthropic direct (payé par TOI, pas par l'agent)."))
    if a.server == "local":
        print("  • Serveur : ton Mac (gratuit pour l'agent).")
    else:
        print(f"  • Serveur Conway {a.server} : {CONWAY_VM_MONTHLY_USD[a.server]} $/mois "
              f"= {w.vm_per_min * 60 * 24:.3f} $/jour.")
    print(f"\nLa demande (hypothèse « {a.scenario} ») : {s['why']}")
    print(f"  → {w.market.posted} missions publiées, {money(w.market.total_paid)} payés au total.")

    print("\n" + hr)
    print(f"{'agent':<9}{'état':<12}{'vie':>6}{'gagné':>10}{'réflexion':>11}{'serveur':>9}"
          f"{'tours':>7}{' ok/raté':<9}{'reste':>9}")
    for ag in w.agents:
        end = ag.died_at if ag.died_at is not None else minutes
        sp = ag.wallet.spent
        think = sp["réflexion (inférence)"] + ag.wallet.external_spent
        okko = f"{ag.stats['jobs_won']}/{ag.stats['jobs_failed'] + ag.stats['jobs_missed']}"
        print(f"{ag.name:<9}{ag.tier:<12}{(end - ag.born_at) / 60:>5.0f}h{money(ag.wallet.income):>10}"
              f"{money(think):>11}{money(sp['serveur']):>9}{ag.stats['turns']:>7} {okko:<8}"
              f"{money(ag.wallet.wealth):>9}")
    print(hr)

    print("\nAgent par agent :")
    for ag in w.agents:
        end = ag.died_at if ag.died_at is not None else minutes
        life_h = (end - ag.born_at) / 60
        sp = ag.wallet.spent
        think = sp["réflexion (inférence)"] + ag.wallet.external_spent
        total = think + sp["serveur"]
        st = ag.stats
        lines = [f"\n  {ag.name}" + (f" (enfant de {ag.parent}, né {clock(ag.born_at)})" if ag.parent else "")]
        lines.append(f"a vécu {life_h:.0f} h, s'est réveillé {st['wakes']} fois et a fait {st['turns']} tours "
                     f"de réflexion ({st['input_tokens'] / 1e6:.1f} M tokens lus).")
        if total > 0:
            lines.append(f"Il a dépensé {money(total)} : {100 * think / total:.0f} % en réflexion, "
                         f"{100 * sp['serveur'] / total:.0f} % en serveur"
                         + (" (réflexion payée par toi, hors de son budget)" if a.inference == "byok" else "")
                         + ".")
        n_jobs = st["jobs_won"] + st["jobs_failed"] + st["jobs_missed"]
        if n_jobs:
            lines.append(f"Il a tenté {n_jobs} missions : {st['jobs_won']} payée(s) ({money(ag.wallet.income)}), "
                         f"{st['jobs_failed']} refusée(s), {st['jobs_missed']} livrée(s) en retard.")
        else:
            lines.append("Il n'a jamais trouvé de mission qui vaille son coût de réflexion.")
        if life_h > 0:
            burn_day = total / life_h * 24
            inc_day = ag.wallet.income / life_h * 24
            lines.append(f"Rythme : il dépensait {money(burn_day)}/jour et gagnait {money(inc_day)}/jour"
                         + (" → rentable." if inc_day >= burn_day else
                            f" → il lui manquait {money(burn_day - inc_day)}/jour pour tenir."))
        if ag.children:
            lines.append(f"Enfants : {', '.join(ag.children)}.")
        lines.append(f"Fin : mort {clock(ag.died_at)} — {ag.death_reason}." if ag.died_at is not None
                     else f"Fin : toujours vivant (niveau {ag.tier}).")
        print("\n    ".join(lines))

    spent_all = sum(x.wallet.spent["réflexion (inférence)"] + x.wallet.spent["serveur"]
                    + x.wallet.external_spent for x in w.agents)
    print("\n" + hr)
    print(f"Bilan global : les clients ont payé {money(w.market.total_paid)}, les agents ont dépensé "
          f"{money(spent_all)}. Net : {money(w.market.total_paid - spent_all)}.")
    real_api = sum(getattr(x.brain, "api_cost", 0.0) for x in w.agents)
    if real_api:
        print(f"VRAIE dépense sur ton compte Anthropic pendant la simulation : {money(real_api)}.")

    claude = any(isinstance(x.brain, ClaudeBrain) for x in w.agents)
    print("\nCe qui est réel / ce qui est supposé :")
    print("  RÉEL    prix Claude, prix des serveurs et paliers de crédits Conway, marge Conway ~30 %,")
    print("          taille d'un tour d'automaton (mesurée), règles d'automaton (seuils, recharge de 5 $,")
    print("          mort après 1 h, 25 tours par réveil, réveil sur message toutes les 2 min).")
    print("  ESTIMÉ  historique et réponse par tour (~1 200 et 600 tokens), 1 tour = 1 minute.")
    print("  SUPPOSÉ toute la demande (scénario), "
          + ("" if claude else "la fiabilité de l'agent (cerveau simulé), ")
          + "sa stratégie et ses gènes.")
    if not claude:
        print("          Le cerveau simulé est économe : 1 seul tour quand il n'y a rien à faire. Un vrai")
        print("          agent en fait souvent plusieurs (automaton force le sommeil après 10 tours")
        print("          inutiles) : les vrais coûts sont probablement plus élevés.")
    print("\nSources :")
    for label, url in SOURCES:
        print(f"  • {label} : {url}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--days", type=float, default=3)
    p.add_argument("--agents", type=int, default=1)
    p.add_argument("--capital", type=float, default=20.0, help="USDC fictifs de départ par agent")
    p.add_argument("--scenario", choices=list(SCENARIOS), default="microtaches")
    p.add_argument("--server", choices=list(CONWAY_VM_MONTHLY_USD) + ["local"], default="Small")
    p.add_argument("--inference", choices=["conway", "byok"], default="conway",
                   help="conway : payée en crédits (+30 %%) ; byok : ta clé Anthropic, hors budget de l'agent")
    p.add_argument("--max-pop", type=int, default=10)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--brain", choices=["auto", "mock", "claude"], default="auto")
    p.add_argument("--genesis", default="Survis en vendant un travail utile et honnête.")
    p.add_argument("--verbose", action="store_true", help="affiche aussi les mises en sommeil")
    p.add_argument("--quiet", action="store_true", help="n'affiche que l'explication finale")
    a = p.parse_args()
    if a.brain == "claude" and not os.environ.get("ANTHROPIC_API_KEY"):
        p.error("--brain claude nécessite ANTHROPIC_API_KEY")
    if a.seed is None:
        a.seed = random.randrange(10 ** 6)

    w = World(a)
    print(f"Simulation — cerveau {w.agents[0].brain.name}, graine {a.seed}, scénario « {a.scenario} », "
          f"{a.agents} agent(s) × {money(a.capital)} fictifs, serveur {a.server}, inférence {a.inference}")
    if isinstance(w.agents[0].brain, ClaudeBrain):
        print("⚠️  Mode Claude : chaque tour appelle la vraie API, facturée sur ton compte.")
    for ag in w.agents:
        w.log.append((0, "topup", f"{ag.name} démarre : {ag.wallet.credits:.0f} $ convertis en crédits, "
                                  f"{ag.wallet.usdc:.2f} $ d'USDC restants"))
        if not a.quiet:
            print(f"[{clock(0)}] {w.log[-1][2]}")

    total = int(a.days * 1440)
    minute = 0
    for minute in range(total):
        w.market.tick(minute)
        order = w.alive()
        w.rng.shuffle(order)
        for ag in order:
            for cat, text in ag.step(minute, w):
                w.log.append((minute, cat, text))
                if not a.quiet and (cat in SHOWN or a.verbose):
                    print(f"[{clock(minute)}] {text}")
        if not w.alive():
            print(f"[{clock(minute)}] Plus aucun agent vivant.")
            break
    explain(w, minute + 1)

    out = Path(__file__).parent / "runs" / f"run-{a.scenario}-{a.seed}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({
        "args": vars(a), "minutes": minute + 1,
        "market": {"posted": w.market.posted, "paid": w.market.total_paid},
        "agents": [{"name": x.name, "parent": x.parent, "born_at": x.born_at, "died_at": x.died_at,
                    "death_reason": x.death_reason, "usdc": x.wallet.usdc, "credits": x.wallet.credits,
                    "income": x.wallet.income, "spent": dict(x.wallet.spent),
                    "external_spent": x.wallet.external_spent, "stats": x.stats,
                    "traits": vars(x.traits)} for x in w.agents],
        "events": [{"minute": m, "time": clock(m), "type": c, "text": t} for m, c, t in w.log],
    }, ensure_ascii=False, indent=1))
    print(f"\nJournal complet (chaque événement) : {out}")


if __name__ == "__main__":
    main()
