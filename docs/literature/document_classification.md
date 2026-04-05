# Classification zero-shot de news par LLMs : état de l'art et guide pratique

**Les LLMs en mode zero-shot atteignent 78–88 % de précision sur la classification d'articles de presse, soit 10 à 25 points en dessous des modèles encodeurs fine-tunés** — un écart qui se creuse davantage sur les taxonomies fines. Ce constat, consolidé par une dizaine d'études majeures publiées entre 2022 et 2025 (Gretz et al., EMNLP 2023 ; Bucher & Martini, 2024 ; Khrapunova, 2025), ne disqualifie pas pour autant l'approche zero-shot : sa flexibilité inégalée, l'absence de données annotées et sa capacité d'adaptation instantanée à de nouvelles catégories en font un outil de premier choix en phase exploratoire. Ce rapport détaille l'ensemble de l'écosystème — du zero-shot pur au fine-tuning avancé — avec des résultats chiffrés, des recommandations opérationnelles et une comparaison rigoureuse avec les approches classiques.

---

## 1. Fondements de la classification zero-shot avec LLMs

### 1.1 Qu'entend-on par zero-shot, few-shot et chain-of-thought ?

La **classification zero-shot** consiste à présenter au modèle une consigne de classification et un texte, sans aucun exemple annoté dans le prompt. Le modèle s'appuie uniquement sur ses connaissances acquises lors du pré-entraînement et de l'instruction tuning. Un prompt typique serait :

```
Classifie le texte suivant dans l'une des catégories : Monde, Sports, Business, Sciences.
Texte : « La BCE relève ses taux directeurs de 25 points de base... »
Catégorie :
```

En **few-shot prompting** (ou in-context learning, ICL), on insère k exemples annotés (typiquement 2 à 8) avant la requête. Le **chain-of-thought** (CoT) invite le modèle à raisonner explicitement avant de répondre (« Réfléchissons étape par étape... »). Fait notable : le CoT **diminue la précision** sur les tâches de classification selon Khrapunova (2025, ASRJETS), contrairement aux tâches de raisonnement où il excelle. L'explication avancée est que le raisonnement explicite introduit des chemins de pensée parasites qui éloignent le modèle d'une réponse catégorielle directe.

### 1.2 Trois familles d'approches zero-shot

**Les LLMs génératifs par prompting** (GPT-4o, Claude, LLaMA 3, Mistral, Mixtral) traitent la classification comme une tâche de génération de texte : le modèle génère le nom de la catégorie en réponse à une instruction. La qualité dépend fortement du prompt engineering et de la qualité de l'instruction tuning du modèle.

**Les modèles NLI-based** (BART-large-MNLI, RoBERTa-large-MNLI, DeBERTa-v3-large-MNLI) adoptent une approche radicalement différente, fondée sur l'inférence en langage naturel (Yin et al., 2019). Le texte à classifier sert de *prémisse*, et pour chaque catégorie candidate, une *hypothèse* est construite (« Ce texte concerne le sport »). Le modèle prédit la probabilité d'*entailment* pour chaque hypothèse, et la classe avec le score d'entailment le plus élevé est sélectionnée. Cette approche est la base du pipeline `zero-shot-classification` de Hugging Face, dont le modèle par défaut est `facebook/bart-large-mnli` (**406M paramètres**).

**Les modèles instruction-tuned** comme Flan-T5 (Google, 2022) occupent une position intermédiaire. Fine-tunés sur plus de **1 800 tâches** avec des instructions explicites, ils excellent en généralisation zero-shot. Flan-T5-XXL (11B paramètres) s'est imposé comme le meilleur modèle zero-shot « off-the-shelf » dans le benchmark TTC23 (Gretz et al., Findings of EMNLP 2023).

### 1.3 Résultats chiffrés récents (2022–2025)

Le tableau suivant compile les résultats disponibles sur **AG News** (4 classes : World, Sports, Business, Sci/Tech — 7 600 exemples de test), le benchmark de référence pour la classification de news :

