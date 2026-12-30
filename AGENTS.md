# Grammatica Arcana

Read [README.md](README.md) first.

## Always

- This book has its own git repository and GitHub remote, which is public, so that it
  can be read from other accounts. Nothing private goes into it. Commit and push from
  this folder only, and never add it to the parent `bibliotheca` repository. Do not
  commit or push unless asked.
- Ask the user before any run that calls a real model and costs money.
- Never print, log or commit an API key.
- Keep what belongs to `grammatica-arcana` inside this folder; do not depend on
  other books' files directly.
- Use British spelling in prose.
- Do not invent results or numbers. Mark gaps with `[TODO]`.
- Collected runs live in `~/.bibliotheca/grammatica/runs`, outside this folder. Keep
  them private. Do not open them unless asked. Never count synthetic
  fixtures as observations.
- Change the pilot in `pilot.py`, not in generated trial folders. Do not mix
  runs from different versions of the pilot.
- Check: `uv run --offline --no-project -m unittest`. For prepared trials,
  also run `uv run --offline --no-project pilot.py check`.
