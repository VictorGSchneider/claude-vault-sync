# claude-vault-sync

Mirror your **claude.ai** conversations, your **Claude Code** sessions and both tools' **memory** into a Markdown
vault (made for [Obsidian](https://obsidian.md), but any folder of Markdown works), and then **link the notes
together** by theme and keywords.

It ships four things:

| Command | What it is |
|---|---|
| `claude-vault-sync` | CLI that syncs claude.ai and Claude Code into the vault (`run`, `status`, `migrate`, `serve`). |
| `claude-vault-session` | Saves your claude.ai `sessionKey` cookie in a private (mode 600) file. |
| `vault-link` | Script that tags notes, builds theme index notes (MOCs) and `[[wikilinks]]` between related notes. |
| `/ligar-notas` | A custom Claude Code command: Claude reads your notes and decides theme and keywords; `vault-link` writes the result. |

`claude-vault-sync serve` also exposes the vault to Claude as an MCP server (sync tools, search, read).

> **Warning — unofficial API.** The claude.ai part uses the website's **internal, undocumented API**, authenticated
> with your own `sessionKey` cookie. It can change or break without notice, and using it is a gray area of the
> terms of service. It only reads your own data (GET requests) and never deletes anything in the vault. The Claude
> Code part reads local files only and needs no cookie.

---

## Table of contents

1. [Requirements](#1-requirements)
2. [Install](#2-install)
3. [Quick start (10 minutes)](#3-quick-start-10-minutes)
4. [Syncing in detail](#4-syncing-in-detail)
5. [What the vault looks like](#5-what-the-vault-looks-like)
6. [Keep it in sync automatically](#6-keep-it-in-sync-automatically)
7. [Linking your notes (`vault-link` and `/ligar-notas`)](#7-linking-your-notes-vault-link-and-ligar-notas)
8. [`vault-link` configuration reference](#8-vault-link-configuration-reference)
9. [Migrating notes from the old format](#9-migrating-notes-from-the-old-format)
10. [Use the vault from Claude (MCP)](#10-use-the-vault-from-claude-mcp)
11. [Obsidian Bases example](#11-obsidian-bases-example)
12. [Settings, environment variables and files](#12-settings-environment-variables-and-files)
13. [Troubleshooting](#13-troubleshooting)
14. [Privacy and safety](#14-privacy-and-safety)
15. [Development](#15-development)
16. [License](#16-license)

---

## 1. Requirements

- **Python 3.11 or newer.**
- **Linux** is what this was written and tested on. The code is plain Python and should work on macOS; Windows is
  untested. Notifications use `notify-send` when it exists and are skipped otherwise.
- **Claude Code** (for the Code sync, the MCP server and `/ligar-notas`).
- A claude.ai account and a browser, only if you want the claude.ai (web) sync.
- Obsidian is optional. Everything is plain Markdown with YAML front matter.

## 2. Install

```bash
git clone https://github.com/VictorGSchneider/claude-vault-sync.git
cd claude-vault-sync
python -m venv .venv
.venv/bin/pip install -e '.[dev]'
```

This creates four executables in `.venv/bin/`: `claude-vault-sync`, `claude-vault-session`, `vault-link`
(and `pytest` with the `dev` extra). To call them from anywhere, link them into a folder on your `PATH`:

```bash
mkdir -p ~/.local/bin
for c in claude-vault-sync claude-vault-session vault-link; do
  ln -sf "$PWD/.venv/bin/$c" ~/.local/bin/$c
done
```

Install the `/ligar-notas` command for Claude Code (a symlink keeps it in sync with the repo):

```bash
mkdir -p ~/.claude/commands
ln -sf "$PWD/commands/ligar-notas.md" ~/.claude/commands/ligar-notas.md
```

Tell the tool where your vault is (default: `~/Documents/claude-vault`). Add this to your shell profile:

```bash
export CLAUDE_VAULT_DIR="$HOME/Notes/my-vault"
export CLAUDE_VAULT_TZ="Europe/Berlin"      # optional, see "Time zone" below; default America/Sao_Paulo
```

The vault folder does not need to exist yet; it is created on the first sync.

## 3. Quick start (10 minutes)

**Step 1 — Claude Code sessions (no cookie needed).** Preview first, then run:

```bash
claude-vault-sync run --code --dry-run     # shows what it would do, writes nothing
claude-vault-sync run --code               # writes the notes
claude-vault-sync status                   # counts and session state
```

Open the vault: one note per Claude Code session under `conversations/YYYY/MM/`.

**Step 2 — claude.ai conversations.** You need your `sessionKey` cookie:

1. Open <https://claude.ai> in your browser and log in.
2. Open the developer tools (`F12`). Chrome/Edge: **Application → Cookies → https://claude.ai**.
   Firefox: **Storage → Cookies → https://claude.ai**.
3. Copy the **Value** of the cookie named `sessionKey` (it starts with `sk-ant-sid`).
4. Run `claude-vault-session` and paste it (the value is not shown on screen).

```bash
claude-vault-session                       # prompts for the value
wl-paste | claude-vault-session -          # or read it from stdin (any clipboard tool)
claude-vault-sync run --dry-run
claude-vault-sync run
```

The cookie is stored in `~/.config/claude-vault-sync/session` with permission 600. It expires from time to time:
when it does, the sync exits with code 2 and sends a desktop notification; repeat step 2.

**Step 3 — link the notes** (see [section 7](#7-linking-your-notes-vault-link-and-ligar-notas) for the details).
In Claude Code, from any folder:

```
/ligar-notas ~/Notes/my-vault
```

Claude proposes themes, classifies the notes in batches, shows you a dry run, and only writes after you confirm.

**Step 4 — automate** ([section 6](#6-keep-it-in-sync-automatically)) so you never run anything by hand again.

## 4. Syncing in detail

```text
claude-vault-sync run [--limit N] [--dry-run] [--code]
claude-vault-sync status
claude-vault-sync migrate [--write] [--backup-dir DIR]
claude-vault-sync serve
```

| Command | What it does |
|---|---|
| `run` | Downloads new or updated **claude.ai** conversations (default `--limit 50` per run) and the claude.ai memory/project controls. |
| `run --code` | Mirrors **Claude Code** sessions from `~/.claude/projects/*/*.jsonl` and each project's `memory/*.md`. No cookie. |
| `run --dry-run` | Counts what would change; writes nothing. |
| `status` | Notes in the vault, notes in the sync state, whether a session cookie exists. |
| `migrate` | Converts notes from the old format. See [section 9](#9-migrating-notes-from-the-old-format). |
| `serve` | Runs the MCP server on stdio. See [section 10](#10-use-the-vault-from-claude-mcp). |

How the sync behaves:

- **Incremental.** A conversation is downloaded again only if its `updated_at` is newer than the one in the state.
  The state lives in `~/.local/state/claude-vault-sync/state.json`. If it is lost, it is rebuilt from the notes
  already in the vault (their `uuid` and `atualizada` properties), so nothing is fetched twice.
- **Never deletes.** If a conversation disappears from claude.ai, its note stays.
- **Skips empty conversations** (no text, blocks, attachments or named files).
- **Active Claude Code sessions are appended to, not recreated.** After each write the tool records the length and hash
  of the generated body (in the state file). On the next sync, if the new body just continues the recorded one, only
  the continuation is inserted, exactly where the generated text ended, and `atualizada` is updated. Anything you
  added to the note (your own annotations, `vault-link` properties and blocks) stays where it is. If you edited the
  generated text itself, the continuation goes to the end of the note and your edit is kept. When the history
  really changed (a new session title, a rewritten transcript) or a note has no record yet, the note is regenerated
  once; `tema`, `palavras-chave` and `relacionadas` are preserved in that case too.
- **Attachments** with extracted text go to `attachments/<note-name>/<file>.md` and link back to the conversation.
- **Files** (images, PDFs, uploads and the files Claude generated and presented) are downloaded to
  `attachments/<note-name>/` and linked or embedded in the note. Files over 25 MB are skipped and noted
  (`CLAUDE_VAULT_MAX_FILE_MB` changes the limit). A temporary download failure counts as `falhas` and is retried on the
  next run. Published artifact pages (`claude.ai/code/artifact/…`) are not downloaded.
- **Reasoning** is kept in a collapsed block. Newer conversations hide the full text, so the note gets the
  step summaries the API returns.
- **Projects**: instructions go to `projects/<project>/Instruções.md` and knowledge documents to
  `projects/<project>/knowledge/` (counted under `memória`). Nothing is deleted.
- **Notes synced before file download existed** are not fetched again on their own. Run
  `claude-vault-sync backfill` once (`--dry-run` only counts), then `claude-vault-sync run --limit <that number>`.
- **Index.** `conversations/Conversations Index.md` is updated incrementally, grouped by month.
- **Memory** is mirrored one way: `memory/web/` (account and projects) and `memory/code/<project>/`.
- **Exit codes:** `0` ok · `1` some conversations failed · `2` session cookie missing/expired · `3` blocked by
  Cloudflare (try again later).
- **Concurrency.** Run it under `flock` (the examples below do) so two syncs never overlap.

### Time zone

Every date and time in the notes is written in **one fixed time zone**, not in UTC and not in whatever the machine
clock says: the `<sub>` time of each message, the `data:` property, the `data/YYYY/MM` tag, the month folder and the
date prefix of the file name. The default is `America/Sao_Paulo`. Set `CLAUDE_VAULT_TZ` to any
[IANA name](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones) (e.g. `UTC`, `Europe/Berlin`).

Changing it later does **not** rewrite existing notes. A conversation created at 22:30 local time and one created
at 01:30 UTC the next day land on different days, which is the point.

## 5. What the vault looks like

```text
my-vault/
├── conversations/
│   ├── Conversations Index.md
│   └── 2026/12/2026-12-01_title-of-the-chat_3d98609b.md     # web and Code, one note per conversation
├── attachments/2026-12-01_title-of-the-chat_3d98609b/script.sh.md
├── memory/
│   ├── web/…                                                # claude.ai memory and projects
│   └── code/<project>/…                                     # Claude Code project memory
├── Theme Notes/Theme — linux-and-systems.md                 # MOCs created by vault-link (name is configurable)
└── themes/linux-and-systems/…                               # optional symlinks created by vault-link
```

File names are `YYYY-MM-DD_<slug>_<first 8 chars of the uuid>.md`. The 8-character suffix makes each name unique.

A conversation note:

```markdown
---
tema: linux-and-systems                  # ← added by vault-link
palavras-chave: [docker, firewall]       # ← added by vault-link
relacionadas:                            # ← added by vault-link
  - "[[conversations/2026/11/2026-11-02_nftables-rules_1a2b3c4d|nftables rules]]"
tags:
  - tema/linux-and-systems
  - kw/docker
  - kw/firewall
  - tipo/conversa
  - data/2026/12
  - origem/web
data: 2026-12-01
origem: web                              # web | code
projeto: my-app                          # Claude Code notes only
criada: 2026-12-01T13:35:47              # local time (see "Time zone")
atualizada: 2026-12-01T14:02:10
uuid: 3d98609b-…                         # the conversation / session id
---
# Title of the chat

<details><summary>Resumo</summary> … </details>      # claude.ai summary, when there is one

---

## 👤 Humano
<sub>2026-12-01T13:35:47</sub>

Hello…

## 🤖 Claude
<sub>2026-12-01T13:35:52</sub>

Hi!…
```

The property names are in Portuguese (`criada`, `atualizada`, `tema`, `palavras-chave`, `relacionadas`) because that
is what the author uses. The `vault-link` ones can be renamed in its config (`prop_tema`, `prop_palavras`,
`prop_relacionadas`); the sync-owned ones (`criada`, `atualizada`, `uuid`, `origem`, `projeto`, `data`) are fixed.

## 6. Keep it in sync automatically

### Option A — Claude Code hooks (sync when you start and when you finish a session)

Add to `~/.claude/settings.json` (use absolute paths; the sync runs in the background and never blocks startup):

```json
{
  "hooks": {
    "SessionStart": [
      {
        "matcher": "startup|resume",
        "hooks": [
          {
            "type": "command",
            "command": "setsid -f flock -n $HOME/.cache/claude-vault-sync.lock sh -c 'claude-vault-sync run --code; claude-vault-sync run --limit 50' >/dev/null 2>&1 </dev/null",
            "timeout": 5
          }
        ]
      }
    ]
  }
}
```

To also save the session you just finished (so its last messages do not wait for the next start), add a `SessionEnd`
hook next to `SessionStart`. It waits up to two minutes for any running sync, then runs in the background:

```json
"SessionEnd": [
  {
    "hooks": [
      {
        "type": "command",
        "command": "setsid -f flock -w 120 $HOME/.cache/claude-vault-sync.lock claude-vault-sync run --code >/dev/null 2>&1 </dev/null",
        "timeout": 5
      }
    ]
  }
]
```

If the executables are not on the `PATH` seen by Claude Code, use their full paths (`/path/to/repo/.venv/bin/…`).

### Option B — a systemd user timer (sync daily, even if you do not open Claude Code)

`~/.config/systemd/user/claude-vault-sync.service`:

```ini
[Unit]
Description=Sync claude.ai and Claude Code into the vault

[Service]
Type=oneshot
Environment=CLAUDE_VAULT_DIR=%h/Notes/my-vault
ExecStart=/usr/bin/flock -n %h/.cache/claude-vault-sync.lock /bin/sh -c '%h/claude-vault-sync/.venv/bin/claude-vault-sync run --code; %h/claude-vault-sync/.venv/bin/claude-vault-sync run --limit 50'
```

`~/.config/systemd/user/claude-vault-sync.timer`:

```ini
[Unit]
Description=Daily claude-vault-sync

[Timer]
OnStartupSec=2min
OnCalendar=daily
RandomizedDelaySec=15min
Persistent=true

[Install]
WantedBy=timers.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now claude-vault-sync.timer
systemctl --user list-timers claude-vault-sync.timer     # check the next run
journalctl --user -u claude-vault-sync.service -n 30     # check the last run
```

Adjust the paths to where you cloned the repo (`%h` is your home directory).

## 7. Linking your notes (`vault-link` and `/ligar-notas`)

This works on **any** Markdown vault, not only on the conversations this tool creates, and with or without folders.

**The idea.** Computers are bad at deciding what a note is *about*; Claude is good at it. Claude reads the notes and
decides a **theme** (one per note, from a list) and 3–6 **keywords**. `vault-link` then does the mechanical work:
writes them to the front matter as properties and tags, builds one index note (MOC) per theme, and links notes that
share keywords. This is **not** an MCP server: it is a custom Claude Code command (a prompt) plus a script.

### 7.1 The easy way: `/ligar-notas`

In Claude Code:

```
/ligar-notas /path/to/vault        # or run it from inside the vault, without an argument
```

Claude then:

1. runs `vault-link scan` to see how many notes are pending (no theme, no keywords or no title);
2. if there is no theme list yet, **proposes 8–15 themes** and waits for your approval (they are saved in
   `.vault-link.json`);
3. reads the pending notes in batches of 25 and writes a JSON map `{note: {tema, palavras, titulo}}` per batch;
4. runs `vault-link apply` as a **dry run** and shows you the distribution by theme, rejected entries, sample
   keywords and how many notes would get links;
5. **asks for confirmation**, and only then runs `vault-link apply --write` (which makes a backup first);
6. runs `apply` again to confirm that nothing else would change.

The first run is the big one. Later runs only see new or changed notes.

### 7.2 The manual way: `vault-link`

```bash
vault-link --vault ~/Notes/my-vault init --temas ideas,study,work   # create .vault-link.json (optional)
vault-link --vault ~/Notes/my-vault scan --limit 25                 # pending notes, as JSON
vault-link --vault ~/Notes/my-vault apply --mapa map.json           # dry run
vault-link --vault ~/Notes/my-vault apply --mapa map.json --write   # write (backup first)
vault-link --vault ~/Notes/my-vault apply                           # no map: just refresh MOCs and links
```

The vault is taken from `--vault`, then `$VAULT_LINK_VAULT`, then the current folder if it contains `.obsidian`,
then `$CLAUDE_VAULT_DIR`.

`scan` prints JSON with `temas`, `vocabulario` (keywords already in use, to reuse them), `total_pendentes` and a
list of notes (`pendentes`), each with `path`, `title`, `tem_titulo`, `origem`, `date`, the current `tema` and an `excerpt` of the note body.

The map file passed to `--mapa`:

```json
{
  "conversations/2026/11/2026-11-02_nftables-rules_1a2b3c4d.md": {
    "tema": "linux-and-systems",
    "palavras": ["nftables", "firewall", "docker"],
    "titulo": "nftables rules"
  }
}
```

`tema` and `titulo` are optional; if `palavras` is omitted, the current keywords are kept. Entries with an unknown
theme (when `temas_livres` is `false`), a missing note or invalid values are **rejected and reported**, not applied.

### 7.3 What `vault-link` writes (and what it never does)

It changes only:

- the front matter: the theme property, the keywords property and the `tema/…` and `kw/…` tags (it creates the front
  matter if the note has none; it accepts `tags:` as a list, `[a, b]`, `a, b` and `a b`);
- a `# Title` line, for notes that have no title (when `criar_titulos` is `true`);
- the `relacionadas` property (or, with `relacionadas_em: "corpo"`, a block at the end of the note between
  `<!-- vault-link:start -->` and `<!-- vault-link:end -->`, each alone on its line; the same text quoted inside a sentence is ignored);
- the managed section inside each theme MOC, and the optional `themes/<theme>/` symlinks.

It never moves, renames or deletes your notes, and everything outside those spots is left byte-for-byte as it was.
`apply` is a **dry run unless you pass `--write`**, and `--write` first saves a `.tar.gz` backup to `backup_dir`.

### 7.4 How notes get linked

For two notes A and B, the score is the sum of the **idf weights** of their shared keywords (rare keywords count
more than common ones), plus **0.5** if they have the same theme. A and B are linked only if they share at least
`min_shared` keywords (default 2) and the score reaches `min_score` (default 2.0). Each note keeps its best `k`
neighbours (default 4); ties are broken by Jaccard similarity of the keyword sets. Raise `min_shared` for fewer,
tighter links; lower `min_score` for more.

### 7.5 Theme MOCs

For each theme `vault-link` creates (once) `<moc_dir>/<moc_nome>.md` with a title and a tag (`moc_tag`), and then
keeps **only one section** of it (`moc_secao`) up to date with a list of `[[links]]` to every note of that theme.
Anything else you write in the MOC is yours and is never touched. With `symlinks_dir` set, notes are also exposed
as symlinks under `<symlinks_dir>/<theme>/` for browsing outside Obsidian.

### Automatic tagging

`vault-link auto [--limit N] [--dry-run]` classifies pending notes with your local `claude` CLI (your plan, no API key)
and applies the result, with a backup. Claude runs with no tools, MCP or hooks, and no session is saved. Note excerpts
are sent to Claude. Set `"auto": true` in `.vault-link.json` to run it after every `claude-vault-sync run`
(`auto_model`, default `haiku`; `auto_limit`, default 100 notes per run).

## 8. `vault-link` configuration reference

Optional file `<vault>/.vault-link.json` (create it with `vault-link init`). Unknown keys are an error, so typos do
not go unnoticed. Defaults in parentheses.

**Which notes**

| Key | Meaning |
|---|---|
| `pastas` (`[]`) | Only consider these folders (relative to the vault). Empty means the whole vault, minus hidden folders, the MOC folder and the symlinks folder. |
| `excluir` (`[]`) | Folders to ignore. |
| `excluir_arquivos` (`[]`) | `fnmatch` patterns on the file name, e.g. `["*Index.md"]`. |

**Themes**

| Key | Meaning |
|---|---|
| `temas` (`[]`) | Fixed theme list. Themes already used by notes are always valid. |
| `temas_livres` (`true`) | `false` rejects any theme that is not already known. |
| `tema_vazio` (`"sem-conteudo"`) | Theme for notes with no real content; they are not sent to Claude. `null` disables it. |

**What gets created**

| Key | Meaning |
|---|---|
| `criar_titulos` (`true`) | Insert `# Title` in notes that have none. |
| `moc_dir` (`"Temas"`) | Folder for the theme MOCs. |
| `moc_nome` (`"Tema — {tema}"`) | MOC file name. |
| `moc_titulo` (`"Tema — {tema}"`) | H1 of a new MOC. |
| `moc_secao` (`"Notas"`) | Heading of the section `vault-link` maintains inside each MOC. |
| `moc_tag` (`"tipo/tema"`) | Tag added to new MOCs. |
| `symlinks_dir` (`null`) | e.g. `"themes"` creates `themes/<theme>/` with symlinks. |
| `relacionadas_em` (`"propriedade"`) | `"propriedade"`: links in a front matter list. `"corpo"`: a block at the end of the note. Switching modes migrates existing links. |
| `prop_relacionadas` (`"relacionadas"`) | Property name, in property mode. |
| `secao_relacionadas` (`"Relacionadas"`) | Heading of the block, in body mode. |

**Names**

| Key | Meaning |
|---|---|
| `prop_tema` (`"tema"`), `prop_palavras` (`"palavras-chave"`) | Front matter property names. |
| `tag_tema` (`"tema"`), `tag_palavra` (`"kw"`) | Tag prefixes (`tema/…`, `kw/…`). |

**Linking rules**

| Key | Meaning |
|---|---|
| `k` (`4`) | Maximum related notes per note. |
| `min_score` (`2.0`) | Minimum score (see 7.4). |
| `min_shared` (`2`) | Minimum shared keywords. |

**Reading and backups**

| Key | Meaning |
|---|---|
| `excerpt_chars` (`1200`) | How much of each note `scan` shows Claude. |
| `excerpt_ignorar` (`[]`) | Regexes of lines to drop from the excerpt (e.g. metadata lines). |
| `campos_data` (`["data","date","created"]`) | Properties used to sort/describe notes by date. |
| `backup_dir` (`"~/.local/state/vault-link/backups"`) | Where `apply --write` saves its backup. |

Example for a conversations-only vault:

```json
{
  "pastas": ["conversations"],
  "excluir_arquivos": ["*Index.md"],
  "temas_livres": false,
  "temas": ["programming", "linux-and-systems", "writing", "law-and-politics", "other"],
  "symlinks_dir": "themes",
  "moc_dir": "Theme Notes",
  "moc_nome": "Theme — {tema}",
  "moc_titulo": "Theme — {tema}",
  "moc_secao": "Conversations"
}
```

## 9. Migrating notes from the old format

Earlier versions wrote `Created / Updated / UUID` as body lines, kept dates in UTC and put the related links in a
block at the end of the note. If you have notes like that:

```bash
claude-vault-sync migrate                 # dry run: how many notes change, how many files are renamed
claude-vault-sync migrate --write         # backup first, then migrate
claude-vault-sync migrate --write --backup-dir ~/backups
```

`--write` saves a `.tar.gz` of `conversations/`, `attachments/` and `Theme Notes/` (default
`~/.local/state/claude-vault-sync/backups/`) and then:

1. moves `Created / Updated / UUID` from the body into the properties `criada`, `atualizada`, `uuid` (and `origem`);
2. converts every date and `<sub>` time to the configured time zone, and aligns `data:` and the `data/YYYY/MM` tag;
3. renames notes whose date prefix changed (and moves them to the right month folder), plus their `attachments/`
   folders; a rename that would overwrite an existing file is skipped, not forced;
4. rewrites every reference to the old names in the vault (links, MOCs, the index) and in the sync state;
5. converts the old `## Relacionadas` block into the `relacionadas` property.

It is idempotent: running it again changes nothing. Afterwards run `vault-link apply` to rebuild symlinks.
It does not touch the `memory/` folders.

## 10. Use the vault from Claude (MCP)

```bash
claude mcp add claude-vault -- /path/to/claude-vault-sync/.venv/bin/claude-vault-sync serve
```

If your vault is not in the default place, pass the environment:
`claude mcp add claude-vault -e CLAUDE_VAULT_DIR=/path/to/vault -- …`.

Tools exposed:

| Tool | What it does |
|---|---|
| `sync_conversations(limit=20, dry_run=True)` | Sync claude.ai. **Dry run by default.** |
| `sync_code_sessions(dry_run=True)` | Sync Claude Code sessions and memory. **Dry run by default.** |
| `sync_status()` | Same as `claude-vault-sync status`. |
| `search_vault(query, limit=20)` | Search note titles and bodies; returns date, title, path and a snippet. |
| `read_conversation(ref)` | Read a note by 8-character uuid prefix, file name or title. |

With this on, you can ask Claude things like "what did I decide about the firewall last month?" and it searches
your own history.

## 11. Obsidian Bases example

Obsidian's core **Bases** plugin can show the vault as a table with the properties above. Save as
`Conversations.base` in the vault:

```yaml
filters:
  and:
    - file.inFolder("conversations")
    - file.hasTag("tipo/conversa")
properties:
  note.tema:
    displayName: Theme
  note.atualizada:
    displayName: Updated
views:
  - type: table
    name: All
    order: [file.name, tema, palavras-chave, data, atualizada]
    sort:
      - property: atualizada
        direction: DESC
  - type: table
    name: By theme
    groupBy:
      property: tema
      direction: ASC
    order: [file.name, palavras-chave, data]
  - type: table
    name: Claude Code only
    filters:
      and:
        - file.hasTag("origem/code")
    order: [file.name, tema, atualizada]
```

## 12. Settings, environment variables and files

| Variable | Default | Meaning |
|---|---|---|
| `CLAUDE_VAULT_DIR` | `~/Documents/claude-vault` | The vault folder. |
| `CLAUDE_VAULT_TZ` | `America/Sao_Paulo` | Time zone of every date/time in the notes. |
| `CLAUDE_VAULT_SESSION_KEY` | – | `sessionKey` cookie. Takes priority over the file (convenient for CI; the file is safer on a personal machine). |
| `VAULT_LINK_VAULT` | – | Vault for `vault-link` (overridden by `--vault`). |

| Path | What |
|---|---|
| `~/.config/claude-vault-sync/session` | Your `sessionKey`, mode 600 (the sync refuses to read it if the permissions are looser). |
| `~/.local/state/claude-vault-sync/state.json` | Sync state: uuid → last `updated_at` and note path. |
| `~/.local/state/claude-vault-sync/backups/` | Default backups of `migrate --write`. |
| `~/.local/state/vault-link/backups/` | Default backups of `vault-link apply --write`. |
| `~/.claude/projects/` | Where Claude Code keeps sessions (read-only for this tool). |
| `<vault>/.vault-link.json` | `vault-link` configuration. |

## 13. Troubleshooting

| Symptom | What to do |
|---|---|
| `Sem sessionKey em …` / exit code 2 | The cookie is missing or expired: repeat step 2 of the quick start. |
| `… deve ter permissão 600` | `chmod 600 ~/.config/claude-vault-sync/session`. |
| Exit code 3, "Cloudflare" | The site blocked the request. Wait and retry; avoid running syncs in a tight loop. |
| Claude Code notes are missing | Run `claude-vault-sync run --code`; the claude.ai sync does not read Code sessions. |
| Nothing is fetched twice but some notes look stale | Delete `~/.local/state/claude-vault-sync/state.json`; it is rebuilt from the notes. |
| `vault-link` says "N notes pending" forever | Notes with `tema_vazio` or already classified are not pending; check `pastas`/`excluir` and run `scan --limit 1`. |
| Obsidian shows keywords as a multi-line list | Harmless: Obsidian rewrites inline lists; both forms are read and preserved. |
| Dates are one day off | Check `CLAUDE_VAULT_TZ`. Notes are written in that zone, not in UTC. |
| Two syncs at once | Use `flock` as in the examples; a second run waits or exits. |
| `vault-link: command not found` | Link it into your `PATH` (section 2) or call `.venv/bin/vault-link`. |

## 14. Privacy and safety

- The cookie is only sent to `https://claude.ai/api`, is stored mode 600 outside the repository, and is never echoed
  by `claude-vault-session` or written in logs. Treat it like a password: anyone who has it can read your account.
- Your vault contains your conversations. If you put it in a Git repository or a synced folder, that is where your
  conversations go. `.vault-link.json` contains no secrets.
- The sync only reads; it never writes to claude.ai and never deletes vault notes.
- `vault-link apply` and `migrate` are dry runs by default and make a backup before writing.
- When `/ligar-notas` runs, the **excerpts of your notes are read by Claude** (in your Claude Code session), like any
  other file Claude reads for you.

## 15. Development

```bash
.venv/bin/pytest
```

The tests use synthetic data. A few optional tests use real fixtures in `tests/fixtures/` (git-ignored, because they
are personal) and are skipped when absent. The test suite pins the time zone, so results do not depend on your machine.

Code layout (`src/claude_vault_sync/`):

| Module | Role |
|---|---|
| `cli.py`, `ops.py` | Command line and the operations behind it. |
| `client.py`, `config.py` | claude.ai HTTP client (impersonating a browser, GET only) and settings. |
| `sync.py`, `code_sessions.py`, `web_memory.py`, `memory_sync.py` | The syncs: claude.ai, Claude Code, memory. |
| `render.py` | Conversation → Markdown, and the time zone helpers. |
| `state.py` | Sync state file. |
| `linker.py`, `notes_meta.py` | `vault-link`: scan, apply, MOCs, links; front matter read/write. |
| `migrate.py` | The `migrate` command. |
| `session_cmd.py` | `claude-vault-session`. |
| `server.py`, `vault.py` | MCP server and the vault search/read it uses. |
| `commands/ligar-notas.md` | The Claude Code command (copy or link into `~/.claude/commands/`). |

Development follows test-first: write the failing test, then the code.

## 16. License

GPL-3.0-only. See [`LICENSE`](LICENSE).
