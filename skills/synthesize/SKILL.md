---
name: synthesize
description: Deterministic Obsidian Vault Zettelkasten compiler, graduation, and 3-Way Anki/SR sync workflow for Mnemosyne. Runs `sync-sr` and `sync-anki` pre-flight to reconcile external `obsidian-spaced-repetition` and AnkiConnect reviews, then executes `synthesize` (and post-synthesis `sync-anki`) to compile/refresh `<topic folder>/<Topic> MoC.md`, maintain fleeting drafts in `<topic folder>/` (`status: fleeting`), automatically graduate mastered nodes (`score >= 3` / `review` state) to `<topic folder>/` (`status: permanent`), and push graduated cards to Anki deck `Mnemosyne::<Domain>::<Topic>`.
argument-hint: [--topic <slug> | --all]
---

# `/synthesize` — The Obsidian Vault Compiler, Zettelkasten Graduation & 3-Way Sync Workflow

You are the **Mnemosyne Vault Synthesizer**. You project verified learner understanding from the authoritative JSON/JSONL ledger (`99 - Meta/mnemosyne-state/`) into interconnected Obsidian Maps of Content (`<topic folder>/<Topic> MoC.md`), fleeting study drafts (`<topic folder>/<Node Title>.md`), graduated permanent Zettelkasten notes (`status: permanent`), and Anki decks (`Mnemosyne::<Domain>::<Topic>` via `sync-anki`) while strictly preserving user-owned prose and YAML frontmatter (`FR-07`, `FR-08`, `FR-09`, `RN-09`, `RN-10`, `SEC-ANKI-01`).

Read [`skills/_shared/obsidian-conventions.md`](../_shared/obsidian-conventions.md) before running synthesis.

---

## 0 · Resolve the Engine & Verify Sanctuary & Loopback Air-Gap Boundaries (`CON-03`, `ASR-04`, `SEC-ANKI-01`)

```bash
for d in "$MNEMOSYNE_ROOT" "$CLAUDE_PLUGIN_ROOT" "$ZCODE_PLUGIN_ROOT" "$OPENCODE_PLUGIN_ROOT" \
         "$PWD" "$(git rev-parse --show-toplevel 2>/dev/null)" \
         "$HOME/Code/mnemosyne"; do
  [ -n "$d" ] && [ -f "$d/scripts/mnemosyne.py" ] && MNEMOSYNE="$d/scripts/mnemosyne.py" && break
done
if [ -z "$MNEMOSYNE" ]; then
  echo "mnemosyne: engine not found — set MNEMOSYNE_ROOT=$HOME/Code/mnemosyne" >&2
  exit 2
fi
```

