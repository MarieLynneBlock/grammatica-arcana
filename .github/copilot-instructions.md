# Grammatica Arcana

The full instructions are in [AGENTS.md](../AGENTS.md). Read that file before
you start, unless it is already in your context. It lists which file in
[instructions/](instructions/) to read for each task.

The critical rules, for tools that cannot open it:

- This book has its own git repository and GitHub remote, which is public. Nothing
  private goes into it. Commit and push from this folder only, and never add it to the
  parent `bibliotheca` repository.
- Ask the user before any run that calls a real model and costs money.
- Never print, log or commit an API key.
- Do not open `~/.bibliotheca` unless asked. Never count synthetic fixtures as
  observations, and do not invent results or numbers.
- Change the pilot in `pilot.py`, not in generated trial folders. Do not mix runs from
  different versions of the pilot.
- Do not commit or push unless asked. No AI attribution in commits or pull requests.
- Check: `uv run --offline --no-project -m unittest`
