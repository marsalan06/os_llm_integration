# OS-Layer AI

OS-Layer AI is a private, local-first Windows text assistant. Stage 1 is under
active development and currently exposes only the platform-neutral CLI path;
the tray, Orb, clipboard, and Windows hotkey adapters are later implementation
slices.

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

The application calls only the configured loopback Ollama endpoint. It does
not log or persist source text, prompts, or generated answers.

## Project References

- `docs/MASTER_BLUEPRINT.md`
- `docs/PHASE1_EXECUTION_PLAN.md`
- `docs/DECISION_REGISTER.md`
- `.codex/KNOWLEDGE_BASE.md`
