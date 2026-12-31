# Mnemosyne

A study tool that runs on your computer. You say what you want to learn. An AI splits it into small ideas, teaches each one, grades what you answer from memory and brings it back before you forget it. Everything it writes is a plain Markdown note in one folder, so it sits well inside an [Obsidian](https://obsidian.md) vault, and it does not need Obsidian.

![The Study Dock: one topic, with the ideas already learned, one review due and the ideas that open next](docs/study-dock.png)

The page is called the **Study Dock**. The idea behind it is simple: **nothing counts as learned until you have said it yourself**.

- [What you need](#what-you-need) · [Start it](#start-it)
- [Create a topic](#create-a-topic) · [Learn an idea](#learn-an-idea) · [Answer and get graded](#answer-and-get-graded) · [Reviews](#reviews)
- [Read the canvas](#read-the-canvas) · [Settings](#settings) · [Where your things are](#where-your-things-are)
- [Obsidian and Anki](#obsidian-and-anki) · [Use it from the terminal](#use-it-from-the-terminal)
- [What leaves your computer](#what-leaves-your-computer) · [When something goes wrong](#when-something-goes-wrong)

How it is built, and every command: [docs/reference.md](docs/reference.md).

---

## What you need

| | |
| :--- | :--- |
| **Required** | Python 3.10 or newer and a web browser. There is nothing to `pip install`. It is developed and used on Linux. |
| **For the AI** | One of: [Claude Code](https://claude.com/claude-code), Antigravity (`agy`), Codex, [Ollama](https://ollama.com), a Claude API key, or another service that speaks the OpenAI format. |
| **Optional** | `zenity` or `kdialog` for the folder window of your desktop. Ollama for [using your own notes in lessons](#my-notes-in-lessons). Obsidian, Anki, PostgreSQL. |

## Start it

```bash
git clone https://github.com/zatzk/mnemosyne
cd mnemosyne
python3 scripts/dock.py
```

The page opens at `http://127.0.0.1:7654`. Leave the terminal open while you study, and press `Ctrl`+`C` there to stop.

| Option | What it does |
| :--- | :--- |
| `--port 8000` | Uses another port. |
| `--no-browser` | Does not open the browser. |
| `--model opus` | The Claude Code model for this run. |
| `--vault <folder>` | The notes folder for this run only. |

The first time, the dock asks **where your notes are saved**. Choose the folder that will contain `Mnemosyne/`. For example, choose `Areas` in your vault and you get `Areas/Mnemosyne`. You can change it later, and everything in it moves with it.

**Without an AI:** `python3 scripts/mnemosyne.py ui` opens the same page fully offline. You can study what you have, and your answers wait until you grade them with `/review` in the terminal.

## Create a topic

Open **Menu → New topic** and answer three questions:

| Question | Example |
| :--- | :--- |
| What do you want to learn? | *How DNS finds a website* |
| What do you want to be able to do with it? | *Explain what happens when I type a web address* |
| What do you know about it already? | Leave it empty to start from zero. |

The AI plans 5 to 20 small ideas and puts them in order: each one says which ideas it builds on. It chooses a folder in your notes, then writes a lesson for each idea. You can start the first lesson while the others are written. If something stops it, the page says why and has a button to go on.

A clear goal helps. *Run my own web app on a server* gives different ideas than *pass an exam about containers*.

## Learn an idea

Press **Learn** (or `N`). A new idea is a lesson before it is a question:

| Step | What you do |
| :--- | :--- |
| **Problem** | Read a concrete situation and write your guess. A guess is enough and is not graded. **I have no idea** gives a hint. |
| **Idea** | Read the idea, why it is so, a drawing and examples. |
| **Together** | Try one small exercise. The AI answers what you wrote. **Give me a hint** helps. |
| **Question** | Answer from memory. Only this is graded. |

You can move between the steps. If you know the idea already, **I know this already** goes straight to the question.

## Answer and get graded

- **Your answer:** write it in your own words.
- **Think Out Loud** (optional): why this answer, and what are you unsure about? **Dictate** types for you, in browsers that can.
- **How sure are you?** Guessing (25%), Half unsure (50%), Fairly sure (70%) or Certain (90%). You choose before you see anything.
- **Commit answer** (`Ctrl`+`Enter`). The claim is shown only after this.

The card turns yellow and a light runs around it while the AI grades, which takes a few seconds. You can go on studying meanwhile. Then it says if you were right and what was missing.

- **Right:** the ideas that build on this one open.
- **Not yet:** **Teach me this** explains the missing part, and **Try again** asks you once more, without waiting for the next review.

The grader is blind on purpose. It gets the question, the claim, the criteria and your answer, and nothing about your lesson. It has no tools and no access to your files. "I don't remember" is graded without an AI.

## Reviews

An idea you learned comes back when your memory of it is expected to fade ([FSRS-4.5](https://github.com/open-spaced-repetition/fsrs4anki/wiki/The-Algorithm)). The **Review** button shows how many are due.

A review has no lesson: remembering is the exercise. Write your answer, or press **I don't remember**.

As a memory gets stronger, the question gets harder, one step per review:

| Step | What it asks |
| :--- | :--- |
| **Explain** | Say how it works. |
| **Use** | Apply the idea to something new. |
| **Judge** | Decide what is right, and say why. |

Only **Explain** is needed to open the next idea. Missing a harder question does not weaken your memory of the idea: the plain question comes back the next day.

## Read the canvas

All topics, one topic and one study card are the same canvas at different zoom levels. Scroll, pinch or drag to move. Point at an idea to read it.

| You see | It means |
| :--- | :--- |
| A card with small bars | Remembered. The bars show how strong the memory is. |
| Red | A review is due. |
| Triangle | Ready to learn. |
| Empty dashed outline | Not reached yet. Its name appears when the ideas before it are done. |

| Key | Action |
| :--- | :--- |
| `N` or `Alt`+`N` | Next review, or next new idea |
| `Ctrl`+`Enter` | Commit your answer |
| `Alt`+`1` to `Alt`+`4` | Choose how sure you are |
| Arrows | Move between connected ideas |
| `Enter` | Open an idea |
| `Esc` | One step out: idea, topic, all topics |
| `+` and `-` | Zoom |
| `/` | Find a topic or an idea |
| `?` | This list |

**Menu → Export to an Obsidian canvas** writes the map as a `.canvas` file in the topic's folder.

## Settings

All of them are in the menu, and none needs the terminal.

### Folders

**Choose folder…** picks the folder that will contain `Mnemosyne/`. Under **Advanced**:

| Setting | What it does |
| :--- | :--- |
| **Progress data** (schedules, answers, grades) | Kept with your notes (recommended), in another folder, in an SQLite file, or in PostgreSQL (needs `pip install 'psycopg[binary]'`). A change copies the data, and the old copy stays. |
| **Private folders** | Folders that Mnemosyne never opens. Add the ones with your diary, your work or anything personal. |
| **Rebuild note files** | Writes the notes, maps and canvases again from your progress, if one was damaged or deleted. The AI is not used, and what you wrote yourself stays. |

### AI teacher

Who plans, teaches and grades, and which model. The list of models is the one the service offers. A new choice is asked something small first, and is used only when it answers. Without a choice it is Claude Code.

| Choice | Needs | What you write goes to |
| :--- | :--- | :--- |
| Claude Code | the `claude` command, signed in | Anthropic |
| Antigravity | the `agy` command, signed in | Google, which also keeps each conversation on your computer |
| Codex | the `codex` command, signed in | OpenAI |
| Ollama | Ollama running, with a model | stays on your computer |
| Claude API | an API key | Anthropic |
| Another API (OpenAI format) | an address and a model, and a key for a service elsewhere | that address |

The command-line tools are run locked down, because your answers are part of what they read: Claude Code without tools, `agy` with every tool refused, `codex` read-only and without its shell. Keys are saved in `~/.config/mnemosyne/ai.json`, readable only by you.

Small models grade badly: a 3-billion-parameter model marked right answers down in testing, and grades decide what you review.

### My notes in lessons

Off until you turn it on. It finds your notes and ideas about the same subject, even with other words or in another language. Then:

- Lessons can use your notes, and say which ones.
- A new topic builds on what you already learned.
- Ideas that are easy to confuse are reviewed one after the other.

It needs a model that compares texts. The dialog downloads one (`bge-m3`, about 1.2 GB, into Ollama) with a progress bar. **Turn off** deletes the search index. Your notes and the model stay.

> **Know this before you turn it on:** passages of your notes are sent to your AI teacher with a lesson or a plan, even when the model that compares texts runs on your computer. If you choose an online service to compare texts (under **Advanced**), the text of your notes goes there too. Private folders are never read.

## Where your things are

```text
<the folder you chose>/Mnemosyne/
├── <Domain>/<Topic>/
│   ├── <Topic> MoC.md          the map of the topic
│   ├── <Topic>.canvas          the same map as a canvas
│   ├── <Idea>.md               one note per idea you have answered
│   └── drawings/
├── Inbox/                      things you want to study later
└── attachments/

<notes folder>/.mnemosyne/      progress data, unless you chose another place
~/.config/mnemosyne/            your settings
```

A note starts as `status: fleeting` and becomes `status: permanent` when you remember the idea again on a later day. It never moves. **What you write outside the `<!-- mnemosyne:start -->` … `<!-- mnemosyne:end -->` markers is yours** and is kept.

## Obsidian and Anki

Both are optional.

- **Obsidian:** open the notes like any others. With the [Spaced Repetition](https://github.com/st3v3nmw/obsidian-spaced-repetition) plugin you can review them there, and the dock reads those reviews when it starts.
- **Anki:** install the AnkiConnect add-on (code `2055492159`) and keep Anki open. Permanent notes become cards in `Mnemosyne::<Domain>::<Topic>`, and reviews made in Anki come back. It talks only to your own computer. To run it by hand: `python3 scripts/mnemosyne.py sync-anki`.

## Use it from the terminal

The same study loop is available as skills for a coding agent. With Claude Code:

```bash
claude --plugin-dir /path/to/mnemosyne
```

| Skill | For |
| :--- | :--- |
| `/learn "topic"` | Plan a topic, or learn its next idea in a conversation |
| `/review` | Clear due reviews, and grade answers that wait |
| `/visualize` | Ask for a diagram, a drawing or an interactive page about an idea |
| `/synthesize` | Write the notes and maps again |
| `/coach` | Get a 25-minute study plan |

To keep an idea for later, put a note in `Mnemosyne/Inbox/`, or run:

```bash
python3 scripts/mnemosyne.py inbox add --title "B-Tree vs LSM-Tree" --text "Compare write amplification."
```

## What leaves your computer

- The dock answers only on your own computer, and refuses requests from websites.
- **To your AI teacher:** the topic you describe, what you write in lessons and answers and, with **My notes in lessons** on, passages of your notes. With Ollama they stay on your computer.
- **Dictate** uses the speech recognition of your browser, which may send the audio to the browser's maker.
- Without an AI (`mnemosyne.py ui`) nothing is sent anywhere, unless you chose a database on another machine.

## When something goes wrong

| Problem | What to do |
| :--- | :--- |
| The page looks the same after an update | Stop the dock with `Ctrl`+`C` and start it again. The running program still serves the old page. |
| The port is in use | `python3 scripts/dock.py --port 8000` |
| **Choose folder…** shows a list in the page | Install `zenity` or `kdialog` to get the window of your desktop. |
| "The notes folder was set when the dock was started" | It was started with `--vault` or a `MNEMOSYNE_…` variable. Start without them to choose any folder. |
| Planning or grading failed | The card says why. Check in **AI teacher** that the service is signed in, then press **Try again**. Your answer is kept. |
| A note was deleted or damaged | **Folders → Advanced → Rebuild note files** |

To check the installation:

```bash
python3 scripts/mnemosyne.py doctor
python3 scripts/mnemosyne.py selftest
python3 scripts/dock.py --selftest
```

## Credits

- The way of teaching follows [amosblomqvist/learn](https://github.com/amosblomqvist/learn). Blind grading and FSRS scheduling follow [nagisanzenin/engram](https://github.com/nagisanzenin/engram).
- The look of the page is modelled on [continuous-ui](https://github.com/chuanqisun/continuous-ui) by Sun Chuanqi (MIT).
- The fonts, Space Grotesk and IBM Plex Mono, are under the OFL.
