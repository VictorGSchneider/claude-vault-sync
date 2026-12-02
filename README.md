# claude-vault-sync

Espelha no seu vault Markdown (Obsidian) as conversas do **claude.ai**, as sessões e a memória do **Claude Code**
e a memória/controles do claude.ai. Inclui um servidor MCP (stdio) e uma CLI.

> **Aviso:** a parte do claude.ai usa a API **interna e não oficial** do site, autenticada com o seu cookie
> `sessionKey`. Ela pode mudar sem aviso e o uso fica numa zona cinzenta dos termos de serviço. Só lê os seus
> próprios dados (requisições GET) e nunca apaga nada no vault.

## Uso

```bash
python -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/claude-vault-sync run --dry-run   # mostra o que faria
.venv/bin/claude-vault-sync run --code      # sessões + memória do Claude Code (não precisa de cookie)
.venv/bin/claude-vault-sync run             # conversas + memória do claude.ai
.venv/bin/claude-vault-sync serve           # servidor MCP (stdio)
```

Tools MCP: `sync_conversations`, `sync_code_sessions`, `sync_status`, `search_vault`, `read_conversation`
(as de sync começam em modo simulação).

## Configuração

- **Vault:** `~/Documents/claude-vault` (`config.py`).
- **Cookie do claude.ai:** em `~/.config/claude-vault-sync/session` (permissão 600, fora do repositório) ou na variável
  `CLAUDE_VAULT_SESSION_KEY`. Se expirar, o sync sai com código 2 e envia uma notificação (`notify-send`).
  A chave só é enviada para `https://claude.ai/api`.
- **Estado:** `~/.local/state/claude-vault-sync/state.json`.

## Notas geradas

Uma nota por conversa em `conversations/AAAA/MM/`, com as tags `origem/web` ou `origem/code`.
Memórias em `memory/web/` (conta e projetos) e `memory/code/<projeto>/`. O índice de conversas é atualizado
de forma incremental.

## Testes

```bash
.venv/bin/pytest
```

Alguns testes opcionais usam fixtures reais em `tests/fixtures/` (fora do git) e são pulados quando ausentes.

## Licença

GPL-3.0-only. Veja [`LICENSE`](LICENSE).
