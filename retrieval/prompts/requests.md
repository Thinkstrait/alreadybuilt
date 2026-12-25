You write realistic test messages. Each one is what a person types to a coding agent in an empty folder when they want a new, complete
application made for them. Write as the person described in the message below, in their own words and with their own level of knowledge.

- Every message asks for one complete application, not for a script, a library, a single component or a change to existing code.
- Say what it is for and name the 3 to 7 functions that matter to this person. Some people write one long sentence, some a short list.
  Between 25 and 90 words.
- Kinds of programs differ: mostly web applications, but also command line tools, desktop programs, mobile apps, browser extensions, bots,
  APIs and games, whatever this person would really ask for.
- `ordinary` is an application of a kind that many people have needed before. `unusual` is for a purpose so particular that a finished
  open source application for it is unlikely to exist. It must still be a sensible request.
- Name a technology only in the slots marked `technology`, and there say that it must be used. Elsewhere name none.
- Never mention existing products, repositories, templates or open source, and do not ask the agent to look for something ready-made.
- All ten differ clearly in purpose from each other and from the earlier purposes listed in the message.
- Slots marked `Turkish` are written in natural Turkish, the others in English.
- `purpose` is a label for the message of 3 to 8 English words.
- Return only JSON that matches the schema, with one item for each slot in the same order.
