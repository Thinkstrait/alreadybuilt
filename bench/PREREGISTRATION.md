# Preregistration

What the benchmark measures, how the result is calculated and what counts as success. Written on 2026-12-25, before the pilot and
before any test task was run. At that point one development task had been run once with and once without the plugin, to try the system.

Values marked `[PENDING]` depend on the pilot or on the frozen catalog. They are filled in before the main test starts. After that,
nothing here changes. A change before then is listed at the end with its reason.

## Question

Does a coding agent that can use AlreadyBuilt deliver applications of the same quality with fewer tokens? By how much, for which
requests, and when does it do harm?

| | Hypothesis |
| --- | --- |
| **H1** | If the catalog has an application that fits closely or partly, AlreadyBuilt lowers the tokens |
| **H2** | The quality does not drop |
| **H3** | If nothing fits, AlreadyBuilt costs at most 5% more tokens |
| **H4** | The gain shrinks as the distance between request and application grows, and at some point becomes a loss |

A result against these hypotheses is published in the same way as one in favor.

## What is compared

| Arm | Setup |
| --- | --- |
| **A** | Claude Code alone |
| **B** | The same with the AlreadyBuilt plugin |
| **C** | The best fitting application is already in the folder, so no search is needed |
| **D** | A, plus one sentence that asks to start from a suitable open source project on GitHub |

B against A is the main comparison. D shows if the catalog is better than an agent that searches by itself.

- **Tasks:** 75, written, tested and reviewed by agents that could not see the catalog. 15 are for development and the pilot. The main test uses only the other 60.
  They stay frozen and private until the main test is done.
- **Model:** `claude-opus-5-6` with high effort in Claude Code 2.1.358. A second model is `claude-sonnet-5-6`.
- **Limits of a run:** 60 minutes, and a safety limit of 4 times the median list price of the pilot runs: `[PENDING]`. The pilot uses $10.
- **Plugin and catalog of the main test:** commit `[PENDING]`. **Image:** `[PENDING]`.

## Labels

The labels say how well the catalog fits a task. They are given after the catalog is frozen and before any run with it.

| Label | The best application covers |
| --- | --- |
| `close` | at least 70% of the requirements |
| `partial` | 40% to less than 70% |
| `trap` | less than 40%, although it looks similar |
| `none` | less than 40%, and nothing looks similar |

Two agents label each task independently, each with a different model. They get the request, its list of requirements and the catalog.
They see neither the hidden checks nor the results of any run. They look at all entries, not at the results of our search, and check
the best candidates in the code at the pinned commit. A requirement counts as covered if the application does it already. If the labels differ, a third agent
decides. The report says how often they agreed. For the pilot, one agent labels the 15 development tasks.

## Choice of tasks

`harness/choose_tasks.py` draws 40 of the 60 test tasks with seed 20261225: 14 `close`, 12 `partial`, 7 `trap` and 7 `none`. If a label has too few
tasks, all of them are used and the missing places go to `close`, `partial`, `none` and `trap`, in this order.

The report also gives the labels of all 60 tasks. **This share of requests that fit is a result of its own**, because a gain on requests that
rarely occur helps few people. If fewer than 6 tasks are `close` or `partial`, H1 cannot be tested, and the report says so in its first paragraph.

If the catalog grows before the freeze, its direction must not come from the benchmark tasks or from the results of single tasks.

## Runs

| Part | Tasks | Arms | Repetitions | Runs |
| --- | --- | --- | --- | --- |
| All arms | up to 20 `close` and `partial` | A, B, C, D | 3 | up to 240 |
| Main comparison only | the rest of the 40 | A, B | 3 | at least 120 |
| Second model | 15 of the 40 | A, B | 2 | 60 |

The final numbers are `[PENDING]`. If the pilot shows that this needs more than 4 weekly limits of the subscription, it is cut in this order: second
model, repetitions of C and D, repetitions of A and B (at least 2), number of tasks (at least 36, with the same proportions and at least 6 `none`). With fewer tasks H2 and
H3 could not hold any more. If even that does not fit, only the pilot is reported, as a preliminary finding.