| Modèle | Type | Params | Accuracy (AG News) | Source |
|--------|------|--------|-------------------|--------|
| DeBERTa-v3-base fine-tuné | Encodeur supervisé | 184M | **~95–96 %** | Papers With Code |
| BERT-base fine-tuné | Encodeur supervisé | 110M | 94,5–95,1 % | Hugging Face / textattack |
| RoBERTa-base fine-tuné | Encodeur supervisé | 125M | ~94,5 % | Khrapunova (2025) |
| XLNet | Encodeur supervisé | 340M | 95,5 % | Yang et al. (2019) |
| TF-IDF + SVM | Classique | — | ~88–92 % | Multiples études |
| GPT-4o (zero-shot) | LLM génératif | ~200B+ | ~85–88 % | Khrapunova (2025) |
| LLaMA 3.3 70B (zero-shot) | LLM génératif | 70B | ~82–85 % | Khrapunova (2025) |
| Mistral Small 3 (zero-shot) | LLM génératif | ~24B | ~80–84 % | Khrapunova (2025) |
| DeBERTa-large-NLI (zero-shot) | NLI-based | 435M | ~76–80 % | Gretz et al. (2023) |
| BART-large-MNLI (zero-shot) | NLI-based | 406M | ~74–80 % | Évaluations multiples |
| LLaMA 1/2 (zero-shot) | LLM génératif | 7–70B | « Significativement inférieur » | Gretz et al. (2023) |

Sur le benchmark **TTC23** (23 datasets, dont AG News, 20 Newsgroups, Reuters-21578, HuffPost ; Gretz et al., Findings of EMNLP 2023), les résultats moyennés en macro-F1 sur 18 datasets multi-classes révèlent une hiérarchie claire :

| Modèle | Macro-F1 moyen (18 datasets) |
|--------|------------------------------|
| Flan-T5-XXL (11B) zero-shot | **64,79 %** |
| Flan-T5-XL (3B) zero-shot | 61,39 % |
| DeBERTa-Large-NLI zero-shot | 54,40 % |
| Flan-T5-Large (770M) zero-shot | 54,89 % |
| S-BERT (110M) zero-shot | 52,66 % |
| RoBERTa-Large-NLI zero-shot | 51,05 % |
| Flan-T5-XXL fine-tuné sur TTC23 | **67,32 %** |
| DeBERTa-Large-NLI fine-tuné | 64,00 % |

Sur **Reuters-21578** (multi-label, 20 classes), le benchmark TTC23 rapporte en macro-AUC-ROC : DeBERTa-Large-NLI zero-shot à **88,26**, Flan-T5-XXL zero-shot à **89,72**, et la version fine-tunée de DeBERTa à **93,19**.

### 1.4 Forces intrinsèques du zero-shot

La classification zero-shot offre trois avantages décisifs. Premièrement, **aucune donnée annotée** n'est requise — un atout majeur quand l'annotation est coûteuse ou que la taxonomie évolue fréquemment. Deuxièmement, l'**adaptation instantanée** à de nouvelles catégories : modifier le prompt suffit, là où un modèle supervisé nécessite re-collecte de données et ré-entraînement. Troisièmement, la **polyvalence linguistique** des grands modèles multilingues permet de traiter des flux de news dans plusieurs langues sans pipeline dédié. Ces propriétés font du zero-shot l'outil idéal pour le prototypage rapide, la veille exploratoire et les systèmes où les catégories sont dynamiques.

---

## 2. Limites et risques des approches zero-shot

### 2.1 Latence, coût et passage à l'échelle

Le coût computationnel constitue le frein le plus immédiat. Un appel API pour classifier un article de ~500 tokens avec GPT-4o coûte environ **1,50–2,00 $ pour 1 000 classifications**. Avec Claude Sonnet, le coût monte à ~2,25 $/1 000. Les modèles économiques (GPT-4o mini à ~0,11 $/1K, DeepSeek R1 à ~0,39 $/1K) réduisent la facture mais au prix de performances moindres. En comparaison, un modèle BERT fine-tuné déployé localement coûte effectivement **zéro en inférence marginale** après l'investissement initial en GPU.

La latence pose un problème distinct : **200–500 ms par classification** pour un LLM via API, contre **5–10 ms** pour un modèle BERT sur GPU et **<1 ms** pour TF-IDF + SVM. Selon l'étude PGKD (Di Palo et al., EMNLP 2024, arXiv:2411.05045), les modèles distillés sont **jusqu'à 130× plus rapides** que les LLMs pour la même tâche de classification.

### 2.2 La sensibilité au prompt, un risque sous-estimé

