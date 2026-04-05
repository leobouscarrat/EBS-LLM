# Workflows agentiques avec Claude Code : guide complet pour un projet Python greenfield

**Claude Code, associé à un humain dans la boucle, transforme radicalement la productivité du développement logiciel — à condition de maîtriser quatre leviers fondamentaux : le system prompt, le harness, la granularité des tâches et la gestion du contexte.** Les données récentes montrent que les meilleurs agents de coding atteignent ~80 % de résolution sur SWE-bench Verified (bien que ce chiffre soit gonflé par la contamination des données d'entraînement) et ~46 % sur le plus rigoureux SWE-bench Pro. L'écart entre ces deux scores illustre une réalité essentielle : **le scaffolding (harness) compte autant que le modèle lui-même**, avec un impact mesuré de 10 à 15 points de pourcentage sur les benchmarks. Ce rapport synthétise la recherche académique et les retours d'expérience praticiens de 2024-2026 pour établir un cadre actionnable destiné aux développeurs Python démarrant un projet greenfield avec Claude Code.

---

## AXE 1 — Le system prompt est votre levier le plus puissant

### Structure et hiérarchie de CLAUDE.md

Claude Code s'appuie sur un système hiérarchique de fichiers CLAUDE.md qui constitue la mémoire persistante du projet. Comprendre cette hiérarchie est indispensable :

- **`~/.claude/CLAUDE.md`** : préférences personnelles globales (style de travail, conventions personnelles)
- **`./CLAUDE.md`** (racine du projet) : le cerveau partagé de l'équipe, versionné dans Git
- **`./CLAUDE.local.md`** : notes personnelles de workspace (auto-gitignored)
- **CLAUDE.md dans les sous-répertoires** : chargés à la demande quand Claude accède à des fichiers de ce répertoire (progressive disclosure)

Un point critique souvent ignoré : Claude Code injecte un *system reminder* indiquant que le contenu de CLAUDE.md « peut ou non être pertinent ». **Si vos instructions ne sont pas universellement applicables, Claude les ignorera.** D'où le principe directeur : chaque ligne de CLAUDE.md doit être pertinente pour *toute* session de travail.

### Le principe « less is more » : données empiriques

HumanLayer, s'appuyant sur un papier de recherche (arXiv:2507.11538), a quantifié la capacité d'instruction-following des LLMs frontières : **~150 à 200 instructions suivies avec cohérence raisonnable**. Le system prompt natif de Claude Code en consomme déjà ~50. Cela laisse environ 100-150 instructions pour votre CLAUDE.md — chaque ligne doit donc compter.

Les données montrent que la dégradation suit un pattern différent selon la taille du modèle :

- **Modèles plus petits** : décroissance exponentielle du respect des instructions à mesure que leur nombre augmente
- **Modèles frontières (Claude Opus/Sonnet)** : décroissance linéaire, plus gracieuse mais bien réelle
- **Biais positionnel** : les LLMs privilégient les instructions en début et en fin de prompt (effet « U »)

**Recommandation praticienne** : gardez votre CLAUDE.md racine en dessous de 60 à 100 lignes. HumanLayer maintient le sien sous 60 lignes. Les instructions spécifiques à des tâches doivent aller dans des fichiers séparés (ex: `agent_docs/testing.md`, `agent_docs/architecture.md`) référencés depuis CLAUDE.md.

### Structure optimale : WHAT / WHY / HOW

La structure recommandée par la communauté et validée par les praticiens s'organise autour de trois blocs :

```markdown
# Mon Projet Python

## Stack et structure (WHAT)
- Python 3.12, FastAPI, SQLAlchemy 2.0, Alembic, pytest
- Monorepo: src/api/, src/domain/, src/infra/, tests/

## Objectif du projet (WHY)
- API de gestion de [domaine]. Architecture hexagonale stricte.

## Comment travailler (HOW)
- Lancer les tests: `pytest tests/ -x --tb=short`
- Linter: `ruff check src/` puis `ruff format src/`
- Migrations: `alembic revision --autogenerate -m "description"`
- TOUJOURS vérifier que les tests passent avant de commit

## Conventions critiques
- Pas de logique métier dans les endpoints FastAPI
- Typage strict partout (mypy --strict)
- Docstrings Google-style en anglais
- Noms de variables/fonctions en anglais, commentaires en anglais
```

**Anti-patterns à éviter** : ne pas inclure de snippets de code (ils deviennent obsolètes), ne pas utiliser `/init` pour générer automatiquement le CLAUDE.md (chaque ligne doit être réfléchie), ne pas dupliquer la documentation existante.

### Prompt en français vs anglais : l'état de la recherche

**C'est l'une des questions les plus concrètes pour un développeur francophone, et la réponse est claire : pour la génération de code, écrivez vos prompts et instructions en anglais.** Plusieurs études convergent :

Une étude IJSREM (2023) montre que les prompts en anglais atteignent **80-100 % de précision** en génération de code, avec une dégradation significative pour les langues traduites. Le benchmark CodeMixBench (arXiv:2505.05063, 2025), premier à évaluer la génération de code avec des prompts multilingues, confirme que les benchmarks existants supposent des instructions monolingues en anglais, ce qui correspond au biais des données d'entraînement.

L'étude « Bridging the Language Gap » (arXiv:2408.09701, 2024) a testé CodeLLaMa et GPT-4 sur 6 langues et trouvé des **disparités significatives** en qualité de code selon la langue du prompt. Une étude ACM (2024) sur les étudiants note que même ceux qui se sentent plus expressifs dans leur langue maternelle jugent l'anglais meilleur pour les tâches de code, citant « l'alignement plus étroit avec les constructions de programmation ».

**L'hypothèse dominante** est que les LLMs traduisent internement les prompts non-anglais vers l'anglais avant de les traiter, ajoutant une étape de « friction cognitive ». GPT-4 et Claude montrent des écarts plus faibles que les modèles open-source, mais l'écart existe.

**Recommandation pragmatique pour un projet Python greenfield** : rédigez votre CLAUDE.md, vos instructions de système et vos prompts de tâche en anglais. Les commentaires conversationnels en français dans le chat interactif sont acceptables (Claude comprend très bien le français), mais les instructions structurantes qui guident le comportement de l'agent doivent être en anglais pour maximiser la qualité du code produit. Si votre équipe est exclusivement francophone, un compromis raisonnable est : instructions techniques en anglais, explications de contexte métier en français.

### Niveau de détail : le « Goldilocks zone »

Anthropic formule le principe du « bon niveau d'altitude » : les instructions doivent être **assez spécifiques pour guider le comportement, assez flexibles pour laisser les heuristiques du modèle opérer**. Les 11 techniques d'Augment Code (Guy Gur-Ari, ex-Google DeepMind) offrent un cadre complémentaire :

- **Donner une image complète** : expliquer le contexte, les ressources disponibles et comment les utiliser
- **Ne pas sur-fitter aux exemples** : dire ce qu'il ne faut PAS faire est souvent plus sûr que de donner un exemple que le modèle imitera servilement
- **Tronquer au milieu, pas à la fin** : pour les outputs de commandes, garder le début et la fin (les stack traces apparaissent à la fin)
- **Retourner les erreurs comme résultats d'outils, pas comme exceptions** : le modèle récupère mieux

### Spécificités Claude Code : mémoire, hooks et compaction

**La mémoire automatique** (v2.1.59+) accumule les connaissances à travers les sessions — commandes de build, insights de debugging, décisions d'architecture. Le fichier `MEMORY.md` (200 premières lignes chargées à chaque session) sert d'index, tandis que les fichiers thématiques sont lus à la demande. Point crucial : **CLAUDE.md survit intégralement à la compaction** (`/compact`) car il est relu depuis le disque.

Les **hooks** permettent un contrôle déterministe à chaque étape du cycle de vie :

```json
{
  "hooks": {
    "PostToolUse": [{
      "matcher": "Write",
      "hooks": [{"type": "command", "command": "ruff check --fix src/ && ruff format src/"}]
    }],
    "Stop": [{
      "hooks": [{"type": "command", "command": "pytest tests/ -x --tb=short -q"}]
    }]
  }
}
```

Le hook `PostToolUse` sur `Write` exécute automatiquement le linter après chaque écriture. Le hook `Stop` lance les tests quand Claude termine sa réponse. **Exit code 0** = l'action continue ; **exit code 2** = l'action est bloquée, le stderr devient le feedback de Claude. Ce mécanisme est beaucoup plus fiable que d'écrire dans CLAUDE.md « lance toujours les tests après avoir modifié le code ».

---

## AXE 2 — Le harness agentique : anatomie et workflow

### Définition précise du harness

Le terme « harness » a une définition technique précise dans le contexte des agents de coding, distincte du scaffolding. La définition canonique vient de LangChain et du papier OpenDev (arXiv:2603.05344) :

**Le harness est la couche d'orchestration runtime qui enveloppe la boucle de raisonnement du modèle** et coordonne l'exécution des outils, la gestion du contexte, l'application des contraintes de sécurité et la persistance de session. Le **scaffolding** désigne spécifiquement la phase de *construction* de l'agent avant le premier prompt : compilation du system prompt, enregistrement des schémas d'outils, configuration des subagents.

L'analogie de Phil Schmid clarifie ces rôles : le **modèle** est le CPU, le **harness** est le système d'exploitation, l'**application** est la logique spécifique de votre agent.

**L'impact du harness est quantifiable** : LangChain a démontré une amélioration de **13,7 points** (de 52,8 à 66,5) sur TerminalBench 2.0 en ne modifiant que le harness, modèle fixe. Epoch AI mesure un impact de **11 à 15 points** sur SWE-bench Verified selon le scaffold utilisé avec le même modèle. Ce n'est pas marginal — c'est l'équivalent de passer d'un modèle à un autre d'une génération supérieure.

Les quatre leviers d'optimisation du harness identifiés par HumanLayer sont : **(1) le system prompt, (2) les outils/MCPs, (3) le contexte, (4) les subagents**.

### Les étapes du workflow agentique

Toutes les sources convergent vers un pattern universel en 5 phases :

**Recherche → Planification → Exécution → Vérification → Livraison**

Anthropic recommande officiellement un workflow en 4 temps pour Claude Code : (1) entrer en mode Plan (lecture seule), (2) faire des recherches dans le codebase, (3) créer un plan détaillé, (4) basculer en mode normal pour coder en vérifiant la conformité au plan.

Le pattern le plus structuré vient de McKinsey/QuantumBlack (février 2026), qui propose une architecture à deux couches :

- **Couche 1 — Orchestration déterministe** : gère les transitions de phase, les dépendances entre tâches, et les machines à états des artefacts (draft → in-review → approved → complete)
- **Couche 2 — Exécution bornée + évaluation** : des agents spécialisés par phase (requirements, architecture, coding, knowledge), chaque output évalué par des checks déterministes + un agent critique, avec un cap de **3 à 5 itérations** avant escalade humaine

L'insight clé de QuantumBlack est que « les agents sont bons pour générer du contenu dans un problème borné ; ils peinent avec les décisions méta-niveau sur le séquençage du workflow ». C'est précisément pour cela que l'orchestration doit être déterministe, pas agentique.

### Human-in-the-loop vs full AFK : quand intervenir

**L'autonomie complète (AFK) fonctionne pour des tâches bien bornées, mais le human-in-the-loop reste supérieur pour la qualité globale.** Voici les moments d'intervention optimaux :

- **Avant la planification** : définir la tâche, fournir le contexte métier, valider le scope
- **Après la planification** : vérifier que le plan est cohérent et complet avant l'exécution
- **Au commit** (pas à chaque écriture) : un praticien influent recommande de ne jamais bloquer l'agent mid-plan car « bloquer un agent en cours de plan le confuse voire le frustre ». Préférer un hook `PreToolUse` sur `git commit` qui vérifie que les tests passent
- **À la revue de code** : review du diff final avant merge

Claude Code propose quatre modes de permission qui correspondent à des niveaux d'autonomie croissants :

1. **Default** : approbation requise pour chaque action (trop lent pour la productivité)
2. **AcceptEdits** : auto-approuve les éditions de fichiers, gate les commandes Bash — **recommandé pour le développement interactif**
3. **Plan Mode** : exploration en lecture seule
4. **BypassPermissions** : réservé aux environnements sandboxés (CI, conteneurs Docker)

Pour le mode AFK, la commande native `/loop` permet des boucles autonomes avec scheduling cron. Boris Cherny, engineering lead de Claude Code, rapporte exécuter « cinq instances Claude en parallèle quotidiennement, produisant vingt à trente PRs par jour ». Cependant, les praticiens estiment qu'environ **25 % du output AFK est jeté**.

**Guardrails essentiels pour l'AFK** : sandbox (Docker/VM), limites d'itération (défaut : 50), Git comme filet de sécurité, monitoring des coûts, et surtout — ne jamais merger sans review.

### Orchestration multi-agents et patterns Claude Code

Le pattern dominant est le **Supervisor + Workers spécialisés**, validé par Anthropic eux-mêmes : leur système de recherche multi-agents (Claude Opus 4 lead + Claude Sonnet 4 subagents) **surpasse l'agent unique de 90,2 %** sur les évaluations de recherche.

**Les subagents Claude Code** fonctionnent comme des « firewalls de contexte » : chaque subagent opère dans sa propre fenêtre de contexte, ne retournant qu'un résumé distillé au parent. Trois types built-in existent :

- **Explore** : agent rapide en lecture seule pour l'analyse de codebase
- **Plan** : agent de recherche pour le mode planification
- **Task** (général) : opérations complexes, modifications de code, recherches multi-étapes

La création de subagents personnalisés se fait via des fichiers Markdown dans `.claude/agents/` :

```markdown
---
name: security-reviewer
description: Audite le code pour les vulnérabilités de sécurité
tools: Read, Grep, Glob, Bash
model: opus
isolation: worktree
---
Tu es un expert en sécurité applicative. Analyse le code fourni pour identifier
les vulnérabilités OWASP Top 10. Focus sur l'injection SQL, XSS, et la gestion
des secrets. Retourne un rapport structuré avec sévérité et remédiation.
```

L'option `isolation: worktree` crée un worktree Git isolé pour le subagent, éliminant les conflits de fichiers. **Les git worktrees sont considérés comme le plus grand accélérateur de productivité** par de multiples praticiens :

```bash
claude --worktree feature-auth    # Worktree 1 : authentification
claude --worktree bugfix-123      # Worktree 2 : correction de bug
claude --worktree refactor-api    # Worktree 3 : refactoring
```

Chaque worktree obtient son propre répertoire, sa branche et son état de fichiers. **incident.io rapporte exécuter routinièrement 4-5 agents Claude en parallèle** via worktrees. Le pattern « N agents en parallèle sur la même spécification » est aussi documenté : comme les LLMs sont non-déterministes, N exécutions parallèles produisent N implémentations différentes, permettant de sélectionner la meilleure.

**Un résultat contre-intuitif d'Anthropic** : la décomposition « context-centric » surpasse la décomposition « role-based ». Quand les agents sont séparés par rôle (planificateur, implémenteur, testeur, reviewer), « les subagents dépensent plus de tokens en coordination qu'en travail réel ». Mieux vaut séparer par frontières de contexte (feature + ses tests).

---

## AXE 3 — Benchmarks et état de l'art de la recherche

### SWE-bench : scores, évolution et limites

Le benchmark SWE-bench, créé par Princeton NLP (arXiv:2310.06770, ICLR 2024 oral), est devenu la référence pour évaluer les agents de coding. L'écosystème comprend désormais plusieurs variantes :

| Benchmark | Taille | Caractéristiques |
|-----------|--------|-----------------|
| SWE-bench Full | 2 294 instances | 12 repos Python, benchmark originel |
| SWE-bench Verified | 500 instances | Vérifiées par des ingénieurs humains |
| SWE-bench Pro | 1 865 instances | 41 repos, résistant à la contamination |
| SWE-bench Multimodal | 617 instances | 17 libs JS, composante visuelle |
| SWE-bench Live | ~50 nouvelles/mois | Continuellement mis à jour |
| SWE-Lancer | 1 488 tâches | Tâches freelance réelles, total $1M |

**Évolution des scores (SWE-bench Verified) :**

- **Début 2024** : SWE-agent (GPT-4 Turbo) à 12,47 % sur le full SWE-bench
- **Mi-2024** : AutoCodeRover à ~19 % sur Lite ; Devin revendiquait ~13,86 %
- **Fin 2024** : Claude 3.5 Sonnet + agents à ~50 % sur Verified
- **Mi-2025** : top modèles dépassent 60-65 % avec mini-SWE-agent
- **Fin 2025** : Claude Opus 4.5 atteint ~79-81 % sur Verified
- **Début 2026** : Claude Opus 4.6 prend la première place sur SWE-rebench

**Alerte contamination** : OpenAI a cessé de rapporter les scores SWE-bench Verified après avoir découvert que **tous les modèles frontières testés** (GPT-5.2, Claude Opus 4.5, Gemini 3 Flash) présentent de la contamination des données d'entraînement sur ce dataset. L'audit a aussi révélé que **59,4 % des problèmes les plus difficiles non résolus avaient des tests défectueux**. SWE-bench Pro est désormais recommandé comme alternative non contaminée.

**Scores SWE-bench Pro (plus fiables) :**

| Agent/Modèle | Score Pro (public) |
|---------------|-------------------|
| Claude Opus 4.6 + WarpGrep v2 | **57,5 %** |
| GPT-5.3-Codex (scaffold custom) | 57 % |
| Claude Opus 4.5 (SEAL standardisé) | 45,9 % |
| GPT-5 (High, SEAL) | 41,8 % |
| Claude Opus 4.1 (SWE-Agent scaffold) | 23,1 % |

Le même modèle (Claude Opus 4.5) passe de 80,9 % sur Verified à 45,9 % sur Pro — preuve tangible de l'impact de la contamination.

### Autres benchmarks pertinents

**HumanEval et MBPP** sont désormais essentiellement « résolus » par les modèles frontières : Claude Sonnet-4 n'échoue que sur 2 des 164 tâches HumanEval. Ces benchmarks ne discriminent plus les capacités des agents modernes.

**LiveCodeBench** (arXiv:2403.07974) reste pertinent grâce à son renouvellement continu à partir de compétitions de programmation récentes. Les meilleurs scores actuels : Gemini 3 Pro Preview à **91,7 %**, DeepSeek V3.2 Speciale à **89,6 %**.

**SWE-Lancer** (arXiv:2502.12115, OpenAI Preparedness) apporte une dimension économique unique avec 1 488 tâches freelance réelles totalisant 1M$. Le meilleur modèle (Claude 3.5 Sonnet) ne résout que **26,2 % des tâches d'ingénierie IC** et gagne ~400K$ sur le million possible. Les tâches vont du bug fix à 50$ à l'implémentation de feature à 32 000$.

**SWE-EVO** (arXiv:2512.18470) révèle les limites actuelles sur les tâches d'évolution logicielle multi-fichiers : **GPT-5 avec OpenHands n'atteint que 21 %** contre 65 % sur Verified, montrant que le raisonnement soutenu sur de multiples fichiers reste un défi majeur.

### Papiers académiques clés à connaître

Les papiers fondateurs de la discipline sont :

- **SWE-agent** (arXiv:2405.15793, NeurIPS 2024) : introduit le concept d'Agent-Computer Interface (ACI), a montré que la conception de l'interface modèle-outils est aussi importante que le modèle
- **AutoCodeRover** (arXiv:2404.05427, ISSTA 2024) : approche basée sur l'AST et la recherche de code, première à adopter une approche « software engineering » plutôt que « pur LLM »
- **Agentless** (arXiv:2407.01489) : pipeline en trois phases (localisation-réparation-validation) sans agent, a remis en question la nécessité d'architectures complexes
- **OpenHands** (arXiv:2407.16741, ICLR 2025) : plateforme open-source de référence, 32K stars GitHub, MIT license, testée sur 15 benchmarks

Deux surveys essentiels : « LLM-Based Agents for Software Engineering: A Survey » (arXiv:2409.02977, 124 papiers analysés) et « From LLMs to LLM-based Agents for SE » (arXiv:2408.02479).

### Limites actuelles établies par la recherche

Les modes d'échec les plus documentés sont les suivants. **La localisation de fautes reste le maillon faible** : les agents trouvent les fichiers problématiques mais peinent au niveau fonction/hunk. Les patches échoués ne ciblent correctement que la moitié des fonctions gold par rapport aux patches réussis.

Le **comportement « fail expensively »** est systématique : quand un agent est bloqué, il entre dans des boucles répétitives coûteuses. Les trajectoires échouées sont **12 à 83 % plus longues** que les réussies, sans mécanisme de « détection de futilité ».

L'étude SWE-bench+ montre que quand les tests faibles sont retirés, **tous les scores d'agents chutent de moitié** (AutoCodeRover-v2.0 de 37 % à 16 % sur Lite, OpenHands de 52 % à 27 % sur Verified). L'étude IEEE Spectrum (2026) rapporte aussi que les modèles récents produisent davantage d'output « contreproductif » sur les tâches insolubles, masquant les erreurs au lieu de les signaler.

---

## AXE 4 — La taille des tâches change tout

### Données empiriques : petit = fiable, gros = fragile

L'analyse la plus rigoureuse de la corrélation taille-réussite provient de l'étude de Jatin Ganhotra sur SWE-bench Verified (500 tâches). Les résultats sont sans ambiguïté :

| Difficulté | Fichiers modifiés | Lignes changées | Taux de résolution |
|------------|------------------|-----------------|-------------------|
| Facile (<15 min) | 1,03 | **5,04** | **~80 %** |
| Moyen (15min-1h) | 1,28 | 14,1 | ~62 % |
| Difficile (≥1h) | 2,0 | **55,78** | **20-25 %** |

**Le nombre de lignes de code est le prédicteur le plus fort de la difficulté** — une augmentation de 11x entre facile et difficile, dépassant largement le nombre de fichiers (2x) ou de hunks (5x). La proportion de tâches multi-fichiers passe de 3 % (facile) à 56 % (difficile).

SWE-Lancer confirme ce pattern dans un contexte économique réel : les tâches à paiement élevé (plus complexes) ont des taux de réussite plus bas. METR a mesuré que la « durée de tâche que les agents réussissent à 50 % » double tous les 7 mois (accéléré à 4 mois en 2024-2025). En mars 2026, les agents gèrent des tâches prenant ~14 heures à un humain.

### Décomposer efficacement : patterns validés

**La règle des 5-10 minutes** émerge comme consensus praticien : chaque sous-tâche atomique devrait correspondre à ~5-10 minutes de travail humain, toucher moins de 5 fichiers, et produire un diff de moins de 200 lignes (SFEIR, Skywork.ai). Les développeurs appliquant ces principes rapportent une **réduction de 35 % du nombre d'itérations nécessaires**.

Continue.dev propose une taxonomie simple et efficace :

- **Type 1 (tâches étroites)** : flags, tests unitaires, boilerplate — l'agent gère avec un contexte minimal
- **Type 2 (context-dependent)** : debugging, refactoring — nécessite le bon contexte fourni explicitement
- **Type 3 (larges/ouvertes)** : « implémenter l'authentification » — doit être décomposée en tâches de Type 1 et 2

Le pattern **ADaPT** (As-Needed Decomposition) est élégant : ne décomposer que quand le LLM ne peut pas exécuter directement, évitant la sur-ingénierie. À l'inverse, **UniDebugger** propose une escalade à 3 niveaux (L1 simple, L2 si L1 échoue, L3 avec 7 agents spécialisés pour les bugs complexes).

### Workflow greenfield concret avec Claude Code

Harper Reed documente un pattern de développement greenfield validé en production :

```markdown
## Plan de développement (8-12 étapes)

### Étape 1 : Structure du projet
- Créer la structure de répertoires (src/, tests/, etc.)
- Initialiser pyproject.toml, .gitignore, pre-commit hooks
- CLAUDE.md initial avec stack et conventions

### Étape 2 : Modèle de domaine
- Dataclasses/Pydantic models pour les entités core
- Tests unitaires pour la validation

### Étape 3 : Couche de persistance  
- Repository pattern avec SQLAlchemy
- Migration Alembic initiale
- Tests d'intégration avec SQLite en mémoire

[...étapes suivantes...]
```

Le workflow : « prompt qui vérifie le plan → fait la prochaine tâche non complétée → commit Git → met à jour le plan → demande de continuer ». **Le TDD est non-négociable** dans ce contexte — Harper Reed, converti après des années de scepticisme, le considère comme le mécanisme de vérification le plus fiable pour le code agentique.

### Context rot : le problème invisible qui détruit la qualité

**Le « context rot » est la dégradation mesurable de la qualité des outputs à mesure que le contexte grossit**, même bien en-deçà de la limite nominale. Geoffrey Huntley (Sourcegraph/Amp) mesure une dégradation autour de **147 000-152 000 tokens** malgré la limite théorique de 200K de Claude Sonnet. Des recherches de Chroma montrent que la dégradation existe à chaque incrément de contexte, pas uniquement près des limites.

L'étude « Lost in the Middle » (Liu et al., 2024, Stanford/UW, publié dans *Transactions of the ACL*) a formalisé ce phénomène : les LLMs montrent une **courbe de performance en U**, avec une chute de précision de **30+ points de pourcentage pour les informations au milieu du contexte**, affectant tous les modèles, y compris ceux entraînés pour les longs contextes.

**Stratégies de gestion du contexte pour un projet greenfield** :

- **Un MCP serveur = ~11,7K tokens** : désactivez les serveurs MCP inutilisés. « Si vous utilisez plus de 20K tokens de MCPs, vous handicapez Claude »
- **`/compact` manuellement à ~50 % d'utilisation du contexte** : n'attendez pas la compaction automatique
- **`/clear` entre chaque tâche** : c'est une optimisation de performance, pas du ménage
- **Évitez les 20 derniers % de la fenêtre** pour les tâches multi-fichiers
- **Les subagents comme solution architecturale** : chaque subagent opère dans sa propre fenêtre de contexte, ne retournant qu'un résumé. Un subagent peut lire 20 fichiers sans que le contexte principal n'augmente que de quelques centaines de tokens

La conclusion d'Anthropic est éclairante : « l'utilisation de tokens explique 80 % de la variance de performance ». La gestion du contexte n'est pas un détail d'implémentation — c'est le facteur déterminant de la qualité.

### Le claude-code-sdk pour l'orchestration programmatique

Le SDK Python (désormais renommé `claude-agent-sdk`, le package `claude-code-sdk` étant déprécié) permet d'orchestrer Claude Code de manière programmatique :

```python
import asyncio
from claude_agent_sdk import query, ClaudeAgentOptions

async def implement_feature(feature_spec: str):
    """Exécute une tâche de développement avec Claude Code via le SDK."""
    options = ClaudeAgentOptions(
        system_prompt="You are an expert Python developer. Follow TDD strictly.",
        allowed_tools=["Read", "Edit", "Bash", "Grep", "Glob"],
        setting_sources=["project"],  # Charge CLAUDE.md du projet
    )
    
    results = []
    async for message in query(
        prompt=f"Implement the following feature:\n{feature_spec}",
        options=options,
    ):
        results.append(message)
    return results

asyncio.run(implement_feature("Add JWT authentication to the /login endpoint"))
```

Ce SDK est particulièrement puissant pour construire des pipelines CI/CD agentiques ou des workflows multi-étapes avec des hooks Python natifs, des serveurs MCP in-process, et une gestion fine des permissions.

---

## Conclusion : cinq principes pour maximiser l'efficacité

Ce rapport révèle que l'efficacité d'un workflow agentique avec Claude Code repose moins sur le choix du modèle que sur **l'ingénierie du harness**. Cinq principes émergent clairement de la recherche et de la pratique :

**Premièrement**, le CLAUDE.md est le point de levier le plus élevé de votre configuration — chaque ligne compte, visez 60-100 lignes, en anglais, structurées autour de WHAT/WHY/HOW. Les instructions non universelles doivent être externalisées dans des fichiers séparés avec progressive disclosure.

**Deuxièmement**, les hooks déterministes battent les instructions naturelles pour tout ce qui est vérifiable : linting, formatting, exécution de tests. Laissez le LLM réfléchir ; utilisez les hooks pour garantir.

**Troisièmement**, la taille des tâches est le meilleur prédicteur de succès : **visez des tâches atomiques de 5-10 minutes, moins de 5 fichiers, moins de 200 lignes de diff**. Un taux de réussite de 80 % sur les petites tâches vs 20-25 % sur les grosses ne laisse aucune ambiguïté.

**Quatrièmement**, la gestion du contexte est le facteur de qualité le plus sous-estimé. Compactez à 50 %, nettoyez entre les tâches, utilisez les subagents comme firewalls de contexte, et évitez les sessions marathon. L'approche multi-agents avec isolation de contexte surpasse l'agent unique de 90 % dans les mesures d'Anthropic.

**Cinquièmement**, le human-in-the-loop intervient aux moments stratégiques — définition de tâche, validation du plan, revue au commit — et non à chaque écriture de fichier. Le mode `AcceptEdits` avec des hooks de commit constitue l'équilibre optimal entre autonomie et contrôle pour un développeur Python démarrant un projet greenfield.