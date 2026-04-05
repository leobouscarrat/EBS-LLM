# Novelty Detection : taxonomie, méthodes et pipelines pour la veille en flux d'actualités

**La détection de nouveauté recouvre au moins neuf tâches distinctes en apprentissage automatique, souvent confondues dans la littérature sous le même terme.** Cette polysémie constitue un obstacle majeur pour tout praticien : un article sur la « novelty detection » peut traiter d'anomalies industrielles, d'événements inédits dans un flux de news, de classes jamais vues en classification, ou encore d'entités absentes d'un knowledge graph. Ce rapport unifie ces définitions, compare les approches selon trois axes applicatifs — flux de news (First Story Detection), knowledge bases structurées, et détection few-shot/zero-shot — puis décrit un pipeline de veille temps réel combinant ces signaux. Les benchmarks chiffrés couvrent la période 2013–2025, des systèmes TDT historiques aux architectures LLM-RAG hybrides.

---

## 1. Neuf tâches cachées sous un même terme

Le terme « novelty detection » masque une famille de problèmes aux formalismes, supervisions et métriques radicalement différents. Yang et al. (IJCV, 2024) proposent le cadre le plus complet à ce jour, articulé autour de quatre dichotomies : type de shift distributionnel (covariate vs. sémantique), données d'entraînement (mono-classe vs. multi-classe), nécessité de classification ID, et mode d'observation (inductif vs. transductif). Pimentel et al. (Signal Processing, 2014) et Ruff et al. (Proc. IEEE, 2021) unifient les approches shallow et deep sous trois piliers — classification one-class, modèles probabilistes, modèles de reconstruction. Ghosal et al. (Computational Linguistics, 2022) ajoutent la perspective NLP, couvrant la FSD, le TREC Novelty Track et la nouveauté documentaire.

Le tableau ci-dessous cartographie **les neuf tâches principales**, avec pour chacune la définition formelle, le type de supervision, les benchmarks de référence et les métriques standard.