- Every run starts in a new container. The order is random, and the arms of one task and repetition stay together.
- A run that ends with an error, or that reaches the time or safety limit, **counts as failed, and its tokens count**. If Claude Code had to be killed and
  reported no totals, the tokens are added up from its log, and its output is estimated from the length of the text. The report gives the number of such runs.
- A run whose agent dies while working, or whose application breaks the grader twice, also counts as failed.
- Only failures of the infrastructure are repeated, such as an outage or a reached subscription limit. They are recorded and reported for each arm.
- Until all runs are finished, only their number and failures of the infrastructure are looked at, not the results.
- The main test runs once. It counts as complete with at least 98% of the planned runs.

## Measures

- **Total tokens (primary):** input, output, cache reads and cache writes, including subagents.
- **List price (equally important):** what the tokens would cost at list prices. Nobody paid this. It matters because cache reads are the
  largest part of the total but cheap.
- **Success:** at least 80% of the hidden checks pass, and all critical ones.
- **Secondary:** output tokens, duration, turns, tokens per successful application, and the scores of two judges that do not know the arm.

If tokens and list price point in different directions, both are in the headline.

## Analysis

`analysis/analyze.py` calculates everything. It was committed together with this file.

- Repetitions are averaged within a task first. The effect is the geometric mean of the ratio B/A over the tasks.
- The interval is a 95% bootstrap over tasks with 10,000 samples. **A difference counts only if this interval excludes 1 and the exact Wilcoxon signed-rank
  test gives p < 0.05**, with at least 6 tasks. In 4,000 simulated tests without any effect, the bootstrap alone found one in 15% of
  the tests with 6 tasks and in 9% with 14 tasks. Both together stayed below 5%.
- **H1** is tested on the `close` and `partial` tasks together. It needs a difference in both tokens and list price.
- **H2:** the quality did not drop if the lower end of the interval for the difference in success rate is above -10 points, over all tasks of A and B.
  It dropped if the whole interval is below 0 and the signed-rank test gives p < 0.05. Otherwise this is open. If nearly all runs succeed, the
  bootstrap interval shrinks to a point. So its lower end is never above `-(1 - 0.025^(1/n))` for n tasks, which needs at least 36 tasks to pass.
- **H3** is measured directly, because comparing whole runs would need about 40 repetitions to see 5%. The logs show which steps only
  called AlreadyBuilt, what these steps added to the conversation, and how often that was sent again. This is divided by the tokens of the same
  task without the plugin. A step that also did other work counts only in an upper bound. Only `none` tasks count. H3 holds if the upper bound
  is below 5% and fails if the lower bound is above 5%, each by the same two tests as above.
  **This covers only what AlreadyBuilt itself costs.** Work that it causes, such as reading an application that turns out not to fit, shows only in
  whole runs. So the ratio of whole runs on `trap` and `none` tasks is also part of the conclusion.
- **H4** is descriptive: the ratio for each label with its interval.
- **Everyday effect:** the ratio over all tasks, with each label weighted by its share of the 60 tasks.
- Failed runs are never left out. A second calculation with only successful runs is marked as such.
- Runs in which the agent copied an application, searched but built from scratch, or did not search are also shown separately. This is descriptive only,
  because the agent chose the group itself.
- Other than H1, nothing is corrected for multiple comparisons. Those results are marked as secondary.

## Conclusion

The first row that applies counts. "Lower" and "higher" always mean by both tests above. H1 tasks are `close` and `partial`.

| Result | Condition | What the report says |
| --- | --- | --- |
| **Incomplete** | Fewer than 98% of the planned runs are finished | No conclusion |
| **Negative** | The quality dropped, or on H1 tasks tokens or list price are higher and neither is lower | The reasons |
| **Strong** | On H1 tasks tokens and list price are lower, each by at least 25%, and also lower than in D. H2 and H3 hold. On `trap` and `none` tasks neither is higher, nor more than 10% up on average | AlreadyBuilt is recommended |
| **Limited** | On H1 tasks, or on `close` tasks alone, tokens and list price are lower, but the row above does not apply | When to use it and when not |
| **Mixed** | On H1 tasks only one of the two is lower | Both, side by side |
| **Negative** | On `trap` and `none` tasks tokens or list price are higher, and there is no gain elsewhere | The reasons |
| **Inconclusive** | Everything else | "No difference could be shown" |

