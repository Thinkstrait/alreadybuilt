# Limitations

## Of the catalog

- **Language models write and check the cards.** They can share the same mistakes. No person reviews the cards.
- **"Works" is a narrow check.** The application started and its first page, output or window was looked at. It was not used beyond that.
- **The selection is not neutral.** It has more small projects than GitHub as a whole, and none that needs Windows, special hardware or a private
  account to start.
- **The code is still a stranger's code.** Scans lower the risk and do not remove it.

## Of the benchmark

- **Language models write the requests and act as judges.** Tests that really run the applications reduce this bias but do not remove it.
- **The model may already know popular open source projects** from its training, which can help it in every condition.
- **Results apply only to the models and versions that were tested.**
- **Applications are built in one go.** Long-term maintenance is not measured.
- **External services and package versions change over time**, so a repetition can turn out differently.
- **Whole runs are too few to confirm a limit of 5% extra cost when nothing matches** ([calculation](RESEARCH.md#can-the-benchmark-confirm-its-hypotheses)). That
  cost is therefore measured from the logs, which covers only what AlreadyBuilt itself uses (D28 in [DECISIONS.md](DECISIONS.md)).
- **The agent holds a real credential.** Claude Code needs its token inside the run's container, so code that it downloads could read the token. The harness removes
  the token from saved output, but that does not stop code from sending it elsewhere.
- **A run stopped by the time limit may have no token count.** The harness interrupts the run so that Claude Code can still report its totals, and
  kills it after 30 more seconds. A killed run has no totals and is marked with
  `tokens_complete: false`. The analysis then adds up the requests in its log and estimates the output (D28).