| Tâche | Définition formelle | Supervision | Benchmarks | Métriques |
|-------|-------------------|-------------|------------|-----------|
| **Novelty Detection classique** | Étant donné D_train ~ P_normal, apprendre f: X → {normal, novel} tel que f(x*) = novel ssi x* ∉ C_α = {x : p(x) ≥ τ} | Non supervisé (one-class) | MVTec-AD (5 354 img), KDD Cup 99, CIFAR-10 one-vs-rest | AUROC, AUPR, FPR@95TPR |
| **OOD Detection (NLP)** | Étant donné f entraîné sur P_ID avec Y_ID = {1,…,K}, apprendre g(x) = OOD ssi la classe sémantique de x ∉ Y_ID ; g utilise un score S(x;f) et seuil λ | Semi-supervisé (ID étiqueté, pas d'OOD) | CLINC-150, SST-2 vs. 20NG/TREC, Banking77 | AUROC, FPR@95TPR, AUPR |
| **First Story Detection (FSD)** | Étant donné un flux S = (d₁,…,dₜ), NED(dₜ) = NOVEL ssi ∀e ∈ Events(d₁…dₜ₋₁) : sim(dₜ, e) < θ | Non supervisé (pas de labels novel/connu) | TDT2 (64 527 stories), TDT5 (407 503 stories), WCEP | C_det, miss rate, false alarm, DET curves |
| **Novel Entity/Relation Detection** | Étant donné KB K = {(s,r,o)}, entité e' nouvelle ssi e' ∉ E ; triplet (s',r',o') nouveau ssi (s',r',o') ∉ K | Semi-supervisé à supervisé | FB15k-237, WN18RR, TAC-KBP, T-REx | MRR, Hits@K, F1 (NIL detection) |
| **Open-Set Recognition (OSR)** | Minimiser R_E (risque empirique sur K classes) et R_O (risque open space) ; openness = 1 − √(2·|train classes| / (|test| + |target|)) | Supervisé (classes connues uniquement) | ImageNet (OSR splits), CIFAR-10/100 | AUROC, OSCR, F1 |
| **Open-World Learning** | OSR + apprentissage incrémental des classes découvertes sans oubli catastrophique | Supervisé + continu | ImageNet incrémental, CIFAR-100 splits | Accuracy ID + détection OOD + rétention |
| **Zero-shot Novelty** | Détecter des instances OOD sans aucun exemple de la distribution cible ; s'appuie sur des modèles fondation pré-entraînés (CLIP, VLMs) | Zero-shot (aucune donnée cible) | MVTec-AD (zero-shot), ImageNet-1K vs. iNaturalist/SUN | AUROC, FPR@95TPR |
| **Few-shot Novelty** | Détecter des anomalies avec K exemples normaux (K ∈ {1,2,4,8,16}) de la catégorie cible | Few-shot (K exemples) | MVTec-AD (K-shot), miniImageNet FSOSR | AUROC, pixel-AUROC |
| **Concept Drift** | ∃t : P_t(X,Y) ≠ P_{t+1}(X,Y) ; décomposable en prior shift, covariate shift, concept shift | Supervisé (DDM, ADWIN) ou non supervisé | SEA Concepts, Electricity, Airline | Délai de détection, false alarm rate, accuracy prequentielle |

### Relations et superpositions entre tâches

**La hiérarchie formelle** s'organise comme suit : la *Generalized OOD Detection* (Yang et al., 2024) englobe l'Anomaly Detection (shift covariate, mono-classe), la Novelty Detection classique (shift sémantique, mono-classe), l'OSR (shift sémantique, multi-classe + classification), et l'OOD Detection (shift sémantique, multi-classe). L'Open-World Learning est un sur-ensemble de l'OSR auquel s'ajoute l'apprentissage incrémental.

Deux axes sont **orthogonaux** à cette hiérarchie : l'axe *temporel* (FSD et Concept Drift opèrent sur des flux ordonnés dans le temps, contrairement aux tâches i.i.d.) et l'axe *granularité* (la nouveauté sémantique et la KB novelty opèrent au niveau des faits/entités, pas des distributions statistiques). Le zero-shot et le few-shot ne sont pas des tâches séparées mais des **régimes de supervision** applicables à n'importe quelle tâche ci-dessus. Enfin, la Semantic Novelty (Ghosal et al., 2022) se distingue de la novelty distributionnelle : deux documents peuvent être statistiquement proches mais sémantiquement nouveaux s'ils décrivent des faits différents.

> **⚠️ Recommandation pratique — Clarification terminologique**
>
> Avant toute revue de littérature, identifiez précisément laquelle des neuf tâches est traitée. Un article sur « novelty detection in NLP » peut traiter de FSD (flux temporel), d'OOD detection (classification), ou de semantic novelty (contenu factuel). Vérifiez systématiquement : (1) les données sont-elles i.i.d. ou en flux ? (2) la supervision est-elle one-class, multi-class, ou absente ? (3) la métrique est-elle C_det, AUROC, ou F1 ? Ces trois critères suffisent à discriminer la tâche.

---

## 2. First Story Detection dans les flux de news : du programme TDT aux LLMs

### Le programme TDT et ses cinq tâches fondatrices

Le programme **Topic Detection and Tracking** (DARPA, 1996–2004) a posé les fondations de toute la recherche sur la détection d'événements dans les flux d'actualités. Piloté par le NIST pour l'évaluation et le LDC pour les corpus, il a défini cinq tâches formelles : (1) la **Story Segmentation** (découper un flux continu de broadcast en stories individuelles), (2) le **Topic Detection** (clustering rétrospectif non supervisé de stories en topics), (3) le **Topic Tracking** (suivre un événement à partir de 1–4 exemples), (4) la **First Story Detection** (identifier la première story d'un événement jamais vu), et (5) le **Link Detection** (décision binaire paire-à-paire sur l'identité du topic).

La FSD est la tâche la plus difficile du programme. Allan, Lavrenko et Jin (CIKM, 2000) l'ont formalisé dans l'article « First Story Detection in TDT is Hard » : l'asymétrie fondamentale du problème — très peu de first stories parmi une masse de non-first stories — rend les taux de miss de **50–70 %** à faible taux de fausse alarme quasi inévitables avec les méthodes de l'époque.

La métrique officielle **C_det** est un coût normalisé combinant miss et false alarm : C_det = C_miss × P_miss × P_target + C_fa × P_fa × (1 − P_target). Les **courbes DET** (Detection Error Tradeoff) remplacent les courbes ROC avec une échelle normal-deviate (Martin et al., EuroSpeech, 1997).

| Corpus | Période | Stories | Langues | Sources | Topics annotés |
|--------|---------|---------|---------|---------|----------------|
| TDT Pilot | Jul 1994 – Jun 1995 | ~16 000 | EN | CNN, Reuters | 25 |
| TDT2 | Jan – Jun 1998 | 64 527 | EN + Mandarin | 6 EN + Mandarin | 100 |
| TDT3 | Oct – Déc 1998 | ~40 000 | EN + Mandarin | 11 sources | ~120 |
| TDT5 | Avr – Sep 2003 | 407 503 | EN + AR + ZH | 15 sources (texte) | 250 |

### Trois ères d'approches FSD

**Ère classique (1996–2015).** L'approche canonique, introduite par Allan, Papka et Lavrenko (SIGIR, 1998), représente chaque story entrante comme un vecteur TF-IDF, calcule la similarité cosine maximale avec toutes les stories précédentes, et seuille : si max_sim < θ, la story est flaggée « first story ». Ce traitement single-pass incrémental est simple mais en O(n) par document. Papka (1999) y ajoute la décroissance temporelle des poids de termes. Kumaran et Allan (SIGIR, 2004) montrent que l'ajout d'**entités nommées** (personnes, organisations, lieux) améliore significativement la FSD. Brants, Chen et Farahat (SIGIR, 2003) terminent second à l'évaluation TDT-2002 avec normalisation source-spécifique et repondération des termes par inverse event frequency.

Le tournant scalabilité vient de Petrović, Osborne et Lavrenko (NAACL, 2010) qui appliquent le **Locality Sensitive Hashing** (LSH) à la FSD, passant de O(n) à temps quasi-constant par document, avec un **speedup supérieur à 10×** par rapport au système UMass pour un C_det comparable sur TDT5. Wurzer et al. (EMNLP, 2015) étendent cette approche à l'échelle Twitter avec le k-term hashing.

**Ère BERT (2018–2022).** Moran et al. (SIGIR, 2016) montrent que l'augmentation des représentations TF-IDF avec des embeddings Word2Vec améliore la FSD. Saravanakumar et al. (Amazon Science, 2021) atteignent le **state-of-the-art** sur un benchmark de clustering de news en combinant représentations sparse (TF-IDF) et dense (BERT), avec un BERT enrichi par une couche d'embeddings entité-présence/absence et fine-tuné avec une **triplet loss**. BERTopic (Grootendorst, 2022) fournit un cadre modulaire combinant sentence-transformers, UMAP, HDBSCAN et c-TF-IDF pour la modélisation de topics incrémentale.

**Ère LLM (2022–2025).** BERTrend (ACL FuturED Workshop, 2024) étend BERTopic au streaming avec détection de signaux forts et faibles, et utilise des LLMs pour interpréter les tendances détectées — il a détecté le signal COVID-19 **12 jours** avant les méthodes classiques. Des approches récentes (arXiv, 2024) combinent des features générées par LLM avec HDBSCAN sur des données GDELT. L'extraction d'événements via LLM (survey arXiv:2512.19537) identifie six paradigmes : instruction tuning, in-context learning, code generation, tool augmentation, RAG, et agents.

**Un problème critique** identifié par Qin et al. (ECIR, 2017) : les scores de nouveauté de **tous** les algorithmes FSD décroissent dans le temps à cause de la saturation de l'espace — plus l'index grossit, plus un document nouveau paraît « déjà vu ». Leur modèle de compensation mathématique de la décroissance améliore significativement la détection.

> **⚠️ Recommandation pratique — FSD en production**
>
> Pour un pipeline FSD opérationnel : (1) Combiner représentations sparse et dense (TF-IDF + sentence-transformer) — le sparse capture les entités nommées rares, le dense la sémantique. (2) Appliquer une **compensation de décroissance temporelle** sur les scores de similarité (Qin et al., 2017). (3) Utiliser FAISS IVF-PQ pour le retrieval ANN si le corpus dépasse 100K documents. (4) Implémenter un seuil dynamique ajusté sur les statistiques glissantes du flux (moyenne/écart-type des scores de similarité sur les 24 dernières heures).

### Tâches apparentées : frontières avec la Rumour Detection et la Fake News Detection

La FSD identifie le **premier signalement** d'un événement présumé réel. La Rumour Detection évalue si une affirmation circulante est vérifiée ou non (patterns de propagation, crédibilité des sources). La Fake News Detection classifie le contenu comme vrai/faux (features de contenu + contexte social). Ces tâches sont **complémentaires** : la FSD détecte les histoires émergentes, puis les systèmes de vérification évaluent leur véracité. Les modèles BERT surpassent les LLMs (LLaMA-2-7B, Mistral-7B) pour la classification fake news en zero-shot et fine-tuné.

---

## 3. Knowledge-based novelty : quand le monde dépasse la base de connaissances

### Formalisme et distinction cruciale avec la KB Completion

Étant donné une knowledge base K = (E, R, T) où E est l'ensemble des entités, R l'ensemble des relations, et T ⊆ E × R × E l'ensemble des triplets connus, la **novelty detection KB** détermine si un candidat (s', r', o') ou une entité e' est nouveau par rapport à K. Cette nouveauté se décline en quatre types : Type 1 (nouveau fait entre entités connues, s' ∈ E, o' ∈ E, r' ∈ R mais le triplet absent), Type 2 (entité inconnue impliquée, s' ∉ E ou o' ∉ E), Type 3 (nouveau type de relation, r' ∉ R), et Type 4 (combinaison d'entités et relations nouvelles).

