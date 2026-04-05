# Event extraction et argument extraction : du formalisme ACE aux LLMs

**L'extraction d'événements (Event Extraction, EE) constitue l'une des tâches les plus complexes du traitement automatique du langage naturel.** Elle vise à identifier automatiquement, dans du texte non structuré, *qui* a fait *quoi*, *où*, *quand*, *comment* et *pourquoi* — c'est-à-dire à détecter des déclencheurs d'événements (triggers) et à extraire leurs arguments avec leurs rôles sémantiques. Contrairement à la simple reconnaissance d'entités nommées ou à l'analyse de sentiments, l'EE exige une compréhension structurelle profonde du texte, reliant des mentions d'entités à des prédicats événementiels via des rôles typés. Le champ a connu une évolution spectaculaire : des systèmes à base de règles des années 1990 (MUC) aux modèles génératifs à base de LLMs, en passant par les approches neuronales supervisées sur ACE 2005. Aujourd'hui, les meilleurs systèmes supervisés atteignent **~75 F1 en classification de triggers** et **~57 F1 en classification d'arguments** sur ACE 2005, tandis que les approches zero-shot avec GPT-4 plafonnent autour de **54 F1** en argument classification — un écart qui se réduit rapidement grâce au few-shot learning et au fine-tuning par LoRA. Ce rapport offre un panorama complet de l'état de l'art, structuré autour de la tâche CASE 2021 comme fil conducteur, mais couvrant l'ensemble du champ de l'event extraction.

---

## 1. Formalisation d'un événement et taxonomies de référence

### Définition formelle

Un **événement** est défini, selon la spécification ACE 2005, comme « une occurrence spécifique impliquant des participants — quelque chose qui se produit, souvent descriptible comme un changement d'état ». Formellement, une mention d'événement $e$ se compose de :

- **Trigger** ($t$) : le mot ou groupe de mots qui exprime le plus clairement l'occurrence (typiquement un verbe ou un nom, parfois un adjectif comme *dead* ou *bankrupt*).
- **Arguments** ($a_1, a_2, \ldots, a_n$) : les mentions d'entités, expressions temporelles ou valeurs impliquées dans l'événement.
- **Rôles** ($r_1, r_2, \ldots, r_n$) : la relation sémantique entre chaque argument et l'événement. Les rôles génériques incluent **Agent** (initiateur), **Patient/Victim** (affecté), **Location/Place** (lieu), **Time** (moment), **Instrument** (moyen). Les rôles spécifiques au domaine incluent Attacker, Defendant, Crime, Price, Buyer, Seller, etc.
- **Type/sous-type** : la catégorisation ontologique de l'événement (e.g., `Conflict:Attack`).

> **Exemple** : *« Three soldiers were **killed** in Baghdad on Monday by a roadside bomb. »*
> - Trigger : *killed* → type `Life:Die`
> - Arguments : *Three soldiers* (Victim), *Baghdad* (Place), *Monday* (Time-Within), *a roadside bomb* (Instrument)

### Les grandes taxonomies d'événements

| Taxonomie | Types | Arguments | Documents | Particularités |
|-----------|-------|-----------|-----------|----------------|
| **ACE 2005** | 33 sous-types, 8 super-types | ~35 rôles, ~9 629 arguments | ~599 docs (EN, ZH, AR) | Standard de facto ; 6 genres textuels |
| **ERE Light** | 33 types | 17 rôles, 5 474 args | ~4 066 événements | Simplifié depuis ACE ; annotation document-level |
| **Rich ERE** | 38 types | 26 rôles, 10 621 args | ~5 763 événements | Ajoute irrealis, event hoppers |
| **FrameNet** | >1 200 frames | Frame elements variés | ~200K annotations | Basé sur la sémantique des cadres de Fillmore |
| **RAMS** | 139 types | 65 rôles, 21 237 args | 3 993 docs | Arguments cross-phrase (fenêtre de 5 phrases) |
| **WikiEvents** | 50 types | 59 rôles, 5 536 args | 246 docs | Document-level ; multi-événements fréquents |
| **MAVEN** | 168 types | 612 rôles (MAVEN-Arg) | 4 480 docs | Plus grand dataset ED ; ~111K mentions |
| **MUC-4** | 6 types | ~10 slots template | ~1 700 docs | Template filling ; terrorisme Amérique latine |
| **TimeBank** | Relations temporelles | ~3 400 TLINKs | 183 articles | BEFORE, AFTER, SIMULTANEOUS, etc. |
| **ECB+** | Coréférence événementielle | Chaînes cross-document | Clusters de docs | Événements cross-documents |