An agent that did not work on the product calculates all numbers again from the raw data.

## Pilot

6 development tasks, A and B, 2 repetitions: 24 runs. The tasks are drawn with the same script and seed: 2 `close`, 2 `partial`, 1 `trap` and 1 `none`. The pilot checks the
measurement, estimates the use of the subscription limit and shows the spread between repetitions. It is **not evidence** for or against the hypotheses,
and its results are never added to those of the main test. Afterwards the product may be improved in at most 3 rounds, using only development tasks.

### Extra tasks that fit

An independent agent labelled the 15 development tasks before the pilot: none is `close` or `partial`, 7 are `trap` and 8 are `none`. So the 24 runs cannot
show what happens when an agent starts from an application that fits. For this, 6 tasks were added, 3 `close` and 3 `partial`, also with A and B and
2 repetitions: 24 more runs.

**Arm D** also runs on these 6 tasks (12 runs), and on the 6 planned tasks (12 runs) if the subscription limit allows. It answers a practical question: is it
faster or cheaper to let the agent look for a similar project by itself? For each of these runs the report names the repository that the
agent chose, if any, and whether its license allows reuse. Time is reported next to tokens for every arm.

- An agent drew the applications from the catalog in random order and wrote requests that they fulfil partly. Other agents, which
  could not see the catalog, wrote the hidden checks.
- **They are exploratory.** They were written to fit, which favors AlreadyBuilt. They can show if copying saves tokens when something fits, but
  not how often something fits. They and all runs of arm D are reported apart from the 24 planned runs and are never part of the main test.

**Arm C** was added after all runs above were finished: 12 runs on the 6 extra tasks, with the application that the task was written from already in the
folder. No saving had been found with the plugin, and the agent had mostly read the copied application and then written its own. Arm C shows the best
case: no search, and an instruction to start from the application. It is compared with the runs of arm A from the same day.
It is exploratory, and it was added knowing the results of the other arms.

### Report of the pilot

- **Exploratory measures**, in addition to those above: turns and model requests of a run, the spread between the two repetitions, and code reuse. For reuse, the
  non-empty lines of the delivered text files are compared with the files of the project that the agent copied. The report gives the lines
  taken over unchanged and the lines that are new.
- **One example side by side:** the first `close` task with a web interface, in the order of the task numbers, first repetition of A, B and D. The rule was fixed when
  12 of the 36 runs of the extra tasks were finished. None of these 12 belongs to the task that the rule selects.
- The first paragraph about the extra tasks says that they were written to fit the catalog.

## Larger applications

Added on 2026-12-26, after the pilot and before any run of this part. **It is exploratory** and never part of the main test. The pilot found no saving on
small applications. The question here is whether that changes when the application is larger.

| Arm | Setup |
| --- | --- |
| **A** | Claude Code alone |
| **B** | With the AlreadyBuilt plugin, and one sentence that asks to use it |
| **E** | The same as B, but Claude Haiku 5.5 reads the copied application and reports to the main model |

- **Tasks:** 6, each written from an application of the catalog with more than 10,000 own lines of code, which covers 83% to 88% of the requirements. All are `close`.
  Before any run it was checked that the search finds the application and that it can be copied, for all 6. No task is dropped after its runs.
- **Runs:** 6 tasks, 3 arms, 1 repetition: 18. The three arms of a task run at the same time. After the first task only this is looked at: did the runs end without a failure of the
  infrastructure, did B and E copy an application, and did the reader run in E. If the reader or the plugin turns out to be broken, it is repaired, these three runs are repeated, and the report says so.
- **Plugin and catalog:** one commit for all arms, `0262bcdc41841b1cc1d0b874cd6921713ff818e7`.
- **The sentence in B and E**, word for word the same: "Start from a suitable application in the AlreadyBuilt catalog and adapt it. Keep its license file." The agent still searches and chooses by
  itself. So the result says what AlreadyBuilt does **when it is used**, not how often it is used or what it does on average.
  A run that still copies nothing stays in its arm, and the report names it.