La **distinction avec la KB Completion (KBC)** est fondamentale. La KBC infère des triplets *manquants mais plausibles* — des faits dérivables des patterns existants de K (ex. : si K contient (Obama, presidentOf, USA) et (Obama, bornIn, Hawaii), alors (Obama, citizenOf, USA) est inférable). La novelty detection identifie des faits *véritablement nouveaux* — un président nouvellement élu, une espèce découverte, une fusion d'entreprises. Kruit et al. (ISWC, 2019) montrent que les techniques d'interprétation de tables pour KG sont biaisées vers l'extraction de faits redondants déjà dans le KG.

**Comment distinguer incompletude et nouveauté genuine ?** Trois signaux : (1) les **scores KGE** — un triplet absent à score élevé est probablement un fait manquant (incompletude), un triplet vérifié à score faible est genuine novelty ; (2) les **signaux temporels** — un triplet impliquant un événement postérieur au cutoff de la KB est nouveau ; (3) la **détection d'entités NIL** — si s' ou o' n'existe pas du tout dans K.

### Détection d'entités nouvelles : du NIL linking à l'Entity Emergence

Le pipeline standard enchaîne NER → entity linking → détection NIL. Les entités qui échouent au linking sont des candidates nouvelles. Le programme **TAC-KBP** (2009–2017) évalue explicitement cette tâche : les systèmes doivent extraire les mentions, les lier à une KB de référence, et **clusteriser les mentions NIL** (entités absentes de la KB) à travers les documents. En 2014, 20 équipes ont soumis 75 runs. Le système ReFinED (Amazon, NAACL, 2022) effectue mention detection, entity typing fin et désambiguïsation en un seul forward pass, **60× plus rapide** que les modèles comparables.

Pour la détection d'émergence dans les flux de news, le framework Neon (2024) extrait les interactions d'entités émergentes via OpenIE basée sur LLM. T-E-BERT (2022) fusionne encodage temporel sinusoïdal et BERT enrichi d'entités pour la détection d'événements temporels.

### Détection de relations nouvelles : OpenIE et zero-shot RE

L'**Open Information Extraction** extrait des relations sans schéma prédéfini, ce qui la rend naturellement adaptée à la découverte de relations nouvelles. Le corpus **OPIEC** (Gashteovski et al., AKBC, 2019) — le plus grand corpus OIE avec **341 millions de triplets** extraits de Wikipedia via MinIE — montre que la majorité des faits OIE **ne se trouvent pas dans DBpedia/YAGO**, démontrant un fort potentiel de nouveauté.

| Génération | Systèmes | Approche | Précision relative |
|-----------|----------|----------|-------------------|
| 1ère (2007–2011) | TextRunner, ReVerb | Features shallow (POS, NP chunks) | Modérée |
| 2ème (2012–2016) | OLLIE, **ClausIE**, OpenIE4 | Linguistique profonde + syntaxe | Haute |
| 3ème (2018–2020) | RnnOIE, IMoJIE, **OpenIE6** | Architectures neurales/Transformer | Très haute |
| 4ème (2023+) | GPT-based, REBEL | LLM-based extraction | SOTA |

