# Limitations

The limitations known in advance are in section 10.5 of the [specification](SPEC.md). Found since then:

- **The benchmark agent holds a real credential.** Claude Code needs its token inside the run's container, and the agent
  runs without permission prompts, so code that it downloads could read the token. The harness removes the token from
  saved output, but that does not stop code from sending it elsewhere. WP8 must limit this before the arms that
  download third-party code (B, C and D) run.
- **A run stopped by the time limit may have no token count.** The harness interrupts the run so that
  Claude Code can still report its totals, and kills it after 30 more seconds. A killed run has no totals and gets
  `tokens_complete: false`. The analysis then adds up the requests in its log and estimates the output (D28).
