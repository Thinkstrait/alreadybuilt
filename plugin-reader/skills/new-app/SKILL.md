---
name: new-app
description: Use when the user asks to create a new application from scratch, before writing any code. Looks for an existing open source application to start from. Not for changes to an existing codebase, small scripts or single components.
---

1. Turn the request into one short English query that says what the application is for, and call `search_apps` once. Pass
   `stack` only if the user requires a technology. Retry at most once with different words.
2. If the result is `no_good_match`, build from scratch. Do not mention it at length.
3. If one or two candidates look right, call `get_app`. Compare `not_included` with the request. If more than about half of
   the requested features are missing or the user's required stack differs, build from scratch.
4. Call `use_app`, then the skill `read-app` with the folder, the user's request in full and the paths that `use_app` returned. A cheaper
   model reads the project and returns a short summary. Work from it instead of exploring the project yourself: open only files that you
   are about to change or that the summary leaves unclear. For a larger question later, call `read-app` again with that question. If it fails,
   start from the paths of `use_app`. Change only what the request needs. Remove features the user did not ask for only if they get in the way.
5. Keep the license files and `ATTRIBUTION.md`. Tell the user which project was used.
