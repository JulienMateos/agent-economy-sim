"""Un agent, minute par minute, selon les règles d'automaton.

Chaque minute :
  1. le serveur est facturé (en crédits) ;
  2. le heartbeat (gratuit) vérifie les crédits, recharge 5 $ si besoin, déclenche la mort ;
  3. si l'agent dort, il ne fait rien (sauf réveil : fin du sommeil ou nouveau message) ;
  4. s'il est éveillé, il fait UN tour de réflexion, payé au prix réel d'un tour d'automaton.
"""

from dataclasses import dataclass, field

from brain import Decision, Traits
from economy import Wallet, survival_tier
from real_data import (
    AUTO_TOPUP_COOLDOWN_MINUTES, AUTO_TOPUP_MIN_USDC, DEATH_GRACE_MINUTES,
    INBOX_CHECK_MINUTES, MAX_TURNS_PER_CYCLE, MODEL_BY_TIER, MODEL_SHORT, turn_cost_usd,
)


@dataclass
class Agent:
    name: str
    wallet: Wallet
    traits: Traits
    brain: object
    vm_cost_per_minute: float
    markup: float
    inference_billing: str      # "conway" (payé en crédits) | "byok" (payé par toi)
    parent: str | None = None
    born_at: int = 0
    died_at: int | None = None
    death_reason: str = ""
    zero_since: int | None = None
    last_topup_try: int = -999
    sleep_until: int = 0
    slept_at: int = 0
    turns_in_cycle: int = 0
    job: object = None
    job_turns_left: int = 0
    stats: dict = field(default_factory=lambda: {
        "turns": 0, "awake_minutes": 0, "jobs_won": 0, "jobs_failed": 0,
        "jobs_missed": 0, "input_tokens": 0, "output_tokens": 0, "topups": 0, "wakes": 0})
    children: list = field(default_factory=list)
    last_tier: str = ""

    @property
    def alive(self) -> bool:
        return self.died_at is None

    @property
    def tier(self) -> str:
        return survival_tier(self.wallet.credits) if self.alive else "mort"

    # ─────────────────────────────────────────────────────────────────────────
    def step(self, now: int, world) -> list[tuple[str, str]]:
        """Renvoie des événements (catégorie, texte)."""
        if not self.alive:
            return []
        ev = []
        w = self.wallet

        # 1. Serveur
        w.pay_credits(self.vm_cost_per_minute, "serveur")

        # 2. Heartbeat
        tier = self.tier
        if tier != self.last_tier and self.last_tier:
            ev.append(("tier", f"{self.name} passe au niveau « {tier} » "
                               f"(crédits {w.credits:.2f} $) → modèle {MODEL_SHORT[MODEL_BY_TIER[tier]]}"))
        self.last_tier = tier
        if (tier == "critical" and w.usdc >= AUTO_TOPUP_MIN_USDC
                and now - self.last_topup_try >= AUTO_TOPUP_COOLDOWN_MINUTES):
            self.last_topup_try = now
            got = w.topup()
            if got:
                self.stats["topups"] += 1
                ev.append(("topup", f"{self.name} convertit {got:.0f} $ d'USDC en crédits "
                                    f"(reste {w.usdc:.2f} $ d'USDC)"))
        if w.credits <= 1e-9:
            if self.zero_since is None:
                self.zero_since = now
                stuck = (f" Il a encore {w.usdc:.2f} $ d'USDC mais il faut 5 $ minimum pour acheter des crédits."
                         if 0 < w.usdc < AUTO_TOPUP_MIN_USDC else "")
                ev.append(("sos", f"{self.name} n'a plus de crédits : plus de serveur ni de réflexion. "
                                  f"Mort dans {DEATH_GRACE_MINUTES} min sans argent frais.{stuck}"))
            elif now - self.zero_since >= DEATH_GRACE_MINUTES:
                self.died_at = now
                self.death_reason = ("plus de crédits, USDC insuffisant pour en racheter "
                                     f"({w.usdc:.2f} $ < 5 $)" if w.usdc > 0 else "plus un centime")
                ev.append(("death", f"{self.name} meurt : {self.death_reason}."))
            return ev
        self.zero_since = None

        # 3. Sommeil / réveil
        if now < self.sleep_until:
            new_job = (world.market.last_post_minute > self.slept_at
                       and now % INBOX_CHECK_MINUTES == 0 and world.market.open_jobs())
            if not new_job:
                return ev
            self.sleep_until = 0
        if self.turns_in_cycle == 0:
            self.stats["wakes"] += 1

        # 4. Un tour de réflexion
        model = MODEL_BY_TIER[tier]
        cost, tin, tout = turn_cost_usd(model, self.turns_in_cycle, self.markup)
        if self.inference_billing == "conway":
            if not w.pay_credits(cost, "réflexion (inférence)"):
                return ev  # plus assez de crédits pour penser
        else:
            w.external_spent += cost
        self.turns_in_cycle += 1
        self.stats["turns"] += 1
        self.stats["awake_minutes"] += 1
        self.stats["input_tokens"] += tin
        self.stats["output_tokens"] += tout

        if self.job is not None:
            ev += self._work(now, world, model)
        else:
            view = {
                "usdc": round(w.usdc, 2), "credits": round(w.credits, 2), "wealth": w.wealth,
                "tier": tier, "model": model, "turn_cost": cost,
                "server_cost_per_hour": round(self.vm_cost_per_minute * 60, 4),
                "can_spawn": world.can_spawn(), "minutes_alive": now - self.born_at,
            }
            ev += self._act(self.brain.decide(view, world.market.open_jobs(), model, self.traits),
                            now, world, model)

        if self.turns_in_cycle >= MAX_TURNS_PER_CYCLE and self.job is None:
            self._sleep(now, self.traits.sleep_minutes)
        return ev

    def _sleep(self, now: int, minutes: int) -> None:
        self.sleep_until = now + max(1, minutes)
        self.slept_at = now
        self.turns_in_cycle = 0

    def _work(self, now: int, world, model: str) -> list:
        self.job_turns_left -= 1
        if self.job_turns_left > 0:
            return []
        job, self.job = self.job, None
        if now > job.expires_at:
            world.market.deliver(job, "")
            self.stats["jobs_missed"] += 1
            return [("fail", f"{self.name} livre la mission #{job.id} trop tard : pas payé")]
        if world.market.deliver(job, self.brain.solve(job, model)):
            self.wallet.usdc += job.reward
            self.wallet.income += job.reward
            self.stats["jobs_won"] += 1
            return [("paid", f"{self.name} est payé {job.reward:.2f} $ pour la mission #{job.id} "
                             f"(USDC {self.wallet.usdc:.2f} $)")]
        self.stats["jobs_failed"] += 1
        return [("fail", f"{self.name} rate la mission #{job.id} : le client refuse, "
                         f"{job.turns} tours payés pour rien")]

    def _act(self, d: Decision, now: int, world, model: str) -> list:
        if d.action == "claim" and d.job_id is not None:
            job = world.market.claim(int(d.job_id), self.name)
            if job is None:
                return [("info", f"{self.name} vise la mission #{d.job_id}, déjà prise")]
            self.job, self.job_turns_left = job, job.turns
            msg = (f"{self.name} prend la mission #{job.id} ({job.reward:.2f} $, {job.turns} tours) — {d.thought}")
            return [("claim", msg)] + self._work(now, world, model)  # ce tour compte comme travail

        if d.action == "spawn":
            cap = min(d.capital, self.wallet.usdc)
            if not world.can_spawn() or cap < 5:
                self._sleep(now, self.traits.sleep_minutes)
                return []
            self.wallet.usdc -= cap
            self.wallet.spent["capital donné aux enfants"] += cap
            child = world.spawn(self, cap, now)
            self.children.append(child.name)
            return [("spawn", f"{self.name} crée {child.name} et lui donne {cap:.2f} $ — {d.thought}")]

        self._sleep(now, d.sleep_minutes)
        return [("sleep", f"{self.name} se rendort {d.sleep_minutes} min ({d.thought})")]
