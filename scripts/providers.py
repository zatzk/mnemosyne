#!/usr/bin/env python3
"""
The AI that plans, teaches and grades in the Study Dock. There is one class per way of asking it:
a command-line tool that is signed in already (`claude`, `agy`, `codex`), or an HTTP API.

Every question is one program that is started and later read, so the dock never waits:

    command(folder, rules, schema, message)  ->  what to start, what it reads, its environment
    reply(out, err, folder)                  ->  the fields it returned, or NoAnswer

What the learner wrote goes into these questions, so a tool is only listed here when it can be kept
from reading files, writing files and running commands.

The choice and the API keys are kept on this computer (`~/.config/mnemosyne/ai.json`), never in the
vault or in the repository.

The dock also starts this file itself:
    providers.py lock LOG     a hook for `agy` that refuses every tool
    providers.py post         one HTTP request, read from stdin
"""

import json
import os
from pathlib import Path
import shlex
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

HERE = Path(__file__).resolve()
LOOPBACK = ("localhost", "127.0.0.1", "::1")
KEY_VARIABLE = "MNEMOSYNE_API_KEY"  # how a key reaches the request: never as an argument


class NoAnswer(Exception):
    """The reason is shown on the card."""


def strict(schema: Any) -> Any:
    """The schema as the APIs want it: closed objects, and no limits on numbers."""
    if isinstance(schema, list):
        return [strict(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out = {k: strict(v) for k, v in schema.items() if k not in ("minimum", "maximum")}
    if out.get("type") == "object":
        out["additionalProperties"] = False
    return out


def as_object(value: Any, who: str) -> Dict[str, Any]:
    """The reply as fields. A model that is not held to a schema may put words or ``` around them."""
    if isinstance(value, str):
        text = value.strip()
        for candidate in (text, text[text.find("{"):text.rfind("}") + 1]):
            try:
                value = json.loads(candidate)
                break
            except ValueError:
                continue
    if not isinstance(value, dict):
        raise NoAnswer(f"{who} did not reply in the expected form.")
    return value


def question(rules: str, message: Any) -> str:
    """Rules and message in one text, for the tools that take no separate instructions."""
    return f"{rules}\n\n# The message\n\n{json.dumps(message, ensure_ascii=False, indent=2)}\n"


class AI:
    id = ""
    title = ""          # in the list to choose from
    name = ""           # in "... is grading"
    goes_to = ""        # who receives what the learner writes
    model_default = ""

    def __init__(self, model: str = "", url: str = "", key: str = "") -> None:
        self.model = model or self.model_default
        self.url = url
        self.key = key

    def missing(self) -> Optional[str]:
        """Why this AI cannot be asked, or None."""
        return None

    def command(self, folder: Path, rules: str, schema: Dict[str, Any], message: Any,
                patience: float) -> Tuple[List[str], bytes, Dict[str, str]]:
        raise NotImplementedError

    def reply(self, out: str, err: str, folder: Path) -> Dict[str, Any]:
        raise NotImplementedError


class Tool(AI):
    """A command-line tool with its own sign-in."""
    binary = ""

    def __init__(self, model: str = "", url: str = "", key: str = "", program: Optional[List[str]] = None) -> None:
        super().__init__(model)
        self.program = program  # the selftest puts a stand-in here

    def missing(self) -> Optional[str]:
        if self.program or shutil.which(self.binary):
            return None
        return f"The `{self.binary}` command was not found."

    def start(self) -> List[str]:
        return self.program or [shutil.which(self.binary) or self.binary]

    @staticmethod
    def environment() -> Dict[str, str]:
        return {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", KEY_VARIABLE)}


class ClaudeCode(Tool):
    id, title, name, binary = "claude", "Claude Code", "Claude", "claude"
    goes_to = "Anthropic, with your Claude Code sign-in."
    model_default = "sonnet"

    def command(self, folder, rules, schema, message, patience):
        (folder / "rules.md").write_text(rules, encoding="utf-8")
        argv = [
            *self.start(), "-p",
            "--model", self.model,
            "--safe-mode", "--strict-mcp-config", "--no-session-persistence",
            "--tools", "",
            "--system-prompt-file", str(folder / "rules.md"),
            "--output-format", "json",
            "--json-schema", json.dumps(schema),
        ]
        return argv, json.dumps(message, ensure_ascii=False, indent=2).encode("utf-8"), self.environment()

    def reply(self, out, err, folder):
        try:
            answer = json.loads(out)
        except ValueError:
            raise NoAnswer(f"Claude stopped: {(err or out or 'no answer')[:200]}")
        if not isinstance(answer, dict) or answer.get("is_error"):
            raise NoAnswer(f"Claude stopped: {str(answer.get('result') if isinstance(answer, dict) else answer)[:200]}")
        fields = answer.get("structured_output")
        return fields if isinstance(fields, dict) else {}


class Antigravity(Tool):
    """
    `agy` has all its tools on in print mode, also in plan mode with the sandbox. Two locks, each enough
    for files and commands: rules for this session that deny them, and a hook in the working folder that
    refuses every tool, search and sub-agents included. Only `finish`, which hands the reply back, passes.
    The hook also writes down that it ran: without that, the reply is not used.
    """
    id, title, name, binary = "agy", "Antigravity", "Antigravity", "agy"
    goes_to = "Google, with your Antigravity sign-in. It also keeps each conversation on this computer."
    SETTINGS = {
        "allowNonWorkspaceAccess": False,
        "toolPermission": "strict",
        "permissions": {"allow": [], "deny": ["command(*)", "read_file(*)", "write_file(*)", "mcp(*)", "read_url(*)"]},
    }

    def command(self, folder, rules, schema, message, patience):
        (folder / ".agents").mkdir()
        hook = shlex.join([sys.executable, str(HERE), "lock", str(folder / "asked.log")])
        (folder / ".agents" / "hooks.json").write_text(json.dumps(
            {"mnemosyne-lock": {"PreToolUse": [{"matcher": ".*", "hooks": [{"type": "command", "command": hook, "timeout": 10}]}]}}
        ), encoding="utf-8")
        argv = [
            *self.start(), "-p", question(rules, message),
            "--sandbox", "--disable-slash-commands",
            "--settings", json.dumps(self.SETTINGS),
            "--output-format", "json",
            "--json-schema", json.dumps(schema),
        ]
        if self.model:
            argv += ["--model", self.model]
        return argv, b"", self.environment()

    def reply(self, out, err, folder):
        try:
            answer = json.loads(out)
        except ValueError:
            raise NoAnswer(f"Antigravity stopped: {(err or out or 'no answer')[:200]}")
        if not isinstance(answer, dict) or answer.get("status") != "SUCCESS":
            why = (answer.get("error") or answer.get("status")) if isinstance(answer, dict) else answer
            raise NoAnswer(f"Antigravity stopped: {str(why or err)[:200]}")
        if not (folder / "asked.log").is_file():
            raise NoAnswer("Antigravity ran without its lock, so its reply is not used. Choose another AI.")
        fields = answer.get("structured_output")
        return fields if isinstance(fields, dict) else as_object(answer.get("response"), self.name)


class Codex(Tool):
    """
    Without the features below `codex` has no tool that runs commands or reads files, and its sandbox
    allows no writing. A feature name that it no longer knows stops it with an error, which is wanted.
    """
    id, title, name, binary = "codex", "Codex", "Codex", "codex"
    goes_to = "OpenAI, with your Codex sign-in."
    OFF = ("shell_tool", "unified_exec", "view_image", "apps", "browser_use", "computer_use", "in_app_browser",
           "image_generation", "multi_agent", "plugins", "hooks", "tool_suggest", "goals", "sleep_tool")

    def command(self, folder, rules, schema, message, patience):
        (folder / "schema.json").write_text(json.dumps(strict(schema)), encoding="utf-8")
        argv = [
            *self.start(), "exec",
            "--skip-git-repo-check", "--ephemeral", "--ignore-user-config", "--ignore-rules",
            "--sandbox", "read-only", "-c", "web_search=disabled",
        ]
        for feature in self.OFF:
            argv += ["--disable", feature]
        argv += ["--output-schema", str(folder / "schema.json"), "--output-last-message", str(folder / "reply.json")]
        if self.model:
            argv += ["--model", self.model]
        return [*argv, "-"], question(rules, message).encode("utf-8"), self.environment()

    def reply(self, out, err, folder):
        said = folder / "reply.json"
        text = said.read_text(encoding="utf-8", errors="replace") if said.is_file() else ""
        if not text.strip():
            if "401 Unauthorized" in err or "sign in again" in err:
                raise NoAnswer("Codex is signed out. Run `codex login` in a terminal.")
            errors = [line for line in err.splitlines() if "ERROR" in line or line.startswith("error")]
            raise NoAnswer(f"Codex stopped: {(errors[-1] if errors else err or 'no answer')[:200]}")
        return as_object(text, self.name)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the key to another address."""

    def redirect_request(self, *args: Any) -> None:
        return None


def check_url(url: str) -> Optional[str]:
    """Why the address cannot be used, or None."""
    try:
        parts = urllib.parse.urlsplit(url)
        parts.port
    except ValueError:
        return "This is not a web address."
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "The address has to start with https://, or http:// for this computer."
    if parts.username or parts.password:
        return "Put the key in its own field, not in the address."
    if parts.scheme == "http" and parts.hostname not in LOOPBACK:
        return "An address on another computer has to start with https://."
    return None


def origin(url: str) -> str:
    """Scheme, host and port: a saved key is sent only where it was entered for."""
    parts = urllib.parse.urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}".lower()


class Api(AI):
    url_default = ""
    key_variable = ""   # read from the environment, and only for the address of its owner

    def __init__(self, model: str = "", url: str = "", key: str = "") -> None:
        super().__init__(model, url.strip().rstrip("/") or self.url_default, key)
        if self.id == "openai-api" and self.model:
            self.name = self.model
        if not self.key and self.key_variable and not check_url(self.url) and origin(self.url) == origin(self.url_default_owner):
            self.key = os.environ.get(self.key_variable, "")

    url_default_owner = ""

    def local(self) -> bool:
        return urllib.parse.urlsplit(self.url).hostname in LOOPBACK

    def missing(self) -> Optional[str]:
        wrong = check_url(self.url)
        if wrong:
            return wrong
        if not self.model:
            return "Type the name of a model."
        if not self.key and not self.local():
            return "Add an API key."
        return None

    def request(self, rules: str, schema: Dict[str, Any], message: Any) -> Dict[str, Any]:
        raise NotImplementedError

    def command(self, folder, rules, schema, message, patience):
        ask = {**self.request(rules, schema, message), "timeout": patience}
        env = {**Tool.environment(), KEY_VARIABLE: self.key}
        return [sys.executable, str(HERE), "post"], json.dumps(ask).encode("utf-8"), env

    def body(self, out: str, err: str) -> Dict[str, Any]:
        try:
            sent = json.loads(out)
        except ValueError:
            raise NoAnswer(f"{self.name} stopped: {(err or out or 'no answer')[-200:]}")
        if "failed" in sent:
            raise NoAnswer(f"{self.name} could not be reached: {sent['failed'][:200]}")
        try:
            body = json.loads(sent.get("body") or "")
        except ValueError:
            body = {}
        if sent.get("status") != 200 or not isinstance(body, dict):
            error = body.get("error") if isinstance(body, dict) else None
            why = (error.get("message") if isinstance(error, dict) else error) or sent.get("body") or ""
            why = str(why).replace(self.key, "***") if self.key else str(why)
            if sent.get("status") == 401:
                why = "the API key was not accepted."
            raise NoAnswer(f"{self.name} stopped ({sent.get('status')}): {why[:200]}")
        return body


class ClaudeApi(Api):
    id, title, name = "claude-api", "Claude API", "Claude"
    goes_to = "Anthropic, billed to your API key."
    model_default = "claude-sonnet-5-6"
    url_default = url_default_owner = "https://api.anthropic.com"
    key_variable = "ANTHROPIC_API_KEY"
    # These take an effort setting, and can have a declined request answered by another model
    CURRENT = ("claude-fable-5", "claude-opus-5", "claude-sonnet-5-5", "claude-sonnet-5-6")

    def request(self, rules, schema, message):
        headers = {"content-type": "application/json", "anthropic-version": "2026-10-21"}
        body = {
            "model": self.model,
            "max_tokens": 16000,
            "system": rules,
            "messages": [{"role": "user", "content": json.dumps(message, ensure_ascii=False, indent=2)}],
            "output_config": {"format": {"type": "json_schema", "schema": strict(schema)}},
        }
        if self.model.startswith(self.CURRENT):
            body["output_config"]["effort"] = "medium"
            if origin(self.url) == origin(self.url_default):
                body["fallbacks"] = "default"
                headers["anthropic-beta"] = "server-side-fallback-2026-07-01"
        return {"url": f"{self.url}/v1/messages", "headers": headers, "key_header": ["x-api-key", ""], "body": body}

    def reply(self, out, err, folder):
        body = self.body(out, err)
        stop = body.get("stop_reason")
        if stop == "refusal":
            raise NoAnswer("Claude declined to answer this.")
        if stop == "max_tokens":
            raise NoAnswer("Claude's reply was cut off.")
        if stop == "schema_enforcement_failed":
            raise NoAnswer("Claude did not reply in the expected form.")
        text = "".join(b.get("text", "") for b in body.get("content") or [] if isinstance(b, dict) and b.get("type") == "text")
        return as_object(text, self.name)


class OpenAiApi(Api):
    """The chat format of OpenAI, which Ollama, OpenRouter and many others speak too."""
    id, title, name = "openai-api", "Another API (OpenAI format)", "The AI"
    goes_to = "the address below. An address on this computer, like Ollama, keeps everything here. Small models grade badly."
    url_default = "http://127.0.0.1:11434/v1"
    url_default_owner = "https://api.openai.com/v1"
    key_variable = "OPENAI_API_KEY"
    OLLAMA_ROOM = 16384  # the grading rules alone are more than Ollama reads by default

    def ollama(self) -> bool:
        return self.local() and urllib.parse.urlsplit(self.url).port == 11434

    def request(self, rules, schema, message):
        shape = strict(schema)
        system = f"{rules}\n\nReply with one JSON object and nothing else. Its JSON Schema:\n{json.dumps(shape)}"
        body = {
            "model": self.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(message, ensure_ascii=False, indent=2)},
            ],
        }
        if self.ollama():
            # Ollama cuts what does not fit without saying so, and only its own format can ask for more room
            own = {**body, "format": shape, "options": {"num_ctx": self.OLLAMA_ROOM}}
            return {"url": f"{origin(self.url)}/api/chat", "headers": {"content-type": "application/json"},
                    "key_header": ["authorization", "Bearer "], "body": own}
        held = {**body, "response_format": {"type": "json_schema", "json_schema": {"name": "reply", "schema": shape}}}
        # A server that does not know `response_format` is asked again without it
        return {"url": f"{self.url}/chat/completions", "headers": {"content-type": "application/json"},
                "key_header": ["authorization", "Bearer "], "body": held, "plain_body": body}

    def reply(self, out, err, folder):
        body = self.body(out, err)
        try:
            choice = body if self.ollama() else body["choices"][0]
            text = choice["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise NoAnswer(f"{self.name} gave no reply.")
        if "length" in (choice.get("finish_reason"), choice.get("done_reason")):
            raise NoAnswer("The reply was cut off.")
        return as_object(text, self.name)


CHOICES = {c.id: c for c in (ClaudeCode, Antigravity, Codex, ClaudeApi, OpenAiApi)}


def config_file() -> Path:
    folder = os.environ.get("MNEMOSYNE_CONFIG_DIR")
    if not folder:
        folder = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "mnemosyne")
    return Path(folder) / "ai.json"


def load() -> Dict[str, Any]:
    """{provider, models: {id: name}, urls: {id: address}, keys: {origin: key}}"""
    try:
        config = json.loads(config_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        config = {}
    config = config if isinstance(config, dict) else {}
    for part in ("models", "urls", "keys"):
        if not isinstance(config.get(part), dict):
            config[part] = {}
    return config


def save(config: Dict[str, Any]) -> None:
    """The file holds keys, so only its owner can read it."""
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    new = path.with_suffix(".new")
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2)
    os.replace(new, path)


def make(config: Dict[str, Any], provider: str = "", model: str = "", url: str = "", key: str = "") -> AI:
    """The AI of the config, or the one named here with what the config remembers about it."""
    provider = provider or config.get("provider") or "claude"
    kind = CHOICES.get(provider)
    if kind is None:
        raise ValueError(f"There is no AI called {provider!r}.")
    model = model or config.get("models", {}).get(provider, "")
    if not issubclass(kind, Api):
        return kind(model)
    url = url or config.get("urls", {}).get(provider, "") or kind.url_default
    if not key and not check_url(url):
        key = config.get("keys", {}).get(origin(url), "")
    return kind(model, url, key)


def remember(config: Dict[str, Any], ai: AI, typed_key: str = "") -> Dict[str, Any]:
    config["provider"] = ai.id
    config.setdefault("models", {})[ai.id] = "" if ai.model == ai.model_default else ai.model
    if isinstance(ai, Api):
        config.setdefault("urls", {})[ai.id] = "" if ai.url == ai.url_default else ai.url
        if typed_key:
            config.setdefault("keys", {})[origin(ai.url)] = typed_key
    return config


def lock(log: str) -> int:
    """The hook of `agy`: every tool is refused, except the one that hands the reply back."""
    try:
        name = json.load(sys.stdin)["toolCall"]["name"]
    except Exception:
        name = ""
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"{name}\n")
    allowed = name == "finish"
    print(json.dumps({"decision": "allow"} if allowed else {"decision": "deny", "reason": "This question is answered without tools."}))
    return 0


def post() -> int:
    """One request. It runs as its own program, so that the dock can look at it and stop it."""
    ask = json.load(sys.stdin)
    key = os.environ.get(KEY_VARIABLE, "")
    headers = dict(ask["headers"])
    if key:
        name, prefix = ask["key_header"]
        headers[name] = prefix + key
    handlers: List[Any] = [NoRedirect()]
    if urllib.parse.urlsplit(ask["url"]).hostname in LOOPBACK:
        handlers.append(urllib.request.ProxyHandler({}))
    opener = urllib.request.build_opener(*handlers)
    bodies = [ask["body"], ask.get("plain_body")]
    for body in (b for b in bodies if b is not None):
        request = urllib.request.Request(ask["url"], json.dumps(body).encode("utf-8"), headers, method="POST")
        try:
            with opener.open(request, timeout=ask["timeout"]) as response:
                said = {"status": response.status, "body": response.read().decode("utf-8", errors="replace")}
        except urllib.error.HTTPError as exc:
            said = {"status": exc.code, "body": exc.read().decode("utf-8", errors="replace")[:2000]}
        except Exception as exc:
            said = {"failed": str(getattr(exc, "reason", exc))}
        if said.get("status") not in (400, 422):
            break
    print(json.dumps(said))
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["lock"] and len(sys.argv) == 3:
        sys.exit(lock(sys.argv[2]))
    if sys.argv[1:] == ["post"]:
        sys.exit(post())
    sys.exit("Used by dock.py")
