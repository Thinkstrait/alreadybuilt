---
name: new-app
description: Use when the user asks to create a new application from scratch, before writing any code. Looks for an existing open source application to start from. Not for changes to an existing codebase, small scripts or single components.
---

This session only plans. Every step of the building is done by a `step-builder` agent in a short session of its own, with or without a copied
application, and also when the application is small.

1. Turn the request into one short English query that says what the application is for, and call `search_apps` once. Pass
   `stack` only if the user requires a technology. Retry at most once with different words. If the result is `no_good_match` or
   nothing looks right, build from scratch: continue with step 4, which is the same without a copied application. Do not mention it at length.
2. If one or two candidates look right, call `get_app` and take the closest one. Make a gap list: every need of the request, marked as
   covered, to change, or missing. Only what the details name is covered. If more than about half of the needs are missing or the user's
   required stack differs, build from scratch: continue with step 4.
3. Tell the user in a few lines which application is the closest match, what it covers, what is missing and the steps to close the gap. Go
   on without waiting, unless the user wants to decide. Call `use_app`. If nothing is missing or to change, go to step 7. Leave features that the
   user did not ask for unless they get in the way.
4. **Plan 1 to 4 steps.** Everything you read or write stays in your context and is paid for again with every action. So you only plan, and each
   step is built in a short session of its own. Put needs that touch the same files into one step, and make a step large enough to be worth
   a new session: a complete feature with its page, data and logic, not a single edit.
5. Write `.build-notes.md` in the project folder, at most 40 lines: the needs, and what all steps share, such as technology, folders, tables,
   routes, names and how to start and check the application. No code.
6. For each step, start the agent `step-builder` and wait for its answer before the next one (not in the background). Give it at most 15 lines:
   the project folder, what must work afterwards, the paths to open and the lines of the `guide` or of
   the answer of `use_app` that matter for it, and one check. Do not open the
   code yourself, before or after. If you cannot start agents, build the steps yourself in the same order.
7. At the end, follow the setup and start commands once and check that the application answers, with short output. Give an error to a new
   `step-builder` with the message, not to yourself. Then delete `.build-notes.md`.
8. Keep the license files and `ATTRIBUTION.md`. Tell the user which project was used and what is still missing.
