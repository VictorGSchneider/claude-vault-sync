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

Cada nota traz, no front matter, `criada`, `atualizada` (horário local, com segundos), `uuid` e `origem`. Tudo é em horário local: `<sub>` das mensagens, `data:`, tag `data/AAAA/MM`, pasta de mês e prefixo do nome do arquivo. O fuso é fixo (padrão `America/Sao_Paulo`; mude com a variável `CLAUDE_VAULT_TZ` ou `config.TIMEZONE`), não o do relógio da máquina. Notas no formato antigo
(com essas linhas no corpo, datas em UTC) migram com `claude-vault-sync migrate` (simula; `--write` faz backup, converte horários, renomeia arquivos/pastas de anexos cujo dia muda e corrige links, índice e estado).

Uma nota por conversa em `conversations/AAAA/MM/`, com as tags `origem/web` ou `origem/code`.
Memórias em `memory/web/` (conta e projetos) e `memory/code/<projeto>/`. O índice de conversas é atualizado
de forma incremental.

## Ligar notas (`vault-link` e `/ligar-notas`)

Liga as notas de **qualquer vault Markdown/Obsidian**, com ou sem divisão em pastas: o Claude lê as notas e decide tema,
palavras-chave e título; o script grava tags, MOCs e `[[wikilinks]]` entre notas relacionadas. Não é um MCP: são um
comando custom do Claude Code (`/ligar-notas [caminho-do-vault]`, em `~/.claude/commands/`) e o script `vault-link`.

```bash
vault-link --vault ~/MeuVault init --temas ideias,estudos   # cria .vault-link.json (opcional)
vault-link --vault ~/MeuVault scan --limit 25               # notas pendentes, em JSON
vault-link --vault ~/MeuVault apply --mapa mapa.json        # simula
vault-link --vault ~/MeuVault apply --mapa mapa.json --write  # grava (faz backup antes)
```

O vault vem de `--vault`, de `$VAULT_LINK_VAULT` ou da pasta atual (a que tem `.obsidian`). O script cria o front matter
(se faltar; aceita `tags: [a, b]` e `tags: a, b`), as tags `tema/…` e `kw/…`, o título `# …` das notas sem título, a pasta
dos MOCs e os links `relacionadas` (propriedade do front matter; `relacionadas_em: corpo` usa uma seção `## Relacionadas` no fim da nota). Não move nem renomeia notas. Duas notas se ligam se compartilham pelo menos 2
palavras-chave. Configuração em `<vault>/.vault-link.json`: `pastas`, `excluir`, `excluir_arquivos`, `temas`, `temas_livres`,
`tema_vazio`, `criar_titulos`, `moc_dir`, `moc_nome`, `moc_titulo`, `moc_secao`, `moc_tag`, `symlinks_dir`,
`relacionadas_em`, `prop_relacionadas`, `secao_relacionadas`, `prop_tema`, `prop_palavras`, `tag_tema`, `tag_palavra`, `k`, `min_score`, `min_shared`,
`excerpt_chars`, `excerpt_ignorar`, `campos_data`, `backup_dir`.

O sync do claude.ai/Code preserva `tema`, `palavras-chave` e `relacionadas` quando reescreve uma nota (com os nomes
padrão de propriedades e tags).

## Testes

```bash
.venv/bin/pytest
```

Alguns testes opcionais usam fixtures reais em `tests/fixtures/` (fora do git) e são pulados quando ausentes.

## Licença

GPL-3.0-only. Veja [`LICENSE`](LICENSE).
