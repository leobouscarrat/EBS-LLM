# EBS-LLM — Spécification du projet

> Outil d'aide à la décision pour la veille sanitaire, inspiré de la thèse de doctorat sur le CESPA.
> Version : 0.2

---

## 1. Vision

Construire un pipeline automatisé de surveillance épidémiologique basé sur des sources ouvertes (presse spécialisée, sites officiels), qui :

1. **Collecte** des articles en plusieurs langues,
2. **Filtre** les articles pertinents pour la veille sanitaire (score d'intérêt),
3. **Évalue la nouveauté** de chaque article par rapport à une base de connaissance évolutive (score de nouveauté),
4. **Présente** les articles les plus intéressants et nouveaux à des experts via une interface dédiée (phase ultérieure).

L'outil cible en priorité des équipes d'experts en veille sanitaire de taille limitée, dont le problème principal est le **volume d'articles à traiter** quotidiennement.

---

## 2. Définitions clés

### 2.1 Pertinence (intérêt)

Un article est **pertinent** s'il traite d'événements décrivant l'absence, le risque d'apparition, la présence ou la circulation d'agents pathogènes ou de maladies, à un temps donné, pour une ou plusieurs populations et dans une zone définie.

### 2.2 Événement épidémiologique

Représenté par un tuple structuré :

| Champ | Description | MVP |
|---|---|---|
| `disease` | Maladie ou agent infectieux principal | ✅ |
| `disease_secondary` | Maladies/agents secondaires | ❌ |
| `location` | Lieu géographique (pays → sous-région via GeoNames) | ✅ |
| `date_start` | Date de début de l'événement | ✅ |
| `date_end` | Date de fin (si connue) | ❌ |
| `population` | Population impactée (humain / animal / végétal) | ✅ |
| `epi_status` | Situation épidémiologique (endémique / épidémique / sporadique) | ✅ |
| `case_count` | Nombre de cas | ❌ |
| `case_state` | État des cas (décès, malades…) | ❌ |

Les champs MVP sont suffisants pour la comparaison de nouveauté en V1.

### 2.3 Nouveauté

Un article est **nouveau** s'il décrit un événement épidémiologique dont la combinaison `(disease_id, country_code, epi_status)` n'existe pas encore dans la base de connaissance, **ou** dont le statut épidémiologique a changé par rapport à l'état connu.

**V1 : comparaison au niveau pays.** La question de la granularité sous-nationale (région, ville) est ouverte — voir §5.2.2 et §10.

**Règle temporelle** : un arc `(disease_id, country_code)` dans la KB expire après **6 mois** d'inactivité — une réapparition après cette période est considérée comme nouvelle. Ce paramètre est configurable.

**Phases épidémiologiques** (transitions = événements nouveaux) :
```
inexistant → endémique → épidémique montant → épidémique descendant → endémique → inexistant
```

### 2.4 Score combiné

Le score final servant au ranking est une **somme pondérée** favorisant la nouveauté :

```
score_final = α × score_novelty + (1 - α) × score_interest    (α > 0.5)
```

**Optimisation coût** : si `score_interest < seuil_min` (ex. 0.3), le document est rejeté sans calculer la nouveauté.

> ⚠️ Les valeurs des scores de nouveauté (§5.3) et la valeur de α sont provisoires et définies manuellement. Elles devront être calibrées empiriquement sur des données annotées. Voir checklist §10.

---

## 3. Architecture

> **Question ouverte** : l'architecture exacte (orchestration, communication entre blocs, containerisation) reste à affiner. La description ci-dessous représente le flux logique, pas l'implémentation finale.

### 3.1 Flux logique

```
[Sources]
    │  (fréquences différentes par source)
    ▼
[Scraper] ──► [Queue entrée] ──► [Document Store]
                                       │
                                       ▼
                              [Relevance Filter]  (LLM)
                                       │
                              score_interest ∈ [0,1]
                                       │
                          ┌────────────┴────────────┐
                    < seuil_min                ≥ seuil_min
                    (rejeté)                       │
                                                   ▼
                                        [FSD — Déduplication]  (FAISS cosine)
                                                   │
                                        doublon ?──┤
                                        (score=0)  │ non-doublon
                                                   ▼
                                        [Event Extractor]  (LLM)
                                                   │
                                        list[EpiEvent] bruts
                                        + vérification grounding
                                                   │
                                                   ▼
                                        [Disease Normalizer]
                                        (DB multilingue Orphanet/Wikidata)
                                                   │
                                        {disease_id, location, date,
                                         population, epi_status}
                                                   │
                                                   ▼
                                        [Novelty Scorer]
                                                   │  (KB lookup
                                                   │   + règles temporelles)
                                                   ▼
                                        score_novelty ∈ [0,1]
                                                   │
                                                   ▼
                                        [Knowledge Base] ◄── mise à jour
                                        [Document Store] ◄── scores finaux
```

### 3.2 Points d'architecture à décider

- **Orchestration** : queue légère (ex. SQLite-based) vs message broker (Redis, RabbitMQ) — à choisir selon le volume attendu
- **Containerisation** : Docker Compose est envisagé pour le déploiement VPS mais n'est pas une contrainte pour le développement local
- **Communication inter-blocs** : les documents doivent exister dans le Document Store *avant* d'être traités par les blocs suivants (pas de traitement en mémoire seule)
- **Fréquence par source** : chaque scraper a sa propre fréquence (ProMED publie plusieurs fois/jour, WHO DON moins fréquemment)

---

## 4. Sources de données

### 4.1 Sources d'articles (scraping)

| Source | Langue | Accès | Fréquence estimée | Priorité MVP |
|---|---|---|---|---|
| ProMED | EN | API REST — voir note ci-dessous | Plusieurs fois/jour | ✅ |
| WHO Disease Outbreak News | EN | Scraping HTML | Quotidien | ✅ |
| MedISys / EMM | 50+ langues | Flux RSS/XML public | Continu | 🔜 V2 |
| PADI-web | EN + 16 langues | API JSON | Quotidien | 🔜 V2 |
| CIDRAP News Scan | EN | Scraping HTML | Quotidien | 🔜 V2 |
| Outbreak News Today | EN | Scraping HTML | Quotidien | 🔜 V2 |

**Note ProMED API** : l'accès API est réservé aux plans entreprise/académique (tarif sur devis, pas de self-service). Il couvre uniquement les données depuis janvier 2025. L'alternative est le scraping HTML du site public ou les flux email. Un accès académique est à demander directement à ProMED (contact via isid.org). En attendant, WHO DON suffit pour démarrer.

### 4.2 Datasets publics pour évaluation

| Dataset | Tâche | Accès |
|---|---|---|
| PADI-web Corpus 2017 (CIRAD Dataverse) | Pertinence + NER | Public |
| PADI-web Fine-Grained 2022 | NER + classification phrases | Public |
| EventEpi IDB (Figshare) | Pertinence binaire | Public |
| Multilingual Epi Event LREC 2020 (Zenodo) | Pertinence + extraction | Public CC-BY |
| WHO DON eKG JRC 2025 | KG / extraction structurée | Public CC-BY |
| Spanish ProMED Corpus 2022 | NER + RE (espagnol) | Public |

---

## 5. Composants techniques

### 5.1 Filtrage de pertinence

**Approche** : LLM open source via Ollama (ex. Qwen2.5, Mistral) avec prompt structuré :
```json
{
  "score": 0.87,
  "relevant": true,
  "justification": "Article describes a dengue epidemic in Brazil..."
}
```

**Choix LLM open source** :
- Évite les coûts d'API en production
- Déploiement local / VPS, pas de dépendance externe
- Plusieurs modèles légers performants disponibles (Qwen2.5-7B, Mistral-7B…)
- **Fine-tuning possible** : les datasets publics (PADI-web, EventEpi) permettent de fine-tuner un modèle spécifiquement pour la tâche de pertinence EBS — à explorer en V2

**Évaluation** : precision/recall sur PADI-web Corpus 2017 et EventEpi IDB.

### 5.2 Extraction d'événements

L'extraction se déroule en deux sous-étapes : extraction LLM puis normalisation.

#### 5.2.1 Extraction LLM

**Approche** : LLM open source (même infrastructure qu'en 5.1) avec structured output (Pydantic). Un article peut décrire plusieurs événements épidémiologiques (ex. rapport multi-pays) — le modèle retourne une liste :

```python
class EpiEvent(BaseModel):
    disease: str = Field(
        description="Name of the infectious disease or pathogen as mentioned in the text."
    )
    location: str = Field(
        description="Affected geographic area (country, region or city). Use the most specific "
                    "level mentioned. If multiple locations, create one EpiEvent per location."
    )
    date_start: str = Field(
        description="Start date of the event in ISO 8601 format (YYYY-MM-DD). Use partial dates "
                    "(YYYY-MM) if only month is known. Use null if not mentioned."
    )
    population: Literal["human", "animal", "vegetal", "unknown"] = Field(
        description="Affected population type. Default to 'human' unless explicitly stated otherwise."
    )
    epi_status: Literal["endemic", "epidemic_rising", "epidemic_falling", "sporadic", "unknown"] = Field(
        description="Endemic=baseline circulation in the area; epidemic=outbreak above normal "
                    "threshold or declared outbreak; sporadic=isolated case(s). Use 'unknown' "
                    "only if the article is genuinely ambiguous."
    )

class ExtractionResult(BaseModel):
    events: list[EpiEvent]
```

**Contrainte de grounding** : après extraction, vérifier que chaque valeur `disease` et `location` est un span (quasi-)exact du texte source (fuzzy matching via `difflib` ou substring normalisé). Les valeurs hallucinées non présentes dans le texte sont rejetées ou marquées comme non fiables. Cette étape est critique — les LLMs paraphrasent systématiquement et inventent des entités plausibles non mentionnées.

#### 5.2.2 Normalisation des maladies

**V1 — Lookup dans Human Disease Ontology (DOID)** :

Les ressources de Bouscarrat et al. (LREC 2020) étaient envisagées initialement, mais nous avons opté pour **DOID** (`doid.obo`, OBO Foundry) qui offre une couverture directement accessible et plus large pour les maladies infectieuses. Chargement via `obonet`, cache local dans `data/doid.obo`.

Pipeline V1 :
1. Charger `doid.obo` (téléchargé depuis `purl.obolibrary.org/obo/doid.obo` si absent, ~30 MB)
2. Construire un dict `{label_lowercase: DOID_id}` incluant noms et synonymes + overrides manuels pour les noms WHO DON courants
3. Lookup exact ou substring → `disease_id` (DOID, ex. `"DOID:12205"`) + flag `normalized: bool`
4. Si aucun match : `disease_id = None`, `normalized = False`

La KB stocke `disease_id` quand disponible, `disease` brut sinon. La comparaison de nouveauté utilise `disease_id` en priorité.

Limites V1 identifiées par diagnostic (`scripts/check_doid_overrides.py`) :
- **Multilingue absent** : DOID et les overrides sont exclusivement en anglais ; noms en français/espagnol/arabe non résolus
- **Mauvais ID via substring** : `"nipah"` → DOID:0050192 (pas DOID:0050175), `"plague"` → DOID:3482, `"anthrax"` → DOID:0050059
- **Overrides redondants** : 23 noms trouvés en exact match par le lookup OBO (maintenus pour robustesse aux changements de version)
- **Seul introuvable** : `"h5n1"` — absent du fichier OBO, nécessite un override

**V2a — Multilingue via Wikidata P699** (implémenté, voir `docs/decisions/ADR-003-disease-normalisation-v2a.md`) :

Les datasets Hugging Face envisagés dans le ticket #14 (`euranova/orphanet_translation`, `euranova/wikidata_property_extraction`) **n'existent pas** : ce sont des dépôts GitHub de code (extracteurs SPARQL), sans données embarquées. La source retenue est donc **Wikidata directement**, via la propriété **P699 (Disease Ontology ID)**, interrogée sur le miroir QLever (`qlever.dev/api/wikidata`) : export complet par langue en < 1 s, sans clé d'API.

Pipeline V2a — résolution par ordre de priorité :
1. **Overrides manuels** (`_OVERRIDES`) — noms anglais *et* multilingues (fr/es/ar) pour les termes WHO DON ; corrigent les faux positifs du matching machine
2. **Index multilingue, même langue** — `{(nom_normalisé, langue): DOID}` construit depuis les labels P699 (en 10 827 / fr 6 392 / es 3 226 / ar 3 015), mis en cache dans `data/disease_multilingual.json`
3. **Index multilingue, toutes langues** — repli insensible à la langue détectée
4. **DOID OBO exact** — noms et synonymes anglais
5. **DOID OBO substring, classé** — égalité de longueur puis label le plus court ; le scan non classé de V1 renvoyait `"plague"` → *pneumonic plague* et `"nipah"` → *Nipah virus encephalitis* par simple effet d'ordre

La détection de langue est heuristique (script arabe, diacritiques, petit lexique), suffisante pour arbitrer entre langues. Si Wikidata est injoignable, l'index est vide et le normalizer continue sur OBO + overrides — aucun crash. Le script `scripts/check_doid_overrides.py` vérifie que chaque override résout vers son DOID attendu et que chaque DOID existe dans `doid.obo`.

**V2b — Similarité sémantique (approche embedding)** :

Encoder tous les labels de maladies avec un modèle médical (ex. BioLORD-2023) → index FAISS. Pour chaque nom de maladie extrait, récupérer le plus proche voisin dans l'espace d'embedding → `disease_id` canonique + `disease_sim ∈ [0, 1]`. Ce score de similarité sera intégré dans le calcul de nouveauté (§5.3). Supporte nativement le multilingue et les variantes orthographiques.

**Normalisation géographique** : `pycountry` (fuzzy search, pas d'API externe). **V1 : normalisation au niveau pays uniquement.** Un événement est identifié par `(disease_id, country_code)` dans la KB — toutes les régions d'un même pays sont regroupées sous le même nœud.

Limites V1 identifiées par diagnostic (`scripts/check_geo_normalizer.py`, 36 cas WHO DON réels) :
- **Multilingue** : noms français et espagnols non résolus (ex. `"Allemagne"`, `"États-Unis"` → None)
- **Villes** : résolution partielle — Kinshasa/Lagos/Nairobi/Dakar trouvés, Wuhan/Riyadh/Karachi non
- **Régions** : North Kivu, Équateur (province DRC), Hejaz non résolus
- **Bugs pycountry** : `"Republic of Korea"` → KP (Corée du Nord) ; `"Iran (Islamic Republic of)"` → None

**V2 — Normalisation géographique étendue** :
- `country-converter` (coco) pour les noms de pays multilingues (~2 MB, offline)
- `geonamescache` pour la résolution ville → pays (~5 MB, offline, ~5000 villes majeures)
- Table d'overrides manuelle pour les régions WHO DON fréquentes (North Kivu, provinces DRC, etc.)
- Correctif des bugs pycountry (noms ONU formels, parenthèses)

> **Questions ouvertes pour V2+ (granularité géographique)** :
> - Un événement dans une région non encore vue d'un pays connu est-il nouveau ? (ex. dengue en Île-de-France alors que dengue France est dans la KB)
> - Si on ne dispose que du pays, faut-il considérer que toutes ses sous-régions sont couvertes ?
> - À quel niveau normaliser par défaut (pays / état / ville) et comment gérer les articles qui mélangent plusieurs niveaux de précision ?
> - La hiérarchie GeoNames (continent → pays → région → ville) permettrait un scoring gradué : événement dans une sous-région inconnue d'un pays connu → score intermédiaire.

### 5.3 Base de connaissance (Knowledge Base)

**Structure** : graphe orienté

```
Nœuds : {disease_id (Orphanet/Wikidata QID ou nom brut), location_normalized, population}
Arêtes : {epi_status, date_first_seen, date_last_seen, article_count}
```

**Stockage MVP** : SQLite → Neo4j si passage à l'échelle.

**Déduplication / First Story Detection (FSD)** : avant le lookup KB, vérifier si l'article entrant est un doublon d'un article déjà traité. Approche V1 : index FAISS (MiniLM-L6-v2, 384d) sur les articles vus. Si `cosine_sim(article_entrant, plus_proche_voisin) > τ` (ex. τ = 0.85) → marquer comme "doublon probable", réduire le score de nouveauté sans lookup KB complet. Empêche les 10 articles couvrant le même événement d'être scorés comme 10 nouveautés indépendantes.

**Règles de nouveauté** *(valeurs provisoires — à calibrer, voir §10)* :

| Condition | Score nouveauté |
|---|---|
| Doublon probable (FSD cosine > τ) | 0.0 – 0.1 |
| `(disease_id, location)` absent de la KB | 1.0 |
| `(disease_id, location)` absent **mais** disease_sim > 0.8 avec un connu *(V2)* | 0.7 |
| `date_last_seen` > 6 mois | 0.9 |
| `epi_status` différent de l'état connu | 0.8 |
| Événement connu, statut identique | 0.0 – 0.3 |

> ⚠️ Limite connue de l'approche KB rule-based : rappel estimé à 65-75% (littérature). Les événements impliquant des maladies dont le nom extrait ne matche pas la DB sont traités comme inconnus (score 1.0) — comportement conservateur acceptable pour le MVP. La ligne "disease_sim" (V2) corrigera ce biais.

### 5.4 Stockage des documents

SQLite pour le MVP. Schema :

```sql
articles(id, url, source, title, content, lang, scraped_at,
         score_interest, score_novelty, score_final, processed_at)
events(id, article_id, disease, location, date_start,
       population, epi_status, extracted_at)
kb_edges(id, disease, location, population, epi_status,
         first_seen, last_seen, article_count)
```

---

## 6. Stack technique

| Composant | Choix | Justification |
|---|---|---|
| Gestionnaire de paquets | `uv` | Rapide, moderne, lockfile |
| LLM runtime | Ollama | Déploiement local open source |
| Modèle LLM | Qwen2.5-7B / Mistral-7B | Léger, performant, multilingue |
| Structured output | `instructor` + Pydantic | Fiable avec modèles open source |
| Scraping | `httpx` + `beautifulsoup4` + `playwright` (si JS) | Standard, flexible |
| Base de données | SQLite (MVP) → PostgreSQL | Simplicité locale |
| KB graphe | SQLite → Neo4j | Upgrade possible |
| Normalisation géo | GeoNames API | Gratuit, complet |
| Normalisation maladies | Wikidata (via Orphanet/DOID) | Multilingue, voir §8.3 |
| Déploiement | Docker Compose (VPS) | À affiner — voir §3.2 |
| Tests | `pytest` | Standard |

---

## 7. Périmètre MVP

### Dans le scope V1
- [x] Scraper WHO DON (HTML) — ProMED en attente d'accès API
- [x] Filtre de pertinence LLM open source
- [x] Extraction d'événements LLM (schéma minimal)
- [x] KB SQLite + règles de nouveauté
- [x] Système de queue simple entre les blocs
- [x] Output : fichier JSON/CSV des articles classés par score final
- [x] Interface web minimale d'affichage des résultats récents (lecture seule)

### Hors scope V1 (V2+)
- Amélioration du site web : filtres par maladie/pays, annotations expertes, alertes email, authentification
- Migration Flask/FastAPI pour un déploiement production (Streamlit limité en customisation)
- Scraper ProMED (accès API à obtenir)
- Sources additionnelles (MedISys, PADI-web, CIDRAP…)
- Pré-population de la KB avec données historiques
- Fine-tuning des LLMs sur datasets EBS
- Évaluation formelle sur datasets publics
- Déploiement VPS / Docker Compose finalisé

---

## 8. Questions ouvertes

1. **Accès ProMED** : contacter ISID (isid.org) pour un accès académique. Alternative court-terme : scraping HTML du site public.
2. **Valeur de α** (score combiné) : à définir empiriquement — démarrer avec α = 0.65 (nouveauté prioritaire).
3. **Normalisation maladies multilingue** : explorer l'approche Wikidata du papier Bouscarrat et al. LREC 2020 (`euranova/wikidata_property_extraction`) — couvre Orphanet + DOID en 9+ langues.
4. **Seuil de pertinence** (`seuil_min`) : à calibrer sur PADI-web Corpus + EventEpi avant mise en production.
5. **Architecture de queue** : SQLite-based (simple) vs Redis (plus robuste) — à décider selon le volume.
6. **Architecture Docker Compose** : à détailler — quels services, volumes, réseaux.

---

## 9. Prochaines étapes

1. ~~Valider le document de spec~~ ✅
2. ~~Mettre en place l'infrastructure de base (`uv`, structure du projet)~~ ✅
3. ~~Implémenter le scraper WHO DON~~ ✅
4. ~~Implémenter le filtre de pertinence (Ollama + Qwen)~~ ✅ — évaluation sur dataset public à faire (V2)
5. ~~Implémenter l'extraction d'événements~~ ✅
6. ~~Implémenter la KB et le scorer de nouveauté~~ ✅
7. ~~Intégrer la queue inter-blocs~~ ✅
8. ~~Interface web minimale (Streamlit, carte choroplèthe + tableau scores)~~ ✅
9. Calibrage §10 — nécessite d'abord des sources supplémentaires (ProMED, PADI-web…) pour un corpus représentatif
10. Définir l'architecture Docker Compose
11. *(Optionnel)* RAG local sur les papers de référence ✅ (research_tool MCP)

---

## 10. Checklist — points à calibrer

Ces éléments sont définis provisoirement et devront être revisités avec des données réelles. **Prérequis : corpus multi-sources** (ProMED, PADI-web, CIDRAP…) — 20 articles WHO DON sont insuffisants pour des seuils robustes.

- [ ] **Valeur de α** dans le score combiné (démarrer à 0.65)
- [ ] **Seuil de rejet** `seuil_min` pour le score d'intérêt (démarrer à 0.3)
- [ ] **Durée d'expiration KB** (6 mois par défaut, configurable par maladie/région)
- [ ] **Scores de nouveauté** par condition (tableau §5.3) — à valider sur données annotées
- [x] **Choix du modèle LLM** : `qwen2.5:3b` retenu pour MVP (rapide, pas de thinking mode, structured-output fiable). `qwen3.5:9b` incompatible avec l'API OpenAI-compat d'Ollama (thinking mode silencieux). À réévaluer avec accès à l'API native Ollama ou un modèle 7B sans thinking.
- [ ] **Langue de normalisation** dans la KB (anglais recommandé comme pivot)
- [ ] **Granularité géographique V2** : `country-converter` (multilingue) + `geonamescache` (villes) + overrides régions WHO DON fréquentes — voir §5.2.2 pour la liste des gaps identifiés. Les overrides manuels actuels ne sont pas scalables — la V2 doit s'en affranchir.
- [ ] **Prompt extraction V2** : reformuler la contrainte `location` pour gérer nativement les zones continentales résiduelles (`"Europe"`, `"Pacific"`) et les sous-régions non inférées (`"Jinka town, South Ethiopia Regional State, Ethiopia"`). Le prompt V1 a déjà amélioré le split multi-pays et l'inférence ville → pays mais reste limité sur qwen2.5:3b.
- [ ] **Format de la queue** inter-blocs (SQLite vs Redis)
- [ ] **Seuil FSD** τ pour la déduplication cosine (démarrer à 0.85, calibrer sur corpus réel)
- [ ] **Normalisation maladies multilingue V2a** : intégrer `euranova/orphanet_translation` + `euranova/wikidata_property_extraction` pour couvrir FR/ES/AR — vérifier couverture sur zoonoses et maladies tropicales négligées avant d'activer
- [ ] **Fine-tuning pertinence** : seuil bas selon littérature — 200 exemples annotés (PADI-web) suffisent pour surpasser le zero-shot ; pas besoin d'attendre un dataset complet