L'ontologie ACE 2005 organise ses **33 sous-types** sous **8 super-types** : **Life** (Be-Born, Marry, Divorce, Injure, Die), **Movement** (Transport), **Transaction** (Transfer-Ownership, Transfer-Money), **Business** (Start-Org, Merge-Org, Declare-Bankruptcy, End-Org), **Conflict** (Attack, Demonstrate), **Contact** (Meet, Phone-Write), **Personnel** (Start-Position, End-Position, Nominate, Elect), et **Justice** (13 sous-types allant d'Arrest-Jail à Pardon). Cette ontologie reste le benchmark dominant malgré son âge, en raison de la densité de ses annotations et de la standardisation de son évaluation.

### Sous-tâches de l'event extraction

L'EE se décompose en sous-tâches bien définies, souvent traitées en pipeline ou conjointement :

- **Event Detection (ED)** : identifier les triggers et leur type → Trigger Identification (TI) + Trigger Classification (TC)
- **Event Argument Extraction (EAE)** : identifier les spans arguments et les associer à un événement → Argument Identification (AI)
- **Event-Argument Role Labeling (EARL)** : attribuer le rôle sémantique correct à chaque argument → Argument Classification (AC)
- **Event-Event Relations** : relations temporelles (TimeBank/TempEval), causales (Causal News Corpus), sous-événements (MAVEN-ERE)
- **Event Coreference** : regrouper les mentions référant au même événement réel (ECB+, CASE 2021 Subtask 3)

---

## 2. CASE 2021 Task 1 : détection d'événements socio-politiques multilingues

### Description de la tâche

La **Shared Task 1 de CASE 2021** (*Multilingual Protest News Detection*), organisée lors du 4ᵉ Workshop on Challenges and Applications of Automated Extraction of Socio-political Events from Text (ACL-IJCNLP 2021), se concentre sur la détection d'événements de **politique contentieuse** (manifestations, émeutes, mouvements sociaux) selon le schéma d'annotation GLOCON Gold. L'article de référence est Hürriyetoğlu et al. (2021), « Multilingual Protest News Detection — Shared Task 1, CASE 2021 ».

La tâche comprend **quatre sous-tâches** :

1. **Subtask 1 — Classification au niveau document** : le document contient-il une information sur un événement de protestation passé ou en cours ? (classification binaire)
2. **Subtask 2 — Classification au niveau phrase** : la phrase contient-elle une information sur un tel événement ? (classification binaire)
3. **Subtask 3 — Coréférence de phrases événementielles** : quelles phrases-événements (identifiées en Subtask 2) réfèrent au même événement ? (clustering)
4. **Subtask 4 — Extraction d'événements** : identification des triggers et arguments au niveau token (séquence labeling BIO, évaluée avec le script CoNLL-2003)

> **Note importante** : les langues couvertes par CASE 2021 sont **anglais (EN), portugais (PT), espagnol (ES)** pour l'entraînement et le test, plus **hindi (HI)** en test uniquement pour la Subtask 1 (zero-shot). Le turc (TR) et le mandarin (ZH) ont été ajoutés en CASE 2022 ; le français n'a jamais fait partie de cette shared task.

### Métriques officielles

| Sous-tâche | Métrique |
|------------|----------|
| Subtask 1 (classification document) | **F1-macro** |
| Subtask 2 (classification phrase) | **F1-macro** |
| Subtask 3 (coréférence) | **Score moyen CoNLL-2012** (via scorch) |
| Subtask 4 (extraction événements) | **F1 CoNLL-2003** (via conlleval) |

### Résultats des systèmes participants

Le système dominant est **IBM MNLP IE** (Awasthy et al., 2021), basé sur **XLM-RoBERTa**, qui se classe **1ᵉʳ dans 9 des 13 tracks** langue×sous-tâche, avec un F1 moyen de **81,2**.

**Subtask 1 — Classification document (F1-macro) :**

| Système | EN | HI | PT | ES |
|---------|-----|-----|-----|-----|
| **IBM MNLP IE** | 83,93 | 78,53 | **84,00** | **77,27** |
| DAAI | **84,55** | 77,07 | 82,43 | 69,31 |
| DaDeFrTi | 80,69 | **78,77** | 77,22 | 73,01 |

**Subtask 4 — Extraction d'événements (F1 CoNLL-2003) :**

| Système | EN | PT | ES |
|---------|-----|-----|-----|
| **IBM MNLP IE** | **78,11** | 73,24 | 66,20 |
| Handshakes AI | 73,53 | 68,15 | 62,21 |
| AMU-EuraNova | 69,96 | 61,87 | 56,64 |

Les techniques dominantes parmi les participants incluent : **XLM-R comme encodeur multilingue** (le plus performant globalement), ensembles de modèles (soft voting), pré-entraînement additionnel sur données de protestation (NoConflict), augmentation par traduction, et entraînement conjoint multilingue. En CASE 2022, des améliorations notables apparaissent avec SPARTA (**74,56 PT**, **69,86 ES**) et ARC-NLP, confirmant la supériorité des approches basées sur XLM-R.

---

## 3. Approches classiques et pré-LLM : des features manuelles aux GCN

### L'ère des features manuelles et des SVM

