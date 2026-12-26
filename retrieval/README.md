# Retrieval quality test

Does `search_apps` find a suitable application, and does it say so when there is none?
The metrics below were defined before any request existed.

## Results while the catalog grows

The same search, repeated on a larger catalog. The free requests are the same 100. The set by category grows with the categories that the catalog covers,
so its two columns are not the same requests.

| Test requests | 105 applications (2026-12-25) | 279 applications (2026-12-26) | Threshold |
| --- | --- | --- | --- |
| **Free** requests with a suitable application | 6 of 100 | **16 of 100** | |
| Recall@5 | 1 of 6 | **0.50** (0.25 to 0.75), missed | 0.85 |
| Relevance of the first result | 1 of 6 | **0.44** (0.19 to 0.69), missed | 0.65 |
| Accuracy of "no match" | 0.93, passed | **0.87** (0.80 to 0.94), passed | 0.80 |
| Average response | 41 tokens | 84 tokens, passed | 700 |
| **By category** requests with a suitable application | 24 of 70 | **86 of 184** | |
| Recall@5 | 0.75, missed | **0.65** (0.56 to 0.74), missed | 0.85 |
| Relevance of the first result | 0.75, passed | **0.57** (0.47 to 0.67), missed | 0.65 |
| Accuracy of "no match" | 0.57, missed | **0.63** (0.53 to 0.72), missed | 0.80 |
| Average response | 110 tokens | 176 tokens, passed | 700 |

- A larger catalog has something to offer more often, but still for only about one free request in six.
- The search did not keep up. It was tuned for 105 applications, and the first result by category no longer reaches its threshold. With the one retry that the skill
  allows, recall by category is 0.81 and "no match" falls to 0.43.
- Data: `data/results/test-d68431a.json`. The sections below describe the first run.

## First run (2026-12-25)

105 applications, search of commit `f11fa7e`. The test requests ran once, after the search was tuned on the development requests.

| Test requests | Free (100) | By category (70) | Threshold |
| --- | --- | --- | --- |
| Have a suitable application | 6 | 24 | |
| Recall@5 | 1 of 6 | **0.75** (0.58 to 0.92), missed | 0.85 |
| Relevance of the first result | 1 of 6 | **0.75** (0.58 to 0.92), passed | 0.65 |
| Accuracy of "no match" | **0.93** (0.86 to 0.98), passed | **0.57** (0.44 to 0.72), missed | 0.80 |
| Average response | 41 tokens, passed | 110 tokens, passed | 700 |

In brackets: 95% interval over the requests. The free set also misses the first two thresholds, but six requests are too few to say how far.

**How often AlreadyBuilt has something to offer: rarely.** Of all 150 free requests, 7 have a suitable application (grade 2), none has one with grade 3, and 113
have only a related one (grade 1), which the judge thinks is no better than starting from nothing. A second, milder judge found more, see below. For 30 nothing is related. Even for a
typical request in a category and kind of program that the catalog covers, only 35 of 105 have a suitable application.

**Why two thresholds were missed**

- *Recall:* in all 11 misses the search showed nothing. It never showed only wrong applications when a suitable one existed. The second query that the skill
  allows finds all 6 that were missed in the set by category, and none of the 5 in the free set. The share of "no match" then falls to 0.48 and 0.87.
- *No match:* of the 27 answers that should have been `no_good_match`, 23 show a related application (grade 1): often the right topic with too few
  functions, but also another purpose or kind of program. Only 4 show nothing but unrelated ones. A query of a few words does not say which functions are
  needed, so the search cannot see this. The agent has to notice it in `get_app`. Whether it does is not measured here. This miss was expected: after
  tuning, the share was 11 of 24 (0.46) on the development requests of this set.

The search was not changed after the test. D30 in [docs/DECISIONS.md](../docs/DECISIONS.md) has the reasons.

**How far the judges agree.** Two models gave the same grade to 96% of the 1,036 candidates that both saw, and never differed by more than one. But
most candidates are clearly unsuitable. Of the ten that at least one judge called suitable in the test requests, both did so for only three, and in every such
disagreement the second judge was the milder one. Among the 30 free requests that both judged (development and test), the first judge finds a suitable application for 1
and the second for 5. The share of 7 in 150 is therefore the strict reading, and a milder judge would find several times as many.

**Other limits.** All requests, queries and grades come from language models, not from users. The 15 kinds of people were chosen by hand, so the mix of requests is not real
demand. About 32 of the 105 applications were graded for each request, and the others count as unsuitable.

**What would help more requests**

- *Other kinds of applications.* For 110 of the 150 free requests the agent searched for a web application, but only 41 of the 105 applications are one, and 33 are command line programs.
  Many requests are about running a small organization: shifts, bookings, orders, stock, records with due dates.
- *Larger ones, perhaps.* This is a weak hint, because size is not completeness. Compared with requests of their own category and kind, applications with less than 50,000
  tokens of source code were suitable in 14% of cases (9 of 63), larger ones in 29% (28 of 96). Web applications and command line programs alone point the same way.
- *More of the same alone* helps less. In this small sample, categories with several applications did not have a suitable one more often than categories with one.

The test used about 7.5 million tokens from a subscription, $45 at list price.

## Steps

| Step | Who | What |
| --- | --- | --- |
| `write` | Fable 5.2 | Writes the requests. It has no tools and sees no application, only what "Two sets of requests" says |
| `query` | Opus 5.6 | Gets the skill and the tool definitions and returns the arguments for `search_apps`, as an agent would. It also translates |
| `pick`, `pool` | Sonnet 5.6, code | Candidates: the top 20 of the server without filters, of plain full-text search with the query and with the request, and up to 20 that the model names from a list of the whole catalog |
| `judge` | Opus 5.6 | Grades every candidate from 0 to 3, in random order and without knowing which method found it. Fable 5.2 grades 20% of the requests again |
| `score` | code | Calculates the metrics from the results of the real server code |

## Two sets of requests

| Set | Development | Test | Written from | Answers |
| --- | --- | --- | --- | --- |
| Free | 50 | 100 | 15 kinds of people. Nothing about the catalog | How often AlreadyBuilt has something to offer, and whether it says no otherwise |
| By category | 35 | 70 | For each application in the catalog, its category and kind of program. Nothing else about it | Whether the search finds what is there |

**The second set was added after the first result**, before any test request had been graded: only 1 of the 50 free development requests had a suitable
application, which is too few to measure the search. Because it is written from categories that the catalog covers, it says nothing about how often
AlreadyBuilt helps. Its requests are also shorter. The numbers of the two sets are never pooled.

Of the free requests, 45 are meant to be unusual (15 for development), 20 are in Turkish (7) and 30 require a technology (10). In both sets chance decided
what is for testing, before the requests were written. `data/` has everything the models answered.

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
