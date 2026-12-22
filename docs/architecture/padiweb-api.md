# PADI-web API — quirks worth knowing

Field notes from building `src/ebs_llm/scraper/padiweb.py` (issue #16). These are behaviours we
observed live that are **not** in PADI-web's documentation and that a naive client gets wrong.

## Endpoint

```
GET https://padi-web.cirad.fr/en/articles/api/?per_page=100&ordering=-published_at&page=1
```

Public, no authentication, no API key. A plain User-Agent is enough. The listing is 155k+
articles; the server **caps `per_page` at 100** regardless of the value requested.

Beware: the language-less path `/articles/api/` returns a **302** with an empty body. The `/en/`
(or `/fr/`) prefix is required.

## Pagination: use `page=`, not `skip=`

`skip=` is silently ignored. Both of these return an identical first page:

```
?per_page=5&ordering=-published_at&skip=0   → ids: JYK79NO3Z4, Y8DYL0TR70, ...
?per_page=5&ordering=-published_at&skip=5   → ids: JYK79NO3Z4, Y8DYL0TR70, ...   ← same
```

`page=` is the working offset (`page=2` returns different ids). A skip-based loop re-reads page 1
forever. The response's `next` field is a reliable "more pages exist" signal and should be the
only stop condition besides an empty `results` array — a short page does **not** mean the end.

## Text fields: `source_text` is the one to use

| Field | Content | Usable for extraction? |
|---|---|---|
| `source_text` | full article body in the **original language** (5.7k chars observed) | ✅ |
| `source_title` | title in the original language | ✅ |
| `text` | truncated snippet, ~250 chars, always `...`-terminated | ❌ |
| `processed_text` | null in every listing page observed | ❌ |
| `lang` | translation language (`EN` for the `/en/` listing) | — |
| `source_lang` | original document language (`FR`, `DE`, `ZH-CN`, …) | ✅ use as `Article.lang` |

**`source_text` is null for roughly half the rows.** Those articles can only fall back to the
250-char `text` snippet, which is too short to carry an event reliably. This is an upstream data
limitation, not a client bug — when scoring quality on PADI-web, segment results by whether
`source_text` was present.

`source_lang` is also frequently null; fall back to `lang`, then to `en`.

## Endpoints that do not give us article text

| Endpoint | Result |
|---|---|
| `/en/articles/api/{id}/` | 200, but only `extracted_information` — no body |
| `/en/articles/api/export/{csv,json}/{type}/` | **403** `{"error": "You are not authorized to export the requested data."}` |
| `/en/articles/feed/` | 200 `application/rss+xml`, but `<description>` holds a Google-News link blob, not article text |

The RSS-looking feed is therefore not a substitute for the JSON listing.

## Why PADI-web and not MedISys/EMM

The original issue #16 targeted MedISys/EMM. `emm.newsbrief.eu` returns 403,
`medisys.newsbrief.eu` redirects to the dashboard, and the EU states EMM Newsbrief was
discontinued permanently with MedISys phased out 15/09/2026. The replacement dashboard's
`/api/alerts` exposes only per-(country, disease) aggregate counts — `current`, `average`,
`growth`, `level` — with no url, title, or body, so it cannot feed `Article`.
