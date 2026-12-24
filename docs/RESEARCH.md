# Research

This extends section 3 of the [specification](SPEC.md). Sources were read on 2026-12-24. It is not a systematic review.
Similar work exists, so nothing here supports a claim to be the first.

**How sources were read.** Pages were opened with a tool that answers questions about a page's text through a small model,
so they were not read word for word. "Part" means that the tool did not reach the end of the text. Many papers are
preprints. Check a number against its source before it goes into the report.

## Summary

1. **No identical product was found, but several are close.** Checking GitHub before building is now a common idea for a
   skill. AlreadyBuilt differs in having applications that were already run and described, copying a pinned version, and
   measuring the effect. The decision is D12 in [DECISIONS.md](DECISIONS.md).
2. **No study was found that measures our main question**: tokens for complete applications that start from an existing
   open source application, compared with starting from nothing.
3. **Two sources in section 3.1 support the idea less than the table there suggests.** RepoMaster's 95% saving is not a comparison
   with building from scratch. LEGO scored higher with its library but also cost more.
4. **The planned benchmark is probably too small to confirm H3**, the limit of 5% overhead when nothing matches.

## Similar tools

### Closest

| Tool | What it does | Difference from AlreadyBuilt |
| --- | --- | --- |
| [mouseketool](https://github.com/iDiagoValeta/mouseketool) | Local MCP server and skill. Searches GitHub live, inspects health, license and code, and answers reuse, adapt, use as a base, or build. Free (MIT). Publishes an evaluation of 58 runs, without tokens | No prepared catalog. Its page does not mention running candidates or copying them |
| [Congo](https://github.com/Chrisbuildsss/congo-toolkit) ([FAQ](https://gocongo.ai/faq), [pricing](https://gocongo.ai/pricing)) | Library of app clones and screens. Agents search it and bring code into a project through MCP, a command line tool or skills | Source code costs $29.99 a month. The FAQ describes full app *frontends* only and does not state where they come from |
| [Butterbase templates](https://butterbase-docs.pages.dev/templates/cloning) | Agents find public applications through MCP and clone them, including schema and functions | The clone is created as an application on Butterbase and takes the latest snapshot, not a pinned version. No rule for "nothing fits" was found |
| [shadcn.io templates](https://www.shadcn.io/mcp/tools/search-templates) | MCP tool that searches community templates and returns their GitHub addresses, with a hint to clone them | One interface technology. The page does not mention license checks, running the templates or pinned versions. Some templates are paid |
| [Snap](https://github.com/CodeOne45/snap) | Turns a project into a template and serves it over MCP | Users capture their own projects or name a git address. No public pool. No license file yet |

### Checks before building

These search live and report or advise. None of the pages read describes a catalog of applications that were run beforehand,
or a measured token saving.

| Tool | What it does |
| --- | --- |
| [idea-reality-mcp](https://pypi.org/project/idea-reality-mcp/) | Scores from 0 to 100 how much an idea already exists, with similar projects |
| [reuse-before-generate](https://glama.ai/mcp/servers/aradar46/reuse-before-generate) | Searches 19 code and package sources |
| [wheel-hub](https://images.glama.ai/mcp/servers/skyzhao1223/wheel-hub) | Scores GitHub repositories and answers adopt, adapt, inspect or avoid |
| [already-been-built](https://github.com/manuelpaulo/already-been-built) | Skill that scores supply and demand. **Its name is very close to ours** |
| [build-vs-clone](https://skills.sh/build000r/skills/build-vs-clone) | Skill that recommends adopt, borrow or build |

A GitHub search found at least ten more skills of this kind. Only their one-line descriptions were read, and their pages
could not be opened or were not tried:
[github-build-or-reuse](https://github.com/ghspain/github-build-or-reuse),
[green-reuse-before-build-skill](https://github.com/Salmon-Bard/green-reuse-before-build-skill) (aimed at whole applications),
[fork-or-fresh](https://github.com/jishnumahanta/fork-or-fresh),
[find-before-build](https://github.com/panbergco/find-before-build),
[search-first](https://github.com/shimo4228/search-first),
[reuse-first](https://github.com/AstralEX1/reuse-first),
[reuse-before-build](https://github.com/1-dcjiang/reuse-before-build),
[reuse-first-web-builder](https://github.com/Sunne927/reuse-first-web-builder),
[repo-scavenger-skill](https://github.com/maan-iitd2/repo-scavenger-skill),
[PirateGit](https://github.com/jose-alba/PirateGit) and
[scout](https://github.com/juanfm100/scout). Each had 0 to 4 stars, and mouseketool had 10. The idea is common and adoption is low.

### Related, but a different unit

| Tool | Why it is different |
| --- | --- |
| [Code Genome](https://codegenomeproject.org/mcp) (Moderne) | Remote MCP server for reading and searching the source of published packages. It does not offer starting points |
| [scaffold-mcp](https://glama.ai/mcp/servers/@AgiFlow/aicode-toolkit/blob/7cc28188236ec5201d1368e40f8dc6941b83a5e7/packages/scaffold-mcp/README.md) (AgiFlow) | Boilerplates and generators, not finished applications |
| [VibeFather](https://mcpmarket.com/server/vibefather) | Over 750 website templates and design files for agents, not complete applications |
| [Replit remix](https://docs.replit.com/features/projects-and-artifacts/remix-an-app) | A person copies a public application inside Replit |
| [Railway MCP server](https://docs.railway.com/ai/mcp-server) | Deploys templates. The page does not describe adapting their source |

## Studies

### Does reuse save tokens?

| Source | Finding | What it means for us | Caution |
| --- | --- | --- | --- |
| [Marmelab](https://marmelab.com/blog/2026/07/13/save-open-source.html) | Tokens from scratch, with shadcn/ui and with react-admin: 1,085,066, 1,489,950 and 811,240 on Sonnet, and 1,075,930, 1,206,005 and 817,823 on Opus 4.8 | The direction held on two models. The wrong base costs more | One application, apparently one session per arm and model. The authors maintain react-admin. Its first run was slower than from scratch until a documentation tool was added |
| [LEGO](https://arxiv.org/pdf/2610.09079) (part) | Adapting library parts scored 0.5134 against 0.3180 for the baseline, but cost **$2.08 per task against $1.55** | Better results are not the same as lower cost. Both must be measured | Components and Python only. A cheaper helper model brought the cost to $1.58 |
| [RepoMaster](https://arxiv.org/html/2505.21577v3) | 62.96% of tasks passed with about 154,000 tokens, against 40.74% and 2,883,000 for OpenHands, both with Claude 3.5 | **Not evidence for reuse against building from scratch.** The benchmark supplies one repository for each task, and no arm builds from scratch. It shows that efficient reading of a base matters | 54 tasks. The appendix gives a different pass rate for the same baseline (24.07%) |
| [Super Library Agent](https://arxiv.org/html/2608.29310) (part) | 6.7% fewer tokens on 24 web applications with a shared library | A small gain is plausible | One main model |
| [Do Coding Agents Reuse Existing Code](https://arxiv.org/pdf/2609.35357) | Showing interfaces raised reuse of the agent's own code from 30.0% to 67.8%. Showing full source did not (29.2%) | Give a short structure summary, not source | Reuse of the *repository's* code fell from 58.9% to 50.5%. One model in this part. No tokens reported |
| [Code cleanliness](https://arxiv.org/pdf/2605.20049) (SonarSource) | Cleaner versions of the same code: 7.1% fewer input tokens, 33.8% fewer returns to files that the agent had already edited, same pass rate | Base quality matters a little | One model, six pairs. The authors sell code quality tools |
| [Nanolize](https://arxiv.org/abs/2612.10354) (abstract only) | On a compact rewrite of Detectron2, agents used 36.5% fewer tokens to understand the code | Between equal candidates, prefer the smaller base | One repository for this number |
| [Backstage templates](https://arxiv.org/pdf/2605.04973) | Claims over 100 times fewer tokens with template retrieval | Do not cite as a saving. One arm only picked a template, the other built the application | Seven participants, one task |
| [Encore](https://encore.dev/resources/claude-code-token-cost-by-framework) | Adding packages and a README to starters made every other framework do worse in that run | A prepared start can do harm | Written by the vendor that ranks first |
| [Open Energy Transition](https://www.openenergytransition.org/outputs/publications/ai-coding-agents-should-optimize-for-less-owned-code) | Proposes a layer that points agents to existing components | Same motivation as ours | No prototype and no measurement |

### How agents use tools, skills and context

| Source | Finding | What it means for us | Caution |
| --- | --- | --- | --- |
| [Evaluating AGENTS.md](https://arxiv.org/html/2602.11988v3) (part) | Generated context files raised cost by 20% and 23% without a significant change in success | Keep cards short | Python only |
| [SkillsBench](https://arxiv.org/pdf/2602.12670) (part) | Curated skills raised pass rates from 33.9% to 50.5%. Compact and standard ones helped most (+19.0 and +21.5 points), exhaustive ones hardly (+0.7, from few tasks) | Keep our skill short | Terminal tasks. 13 of 87 tasks got worse |
| [Skills in realistic settings](https://arxiv.org/html/2604.04323v1) (part) | Claude loaded skills in about 62% of runs when good ones were available. That fell to 44% when it had to find them itself. Pass rates were 55.4% with forced skills, 40.1% when the agent had to find them and 35.4% without skills | Expect that the agent often does not use the tool. Report that rate | Figures for Claude only, one of three models |
| [MCP tool descriptions](https://arxiv.org/html/2602.14878v1) (part) | Fuller descriptions raised success by 5.85 points and steps by 67.46% (medians) | Write short descriptions that say when to use the tool | Paired tests on one small model only |
| [Tool preferences](https://arxiv.org/pdf/2505.18135v2) | Adding a claim such as "most effective" to a description raised use more than 7 times on some models | Our descriptions must not use such claims. That would be manipulation, and would distort the test | Mostly small models |
| [Claude Code tool search](https://code.claude.com/docs/en/agent-sdk/tool-search) | MCP tool definitions are held back by default. The agent sees a summary and searches first, which costs one extra round trip | Explains the `ToolSearch` call seen in WP0 | Behavior can change between versions |

### Measuring applications and tokens

| Source | Finding | What it means for us | Caution |
| --- | --- | --- | --- |
| [How Do AI Agents Spend Your Money](https://arxiv.org/pdf/2604.22750) (part) | The most expensive successful run of a task used about twice the tokens of the cheapest (median 2.03). Input is 97-99% of tokens | Repetitions are necessary. Report token types separately | Bug fixing, not new applications |
| [Task specifications and token spend](https://arxiv.org/pdf/2608.25399) | Repeating an identical task gave a median geometric standard deviation of 1.34. A bare user story cost 29.7% more than a full specification | Used in the calculation below. Task texts must be identical in all arms | Five tasks, one model (Kimi K3) |
| [app.build](https://arxiv.org/html/2509.03310v2) | About 923,000 input and 60,000 output tokens for one generated application. 22 of 30 were viable | Agrees with the 1 million tokens assumed in section 9.8. "It starts" is a weak test: some applications were placeholders | One stack, simple data applications |
| [Zero2Repo](https://arxiv.org/html/2609.38269v3) | On 17 tasks, Claude Opus 5.5 in Claude Code used 180.6 million tokens, and Sonnet 5.5 used 67.1 million | On average 10.6 million and 3.9 million tokens a task, so 400 million for our 420 runs could be **far too low** | The paper does not say how cached tokens are counted. Tasks may be harder than ours |
| [From Prompt to Product](https://arxiv.org/html/2512.18080) (part) | Automated page checks agreed with people on 88.2% of 288 applications | Simple automated checks are useful as a lower bound | Shallow checks. Funded by a company that also hosted the applications |
| [WebDevJudge](https://arxiv.org/html/2510.18560v2) (part) | The best LLM judge agreed with the human label in about 70% of cases, human experts in about 84.6%. Judges favored one position | Keep tests as the main measure and judges as secondary. Randomize the order | Frontend only |

### Running, licensing and safety of existing projects

| Source | Finding | What it means for us | Caution |
| --- | --- | --- | --- |
| [Multi-Docker-Eval](https://arxiv.org/html/2512.06915v3) | Agents built a working environment *and* valid tests in 17-38% of cases with the better framework | Many candidates will fail to run, so the candidate pool must be much larger than the catalog | Stricter than our check that an application starts |
| [Repository poisoning](https://arxiv.org/pdf/2608.30686) (part) | Attacks hidden in repositories worked in 45.5% of "run the tests" tasks and 24.9% of "prepare the environment" tasks | A base project can attack the user's agent. This is what running it beforehand and scanning it must catch | Fully automatic mode. Mostly one agent and model |
| [License constraints in coding agents](https://neurips.cc/virtual/2026/171501) (abstract only) | Agents can deliver working software that still breaks license terms | Supports writing the license and attribution files by code, not by the agent | Workshop paper. No numbers in the abstract |

Read and not used: a [post claiming that boilerplates cost 36% more tokens](https://dev.to/nhadiq97/your-boilerplate-is-costing-you-36-more-in-ai-tokens-and-making-your-code-worse-1pb8),
because it names neither its study nor its model.

## Can the benchmark confirm its hypotheses?

A rough calculation with the repetition spread of 1.34 from the study above. It assumes 3 repetitions per arm, the same effect
in every task and a normal approximation. That study measured the spread in cost, on five bug-fixing tasks with another model, so
ours may differ. Real tasks also differ from each other, which makes intervals **wider**.

| Tasks | Upper half of the 95% interval for the B/A ratio, at best |
| --- | --- |
| 40 (all) | about 8% |
| 14 (`close`) | about 13% |
| 7 (`none`) | about 19%, or 10% with 10 repetitions |

A gain of 25% on `close` tasks could be visible. **An overhead limit of 5% could not be confirmed with 7 `none` tasks**, even in this
best case. It would take
about 40 repetitions. With 3, the measured overhead would exceed 5% in about 29% of cases even if the true overhead were zero. The formula is `exp(1.96 * ln(1.34) * sqrt(2 / repetitions) / sqrt(tasks)) - 1`.

## Input for other work packages

These are recommendations. The package that does the work decides.

- **WP3:** plan for many candidates that do not run. Test early how many do.
- **WP5:**
  - Decide whether our three tools should load at once (`alwaysLoad`) or be found through tool search, and measure both. The 600-token target for
    definitions may matter less than the extra round trip.
  - Copied projects can contain `CLAUDE.md`, `AGENTS.md`, skills, hooks or MCP settings that the user's agent would obey. Do not
    copy them as active files, and say so in the response.
  - Keep the skill short, and make no claims of superiority in tool descriptions.
- **WP7:** between equally good matches, test preferring the smaller project.
- **WP9, before the preregistration:**
  - Replan H3. Either add repetitions for `none` tasks, or also measure directly the tokens spent on searching and on reading its
    results, and say that the 5% limit itself may stay inconclusive.
  - Use the pilot's own spread and token counts for the final numbers of tasks and runs.
  - Arm D stands for the live-search tools above. The report should say so, because "better than no tool" is not enough when
    free alternatives exist.
- **WP11:** cite RepoMaster and LEGO only with the corrections above.
- **WP12:** mention the similar tools fairly in the README, and check the name again because of `already-been-built`.
