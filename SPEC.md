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

Un article est **nouveau** s'il décrit un événement épidémiologique dont la combinaison `(disease, location, epi_status)` n'existe pas encore dans la base de connaissance, **ou** dont le statut épidémiologique a changé par rapport à l'état connu.

**Règle temporelle** : un arc `(disease, location)` dans la KB expire après **6 mois** d'inactivité — une réapparition après cette période est considérée comme nouvelle. Ce paramètre est configurable.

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
                                        [Event Extractor]  (LLM)
                                                   │
                                        {disease, location, date,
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

**Approche** : LLM open source (même infrastructure qu'en 5.1) avec structured output (Pydantic) :
```python
class EpiEvent(BaseModel):
    disease: str
    location: str          # normalisé vers GeoNames
    date_start: str        # ISO 8601
    population: Literal["human", "animal", "vegetal", "unknown"]
    epi_status: Literal["endemic", "epidemic", "sporadic", "unknown"]
```

**Normalisation des maladies** : utiliser Wikidata comme pivot multilingue (approche du papier "Multilingual enrichment of disease biomedical ontologies", Bouscarrat et al., LREC 2020 — voir §8.3). Les ressources publiées (`euranova/orphanet_translation`, `euranova/wikidata_property_extraction`) sont réutilisables.

**Normalisation géographique** : GeoNames (API gratuite).

### 5.3 Base de connaissance (Knowledge Base)

**Structure** : graphe orienté

```
Nœuds : {disease_normalized, location_normalized, population}
Arêtes : {epi_status, date_first_seen, date_last_seen, article_count}
```

**Stockage MVP** : SQLite → Neo4j si passage à l'échelle.

**Règles de nouveauté** *(valeurs provisoires — à calibrer, voir §10)* :

| Condition | Score nouveauté |
|---|---|
| `(disease, location)` absent de la KB | 1.0 |
| `date_last_seen` > 6 mois | 0.9 |
| `epi_status` différent de l'état connu | 0.8 |
| Événement connu, statut identique | 0.0 – 0.3 |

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
- [ ] Scraper WHO DON (HTML) — ProMED en attente d'accès API
- [ ] Filtre de pertinence LLM open source
- [ ] Extraction d'événements LLM (schéma minimal)
- [ ] KB SQLite + règles de nouveauté
- [ ] Système de queue simple entre les blocs
- [ ] Output : fichier JSON/CSV des articles classés par score final

### Hors scope V1 (V2+)
- Interface utilisateur web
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
7. Définir l'architecture Docker Compose
8. *(Optionnel)* RAG local sur les papers de référence ✅ (research_tool MCP)

---

## 10. Checklist — points à calibrer

Ces éléments sont définis provisoirement et devront être revisités avec des données réelles :

- [ ] **Valeur de α** dans le score combiné (démarrer à 0.65)
- [ ] **Seuil de rejet** `seuil_min` pour le score d'intérêt (démarrer à 0.3)
- [ ] **Durée d'expiration KB** (6 mois par défaut, configurable par maladie/région)
- [ ] **Scores de nouveauté** par condition (tableau §5.3) — à valider sur données annotées
- [x] **Choix du modèle LLM** : `qwen2.5:3b` retenu pour MVP (rapide, pas de thinking mode, structured-output fiable). `qwen3.5:9b` incompatible avec l'API OpenAI-compat d'Ollama (thinking mode silencieux). À réévaluer avec accès à l'API native Ollama ou un modèle 7B sans thinking.
- [ ] **Langue de normalisation** dans la KB (anglais recommandé comme pivot)
- [ ] **Format de la queue** inter-blocs (SQLite vs Redis)