Les premières approches d'event extraction reposaient sur des **gazetteers** (listes de triggers connus), des **patrons syntaxiques** sur les arbres de dépendances, et des classificateurs SVM avec features linguistiques riches. Li et al. (2013) ont proposé l'extraction jointe via un perceptron structuré avec recherche par faisceau et features globales, atteignant **67,5 F1 en TC** et **52,7 F1 en AC** sur ACE 2005 — un résultat qui a longtemps fait référence.

L'approche MUC (template filling pour le terrorisme) représente l'ancêtre direct de l'EE moderne, avec des F1 plafonnant à **~51%** malgré des systèmes sophistiqués à base de transducteurs en cascade. La formalisation d'Ahn (2006) a structuré l'EE en étapes successives (identification du trigger, identification des arguments, attribution des rôles, coréférence), un pipeline encore largement utilisé.

### Les réseaux neuronaux changent la donne

L'introduction des réseaux de neurones a permis d'éliminer une grande partie de l'ingénierie de features. Le **DMCNN** de Chen et al. (2015) a introduit le multi-pooling dynamique pour gérer les phrases multi-événements (27,3% des phrases ACE), atteignant **69,1 TC** et **53,5 AC**. Le **JRNN** de Nguyen et al. (2016), premier modèle BiRNN pour l'extraction jointe, a obtenu **69,3 TC** et **55,4 AC**.

Le saut qualitatif majeur est venu des **approches à base de graphes de dépendances**. Le **JMEE** de Liu et al. (2018), utilisant des GCN attentionnels sur les arbres de dépendances syntaxiques, a établi le meilleur résultat pré-BERT avec **73,7 TC** et **60,3 AC** — démontrant que l'information structurelle syntaxique est cruciale pour l'extraction d'arguments.

### Tableau récapitulatif des résultats pré-BERT sur ACE 2005

| Modèle | Catégorie | TI F1 | TC F1 | AI F1 | AC F1 |
|--------|-----------|-------|-------|-------|-------|
| Li et al. (2013) | SVM + features globales | 70,4 | 67,5 | 56,8 | 52,7 |
| DMCNN (Chen et al., 2015) | CNN | 73,5 | 69,1 | 59,1 | 53,5 |
| JRNN (Nguyen et al., 2016) | BiRNN | 71,9 | 69,3 | 62,8 | 55,4 |
| JMEE (Liu et al., 2018) | GCN | **75,9** | **73,7** | **68,4** | **60,3** |
| MOGANED (Yan et al., 2019) | GCN multi-ordre | — | 75,7 | — | — |
| GatedGCN (Lai et al., 2020) | GCN | — | 77,6 | — | — |