Plusieurs études récentes quantifient rigoureusement ce problème. Errica et al. (NAACL 2025, arXiv:2406.12334) introduisent les métriques de *sensitivity* et *consistency* et démontrent qu'une reformulation syntaxiquement mineure du prompt provoque des distributions de prédiction radicalement différentes, avec une **corrélation négative forte entre accuracy et sensitivity**. Zhuo et al. (EMNLP 2024 Findings) confirment ces résultats via le *Prompt Sensitivity Score* (PSS) sur 12 variantes de prompt. Sclar et al. (2024) poussent l'analyse plus loin : de simples changements d'espacement, de casse ou d'ordre des labels suffisent à modifier quel modèle apparaît « state-of-the-art ».

L'étude de Pecher et al. (arXiv:2602.04297, février 2026) apporte une nuance importante : la sensibilité provient majoritairement de **prompts sous-spécifiés**. Des instructions précises, avec définition explicite de chaque catégorie et format de sortie attendu, réduisent significativement la variance. Quatre facteurs atténuent systématiquement la sensibilité : le supervised fine-tuning, la taille du modèle, les architectures denses et le few-shot learning.

### 2.3 Calibration et confiance des sorties

Les LLMs tendent à être **systématiquement surconfiants** (Survey NAACL 2024, aclanthology.org/2024.naacl-long.366). Les probabilités issues des logits (approche white-box) et les confiances verbalisées (approche black-box, « je suis sûr à 95 % ») sont toutes deux mal calibrées. Un problème spécifique aux LLMs génératifs est la **fragmentation par tokenisation** : un label comme « IceHockey » peut être découpé en « I »+« ce »+« Hockey » ou « Ice »+« Hockey », dispersant la masse de probabilité entre ces tokenisations alternatives.

L'étude « Label with Confidence » (Amazon Science, GenAI-Ecommerce 2024) montre qu'une calibration post-hoc (temperature scaling, régression isotonique) avec seulement **~200 exemples labelisés** réduit l'erreur de calibration de **46 %**. Leur approche en cascade LLM réduit le coût d'inférence de **plus de 2×** par rapport au vote majoritaire.

### 2.4 Taxonomies fines, hiérarchiques et multi-label

C'est sur les taxonomies fines que le zero-shot montre ses plus grandes faiblesses. Sur AG News (4 classes grossières), l'écart entre zero-shot GPT-4o et un modèle fine-tuné est d'environ **10 points**. Sur BANKING77 (77 intentions fines), cet écart bondit à **~25 points de précision** (Khrapunova, 2025). Les raisons sont multiples : ambiguïté sémantique croissante entre catégories adjacentes dans une hiérarchie, dépassement de la fenêtre de contexte quand l'ensemble complet des labels doit être listé, et difficulté pour le modèle à distinguer des sous-catégories dont les descriptions se chevauchent. La classification multi-label aggrave ces défis, car le modèle doit non seulement identifier les catégories pertinentes mais aussi décider d'un seuil de confiance pour chacune.

### 2.5 Hallucinations, langues peu dotées et reproductibilité

Les **hallucinations de classification** — le modèle génère une catégorie absente du label set — sont particulièrement fréquentes avec les modèles open-source comme BLOOM et les anciennes versions de LLaMA (Springer Survey, 2025). Le CoT réduit partiellement ce problème pour les modèles propriétaires mais peut l'exacerber pour les modèles open-source.

Pour les **langues peu dotées**, les performances zero-shot chutent significativement en raison d'une couverture insuffisante des corpus de pré-entraînement. GPT-4 et Claude maintiennent une avance sur les modèles open-source, mais l'écart de performance entre anglais et langues à faibles ressources se creuse nettement.

La **reproductibilité** est un enjeu scientifique critique. Palmer, Smith et Spirling (Nature Computational Science, 2024) argumentent que l'usage de LLMs propriétaires en recherche académique nécessite une « justification explicite » car les modèles évoluent dans le temps, les sorties API varient entre versions, et les coûts rendent la réplication difficile. Même les modèles ouverts comme LLaMA 3 posent des défis d'archivage et de réplication (DEBATE, Political Analysis, 2025).

---

## 3. Quand les données annotées changent la donne

### 3.1 Fine-tuning : full, LoRA et QLoRA

Le fine-tuning reste l'approche la plus fiable pour maximiser la performance. **La performance sature remarquablement vite** : Bucher & Martini (arXiv:2406.08660, 2024) montrent que **200 à 500 exemples annotés** suffisent pour qu'un RoBERTa-Large fine-tuné dépasse systématiquement les meilleurs résultats zero-shot, y compris GPT-4 et Claude Opus. Au-delà de 500 exemples, les gains deviennent marginaux.

