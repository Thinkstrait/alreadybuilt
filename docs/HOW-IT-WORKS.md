# How it works

This page explains the design of AlreadyBuilt and how its effect will be measured. The reasons behind single choices are in
[DECISIONS.md](DECISIONS.md), related work is in [RESEARCH.md](RESEARCH.md), and known weaknesses are in [LIMITATIONS.md](LIMITATIONS.md).

## The idea

People often ask coding agents for applications that already exist as open source: booking systems, invoicing tools, habit trackers.
The agent usually writes them from scratch. AlreadyBuilt gives it a catalog of complete, working applications, so that it can copy the
closest one and build only the difference. If nothing fits, it should notice that quickly and build from scratch.

## What runs on your machine

A small MCP server with three tools, and a short skill that tells the agent when to look:

| Tool | What the agent gets |
| --- | --- |
| `search_apps` | Short cards of the best matches, or a clear `no_good_match` |
| `get_app` | Features, what is missing, data model, size and known issues of one application |
| `use_app` | A copy of the application at a fixed commit, with its license, an attribution file and the setup commands |

- Search is local. Your requests never leave your machine through this server, and there is no telemetry.
- The server never calls a language model and needs no account.
- `use_app` runs nothing. It stops if the code or license is not what the catalog expects, and leaves out files that would give your
  agent instructions, such as `CLAUDE.md`.
- The catalog updates itself from this repository. [server/README.md](../server/README.md) says how, and how to turn it off.

## How an application gets into the catalog

| Step | What happens |
| --- | --- |
| Find | Repositories are found through GitHub's official API, or [suggested by anyone](../CONTRIBUTING.md#suggest-an-app) and approved by a maintainer |
| Filter | Only complete applications with a permissive license (MIT, Apache-2.0, BSD or ISC), recent activity and a manageable size |
| License | The license files are scanned. The answer of the API alone is not trusted |
| Security | Scans for secrets, known vulnerabilities, malware and text that tries to instruct an agent |
| Run | The application is installed and started in an isolated container. Kinds that cannot start there, such as mobile applications, are only built |
| Describe | A language model writes the card from the code |
| Audit | A different model checks every statement against the code. What it cannot confirm is corrected or deleted |

No person writes or reviews the cards. Rejected repositories are listed with a reason in `catalog/rejected.jsonl`.
For a suggestion that fails the first checks, the reason is only in its issue.

### The catalog on 25 December 2026

105 applications in 60 categories and 23 main languages. 97 were started and checked, and 8 were only built.

How far can the cards be trusted? In a random sample of 30 cards, a model confirmed 99.8% of the statements. That is probably too kind. Two agents that searched
the code of 10 of these cards themselves confirmed 97.8% of all statements and 95.7% of the features. The errors they found were handled as
described in [DECISIONS.md](DECISIONS.md) (D23). A second sample, after the catalog had grown, reached 99.7% with the kinder method. All of these checks were made by language models.

"Works" means that the program started and its first page, output or window was checked. Nobody has used the applications for real work.

## How the effect is measured

**The main benchmark has not run yet.** Smaller, exploratory tests found [a saving only for a large application with a similar one in the catalog](../README.md#does-it-save-tokens).
This is a summary of the plan for the main one.
The [preregistration](../bench/PREREGISTRATION.md) has the exact hypotheses, rules and numbers, and the code that applies them. Values that are still open there
are filled in before the main test starts, and nothing changes after that.

### Question

Does a coding agent with this catalog deliver an application of the same quality with fewer tokens? By how much, when, and when does it do harm?
We expect a gain when a close match exists, and a small extra cost when none does.

### Comparison

The same requests go to the same agent under four conditions:

| Condition | What it shows |
| --- | --- |
| A. No tool | The baseline |
| B. With AlreadyBuilt | The effect of the real product. B against A is the main comparison |
| C. A suitable project is already in the folder | What could be reached with a perfect search |
| D. The agent is told to look on GitHub itself | Whether a catalog is needed at all. If B beats A but not D, it is not |

### Requests

They are written like those of real users, in many categories, some of them in Turkish. Their authors could not see the catalog. The set includes requests with
a close match, with a partial match, with a match that only looks right, and with none.

### Fair conditions

- Every run starts in a new container with the same model, version, tools and time limit. The order is random and the conditions are mixed.
- Every request is repeated, because the same request can cost twice as much the next time.
- A run that hits a limit counts as failed. Failed runs stay in the results. Only technical failures on our side are repeated, and
  every repetition is recorded.

### Quality and cost

- Fewer tokens alone is not a success. Hidden tests check whether each application does what was asked. They were written by separate agents and tried
  on correct and on broken applications first.
- As a second measure, language models score the applications without knowing the condition.
- Tokens are counted with those of subagents, both as a plain total and weighted by list price, because cached tokens are much cheaper. If the two disagree, both are reported.

### Analysis

Each request is compared with itself across conditions. Results come with 95% confidence intervals, for each kind of match separately. Someone who did not
develop the product recalculates the numbers from the raw data. If the interval includes "no effect", the result is "no difference could be shown", and a negative result
is published like a positive one.

### Independence

Whoever works on the catalog and the server does not see the requests and tests, and the other way round. The requests, tests and raw results are private until the main
test is done, because an agent that searches GitHub could find them. They will be published afterwards. The code that runs the
benchmark is in [bench/](../bench/README.md) already.