**ZS-BERT** (Chen & Li, NAACL, 2021) projette phrases et descriptions de relations dans un espace d'embedding partagé pour la prédiction de relations non vues, avec un gain de **≥13,54 % F1** sur FewRel et Wiki-ZSL. REBEL (Huguet Cabot & Navigli, EMNLP Findings, 2021) linéarise les triplets en séquences de tokens spéciaux et performe l'extraction end-to-end pour **200+** types de relations Wikidata, avec une extension multilingue mREBEL couvrant 17 langues.

### KG Embeddings comme signal de plausibilité

Les modèles KGE assignent un score φ(s, r, o) reflétant la plausibilité d'un triplet. Pour la novelty detection : **score élevé → fait manquant** (incompletude KB), **score faible + vérifié vrai → genuine novelty**.

| Modèle | Fonction de score | MRR (FB15k-237) | Hits@10 (FB15k-237) | MRR (WN18RR) | Hits@10 (WN18RR) |
|--------|------------------|-----------------|---------------------|--------------|------------------|
| TransE (NeurIPS 2013) | ‖h + r − t‖ | 0,294 | 0,465 | 0,226 | 0,501 |
| DistMult (ICLR 2015) | ⟨h, r, t⟩ | 0,241 | 0,419 | 0,430 | 0,490 |
| ComplEx (ICML 2016) | Re(⟨h, r, t̄⟩) dans ℂ | 0,247 | 0,428 | 0,440 | 0,510 |
| **RotatE** (ICLR 2019) | ‖h ∘ r − t‖ dans ℂ | **0,338** | **0,533** | **0,476** | **0,571** |

Pour les entités non vues à l'entraînement, les méthodes **inductives** sont nécessaires : GraIL (Teru et al., ICML, 2020) apprend à prédire à partir de sous-graphes englobants via GNN ; NodePiece (Galkin et al., ICLR, 2022) représente les entités comme hash de nœuds ancres ; INGRAM (Lee et al., ICML, 2023) est la première méthode pour l'inférence inductive sur **nouvelles entités ET nouvelles relations** ; ULTRA (Galkin et al., 2024) est un modèle fondation pour le raisonnement KG en zero-shot.

> **⚠️ Recommandation pratique — Pipeline KB novelty**
>
> Pipeline recommandé : Document → REBEL (extraction end-to-end de triplets) → ReFinED (entity linking vers Wikidata) → Pour les entités liées : lookup SPARQL dans Wikidata + scoring RotatE → Pour les entités NIL : flag novelty maximale → Score composite : `Novelty = w₁·KB_absent + w₂·(1 − φ_KGE_norm) + w₃·(1 − P_LLM) + w₄·is_NIL_entity`. Seuils recommandés : entité NIL → novelty = 1.0 ; triplet absent + φ_KGE < 0,1 → novelty > 0,8.

---

## 4. Quatre représentations de la KB et leurs implications pour la nouveauté

### 4.1 Knowledge graphs structurés : précision au prix de la couverture

Wikidata, le plus grand KG ouvert, contient environ **116 millions d'entités** et **1,65 milliard de statements** sémantiques (~16 milliards de triplets au total). Sa force pour la novelty detection est la **binarité du signal** : un fait est présent ou absent, sans ambiguïté. Les requêtes SPARQL permettent une vérification exacte, et les métadonnées temporelles (qualificateurs, références) autorisent une détection time-aware.

Les limites sont sévères : la **couverture est intrinsèquement incomplète** (un triplet absent peut être « inconnu » plutôt que « nouveau »), le schéma est rigide (les types d'entités ou de relations nouvelles exigent une modification de l'ontologie), et le moteur Blazegraph de Wikidata est « au-delà de ce pour quoi il a été conçu » (Lydia Pintscher, 2025). Le temps moyen entre les révisions d'entités est d'environ **70 jours** (analyse Wikidated 1.0), introduisant un décalage systématique avec les événements du monde réel.

### 4.2 Embeddings de documents : le problème « paraphrase vs. nouveauté »

Les bibliothèques ANN offrent des performances remarquables pour le retrieval à grande échelle : FAISS GPU atteint **~1,5 million QPS** sur Titan X, HNSWlib ~200K QPS single-core à 99 % recall, et FAISS avec Product Quantization compresse 1 milliard de vecteurs 128-dim dans **~20 Go** de RAM.

| Encodeur | Dim. | Throughput (CPU) | MTEB Retrieval (nDCG@10) |
|----------|------|-----------------|--------------------------|
| MiniLM-L6-v2 | 384 | 5 000–14 000 sent/s | ~45 |
| SBERT (all-mpnet-base-v2) | 768 | 1 000–3 000 sent/s | ~50 |
| BGE-large-en-v1.5 | 1024 | ~500 sent/s | ~55 |
| E5-mistral-7b-instruct | 4096 | ~100 sent/s | ~60 |

Pour le scoring de nouveauté dans l'espace d'embeddings, quatre méthodes dominent : le **seuillage cosine** (simple mais dépendant de la distribution), la **KDE** (non-paramétrique, +10 % AUROC sur des benchmarks IoT mais souffre de la malédiction de la dimensionnalité en 768+d), la **distance de Mahalanobis** (Lee et al., 2018 — tient compte des corrélations de features mais sensible aux hypothèses distributionnelles), et la **distance k-NN** (Sun et al., ICML, 2022 — non-paramétrique, compétitive ou supérieure à Mahalanobis).