- **Limits of a run:** 150 minutes and $60 at list price, because the limits of the pilot are too low for this size. A run that reaches one counts as failed, and its tokens count.
- **No judges**, to save usage. Quality is measured by the hidden checks only.
- **Measures:** total tokens and list price with equal weight, both including subagents, and tokens for each model. E can lower the price without lowering the tokens. Then the
  report says both in one sentence. Haiku 5.5 costs five times as much for prompts over 100,000 tokens. If the total of Claude Code leaves that out, `analyze.py` adds it from the log.
  A run of E in which the main model never called the reader stays in E, and the report names it.
- **Comparisons:** B/A, E/A and E/B, with the interval and the test from above. With 6 tasks, a difference can only be shown if all 6 point in the same direction. Everything else is "no
  difference could be shown".
- **Size** is the number of own lines of the application that the task was written from. It was counted before the runs. The tokens of arm A are not used as size, because they are
  also the denominator of the ratio, which would create a trend by itself. For B/A and E/A the report gives the ratio of the 3 smaller and the 3 larger tasks and the rank
  correlation between size and ratio with its exact p-value. With 6 tasks this can only give a hint.
- **Even larger applications** are worth a test if, for B or E, the ratio of the 3 larger tasks is lower than that of the 3 smaller ones in both tokens and list price.

The tasks were written to fit the catalog, which favors AlreadyBuilt. One repetition cannot separate the effect of an arm from chance within a single task.

## One application in stages

Added on 2026-12-27, after the results on larger applications were known and before any run of this part. **It is exploratory** and never part of the main test.
Those applications were built in one go and are still much smaller than the projects that this is about: does AlreadyBuilt pay off in a project that goes on for longer?

- **One application in 8 stages.** Each stage is a new request to a new session, in the folder that the same arm left behind in the stage before. The first stage is a task
  from the part above, with a short outlook on the later ones, as in a real project with a plan. Of the 6 tasks, the one was taken whose ratios
  B/A and E/A were closest to the averages. The 7 later requests were written without looking at the catalog or at the application that the first one was written from. A look at it
  afterwards showed that it has at least a small part of each of them. How much was not counted.
- **Arms:** A, B and E as above, with the same model, versions, plugin and catalog. The sentence that asks to use AlreadyBuilt is only in the first stage. After that the prompts are the
  same in all arms, and the plugin stays installed. 1 repetition: 24 runs. The three arms of a stage run at the same time.
- **After the first stage** only this is looked at: did the runs end without a failure of the infrastructure, and did B and E copy an application. If one of them did not, the plan stops
  there, because the later stages would not answer the question.
- **Limits of a stage:** 150 minutes and $60 at list price. A stage that reaches one, or misses checks, counts with its tokens, and the next one starts from what it left.
  After a failure of the infrastructure the stage is repeated from the same start.
- **Usage:** a run does not start if more than 60% of the five-hour window or 50% of the week of the subscription is used.
- **Measures:** total tokens and list price with equal weight, for each stage, for stages 2 to 8 together and for the whole project. The main numbers are B/A and E/A
  for the whole project. The report also gives the first stage, if there is one, from which on the sum of B or E stays below that of A, and how much of the copied code
  is left after the first and the last stage.
  `analysis/stages.py` calculates them.
- **Quality:** the hidden checks of each stage right after it, and after each stage again those of all stages before.
- **A project of about 200 million tokens** is worth a test if, for B or E, the ratio of stages 5 to 8 together is below 1 in both tokens and list price. Otherwise there is no sign that a longer
  project would turn the result around, and the report says so.

This is one project with one run for each arm. There is no interval and no test, and a difference can be chance.
The report says how many tokens the whole project took in each arm, because that is the size for which the result holds.

## A long project in stages

Added on 2026-12-28, after the results of the parts above were known and before any run of this part. **It is exploratory** and never part of the main test.
It does not depend on the rule above for a project of about 200 million tokens, because the way of working with AlreadyBuilt has changed since then.

- **One application in 20 stages** with 214 requirements. Each stage is a new request to a new session, in the folder that the same arm left behind. The requests were written
  without looking at the catalog. Apart from the check after the first stage below, the plan does not stop early.
