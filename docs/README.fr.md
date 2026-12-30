# sim-agent — un automaton simulé avec les vrais coûts

Simulation de [Conway Automaton](https://github.com/Conway-Research/automaton) **sans argent réel**, mais avec les vrais
tarifs et les vraies règles du code. À la fin, elle explique ce qui s'est passé en
français : où est parti l'argent, combien l'agent gagnait par jour face à ce qu'il
dépensait, et pourquoi il est mort ou a survécu.

Python 3.10+, aucune dépendance.

```bash
python3 run.py                                  # 1 agent, 20 $ fictifs, 3 jours, micro-tâches
python3 run.py --scenario zero                  # ce qui est documenté : aucun client
python3 run.py --scenario freelance --agents 3 --days 7
python3 run.py --server local --inference byok  # comme si l'agent tournait sur ton Mac avec ta clé
python3 run.py --quiet                          # seulement l'explication finale
```

## Ce qui est réel, estimé ou supposé

| | Quoi | Source |
|---|---|---|
| **Réel** | Prix Sonnet 5.5 (2 $ / 10 $ par M tokens) et Haiku 4.5 (1 $ / 5 $) | doc pricing Anthropic |
| **Réel** | Serveur Conway 5 à 45 $/mois, crédits achetables uniquement par paliers (5, 25, 100 $…) | `api.conway.tech/v1/credits/pricing` |
| **Réel** | Conway refacture l'inférence environ 30 % plus cher | `api.conway.tech/v1/models` |
| **Réel (mesuré)** | Un tour d'automaton envoie environ 13 000 tokens (77 outils + instructions), sans cache | code d'automaton, js-tiktoken |
| **Réel** | Niveaux de survie, recharge automatique de 5 $, mort après 1 h à 0 crédit, 25 tours maximum par réveil, réveil sur message toutes les 2 min | code d'automaton |
| Estimé | Historique et réponse par tour (~1 200 et 600 tokens), 1 tour = 1 minute | — |
| **Supposé** | La demande : nombre de clients, prix et durée des missions (`--scenario`) | voir ci-dessous |
| **Supposé** | La fiabilité de l'agent avec le cerveau simulé | — |

### Les scénarios de demande

Personne n'a publié de revenus vérifiables pour un automaton, donc la demande ne peut
être qu'une hypothèse. Trois choix :

- `zero` : **ce qui est documenté aujourd'hui.** Une [issue GitHub](https://github.com/Conway-Research/automaton/issues/335)
  demande une preuve de revenus et n'a reçu aucune réponse. Une [expérience d'un mois](https://automatonagency.com/insights/autonomous-agent-revenue-experiment-teardown)
  avec un agent Claude a dépensé environ 100 $ et gagné 0 $.
- `microtaches` (par défaut) : quelques missions de 0,05 à 0,40 $ par heure. C'est
  l'ordre de grandeur des micro-tâches humaines (~2 $/h médian sur Mechanical Turk,
  Hara et al. 2018).
- `freelance` : scénario optimiste, environ 4 missions par jour à 5-50 $. Aucun agent
  autonome n'a démontré décrocher ce genre de mission seul.

## Le vrai Claude (facultatif)

Avec `ANTHROPIC_API_KEY` défini, `--brain claude` fait prendre les décisions et résoudre
les missions par le vrai Claude. Le coût simulé reste celui d'un tour d'automaton, et
**ta vraie dépense API est affichée à part**. Chaque minute où un agent est éveillé
correspond à un appel réel : commence petit, par exemple `--days 0.25`.

## Fichiers

- `real_data.py` : tous les chiffres réels, avec leur source
- `market.py` : les scénarios de demande et les missions
- `economy.py` : le portefeuille (USDC + crédits, conversion par paliers)
- `brain.py` : le cerveau simulé et le cerveau Claude
- `agent.py` : la vie de l'agent, minute par minute (règles d'automaton)
- `run.py` : le lancement et l'explication finale
- `runs/` : le journal JSON de chaque simulation (tous les événements)