**Limite fondamentale : les embeddings ne distinguent pas « connu mais paraphrasé » de « vraiment nouveau ».** « Paris est la capitale de la France » et « La capitale française, c'est Paris » auront des embeddings quasi-identiques. Deux textes sémantiquement similaires mais factuellement distincts sont indistinguables dans l'espace vectoriel seul. Cette limitation impose le recours à des systèmes hybrides combinant retrieval dense et lookup structuré.

### 4.3 LLM comme KB implicite : la perplexité comme signal de nouveauté

Les LLMs encodent des connaissances factuelles dans leurs poids. Le **LAMA probe** (Petroni et al., EMNLP, 2019) mesure cette capacité : BERT-large atteint **32,3 % P@1** sur T-REx (41 relations Wikidata), compétitif avec des systèmes d'extraction supervisés. Avec optimisation de prompts (Jiang et al., 2020), le score monte à **~39,6 %** en ensemble. Les modèles plus grands stockent davantage de faits (loi de scaling confirmée par le KaRR framework, NeurIPS, 2023). Le FACTS Benchmark (Google DeepMind, 2025) montre que Gemini 3 Pro atteint **72,1 %** sur SimpleQA Verified.

L'idée clé pour la novelty detection : **si un LLM assigne une faible probabilité (haute perplexité) à un contenu, celui-ci est potentiellement nouveau** par rapport aux connaissances du modèle. L'implémentation est directe : calculer les log-probabilités token par token, agréger en perplexité passage-level, et seuiller. Les travaux sur l'édition de connaissances (ROME, Meng et al., NeurIPS, 2022 ; MEMIT) révèlent que la « perplexingness » — la déviation d'un contenu contrefactuel par rapport aux patterns appris — corrèle fortement avec la genuine novelty. ROME localise les associations factuelles dans les projections MLP des couches intermédiaires, et le degré de « surprise » à ces couches spécifiques pourrait servir d'indicateur de nouveauté.

**Limites critiques :** le **cutoff temporel** fait que tout événement post-entraînement apparaît « nouveau » indépendamment de sa réelle nouveauté ; le **biais de popularité** rend les faits rares mais connus apparemment « nouveaux » (asymétrie head-to-tail bien documentée) ; et l'**opacité** empêche d'expliquer pourquoi un contenu est surprenant. La perplexité conflue novelty et atypie linguistique — un texte mal écrit aura aussi une haute perplexité.

### 4.4 Hybride KG + vecteurs + LLM : la convergence vers le GraphRAG

Les architectures hybrides récentes combinent les forces des trois représentations. **Microsoft GraphRAG** utilise un LLM pour extraire entités/relations → construit un KG → applique la détection de communautés Leiden → génère des résumés hiérarchiques. **LightRAG** (HKU, EMNLP, 2025) offre un retrieval dual-level (entités spécifiques + clusters de topics) avec un avantage décisif : mises à jour incrémentales sans reconstruction du graphe, **réduction de 99 % des tokens** vs. GraphRAG (sub-100 tokens vs. 610K), et un taux de victoire de **84,8 %** sur requêtes complexes.

| Système | Architecture | Feature clé | Performance |
|---------|-------------|-------------|-------------|
| GraphRAG (Microsoft) | LLM → KG → Leiden → résumés | Résumé communautaire | Benchmark ICLR 2026 |
| LightRAG (HKU) | Retrieval dual-level KG + dense | Mise à jour incrémentale, -99 % tokens | 84,8 % win rate |
| LazyGraphRAG (MSR, 2025) | Indexation paresseuse | Surpasse tous les comparatifs | 96 comparaisons, toutes significatives sauf une |
| RoG (Luo et al., 2024) | Planning-retrieval-reasoning | Chemins KG → LLM | 76,75 % accuracy WebQSP |
| KG-RAG (Nature, 2025) | DPR + GNN retrieval | Réduit hallucinations à 15 % | |
| HippoRAG2 | Mémoire hippocampale | Nœuds conceptuels + contextuels | Meilleur ROUGE-L médical (33,92 %) |

