"""Toutes les données réelles utilisées par la simulation, avec leur source.

Relevé le 2026-10-05. Rien d'autre dans la simulation n'est censé être un chiffre "magique" :
ce qui n'est pas ici est soit une règle recopiée du code d'automaton, soit une HYPOTHÈSE
explicitement nommée (voir market.py et brain.py).
"""

# ─── Prix des modèles Claude ($ par million de tokens, entrée / sortie) ─────────
# Source : https://platform.claude.com/docs/en/about-claude/pricing
CLAUDE_PRICES = {
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-4-5-20251001": (1.00, 5.00),
}

# Automaton choisit le modèle selon le niveau de survie (src/inference/router.ts) :
# modèle "frontier" quand l'agent est riche, modèle économique quand il est pauvre.
MODEL_BY_TIER = {
    "high": "claude-sonnet-5-5",
    "normal": "claude-sonnet-5-5",
    "low_compute": "claude-haiku-4-5-20251001",
    "critical": "claude-haiku-4-5-20251001",
}
MODEL_SHORT = {"claude-sonnet-5-5": "Sonnet 5.5", "claude-haiku-4-5-20251001": "Haiku 4.5"}

# ─── Conway ──────────────────────────────────────────────────────────────────
# Source : https://api.conway.tech/v1/credits/pricing (public)
CONWAY_VM_MONTHLY_USD = {"Small": 5, "Medium": 8, "Large": 15, "X-Large": 25, "2X-Large": 45}
# Achats de crédits possibles uniquement par paliers (src/conway/topup.ts : TOPUP_TIERS)
CREDIT_TOPUP_TIERS_USD = [5, 25, 100, 500, 1000, 2500]

# Conway refacture l'inférence ~30 % plus cher que le fournisseur :
# https://api.conway.tech/v1/models liste gpt-4o à 3,25 $ / 13 $ (OpenAI : 2,50 / 10)
# et gpt-5.2 à 2,275 $ (la doc d'automaton indique 1,75 $ chez OpenAI) → ×1,30.
CONWAY_INFERENCE_MARKUP = 1.30

# ─── Règles recopiées du code d'automaton ────────────────────────────────────
# src/conway/credits.ts — seuils sur le solde de CRÉDITS (en $)
TIER_THRESHOLDS_USD = [("high", 5.00), ("normal", 0.50), ("low_compute", 0.10)]
# src/heartbeat/tasks.ts — mort après 1 h à 0 crédit
DEATH_GRACE_MINUTES = 60
# src/heartbeat/tasks.ts — recharge auto de 5 $ si niveau critique ET au moins 5 $ d'USDC,
# au plus une tentative toutes les 5 minutes
AUTO_TOPUP_MIN_USDC = 5.00
AUTO_TOPUP_COOLDOWN_MINUTES = 5
# src/agent/loop.ts — maxTurnsPerCycle = 25, puis l'agent se rendort
MAX_TURNS_PER_CYCLE = 25
# src/heartbeat/config.ts — check_social_inbox toutes les 2 minutes (réveil sur message)
INBOX_CHECK_MINUTES = 2
# src/index.ts — au démarrage, achat de 5 $ de crédits si l'USDC le permet
BOOTSTRAP_TOPUP_USD = 5.00

# ─── Taille d'un "tour" de réflexion d'automaton (tokens) ───────────────────
# MESURÉ sur le code (automaton/dist) avec js-tiktoken cl100k :
#   77 outils déclarés            ≈ 5 946 tokens
#   textes du system prompt       ≈ 5 982 tokens (borne haute, toutes sections)
# Les modèles Claude récents produisent ~30 % de tokens en plus pour le même texte
# (doc pricing Anthropic), et automaton n'utilise PAS de cache de prompt (aucun
# cache_control dans le code) → tout est payé plein tarif à chaque tour.
FIXED_INPUT_TOKENS_PER_TURN = 13_000   # mesuré ~10-12k cl100k, ×1,3, arrondi
# ESTIMATIONS (non mesurées) :
HISTORY_TOKENS_PER_TURN = 1_200        # l'historique du cycle grossit à chaque tour
HISTORY_TOKENS_CAP = 20_000
OUTPUT_TOKENS_PER_TURN = 600

SOURCES = [
    ("Prix Claude", "https://platform.claude.com/docs/en/about-claude/pricing"),
    ("Prix Conway (serveurs, paliers de crédits)", "https://api.conway.tech/v1/credits/pricing"),
    ("Prix inférence Conway", "https://api.conway.tech/v1/models"),
    ("Code d'automaton", "../automaton/src"),
    ("Aucun revenu vérifiable publié par un automaton",
     "https://github.com/Conway-Research/automaton/issues/335"),
    ("Expérience : agent autonome, 1 mois, ~100 $ dépensés, 0 $ gagné",
     "https://automatonagency.com/insights/autonomous-agent-revenue-experiment-teardown"),
    ("Micro-tâches humaines : ~2 $/h médian (Hara et al., CHI 2018)",
     "https://dl.acm.org/doi/10.1145/3173574.3174023"),
]


def turn_cost_usd(model: str, turn_in_cycle: int, markup: float) -> tuple[float, int, int]:
    """Coût d'un tour d'automaton. Renvoie (coût $, tokens entrée, tokens sortie)."""
    tin = FIXED_INPUT_TOKENS_PER_TURN + min(HISTORY_TOKENS_CAP, HISTORY_TOKENS_PER_TURN * turn_in_cycle)
    tout = OUTPUT_TOKENS_PER_TURN
    pin, pout = CLAUDE_PRICES[model]
    return (tin * pin + tout * pout) / 1e6 * markup, tin, tout