**LoRA** (Low-Rank Adaptation, Hu et al., 2021) réduit les paramètres entraînables de **140 à 280×** et le temps d'entraînement de **32 à 44 %**, pour une performance typiquement à **2–3 % seulement** du full fine-tuning sur les tâches de classification (étude PMC 2025). L'étude sur la classification NFR (arXiv:2503.07927) rapporte une réduction du coût d'exécution de **68,4 %** (19 min → 6 min pour BERT-large). **QLoRA** ajoute une quantification 4-bit pour réduire encore l'empreinte mémoire, bien que la quantification 4-bit puisse entraîner une « baisse inacceptable de précision » selon certains retours industriels (SUSE, 2024) — la quantification 8-bit offrant un meilleur compromis.

### 3.2 Few-shot in-context learning : combien d'exemples ?

Les rendements décroissent rapidement : **2 à 5 exemples** par classe suffisent pour la plupart des tâches de classification de news. Wang et al. (arXiv:2411.05050, 2024) montrent que sur une tâche à 20 classes (politique COVID), le two-shot GPT égale un BERT fine-tuné sur 1 000 exemples. Mais sur une tâche à 8 classes (discours parlementaires), le few-shot n'apporte « quasiment aucune amélioration » par rapport au zero-shot — la topologie du problème compte autant que le nombre d'exemples.

Un résultat contre-intuitif mérite attention : sur certaines tâches (RTE), l'ajout d'exemples few-shot **dégrade** la performance, faisant chuter Qwen2.5-1.5B de 78,7 % à 53,4 % (Jacobs, 2026). La sélection et l'ordonnancement des exemples importent davantage que leur nombre brut.

### 3.3 Retrieval-Augmented Classification : l'approche hybride

La classification augmentée par retrieval (RAC) utilise un retriever pour sélectionner dynamiquement les exemples les plus pertinents à injecter dans le prompt. Khrapunova (2025) démontre que sur BANKING77, le RAC avec GPT-4o **dépasse légèrement** le meilleur modèle encodeur fine-tuné — un résultat remarquable. Sur AG News, le RAC fait passer GPT-4o de ~85 % à ~90 %, réduisant l'écart avec le supervisé sans l'éliminer complètement. L'ordonnancement est crucial : placer les exemples les plus similaires **en dernier** (« best last ») surpasse l'ordre inverse de 0,2 à 1,7 % (Khrapunova, 2025).

L'étude de Yu et al. (EMNLP Findings 2023) montre toutefois que les métriques de retrieval standard échouent en few-shot ; des objectifs d'entraînement spécifiques (EM-L, R-L) sont nécessaires. Pour les taxonomies hiérarchiques, le retrieval label-aware avec divergent contrastive learning (TACL 2024) constitue le premier framework ICL applicable au HTC.

### 3.4 Self-training et pseudo-labeling : le LLM comme annotateur

L'auto-apprentissage exploite le LLM pour annoter un corpus non labelisé, puis entraîne un modèle supervisé sur ces pseudo-labels. **Les gains sont spectaculaires** : Gera et al. (EMNLP 2022, arXiv:2210.17541) rapportent +18,7 points sur 20 Newsgroups et +19,4 points sur DBPedia (de 74,7 % à 94,1 %) après seulement 2 itérations de self-training avec BART-MNLI.

L'approche LG-CoTrain (arXiv:2509.16516) va plus loin : le co-entraînement dual-modèle avec pseudo-labels LLM **dépasse la performance du LLM lui-même** sur 4 des 5 benchmarks testés. L'étude Self Iterative Label Refinement (arXiv:2502.12565) confirme ce paradoxe : un pipeline où le LLM génère des pseudo-labels, un classifieur s'entraîne via UU learning puis re-labelise itérativement, surpasse la classification directe par LLM.

### 3.5 Distillation : transférer la connaissance du géant vers le compact

La distillation de connaissances (KD) consiste à utiliser un LLM « professeur » pour labeler un large corpus, puis entraîner un modèle « élève » compact sur ces annotations. **PGKD** (Di Palo et al., EMNLP 2024) combine distillation et apprentissage actif avec hard-negative mining : le modèle élève est **130× plus rapide et 25× moins coûteux** que le LLM, tout en surpassant BERT-base et les autres méthodes de KD.

