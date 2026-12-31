# Mnemosyne (`v1.0.0`) — Obsidian-Native AI Study Engine & Cognitive Harness

> **Learn from Unconditional Truths. Derive by 3Blue1Brown Motivated Discovery. Verify via Blind Zero-Context Assessment. Schedule with Deterministic 3-Way FSRS-4.5 Sync (`Mnemosyne` $\leftrightarrow$ `obsidian-spaced-repetition` $\leftrightarrow$ `AnkiConnect`). Graduate from Fleeting Study Drafts into a Living Obsidian Zettelkasten.**

`mnemosyne` is an air-gapped, CLI-first, Obsidian-native AI Study Engine and Skills Harness that unifies the epistemological teaching philosophy of **`amosblomqvist/learn`** with the cognitive science, cryptographic claim-check blind grading, and FSRS-4.5 scheduling engine of **`nagisanzenin/engram`**.

---

## 1. System Architecture & C4 Component Topology

All state transitions, Study Inbox management (`inbox add` / `inbox list`), DAG validation, binary-search frontier bracketing, cryptographic Claim-Check stashing (`stash_sha256`), FSRS-4.5 mathematical scheduling, 3-Way Spaced Repetition reconciliation (`sync-sr` for `obsidian-spaced-repetition` + `sync-anki` for local AnkiConnect `http://127.0.0.1:8765`), Optimistic Concurrency Control (OCC), and graduation of notes (`status: fleeting` $\rightarrow$ `status: permanent`) are executed deterministically by a single zero-dependency Python 3.10+ standard-library CLI engine (`scripts/mnemosyne.py`).

```mermaid
flowchart TB
    subgraph Harness["5 Core Skills (skills/*/SKILL.md)"]
        Learn["/learn\nAcquisition, Inbox Triage & Frontier Probe"]
        Review["/review\nInterleaved Retrieval, 3-Way Sync & Lapse Re-Teach"]
        Visualize["/visualize\nTri-Modal Visual Director"]
        Synthesize["/synthesize\nZettelkasten Compiler, Graduation & Anki Sync"]
        Coach["/coach\n25-Min Study Plan, Inbox, Refit & Gold Audit"]
    end

    subgraph Agents["6 Context-Isolated Subagents (agents/*.md)"]
        Researcher["mnemosyne-researcher\nPrimary Source & Axiom Verifier"]
        Architect["mnemosyne-curriculum-architect\nFirst-Principles DAG Builder"]
        Assessor["mnemosyne-assessor\nZero-Context Blind Examiner"]
        MermaidMaker["mnemosyne-mermaid-maker\nNative Mermaid Topology Author"]
        SVGMaker["mnemosyne-svg-maker\nSpatial & Memory Layout SVG Author"]
        ArtifactSmith["mnemosyne-artifact-smith\nOffline CSP HTML Explorable Builder"]
    end

    subgraph Engine["Deterministic Python 3.10+ Core (scripts/mnemosyne.py — Stdlib Only)"]
        VaultGate["VaultGate Sanctuary & Loopback Guard\n(Hard Exit Code 2 on private folders, .git, .obsidian, non-loopback URLs)"]
        LockMgr["Re-Entrant POSIX PID Lock & Atomic I/O\n(.mnemosyne.lock + .mnemosyne_tmp_* + os.replace)"]
        DAGEngine["DAGEngine & Heavy-Path Binary Search\n(validate-dag, add-topic, next --frontier-of)"]
        StashEngine["Claim-Check Stash & Zero-Context Export\n(sid + stash_sha256 Verification)"]
        FSRSEngine["FSRS-4.5 Scheduler & 3-Way Sync Engine\n(W[0..16], Dose Caps, sync-sr & sync-anki)"]
        ASTEval["Safe AST Math Verifier\n(verify-expr: <=256 nodes, <=500ms, 5-Slip Check)"]
        MDCompiler["Span-Preserving YAML, Fleeting Drafts & Graduation Compiler\n(OCC st_mtime_ns + mnemosyne_body_hash)"]
    end

    subgraph Vault["Your notes folder"]
        Ledger[("Progress data (files or database)\nlearner-model.json, topics/*.json,\nreceipts/*.jsonl, stash.jsonl, conflicts/")]
        Attach[("Mnemosyne/attachments/\n<topic>-<node>.svg | -explorable.html")]
        FleetingMnem[("Mnemosyne/Inbox/\n(Study Seeds)")]
        MOCs[("topic folder/\n<Topic> MoC.md, <Topic>.canvas")]
        Notes[("topic folder/\n<Node Title>.md, drawings/\n(status: fleeting, then permanent)")]
        Sanctuary[("Private folders | .git/ | .obsidian/\n[INVIOLABLE SANCTUARY — EXIT CODE 2]")]
    end

    subgraph AnkiLocal["Local Anki Desktop + AnkiConnect (127.0.0.1:8765)"]
        AnkiDeck[("Deck: Mnemosyne::<Domain>::<Topic>\nModel: Mnemosyne Zettelkasten\n(Anki Desktop / AnkiMobile / AnkiDroid)")]
    end

    Learn --> Researcher & Architect & Assessor & Engine
    Review --> Assessor & Engine
    Visualize --> MermaidMaker & SVGMaker & ArtifactSmith & Engine
    Synthesize --> Engine
    Coach --> Assessor & Engine

    Engine --> VaultGate --> LockMgr
    LockMgr --> Ledger & Attach & FleetingMnem & MOCs & Notes
    FleetingMnem ==>|"Auto-Graduates when remembered on a later day\n(carries user prose, removes draft)"| Notes
    FSRSEngine <-->|"sync-anki (Loopback Only)\nGraduated Notes + SVG Media + Reviews"| AnkiDeck
    VaultGate -.->|"BLOCKED (sys.exit(2))"| Sanctuary
```

---

## 2. Repository Layout

