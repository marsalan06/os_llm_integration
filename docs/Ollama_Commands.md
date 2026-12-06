# Ollama Commands

## Start Ollama on macOS

- **Homebrew CLI:** Run `ollama serve` in one terminal and leave it open. For a background service that also starts at login, use `brew services start ollama` instead. [Homebrew formula](https://formulae.brew.sh/formula/ollama)
- **Ollama desktop app:** Open Ollama from Applications. On first launch, it may offer to add the `ollama` command to your PATH. [macOS guide](https://docs.ollama.com/macos)

In another terminal, check the CLI and the local API:

```bash
command -v ollama
ollama --version
curl -fsS --max-time 3 http://127.0.0.1:11434/api/tags
```

If the CLI reports a client version and warns that it cannot connect, the CLI is installed. Start the server and retry the API check. An empty `models` list means the API is reachable but has no models available. [List models API](https://docs.ollama.com/api/tags)

## Keep Ollama local

OS-Layer AI checks current metadata for an installed local GGUF text model
before sending text or preloading it. Enable local-only mode on the Ollama
server as an additional safeguard. Set `OLLAMA_NO_CLOUD=1` in the environment
used to start the server, or set `"disable_ollama_cloud": true` in Ollama's
`server.json`, then restart Ollama. OS-Layer AI does not change this setting.
[Ollama local-only setup](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features)

## Smoke-test OS-Layer AI

From the repo root, with the Python environment set up as described in the [project README](../README.md), use any local text model from `ollama ls`. For a fresh setup, `qwen2.5:1.5b` is a roughly 1 GB download. [Model details](https://ollama.com/library/qwen2.5:1.5b)

```bash
ollama pull qwen2.5:1.5b
.venv/bin/python -m oslayer --list-models
.venv/bin/python -m oslayer --model qwen2.5:1.5b --action summarize \
  --text "Ali finished the report and sent it to the team."
```

Copy a sample sentence and try the same request with clipboard input:

```bash
.venv/bin/python -m oslayer --model qwen2.5:1.5b --action summarize --clipboard
```

## Model and server commands

| Command | What it does |
| --- | --- |
| `ollama run MODEL` | Starts an interactive session. Pulls a missing local model when available. |
| `ollama run MODEL "prompt"` | Runs one prompt and exits. |
| `ollama pull MODEL` | Downloads a model from the registry. |
| `ollama ls` or `ollama list` | Lists models available on the connected server. |
| `ollama ps` | Shows loaded models and their CPU/GPU placement. |
| `ollama stop MODEL` | Unloads the model from memory. |
| `ollama rm MODEL` | Removes the stored model. |
| `ollama cp SOURCE DEST` | Copies a model under another name. |
| `ollama show MODEL` | Shows model details. Use `--modelfile` to see its Modelfile. |
| `ollama create NAME -f Modelfile` | Creates a named model from a Modelfile. |
| `ollama push MODEL` | Uploads a model to the registry. |
| `ollama launch --help` | Lists supported external integrations and their command names. |
| `ollama signin` / `ollama signout` | Signs in to or out of an Ollama account. |
| `ollama COMMAND --help` | Shows usage and flags for a command. |

See the [official CLI reference](https://docs.ollama.com/cli) for syntax and examples.

## Interactive chat commands

Inside `ollama run MODEL`, use `/?` for the commands your version supports.

| Input | What it does |
| --- | --- |
| `/bye` | Exits the chat. |
| `/clear` | Clears the in-memory conversation context. |
| `/set parameter KEY VALUE` | Sets a generation parameter for the session. |
| `/set system TEXT` | Sets the system message for the session. |
| `/set verbose` | Enables generation statistics. |
| `/show info` | Shows information about the active model. |
| `/save NAME` | Creates a model entry that can contain the current conversation. |
| `/load NAME` | Loads a model or saved session by name. |
| `"""` | Opens or closes multiline input. |

See the [upstream interactive command implementation](https://github.com/ollama/ollama/blob/main/cmd/interactive.go) for details.