L'approche « LLM on a Budget » (arXiv:2511.11574) ajoute un échantillonnage actif M-RARU qui réduit les besoins en exemples de **80 %** par rapport à l'échantillonnage aléatoire. Les modèles élèves (SVM, DistilBERT) entraînés avec cette stratégie surpassent substantiellement leurs homologues entraînés aléatoirement.

**SetFit** (Tunstall et al., 2022, arXiv:2209.11055) mérite une mention spéciale dans cet écosystème : avec seulement **8 exemples par classe**, un modèle de 355M paramètres surpasse GPT-3 (175B) sur le benchmark RAFT tout en étant **1 600× plus petit**. L'entraînement prend **30 secondes sur V100** pour un coût de 0,025 $. Combiné à ModernBERT (2025), SetFit atteint 92,7 % sur IMDB avec 8 exemples par classe — une amélioration de **+50 %** sur le fine-tuning standard.

### 3.6 Synthèse des gains quantifiés par rapport au zero-shot pur

| Méthode | Gain typique vs zero-shot | Données requises | Coût additionnel |
|---------|--------------------------|------------------|------------------|
| Few-shot ICL (2–5 shots) | +2 à +10 % accuracy | 2–5 ex. / classe | Prompt plus long |
| RAC few-shot | +5 à +15 % accuracy | Petit corpus annoté | Retriever + API |
| Self-training (2 itérations) | +18 à +19 pts accuracy | Corpus non-labelisé | Compute modéré |
| SetFit (8 ex. / classe) | +10 à +15 pts accuracy | 8–64 ex. / classe | 30 sec GPU |
| Fine-tuning LoRA (200+ ex.) | +10 à +25 pts accuracy | 200–500 ex. | GPU, quelques min |
| Distillation PGKD | Égale ou surpasse le LLM | Labels LLM | One-time LLM + train |

---

## 4. Positionnement face aux approches classiques et encodeurs fine-tunés

### 4.1 Performances comparées sur les benchmarks de news

Le tableau ci-dessous synthétise les performances, coûts et caractéristiques opérationnelles des principales approches sur AG News :

| Approche | Accuracy AG News | Coût annotation | Latence / sample | Coût déploiement | Adaptabilité nouvelles classes |
|----------|-----------------|-----------------|-------------------|------------------|-------------------------------|
| TF-IDF + SVM | ~88–92 % | Élevé (dataset complet) | <1 ms (CPU) | Très faible | Faible (ré-entraînement) |
| TF-IDF + Naive Bayes | ~85–88 % | Élevé | <1 ms (CPU) | Très faible | Faible |
| Word2Vec + classifieurs | ~82–88 % | Élevé | ~2 ms (CPU) | Faible | Faible |
| BERT-base fine-tuné | 94,5–95,1 % | Moyen (1–10K ex.) | ~5–10 ms (GPU) | Moyen | Faible |
| RoBERTa fine-tuné | ~94,5–95,5 % | Moyen | ~5–10 ms (GPU) | Moyen | Faible |
| DeBERTa-v3 fine-tuné | ~95–96 % | Moyen | ~8–12 ms (GPU) | Moyen | Faible |
| DistilBERT fine-tuné | ~93–94 % | Moyen | ~3–6 ms (GPU) | Faible-Moyen | Faible |
| SetFit (8–64 ex./classe) | ~88–93 % | Très faible | ~5 ms (GPU) | Faible-Moyen | Moyen |
| BART-MNLI (zero-shot) | ~74–80 % | Aucun | ~50–100 ms | Moyen | **Très élevée** |
| GPT-4o (zero-shot) | ~85–88 % | Aucun | ~200–500 ms | Élevé (API) | **Très élevée** |
| GPT-4o + RAC few-shot | ~90–95 % | Très faible | ~500 ms+ | Très élevé | **Très élevée** |

Plusieurs enseignements se dégagent de ce tableau. Le **TF-IDF + SVM**, donné pour mort, reste remarquablement compétitif : ses ~90 % de précision, obtenus en quelques secondes d'entraînement avec une inférence sub-milliseconde, le rendent imbattable dans les scénarios haute volumétrie / faible latence lorsqu'un dataset annoté existe. Les **modèles BERT-family fine-tunés** dominent en performance absolue : BERT-base atteint 95,1 % sur AG News (Hugging Face/textattack), et DeBERTa-v3 pousse à ~96 %, pour un coût de déploiement modéré.