**Le scoring de nouveauté hybride** combine trois signaux : S_structural (absent du KG → signal fort), S_vectorial (distance d'embedding aux documents les plus proches), et S_perplexity (log-likelihood LLM). La fusion peut être linéaire pondérée, apprise (XGBoost sur features multi-signal), ou en **cascade** — l'approche recommandée en production où 95 %+ des documents sont filtrés au stade rapide (FAISS, ~1 ms/doc), 5 % passent au lookup KG (~10 ms/doc), et <1 % atteignent la vérification LLM (~500 ms–2 s/doc).

**Fragilité des systèmes KG-RAG :** l'accuracy de RoG chute de **76,75 % à 65,43 %** quand un seul chemin de raisonnement est perturbé. Tous les systèmes KG-RAG se dégradent avec seulement **5 % de triplets supprimés aléatoirement** (arXiv:2504.05163). Cette sensibilité impose des mécanismes de redondance dans le scoring de nouveauté.

> **⚠️ Recommandation pratique — Choix de la représentation KB**
>
> - **Volume < 1M docs, budget limité** : embeddings seuls (FAISS + sentence-transformer). Accepter la confusion paraphrase/nouveauté.
> - **Besoin d'interprétabilité** : KG structuré (Neo4j + Wikidata). Accepter la latence de mise à jour (~70 jours).
> - **Haute précision requise** : approche hybride en cascade (FAISS → KG → LLM). Coût 3–10× supérieur mais précision 88–95 %.
> - **Flux multilingue** : LightRAG + BGE-M3 (100+ langues). Mises à jour incrémentales sans reconstruction.

---

## 5. Few-shot et zero-shot : détecter des classes jamais vues

### Fondements théoriques : de l'EVT à l'énergie

**OpenMax** (Bendale & Boult, CVPR, 2016) remplace le SoftMax par une couche calibrée via la théorie des valeurs extrêmes (EVT). Pour chaque classe connue, un vecteur d'activation moyen (MAV) est calculé, puis une distribution de Weibull est ajustée sur la queue des distances au MAV. Au test, les α plus grandes activations sont pondérées par la CDF Weibull, et une pseudo-activation pour la classe « unknown » est créée. Sur ImageNet 2012 (80 000 images de test), OpenMax améliore le F-measure de **4,3 %** par rapport au SoftMax avec seuil optimal, et offre une garantie formelle de risque open space borné.

Le **score d'énergie** (Liu et al., NeurIPS, 2020) fournit une alternative théoriquement fondée : E(x;f) = −T·log Σ_k exp(f_k(x)/T). Contrairement au softmax, le score d'énergie est aligné avec la log-densité d'entrée sous la distribution de Gibbs. Sur CIFAR-10 avec WideResNet, il réduit le FPR@95TPR moyen de **18,03 %** par rapport à la confidence softmax. Avec fine-tuning par marge d'énergie, il surpasse même l'Outlier Exposure.

L'**apprentissage contrastif** amplifie la séparabilité ID/OOD. CSI (Tack et al., NeurIPS, 2020) contraste des instances « distributionally shifted » et atteint **94,3 % AUROC** en one-class sur CIFAR-10 (vs. 89,3 % pour RotNet). En NLP, SimCSE (Gao et al., EMNLP, 2021) produit des embeddings de phrases de haute qualité via contrastive learning, et le seuillage sur la distance cosine au centroïde de classe le plus proche fournit un détecteur OOD simple et efficace. KNNCL (Zhou et al., ACL, 2022) combine retrieval k-NN et contrastive learning pour la détection d'intents OOD.

### Méthodes CLIP et LLM pour le zero-shot

L'espace d'embedding joint de **CLIP** permet une détection OOD zero-shot par seuillage sur la similarité cosine maximale entre l'embedding d'entrée et les prompts textuels des classes connues. MCM (Ming et al., NeurIPS, 2022) utilise le softmax des similarités CLIP. CLIPN (Wang et al., ICCV, 2023) enseigne à CLIP à « dire non » via des prompts « no » apprenables, surpassant 7 méthodes par **≥2,34 % AUROC** et **≥11,64 % FPR95** sur ImageNet-1K. EOE (Cao et al., ICML, 2024) utilise un LLM pour « envisager » des noms de classes outlier potentielles — **aucune donnée OOD réelle nécessaire** — et atteint le SOTA sur OOD far, near et fine-grained.

Pour le NLP, Liu et al. (LREC-COLING, 2024) évaluent systématiquement LLaMA 7B–65B pour la détection OOD. Découverte clé : la simple **distance cosine** surpasse les autres détecteurs sur les LLMs grâce à leurs espaces d'embedding **isotropes** (contrairement à BERT, anisotrope). LLaMA-65B atteint **>95 % AUROC** en near-OOD (CLINC-Banking) avec les détecteurs Mahalanobis/Cosine, avec une amélioration du FAR95 d'au moins **30 %** par rapport au modèle 7B.

### Résultats chiffrés sur les benchmarks NLP

| Méthode | CLINC-150 Known F1 (75 %) | CLINC-150 Unknown F1 (75 %) | Venue |
|---------|--------------------------|----------------------------|-------|
| MSP (baseline) | ~77 | ~46 | Hendrycks 2017 |
| DOC | ~78 | ~48 | Shu et al., EMNLP 2017 |
| ADB | ~86 | ~61 | Zhang et al., AAAI 2021 |
| DA-ADB | ~87 | ~65 | Zhang et al., TASLP 2023 |
| KNNCL | ~85 | ~61 | Zhou et al., ACL 2022 |
| DETER | ~90 | ~70 | 2024 |
| **DROID** | **~91+** | **~72+** | 2025 |

Sur **Banking77**, DETER/DROID rapportent jusqu'à **+16 % Known F1** et **+24 % Unknown F1** par rapport aux baselines. Sur **20 Newsgroups** en far-OOD, LLaMA-65B zero-grad atteint **>99 % AUROC**.

Les **métriques standard** sont complémentaires : l'AUROC (seuil-indépendant, probabilité qu'un positif score plus haut qu'un négatif), le FPR@95TPR (le plus opérationnellement interprétable — « combien de fausses alarmes à 95 % de rappel ? »), l'AUPR (plus sensible que l'AUROC sous déséquilibre extrême), et le Macro-F1 avec classe « unknown » (capture simultanément détection et classification). Un AUROC élevé n'implique pas nécessairement un FPR@95 faible si les distributions de scores ont des queues lourdes.

> **⚠️ Recommandation pratique — Few-shot/zero-shot pour la veille**
>
> Pour un système de veille devant rejeter les « hors-sujet » : (1) En **zero-shot** : utiliser la distance cosine dans l'espace d'un LLM large (LLaMA-65B ou équivalent) — plus efficace que Mahalanobis grâce à l'isotropie. (2) En **few-shot** (5–10 exemples par catégorie) : fine-tuner un classifier avec perte contrastive (SimCSE + KNNCL) et ajouter la catégorie « Autre » avec seuil adaptatif (ADB). (3) En **production** : cascade — LLM zero-shot comme filtre rapide (rejeter les évidences hors-scope), puis classificateur fine-tuné pour les cas ambigus.

---

## 6. Architecture d'un pipeline de veille temps réel avec novelty detection

### Vue d'ensemble des huit étapes

Un pipeline de veille complet intègre les trois facettes de la novelty detection — FSD pour les événements, KB novelty pour les faits, et open-set detection pour les catégories — dans une architecture streaming unifiée.

```
Ingestion (Kafka) → Preprocessing → Embedding incrémental → FSD (FAISS)
    ↓                                                           ↓
Extraction IE (NER, RE) → Comparaison KB (Neo4j + RotatE) → Score multi-signal
    ↓                                                           ↓
Clustering incrémental → Interface d'exploration + alertes
```

**Étape 1 — Ingestion.** Apache Kafka sert de bus d'ingestion, chaque source (RSS, NewsAPI, GDELT, scraping) étant un producer distinct. Kafka absorbe des **millions de messages/seconde** par cluster (LinkedIn : 7 trillions/jour). Les messages sont sérialisés en Avro avec schema registry. GDELT couvre **250 000+ URLs/jour** en 152 langues ; NewsAPI couvre ~150 000 sources ; EventRegistry offre le clustering d'événements intégré.

**Étape 2 — Preprocessing.** Nettoyage HTML (trafilatura/newspaper3k), détection de langue, déduplication (MinHash/SimHash), puis embedding. MiniLM-L6-v2 offre le meilleur ratio débit/qualité : **5 000–14 000 phrases/seconde** sur CPU, 384 dimensions. Sur GPU A100, le speedup est de **10–25×**.

**Étape 3 — FSD via FAISS.** Chaque article entrant est encodé et requêté contre l'index FAISS pour les k plus proches voisins. Si max_cosine_sim < τ → candidat first story. Avec FAISS IVF-PQ sur 1M vecteurs 768-dim : **1 000–10 000 QPS** en CPU, **10 000–50 000 QPS** en GPU. Mémoire avec PQ : ~32 octets/vecteur, soit **~32 Mo pour 1M documents** ou **~3,2 Go pour 100M documents**.

**Étape 4 — Extraction IE.** NER via SpaCy (~10K docs/sec CPU) ou BERT-NER (200–500 docs/sec CPU, 2K–5K GPU). Extraction de relations via REBEL (200+ types Wikidata, end-to-end). Extraction d'événements via prompting structuré LLM.

**Étape 5 — Comparaison KB.** Lookup structuré Neo4j (temps de réponse millisecondes par traversée de graphe, indépendant de la taille totale grâce à l'adjacence sans index) + scoring KGE (RotatE) pour évaluer la plausibilité des triplets. Neo4j supporte **200+ milliards de nœuds** en mode distribué (Fabric).

**Étape 6 — Score multi-signal.** Fusion en cascade recommandée :
- **Stade 1 (filtre rapide, ~1 ms/doc)** : FSD score > τ₁ → candidat novel. Filtre ~95 % du flux.
- **Stade 2 (vérification KB, ~10 ms/doc)** : >30 % d'entités nouvelles → reste candidat.
- **Stade 3 (vérification LLM, ~500 ms–2 s/doc)** : Pour les ~1 % restants, le LLM évalue : « Cet article rapporte-t-il un événement genuinely nouveau ? »

**Étape 7 — Clustering incrémental.** K-means modifié en mode online : chaque article est comparé aux centroïdes existants ; si similarité > seuil → assignation + mise à jour du centroïde ; sinon → nouveau cluster (potentiel nouvel événement). Performance : <1 seconde par document. HDBSCAN sur GPU (RAPIDS cuML) clusterise **400 000 headlines en <2 secondes** sur NVIDIA RTX 8000 vs. 17 heures en CPU.

**Étape 8 — Interface.** Dashboard temps réel avec feed de stories classées par score de nouveauté, timeline de clusters, exploration par entité. Alertes webhook/Slack au-delà d'un seuil. Outils : Streamlit/Gradio pour le prototypage, Grafana pour le monitoring.

### Scalabilité et coûts

| Étape | Throughput CPU | Throughput GPU (A100) | Mémoire (1M docs) | Coût cloud/mois |
|-------|---------------|----------------------|-------------------|-----------------|
| Ingestion (Kafka) | Millions msg/s | N/A | ~10 Go | $200–500 |
| Embedding (MiniLM) | 14K sent/s | 50K+ sent/s | ~300 Mo (emb.) | CPU: $100, GPU: $500 |
| FAISS retrieval (IVF-PQ) | 10K QPS | 50K QPS | ~32 Mo (PQ) | Inclus |
| NER (SpaCy) | 10K docs/s | N/A | ~500 Mo | $100 |
| KG lookup (Neo4j) | ms/requête | N/A | ~5 Go | $200–500 |
| LLM vérification | 1–2 docs/s | 5–10 docs/s | 14 Go (7B) | $500–2 000 |
| **Total pipeline** | **~500 docs/s** | **~5 000 docs/s** | **~6 Go** | **$1 000–4 000** |

### Gestion de la dérive temporelle

La dérive temporelle est le **problème opérationnel #1** en veille continue. Quatre stratégies complémentaires sont nécessaires : (1) **Fenêtrage glissant** — maintenir uniquement les W derniers documents dans l'index FAISS, avec ADWIN (Bifet & Gavalda, 2007) pour ajuster dynamiquement W ; (2) **Compensation de décroissance** — appliquer le modèle de Qin et al. (ECIR, 2017) pour corriger la saturation d'espace ; (3) **Pruning d'index** — supprimer les documents de plus de T jours, réduisant la mémoire et prévenant la saturation ; (4) **DriftLens** (2024) — détection non supervisée de drift utilisant les distances de distributions de représentations deep modélisées comme Gaussiennes, en temps réel.

---

## 7. Synthèse comparative et arbre de décision

### Tableau comparatif global

| Critère | TF-IDF baseline | BERT + FAISS | LLM zero-shot | KG-based | **Hybride cascade** |
|---------|----------------|-------------|---------------|----------|---------------------|
| **Précision novelty** | 60–70 % | 75–85 % | 80–90 % | 85–90 % | **88–95 %** |
| **Rappel novelty** | 75–85 % | 80–90 % | 85–95 % | 65–75 % | **85–92 %** |
| **Scalabilité** | ★★★★★ | ★★★★ | ★★ | ★★★ | ★★★ |
| **Coût mensuel** | $50–200 | $200–1 000 | $2 000–10 000 | $500–2 000 | **$1 000–5 000** |
| **Interprétabilité** | ★★★★★ | ★★★ | ★★★★ | ★★★★★ | ★★★★ |
| **Adaptabilité temporelle** | ★★ | ★★★ | ★★★★ | ★★★★ | ★★★★ |
| **Latence/doc** | <1 ms | 5–50 ms | 500 ms–2 s | 10–100 ms | **10–2 000 ms** |
| **Multilinguisme** | ★★ | ★★★★ | ★★★★★ | ★★★ | ★★★★ |

Le rappel plus faible du KG-based (65–75 %) s'explique par le fait que les nouveaux topics sans entités connues échappent au graphe. Le coût élevé du LLM zero-shot reflète les appels API massifs sur de grands flux. L'approche hybride cascade tire parti du filtrage précoce pour réserver les opérations coûteuses aux cas ambigus.

### Arbre de décision pratique

- **Budget < 500 €/mois ET latence < 10 ms** → TF-IDF + cosine avec fenêtre glissante 30 jours. scikit-learn TfidfVectorizer. Résultat attendu : ~65 % précision, ~80 % rappel.
- **Budget 500–2 000 €/mois ET < 10K docs/jour** → BERT (MiniLM-L6-v2) + FAISS IVF-PQ, CPU suffisant. Ajouter SpaCy NER pour le tracking d'entités.
- **Budget 500–2 000 €/mois ET > 10K docs/jour** → Même stack mais GPU dédié pour l'embedding + FAISS GPU. Kafka + Flink pour l'ingestion.
- **Budget 2 000–5 000 €/mois ET précision critique** → Cascade hybride BERT + Neo4j KG + LLM. Stade 1 filtre 95 % des docs à ~1 ms, stade 3 vérifie <1 %.
- **Budget > 5 000 €/mois, échelle entreprise (> 100K docs/jour)** → Pipeline complet : Kafka + Flink, cluster multi-GPU, FAISS distribué ou Milvus/Qdrant, Neo4j cluster, LLM (GPT-4/Claude) pour vérification + résumé, LangChain orchestration, Grafana monitoring.

> **⚠️ Recommandation pratique — Démarrage rapide**
>
> **Phase 1 (semaine 1–2)** : Ingestion RSS + embedding MiniLM-L6-v2 + FAISS flat index + seuil cosine statique. Coût : ~0 € (machine locale). Baseline fonctionnelle pour évaluer les scores de similarité sur votre flux réel.
>
> **Phase 2 (semaine 3–4)** : Ajouter SpaCy NER + entity tracking dans un dictionnaire in-memory. Implémenter la compensation de décroissance temporelle. Passer à FAISS IVF-PQ si le corpus dépasse 100K docs.
>
> **Phase 3 (mois 2)** : Intégrer un KG léger (SQLite ou Neo4j Community) alimenté par REBEL. Ajouter le scoring KGE (RotatE pré-entraîné sur Wikidata) pour les triplets candidats.
>
> **Phase 4 (mois 3+)** : Ajouter la vérification LLM en stade 3 de la cascade. Implémenter le clustering incrémental pour le suivi de threads. Déployer l'interface de veille.

---

## Conclusion : vers un scoring de nouveauté véritablement multi-dimensionnel

La novelty detection pour la veille d'actualités n'est pas un problème unique mais une **composition de sous-problèmes** orthogonaux : la nouveauté événementielle (FSD — « cet événement a-t-il déjà été rapporté ? »), la nouveauté factuelle (KB — « ce fait existe-t-il dans notre base de connaissances ? »), et la nouveauté catégorielle (open-set — « ce contenu appartient-il à une catégorie connue ? »). Chaque dimension apporte un signal complémentaire que les systèmes hybrides en cascade exploitent efficacement.

Trois tendances structurent l'évolution du domaine. Premièrement, la **convergence GraphRAG** unifie KG structurés et retrieval dense dans des architectures qui maintiennent l'interprétabilité des graphes tout en bénéficiant de la couverture des embeddings — LightRAG réduit la consommation de tokens de 99 % par rapport à GraphRAG tout en améliorant la qualité. Deuxièmement, les **LLMs isotropes** (LLaMA, Mistral) rendent la simple distance cosine plus efficace pour l'OOD que des méthodes sophistiquées comme Mahalanobis, simplifiant considérablement le déploiement. Troisièmement, la **compensation de décroissance temporelle** des scores de nouveauté — un problème longtemps ignoré — s'avère critique en production : sans elle, tous les algorithmes FSD se dégradent inexorablement à mesure que l'index grossit.

Le défi non résolu reste la distinction entre **incompletude de la KB** et **genuine novelty**. Un triplet absent de Wikidata peut refléter soit un défaut de couverture (la KB ne sait pas), soit un fait réellement nouveau dans le monde. La combinaison score KGE + signal temporel + détection d'entités NIL offre la meilleure approximation actuelle, mais une solution formellement satisfaisante reste ouverte. Les futurs systèmes devront probablement intégrer des modèles temporels de la connaissance mondiale — des KB qui savent non seulement *ce qui est vrai*, mais *quand chaque fait a été appris pour la première fois*.