**Limites fondamentales de ces approches** : forte dépendance aux outils de preprocessing (parseur de dépendances, POS tagger), mauvaise généralisation cross-domaine (les triggers non vus à l'entraînement sont systématiquement manqués), couverture lexicale limitée, et incapacité à traiter des arguments cross-phrases. Le passage aux modèles pré-entraînés a résolu une partie de ces problèmes.

---

## 4. L'ère BERT : encodeurs fine-tunés et extraction jointe

### Formulation QA et approches classificatoires

L'article fondateur de **Du & Cardie (EMNLP 2020)**, « Event Extraction by Answering (Almost) Natural Questions », a reformulé l'EE comme une tâche de question-answering. Pour chaque rôle d'argument, une question en langage naturel est générée (e.g., « *Who was the attacking agent?* » pour le rôle Attacker). Un modèle BERT extrait alors les spans de réponse. Cette formulation permet l'extraction zero-shot pour des rôles non vus, via la sémantique partagée des questions. Les résultats sur ACE 2005 : **72,4 TC** et **53,3 AC** en end-to-end.

**OneIE** (Lin et al., ACL 2020) reste l'un des systèmes les plus influents : un framework d'extraction jointe (entités, relations, événements) avec features globales capturant les interactions cross-tâches (e.g., « une victime d'un événement Die est peu susceptible d'être une entité GPE »). L'architecture combine BERT, un CRF pour l'identification, des classificateurs FFN, et un décodeur par recherche de faisceau avec **11 catégories de features globales**. Résultats : **74,7 TC** et **56,8 AC** sur ACE 2005 — le SOTA le plus stable de cette période.

### Approches span-based

**DyGIE++** (Wadden et al., EMNLP 2019) énumère les candidats spans, crée des représentations contextualisées via BERT, et raffine itérativement ces représentations par propagation de messages sur un graphe de spans dynamique. Résultats : **73,6 TC** et **52,5 AC**. L'approche est élégante mais pénalisée par l'espace de candidats spans qui croît quadratiquement.

### L'émergence des approches génératives

Le tournant génératif a commencé avec **TANL** (Paolini et al., ICLR 2021), qui unifie les tâches de prédiction structurée comme traduction entre langages naturels augmentés. Un texte d'entrée est traduit en texte annoté inline : `In [Baghdad | Place], [soldiers | Target] were [attacked | Attack trigger]`. Basé sur T5, TANL atteint **68,4 TC** et **47,6 AC** — des scores modestes en EE, mais l'unification est remarquable.

**Text2Event** (Lu et al., ACL 2021) a poussé plus loin l'idée générative avec une conversion séquence-vers-structure. Les événements sont représentés comme des arbres, linéarisés en S-expressions, et générés par T5 avec un **décodage contraint par un trie** (prefix tree) qui restreint le vocabulaire du décodeur aux structures valides. Résultats : **71,9 TC** et **53,8 AC**.

**DEGREE** (Hsu et al., NAACL 2022) représente l'approche template-based la plus aboutie. Des templates en langage naturel contiennent des placeholders pour chaque argument (e.g., « *some attacker attacked some facility by some way in somewhere* »). BART génère le template rempli conditionnellement au texte source. L'atout majeur de DEGREE est sa **data-efficiency** : avec seulement 10 exemples par type, il atteint **~30 AC F1**, surpassant largement les modèles classificatoires dans ce régime. En mode supervisé complet : **73,3 TC** et **55,8 AC**.

### Tableau comparatif des approches BERT-era sur ACE 2005

| Modèle | Catégorie | Venue | TC F1 | AC F1 |
|--------|-----------|-------|-------|-------|
| DyGIE++ | Span-based joint | EMNLP 2019 | 73,6 | 52,5 |
| EEQA (Du & Cardie) | QA-based | EMNLP 2020 | 72,4 | 53,3 |
| **OneIE** | Joint + global | ACL 2020 | **74,7** | **56,8** |
| TANL | Génératif (ANL) | ICLR 2021 | 68,4 | 47,6 |
| Text2Event | Génératif (Seq2Struct) | ACL 2021 | 71,9 | 53,8 |
| BART-Gen | Génératif (template) | NAACL 2021 | 71,1 | 53,7 |
| **DEGREE (E2E)** | Génératif (template) | NAACL 2022 | 73,3 | 55,8 |

### Transfer learning multilingue pour CASE 2021

Pour les tâches multilingues comme CASE 2021, **XLM-RoBERTa** s'est imposé comme l'encodeur dominant. Pré-entraîné sur 2,5 TB de CommonCrawl en 100 langues avec un vocabulaire BPE partagé de 250K tokens, XLM-R surpasse mBERT de **14,6 points** sur XNLI. Le système gagnant IBM MNLP IE utilise précisément XLM-R avec des couches de classification linéaires pour chaque sous-tâche — une architecture simple mais extrêmement efficace. mBERT, pré-entraîné sur Wikipedia en 104 langues, montre une généralisation cross-lingue étonnante mais est systématiquement dépassé par XLM-R, notamment pour les paires de langues distantes.

---

## 5. Zero-shot et few-shot avec LLMs : promesses et hallucinations

### Extraction zero-shot par prompting

L'utilisation directe de LLMs pour l'EE en zero-shot a été explorée via plusieurs paradigmes. **ChatIE** (Wei et al., 2023) transforme l'EE en QA multi-tour avec ChatGPT, surpassant le prompting simple de **~16,65 F1** en moyenne. La formulation avec **contraintes globales** de Lin et al. (2023) — prompts de type prefix/cloze combinés à des contraintes cross-tâches et cross-arguments — atteint **66,1 F1** en argument classification zero-shot avec GPT-J (6B) sur ACE 2005, un résultat remarquable. En comparaison, les baselines zero-shot antérieures (Lyu et al., ACL 2021 : 47,8 ; Liu et al., 2020 : 46,1) étaient nettement inférieures.

GPT-4 en few-shot atteint environ **53,9 F1** en argument classification sur ACE 2005 (Deng et al., 2023), soit **~30 points en dessous** du SOTA supervisé (~83,7 F1 selon la même source, utilisant probablement des gold triggers). Cet écart considérable illustre la difficulté persistante de l'EE pour les LLMs.

### Code4Struct : le code comme langage de schéma

**Code4Struct** (Wang, Li & Ji, ACL 2023) représente l'approche la plus innovante : les schémas d'événements sont encodés comme des **classes Python** avec héritage, annotations de types et docstrings. Le LLM (Codex) génère du code instanciant ces classes avec les arguments extraits. Avec **20 exemples par type**, Code4Struct atteint des performances comparables aux modèles supervisés entraînés sur **4 202 instances** et surpasse le SOTA few-shot de **29,5 F1 absolus**. L'héritage de classes encode naturellement la hiérarchie des types d'événements ; les annotations de types ajoutent des contraintes sémantiques.

### Les défis spécifiques au zero-shot pour l'argument extraction

**Le grounding des spans** est le problème le plus critique. Les LLMs génèrent fréquemment des arguments **absents du texte source** — une forme d'hallucination spécifique à l'IE. Code4Struct documente explicitement ce phénomène : le LLM infère des entités plausibles mais non textuellement présentes. L'augmentation à 50 exemples réduit significativement ces hallucinations. Le framework ASEE (2025) identifie deux pathologies : l'**hallucination de schéma** (invention de types d'événements inexistants) et le dépassement de la fenêtre de contexte empêchant le chargement de tous les candidats.

La **gestion des rôles absents** pose un défi symétrique : les modèles tendent à remplir tous les rôles même quand les arguments correspondants sont absents du texte. La sensibilité au prompt est également majeure — DEGREE montre des variations significatives selon la formulation du template, et Code4Struct démontre que les prompts « code » surpassent nettement les prompts « texte » sur certains modèles.

Pour les **documents longs**, ULTRA (Zhang et al., ACL Findings 2024) propose une lecture hiérarchique par chunks avec auto-raffinement, surpassant ChatGPT de **9,8% en exact match** sur l'EAE document-level.

### Structured output et décodage contraint

La production d'output structuré fiable est essentielle. Trois outils se distinguent :

- **Outlines** (Willard & Louf, 2023) : compile les schémas JSON en **automates à états finis (FSM)**, masquant les tokens invalides à chaque pas de génération. Garantit la validité syntaxique avec un coût de lookup en O(1) après pré-compilation. Compatible transformers, vLLM, llama.cpp.
- **Instructor** (567-labs) : wrapper de Pydantic autour des API LLM avec validation automatique et retry. Plus de 3M de téléchargements mensuels. Idéal pour le prototypage rapide.
- **XGrammar/SGLang** : parseur CFG basé sur une pile avec pré-calcul, intégré aux frameworks de serving.

> **Point critique** : le décodage contraint garantit la validité syntaxique (le JSON est bien formé) mais **pas la validité sémantique** — les valeurs des arguments peuvent toujours être hallucinées. Un post-traitement d'alignement des spans (fuzzy matching entre arguments générés et texte source) reste nécessaire.

**Exemple de prompt structuré pour l'AE zero-shot (formulation JSON) :**

```
Système : Tu es un extracteur d'événements. Étant donné un texte et un type d'événement,
extrais les arguments sous forme JSON. Les valeurs DOIVENT être des spans exacts du texte.
Si un rôle n'est pas mentionné, utilise null.

Schéma de sortie :
{"event_type": str, "trigger": str, "arguments": {
  "Attacker": str|null, "Target": str|null, "Instrument": str|null,
  "Place": str|null, "Time": str|null}}

Texte : "Three soldiers were killed in Baghdad on Monday by a roadside bomb."
Type d'événement : Life:Die
```

---

## 6. Quand des données annotées sont disponibles : fine-tuning et au-delà

### Fine-tuning de LLMs par LoRA

Le fine-tuning de LLMs open-source avec **LoRA** (Low-Rank Adaptation) représente aujourd'hui l'approche la plus efficiente quand des données annotées sont disponibles. **IEPile** (ZJU NLP) fine-tune LLaMA2-13B-Chat avec LoRA sur 0,32B tokens couvrant 33 datasets d'IE (26 EN + 7 ZH), améliorant simultanément les performances zero-shot et supervisées. Srivastava et al. (ACL Findings 2025) montrent qu'avec RSLoRA (rank 64, α=128) sur LLaMA-3.2-1B, l'ajout de guidelines d'annotation dans les instructions permet d'atteindre avec **2 000 exemples** des performances comparables à l'entraînement sur le dataset complet.

### In-context learning et sélection d'exemples

Le nombre d'exemples a un impact non-linéaire : **5-10 exemples** apportent des gains majeurs par rapport au zero-shot, avec des rendements décroissants au-delà de 50. La **sélection d'exemples** est critique. **R-GQA** (Du & Ji, EMNLP 2022) utilise un clustering JointEnc pour sélectionner les démonstrations les plus informatives. **DRAG-EAE** (He et al., LREC-COLING 2024) entraîne un retrieveur de démonstrations en utilisant les probabilités du LLM comme signal de supervision, surpassant toutes les baselines sur ACE 2005, RAMS et WikiEvents.

### Universal Information Extraction (UIE)

**UIE** (Lu et al., ACL 2022) unifie toutes les tâches d'IE (NER, RE, EE, sentiment) sous un seul modèle T5 via le **Structured Extraction Language (SEL)** — un langage formel d'encodage uniforme des structures d'extraction. Un **Structural Schema Instructor (SSI)** sert de prompt contrôlant ce qu'il faut extraire. Pré-entraîné sur 65M de paires Wikidata-Wikipedia, UIE atteint le SOTA sur **4 tâches IE, 13 datasets** en modes supervisé, low-resource et few-shot. L'approche a été étendue par InstructUIE (instruction tuning sur FlanT5, 32 datasets IE) et LasUIE (NeurIPS 2022, génération structure-aware latente).

### GoLLIE : les guidelines comme code

**GoLLIE** (Sainz et al., ICLR 2024) instruction-tune CodeLLaMA (7B/13B/34B) en représentant les guidelines d'annotation comme des **docstrings Python** dans des définitions de classes. En zero-shot sur des types non vus, GoLLIE gagne **+13 F1 points** en moyenne par rapport aux baselines, surpassant GPT-3.5 et InstructUIE. L'extension **KnowCoder** (Li et al., ACL 2024) pousse l'idée avec une bibliothèque de **29 177 types d'entités, 876 types de relations et 519 types d'événements** issus de Wikidata, et un pré-entraînement en deux phases (compréhension du schéma + suivi du schéma) sur 1,5 milliard d'exemples auto-annotés.

### Gains quantifiés versus zero-shot

| Approche | Setting | AC F1 (ACE 2005) | Δ vs. zero-shot |
|----------|---------|-------------------|-----------------|
| GPT-J + contraintes globales | Zero-shot | ~66,1 | — |
| DEGREE | 1-shot | 16,0 | –50,1 |
| DEGREE | 10-shot | 29,9 | –36,2 |
| Code4Struct | 20-shot | ~comparable au supervisé | +grand Δ |
| GPT-4 | Few-shot | ~53,9 | –12,2 |
| OneIE | Supervisé complet | 56,8 | –9,3 |
| IEPile + LoRA (LLaMA2-13B) | Supervisé complet | Améliorations sur tous les benchmarks | +significatif |

---

## 7. Approches multilingues et cross-linguales

### Le transfert cross-lingue zero-shot

Le paradigme dominant consiste à entraîner sur une langue source (typiquement l'anglais) et évaluer sur des langues cibles sans données annotées. **GATE** (Ahmad et al., AAAI 2021) fusionne les dépendances syntaxiques dans l'auto-attention de XLM-R pour des représentations language-agnostic. Les résultats sur ACE 2005 illustrent clairement le **coût du transfert cross-lingue** :

| Source → Cible | EARL F1 |
|----------------|---------|
| EN → EN (monolingue) | **65,44** |
| EN → AR (cross-lingue) | 45,84 |
| EN → ZH (cross-lingue) | 53,88 |
| ZH → ZH (monolingue) | **75,08** |
| ZH → EN (cross-lingue) | 46,80 |

La perte typique est de **15 à 25 points F1** en transfert zero-shot, avec des écarts plus importants pour les paires typologiquement distantes (EN→ZH : ~20 points) que pour les paires proches (EN→ES : ~10-13 points).

**X-GEAR** (Huang et al., ACL 2022) utilise mT5 avec un mécanisme de copie et des templates language-agnostic pour l'EAE cross-lingue générative. Les résultats sont supérieurs aux approches classificatoires (GATE, CL-GCN) : **61,44 AC F1** (EN→EN) et **38,71 AC F1** (EN→AR) sur ACE 2005, et **73,04 AC F1** (EN→EN) et **60,35 AC F1** (EN→ES) sur ERE.

### Stratégies few-shot cross-linguales

Guzman-Nateras et al. (MRL Workshop @ EMNLP 2022, Best Paper Runner-Up) introduisent une méthode FSL basée sur le **transport optimal** pour la détection d'événements cross-lingue, avec un terme de régularisation incorporant la distance globale entre ensembles support et requête. L'augmentation par traduction (traduire les données EN vers les langues cibles) reste souvent la **solution la plus performante** (Borenstein et al., ACL 2023). Le code-switching progressif (PCS, IJCAI 2024) propose un curriculum learning intégrant du code-switching au niveau token.

**KnowCoder-X** (Zuo et al., 2024-2025) étend KnowCoder au multilingue via un instruction tuning d'alignement cross-lingue. Avec un pipeline de construction de données parallèles (ParallelNER : 257K exemples bilingues), il surpasse ChatGPT de **30,17%** et le SOTA de **20,03%** en IE cross-lingue, testé sur 64 benchmarks en chinois et anglais, avec efficacité démontrée sur **29 langues non vues**.

### Datasets multilingues de référence

| Dataset | Langues | Types événements | Taille | Année |
|---------|---------|------------------|--------|-------|
| ACE 2005 | EN, ZH, AR | 33 sous-types | ~1 800 docs | 2006 |
| ERE | EN, ZH, ES | ~38 types | Variable | 2013-2016 |
| MINION | 8 langues (EN, ES, PT, PL, TR, HI, KO, JA) | Types ACE | Grande échelle | 2022 |
| MEE | 8 langues (EN, ES, PT, PL, TR, HI, KO, JA) | 8 types | **50K+ mentions** | 2022 |
| CASE 2021/22 | EN, ES, PT, HI, ZH, TR, UR | Événements protestation | ~12K docs | 2021-2023 |

---

## 8. Métriques, comparabilité, et le piège des benchmarks

### Les quatre métriques standard et leurs variantes

Les métriques ACE standard (TI, TC, AI, AC F1, toutes micro-averaged) sont bien définies mais leur **mise en œuvre pratique** varie dramatiquement. **TextEE** (Huang et al., ACL Findings 2024) a introduit les métriques **AI+ et AC+** qui vérifient additionnellement que l'argument prédit est **attaché au bon trigger** — les métriques AI/AC classiques ne vérifiaient pas cette association, pouvant gonfler artificiellement les scores.

### Le problème de comparabilité sur ACE 2005

L'étude « The Devil is in the Details » (Peng et al., ACL Findings 2023) a identifié trois écueils critiques à partir d'une analyse de **~116 articles** :

**63% des articles ne spécifient pas leur script de preprocessing.** Or trois scripts majeurs coexistent, produisant des données significativement différentes :

| Script | Tokens | Triggers | Arguments | Rôles | Mention |
|--------|--------|----------|-----------|-------|---------|
| ACE-DYGIE | 305 266 | 5 055 | 6 040 | 22 | Head word |
| ACE-OneIE | 310 020 | 5 311 | 8 055 | 22 | Head word |
| ACE-Full | 300 477 | 5 349 | 9 683 | **35** | Span complet |

ACE-DYGIE ignore les triggers multi-tokens et les pronoms ; ACE-Full conserve les expressions temporelles et valeurs (ajoutant 13 rôles d'argument). Comparer un modèle évalué sur ACE-DYGIE (6 040 arguments) à un autre évalué sur ACE-Full (9 683 arguments) est fondamentalement trompeur. De plus, beaucoup d'articles d'EAE évaluent avec des **gold triggers**, ce qui gonfle les performances par rapport à un setting pipeline réaliste.

Le toolkit **OmniEvent** (Peng et al., ACL Findings 2023, THU-KEG) et **TextEE** proposent des évaluations standardisées. TextEE couvre 16 datasets, 8 domaines, 14 méthodes, et révèle qu'**aucune approche unique ne domine** pour l'extraction end-to-end — les améliorations rapportées dans la littérature sont souvent dues à des biais de preprocessing ou de split.

---

## 9. Comparaison synthétique tous paradigmes

| Modèle | Paradigme | TC F1 (ACE) | AC F1 (ACE) | CASE 2021 (ST4 EN) | Coût annotation | Latence | Cross-lingue |
|--------|-----------|-------------|-------------|---------------------|----------------|---------|--------------|
| BiLSTM-CRF | Séquentiel | ~69 | ~55 | — | Élevé | **<50ms** | ✗ |
| JMEE (GCN) | Graphe | 73,7 | 60,3 | — | Élevé | ~100ms | ✗ |
| **OneIE** | Joint BERT | **74,7** | **56,8** | — | Élevé | ~200ms | ✓ (mBERT) |
| DEGREE | Génératif BART | 73,3 | 55,8 | — | **Faible** (templates) | ~500ms | ✓ (mT5) |
| Text2Event | Génératif T5 | 71,9 | 53,8 | — | Élevé | ~400ms | Limité |
| XLM-R + CRF | Classificatoire | — | — | **78,11** | Moyen | ~150ms | **✓✓** |
| GPT-4 zero-shot | Prompting | ~65* | ~54* | N/A | **Nul** | ~2s | ✓ (natif) |
| GPT-4 few-shot | ICL | ~70* | ~54* | N/A | **Très faible** | ~3s | ✓ (natif) |
| Code4Struct 20-shot | Code gen | — | ~supervisé | N/A | Très faible | ~2s | Limité |
| LLaMA 3 + LoRA | Fine-tuné | ~72* | ~55* | N/A | Moyen | ~300ms | ✓ (avec mT5) |
| GoLLIE (CodeLLaMA) | Instruction-tuné | — | +13 vs baseline (ZS) | N/A | Moyen | ~500ms | Via GoLLIE-TF |

*Valeurs approximatives issues de multiples sources avec des conditions d'évaluation différentes. Comparer avec prudence.*

---

## 10. Recommandations pratiques

### Arbre de décision pour le choix d'approche

```
                    Données annotées disponibles ?
                    /                              \
                  Non                              Oui
                  /                                  \
         Budget API ?                        Combien d'exemples ?
        /           \                       /         |          \
     Oui            Non              <100        100-1000      >1000
      |               |                |            |             |
  GPT-4/Claude    LLaMA/Mistral   Code4Struct   DEGREE +     OneIE ou
  + Instructor    + Outlines      ou DEGREE     LoRA fine-    TagPrime-C
  (zero/few-shot) (zero-shot)     few-shot      tune          (supervisé)
                                                               |
                                               Multilingue ? → XLM-R + CRF
                                                               ou X-GEAR
```

### Templates de prompts concrets pour l'AE

**Formulation MRC (QA) :**
```
Contexte : "{texte}"
Un événement de type {event_type} a été déclenché par "{trigger}".
Question : Qui est l'{role_name} de cet événement ?
Réponse (span exact du texte, ou "aucun" si non mentionné) :
```

**Formulation JSON Schema :**
```json
{
  "task": "event_argument_extraction",
  "event_type": "Conflict:Attack",
  "trigger": "bombed",
  "schema": {
    "Attacker": {"type": "string|null", "description": "Entité qui attaque"},
    "Target": {"type": "string|null", "description": "Entité ou lieu attaqué"},
    "Instrument": {"type": "string|null", "description": "Arme ou moyen utilisé"},
    "Place": {"type": "string|null", "description": "Lieu de l'attaque"},
    "Time": {"type": "string|null", "description": "Moment de l'attaque"}
  },
  "constraint": "Toutes les valeurs doivent être des spans EXACTS du texte source."
}
```

### Bonnes pratiques essentielles

- **Grounding constraint** : toujours vérifier en post-traitement que chaque argument extrait est un span exact (ou quasi-exact via fuzzy matching) du texte source. Les LLMs paraphrasent systématiquement.
- **Constrained decoding** : utiliser Outlines ou XGrammar pour garantir la validité structurelle du JSON généré, surtout avec des modèles locaux. Attention : cela ne garantit pas la validité sémantique.
- **Post-processing des spans** : aligner les arguments générés sur les spans sources via un matching Levenshtein ou BM25 sur le texte d'entrée. Rejeter tout argument dont le score de matching est inférieur à un seuil.
- **Gestion du « null »** : expliciter dans le prompt que les rôles non mentionnés doivent être `null`, et fournir au moins un exemple avec des rôles absents dans les démonstrations few-shot.
- **Évaluation rigoureuse** : toujours spécifier le script de preprocessing ACE utilisé ; évaluer en pipeline (triggers prédits, pas gold) ; utiliser TextEE ou OmniEvent pour la reproductibilité.

### Outils recommandés par cas d'usage

| Cas d'usage | Outil recommandé | Justification |
|-------------|-----------------|---------------|
| Prototypage rapide (API) | **Instructor** + GPT-4o | Validation Pydantic, retry automatique, 15+ providers |
| Production locale | **Outlines** + vLLM + Mistral/LLaMA | Décodage contraint O(1), pas de coût API |
| Benchmark reproductible | **TextEE** | 16 datasets, 14 méthodes, 5 splits standardisés |
| Multilingue low-resource | **X-GEAR** (mT5) ou XLM-R + CRF | Meilleur transfert cross-lingue |
| Unification multi-tâches IE | **UIE** (T5-based) | NER + RE + EE sous un seul modèle |
| Zero-shot schéma nouveau | **GoLLIE** (CodeLLaMA) | +13 F1 vs baselines en zero-shot |

---

## Conclusion : vers une extraction d'événements universelle

L'event extraction a parcouru un chemin considérable en trois décennies. Les systèmes à base de règles du MUC plafonnaient à 51% F1, les GCN pré-BERT ont atteint ~60% AC F1, et les modèles BERT-era supervisés culminent à **~57% AC F1** sur ACE 2005 — un progrès réel mais qui reste insuffisant pour de nombreuses applications industrielles.

Le fait le plus marquant de la période 2022-2025 est la **convergence des paradigmes**. Code4Struct montre qu'avec 20 exemples et une formulation en code, un LLM rivalise avec des modèles entraînés sur des milliers d'instances. GoLLIE démontre que les guidelines d'annotation, encodées comme code, constituent un transfert de connaissance plus efficace que les exemples annotés eux-mêmes. UIE prouve que l'unification des tâches IE sous un seul modèle ne sacrifie pas la performance.

Trois défis restent ouverts. Premièrement, **l'extraction document-level** : la majorité des arguments d'un événement réel apparaissent dans des phrases différentes de celle du trigger, mais les benchmarks et modèles restent largement sentence-level. Deuxièmement, le **multilingue en conditions réelles** : l'écart de 15-25 points F1 en transfert zero-shot cross-lingue est encore trop important, surtout pour les langues peu dotées absentes des données de pré-entraînement. Troisièmement, la **fiabilité du grounding** : tant que les LLMs halluceront des arguments non présents dans le texte, leur déploiement en extraction critique exigera des mécanismes de vérification coûteux.

Pour le praticien, la recommandation est claire : commencer par un prototypage zero-shot avec Instructor + GPT-4o pour valider la faisabilité, puis basculer vers un fine-tuning LoRA d'un modèle open-source (LLaMA 3, Mistral) avec Outlines pour la production. Pour les benchmarks multilingues de type CASE, XLM-R avec CRF reste le choix le plus robuste. L'extraction d'événements n'est plus une tâche réservée aux spécialistes NLP — elle est devenue accessible à tout ingénieur ML disposant d'un schéma d'événement bien défini et d'une poignée d'exemples.