---
name: new-app
description: Use when the user asks to create a new application from scratch, before writing any code. Plans the application and builds it in short sessions. Not for changes to an existing codebase, small scripts or single components.
---

This session only plans. Every step of the building is done by a `step-builder` agent in a short session of its own, with or without a copied
application, and also when the application is small.

1. List every need of the request.
2. **Plan 1 to 4 steps.** Everything you read or write stays in your context and is paid for again with every action. So you only plan, and each
   step is built in a short session of its own. Put needs that touch the same files into one step, and make a step large enough to be worth
   a new session: a complete feature with its page, data and logic, not a single edit.
3. Write `.build-notes.md` in the project folder, at most 40 lines: the needs, and what all steps share, such as technology, folders, tables,
   routes, names and how to start and check the application. No code.
4. For each step, start the agent `step-builder` and wait for its answer before the next one (not in the background). Give it at most 15 lines:
   the project folder, what must work afterwards, the paths to open, and one check. Do not open the
   code yourself, before or after. If you cannot start agents, build the steps yourself in the same order.
5. At the end, follow the setup and start commands once and check that the application answers, with short output. Give an error to a new
   `step-builder` with the message, not to yourself. Then delete `.build-notes.md`. Tell the user what is still missing.
