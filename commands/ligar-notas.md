---
description: Liga as notas de um vault Markdown/Obsidian: você lê as notas e define tema, palavras-chave e título; o script gera tags, MOCs e [[wikilinks]]
argument-hint: [caminho-do-vault]
allowed-tools: Bash(vault-link:*), Read, Write
---

Ligue as notas de um vault. O script `vault-link` faz a parte mecânica; **o julgamento é seu**: você lê as notas e decide
tema, palavras-chave e título. Isto NÃO é um MCP. Funciona em qualquer vault, com ou sem divisão em pastas.

**Vault:** se `$ARGUMENTS` não estiver vazio, é o caminho do vault: passe `--vault "$ARGUMENTS"` em TODA chamada de `vault-link`.
Sem argumento, o script usa o vault do diretório atual (a pasta com `.obsidian`) ou o padrão configurado.

## 1. Preparar
Rode `vault-link scan --limit 1` (com `--vault` se houver argumento).
- Se o vault ainda não tem `.vault-link.json`, o script usa os padrões. Rode `vault-link init` para criar o arquivo e diga ao usuário que
  ele pode editar: `pastas` (restringir a certas pastas), `excluir`, `moc_dir`, `moc_nome`, `symlinks_dir`, nomes de propriedades/tags, `backup_dir`.
  Por padrão vale o vault inteiro, sem criar pastas de symlinks.
- Leia `temas`, `temas_livres`, `tema_vazio`, `criar_titulos`, `vocabulario` e `total_pendentes`. Se `total_pendentes` for 0, vá ao passo 4.
- Diga quantas notas faltam e que a primeira rodada é a maior (as seguintes só pegam notas novas).

## 2. Definir os temas (só se `temas` estiver vazio)
Rode `vault-link scan --limit 40`, leia uma amostra e **proponha de 8 a 15 temas** (minúsculas, com hífen, cobrindo o vault todo, nem amplos demais nem
um por nota). Mostre ao usuário e peça ajustes. Depois de aprovados, grave-os em `temas` no `.vault-link.json` (edite só essa chave).
Se `temas` já existir, use-os; só crie um tema novo (se `temas_livres` for verdadeiro) quando 3 ou mais notas não couberem em nenhum.

## 3. Classificar em lotes de 25
Para cada lote (`vault-link scan --offset N --limit 25`, N = 0, 25, 50…):
- Leia `title`, `tema` atual, `origem` e `excerpt`. Se o trecho não bastar, leia a nota (campo `path`, relativo ao vault).
- **tema**: um dos `temas` (ou novo, nas condições acima). Se a nota já tem `tema`, mantenha-o a menos que esteja claramente errado.
  Nota vazia, só saudação ou sem uso: `tema_vazio` (se configurado), com `palavras` vazio.
- **palavras**: de 3 a 6, minúsculas, específicas (ferramentas, assuntos, nomes próprios), no singular. Nada genérico (`nota`, `ajuda`, `como`).
  Se o conceito já existe em `vocabulario`, **reuse a mesma palavra**. Não use dados pessoais como palavra-chave.
- **titulo**: só quando `tem_titulo` for falso e `criar_titulos` verdadeiro: um título curto (até 60 caracteres) que descreva a nota.
- Escreva o lote em `/tmp/ligar-mapa-<N>.json`: `{"<path>": {"tema": "...", "palavras": ["..."], "titulo": "..."}}`.
  `tema` e `titulo` são opcionais; `palavras` omitido mantém as atuais.
Ao final, junte os lotes em um único `ligar-mapa.json`.

## 4. Simular, mostrar e só então gravar
1. `vault-link apply --mapa <mapa.json>` (sem `--write` só simula). Sem mapa novo, rode sem `--mapa`.
2. Mostre: quantas notas, distribuição por tema, rejeitadas, exemplos de palavras-chave, quantas notas ganhariam `Relacionadas`, MOCs e pastas que seriam criados.
   Se houver rejeitadas, corrija e repita.
3. **Peça confirmação.** Só então `vault-link apply --mapa <mapa.json> --write` (faz backup antes, em `backup_dir`).
4. Relate o que mudou e rode `vault-link apply` de novo: deve dar 0 mudanças.

## Regras
- Nunca edite as notas à mão nem apague nada; só o script grava. O script não move nem renomeia notas.
- O script altera: front matter (`tema`, `palavras-chave`, tags `tema/…` e `kw/…`; cria o front matter se faltar), o título `# …` das notas que não têm,
  o bloco `## Relacionadas` (entre marcas `vault-link`), a seção do MOC em `moc_dir` e, se configurado, os symlinks de `symlinks_dir`.
