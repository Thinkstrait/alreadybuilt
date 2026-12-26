---
name: read-app
description: Reads an application that use_app copied, with a cheaper model, and returns a short summary for changing it. Use right after use_app. Pass the absolute folder, the user's full request and the paths use_app returned, or later the folder and one question.
argument-hint: <absolute folder> <request or question>
user-invocable: false
context: fork
agent: alreadybuilt:app-reader
model: claude-haiku-5-5
effort: medium
background: false
---

Another agent will change the copied application described below. It has not read the code and will work from your answer.
Read what is needed for this request or question, and answer in the format of your instructions.

$ARGUMENTS