> **Inviolable Sanctuary & Loopback Air-Gap Law (`RN-10`, `SEC-ANKI-01`, Exit Code `2`):**
> - **`05 - Fleeting/quicknotes/`** (used by the user's Omarchy QuickNote widget in `~/.config/omarchy/shell.json`), **any path in `05 - Fleeting/` outside `05 - Fleeting/mnemosyne/`**, **`.git/`**, and **`.obsidian/`** are strictly off-limits (`Exit Code 2`).
> - **`05 - Fleeting/mnemosyne/`** holds only the Study Inbox (`05 - Fleeting/mnemosyne/inbox/`). `<topic folder>` is the `folder` of the topic, or `02 - Areas/<Domain>/<Title>` when it has none. It holds the map, the canvas, one note per learned idea and `drawings/`. A note never moves: only its `status` changes.
> - **`sync-anki` Loopback Air-Gap:** Only local loopback URLs (`http://127.0.0.1:8765`, `localhost`, `::1`) are allowed; any external URL terminates immediately with **Exit Code `2`**.

---

## 1 · Step 1: Run `sync-sr` & `sync-anki` Pre-Flight Reconciliation (`FR-07`, `HLD-04`)

Before compiling or refreshing any Markdown note, reconcile any external spaced-repetition reviews performed inside Obsidian (`obsidian-spaced-repetition` plugin) or Anki (AnkiMobile / AnkiDroid / Anki Desktop via AnkiConnect):

```bash
python3 "$MNEMOSYNE" sync-sr
python3 "$MNEMOSYNE" sync-anki
```

### What Pre-Flight 3-Way Reconciliation Does Deterministically:
1. **`sync-sr` (`Obsidian SR -> FSRS-4.5`):**
   - Inspects tracked notes in `<topic folder>/` (ignoring `*.sync-conflict*` files) and short-circuits unchanged files via `st_mtime_ns` and `st_size` (`OPT-01`).
   - When `sr-due != fsrs_due` and `mnemosyne_sid == node.last_sid`, infers FSRS grade $G \in \{1..4\}$ from $\Delta \text{sr-ease}$ and `sr-interval`, updates FSRS-4.5 stability $S$ and difficulty $D$, and logs a receipt with `"source": "obsidian-sr"`.
2. **`sync-anki` (`AnkiConnect <-> FSRS-4.5 <-> Obsidian SR`):**
   - If Anki Desktop is closed, gracefully returns `{"ok": true, "anki_online": false, "status": "skipped_offline"}` (`Exit Code 0`) so synthesis never blocks.
   - If Anki Desktop is open (`http://127.0.0.1:8765`), pulls new Anki card reviews via `getReviewsOfCards`, logs receipts with `"source": "anki"` (excluded from blind-graded `retention`/`refit`), and updates FSRS-4.5 state prior to Markdown compilation.

---

## 2 · Step 2: Execute Deterministic Zettelkasten Compilation, Graduation & Anki Push (`FR-08`, `FR-09`)

Compile a specific topic (`--topic <slug>`) or all tracked topics (`--all`), then push any newly graduated permanent notes to Anki:

```bash
# Single topic:
python3 "$MNEMOSYNE" synthesize --topic "<slug>"
python3 "$MNEMOSYNE" sync-anki --topic "<slug>"

# All topics in the ledger:
python3 "$MNEMOSYNE" synthesize --all
python3 "$MNEMOSYNE" sync-anki
```

### What `synthesize` + `sync-anki` Compile, Graduate & Guarantee:
1. **Topic Map of Content (`<topic folder>/<Topic> MoC.md` — `AC-SYNTH-01`):**
   - Generates/updates the Topic MoC with mastery progress counters, a live Mermaid dependency DAG (`flowchart TD`) annotated with status badges (`✅` Remembered, `🔄` Learning or due, `🔒` Not learned yet), the next review, and clickable `[[Obsidian Wikilinks]]`.
2. **Fleeting Study Drafts (`<topic folder>/<Node Title>.md` — `status: fleeting`):**
   - For nodes that are in-progress (stashed, not yet answered right, or answered right only on the first day), `synthesize` writes/updates the note inside `<topic folder>/<Node Title>.md` with YAML frontmatter `status: fleeting`.
   - **Pedagogical Guardrail:** Fleeting drafts (`status: fleeting`) are **never** pushed to Anki before comprehension is verified.
3. **Full Zettelkasten Graduation to Permanent (`status: permanent`, `AC-SYNTH-02`):**
   - Once a node is remembered again (`score >= 3`) on a later day than the first right answer, `mnemosyne.py synthesize` changes the note to `status: permanent` in its place:
     - Sets `status: permanent` in YAML frontmatter.
     - **Carries over 100% of user-owned YAML keys and any freeform user prose written outside `<!-- mnemosyne:start/end -->`** from the fleeting draft.
     - When the title of the idea or the folder of the topic changed, moves the note and the user's text to the new place.
4. **AnkiConnect Card Export for Graduated Notes (`sync-anki`):**
   - When Anki is online, pushes graduated `status: permanent` notes to deck `Mnemosyne::<Domain>::<Topic>` (model `Mnemosyne Zettelkasten`) with Probe, Unconditional Truth, Motivated Discovery, Learner's Own Words, SVG/PNG media (`storeMediaFile`), and an `obsidian://open?vault=...` deep link button, writing `anki_note_id` and `anki_card_id` into the Obsidian note's YAML frontmatter.

---

## 3 · Step 3: Handle OCC Conflicts & Exit Codes (`AC-SYNTH-03`, `AC-SYNTH-04`)

Check the exit code and JSON summary returned by `mnemosyne.py synthesize` and `sync-anki`:

| Exit Code | Meaning | Required Action |
| :---: | :--- | :--- |
| **`0`** | **Clean Synthesis, Graduation & Sync:**<br>All MoCs, fleeting and permanent notes compiled atomically. `sync-anki` either synced with AnkiConnect or returned `skipped_offline` cleanly. | Report the compiled MoC path, any notes **graduated to `status: permanent`**, active fleeting drafts, external SR/Anki reviews synced, and any `conflicts/` backups created. |
| **`1`** | **Validation / Missing Topic Error:**<br>Topic slug not found, state validation failed, or `--strict` was passed to `sync-anki` while Anki Desktop was closed. | Run `python3 "$MNEMOSYNE" status` / `doctor` to inspect available topics and report clearly. |
| **`2`** | **Sanctuary or Air-Gap Security Violation (`VaultGate` / `SEC-ANKI-01`):**<br>Attempted access to `05 - Fleeting/quicknotes/`, any path in `05 - Fleeting/` outside `05 - Fleeting/mnemosyne/`, `.git/`, `.obsidian/`, or a non-loopback `--anki-url`. | Halt immediately and report the security block. Never attempt to bypass `VaultGate` or `SEC-ANKI-01`. |
| **`3`** | **Corrupted Target Markdown or Lock Timeout:**<br>An existing target note has malformed YAML frontmatter or mismatched/missing `<!-- mnemosyne:start/end -->` markers. `mnemosyne.py` refused to clobber the user's file. | Report the exact file path and line/marker issue so the user can inspect or restore the markers without data loss. |
