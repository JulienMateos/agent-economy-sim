"""Portefeuille de l'agent : deux soldes, comme dans automaton.

- usdc    : l'argent dans le portefeuille (c'est là qu'arrivent les paiements des clients)
- credits : les crédits Conway, qui paient le serveur et (en mode Conway) l'inférence

On ne passe de l'USDC aux crédits que par paliers fixes (5 $, 25 $...). Un agent avec
4,99 $ d'USDC et 0 crédit ne peut donc PAS se recharger : il meurt avec de l'argent.

Tous les montants sont en dollars FICTIFS.
"""

from collections import defaultdict
from dataclasses import dataclass, field

from real_data import CREDIT_TOPUP_TIERS_USD, TIER_THRESHOLDS_USD


def survival_tier(credits: float) -> str:
    for name, threshold in TIER_THRESHOLDS_USD:
        if credits > threshold:
            return name
    return "critical"


@dataclass
class Wallet:
    usdc: float
    credits: float = 0.0
    spent: dict = field(default_factory=lambda: defaultdict(float))   # par catégorie
    income: float = 0.0
    external_spent: float = 0.0  # inférence payée hors crédits (mode "byok")

    def pay_credits(self, amount: float, category: str) -> bool:
        """Paie en crédits. Si le solde ne suffit pas, paie ce qu'il peut et renvoie False."""
        paid = min(amount, max(0.0, self.credits))
        self.credits -= paid
        self.spent[category] += paid
        return paid >= amount - 1e-12

    def topup(self, deficit: float = 0.0) -> float:
        """Convertit de l'USDC en crédits au plus petit palier couvrant le déficit."""
        tier = next((t for t in CREDIT_TOPUP_TIERS_USD if t >= deficit), CREDIT_TOPUP_TIERS_USD[-1])
        if self.usdc < tier:
            return 0.0
        self.usdc -= tier
        self.credits += tier
        return tier

    @property
    def wealth(self) -> float:
        return self.usdc + self.credits