### 4.2 Le cas du français : CamemBERT et ses déclinaisons

Pour la classification de news en français, **CamemBERT** (Martin et al., ACL 2020) reste le modèle de référence, pré-entraîné sur 138 Go de texte français (32,7 milliards de tokens). La version **CamemBERTav2** (arXiv:2411.08868, novembre 2024), basée sur l'architecture DeBERTaV3, affiche des progrès significatifs : F1 de 93,4 % en NER français (FTB) et 83,04 % en F1 sur FQuAD. Pour le déploiement léger, **DistilCamemBERT** offre un speedup d'inférence de ~2× avec une précision compétitive.

En zero-shot, les LLMs multilingues (GPT-4o, Claude) maintiennent des performances raisonnables sur le français, mais les modèles NLI-based anglais (BART-MNLI) voient leurs performances chuter sur les textes non anglophones. L'utilisation de modèles NLI multilingues (e.g., `joeddav/xlm-roberta-large-xnli`) ou de modèles spécialisés comme `MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7` offre un compromis intéressant.

### 4.3 L'encodeur fine-tuné reste roi pour la performance pure

Le constat empirique est unanime à travers la littérature. Bucher & Martini (2024) concluent : « Pour les tâches de classification de textes, l'approche légère et ciblée du fine-tuning de petits LLMs via des données d'entraînement reste préférable à l'approche lourde et généraliste du prompting zero-shot. » Edwards & Camacho-Collados (LREC-COLING 2024) confirment que RoBERTa fine-tuné surpasse systématiquement tous les LLMs en zero-shot et few-shot. Chae & Davidson (Sociological Methods & Research, 2025) nuancent : « Les modèles les plus grands offrent la meilleure performance prédictive même sans exemples, mais le fine-tuning de modèles plus petits est compétitif grâce à leur précision élevée et leur faible coût. »

Un résultat marquant d'Edwards et al. (LREC-COLING 2024, arXiv:2404.11122) mérite d'être souligné : des **petits modèles de 77M à 3B paramètres** peuvent égaler ou surpasser des modèles de 40B paramètres sur des tâches de classification. La taille n'est pas le seul déterminant de la performance ; l'architecture (encodeur-décodeur vs décodeur pur) et la qualité de l'instruction tuning jouent un rôle au moins aussi important.

---

## 5. Recommandations pratiques pour la classification de news

### 5.1 Arbre de décision : choisir la bonne approche

La stratégie optimale dépend de trois variables : le **budget d'annotation**, la **contrainte de latence/volume** et la **stabilité de la taxonomie**.

**Aucune donnée annotée, taxonomie instable, faible volume (<1 000 articles/jour)** → Zero-shot LLM via API (GPT-4o mini ou Claude Haiku pour le coût, GPT-4o pour la qualité) ou pipeline NLI Hugging Face (BART-MNLI, DeBERTa-NLI) si le déploiement local est préféré. Accuracy attendue : **78–88 %**.

**8 à 64 exemples par classe disponibles, budget limité** → SetFit avec un Sentence Transformer (entraînement en 30 secondes, 0,025 $). Alternative : few-shot ICL avec 2–5 exemples dans le prompt. Accuracy attendue : **88–93 %**.

**200 à 500+ exemples disponibles, haute volumétrie, latence critique** → Fine-tuning d'un encodeur (DeBERTa-v3 ou ModernBERT) via LoRA pour minimiser le coût GPU. Pour le français, CamemBERTav2. Accuracy attendue : **94–96 %**.

**Aucune donnée mais besoin de haute performance** → Pipeline de distillation : (1) classifier un corpus non-labelisé avec un LLM, (2) self-training itératif ou entraînement d'un modèle élève compact. Accuracy attendue : **surpasse le LLM professeur** sur 4/5 benchmarks (LG-CoTrain).

**Extrême contrainte de ressources (CPU seul, temps réel)** → TF-IDF + SVM/Logistic Regression. Inférence <1 ms, pas de GPU requis. Accuracy attendue : **88–92 %** avec un bon corpus d'entraînement.

### 5.2 Bonnes pratiques de prompt design pour la classification zero-shot de news

Les recherches récentes convergent vers plusieurs principes directeurs pour maximiser la performance et minimiser la variance :

