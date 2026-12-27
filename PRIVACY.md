# Privacy

This page covers the AlreadyBuilt server and plugin. ThinkStrait Yazılım Hizmetleri Limited Şirketi publishes both.

**We collect nothing.** There is no account, no telemetry and no server of ours that the software talks to. Your requests, your searches and your
code are not sent to us.

## What stays on your machine

- The search. It reads a catalog file on your machine.
- Downloaded catalogs, in `~/.cache/alreadybuilt`, `~/Library/Caches/alreadybuilt` on macOS or `%LOCALAPPDATA%\alreadybuilt` on Windows. They
  contain nothing about you. You can delete the folder at any time.
- The applications that you copy. They are yours to keep or delete.

## Connections to others

| To | When | What it is for |
| --- | --- | --- |
| npm | When the server starts through npx | To get the server |
| GitHub | When the server starts, and about once an hour while it runs | To look for a newer catalog. `ALREADYBUILT_UPDATE=off` turns this off |
| GitHub | When an application is copied | To download that application |

npm and GitHub see these requests like any other download, with your IP address and what is downloaded. None of them contains your searches. The privacy
policies of [npm](https://docs.npmjs.com/policies/privacy) and [GitHub](https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement) apply to them.

Your coding agent reads the answers of the server and sends them to its model, like everything else it works with. The privacy policy of your
agent applies to that.

## Questions

Open an [issue](https://github.com/Thinkstrait/alreadybuilt/issues). Issues are public, so do not write anything private in them. Changes to this page
are in its [history](https://github.com/Thinkstrait/alreadybuilt/commits/main/PRIVACY.md).
