# Retrieval quality test

Section 8 of the [specification](../docs/SPEC.md): does `search_apps` find a suitable application, and does it say so when there is none?
Results are in [docs/STATE.md](../docs/STATE.md). The definitions below were written before any request existed.

## Steps

| Step | Who | What |
| --- | --- | --- |
| `write` | Fable 5.2 | Writes 150 requests as 15 different people. It has no tools and its prompt does not mention the catalog, so it cannot know it |
| `query` | Opus 5.6 | Gets the skill and the tool definitions and returns the arguments for `search_apps`, as an agent would. It also translates |
| `pick`, `pool` | Sonnet 5.6, code | Candidates: the top 20 of the server without filters, of plain full-text search with the query and with the request, and up to 20 that the model names from a list of the whole catalog |
| `judge` | Opus 5.6 | Grades every candidate from 0 to 3, in random order and without knowing which method found it. Fable 5.2 grades 20% of the requests again |
| `score` | code | Calculates the metrics from the results of the real server code |

50 requests are for development and 100 for testing, assigned by chance before they were written. 45 are meant to be unusual (15 for development),
20 are in Turkish (7) and 30 require a technology (10). `data/` has everything the models answered.

**The test set runs once for each version of the search.** Nobody reads its requests or results one by one before the work is finished, and
`score --details` refuses to list them. Everything is tuned on the development set.

## Metrics

An application is *suitable* if its grade is 2 or 3. Whether a request has a match is decided by the grades, not by how it was meant.

| Metric | Definition | Threshold |
| --- | --- | --- |
| Recall@5 | Of the requests with a suitable application: at least one is among the up to five results | 0.85 |
| Relevance of the first result | Of the same requests: the first result is suitable. No result counts as wrong | 0.65 |
| Accuracy of "no match" | Of the requests without a suitable application: the answer is `no_good_match` | 0.80 |
| Average response | Characters of the answer / 2.7, the estimate of the validator | 700 tokens |

All use the first call with the agent's own filters. The report also has the share of right first results among all answers that show something, the
share of right decisions over all requests, the values with the one retry that the skill allows, and 95% bootstrap intervals over requests.

## Running it

Start the workflow "Retrieval test" on `main` with the branch that holds the data. A run that stopped at the plan limit continues when it is
started again. Tuning needs no model:

```
python3 pipeline/build_db.py --out catalog.db
node server/e2e/retrieval.mjs search catalog.db retrieval/data/dev/queries.json found.json
python3 retrieval/evaluate.py score --split dev --details
```

If a changed search shows an application that has no grade yet, `score` stops. Then run `pool`, save the data and start the workflow again.
