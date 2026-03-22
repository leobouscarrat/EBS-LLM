# EBS-LLM — Instructions pour Claude Code

## Git workflow

Toujours travailler sur une branche dédiée, jamais directement sur `master`.

```bash
git checkout master && git pull
git checkout -b <préfixe>/<description-courte>
```

Conventions de nommage des branches :
- `feat/` — nouvelle fonctionnalité
- `fix/` — correction de bug
- `eval/` — expériences / notebooks d'évaluation
- `chore/` — maintenance (deps, config, CI)

Avant de proposer un commit : vérifier que `master` est le point de départ et qu'on est bien sur une branche feature.

## Stack & conventions

- Gestionnaire de paquets : `uv` (`uv add`, `uv run`)
- Linter/formatter : `ruff` (config dans `pyproject.toml`)
- Tests : `pytest` dans `tests/`
- Docstrings : style Google
- LLM runtime : Ollama local (`qwen2.5:3b` pour MVP)
- Modèle de config : singleton `config` dans `src/ebs_llm/config.py`