- **Spécifier exhaustivement chaque catégorie** : ne pas se contenter de lister les noms de classes ; fournir une définition concise (1–2 phrases) de ce que couvre chaque catégorie. Pecher et al. (2026) montrent que les prompts « sous-spécifiés » sont la cause première de l'instabilité. Un prompt qui dit « Business : articles relatifs à l'économie, la finance, les marchés, les entreprises » sera plus stable que le simple label « Business ».
- **Contraindre le format de sortie** : exiger que la réponse soit exclusivement le nom de la catégorie, sans explication. Utiliser des outils comme Outlines (contrainte au niveau des tokens) ou Instructor (validation Pydantic) pour garantir une sortie structurée. Cela élimine le problème d'hallucination de catégories hors-set.
- **Éviter le chain-of-thought** pour la classification pure : le CoT réduit la précision (Khrapunova, 2025). Réserver le CoT aux tâches où le raisonnement explicite est nécessaire (détection de fake news, analyse de sentiment nuancée).
- **Fixer l'ordre des labels** : la sensibilité à l'ordonnancement est documentée (Sclar et al., 2024). Adopter un ordre alphabétique ou thématique fixe et s'y tenir.
- **Tester au minimum 3 variantes de prompt** et moyenner ou sélectionner la plus performante sur un petit jeu de validation (~50–100 exemples).

### 5.3 Écosystème d'outils

**SetFit** (huggingface/setfit) est l'outil de choix pour le few-shot sans prompt engineering. Il fine-tune un Sentence Transformer par apprentissage contrastif puis entraîne une tête de classification sur les embeddings enrichis. Compatible avec tout Sentence Transformer (dont les modèles multilingues), il fonctionne sur Google Colab et atteint des performances remarquables avec une poignée d'exemples.

**Outlines** (dottxt-ai/outlines) résout le problème de la sortie structurée pour les modèles locaux. Via la construction de machines à états finis (FSM) à partir de contraintes, il masque les tokens invalides à chaque étape de génération — pas de retries nécessaires, sortie valide garantie. La fonction `outlines.generate.choice()` est parfaitement adaptée à la classification. Compatible avec transformers, llama.cpp, vLLM.

**Instructor** (567-labs/instructor) offre le même type de garantie pour les LLMs via API. Avec plus de 3 millions de téléchargements mensuels et le support de 15+ providers (OpenAI, Anthropic, Mistral, Cohere, Ollama), il permet de définir un modèle Pydantic avec des types `Literal` pour les catégories et obtient des sorties type-safe avec validation automatique et retries.

**Hugging Face Pipelines** (`pipeline("zero-shot-classification")`) reste le point d'entrée le plus simple pour le zero-shot NLI-based, avec BART-MNLI comme modèle par défaut. Le support multi-label est natif, et le template d'hypothèse est personnalisable.

**LangChain** fournit l'orchestration pour les workflows complexes : chaînes prompt→LLM→parser, templates few-shot, pattern MapReduce pour le traitement de gros volumes, et sortie structurée via `.withStructuredOutput()`. Plus adapté comme framework d'intégration que comme outil de classification dédié.

---

## Conclusion

L'écosystème de la classification de news en 2025–2026 se structure autour d'un **compromis performance/flexibilité bien documenté**. Le zero-shot par LLM n'est pas un substitut au fine-tuning supervisé — il est un complément stratégique, optimal en phase exploratoire et dans les contextes à taxonomie dynamique. Le résultat le plus frappant de la littérature récente est peut-être celui-ci : le **self-training itératif avec pseudo-labels LLM surpasse le LLM professeur** lui-même, offrant un chemin élégant du zero-shot vers la haute performance sans annotation humaine.

Pour le praticien, la recommandation opérationnelle tient en une progression : démarrer en zero-shot pour valider le besoin, constituer rapidement 50–200 exemples annotés (éventuellement avec l'aide du LLM et une validation humaine), puis fine-tuner un encodeur compact via LoRA. Cette approche incrémentale maximise le retour sur investissement à chaque étape. Les outils modernes — SetFit pour le few-shot, Outlines/Instructor pour la sortie structurée, les pipelines NLI de Hugging Face pour le zero-shot local — rendent cette progression accessible même sans infrastructure lourde.

Le prochain front sera l'intégration native de la classification dans des architectures multimodales et multi-tâches, où un seul modèle gère simultanément le résumé, la classification, l'extraction d'entités et la détection de désinformation sur des flux de news en temps réel. Les premiers modèles instruction-tuned multi-tâches (Flan-T5, Mixtral) en montrent déjà le potentiel.