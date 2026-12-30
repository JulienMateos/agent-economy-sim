# Can an AI agent earn a living?

A simulation of an autonomous agent that must pay for its own server and its own thinking, or stop. It uses real prices and fictional money, then explains in plain French where the money went.

## What is real and what is assumed

- **Real:** model prices, server prices and the survival rules of the open source project it models, [Conway Automaton](https://github.com/Conway-Research/automaton). Sources are in `real_data.py`.
- **Assumed:** demand. Three scenarios: no customers, micro-tasks, and regular freelance work.

## Run it

Python 3.10 or later, no dependencies.

```bash
python3 run.py
python3 run.py --scenario zero
python3 run.py --scenario freelance --agents 3 --days 7
```

`runs/` holds the full event log of four simulations. More detail in [docs/README.fr.md](docs/README.fr.md).