```text
mnemosyne/
├── .claude-plugin/
│   └── plugin.json                          # Plugin manifest (v1.0.0)
├── .gitmodules                              # Git submodule: vault -> git@github.com:zatzk/Obsidian.git
├── .gitignore                               # Ignores .mnemosyne_tmp_*, .mnemosyne.lock, __pycache__/
├── README.md                                # Architecture, CLI reference, Vault & AnkiConnect guide
├── scripts/
│   ├── mnemosyne.py                         # Zero-dependency Python 3.10+ deterministic engine
│   ├── providers.py                         # How each AI is asked, and kept away from your files
│   ├── meaning.py                           # Search by meaning, off until you turn it on
│   ├── mnemosyne_storage.py                 # Progress data in SQLite or PostgreSQL, loaded only then
│   └── dock.py                              # Study Dock in which an AI plans, teaches and grades
├── skills/
│   ├── _shared/
│   │   ├── pedagogy.md                      # Unconditional Truths, 3B1B Discovery, Binary-Search Probe, 8-Beat Loop
│   │   ├── rubrics.md                       # 1-4 FSRS rubrics, produced:false cap (<=2), JSON schemas
│   │   ├── visual-routing.md                # Content-affordance matrix (Mermaid / SVG / Offline CSP HTML)
│   │   ├── obsidian-conventions.md          # Sanctuary Law (Exit 2), Fleeting Graduation, 3-Way SR/Anki Sync
│   │   ├── dialogue-grammar.md              # Companion reference for 8-Beat Dialogue Grammar
│   │   ├── rubric-contract.md               # Companion reference for Probe-Rubric Co-Authoring
│   │   ├── explorable-contract.md           # Companion reference for 7-Clause Explorable Contract
│   │   └── obsidian-frontmatter-spec.md     # Companion reference for 3-Way YAML Frontmatter & Graduation
│   ├── learn/SKILL.md                       # /learn workflow
│   ├── review/SKILL.md                      # /review workflow
│   ├── visualize/SKILL.md                   # /visualize workflow
│   ├── synthesize/SKILL.md                  # /synthesize workflow
│   └── coach/SKILL.md                       # /coach workflow
├── agents/
│   ├── mnemosyne-curriculum-architect.md    # First-principles DAG author & validator
│   ├── mnemosyne-researcher.md              # Isolated primary-source fact checker
│   ├── mnemosyne-assessor.md                # Blind Zero-Context Grader
│   ├── mnemosyne-mermaid-maker.md           # Validated native Mermaid diagram author
│   ├── mnemosyne-svg-maker.md               # Spatial/geometric SVG author & verifier
│   └── mnemosyne-artifact-smith.md          # Offline CSP-locked interactive HTML explorable builder
├── hooks/
│   ├── hooks.json                           # SessionStart hook registration
│   └── session-start.sh                     # Ambient due-review & stale-stash notifier
└── gold/
    └── assessor-gold.jsonl                  # >=258 calibrated & adversarial grading items for assessor-audit
```

---

## 3. Core Pedagogical & Engineering Guarantees (`RN-01` .. `RN-10`)

1. **Receipts or It Didn't Happen (`RN-01`):** No concept node transitions from `new` to `learning`/`review`, becomes a permanent note, exports to Anki (`sync-anki`), updates its FSRS schedule, or earns a `✅` mastery badge in an Obsidian MoC without a cryptographically verified append-only receipt (`sid` + `stash_sha256`).
2. **Strict Separation of Powers (`RN-02`):** The conversational tutor is forbidden from assigning FSRS-driving grades. `mnemosyne.py stash export-assessor --sid <SID>` emits a context-stripped JSON envelope containing *only* `{sid, stash_sha256, topic, node, kind, event_kind, node_kind, claim, probe, rubric, production, produced, confidence}` for the isolated `mnemosyne-assessor`. Furthermore, if `"produced": false` (learner asked to be told or did not generate independently), the score is hard-capped at `score <= 2` (`partial` / `hard`).
3. **Binary-Search Prerequisite Frontier Probing (`RN-03`):** Before teaching a strand, the tutor brackets the learner's prerequisite frontier (`floor` and `ceiling`) in $\le \lceil \log_2 N \rceil + 2$ probes via `next --frontier-of`.
4. **Unconditional Truths & 3Blue1Brown Motivated Discovery (`RN-04`):** Every DAG node and compiled Obsidian note anchors first on a caveat-free **Unconditional Truth** (universal statement or generative definition) and walks through **Motivated Discovery** (*Pain before Pill* $\rightarrow$ *Concrete Special Case* $\rightarrow$ *General Abstraction*).
5. **Pre-Feedback Confidence Integrity (`RN-05`):** Confidence (`1..4`) is captured immediately after the learner's verbatim production and strictly *before* any evaluative cue from the tutor.
6. **Probe-Rubric Co-Authoring & `probe_gap` (`RN-06`):** Every rubric criterion must be necessitated by `probe` alone, and zero criteria may mirror facts stated in the probe's stem.
7. **Knowledge-Kind Routing & Safe AST Math Verifier (`RN-07`, `FR-11`):** Concepts use Socratic/Contrast-First derivation; Procedures use the 4-step Worked-Example Ladder and deterministic verification via `mnemosyne.py verify-expr` (distinguishing execution `"slip"` floored at $G=2$ from `"conceptual"` lapse $G=1$); Facts (`arbitrary: true`) route to mnemonics + spacing.
8. **Tri-Modal Self-Verifying Visuals (`RN-08`):** Visual subagents cap render-and-inspect loops at 3 iterations: `mnemosyne-mermaid-maker` outputs native ```` ```mermaid ```` fences; `mnemosyne-svg-maker` outputs verified SVGs to `Mnemosyne/attachments/`; `mnemosyne-artifact-smith` outputs 100% offline CSP-locked HTML explorables to `Mnemosyne/attachments/`.
9. **3-Way Spaced Repetition Sync (`RN-09`, `ASR-05`, `SEC-ANKI-01`):** Bi-directional synchronization across **Mnemosyne FSRS-4.5**, **`obsidian-spaced-repetition`** (`sync-sr`), and **AnkiConnect** (`sync-anki` on `http://127.0.0.1:8765`).
10. **Inviolable Vault Sanctuary & Full Zettelkasten Graduation (`RN-10`, `CON-03`):**
    - `VaultGate` enforces a hard block (`sys.exit(2)`) on your private folders, `.git/`, and `.obsidian/`.
    - Everything Mnemosyne writes for you is in one `Mnemosyne/` folder, with the Study Inbox in `Mnemosyne/Inbox/`. Study notes live in `<topic folder>/<Node Title>.md` and change from `status: fleeting` to `status: permanent` upon passing blind assessment (`score >= 3`) again on a later day than the first right answer.

---

## 4. Where Things Are Kept, Private Folders & Zettelkasten Graduation

