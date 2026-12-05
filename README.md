# OS-Layer AI

OS-Layer AI is a private, local-first Windows text assistant. Stage 1 is under
active development. The CLI accepts typed or copied text. The desktop tray,
Orb, and Windows hotkey are upcoming implementation slices.

## Development

Python 3.11 or newer is required. On this macOS development host, use the
available Python 3.12 interpreter:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest
```

With Ollama running locally and a model installed:

```bash
.venv/bin/python -m oslayer --model <MODEL> --action summarize --text "Text to summarize"
```

To summarize copied text, copy a sentence and run:

```bash
.venv/bin/python -m oslayer --model <MODEL> --action summarize --clipboard
```

Use one input flag per request. See the [Ollama commands guide](docs/Ollama_Commands.md)
for local setup.

The application calls only the configured loopback Ollama endpoint. It does
not log or persist source text, prompts, or generated answers.

## Project References

- `docs/MASTER_BLUEPRINT.md`
- `docs/PHASE1_EXECUTION_PLAN.md`
- `docs/DECISION_REGISTER.md`
- `.codex/KNOWLEDGE_BASE.md`