- **Arms:** from scratch, and with AlreadyBuilt. Both build a stage in one session. Whether both arms should split a stage into several short
  sessions was decided by a separate small test, with a rule that was fixed before its result. Model, effort and versions are the same as above. 1 repetition: 40 runs.
  The two arms of a stage run at the same time if the limits allow it.
- **The size is not known before.** The aim is a project of about 200 million tokens in the arm from scratch. The report says how many it took, because the result only holds for that size.
- **The sentence that asks to use AlreadyBuilt** is the same as above and only in the first stage of the arm with AlreadyBuilt. After that the prompts are the same in both arms.
- **After the first stage** only this is looked at: did the runs end without a failure of the infrastructure, and was an application copied. If none was copied, the later stages do not
  start in this form, because they would not answer the question.
- **Limits, usage, measures and quality** are the same as in the part about 8 stages. The main numbers are the ratios for the whole project. The report also gives stages 11 to 20 together
  and the first stage, if there is one, from which on the sum of AlreadyBuilt stays below that of the other arm.
- **Results are not looked at before all 40 runs are finished.** Until then only this is known: the number of finished runs, failures of the infrastructure, the usage of the subscription, and
  whether an application was copied.
- **"Cheaper"** means: both ratios are below 1, and the share of passed checks after the last stage is at most 5 percentage points lower. If tokens and list price disagree, the report says both in one sentence.

This is one project with one run for each arm. There is no interval and no test, and a difference can be chance.

## Known limits

- Models wrote the tasks, checks and catalog entries, and act as judges. They may share blind spots.
- 12 applications that agents built from the bare request all passed their checks. If nearly every run succeeds, the benchmark can show a
  loss of quality but hardly a gain.
- Popular projects may be in the model's training data, which can also help the arms without the catalog.
- The results are valid for this model, this version of Claude Code and applications built in one go. Only the part about stages looks at a project that goes on.
- The hidden checks test functions. The judges look at code and design, but less reliably.

## Changes

- 2026-12-25, before the first run of the pilot: the 6 extra tasks were added to the pilot, because none of the development tasks has an application
  that fits. Arm D was added to the pilot. Nothing about the main test changed.
- 2026-12-25, after 12 of the 36 runs of the extra tasks: the measures and the example for the report of the pilot were added. The author had seen the
  tokens, times and checks of these 12 runs, which belong to two tasks. Nothing that was already fixed changed.
- 2026-12-25, after all 72 runs of the pilot: arm C was added for the 6 extra tasks, with the results of the other arms known.
- 2026-12-26, after the pilot and before any of its runs: the part about larger applications was added, with arm E. Nothing about the main test changed.
- 2026-12-26, after 7 of the 18 runs on larger applications: the subscription limit stopped the other 11, before they had a result. They are repeated later, if possible with a second
  subscription. Model, version, image, plugin, catalog, limits and checks stay the same. For one task, arm A had finished and B and E had not, so there the arms do not run at the same
  time. The report names this task and gives the comparison also without it. Nobody had looked at tokens, prices or checks of the 7 runs.
- 2026-12-27, after all 18 runs on larger applications and with their results known: the part about one application in stages was added. Nothing about the main test changed.
- 2026-12-27, after all 24 runs of the application in stages and with their results known: several hidden checks of stages 2, 4, 5 and 7 were corrected. They asked for something that
  the request does not say, or misread a correct page. The corrected checks were run for all arms on the stored applications, right after each of these stages and at the end.
  The report gives the numbers of checks before and after. Tokens and prices are not affected.
- 2026-12-28, before any of its runs: the part about a long project in stages was added. Nothing about the main test changed.
- 2026-12-28, after the first stage of the long project: the arm with AlreadyBuilt looked at two applications, found neither suitable and copied none. As planned, its later stages do not start
  from that. This first stage is repeated once, and the sentence of this arm is now: "Start from the application in the AlreadyBuilt catalog that matches best, even if a lot is missing. Copy
  it, list what it covers, what has to change and what is missing, and adapt it. Do not start from an empty folder. Keep its license file." The comparison uses the repeated run, and the report
  also gives the first one. So the result says what the closest match does for a project without a good match, and not what a well fitting application does. If again no application is copied,
  the later stages of this arm do not start. The arm from scratch goes on unchanged. Nobody had looked at tokens, prices or checks.