Nothing about your folders is built in. Choose them in the Study Dock (**Menu -> Folders**, where your desktop's own folder window opens) or on the command line:

```bash
python3 scripts/mnemosyne.py where                               # what is where
python3 scripts/mnemosyne.py where --notes ~/Documents/Notes     # any folder; an Obsidian vault too
python3 scripts/mnemosyne.py where --private Diary "Work/Clients" # never opened
python3 scripts/mnemosyne.py where --data sqlite:////home/you/mnemosyne.db
python3 scripts/mnemosyne.py where --data "postgresql://user:password@host/name"
python3 scripts/mnemosyne.py where --data ""                     # back to files with your notes
```

| What | Where it can be |
| :--- | :--- |
| **Notes** | A folder you choose. They are Markdown files, so Obsidian is welcome and not needed. |
| **Progress data** (schedules, answers, grades) | Files in `.mnemosyne/` inside the notes folder (default), files in another folder, a SQLite database, or PostgreSQL. PostgreSQL needs the `psycopg` 3 driver (`pip install 'psycopg[binary]'`); the rest needs nothing. |
| **Private folders** | Listed by you. A name alone counts anywhere in the notes folder; a path counts where it says. |

The choice is saved in `~/.config/mnemosyne/config.json`, readable by you only (a database address can hold a password). Data is copied to a new place and the old copy stays. `--vault`, `--state-dir` and the `MNEMOSYNE_VAULT_PATH`, `MNEMOSYNE_STATE_DIR`, `MNEMOSYNE_DATABASE_URL` variables win over the file for one run. An installation from before this (data in `99 - Meta/mnemosyne-state`) keeps its data, its main folder and its private `05 - Fleeting` folder; say where its notes folder is once, with `where --notes`.

```bash
python3 scripts/mnemosyne.py init
python3 scripts/mnemosyne.py doctor
```

### Search by Meaning (“My notes in lessons”)

It is **off** until you turn it on, in the dock (menu, **My notes in lessons**) or with `python3 scripts/meaning.py on`.

| | |
| :--- | :--- |
| **What is read** | Every Markdown note in the notes folder, and the ideas of your topics. Not private folders, hidden folders, the progress data, links, or the notes that Mnemosyne wrote itself. |
| **Model** | `bge-m3` in [ollama](https://ollama.com) by default, which knows many languages and runs on your computer (downloaded from the dialog, or with `ollama pull bge-m3`; about 1.2 GB). Or any API in the OpenAI format: then the text of your notes is sent to it. |
| **Index** | A file in `~/.cache/mnemosyne/` (default), Qdrant (`--store http://127.0.0.1:6333`) or PostgreSQL with pgvector (`--store postgresql://...`, needs `psycopg`). |
| **What the AI gets** | With a plan or a lesson request: the learned ideas and the passages of your notes that are close to it. This is true also when the model that compares texts runs on your computer. |
| **Turning it off** | Deletes the index. |

```bash
python3 scripts/meaning.py on                 # asks the model something small first
python3 scripts/meaning.py work               # brings the index up to date (the dock does this by itself)
python3 scripts/meaning.py find "where does a container keep its data?"
python3 scripts/meaning.py status
python3 scripts/meaning.py off
```

| In the notes folder | Role |
| :--- | :--- |
| **Private folders**, **`.git/`**, **`.obsidian/`** | **Hard Exit Code `2` on any access attempt.** |
| **`Mnemosyne/Inbox/`** | **Study Inbox (`inbox add` / `inbox list`):** Raw study ideas, questions, and reading notes dropped by you or the CLI to be picked up by `/coach` and `/learn`. |
| **`<topic folder>/<Node Title>.md`** | **One note per learned idea:** the idea, its drawing, examples, the exercise and your own words. `status: fleeting` while you learn it (never pushed to Anki), `status: permanent` once remembered on a later day. |
| **`<topic folder>/<Topic> MoC.md`** | Auto-synthesized Topic Maps of Content with Mermaid dependency graphs (`✅`, `🔄`, `🔒`) and `[[Wikilinks]]`. |
| **`<topic folder>/drawings/<Node Title>.svg`** | The drawing of the lesson, shown in the note. |
| **`<topic folder>/<Topic>.canvas`** | **Obsidian Canvas (RFC-002):** The same map as a canvas, with status badges (`✅`, `🔄`, `🔒`). An idea that you have not learned yet shows only its name. |
| **`Mnemosyne/Mnemosyne World Model.canvas`** | All topics in one canvas, only when you export it (`canvas --global`). |
| **`Mnemosyne/attachments/`** | Verified `.svg` diagrams, interactive `-explorable.html` files, and `report.html`. |

**One folder for everything:** `Mnemosyne/` stands for the one folder that holds all notes. You choose the folder it is in: the Study Dock asks at the start, **`Folders`** in its menu changes it, and so does `python3 scripts/mnemosyne.py home --main "Study"`. The folder moves with everything in it, also your own notes. Topics from before this folder existed are brought in.

`<topic folder>` is the `folder` of the topic, or `Mnemosyne/<Domain>/<Title>` when it has none. It holds the map, the canvas, one note per learned idea and `drawings/`. A note never moves: only its `status` changes.

### Full Zettelkasten Graduation Lifecycle
1. **Study Inbox (`Mnemosyne/Inbox/`):** Drop raw topic ideas or questions into `Mnemosyne/Inbox/` (or run `python3 scripts/mnemosyne.py inbox add`). `/coach` and `/learn` list them via `python3 scripts/mnemosyne.py inbox list`.
2. **Fleeting Draft (`<topic folder>/<Node Title>.md`):** While a node is stashed, not yet answered right, or answered right only on the first day, `mnemosyne.py synthesize` writes the note to `<topic folder>/<Node Title>.md` with `status: fleeting`.
3. **Permanent Graduation (`<topic folder>/`):** Once the node is remembered again (`score >= 3`) on a later day than the first right answer, `mnemosyne.py synthesize` changes the note to `status: permanent`. The file stays where it is, and **everything you wrote outside `<!-- mnemosyne:start/end -->` (and your YAML keys)** stays as it was. The same holds when the idea gets another title or the topic another folder: your text moves with the note.

---

## 5. 3-Way Spaced Repetition Bridge: FSRS-4.5 $\leftrightarrow$ `obsidian-spaced-repetition` (`sync-sr`) $\leftrightarrow$ AnkiConnect (`sync-anki`)

Mnemosyne keeps your schedule unified across **three review surfaces**—the deep Socratic CLI (`/review`), native Obsidian desktop/mobile reviews (`obsidian-spaced-repetition`), and Anki (`Anki Desktop` / `AnkiMobile` / `AnkiDroid` via local **AnkiConnect**)—while isolating blind-graded receipts (`source: "blind-assessor"`) for `retention` and `refit` calibration.

### 5.1 Forward Mapping (`FSRS-4.5 -> Markdown YAML Frontmatter`)
When `mnemosyne.py synthesize` compiles a note into `<topic folder>/`, it preserves all user-owned YAML keys byte-for-byte (`SEC-YAML-01`) and writes:
- **Zettelkasten Lifecycle Status:** `status: fleeting` or `status: permanent`.
- **Native FSRS-4.5 Properties:** `fsrs_state`, `fsrs_stability` ($S$), `fsrs_difficulty` ($D \in [1, 10]$), `fsrs_due` (`"YYYY-MM-DD"`), `fsrs_last`, `fsrs_reps`, `fsrs_lapses`, `mnemosyne_topic`, `mnemosyne_node`, `mnemosyne_sid`, `mnemosyne_body_hash`, `mnemosyne_schema: 1`.
- **`obsidian-spaced-repetition` Properties (Unquoted Literals):**
  - `sr-due: YYYY-MM-DD` (matches `fsrs_due`)
  - `sr-interval: <int>` ($\max(1, \text{round}(\text{fsrs.interval}))$)
  - `sr-ease: <int>` ($\text{round}(300 - \frac{D - 1.0}{9.0} \times 170) \in [130, 300]$)
  - `tags`: additively includes `review`, `sr/concept` (or `sr/procedure`, `sr/fact`), and `mnemosyne/<topic>`.
- **AnkiConnect Card Identifiers (on Graduated `status: permanent` Notes):**
  - `anki_note_id: <int>` and `anki_card_id: <int>` once synced with AnkiConnect.

### 5.2 Reverse Reconciliation from Obsidian (`sync-sr`: `Obsidian SR -> FSRS-4.5`)
When you review a note in Obsidian using the `obsidian-spaced-repetition` plugin, the plugin updates `sr-due`, `sr-interval`, and `sr-ease` in the note's YAML frontmatter while `mnemosyne_sid` still equals `node.last_sid`.

Running `python3 scripts/mnemosyne.py sync-sr` (also invoked automatically before `/review`, `/synthesize`, and `/coach`):
1. Uses an $O(N_{\text{managed}})$ `os.stat()` fast-path (`st_mtime_ns`, `st_size`) to detect externally modified notes in `< 22ms` without scanning the entire Vault.
2. Computes the effective review date:
   $$d_{\text{rev}} = \text{clamp}(\text{sr\_due} - \text{timedelta}(\text{days}=\text{sr\_interval}_{\text{md}}),\, \text{fsrs.last},\, \text{today}())$$
3. Infers the FSRS rating $G \in \{1, 2, 3, 4\}$ from $\Delta \text{ease} = \text{sr\_ease}_{\text{md}} - \text{round}(300 - \frac{D - 1.0}{9.0} \times 170)$:
   - $\text{sr\_interval}_{\text{md}} \le 1 \lor \Delta \text{ease} \le -15 \implies G = 1\ (\text{again / lapsed})$
   - $-15 < \Delta \text{ease} < 0 \implies G = 2\ (\text{hard / partial})$
   - $\Delta \text{ease} == 0 \implies G = 3\ (\text{good / recalled})$
   - $\Delta \text{ease} > 0 \implies G = 4\ (\text{easy / recalled})$
4. Applies the FSRS-4.5 state transition, mints a deterministic `sr-...` transaction `sid`, logs a receipt with `"source": "obsidian-sr"` (excluded from blind-graded `retention` and `refit` calculations), and re-synchronizes the note's YAML frontmatter.

### 5.3 Direct Bi-Directional AnkiConnect Sync (`sync-anki`: `Anki <-> Mnemosyne <-> Obsidian SR`)

#### AnkiConnect One-Time Setup
1. Open **Anki Desktop** $\rightarrow$ `Tools` $\rightarrow$ `Add-ons` $\rightarrow$ `Get Add-ons...` and enter code **`2055492159`** (**AnkiConnect**), then restart Anki.
2. *(Optional)* Enable native FSRS in Anki Desktop (`Deck Options` $\rightarrow$ `FSRS`) if you also sync to AnkiWeb / AnkiMobile / AnkiDroid.
3. Run:
   ```bash
   python3 scripts/mnemosyne.py sync-anki
   ```

#### Architectural & Pedagogical Guarantees of `sync-anki`
1. **Loopback Air-Gap Enforcement (`SEC-ANKI-01`):**
   - `sync-anki` permits **only** local loopback endpoints (`http://127.0.0.1:8765`, `localhost`, `::1`). Passing any external or non-loopback `--anki-url` immediately terminates with **Exit Code `2`**.
2. **Graceful Offline Mode (Zero Friction When Anki Is Closed):**
   - If Anki Desktop is not running, `sync-anki` returns `{"ok": true, "anki_online": false, "status": "skipped_offline"}` with **Exit Code `0`** (unless `--strict` is explicitly passed) so `/review`, `/synthesize`, and `/coach` never fail when Anki is closed.
3. **Pedagogical Guardrail — Graduated Notes Only (`status: permanent`):**
   - Fleeting drafts in `<topic folder>/` (`status: fleeting`, `score <= 2`, or ungraded stashed drafts) are **NEVER** pushed to Anki before comprehension is verified.
   - Once a node is remembered on a later day and graduates (`status: permanent`), `sync-anki` automatically creates/updates the card in deck **`Mnemosyne::<Domain>::<Topic>`** using model **`Mnemosyne Zettelkasten`**:
     - **Front:** Probe, Topic/Domain breadcrumb, and node kind badge.
     - **Back:** Unconditional Truth callout, 3Blue1Brown Motivated Discovery, Core Claim, Learner's Own Words, embedded SVG/PNG visual media uploaded via `storeMediaFile`, and a one-click **`obsidian://open?vault=...`** deep link button to open the Zettelkasten note directly in Obsidian.
     - Writes `anki_note_id` and `anki_card_id` into both `topics/<slug>.json` and the Obsidian note's YAML frontmatter.
4. **3-Way Review Reconciliation (`Anki -> Mnemosyne FSRS-4.5 -> Obsidian SR`):**
   - Reviews completed on Anki Desktop, AnkiMobile, or AnkiDroid are pulled via AnkiConnect's `getReviewsOfCards`, logged as append-only receipts with `"source": "anki"` (excluded from blind-graded `retention`/`refit`), and synchronized into both Mnemosyne's FSRS-4.5 ledger and the Obsidian note's `fsrs_*` and `sr-due` / `sr-interval` / `sr-ease` frontmatter.

---

## 6. CLI Reference (`scripts/mnemosyne.py`)

### Standard Exit Codes
- **`0` (`OK`):** Command succeeded deterministically (including `sync-anki` graceful `skipped_offline` mode when Anki Desktop is closed).
- **`1` (`Validation / State Error`):** Invalid DAG, cycle detected, rubric stem-mirroring, `stash_sha256` mismatch, invalid arguments, or `sync-anki --strict` when Anki is offline.
- **`2` (`Security / Sanctuary / Air-Gap Violation`):** Attempted access to a private folder, `.git/`, `.obsidian/`, path traversal outside the notes folder, non-loopback `--anki-url` (`SEC-ANKI-01`), or forbidden CSP/AST constructs.
- **`3` (`Concurrency / Corrupted Markdown Conflict`):** `.mnemosyne.lock` timeout or malformed YAML frontmatter / mismatched `<!-- mnemosyne:start/end -->` markers on an existing target note (never clobbers user files).

### Command Summary

```bash
# 1. Initialization, Health, Study Inbox & Self-Test
python3 scripts/mnemosyne.py init
python3 scripts/mnemosyne.py inbox list
python3 scripts/mnemosyne.py inbox add --title "Raft Pre-Vote Extension" --file /tmp/inbox-note.md
python3 scripts/mnemosyne.py doctor [--repair]
python3 scripts/mnemosyne.py selftest
python3 scripts/dock.py --selftest

# 2. Curriculum DAG Validation & Management
python3 scripts/mnemosyne.py validate-dag --file /tmp/topic-dag.json
python3 scripts/mnemosyne.py add-topic --file /tmp/topic-dag.json [--replace | --extend]
python3 scripts/mnemosyne.py edit-node --topic <slug> --node <node_id> --file /tmp/patch.json

# 3. Frontier Probing & Due Queue
python3 scripts/mnemosyne.py next [--topic <slug>] [--frontier-of <node_id>]
python3 scripts/mnemosyne.py due [--interleave] [--topic <slug>] [--cap <N>]

# 4. Claim-Check Stash & Blind Assessor Receipt Settlement
python3 scripts/mnemosyne.py stash add --file /tmp/production.json [--thinking "<causal reasoning>"]
python3 scripts/mnemosyne.py stash count
python3 scripts/mnemosyne.py stash list
python3 scripts/mnemosyne.py stash export-assessor --sid <SID> [--out /tmp/envelope.json]
python3 scripts/mnemosyne.py receipt --file /tmp/verdict.json

# 5. Deterministic Math Verification, Misconceptions & Visual Artifacts
python3 scripts/mnemosyne.py verify-expr --expected "n*(n-1)/2" --actual "0.5*n**2 - 0.5*n" --vars n
python3 scripts/mnemosyne.py misconception add --topic <slug> --node <node_id> --file /tmp/misc.json
python3 scripts/mnemosyne.py artifact set --topic <slug> --node <node_id> --file /tmp/viz-output.svg

# 6. 3-Way Spaced Repetition Sync (Obsidian SR + AnkiConnect) & Full Zettelkasten Graduation
python3 scripts/mnemosyne.py sync-sr
python3 scripts/mnemosyne.py sync-anki [--topic <slug>] [--anki-url http://127.0.0.1:8765] [--strict] [--dry-run]
python3 scripts/mnemosyne.py synthesize [--topic <slug> | --all]

# 7. Native Obsidian Canvas Knowledge Graph & Local Loopback Study Dock (RFC-002)
python3 scripts/mnemosyne.py canvas [--dest "<vault folder>"] [--topic <slug>] [--global] [--all]
python3 scripts/mnemosyne.py ui [--port 7654] [--topic <slug>] [--no-browser]
python3 scripts/dock.py [--port 7654] [--no-browser] [--model sonnet]   # same dock, with the AI you chose in the menu

# 8. Coach Telemetry, Calibration Refit, Gold Audit & HTML Report
python3 scripts/mnemosyne.py status [--topic <slug>]
python3 scripts/mnemosyne.py stats
python3 scripts/mnemosyne.py retention
python3 scripts/mnemosyne.py adherence
python3 scripts/mnemosyne.py decay [--topic <slug>]
python3 scripts/mnemosyne.py refit
python3 scripts/mnemosyne.py calibrate
python3 scripts/mnemosyne.py report
```

---

## 7. Step-by-Step Practical Tutorial & Daily Study Playbook

This tutorial shows both **(A) how to use `mnemosyne` in your daily workflow** with Obsidian and Anki and **(B) a 100% copy-pasteable CLI sandbox walkthrough** so you can see every stage of the engine in action.

---

### Part A: Your Daily Study Playbook (Agent Skills + Obsidian + Anki)

#### 1. Capture Study Ideas Anytime (`Study Inbox` vs. `QuickNotes`)
- **Your private notes:** List their folders with `where --private`. `mnemosyne` never reads or touches them (Exit Code `2`).
- **Study Inbox (`Mnemosyne/Inbox/`):** Whenever you encounter a concept, paper, algorithm, or bug you want to study later, drop a note in `Mnemosyne/Inbox/` inside Obsidian, or run:
  ```bash
  python3 $HOME/Code/mnemosyne/scripts/mnemosyne.py inbox add \
    --title "B-Tree vs LSM-Tree Write Amplification" \
    --text "Compare write amplification, read amplification, and space amplification between B+Trees and RocksDB LSM-Trees."
  ```

#### 2. Morning Check-In (`5 min` — `/coach`)
Start your study block by invoking **`/coach`** in your coding agent (or running `sync-sr`, `sync-anki`, `status`, and `inbox list`):
- **What happens:**
  1. Runs `sync-sr` and `sync-anki` to import any flashcard/note reviews you completed inside Obsidian or on AnkiMobile / AnkiDroid / Anki Desktop.
  2. Checks `Mnemosyne/Inbox/` for new study seeds.
  3. Inspects your due FSRS-4.5 queue (`next`), memory retention curve (`retention`), and prerequisite bottlenecks.
  4. Recommends a focused **25-minute study plan** (e.g., *"10 min: clear 3 overdue reviews $\rightarrow$ 15 min: unlock `lsm-compaction`"*).

#### 3. Clear Due Reviews (`10–15 min` — `/review` OR Obsidian SR OR Anki)
You can review due notes across three surfaces—all three stay bi-directionally synchronized:

- **Option 1 — Deep Retrieval & Transfer in the Agent (`/review`):**
  1. Invoke **`/review`**.
  2. The tutor serves your most overdue concepts interleaved across topics, asking the plain question while the memory is young and **harder questions** once it holds. The harder ones take turns, each graded by its own criteria, and `/review` writes a new one when you have seen them all. In a topic whose questions have levels you climb one step per review: **Explain** the idea, **Use** it on something new, then **Judge** if something is right and why. Only Explain is needed to open the next idea, and the next step comes within a week.
  3. You write your explanation or solution from memory and state your confidence (`1..4`).
  4. Your answer is stashed (`stash.jsonl`) and graded by the isolated **`mnemosyne-assessor`** (which sees zero chat history).
  5. **If you pass (`score >= 3`):** FSRS-4.5 expands your stability interval and updates both your Obsidian note and Anki card. The first right answer also opens the ideas that build on this one.
  6. **If you lapse (`score <= 2`):** The tutor diagnoses the exact misconception, re-derives the concept from its **Unconditional Truth**, records the trap in the note's `> [!warning] Misconceptions & Traps Overcome` callout, and tests you once more before closing. Missing a **harder question** is different: your memory of the idea keeps its strength, and the plain question returns the next day.

- **Option 2 — Fast Native Review Inside Obsidian (`obsidian-spaced-repetition` plugin):**
  1. Open Obsidian and click the **Spaced Repetition** sidebar icon (or run `Spaced Repetition: Review all flashcards/notes`).
  2. Rate the note **Easy / Good / Hard**. The plugin updates `sr-due`, `sr-interval`, and `sr-ease` in the note's YAML frontmatter.
  3. Next time you run any `mnemosyne` skill (or `python3 scripts/mnemosyne.py sync-sr`), `mnemosyne` detects the modified frontmatter in `< 20ms`, infers the FSRS rating $G \in \{1..4\}$, updates the FSRS-4.5 schedule, and logs an `"obsidian-sr"` receipt.

- **Option 3 — Mobile / Desktop Flashcard Review in Anki (`sync-anki` via AnkiConnect):**
  1. Graduated permanent notes (`status: permanent`) are automatically pushed to Anki deck `Mnemosyne::<Domain>::<Topic>` (model `Mnemosyne Zettelkasten`) with embedded SVG visuals and an `obsidian://open?vault=...` button.
  2. Review your cards on Anki Desktop, AnkiMobile, or AnkiDroid.
  3. Next time Anki Desktop is open and you run `/review`, `/synthesize`, `/coach`, or `python3 scripts/mnemosyne.py sync-anki`, Mnemosyne pulls your Anki reviews via `getReviewsOfCards`, logs `"anki"` receipts, and updates both `fsrs_*` and `sr-due`/`sr-interval`/`sr-ease` in your Obsidian notes.

#### 4. Desktop Study Dock & Native Obsidian Canvas (`python3 scripts/mnemosyne.py ui`)
For an interactive desktop-class learning experience modeled after LearnHarness, run:
```bash
python3 scripts/dock.py [--port 7654]          # an AI plans topics, teaches and grades in the page
python3 scripts/mnemosyne.py ui [--port 7654]  # fully offline, answers wait for /review
```
This launches a zero-dependency, air-gapped local loopback companion (`127.0.0.1:7654`) with:
- **One Zoomable Canvas:** All topics, one topic and one study card are the same page at different zoom levels. Scroll, pinch or drag to move, `Esc` to go one step out, and `/` to find an idea.
- **A Graph Revealed by Progress:** You see what you have learned and what you can learn next. Ideas whose prerequisites are not done are empty outlines, and their titles are not sent to the page. The small bars on a learned idea show how strong its memory is, and a review that is due is red.
- **Cards That Open Under the Mouse:** Point at an idea to read its question or claim. The cards around it make room, and the lines to what it builds on and what it opens light up.
- **New Topics Are Planned in the Dock (`dock.py`):** Choose **`New topic`** in the menu, and write what you want to learn, what for, and what you know already. The AI plans 5 to 20 small ideas, puts them in order, chooses the folder in your notes, and writes a lesson with questions for each idea. The ideas are on the canvas after about 20 seconds, and you can start with the first one while the other lessons are written. If something stops it, the page says why and has a button to go on, and lessons that are missing are also written the next time you open the dock. No terminal command is needed.
- **A New Idea Is a Lesson First:** It starts with a concrete problem and your own guess, then a hint, the idea with a drawing and examples, and one small exercise. The question comes last, from memory, and only this is graded. With `dock.py` the AI replies to your guess and your try. Without it the lesson's own hint and answer help you. **`I know this already`** skips to the question. Reviews have no lesson: there the remembering is the exercise.
- **`Teach me this`:** After an answer that was not right, Claude teaches the part that was missing, and then you can try again.
- **Study Inside the Graph:** **`Review`** and **`Learn`** (or `N`) take you to the next question. Write your answer, optionally **Think Out Loud** (typed or with **`Dictate`**), choose one of the 4 confidence levels, and commit with `Ctrl`+`Enter`. The claim is shown only after you commit.
- **Graded Right After You Commit (`dock.py`):** The card turns yellow and a light runs around it while the AI grades, which takes a few seconds. Then it shows if you were right, what was missing, and the ideas it unlocked. You can go on studying meanwhile. An answer that was not right yet has a **`Try again`** button. If grading fails, the answer is kept, the card says why, and you can try again.
- **How `dock.py` Grades:** It asks the chosen AI once per answer (and once per lesson when it plans a topic). The AI gets the blind envelope (question, claim, criteria and your answer) and the assessor's rules, with no tools and no other files. "I don't remember" is graded without an AI. The Obsidian notes follow each grade. The engine itself never starts other programs, and `mnemosyne.py ui` stays offline: there an answer waits until you run `/review`, and the open page notices the grade by itself.
- **Choose Your AI:** **`AI teacher`** in the menu picks who plans, teaches and grades, and which model, from the list that the service offers: Claude Code, Antigravity, Codex, Ollama, the Claude API or another service in the OpenAI format. It asks the new one something small first, and changes only when it answers. Without a choice it is Claude Code.
- **Choose Where Things Are Kept:** **`Folders`** in the menu. **`Choose folder…`** opens the folder window of your desktop (`zenity` or `kdialog`; without one the page lists the folders): pick the folder that will contain `Mnemosyne/`. Under **Advanced** are the progress data (with the notes, another folder, SQLite or PostgreSQL), the private folders, and **`Rebuild note files`** for a note that was damaged or deleted. It waits while the AI is working. See section 4.
- **My Notes in Lessons (off until you turn it on):** **`My notes in lessons`** in the menu. It searches by meaning, so other words and other languages count. New plans build on what you learned in other topics, lessons are written with passages of your own notes in view (the lesson names them), and learned ideas that are easy to mix up link to each other and are reviewed one after the other. The dialog downloads the model (`bge-m3`, about 1.2 GB, into [ollama](https://ollama.com)) with a progress bar. See section 4.

  | Choice | Needs | What you write goes to |
  | :--- | :--- | :--- |
  | Claude Code | the `claude` command, signed in | Anthropic |
  | Antigravity | the `agy` command, signed in | Google; it also keeps each conversation on your computer |
  | Codex | the `codex` command, signed in | OpenAI |
  | Claude API | an API key | Anthropic |
  | Another API (OpenAI format) | an address and a model name, and a key for a service elsewhere | that address; with Ollama it stays on your computer |

  Your answers are part of what the AI reads, so a command-line tool is only offered when it can be kept away from your files: Claude Code runs without tools, `agy` with its tools denied and a hook that refuses each one, `codex` without its shell and read-only. The choice and the keys are saved in `~/.config/mnemosyne/ai.json`, readable only by you, never in the vault or the repository. A saved key is sent only to the address it was entered for. Small models grade badly: a 3B model in Ollama marked right answers down, and grades decide what you review.

- **Look:** Modelled on [continuous-ui](https://github.com/chuanqisun/continuous-ui) by Sun Chuanqi (MIT). The fonts, Space Grotesk and IBM Plex Mono (OFL), are in `assets/fonts/`, so the page still works offline.
- **Closed to Other Websites:** The dock answers only its own page and command line tools on this computer. A website that is open in the same browser can neither read your study data nor save answers.
- **Native Obsidian Canvas:** Choose **`Export to an Obsidian canvas`** in the menu or run `python3 scripts/mnemosyne.py canvas` to compile interactive `.canvas` visual knowledge graphs directly into `<topic folder>/<Topic>.canvas`.

#### 5. Deep Learning Session (`25–45 min` — `/learn` & `/visualize`)
When you want to learn a new topic or advance on an existing curriculum:

1. **Start `/learn`** (or create the topic in the Study Dock, where the AI plans it for you)**:**
   Tell the agent:
   > `/learn "Storage Engines: B+Trees vs LSM-Trees"`
2. **Curriculum DAG & Binary-Search Frontier Probing:**
   - `mnemosyne-curriculum-architect` builds a first-principles DAG (`topics/storage-engines.json` in the progress data) and generates `Mnemosyne/<Domain>/Storage Engines/Storage Engines MoC.md`.
   - If the topic has prerequisites, `mnemosyne` runs **binary-search probing** (`next --frontier-of <target>`): pass a probe in the middle of the chain and all earlier prerequisites are auto-credited; miss it and it narrows down to the exact gap in $\le \lceil \log_2 N \rceil + 2$ questions.
3. **3Blue1Brown Motivated Discovery & Visuals (`/visualize`):**
   - You experience the concrete problem first (*Pain before Pill*), derive the pattern on a small concrete case, and state the **Unconditional Truth**.
   - Ask for **`/visualize`** at any point (or let `/learn` invoke it):
     - **Architecture / State Flows** $\rightarrow$ Native ```` ```mermaid ```` block in your note.
     - **Memory Layouts / B+Tree Page Slotted Arrays / Vector Geometry** $\rightarrow$ Custom verified SVG in `Mnemosyne/attachments/`.
     - **Interactive Parameter Exploration** $\rightarrow$ Offline CSP-locked HTML simulation in `Mnemosyne/attachments/`.
4. **Full Zettelkasten Graduation (`fleeting` $\rightarrow$ `permanent` $\rightarrow$ Anki):**
   - **While in-progress (until you remember it on a later day):** Your study note is compiled into `<topic folder>/<Node Title>.md` (`status: fleeting`) and held back from Anki until mastered. You can open it in Obsidian and add your own freeform thoughts outside `<!-- mnemosyne:start/end -->`.
   - **Once remembered (`score >= 3` again, on a later day than the first right answer):** `mnemosyne` automatically **graduates** the note in its place (`status: permanent`), keeps your personal notes and YAML properties, updates `<Topic> MoC.md` from `🔄` to `✅`, and promotes the graduated card to Anki via `sync-anki`.

---

### Part B: Hands-On CLI Walkthrough (Safe Copy-Paste Sandbox)

Want to see the entire Zettelkasten graduation, FSRS-4.5 scheduling, `obsidian-spaced-repetition`, and `sync-anki` pipeline work end-to-end in 60 seconds without touching your live Vault? Run this self-contained walkthrough in a temporary directory:

#### Step 1: Create a Sandbox Vault & Add a Study Inbox Idea
```bash
export TUTORIAL_VAULT="$(mktemp -d /tmp/mnemosyne-tutorial-XXXXXX)"
export MNEMOSYNE="python3 $HOME/Code/mnemosyne/scripts/mnemosyne.py --vault $TUTORIAL_VAULT"

# Initialize Vault structure and state ledger
$MNEMOSYNE init

# Add a study idea to Mnemosyne/Inbox/
$MNEMOSYNE inbox add \
  --title "Understand Binary Search Invariants" \
  --text "Why do half-open intervals [lo, hi) avoid infinite loops?"

# List pending Study Inbox items
$MNEMOSYNE inbox list
```

#### Step 2: Register a First-Principles Topic Curriculum DAG
```bash
cat << 'EOF' > /tmp/tutorial-dag.json
{
  "slug": "binary-search",
  "title": "Binary Search & Loop Invariants",
  "domain": "Computer Science",
  "nodes": [
    {
      "id": "monotonic-predicate",
      "title": "Monotonic Predicate Partition",
      "kind": "concept",
      "prereqs": [],
      "unconditional_truth": "Binary search applies to any index space partitioned by a two-valued predicate P(i) where all False values precede all True values — sorted numbers are merely one special case.",
      "motivated_discovery": "Linear scan checks N elements because a general predicate gives only local information; monotonicity turns a single probe at mid into a global half-space elimination.",
      "claim": "Binary search requires a monotonic boolean transition F...FT...T, not necessarily numerical sorting.",
      "probe": "Explain why binary search can find the first bad git commit even though commits are not numerical values, and state the exact invariant required.",
      "rubric": [
        "States that the search space is partitioned into a prefix where the predicate is False followed by a suffix where it is True (monotonicity)",
        "Explains that evaluating mid eliminates half the remaining space because all elements on one side share mid's truth value"
      ]
    },
    {
      "id": "half-open-invariant",
      "title": "Half-Open Interval Termination",
      "kind": "procedure",
      "prereqs": ["monotonic-predicate"],
      "unconditional_truth": "For integer lo < hi, mid = lo + (hi - lo) // 2 satisfies lo <= mid < hi unconditionally, so updating lo = mid + 1 or hi = mid strictly shrinks (hi - lo) on every iteration.",
      "motivated_discovery": "Closed intervals [lo, hi] with hi = mid - 1 or lo = mid trap 2-element ranges [k, k+1] in an infinite loop because floor division rounds mid down to lo.",
      "claim": "Half-open bounds [lo, hi) with mid = lo + (hi - lo) // 2 and updates lo = mid + 1 / hi = mid guarantee termination without off-by-one traps.",
      "probe": "Given lo = 4 and hi = 5 in a half-open interval [lo, hi), compute mid and show why both branch updates (lo = mid + 1 vs hi = mid) strictly decrease the interval length hi - lo.",
      "rubric": [
        "Computes mid = 4 + (5 - 4) // 2 = 4, showing lo <= mid < hi",
        "Shows that setting lo = mid + 1 yields [5, 5) (length 0) and setting hi = mid yields [4, 4) (length 0), strictly shrinking length from 1 to 0"
      ]
    }
  ]
}
EOF

# Validate and register the DAG
$MNEMOSYNE add-topic --file /tmp/tutorial-dag.json
$MNEMOSYNE status
```

#### Step 3: Stage 1 (`Fleeting`) — Partial Production Creates a Fleeting Draft (`status: fleeting`)
Suppose on your first attempt at `monotonic-predicate` you give an incomplete answer (`score: 2`):
```bash
# 1. Stash the learner's verbatim attempt
$MNEMOSYNE stash add \
  --topic binary-search \
  --node monotonic-predicate \
  --kind learn \
  --probe "Explain why binary search can find the first bad git commit even though commits are not numerical values, and state the exact invariant required." \
  --production "It works on git commits because commits are ordered by time, so we can just check the middle commit." \
  --confidence 2 > /tmp/stash-out.json

SID=$(python3 -c 'import json; print(json.load(open("/tmp/stash-out.json"))["sid"])')
SHA=$(python3 -c 'import json; print(json.load(open("/tmp/stash-out.json"))["stash_sha256"])')

# 2. Export the Zero-Context Envelope that mnemosyne-assessor sees
$MNEMOSYNE stash export-assessor --sid "$SID"

# 3. Record a score=2 (Partial / Hard) receipt
cat << EOF > /tmp/verdict-fleeting.json
{
  "sid": "$SID",
  "stash_sha256": "$SHA",
  "produced": true,
  "score": 2,
  "misconception": "Confused chronological ordering with a monotonic boolean predicate P(commit) transitioning once from Good (False) to Bad (True).",
  "rationale": "Identified time ordering but missed the monotonic boolean partition F...FT...T required to eliminate half the commits."
}
EOF
$MNEMOSYNE receipt --file /tmp/verdict-fleeting.json
$MNEMOSYNE synthesize --topic binary-search

# Everything about this topic is in one folder: the map, the canvas and the first note (status: fleeting)
ls -la "$TUTORIAL_VAULT/02 - Areas/Mnemosyne/Computer Science/Binary Search & Loop Invariants/"
```

#### Step 4: Add Personal Notes, Remember the Idea on Two Days (`score >= 3`), & Sync Anki
Now let's append our own personal notes to the note, submit a complete explanation (`score: 4`) today and again four days later, and watch `mnemosyne` change the note to `status: permanent` and preview/sync it with Anki (`sync-anki`). `MNEMOSYNE_TODAY` plays the later day:
```bash
NOTE="$TUTORIAL_VAULT/02 - Areas/Mnemosyne/Computer Science/Binary Search & Loop Invariants/Monotonic Predicate Partition.md"
printf "\n## My Personal Study Connection\nThis is exactly how \`git bisect\` works under the hood!\n" >> "$NOTE"

# Submit a mastered production (score = 4), once today and once on a later day
for DAY in "$(date +%F)" "$(date -d '+4 days' +%F 2>/dev/null || date -v+4d +%F)"; do
export MNEMOSYNE_TODAY="$DAY"
$MNEMOSYNE stash add \
  --topic binary-search \
  --node monotonic-predicate \
  --kind review \
  --probe "State the exact invariant that allows binary search to eliminate half the space on any domain." \
  --production "The domain must satisfy a monotonic predicate P(i) where all False elements precede all True elements (F...FT...T). If P(mid) is True, every index >= mid is also True, eliminating the right half; if False, every index <= mid is False, eliminating the left half." \
  --confidence 4 > /tmp/stash-out-2.json

SID2=$(python3 -c 'import json; print(json.load(open("/tmp/stash-out-2.json"))["sid"])')
SHA2=$(python3 -c 'import json; print(json.load(open("/tmp/stash-out-2.json"))["stash_sha256"])')

cat << EOF > /tmp/verdict-graduate.json
{
  "sid": "$SID2",
  "stash_sha256": "$SHA2",
  "produced": true,
  "score": 4,
  "misconception": "",
  "rationale": "Complete, rigorous statement of the monotonic partition invariant and half-space elimination."
}
EOF
$MNEMOSYNE receipt --file /tmp/verdict-graduate.json
$MNEMOSYNE synthesize --topic binary-search   # day one: still fleeting; later day: permanent
done
unset MNEMOSYNE_TODAY

# Preview / execute AnkiConnect sync (gracefully returns skipped_offline if Anki Desktop is closed)
$MNEMOSYNE sync-anki --topic binary-search --dry-run

# Verify: the same note has status: permanent now, and our own text is still there
cat "$NOTE"
```

#### Step 5: Compile Native Obsidian Canvases & Launch the Desktop Study Dock
Generate an Obsidian-native `.canvas` knowledge graph with topological layered layout and preview the Study Dock companion:
```bash
# 1. Each topic has its canvas in its own folder. This one shows all topics together
$MNEMOSYNE canvas --global

# 2. Inspect the generated canvas in the vault
ls -la "$TUTORIAL_VAULT/02 - Areas/Mnemosyne/"

# 3. Launch the zero-dependency Study Dock (HTML/KaTeX/Web Speech API)
# $MNEMOSYNE ui --port 7654
```

#### Step 6: Verify Math / Algorithmic Expressions & Cleanup Sandbox
```bash
# Test the restricted AST math verifier & slip detector
$MNEMOSYNE verify-expr --expected "n*(n-1)/2" --actual "0.5*n**2 - 0.5*n" --vars n

# Remove the temporary tutorial sandbox when done
rm -rf "$TUTORIAL_VAULT" /tmp/tutorial-dag.json /tmp/stash-out*.json /tmp/verdict-*.json
```
