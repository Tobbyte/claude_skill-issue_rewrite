"""Tool for the rewrite of a GitHub repo's issues into one format.

Takes and verifies the issue backup, parses it, reads and checks
drafts, fills the agent prompts, keeps the review tables and applies
approved rows via gh. Run data lives next to this file; the settings
of the run are in rewrite.json beside it.
"""

import argparse
import importlib.util
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

RUN = Path(__file__).resolve().parent
CONFIG = RUN / "rewrite.json"

# rewrite.json, every project-specific setting of a run. repo_root is
# relative to the folder of rewrite.json; backup, briefing and
# format_doc are relative to repo_root. Keys starting with "_" are
# comments. A key left out takes the value below.
DEFAULTS = {
    "repo": None,                  # "owner/name" (required)
    "repo_root": "..",             # the repo's working tree
    "backup": None,                # the issue backup (required)
    "project": None,               # gh --project of new issues
    "ideas_issue": None,           # Ideas issue; null rejects to-ideas
    "milestones": {},              # draft key -> GitHub title; {} = off
    "core_labels": ["bug", "enhancement", "tech-debt"],
    # batches in run order; a later batch wins, others sort after
    "batch_order": ["pilot", "B1", "B2", "B3", "B4", "B5", "B6", "B7",
                    "B8", "B9", "fix"],
    "briefing": None,              # agent briefing, read by the prompts
    "format_doc": "docs/issue-format.md",
    "format": {
        "headings": ["## Now", "## Effect", "## Done when"],
        "max_title": 72,
        "token_rules": ["path", "identifier", "backtick", "issue-ref",
                        "date", "pointer"],
        "path_dirs": [],           # top folders a path starts with
        # Product and technology names have the shape of code, so the
        # identifier rules would flag them. Add the ones your issues
        # name; these are only the common ones.
        "allowed_names": [
            "GitHub", "JavaScript", "TypeScript", "Node.js", "WebSocket",
            "iOS", "macOS", "iPhone", "OAuth", "SQLite", "PostgreSQL",
        ],
        "no_german": False,        # on: reject German text in a body
        # headings whose sections may name files and code: the path,
        # identifier and backtick rules are off there, the rest stays
        "code_sections": [],
        # the heading whose lines are decisions; the checkers trace
        # each of its lines to a quote
        "decision_section": "## Done when",
    },
    "review": {"lang": "en", "title": None},  # review.html, en or de
    # files whose mentions refs leaves alone; the backup and the run
    # folder are always skipped
    "refs_skip": [],
}
REQUIRED = ("repo", "backup")

ACTIONS = {
    "rewrite", "split", "new", "close-done", "close-obsolete",
    "duplicate-of", "merge-into", "to-ideas",
}
NONE = "–"
DRAFT_HEADERS = [
    "Issue", "Action", "Target", "Title", "Labels", "Parent",
    "Blocked-by", "Blocking", "Relates-to", "Milestone", "Reason",
    "Evidence", "Flag",
]
TABLE_HEAD = ["applied", "key", "action", "new title", "evidence",
              "flag", "ok"]


# --- config ---------------------------------------------------------


def load_config(path: Path) -> dict:
    """rewrite.json over the defaults; SystemExit names a bad key."""
    if not path.exists():
        raise SystemExit(f"{path}: not found, create it with init_run.py")
    raw = json.loads(path.read_text())
    cfg = json.loads(json.dumps(DEFAULTS))
    for key, value in raw.items():
        if key.startswith("_"):
            continue
        if key not in DEFAULTS:
            raise SystemExit(f"{path}: unknown key {key!r}")
        if isinstance(DEFAULTS[key], dict) and key != "milestones":
            unknown = sorted(set(value) - set(DEFAULTS[key]))
            if unknown:
                raise SystemExit(f"{path}: unknown key {key}.{unknown[0]}")
            cfg[key].update(value)
        else:
            cfg[key] = value
    missing = [key for key in REQUIRED if not cfg[key]]
    if missing:
        raise SystemExit(f"{path}: missing key {', '.join(missing)}")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", cfg["repo"]):
        raise SystemExit(f"{path}: repo must be 'owner/name', "
                         f"got {cfg['repo']!r}")
    fmt = cfg["format"]
    for name in fmt["code_sections"]:
        if name not in fmt["headings"]:
            raise SystemExit(f"{path}: format.code_sections: {name!r} "
                             "is not one of format.headings")
    if fmt["decision_section"] not in fmt["headings"]:
        raise SystemExit(f"{path}: format.decision_section: "
                         f"{fmt['decision_section']!r} is not one of "
                         "format.headings")
    rules = {name for name, _ in token_rules(None, [])}
    wrong = sorted(set(cfg["format"]["token_rules"]) - rules)
    if wrong:
        raise SystemExit(f"{path}: format.token_rules: unknown {wrong}")
    if cfg["review"]["lang"] not in REVIEW_TEXT:
        raise SystemExit(f"{path}: review.lang must be one of "
                         f"{sorted(REVIEW_TEXT)}")
    return cfg


def configure(path: Path | None = None) -> dict:
    """Load rewrite.json (default CONFIG) and set the run's settings."""
    global REPO, BACKUP, REPO_SLUG, PROJECT, IDEAS, MILESTONES
    global CORE_LABELS, BATCH_ORDER, BRIEFING, FORMAT_DOC, HEADINGS
    global MAX_TITLE, TOKEN_RULES, ALLOWED_NAMES, NO_GERMAN
    global REVIEW_LANG, REVIEW_TITLE, REFS_SKIP, CODE_SECTIONS
    global DECISION_SECTION
    import os
    path = path or CONFIG
    cfg = load_config(path)
    fmt = cfg["format"]
    REPO = (path.resolve().parent / cfg["repo_root"]).resolve()
    BACKUP = REPO / cfg["backup"]
    REPO_SLUG = cfg["repo"]
    PROJECT = cfg["project"]
    IDEAS = cfg["ideas_issue"]
    MILESTONES = dict(cfg["milestones"])
    CORE_LABELS = set(cfg["core_labels"])
    BATCH_ORDER = list(cfg["batch_order"])
    BRIEFING = cfg["briefing"]
    FORMAT_DOC = cfg["format_doc"]
    HEADINGS = list(fmt["headings"])
    MAX_TITLE = fmt["max_title"]
    TOKEN_RULES = token_rules(fmt["token_rules"], fmt["path_dirs"])
    ALLOWED_NAMES = set(fmt["allowed_names"])
    NO_GERMAN = fmt["no_german"]
    CODE_SECTIONS = list(fmt["code_sections"])
    DECISION_SECTION = fmt["decision_section"]
    REVIEW_LANG = cfg["review"]["lang"]
    REVIEW_TITLE = cfg["review"]["title"]
    # the backup and the run folder keep history; never repointed
    own = (os.path.relpath(BACKUP, REPO).replace(os.sep, "/"),
           os.path.relpath(RUN, REPO).replace(os.sep, "/") + "/")
    REFS_SKIP = tuple(cfg["refs_skip"]) + tuple(
        p for p in own if not p.startswith("..") and p != "./")
    _BACKUP.clear()
    _NODE_IDS.clear()
    return cfg


# the settings until configure() runs: defaults, no repo
REPO = BACKUP = REPO_SLUG = PROJECT = IDEAS = BRIEFING = None
MILESTONES: dict[str, str] = {}
BATCH_ORDER = list(DEFAULTS["batch_order"])
FORMAT_DOC = DEFAULTS["format_doc"]
REVIEW_LANG, REVIEW_TITLE = "en", None
REFS_SKIP: tuple[str, ...] = ()


# --- backup ---------------------------------------------------------


@dataclass
class Comment:
    """One comment of an issue as the backup holds it."""

    author: str
    created: str
    body: str


@dataclass
class Issue:
    """One issue as the backup holds it."""

    number: int
    title: str
    state: str
    labels: list[str]
    parent: int | None
    sub_issues: list[int]
    blocked_by: list[int]
    blocking: list[int]
    relates_to: list[int]
    body: str
    comments: list[Comment] = field(default_factory=list)


def numbers(text: str) -> list[int]:
    """Issue numbers in a relation cell; '–' is empty."""
    return [int(n) for n in re.findall(r"\d+", text)]


def meta(block: str, name: str) -> str:
    """The value of a '- Name: value' line in an issue block."""
    return re.search(rf"^- {name}: (.*)$", block, re.M).group(1).strip()


def parse_issue(block: str) -> Issue:
    """Parse one '## #N title' block of the backup."""
    number, title = re.match(r"## #(\d+) (.*)", block).groups()
    labels = meta(block, "Labels")
    parent, subs = meta(block, "Parent").split(" · Sub-issues: ")
    blocked_by, blocking = meta(block, "Blocked by").split(" · Blocking: ")
    body_part = block.split("\n### Body\n", 1)[1]
    body, comment_part = re.split(r"\n### Comments \(\d+\)\n",
                                  body_part, maxsplit=1)
    # each comment starts with its header line; the text runs to the next
    pieces = re.split(r"^#### Comment \d+ — (.+?), (\S+)$",
                      comment_part, flags=re.M)
    comments = [
        Comment(pieces[i], pieces[i + 1], pieces[i + 2].strip())
        for i in range(1, len(pieces), 3)
    ]
    return Issue(
        number=int(number),
        title=title.strip(),
        state=meta(block, "State").split()[0],
        labels=[] if labels == NONE else [
            label.strip() for label in labels.split(",")],
        parent=(numbers(parent) or [None])[0],
        sub_issues=numbers(subs),
        blocked_by=numbers(blocked_by),
        blocking=numbers(blocking),
        relates_to=numbers(meta(block, "Relates to")),
        body=body.strip(),
        comments=comments,
    )


def parse_backup(path: Path | None = None) -> dict[int, Issue]:
    """Every issue of the backup, by number; SystemExit if it is absent."""
    path = path or BACKUP
    if not path.exists():
        raise SystemExit(f"{path}: no backup yet — run `backup` first, "
                         "then `backup-verify`")
    blocks = re.split(r"\n---\n\n(?=## #\d+ )", path.read_text())
    issues = [parse_issue(b) for b in blocks if re.match(r"## #\d+ ", b)]
    return {i.number: i for i in issues}


def cell(values: list[int]) -> str:
    """Issue numbers as '#1, #2', or '–'."""
    return ", ".join(f"#{n}" for n in values) or NONE


def render_original(issue: Issue) -> str:
    """The issue as an agent reads it: metadata, body, comments."""
    parent = [issue.parent] if issue.parent else []
    lines = [
        f"# #{issue.number} {issue.title}",
        "",
        f"State: {issue.state} · Labels: "
        f"{', '.join(issue.labels) or NONE}",
        f"Parent: {cell(parent)} · Sub-issues: {cell(issue.sub_issues)}"
        f" · Blocked by: {cell(issue.blocked_by)}"
        f" · Blocking: {cell(issue.blocking)}"
        f" · Relates to: {cell(issue.relates_to)}",
        "",
        "### Body",
        "",
        issue.body,
        "",
        f"### Comments ({len(issue.comments)})",
    ]
    for n, c in enumerate(issue.comments, 1):
        lines += ["", f"#### Comment {n} — {c.author}, {c.created}", "",
                  c.body]
    return "\n".join(lines) + "\n"


# --- drafts ---------------------------------------------------------


@dataclass
class Draft:
    """One drafted issue: header fields and the new body."""

    key: str
    issue: int | None
    action: str
    target: int | None
    title: str
    labels: list[str]
    parent: int | None
    blocked_by: list[int]
    blocking: list[int]
    relates_to: list[int]
    milestone: str | None
    reason: str
    evidence: str
    flag: str
    body: str


def cell_numbers(key: str, name: str, value: str) -> list[int]:
    """Issue numbers of a relation cell; anything else is an error."""
    if value == NONE:
        return []
    items = [x.strip() for x in value.split(",")]
    if not all(re.fullmatch(r"#?\d+", x) for x in items):
        raise ValueError(f"{key}: {name} must list issue numbers only, "
                         f"got {value!r}")
    return [int(x.lstrip("#")) for x in items]


def check_key(d: Draft) -> None:
    """The file key must name the issue the draft writes."""
    part = re.fullmatch(r"(\d+)-s\d+", d.key)
    if d.key.isdigit():
        if d.issue != int(d.key):
            raise ValueError(f"{d.key}: key and Issue {d.issue} differ")
    elif part:
        if (d.issue is not None or d.action != "new"
                or d.target != int(part.group(1))):
            raise ValueError(f"{d.key}: a split part key needs Issue new, "
                             f"Action new, Target {part.group(1)}")
    else:
        raise ValueError(f"{d.key}: key must be N or N-sK")


def parse_draft(text: str, key: str) -> Draft:
    """Parse a draft file; ValueError names the header at fault."""
    head, _, body = text.partition("\n---\n")
    fields = {}
    for line in head.strip().splitlines():
        name, sep, value = line.partition(":")
        if not sep or name.strip() not in DRAFT_HEADERS:
            raise ValueError(f"{key}: unknown header line {line!r}")
        fields[name.strip()] = value.strip()
    missing = [h for h in DRAFT_HEADERS if h not in fields]
    if missing:
        raise ValueError(f"{key}: missing header {', '.join(missing)}")
    if fields["Action"] not in ACTIONS:
        raise ValueError(f"{key}: Action {fields['Action']!r} unknown")
    if fields["Action"] == "to-ideas" and IDEAS is None:
        raise ValueError(f"{key}: Action to-ideas needs an Ideas issue "
                         "(ideas_issue in rewrite.json)")
    milestone = fields["Milestone"]
    if milestone != NONE and milestone not in MILESTONES:
        raise ValueError(f"{key}: Milestone {milestone!r} unknown")

    def many(name):
        return cell_numbers(key, name, fields[name])

    def one(name):
        found = many(name)
        if len(found) > 1:
            raise ValueError(f"{key}: {name} takes one number")
        return found[0] if found else None

    def text_or_empty(name):
        return "" if fields[name] == NONE else fields[name]

    issue = fields["Issue"]
    d = Draft(
        key=key,
        issue=None if issue == "new" else one("Issue"),
        action=fields["Action"],
        target=one("Target"),
        title=fields["Title"],
        labels=[] if fields["Labels"] == NONE else [
            label.strip() for label in fields["Labels"].split(",")],
        parent=one("Parent"),
        blocked_by=many("Blocked-by"),
        blocking=many("Blocking"),
        relates_to=many("Relates-to"),
        milestone=None if milestone == NONE else milestone,
        reason=text_or_empty("Reason"),
        evidence=text_or_empty("Evidence"),
        flag=text_or_empty("Flag"),
        body=body.strip() + "\n" if body.strip() else "",
    )
    check_key(d)
    return d


# --- format check ---------------------------------------------------

HEADINGS = list(DEFAULTS["format"]["headings"])
CORE_LABELS = set(DEFAULTS["core_labels"])
BODY_ACTIONS = {"rewrite", "split", "new"}
MAX_TITLE = DEFAULTS["format"]["max_title"]
ALLOWED_NAMES = set(DEFAULTS["format"]["allowed_names"])
NO_GERMAN = DEFAULTS["format"]["no_german"]
CODE_SECTIONS = list(DEFAULTS["format"]["code_sections"])
DECISION_SECTION = DEFAULTS["format"]["decision_section"]
# the rules a code section is spared: files and code may stand there
CODE_RULES = frozenset({"path", "identifier", "backtick"})
# a fence line: ``` or ~~~ (or longer), an info string may follow
FENCE = re.compile(r"\s*(`{3,}|~{3,})")
EXT = r"py|md|ts|tsx|js|jsx|json|yaml|yml|toml|sql|css|html|env|sh|txt"


def token_rules(names: list[str] | None,
                dirs: list[str]) -> list[tuple[str, str]]:
    """The token rules named in names (None: all), in a fixed order.

    dirs are the repo's top folders; a path starts with one of them.
    """
    folders = "|".join(re.escape(d) for d in dirs)
    rules = [
        ("path", rf"\b[\w-]+\.(?:{EXT})\b|(?<!\w)\.env\b"),
        # a repo folder followed by a lowercase segment; "app/PWA" is
        # prose
        *([("path", rf"(?<![\w/])(?:{folders})/(?=[a-z_.])")]
          if dirs else []),
        ("path", r"(?<![\w/])/[a-z_]+"),
        ("path", r"(?<![\w-])--[a-z][\w-]*"),
        ("identifier",
         r"\b[A-Za-z0-9]+_[A-Za-z0-9_]+\b|(?<![\w.])_[A-Za-z]\w*"),
        # a call; "user(s)" is prose
        ("identifier", r"\b\w+\((?!s\))[^)\s]*\)|\b\w+\.\w+\("),
        ("identifier", r"\b[a-z_]{2,}\.[A-Za-z_]{2,}\b"
                       r"|\b[A-Z][a-z]+\.[a-z_]{2,}\b"),
        ("identifier", r"\b[A-Z][a-z0-9]+[A-Z]\w*|\b[a-z]+[A-Z]\w*"
                       r"|\b[A-Z]{2,}[a-z]{2,}\w*"),
        ("backtick", r"`"),
        ("issue-ref", r"(?<![\w&])#\d+"),
        ("date", r"\b\d{4}-\d{2}-\d{2}\b"),
        ("pointer", r"(?i)decision log|\bspec\b"
                    r"|\b(?:the|this|see) plan\b"),
    ]
    return [(r, p) for r, p in rules if names is None or r in names]


TOKEN_RULES = token_rules(DEFAULTS["format"]["token_rules"],
                          DEFAULTS["format"]["path_dirs"])
GERMAN = (r"[äöüÄÖÜß]|(?i:\b(?:und|nicht|oder|wird|der|das|ist|eine?"
          r"|auch|wenn|gibt|sich|keine?|bei|wurde|werden|sind|noch|nur"
          r"|schon|jetzt)\b)")
# quoted UI text may stay in the old language ("Notiz hinzufügen")
QUOTED = r'"[^"\n]*"|\'[^\'\n]*\'|“[^”\n]*”|„[^“”\n]*[“”]|‘[^’\n]*’'


def token_errors(text: str, where: str = "",
                 skip: frozenset[str] = frozenset()) -> list[str]:
    """Paths, code names, references and pointers in text; the rules
    named in skip are not applied (a code section)."""
    errors = []
    for rule, pattern in TOKEN_RULES:
        if rule in skip:
            continue
        hits = [m.group(0) for m in re.finditer(pattern, text)]
        # a hit that is, or is part of, an allowed name is no hit
        hits = [h for h in hits
                if not any(h in name for name in ALLOWED_NAMES)]
        if hits:
            errors.append(f"{rule}: {sorted(set(hits))}{where}")
    return errors


def german_errors(text: str, where: str = "") -> list[str]:
    """German words outside quotes.

    A heuristic for repos whose old issues are German and whose new
    ones are English; format.no_german switches it on.
    """
    if not NO_GERMAN:
        return []
    found = re.findall(GERMAN, re.sub(QUOTED, "", text))
    return [f"german: {sorted(set(found))}{where}"] if found else []


def split_sections(body: str) -> list[tuple[str, str]]:
    """The body as (heading, text) pairs, the text with its heading
    line; text before the first heading has the heading ''.

    A '#' line inside a fenced code block is code, not a heading. A
    fence closes on a bare fence of the same character and at least
    its length; one left open runs to the end.
    """
    parts: list[tuple[str, list[str]]] = [("", [])]
    fence = None
    for line in body.splitlines():
        mark = FENCE.match(line)
        if fence is None and mark:
            fence = mark.group(1)
        elif (fence and mark and mark.group(1)[0] == fence[0]
              and len(mark.group(1)) >= len(fence)
              and not line[mark.end():].strip()):
            fence = None
        elif fence is None and line.startswith("#"):
            parts.append((line.strip(), []))
        parts[-1][1].append(line)
    return [(head, "\n".join(lines)) for head, lines in parts]


def body_errors(body: str) -> list[str]:
    """Format violations inside a draft body."""
    errors = []
    parts = split_sections(body)
    heads = [head for head, _ in parts if head]
    if heads != HEADINGS:
        errors.append(f"headings: {heads} instead of {HEADINGS}")
    # no length rule: 200 words is a guideline (owner decided)
    if not CODE_SECTIONS:
        return errors + token_errors(body)
    # with code sections, each section is checked on its own and named
    for head, text in parts:
        where = f" in {head}" if head else " before the first heading"
        skip = CODE_RULES if head in CODE_SECTIONS else frozenset()
        errors += token_errors(text, where, skip)
    return errors


def related(d: Draft) -> list[int]:
    """Every issue number a draft links to."""
    one = [x for x in (d.parent, d.target) if x]
    return one + d.blocked_by + d.blocking + d.relates_to


def check_format(draft: Draft) -> list[str]:
    """Every format violation of a draft; empty means it passes."""
    errors = [f"relation: #{n} is closed in the backup"
              for n in related(draft)
              if n in backup() and backup()[n].state != "OPEN"]
    if draft.action == "to-ideas":
        return errors + german_errors(draft.body)
    if draft.action not in BODY_ACTIONS:
        # the reason is posted as the closing comment
        if not draft.reason.strip():
            errors.append("reason: empty, it is posted when closing")
        return (errors + german_errors(draft.reason, " in reason")
                + token_errors(draft.reason, " in reason"))
    errors += german_errors(draft.title + "\n" + draft.body)
    title = draft.title
    if "\n" in title or len(title) > MAX_TITLE or title.endswith("."):
        errors.append(f"title: {title!r} (one line, ≤ {MAX_TITLE}, "
                      "no trailing period)")
    errors += token_errors(title, " in title")
    if not CORE_LABELS & set(draft.labels):
        errors.append(f"label: {draft.labels} has none of "
                      f"{sorted(CORE_LABELS)}")
    return errors + body_errors(draft.body)


def _pytest_runner(run_dir: Path) -> tuple[int, str]:
    """Run the run folder's own suite; its exit code and last lines."""
    import subprocess
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"], cwd=run_dir,
        capture_output=True, text=True)
    return done.returncode, (done.stdout + done.stderr).strip()


def selftest(run_dir: Path = RUN, runner=None,
             have_pytest: bool | None = None) -> int:
    """The suite's own verdict, or 2 and 'not run'. Never a substitute.

    Without pytest there is nothing to report and nothing that may
    stand in for it; the caller's job is then to pass the line on.
    """
    if have_pytest is None:
        have_pytest = importlib.util.find_spec("pytest") is not None
    if not have_pytest:
        print(f"suite: not run (pytest is missing — "
              f"{sys.executable} -m pip install pytest). "
              "Report this line; a stand-in you write is not the suite.")
        return 2
    runner = runner or _pytest_runner
    code, output = runner(run_dir)
    print(output)
    print(f"suite: {'pass' if code == 0 else 'FAIL'} "
          f"(pytest exit {code})")
    return code


def prompt_drift(run_dir: Path = RUN) -> list[str]:
    """Configured headings the draft prompt does not name."""
    prompt = run_dir / "prompts" / "draft.md"
    if not prompt.exists():
        return []
    text = prompt.read_text()
    return [h for h in HEADINGS if h not in text]


def check(batch: str, run_dir: Path = RUN) -> int:
    """Check every draft of a batch; 1 if any fails."""
    missing = prompt_drift(run_dir)
    if missing:
        print(f"format drift: prompts/draft.md does not name "
              f"{', '.join(missing)} — the drafters follow its words, "
              "not this checker")
    failed = False
    drafts = run_dir / "batches" / batch / "drafts"
    for path in sorted(drafts.glob("*.md")):
        try:
            errors = check_format(parse_draft(path.read_text(), path.stem))
        except ValueError as exc:
            errors = [str(exc)]
        for error in errors:
            print(f"{path.stem}: {error}")
            failed = True
    if not failed:
        print("check: all pass")
    return 1 if failed else 0


# --- tables and status ----------------------------------------------


@dataclass
class Row:
    """One row of a batch's review table."""

    applied: str
    key: str
    action: str
    title: str
    evidence: str
    flag: str
    ok: str


def escape(value: str) -> str:
    """A table cell: pipes escaped, no line breaks."""
    return value.replace("|", "\\|").replace("\n", " ")


def save_table(path: Path, rows: list[Row]) -> None:
    """Write rows as a markdown table."""
    lines = ["| " + " | ".join(TABLE_HEAD) + " |",
             "|" + "---|" * len(TABLE_HEAD)]
    for r in rows:
        cells = [r.applied, r.key, r.action, r.title, r.evidence, r.flag,
                 r.ok]
        lines.append("| " + " | ".join(escape(c) for c in cells) + " |")
    path.write_text("\n".join(lines) + "\n")


def load_table(path: Path) -> list[Row]:
    """Read the rows of a table written by save_table."""
    rows = []
    for line in path.read_text().splitlines()[2:]:
        # split on pipes that are not escaped
        cells = re.split(r"(?<!\\)\|", line.strip())[1:-1]
        rows.append(Row(*[c.strip().replace("\\|", "|") for c in cells]))
    return rows


def batch_names(run_dir: Path) -> list[str]:
    """Batches on disk: known order first, any other by name."""
    root = run_dir / "batches"
    found = {p.name for p in root.iterdir()} if root.exists() else set()
    known = [b for b in BATCH_ORDER if b in found]
    return known + sorted(found - set(BATCH_ORDER))


def status(run_dir: Path = RUN) -> dict[str, tuple[str, Row]]:
    """Every applied row by key; a later batch wins."""
    state = {}
    for batch in batch_names(run_dir):
        table = run_dir / "batches" / batch / "table.md"
        if not table.exists():
            continue
        for row in load_table(table):
            if row.applied.startswith("✓"):
                state[row.key] = (batch, row)
    return state


def final_state(run_dir: Path = RUN) -> dict[str, tuple[str, Row]]:
    """Every decided row by key: applied, or approved by the owner.

    The run drafts and decides all batches before it writes to GitHub
    (owner decided), so an approved row already settles its issue. A
    later batch wins.
    """
    state = {}
    for batch in batch_names(run_dir):
        table = run_dir / "batches" / batch / "table.md"
        if not table.exists():
            continue
        for row in load_table(table):
            if row.applied.startswith("✓") or approved(row):
                state[row.key] = (batch, row)
    return state


def decided_draft(key: str, run_dir: Path = RUN) -> Draft | None:
    """The draft of the row that settles key, if any."""
    hit = final_state(run_dir).get(key)
    if not hit:
        return None
    folder = run_dir / "batches" / hit[0]
    path = folder / "applied" / f"{key}.md"
    if not hit[1].applied.startswith("✓") or not path.exists():
        path = folder / "drafts" / f"{key}.md"
    return parse_draft(path.read_text(), key)


def where(batch: str, row: Row) -> str:
    """'applied in B1' or 'decided in B1'."""
    verb = "applied" if row.applied.startswith("✓") else "decided"
    return f"{verb} in {batch}"


def applied_draft(key: str, run_dir: Path = RUN) -> Draft | None:
    """The draft that was last applied for key, if any.

    Reads the snapshot taken when the row was ticked, so a later edit
    of the draft file does not change what counts as written.
    """
    hit = status(run_dir).get(key)
    if not hit:
        return None
    folder = run_dir / "batches" / hit[0]
    path = folder / "applied" / f"{key}.md"
    if not path.exists():
        path = folder / "drafts" / f"{key}.md"
    return parse_draft(path.read_text(), key)


def untick(key: str, run_dir: Path = RUN) -> None:
    """Forget that key was applied (after a restore)."""
    hit = status(run_dir).get(key)
    if not hit:
        return
    folder = run_dir / "batches" / hit[0]
    rows = load_table(folder / "table.md")
    for r in rows:
        if r.key == key:
            r.applied = ""
    save_table(folder / "table.md", rows)
    (folder / "applied" / f"{key}.md").unlink(missing_ok=True)


def todo(run_dir: Path = RUN) -> list[int]:
    """Issues open in the backup that no decided row covers yet."""
    state = final_state(run_dir)
    return [n for n, i in sorted(parse_backup().items())
            if i.state == "OPEN" and str(n) not in state]


def render_draft(d: Draft) -> str:
    """A draft file for d; parse_draft reads it back unchanged."""
    def nums(values):
        return ", ".join(str(n) for n in values) or NONE

    head = {
        "Issue": str(d.issue) if d.issue else "new",
        "Action": d.action,
        "Target": str(d.target) if d.target else NONE,
        "Title": d.title,
        "Labels": ", ".join(d.labels) or NONE,
        "Parent": str(d.parent) if d.parent else NONE,
        "Blocked-by": nums(d.blocked_by),
        "Blocking": nums(d.blocking),
        "Relates-to": nums(d.relates_to),
        "Milestone": d.milestone or NONE,
        "Reason": d.reason or NONE,
        "Evidence": d.evidence or NONE,
        "Flag": d.flag or NONE,
    }
    lines = [f"{k}: {v}" for k, v in head.items()]
    return "\n".join(lines) + "\n---\n" + d.body


# --- live side: gh --------------------------------------------------

RANK = {"rewrite": 0, "split": 0, "new": 1}
TARGETED = {"new", "duplicate-of", "merge-into"}
CLOSING = {"close-done", "close-obsolete", "duplicate-of", "merge-into",
           "to-ideas"}
RELATE = ("mutation($a: ID!, $b: ID!) { addRelatesTo(input: "
          "{issueId: $a, relatedIssueId: $b}) { clientMutationId } }")
DELETE_COMMENT = ("mutation($id: ID!) { deleteIssueComment(input: "
                  "{id: $id}) { clientMutationId } }")
LIVE_QUERY = """query($owner: String!, $name: String!, $n: Int!) {
repository(owner: $owner, name: $name) { issue(number: $n) { id number
title body state
stateReason labels(first: 20) { nodes { name } } milestone { title }
duplicateOf { number } parent { number }
subIssues(first: 50) { nodes { number } }
blockedBy(first: 50) { nodes { number } }
blocking(first: 50) { nodes { number } }
relatesTo(first: 50) { nodes { number } }
comments(first: 100) { nodes { id createdAt body author { login } } }
} } }"""


GHOST = "ghost"  # GitHub's name for a deleted account


class GhError(RuntimeError):
    """A gh call that exited non-zero."""


@dataclass
class LiveComment:
    """One comment as GitHub has it now; id is the node id."""

    id: str
    author: str
    created: str
    body: str


@dataclass
class Live:
    """One issue as GitHub has it now."""

    node_id: str
    number: int
    title: str
    body: str
    state: str
    labels: list[str]
    comments: list[LiveComment]
    parent: int | None
    sub_issues: list[int]
    blocked_by: list[int]
    blocking: list[int]
    relates_to: list[int]
    milestone: str | None
    state_reason: str | None
    duplicate_of: int | None


def run(argv: list[str], stdin: str | None = None) -> str:
    """Run one gh call; GhError on a non-zero exit."""
    import shlex
    import subprocess
    done = subprocess.run(argv, input=stdin, capture_output=True,
                          text=True)
    if done.returncode:
        raise GhError(f"{shlex.join(argv)}: {done.stderr.strip()}")
    return done.stdout


def repo_args() -> list[str]:
    """The owner and name variables of a GraphQL call on the repo."""
    owner, name = REPO_SLUG.split("/")
    return ["-f", f"owner={owner}", "-f", f"name={name}"]


def login(actor: dict | None) -> str:
    """The login of an author; a deleted account reads as GHOST."""
    return (actor or {}).get("login") or GHOST


def fetch_live(n: int) -> Live:
    """The issue as GitHub has it now (one GraphQL query)."""
    out = run(["gh", "api", "graphql", "-f", f"query={LIVE_QUERY}",
               *repo_args(), "-F", f"n={n}"])
    i = json.loads(out)["data"]["repository"]["issue"]

    def nums(conn):
        return [x["number"] for x in i[conn]["nodes"]]

    return Live(
        node_id=i["id"], number=i["number"], title=i["title"],
        body=i["body"], state=i["state"],
        labels=[x["name"] for x in i["labels"]["nodes"]],
        comments=[LiveComment(c["id"], login(c["author"]),
                              c["createdAt"], c["body"])
                  for c in i["comments"]["nodes"]],
        parent=(i["parent"] or {}).get("number"),
        sub_issues=nums("subIssues"), blocked_by=nums("blockedBy"),
        blocking=nums("blocking"), relates_to=nums("relatesTo"),
        milestone=(i["milestone"] or {}).get("title"),
        state_reason=i["stateReason"],
        duplicate_of=(i["duplicateOf"] or {}).get("number"),
    )


_NODE_IDS: dict[int, str] = {}


def node_id(n: int) -> str:
    """The GraphQL node id of issue n (cached)."""
    if n not in _NODE_IDS:
        _NODE_IDS[n] = run(["gh", "issue", "view", str(n), "-R",
                            REPO_SLUG, "--json", "id", "--jq",
                            ".id"]).strip()
    return _NODE_IDS[n]


_BACKUP: dict[int, Issue] = {}


def backup() -> dict[int, Issue]:
    """The parsed backup, read once."""
    if not _BACKUP:
        _BACKUP.update(parse_backup())
    return _BACKUP


# --- live side: taking and verifying the backup ---------------------

COMMENT_FIELDS = "createdAt body author { login }"
ISSUE_FIELDS = f"""number title body state stateReason url createdAt
closedAt author {{ login }} labels(first: 100) {{ nodes {{ name }} }}
parent {{ number }} subIssues(first: 100) {{ nodes {{ number }} }}
blockedBy(first: 100) {{ nodes {{ number }} }}
blocking(first: 100) {{ nodes {{ number }} }}
relatesTo(first: 100) {{ nodes {{ number }} }}
comments(first: 100) {{ pageInfo {{ hasNextPage endCursor }}
nodes {{ {COMMENT_FIELDS} }} }}"""
ISSUES_QUERY = f"""query($owner: String!, $name: String!,
$cursor: String) {{ repository(owner: $owner, name: $name) {{
issues(first: 50, after: $cursor, states: [OPEN, CLOSED],
orderBy: {{field: CREATED_AT, direction: ASC}}) {{
pageInfo {{ hasNextPage endCursor }} nodes {{ {ISSUE_FIELDS} }} }} }} }}"""
COMMENTS_QUERY = f"""query($owner: String!, $name: String!, $n: Int!,
$cursor: String) {{ repository(owner: $owner, name: $name) {{
issue(number: $n) {{ comments(first: 100, after: $cursor) {{
pageInfo {{ hasNextPage endCursor }} nodes {{ {COMMENT_FIELDS} }}
}} }} }} }}"""
BACKUP_INTRO = ("Unchanged dump of every issue (open and closed) with "
                "all comments, taken before the issue rewrite. Ground "
                "truth for checking that no knowledge was lost.")


def fetch_issues() -> list[dict]:
    """Every issue of the repo, open and closed, with all comments,
    as GraphQL nodes in number order (paginated)."""
    nodes, cursor = [], None
    while True:
        argv = ["gh", "api", "graphql", "-f", f"query={ISSUES_QUERY}",
                *repo_args()]
        page = json.loads(run(argv + (["-f", f"cursor={cursor}"]
                                      if cursor else [])))
        page = page["data"]["repository"]["issues"]
        nodes += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]
    for node in nodes:
        comments = node["comments"]
        while comments["pageInfo"]["hasNextPage"]:
            more = json.loads(run([
                "gh", "api", "graphql", "-f", f"query={COMMENTS_QUERY}",
                *repo_args(), "-F", f"n={node['number']}", "-f",
                f"cursor={comments['pageInfo']['endCursor']}"]))
            more = more["data"]["repository"]["issue"]["comments"]
            comments["nodes"] += more["nodes"]
            comments["pageInfo"] = more["pageInfo"]
    return sorted(nodes, key=lambda x: x["number"])


def node_text(node: dict) -> str:
    """One issue node as a backup block, as parse_issue reads it."""
    def lf(text):
        return (text or "").replace("\r\n", "\n")

    def nums(conn):
        return cell([x["number"] for x in node[conn]["nodes"]])

    state = node["state"]
    if state == "CLOSED" and node.get("stateReason"):
        state += f" ({node['stateReason']})"
    created = node["createdAt"] + (
        f" · Closed: {node['closedAt']}"
        if node["state"] == "CLOSED" and node.get("closedAt") else "")
    parent = [node["parent"]["number"]] if node.get("parent") else []
    labels = ", ".join(x["name"] for x in node["labels"]["nodes"])
    comments = node["comments"]["nodes"]
    lines = [
        f"## #{node['number']} {node['title']}", "",
        f"- State: {state}",
        f"- Author: {login(node['author'])}",
        f"- Created: {created}",
        f"- Labels: {labels or NONE}",
        f"- Parent: {cell(parent)} · Sub-issues: {nums('subIssues')}",
        f"- Blocked by: {nums('blockedBy')} · Blocking: {nums('blocking')}",
        f"- Relates to: {nums('relatesTo')}",
        f"- URL: {node['url']}",
        "", "### Body", "", lf(node["body"]), "",
        f"### Comments ({len(comments)})", "",
    ]
    for j, c in enumerate(comments, 1):
        lines += [f"#### Comment {j} — {login(c['author'])}, "
                  f"{c['createdAt']}", "", lf(c["body"]), ""]
    return "\n".join(lines) + "\n"


def render_backup(slug: str, day: str, nodes: list[dict]) -> str:
    """The backup file: a header, then every issue node in order."""
    head = [f"# Issue backup {slug} — {day}", "", BACKUP_INTRO, "",
            f"Issues: {len(nodes)}"]
    return "\n".join(head) + "\n\n" + "".join(
        f"---\n\n{node_text(x)}" for x in nodes)


def take_backup(path: Path | None = None, run_dir: Path = RUN) -> Path:
    """Write the backup of every issue and backup.sha256 in run_dir.

    Refuses to overwrite a backup: it is the ground truth of the run.
    """
    import datetime
    import hashlib
    import os
    path = path or BACKUP
    if path.exists():
        raise SystemExit(f"refused: {path} exists; the backup is the "
                         "ground truth and is never overwritten")
    text = render_backup(REPO_SLUG, datetime.date.today().isoformat(),
                         fetch_issues())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    where_ = os.path.relpath(path, run_dir).replace(os.sep, "/")
    (run_dir / "backup.sha256").write_text(f"{digest}  {where_}\n")
    _BACKUP.clear()
    return path


def issue_differences(old: Issue, new: Issue) -> list[str]:
    """How new differs from old, whitespace-normalised; [] if not."""
    found = []
    if old.title.strip() != new.title.strip():
        found.append("title differs")
    if old.state != new.state:
        found.append(f"state {old.state}, live {new.state}")
    if sorted(old.labels) != sorted(new.labels):
        found.append(f"labels {old.labels}, live {new.labels}")
    for name in ("parent", "sub_issues", "blocked_by", "blocking",
                 "relates_to"):
        if getattr(old, name) != getattr(new, name):
            found.append(f"{name} {getattr(old, name)}, "
                          f"live {getattr(new, name)}")
    if normalize(old.body) != normalize(new.body):
        found.append("body differs")
    if [(c.author, c.created, normalize(c.body)) for c in old.comments] \
            != [(c.author, c.created, normalize(c.body))
                for c in new.comments]:
        found.append(f"comments differ ({len(old.comments)} in the "
                     f"backup, {len(new.comments)} live)")
    return found


def verify_backup(path: Path | None = None) -> int:
    """Compare every issue of the backup with GitHub; 1 on any
    difference, an issue missing on either side included."""
    issues = parse_backup(path)
    live = {x["number"]: parse_issue(node_text(x)) for x in fetch_issues()}
    count = 0
    for n, issue in sorted(issues.items()):
        found = issue_differences(issue, live[n]) if n in live \
            else ["not on GitHub"]
        for d in found:
            print(f"#{n}: {d}")
        count += len(found)
    for n in sorted(set(live) - set(issues)):
        print(f"#{n}: not in the backup")
        count += 1
    print(f"backup-verify: {len(issues)} issues, {count} differences")
    return 1 if count else 0


# --- live side: drift, rows, commands -------------------------------


def normalize(text: str) -> str:
    """Text compared without line-ending and trailing-space noise."""
    lines = text.replace("\r\n", "\n").split("\n")
    return "\n".join(line.rstrip() for line in lines).strip()


def drift(issue: Issue, live: Live, applied: Draft | None,
          own: frozenset[str] = frozenset()) -> str | None:
    """Why live differs from what the run expects; None if it does not.

    Expected is the applied draft when the issue was written in this
    run, else the backup. A comment is known by author, date and
    text; comments whose text is in own were posted by this run.
    """
    if applied and applied.action in BODY_ACTIONS:
        title, body, labels = applied.title, applied.body, applied.labels
        milestone = MILESTONES.get(applied.milestone or "")
        parent = applied.parent or issue.parent
    else:
        title, body, labels = issue.title, issue.body, issue.labels
        milestone, parent = None, issue.parent
    reasons = []
    if live.state != "OPEN":
        reasons.append(f"state {live.state}")
    if live.title.strip() != title.strip():
        reasons.append("title changed")
    if normalize(live.body) != normalize(body):
        reasons.append("body changed")
    if set(live.labels) != set(labels):
        reasons.append(f"labels {sorted(live.labels)}")
    if live.milestone != milestone:
        reasons.append(f"milestone {live.milestone}")
    if live.parent != parent:
        reasons.append(f"parent {live.parent}")
    known = {(c.author, c.created): normalize(c.body)
             for c in issue.comments}
    seen, edited, extra = set(), 0, 0
    for c in live.comments:
        k = (c.author, c.created)
        if k in known:
            seen.add(k)
            edited += normalize(c.body) != known[k]
        elif normalize(c.body) not in own:
            extra += 1
    if edited:
        reasons.append(f"{edited} comment edited")
    if extra:
        reasons.append(f"comments +{extra}")
    if len(known) > len(seen):
        reasons.append(f"comments -{len(known) - len(seen)}")
    return ", ".join(reasons) or None


def build_rows(drafts: list[Draft],
               loss: dict[str, tuple[int, int]]) -> list[Row]:
    """Table rows for drafts; loss[key] = (missing, added), -1 = none."""
    rows = []
    for d in drafts:
        flags = [d.flag] if d.flag else []
        missing, added = loss.get(d.key, (0, 0))
        if missing == -1:
            flags.append("loss: ?")
        elif missing:
            flags.append(f"loss: {missing}")
        if added:
            flags.append(f"added: {added}")
        if d.milestone:
            flags.append(d.milestone.lower())
        if d.action != "rewrite":
            flags.append(d.action)
        rows.append(Row("", d.key, d.action, d.title, d.evidence,
                        "; ".join(flags), ""))
    return rows


def approved(row: Row) -> bool:
    """The owner said yes to the row, or to the batch for a rewrite."""
    if row.ok == "yes":
        return True
    return row.ok == "batch" and row.action == "rewrite" and not row.flag


def relate(a: str, b: str) -> tuple[list[str], None]:
    """The GraphQL call that links two issues with relates to."""
    return (["gh", "api", "graphql", "-f", f"query={RELATE}",
             "-f", f"a={a}", "-f", f"b={b}"], None)


def relation_commands(n: int, d: Draft, live: Live | None,
                      node) -> list[tuple[list[str], str | None]]:
    """The relation calls of d that live does not have yet."""
    edit = ["gh", "issue", "edit", str(n), "-R", REPO_SLUG]
    cmds = []
    if d.parent and (live is None or live.parent != d.parent):
        cmds.append((edit + ["--parent", str(d.parent)], None))
    for flag, wanted, have in (
            ("--add-blocked-by", d.blocked_by,
             live.blocked_by if live else []),
            ("--add-blocking", d.blocking, live.blocking if live else [])):
        missing = [str(x) for x in wanted if x not in have]
        if missing:
            cmds.append((edit + [flag, ",".join(missing)], None))
    related = d.relates_to + ([d.target] if d.action == "new" else [])
    have = live.relates_to if live else []
    for r in related:
        if r not in have:
            cmds.append(relate(node(n), node(r)))
    return cmds


def own_comments(d: Draft, ideas: int | None = None) -> frozenset[str]:
    """The comment texts this draft posts on its own issue."""
    ideas = IDEAS if ideas is None else ideas
    return frozenset(normalize(x) for x in (
        f"Closed: {d.reason}", f"Absorbed into the Ideas list (#{ideas})."))


def posted(live: Live | None, text: str) -> bool:
    """Whether live already has a comment with exactly this text."""
    return bool(live) and any(normalize(c.body) == normalize(text)
                              for c in live.comments)


def commands_for(d: Draft, live: Live | None, node,
                 ideas: int | None = None, ideas_live: Live | None = None,
                 ) -> list[tuple[list[str], str | None]]:
    """The gh calls that write draft d; (argv, stdin) pairs.

    A comment the issue already has is not posted again, so a row
    that failed halfway can run once more.
    """
    ideas = IDEAS if ideas is None else ideas
    for n_ in [d.issue] + related(d):
        if n_ and n_ in backup() and backup()[n_].state != "OPEN":
            raise ValueError(f"#{n_} is closed in the backup")
    n = str(d.issue)
    comment = ["gh", "issue", "comment", n, "-R", REPO_SLUG]
    close = ["gh", "issue", "close", n, "-R", REPO_SLUG]

    def say(text):
        return [] if posted(live, text) else [
            (comment + ["--body", text], None)]

    if d.action in ("rewrite", "split"):
        edit = ["gh", "issue", "edit", n, "-R", REPO_SLUG, "--title",
                d.title, "--body-file", "-"]
        add = [x for x in d.labels if x not in live.labels]
        remove = [x for x in live.labels if x not in d.labels]
        if add:
            edit += ["--add-label", ",".join(add)]
        if remove:
            edit += ["--remove-label", ",".join(remove)]
        if d.milestone and live.milestone != MILESTONES[d.milestone]:
            edit += ["--milestone", MILESTONES[d.milestone]]
        return [(edit, d.body)] + relation_commands(d.issue, d, live, node)
    if d.action == "new":
        create = ["gh", "issue", "create", "-R", REPO_SLUG, "--title",
                  d.title, "--body-file", "-", "--label",
                  ",".join(d.labels)]
        if PROJECT:
            create += ["--project", PROJECT]
        if d.milestone:
            create += ["--milestone", MILESTONES[d.milestone]]
        return [(create, d.body)]
    if d.action in ("close-done", "close-obsolete"):
        # "not planned" means "won't do": never used here (owner
        # decided)
        return say(f"Closed: {d.reason}") + [
            (close + ["--reason", "completed"], None)]
    if d.action in ("duplicate-of", "merge-into"):
        return say(f"Closed: {d.reason}") + [
            (close + ["--duplicate-of", str(d.target)], None)]
    if d.action == "to-ideas":
        idea = f"From #{n}: {d.body.strip()}"
        on_ideas = [] if ideas_live and any(
            c.body.startswith(f"From #{n}:") for c in ideas_live.comments
        ) else [(["gh", "issue", "comment", str(ideas), "-R", REPO_SLUG,
                  "--body-file", "-"], idea + "\n")]
        return on_ideas + say(f"Absorbed into the Ideas list (#{ideas}).") \
            + [(close + ["--duplicate-of", str(ideas)], None)]
    raise ValueError(f"{d.key}: no commands for action {d.action}")


# --- live side: batch operations ------------------------------------


def batch_dir(batch: str, run_dir: Path) -> Path:
    """The folder of one batch."""
    return run_dir / "batches" / batch


def batch_drafts(batch: str, run_dir: Path) -> dict[str, Draft]:
    """Every draft of a batch, by key."""
    folder = batch_dir(batch, run_dir) / "drafts"
    return {p.stem: parse_draft(p.read_text(), p.stem)
            for p in sorted(folder.glob("*.md"))}


def apply(batch: str, dry_run: bool, run_dir: Path = RUN,
          ideas: int | None = None) -> None:
    """Write the approved, unticked rows of a batch to GitHub."""
    import shlex
    ideas = IDEAS if ideas is None else ideas
    folder = batch_dir(batch, run_dir)
    table_path = folder / "table.md"
    rows = load_table(table_path)
    drafts = batch_drafts(batch, run_dir)
    differ = sorted({r.key for r in rows} ^ set(drafts))
    if differ:
        raise SystemExit(f"drafts and table differ: {differ} — rebuild "
                         "the table and get the owner's OK on the new "
                         "rows")
    # a target counts when this batch wrote it, or a later batch did
    # (that one superseded this batch's draft of it)
    order = batch_names(run_dir)
    done = {r.key for r in rows if r.applied.startswith("✓")} | {
        key for key, (b, _) in status(run_dir).items()
        if order.index(b) > order.index(batch)}
    # a new part only relates to its target: any batch's write is enough
    written = {key for key in status(run_dir)}
    latest = final_state(run_dir)

    def show(cmds):
        for argv, stdin in cmds:
            print(shlex.join(argv) + (" <<< body" if stdin else ""))

    def mark(row, value, d):
        row.applied = value
        save_table(table_path, rows)
        (folder / "applied").mkdir(exist_ok=True)
        (folder / "applied" / f"{row.key}.md").write_text(render_draft(d))
        done.add(row.key)

    for row in sorted(rows, key=lambda r: RANK.get(r.action, 2)):
        if row.applied.startswith("✓"):
            continue
        if not approved(row):
            print(f"{row.key}: not approved")
            continue
        hit = latest.get(row.key)
        if hit and hit[0] != batch:
            print(f"{row.key}: superseded by {hit[0]}")
            continue
        d = drafts[row.key]
        if row.action != d.action:
            print(f"{row.key}: action changed ({row.action} → {d.action})"
                  ", rebuild the table and get the owner's OK")
            continue
        errors = check_format(d)
        if errors:
            print(f"{row.key}: format: {'; '.join(errors)}")
            continue
        if d.action in TARGETED and str(d.target) not in (
                done | written if d.action == "new" else done):
            print(f"{row.key}: held, target #{d.target} not applied in "
                  f"{batch}")
            continue
        if d.action == "new":
            created = row.applied.startswith("created #")
            if dry_run:
                show([] if created else commands_for(d, None, node_id))
                print(f"  then relations of the new issue: "
                      f"{related(d)}")
                done.add(row.key)
                continue
            if created:
                number = int(row.applied.split("#")[1])
                live = fetch_live(number)
            else:
                (argv, stdin), = commands_for(d, None, node_id)
                number = int(run(argv, stdin).strip().rsplit("/", 1)[1])
                live = None
                # saved before the relations, so a rerun never creates
                # the issue twice
                row.applied = f"created #{number}"
                save_table(table_path, rows)
            for argv, stdin in relation_commands(number, d, live, node_id):
                run(argv, stdin)
            mark(row, f"✓ #{number}", d)
            continue
        live = fetch_live(d.issue)
        if not mismatches(d, live, ideas):
            print(f"{row.key}: already live")
            if not dry_run:
                mark(row, "✓", d)
            done.add(row.key)
            continue
        own = own_comments(d, ideas)
        issue = backup()[d.issue]
        # a row that failed halfway left the issue in this draft's state
        if (drift(issue, live, applied_draft(row.key, run_dir), own)
                and (reason := drift(issue, live, d, own))):
            print(f"{row.key}: drift: {reason}")
            continue
        ideas_live = fetch_live(ideas) if d.action == "to-ideas" else None
        cmds = commands_for(d, live, node_id, ideas, ideas_live)
        if dry_run:
            show(cmds)
            done.add(row.key)
            continue
        for argv, stdin in cmds:
            run(argv, stdin)
        mark(row, "✓", d)


def mismatches(d: Draft, live: Live,
               ideas: int | None = None) -> list[str]:
    """Where live differs from what draft d should have written."""
    ideas = IDEAS if ideas is None else ideas
    found = []
    if d.action in CLOSING:
        if live.state != "CLOSED":
            found.append(f"state {live.state}, expected CLOSED")
        if live.state_reason == "NOT_PLANNED":
            found.append("closed as not planned")
        target = ideas if d.action == "to-ideas" else d.target
        if d.action != "close-done" and d.action != "close-obsolete" \
                and live.duplicate_of != target:
            found.append(f"duplicate of {live.duplicate_of}, "
                         f"expected {target}")
        return found
    if live.state != "OPEN":
        found.append(f"state {live.state}")
    if live.title.strip() != d.title.strip():
        found.append("title differs")
    if normalize(live.body) != normalize(d.body):
        found.append("body differs")
    if set(live.labels) != set(d.labels):
        found.append(f"labels {live.labels}, expected {d.labels}")
    if d.milestone and live.milestone != MILESTONES[d.milestone]:
        found.append(f"milestone {live.milestone}")
    if live.parent != d.parent:
        found.append(f"parent {live.parent}, expected "
                     f"{d.parent or 'none'}")
    for name in ("blocked_by", "blocking", "relates_to"):
        missing = set(getattr(d, name)) - set(getattr(live, name))
        if missing:
            found.append(f"{name} misses {sorted(missing)}")
    return found


def verify(batch: str, run_dir: Path = RUN,
           ideas: int | None = None) -> int:
    """Compare every ticked row with GitHub; 1 on any mismatch.

    Approved rows that are not ticked count too: the next batch starts
    only when this one is fully written.
    """
    folder = batch_dir(batch, run_dir)
    drafts = batch_drafts(batch, run_dir)
    count, waiting = 0, 0
    for row in load_table(folder / "table.md"):
        if not row.applied.startswith("✓"):
            waiting += approved(row)
            continue
        snapshot = folder / "applied" / f"{row.key}.md"
        d = (parse_draft(snapshot.read_text(), row.key)
             if snapshot.exists() else drafts[row.key])
        number = d.issue or int(row.applied.split("#")[1])
        live = fetch_live(number)
        found = mismatches(d, live, ideas)
        links = d.relates_to + ([d.target] if d.action == "new" else [])
        for r in links if d.action not in CLOSING else []:
            other = fetch_live(r)
            if number not in other.relates_to:
                run(*relate(other.node_id, live.node_id))
                print(f"{row.key}: reverse relates-to added on #{r}")
        for m in found:
            print(f"{row.key}: {m}")
        count += len(found)
    print(f"verify: {count} mismatches, {waiting} rows not applied")
    return 1 if count or waiting else 0


def restore_commands(issue: Issue,
                     live: Live) -> list[tuple[list[str], str | None]]:
    """The gh calls that put title, body and labels back from backup."""
    n = str(issue.number)
    edit = ["gh", "issue", "edit", n, "-R", REPO_SLUG, "--title",
            issue.title, "--body-file", "-"]
    add = [x for x in issue.labels if x not in live.labels]
    remove = [x for x in live.labels if x not in issue.labels]
    if add:
        edit += ["--add-label", ",".join(add)]
    if remove:
        edit += ["--remove-label", ",".join(remove)]
    if live.milestone:
        edit += ["--remove-milestone"]
    cmds = [(edit, issue.body)]
    if live.state != "OPEN":
        cmds.append((["gh", "issue", "reopen", n, "-R", REPO_SLUG], None))
    return cmds


def comments_to_delete(issues: dict[int, Issue], lives: dict[int, Live],
                       state: dict[str, tuple[str, Row]],
                       clean: set[int]) -> list[tuple[int, str]]:
    """(issue, comment id) pairs that may be deleted.

    Only open issues rewritten in the run whose final loss check is
    clean, and only comments the backup holds.
    """
    found = []
    for n, live in sorted(lives.items()):
        hit = state.get(str(n))
        if (live.state != "OPEN" or n not in clean or not hit
                or hit[1].action not in ("rewrite", "split")):
            continue
        # an edited comment holds text the backup does not have
        known = {(c.author, c.created, normalize(c.body))
                 for c in issues[n].comments}
        found += [(n, c.id) for c in live.comments
                  if (c.author, c.created, normalize(c.body)) in known]
    return found


def lossinput(batch: str, run_dir: Path = RUN) -> None:
    """Write what the loss checker sees: originals and new text only."""
    drafts = batch_drafts(batch, run_dir)
    merged = {}
    sources = list(drafts.values()) + [
        decided_draft(key, run_dir) for key in final_state(run_dir)]
    for d in sources:
        if d and d.action in ("duplicate-of", "merge-into"):
            merged.setdefault(d.target, set()).add(d.issue)
    out = batch_dir(batch, run_dir) / "loss-input"
    out.mkdir(parents=True, exist_ok=True)
    for key, d in drafts.items():
        if d.action not in ("rewrite", "split", "to-ideas"):
            continue
        numbers_ = [d.issue] + sorted(merged.get(d.issue, set()))
        # parts of a split decided in an earlier batch count too
        known = {p.key: p for p in sources if p}
        known.update(drafts)
        parts = [d] + sorted(
            (p for p in known.values()
             if p.action == "new" and p.target == d.issue),
            key=lambda p: key_order(p.key))
        text = ["# Original(s)", ""]
        text += [render_original(backup()[n]) for n in numbers_]
        text += ["# Draft", ""]
        for p in parts:
            text += [f"Title: {p.title}", "", p.body]
        (out / f"{key}.md").write_text("\n".join(text))


def read_loss(path: Path) -> tuple[int, int]:
    """(missing, added) from a loss file; -1 unless both lines are exact.

    Anything but exactly one 'LOSS: none|n' and one 'ADDED: none|n'
    line reads as unchecked, never as clean.
    """
    if not path.exists():
        return (-1, 0)
    lines = path.read_text().splitlines()
    values = []
    for prefix in ("LOSS", "ADDED"):
        found = [m.group(1) for x in lines
                 if (m := re.fullmatch(rf"{prefix}: (none|\d+)", x))]
        if len(found) != 1:
            return (-1, 0)
        values.append(0 if found[0] == "none" else int(found[0]))
    return (values[0], values[1])


def read_split(path: Path) -> int:
    """Problems the checker says need their own issue; -1 if unchecked."""
    if not path.exists():
        return -1
    found = [m.group(1) for x in path.read_text().splitlines()
             if (m := re.fullmatch(r"SPLIT: (none|\d+)", x))]
    if len(found) != 1:
        return -1
    return 0 if found[0] == "none" else int(found[0])


def table(batch: str, run_dir: Path = RUN) -> None:
    """Build the review table; keep applied and ok of existing rows."""
    folder = batch_dir(batch, run_dir)
    drafts = batch_drafts(batch, run_dir)
    loss = {key: read_loss(folder / "loss" / f"{key}.md")
            for key, d in drafts.items()
            if d.action in ("rewrite", "split", "to-ideas")}
    rows = build_rows(list(drafts.values()), loss)
    for r in rows:
        report = folder / "loss" / f"{r.key}.md"
        # a missing report is already flagged as "loss: ?"
        if r.action in ("rewrite", "split") and report.exists():
            split = read_split(report)
            if split:
                note = "split: ?" if split == -1 else f"split: {split}"
                r.flag = "; ".join(x for x in (r.flag, note) if x)
    path = folder / "table.md"
    old = {r.key: r for r in load_table(path)} if path.exists() else {}
    for r in rows:
        if r.key in old:
            r.applied = old[r.key].applied
            # an OK covers the action the owner saw, not a changed one
            r.ok = old[r.key].ok if old[r.key].action == r.action else ""
    save_table(path, rows)


def sweep_clean(run_dir: Path = RUN) -> set[int]:
    """Issues whose final loss check reported nothing missing.

    Also issues whose reported losses the owner decided afterwards
    (listed in sweep/loss-decided.md); their report must still read as
    checked.
    """
    folder = run_dir / "sweep" / "loss"
    if not folder.exists():
        return set()
    decided_file = run_dir / "sweep" / "loss-decided.md"
    decided = {int(m.group(1)) for x in decided_file.read_text().splitlines()
               if (m := re.match(r"(\d+)\b", x))} \
        if decided_file.exists() else set()
    return {int(p.stem) for p in folder.glob("*.md")
            if (loss := read_loss(p)[0]) == 0
            or (loss > 0 and int(p.stem) in decided)}


# --- final sweep ----------------------------------------------------

NO_CARRIER = ("close-done", "close-obsolete")


def key_order(key: str) -> tuple[int, str]:
    """Sort keys by issue number, then split-part suffix."""
    m = re.fullmatch(r"(\d+)(.*)", key)
    return (int(m.group(1)), m.group(2)) if m else (0, key)


def sweep_carriers(run_dir: Path = RUN) -> dict[int, list[str]]:
    """Per decided open issue, the draft keys that carry its content.

    A rewrite or split is carried by itself and its new parts, a merge
    or duplicate by its target (and the target's parts), an issue closed
    as done or obsolete by nothing: the owner's OK on that row stands.
    """
    parts: dict[int, list[str]] = {}
    for key in sorted(final_state(run_dir), key=key_order):
        d = decided_draft(key, run_dir)
        if d and d.action == "new":
            parts.setdefault(d.target, []).append(key)
    found = {}
    for n, issue in sorted(backup().items()):
        d = decided_draft(str(n), run_dir) if issue.state == "OPEN" \
            else None
        if d is None:
            continue
        if d.action in NO_CARRIER:
            found[n] = []
        elif d.action in ("duplicate-of", "merge-into"):
            found[n] = [str(d.target)] + parts.get(d.target, [])
        else:
            found[n] = [str(n)] + parts.get(n, [])
    return found


def draft_text(d: Draft) -> list[str]:
    """A draft as the checkers read it: title and body."""
    return [f"Title: {d.title}", "", d.body]


def corpus_new(run_dir: Path) -> str:
    """Every decided new text, closing rows with their reason."""
    out = []
    for key in sorted(final_state(run_dir), key=key_order):
        d = decided_draft(key, run_dir)
        head = f"# {key} · {d.action}"
        out.append(head + (f" → #{d.target}" if d.target else ""))
        if d.body:
            out += ["", *draft_text(d), f"Labels: {', '.join(d.labels)}"]
        else:
            out += ["", f"Reason: {d.reason}"]
        out.append("")
    for path in sorted(run_dir.glob("batches/*/manual-ideas-*.md")):
        out += [f"# Ideas comment (by hand) · {path.name}", "",
                path.read_text().strip(), ""]
    return "\n".join(out)


def sweep_input(run_dir: Path = RUN, require_all: bool = True) -> None:
    """Write what the final loss agents see, before any GitHub write.

    input/N.md: old issue N next to the drafts that carry it.
    input-new/K.md: one new text, to be traced against all old text.
    corpus-old.md, corpus-new.md: all text of each side, for the lookups
    that leave the carriers (a point may live in another issue now).
    """
    import shutil
    carriers = sweep_carriers(run_dir)
    left = [n for n, i in sorted(backup().items())
            if i.state == "OPEN" and n not in carriers]
    if require_all and left:
        raise SystemExit(f"{len(left)} open issues without a decided "
                         f"row: {left}")
    sweep = run_dir / "sweep"
    for name in ("input", "input-new"):
        shutil.rmtree(sweep / name, ignore_errors=True)
        (sweep / name).mkdir(parents=True)
    closed = ["# Closed with the owner's OK, no input", ""]
    for n, keys in carriers.items():
        d = decided_draft(str(n), run_dir)
        if not keys:
            closed.append(f"- #{n} {d.action}: {d.reason}")
            continue
        text = ["# Original(s)", "", render_original(backup()[n]),
                "# Draft", ""]
        for key in keys:
            text += draft_text(decided_draft(key, run_dir))
        (sweep / "input" / f"{n}.md").write_text("\n".join(text))
    (sweep / "closed.md").write_text("\n".join(closed) + "\n")
    merged: dict[int, list[int]] = {}
    for n, keys in carriers.items():
        if keys and keys[0] != str(n):
            merged.setdefault(int(keys[0]), []).append(n)
    for key in final_state(run_dir):
        d = decided_draft(key, run_dir)
        if d.action not in ("rewrite", "split", "new", "to-ideas"):
            continue
        base = d.target if d.action == "new" else d.issue
        sources = [base] + merged.get(base, [])
        text = [f"Key: {key}", f"Action: {d.action}",
                f"Target: {d.target or NONE}",
                f"Likely sources: {', '.join(f'#{n}' for n in sources)}",
                "", *draft_text(d)]
        (sweep / "input-new" / f"{key}.md").write_text("\n".join(text))
    (sweep / "corpus-old.md").write_text("\n".join(
        render_original(i) for _, i in sorted(backup().items())))
    (sweep / "corpus-new.md").write_text(corpus_new(run_dir))


def sweep_status(run_dir: Path = RUN) -> dict[str, list]:
    """What the final loss agents found, and what they did not check.

    A missing or malformed report reads as unchecked, never as clean.
    """
    sweep = run_dir / "sweep"
    found = {"old: unchecked": [], "old: loss": [],
             "new: unchecked": [], "new: added": []}
    for p in sorted((sweep / "input").glob("*.md"),
                    key=lambda p: int(p.stem)):
        loss = read_loss(sweep / "loss" / p.name)[0]
        if loss == -1:
            found["old: unchecked"].append(int(p.stem))
        elif loss:
            found["old: loss"].append(int(p.stem))
    for p in sorted((sweep / "input-new").glob("*.md"),
                    key=lambda p: key_order(p.stem)):
        loss, added = read_loss(sweep / "loss-new" / p.name)
        if loss == -1:
            found["new: unchecked"].append(p.stem)
        elif added:
            found["new: added"].append(p.stem)
    return found


# --- complete test: every statement of the backup -------------------

ABBREVIATIONS = {
    "z.b.", "d.h.", "u.a.", "bzw.", "ca.", "evtl.", "ggf.", "usw.",
    "vs.", "e.g.", "i.e.", "etc.", "nr.", "inkl.", "z.t.", "u.u.",
    "o.ä.", "s.o.", "s.u.", "vgl.", "bspw.",
}
HEADING = re.compile(r"\s*#{1,6}\s+(.*)")
BULLET = re.compile(r"\s*(?:[-*+]|\d+[.)])\s+")
INITIAL = re.compile(r"[(\[„\"]?[A-Za-zÄÖÜäöü]\.")
TERMINAL = re.compile(r"[.!?:;…][)\]\"”’*_`]*$")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ\"„(\[])")


def sentences(line: str) -> list[str]:
    """One line split at sentence ends; abbreviations stay whole."""
    out: list[str] = []
    for piece in SENTENCE_END.split(line):
        last = out[-1].split()[-1] if out else ""
        if out and (last.lstrip("([„\"").lower() in ABBREVIATIONS
                    or INITIAL.fullmatch(last)):
            out[-1] += " " + piece
        else:
            out.append(piece)
    return out


def is_label(line: str) -> bool:
    """A short line ending in a colon or wrapped in bold: a label."""
    bare = line.strip()
    if not bare or BULLET.match(line):
        return False
    core = bare.rstrip(":").strip("*_ ")
    wrapped = bare.rstrip(":").startswith("**") and \
        bare.rstrip(":").endswith("**")
    return len(core.split()) <= 6 and (bare.endswith(":") or wrapped)


def split_units(text: str) -> list[tuple[str, str]]:
    """The statements of a text as (heading, unit): one per list item
    or table row, one per sentence of a paragraph. A line that does
    not end in sentence punctuation continues on the next line (hard
    wraps). Headings and labels are context, not units."""
    heading = ""
    units: list[tuple[str, str]] = []
    pending = ""

    def flush() -> None:
        nonlocal pending
        if re.search(r"[A-Za-z0-9ÄÖÜäöüß]", pending):
            units.extend((heading, s) for s in sentences(pending))
        pending = ""

    for line in text.replace("\r\n", "\n").split("\n"):
        m = HEADING.fullmatch(line)
        if not line.strip():
            flush()
        elif m or is_label(line):
            flush()
            heading = (m.group(1).strip() if m else
                       line.strip().rstrip(":").strip("*_ :"))
        elif line.lstrip().startswith("|"):
            flush()
            pending = line.strip()
            flush()
        elif BULLET.match(line):
            flush()
            pending = BULLET.sub("", line, count=1).strip()
        elif pending and not TERMINAL.search(pending):
            pending += " " + line.strip()
        else:
            flush()
            pending = line.strip()
    flush()
    return units


def atoms_of(issue: Issue) -> list[tuple[str, str, str]]:
    """Every statement of an issue as (id, heading, text): T = title,
    B<n> = body unit n, C<j>.<n> = unit n of comment j."""
    out = [("T", "", issue.title)]
    out += [(f"B{n}", h, t)
            for n, (h, t) in enumerate(split_units(issue.body), 1)]
    for j, c in enumerate(issue.comments, 1):
        label = f"Comment {j} ({c.author}, {c.created})"
        out += [(f"C{j}.{n}", f"{label} › {h}" if h else label, t)
                for n, (h, t) in enumerate(split_units(c.body), 1)]
    return out


def render_atoms(issue: Issue, only: set[str] | None = None) -> str:
    """An atoms file: the units of an issue, optionally only some."""
    lines = [f"# #{issue.number} {issue.title}", ""]
    last = None
    for uid, heading, text in atoms_of(issue):
        if only is not None and uid not in only:
            continue
        if heading != last and heading:
            lines.append(f"§ {heading}")
        last = heading
        lines.append(f"{uid} | {text}")
    return "\n".join(lines) + "\n"


def fresh_folder(path: Path) -> Path:
    """An empty folder, made new."""
    import shutil
    shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True)
    return path


def atoms(run_dir: Path = RUN) -> None:
    """Write sweep/atoms/N.md for every originally open issue."""
    folder = fresh_folder(run_dir / "sweep" / "atoms")
    for n, issue in sorted(backup().items()):
        if issue.state == "OPEN":
            (folder / f"{n}.md").write_text(render_atoms(issue))


def atoms_stale(run_dir: Path = RUN) -> list[int]:
    """Issues whose atoms file is not what the splitter makes of the
    backup now. Verdicts on such a file point at other units."""
    folder = run_dir / "sweep" / "atoms"
    return [n for n, i in sorted(backup().items())
            if (folder / f"{n}.md").exists()
            and (folder / f"{n}.md").read_text() != render_atoms(i)]


def refuse_stale_atoms(run_dir: Path) -> None:
    """Stop when the atoms files are out of date (rerun atoms)."""
    stale = atoms_stale(run_dir)
    if stale:
        raise SystemExit(f"stale atoms files for {stale}: rerun atoms "
                         "and the agents that worked on them")


EXCLUDE_CLASSES = (
    "solution detail", "code name or path", "history", "pointer",
    "postponed topic", "replaced by a later statement",
)
MIN_QUOTE = 12
CLOSING_ROWS = ("close-done", "close-obsolete", "merge-into",
                "duplicate-of")
SECTION_HEAD = re.compile(r"# (\S+) · (\S+)")
IDEAS_HEAD = re.compile(
    r"# Ideas comment \(by hand\) · manual-(ideas-\d+)\.md")
KEPT = re.compile(r'(\S+) \| (carried|moved|closed) (\S+) \| "(.+)"')
EXCLUDED = re.compile(r"(\S+) \| excluded (.+)")
MISSING = re.compile(r"(\S+) \| missing(?: \|.*)?")


def corpus_sections(run_dir: Path) -> dict[str, tuple[str, str]]:
    """The new corpus by key: {key: (action, text)}; the Ideas comment
    written by hand is keyed ideas-<N> with the action 'ideas'."""
    sections: dict[str, list[str]] = {}
    actions: dict[str, str] = {}
    key = None
    for line in corpus_new(run_dir).split("\n"):
        head = SECTION_HEAD.match(line)
        ideas = IDEAS_HEAD.match(line)
        if ideas:
            key = ideas.group(1)
            actions[key] = "ideas"
            sections[key] = []
        elif head:
            key = head.group(1)
            actions[key] = head.group(2)
            sections[key] = []
        elif key:
            sections[key].append(line)
    return {k: (actions[k], "\n".join(v)) for k, v in sections.items()}


def squash(text: str) -> str:
    """Text for quote matching: case and spacing do not count."""
    return re.sub(r"\s+", " ", text).strip().lower()


def verdict_error(keys: list[str], sections: dict, verdict: str,
                  key: str, quote: str) -> str | None:
    """Why a carried / moved / closed verdict does not hold, or None."""
    if key not in sections:
        return f"no such text {key}"
    if len(quote) < MIN_QUOTE:
        return f"quote too short (under {MIN_QUOTE} characters)"
    if verdict == "carried" and key not in keys:
        return f"{key} is not a carrier of this issue (use moved)"
    if verdict == "moved" and key in keys:
        return f"{key} is a carrier of this issue (use carried)"
    if verdict == "closed" and sections[key][0] not in CLOSING_ROWS:
        return f"{key} is not a closing row"
    if squash(quote) not in squash(sections[key][1]):
        return f"quote not found in {key}"
    return None


def atoms_status(run_dir: Path = RUN, folder: str = "verdicts"
                 ) -> dict[str, list[str]]:
    """The gate of the complete test: every unit of every decided issue
    has exactly one valid verdict line in sweep/<folder>/N.md.

    A unit without a line is unchecked, a line that fails its check is
    invalid; both leave the unit unsettled. `missing` verdicts are
    listed for the owner. Both passes (verdicts, verdicts-2) are
    complete: a wrong "carried" gets a second, independent opinion.
    """
    refuse_stale_atoms(run_dir)
    carriers = sweep_carriers(run_dir)
    sections = corpus_sections(run_dir)
    found: dict[str, list[str]] = {"unchecked": [], "invalid": [],
                                   "missing": []}
    for n, keys in carriers.items():
        every = [uid for uid, _, _ in atoms_of(backup()[n])]
        wanted = every
        path = run_dir / "sweep" / folder / f"{n}.md"
        lines = path.read_text().splitlines() if path.exists() else []
        seen: dict[str, str | None] = {}
        for line in (ln.strip() for ln in lines):
            if not line or line.startswith("#"):
                continue
            m = (KEPT.fullmatch(line) or EXCLUDED.fullmatch(line)
                 or MISSING.fullmatch(line))
            if not m:
                found["invalid"].append(
                    f"{n}:?: malformed line '{line[:40]}'")
                continue
            uid = m.group(1)
            if uid not in every:
                found["invalid"].append(f"{n}:{uid}: no such unit")
                continue
            if uid in seen:
                found["invalid"].append(
                    f"{n}:{uid}: verdict given twice")
                seen[uid] = "twice"
                continue
            error = None
            if m.re is KEPT:
                error = verdict_error(keys, sections, m.group(2),
                                      m.group(3), m.group(4))
            elif m.re is EXCLUDED \
                    and m.group(2) not in EXCLUDE_CLASSES:
                error = f"unknown class '{m.group(2)}'"
            seen[uid] = error or "ok"
            if error:
                found["invalid"].append(f"{n}:{uid}: {error}")
            elif m.re is MISSING:
                found["missing"].append(f"{n}:{uid}")
        found["unchecked"] += [f"{n}:{u}" for u in wanted
                               if u not in seen]
    return found


SAME_PLACE = 100


def verdict_records(path: Path) -> dict[str, tuple[str, str, str, str]]:
    """Per unit what a verdict file says: (coarse kind, label, key,
    quote). The coarse kind is kept (carried / moved / closed),
    excluded or missing; the first line of a unit counts."""
    records: dict[str, tuple[str, str, str, str]] = {}
    for line in path.read_text().splitlines() if path.exists() else []:
        line = line.strip()
        if m := KEPT.fullmatch(line):
            record = ("kept", f"{m.group(2)} {m.group(3)}", m.group(3),
                      m.group(4))
        elif m := EXCLUDED.fullmatch(line):
            record = ("excluded", f"excluded {m.group(2)}", "", "")
        elif m := MISSING.fullmatch(line):
            record = ("missing", "missing", "", "")
        else:
            continue
        records.setdefault(m.group(1), record)
    return records


def atoms_compare(run_dir: Path = RUN) -> list[str]:
    """Units where the second, blind pass says something else than the
    first: another kind of verdict, another text, or the same text at
    another place. Two quotes that point to the same line are the best
    proof a statement is carried; two that do not are read by hand. A
    unit without a verdict in both passes is atoms_status' business."""
    sections = corpus_sections(run_dir)
    out = []
    for n in sweep_carriers(run_dir):
        one = verdict_records(run_dir / "sweep" / "verdicts" / f"{n}.md")
        two = verdict_records(run_dir / "sweep" / "verdicts-2"
                              / f"{n}.md")
        for uid, _, _ in atoms_of(backup()[n]):
            if uid not in one or uid not in two:
                continue
            a, b = one[uid], two[uid]
            where = f"{n}:{uid}: "
            if a[0] != b[0]:
                out.append(where + f"first pass {a[1]}, "
                           f"second pass {b[1]}")
            elif a[0] == "kept" and a[2] != b[2]:
                out.append(where + "both kept, but in different texts "
                           f"(first pass {a[2]}, second pass {b[2]})")
            elif a[0] == "kept":
                text = squash(sections[a[2]][1]) if a[2] in sections \
                    else ""
                at = [text.find(squash(r[3])) for r in (a, b)]
                if -1 not in at and abs(at[0] - at[1]) > SAME_PLACE:
                    out.append(where + "both kept, but at different "
                               f"places (first pass {a[2]}, "
                               f"second pass {b[2]})")
    return out


def atoms_prompts(run_dir: Path = RUN, per_slice: int = 110,
                  only: set[int] | None = None,
                  passes: tuple[int, ...] = (1, 2)) -> None:
    """Fill prompts/atoms.md per slice and pass into
    sweep/prompts-atoms/pass<1|2>-S<nn>.md. A slice holds issues in
    number order up to about per_slice units; both passes use the same
    slices and write into different folders. `only` and `passes`
    narrow the issues and the passes (a rerun of part of a pass)."""
    refuse_stale_atoms(run_dir)
    template = (PROMPTS / "atoms.md").read_text()
    common = prompt_values(run_dir)
    carriers = sweep_carriers(run_dir)
    slices: list[list[int]] = [[]]
    count = 0
    for n in sorted(carriers):
        if only is not None and n not in only:
            continue
        size = len(atoms_of(backup()[n]))
        if slices[-1] and count + size > per_slice:
            slices.append([])
            count = 0
        slices[-1].append(n)
        count += size
    folder = fresh_folder(run_dir / "sweep" / "prompts-atoms")
    base = run_dir / "sweep"
    for which, out in ((1, "verdicts"), (2, "verdicts-2")):
        if which not in passes:
            continue
        for number, issues in enumerate(slices, 1):
            lines = []
            for n in issues:
                d = decided_draft(str(n), run_dir)
                units = len(atoms_of(backup()[n]))
                if not carriers[n]:
                    how = (f"closed ({d.action}), no carrier: its Reason "
                           f"is in corpus-new.md under key {n}")
                elif d.action in ("duplicate-of", "merge-into"):
                    how = (f"merged into #{d.target}, carried by: "
                           f"{', '.join(carriers[n])}")
                else:
                    how = f"carried by: {', '.join(carriers[n])}"
                lines.append(f"- #{n} ({units} units) — {how}")
            text = fill(template, {
                "issues": "\n".join(lines), "slice": f"S{number:02d}",
                "pass": str(which), "base": str(base),
                "out": f"{base}/{out}", **common}, "atoms.md")
            (folder / f"pass{which}-S{number:02d}.md").write_text(text)


# --- agent prompts --------------------------------------------------

# the templates: prompts/ of the run, or assets/prompts/ of the skill
PROMPTS = next((p for p in (RUN / "prompts",
                            RUN.parent / "assets" / "prompts")
                if p.exists()), RUN / "prompts")
PLACEHOLDERS = (
    "run", "repo", "slug", "py", "briefing", "format", "milestones",
    "ideas-rule", "max-title", "core-labels", "headings",
    "decision-section", "b", "in",
    "out", "slice", "pass", "base", "issues", "old-list", "new-list",
)


def doc_path(key: str, value: str | None) -> Path:
    """A document the prompts name; SystemExit if unset or absent."""
    if not value:
        raise SystemExit(f"rewrite.json: {key} is not set")
    path = REPO / value
    if not path.exists():
        raise SystemExit(f"rewrite.json: {key} {path} does not exist")
    return path


def prompt_values(run_dir: Path = RUN) -> dict[str, str]:
    """What the placeholders every template may use stand for."""
    import shlex
    milestones = ", ".join(f"`{k}` ({v})" for k, v in MILESTONES.items())
    ideas = ("`to-ideas`, with the idea as a few sentences of free English"
             " text as the body" if IDEAS is not None else
             "`rewrite` it with `Flag: verify: idea only` (this run has "
             "no Ideas issue, so `to-ideas` is refused)")
    return {
        "run": str(run_dir), "repo": str(REPO), "slug": REPO_SLUG,
        "py": f"{shlex.quote(sys.executable)} "
              f"{shlex.quote(str(RUN / 'rw.py'))}",
        "briefing": str(doc_path("briefing", BRIEFING)),
        "format": str(doc_path("format_doc", FORMAT_DOC)),
        "milestones": milestones or "none, always `Milestone: –`",
        "ideas-rule": ideas,
        "max-title": str(MAX_TITLE),
        "core-labels": ", ".join(f"`{x}`" for x in sorted(CORE_LABELS)),
        "headings": ", ".join(f"`{h}`" for h in HEADINGS),
        "decision-section": DECISION_SECTION,
    }


def fill(template: str, values: dict[str, str], name: str) -> str:
    """The template with its placeholders filled; SystemExit if one
    that this tool knows is left (literal <N>, <key> … stay)."""
    for key, value in values.items():
        template = template.replace(f"<{key}>", value)
    left = [p for p in PLACEHOLDERS if f"<{p}>" in template]
    if left:
        raise SystemExit(f"prompts/{name}: unfilled "
                         f"{', '.join(f'<{p}>' for p in left)}")
    return template


def write_prompt(kind: str, batch: str, run_dir: Path = RUN) -> Path:
    """Fill prompts/<kind>.md for a batch into the batch folder.

    draft needs the batch's originals (extract), loss its loss input
    (lossinput).
    """
    folder = batch_dir(batch, run_dir)
    need = {"draft": "originals", "loss": "loss-input"}[kind]
    if not (folder / need).exists():
        step = "extract" if kind == "draft" else "lossinput"
        raise SystemExit(f"{folder / need} missing: run {step} {batch} "
                         "first")
    values = {"b": batch, "in": str(folder / "loss-input"),
              "out": str(folder / "loss"), **prompt_values(run_dir)}
    text = fill((PROMPTS / f"{kind}.md").read_text(), values,
                f"{kind}.md")
    out = folder / f"{kind}-prompt.md"
    out.write_text(text)
    return out


def sweep_slices(run_dir: Path = RUN
                 ) -> dict[str, tuple[list[int], list[str]]]:
    """Per original batch, its old issues and new keys of the sweep.

    An old issue N (sweep/input/N.md) belongs to the first batch whose
    originals hold it, else to the first batch that drafted it; a new
    key (sweep/input-new) belongs where the issue it is based on does
    (its own number, a split part's target).
    """
    sweep = run_dir / "sweep"
    if not (sweep / "input").exists():
        raise SystemExit("sweep/input missing: run sweep-input first")
    home: dict[int, str] = {}
    for b in batch_names(run_dir):
        folder = batch_dir(b, run_dir)
        for p in sorted((folder / "originals").glob("*.md")):
            home.setdefault(int(p.stem), b)
    for b in batch_names(run_dir):
        for p in (batch_dir(b, run_dir) / "drafts").glob("*.md"):
            if p.stem.isdigit():
                home.setdefault(int(p.stem), b)
    slices: dict[str, tuple[list[int], list[str]]] = {
        b: ([], []) for b in batch_names(run_dir)}
    for p in sorted((sweep / "input").glob("*.md"),
                    key=lambda p: int(p.stem)):
        slices[home[int(p.stem)]][0].append(int(p.stem))
    for p in sorted((sweep / "input-new").glob("*.md"),
                    key=lambda p: key_order(p.stem)):
        base = key_order(p.stem)[0]
        slices[home[base]][1].append(p.stem)
    return {b: s for b, s in slices.items() if s[0] or s[1]}


def sweep_prompts(run_dir: Path = RUN, only: set[int] | None = None,
                  name: str = "rerun") -> list[Path]:
    """Fill prompts/sweep.md into sweep/prompts/<slice>.md.

    One slice per original batch; with only, a single slice called
    name for those old issues and the new keys based on them (a rerun
    after a fix).
    """
    slices = sweep_slices(run_dir)
    if only is not None:
        olds = sorted(n for s in slices.values() for n in s[0]
                      if n in only)
        news = sorted((k for s in slices.values() for k in s[1]
                       if key_order(k)[0] in only), key=key_order)
        if not olds and not news:
            raise SystemExit(f"no sweep input for {sorted(only)}")
        slices = {name: (olds, news)}
    folder = run_dir / "sweep" / "prompts"
    if only is None:
        fresh_folder(folder)
    folder.mkdir(parents=True, exist_ok=True)
    template = (PROMPTS / "sweep.md").read_text()
    common = prompt_values(run_dir)
    made = []
    for b, (olds, news) in slices.items():
        text = fill(template, {
            "slice": b, "old-list": ", ".join(map(str, olds)) or NONE,
            "new-list": ", ".join(news) or NONE, **common}, "sweep.md")
        made.append(folder / f"{b}.md")
        made[-1].write_text(text)
    return made


# --- review page ----------------------------------------------------

# the page's text per review.lang; the markup is the same for all
REVIEW_TEXT = {
    "de": {
        "actions": {
            "rewrite": "umschreiben", "split": "aufteilen", "new": "neu",
            "close-done": "schließen: erledigt",
            "close-obsolete": "schließen: überholt",
            "duplicate-of": "schließen: Duplikat von",
            "merge-into": "zusammenlegen in",
            "to-ideas": "ins Ideen-Issue",
        },
        "check": "Prüfung", "unchecked": "nicht geprüft",
        "clean": "Nichts verloren, nichts erfunden.",
        "missing": "Weggefallen", "added": "Ohne Quelle im Original",
        "decision": "Fertig wenn",
        "traces": "Quellen der „{decision}“-Zeilen ({n})",
        "related": "verwandt", "milestone": "Meilenstein",
        "part_of": "Teil von", "new_issue": "Neues Issue",
        "to_ideas": "Wird Kommentar im Ideen-Issue #{n}",
        "closing": "Kommentar beim Schließen: „Closed: {reason}“",
        "checked_at": "Inhalt wird bei #{n} geprüft.",
        "old": "Original", "new": "Neu",
        "batch": "Batch {batch}",
        "count": "{n} Entwürfe, {flagged} markiert (zuerst).",
        "title": "Issue-Umbau Vergleich",
        "h1": "Original und neue Fassung",
        "intro": "Links das Issue, wie es heute auf GitHub steht, mit "
                 "Kommentaren; rechts die neue Fassung, die es am Ende "
                 "ersetzt. Darunter die Prüfung: was weggefallen ist und "
                 "worauf jede „{decision}“-Zeile im Original beruht. "
                 "Noch ist nichts auf GitHub geschrieben.",
    },
    "en": {
        "actions": {
            "rewrite": "rewrite", "split": "split", "new": "new",
            "close-done": "close: done",
            "close-obsolete": "close: obsolete",
            "duplicate-of": "close: duplicate of",
            "merge-into": "merge into",
            "to-ideas": "to the Ideas issue",
        },
        "check": "Check", "unchecked": "not checked",
        "clean": "Nothing lost, nothing invented.",
        "missing": "Dropped", "added": "No source in the original",
        "decision": "Done when",
        "traces": "Sources of the “{decision}” lines ({n})",
        "related": "relates to", "milestone": "milestone",
        "part_of": "part of", "new_issue": "New issue",
        "to_ideas": "Becomes a comment in the Ideas issue #{n}",
        "closing": "Closing comment: “Closed: {reason}”",
        "checked_at": "The content is checked at #{n}.",
        "old": "Original", "new": "New",
        "batch": "Batch {batch}",
        "count": "{n} drafts, {flagged} flagged (shown first).",
        "title": "Issue rewrite comparison",
        "h1": "Original and new version",
        "intro": "Left, the issue as it stands on GitHub today, with "
                 "its comments; right, the new version that replaces it "
                 "in the end. Below, the check: what was dropped, and "
                 "what each “{decision}” line rests on in the original. "
                 "Nothing is written to GitHub yet.",
    },
}


def review_text(key: str, **values) -> str:
    """One text of the review page in review.lang; {decision} names
    the decision section (the default one in the page's language)."""
    texts = REVIEW_TEXT[REVIEW_LANG]
    decision = (texts["decision"] if DECISION_SECTION
                == DEFAULTS["format"]["decision_section"]
                else DECISION_SECTION.lstrip("#").strip())
    return texts[key].format(decision=decision, **values)


def action_text(action: str) -> str:
    """The name of a draft action on the review page."""
    return REVIEW_TEXT[REVIEW_LANG]["actions"][action]


REVIEW_CSS = """
:root { --bg: #f6f7f4; --panel: #ffffff; --fg: #1d2420; --muted: #5d6a62;
  --line: #d9ded8; --accent: #2f6b4f; --old: #f1ede4; --new: #eaf3ee;
  --warn: #9a5b00; --warn-bg: #fbf0dc; --bad: #a3322a; --bad-bg: #f8e3e1;
  --sans: "IBM Plex Sans", system-ui, sans-serif;
  --mono: "IBM Plex Mono", ui-monospace, monospace; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #151a17; --panel: #1d2420; --fg: #e4e9e5; --muted: #9aa8a0;
  --line: #34403a; --accent: #7cc4a0; --old: #262a24; --new: #1f2d26;
  --warn: #e8b464; --warn-bg: #3a2e1a; --bad: #f09a92; --bad-bg: #3d2220;
  color-scheme: dark } }
:root[data-theme="dark"] { --bg: #151a17; --panel: #1d2420; --fg: #e4e9e5;
  --muted: #9aa8a0; --line: #34403a; --accent: #7cc4a0; --old: #262a24;
  --new: #1f2d26; --warn: #e8b464; --warn-bg: #3a2e1a; --bad: #f09a92;
  --bad-bg: #3d2220; color-scheme: dark }
body { background: var(--bg); color: var(--fg); font: 15px/1.5 var(--sans);
  padding-left: max(16px, env(safe-area-inset-left, 0px));
  padding-right: max(16px, env(safe-area-inset-right, 0px));
  padding-block: 24px 48px; }
main { max-width: 1280px; margin: 0 auto; display: grid; gap: 28px; }
h1 { font-size: 1.6rem; margin: 0; text-wrap: balance; }
h2 { font-size: 1.25rem; margin: 12px 0 -12px; }
.lead { color: var(--muted); max-width: 70ch; margin: 4px 0 0; }
.card { background: var(--panel); border: 1px solid var(--line);
  border-radius: 6px; padding: 18px; display: grid; gap: 14px; }
.head { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: baseline; }
.num { font: 600 1.05rem var(--mono); color: var(--accent); }
.title { font-weight: 600; font-size: 1.05rem; text-wrap: balance; }
.chip { font: 500 .78rem var(--mono); padding: 2px 8px; border-radius: 99px;
  border: 1px solid var(--line); color: var(--muted); }
.chip.flag { background: var(--warn-bg); color: var(--warn);
  border-color: transparent; }
.cols { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
@media (max-width: 760px) { .cols { grid-template-columns: 1fr; } }
.col { min-width: 0; border-radius: 4px; padding: 12px 14px; }
.col.old { background: var(--old); } .col.new { background: var(--new); }
.col h3 { margin: 0 0 6px; font: 600 .75rem var(--mono);
  letter-spacing: .06em; text-transform: uppercase; color: var(--muted); }
.meta { font: .8rem var(--mono); color: var(--muted); margin-bottom: 8px;
  overflow-wrap: anywhere; }
.text { white-space: pre-wrap; overflow-wrap: anywhere; margin: 0;
  font: .9rem/1.5 var(--sans); }
.sub { border-top: 1px dashed var(--line); margin-top: 10px; padding-top: 10px; }
.check { display: grid; gap: 6px; font-size: .88rem; }
.check h4 { margin: 0; font: 600 .75rem var(--mono); letter-spacing: .06em;
  text-transform: uppercase; color: var(--muted); }
.check ul { margin: 0; padding-left: 18px; display: grid; gap: 4px; }
.miss { color: var(--bad); } .added { color: var(--bad); }
.trace { color: var(--muted); }
.ok { color: var(--accent); font-weight: 600; }
details summary { cursor: pointer; color: var(--muted); font-size: .85rem; }
a { color: var(--accent); }
"""


def _check_html(path: Path) -> str:
    """The loss/trace report of one key as an HTML block."""
    import html
    check = review_text("check")
    if not path.exists():
        return (f'<div class="check"><h4>{check}</h4>'
                f'<p>{review_text("unchecked")}</p></div>')
    lines = path.read_text().splitlines()
    miss = [x[len("- missing: "):] for x in lines
            if x.startswith("- missing: ")]
    added = [x[len("- added: "):] for x in lines if x.startswith("- added: ")]
    trace = [x[len("- trace: "):] for x in lines if x.startswith("- trace: ")]
    out = [f'<div class="check"><h4>{check}</h4>']
    if not miss and not added:
        out.append(f'<p class="ok">{review_text("clean")}</p>')
    for title, items, cls in ((review_text("missing"), miss, "miss"),
                              (review_text("added"), added, "added")):
        if items:
            out.append(f"<p><b>{title}:</b></p><ul>" + "".join(
                f'<li class="{cls}">{html.escape(i)}</li>' for i in items)
                + "</ul>")
    if trace:
        out.append(f"<details><summary>"
                   f"{review_text('traces', n=len(trace))}</summary><ul>"
                   + "".join(f'<li class="trace">{html.escape(t)}</li>'
                             for t in trace) + "</ul></details>")
    out.append("</div>")
    return "".join(out)


def review_section(batch: str, run_dir: Path = RUN,
                   only: set[str] | None = None) -> str:
    """One batch of the review page: original next to the new text."""
    import html
    folder = batch_dir(batch, run_dir)
    drafts = batch_drafts(batch, run_dir)
    rows = {r.key: r for r in load_table(folder / "table.md")}
    merged = {}
    for d in drafts.values():
        if d.action in ("duplicate-of", "merge-into"):
            merged.setdefault(d.target, []).append(d.issue)
    e = html.escape

    def new_block(d):
        rel = ", ".join(f"#{n}" for n in d.relates_to) or "–"
        meta = (f"Labels: {e(', '.join(d.labels))} · "
                f"{review_text('related')}: {rel}"
                + (f" · {review_text('milestone')}: "
                   f"{e(MILESTONES[d.milestone])}" if d.milestone else "")
                + (f" · {review_text('part_of')} #{d.parent}"
                   if d.parent else ""))
        return (f'<p class="title">{e(d.title)}</p>'
                f'<div class="meta">{meta}</div>'
                f'<pre class="text">{e(d.body)}</pre>')

    cards = []
    order = sorted(drafts.values(), key=lambda d: (
        not rows.get(d.key, Row("", "", "", "", "", "", "")).flag,
        d.issue or 0))
    for d in order:
        if d.action == "new" or (only is not None and d.key not in only):
            continue
        row = rows.get(d.key)
        flag = row.flag if row else ""
        originals = [d.issue] + sorted(merged.get(d.issue, []))
        old = "".join(
            f'<div class="{"sub" if i else ""}">'
            f'<p class="title">#{n} {e(backup()[n].title)}</p>'
            f'<div class="meta">Labels: '
            f'{e(", ".join(backup()[n].labels) or "–")}</div>'
            f'<pre class="text">{e(render_original(backup()[n]).split("### Body", 1)[1])}</pre></div>'
            for i, n in enumerate(originals))
        if d.action in ("rewrite", "split"):
            parts = [p for p in drafts.values()
                     if p.action == "new" and p.target == d.issue]
            new = new_block(d) + "".join(
                f'<div class="sub"><p class="meta">'
                f'{review_text("new_issue")} {e(p.key)}'
                f'</p>{new_block(p)}</div>' for p in parts)
            check = _check_html(folder / "loss" / f"{d.key}.md")
        elif d.action == "to-ideas":
            new = (f'<p class="meta">{review_text("to_ideas", n=IDEAS)}'
                   f'</p><pre class="text">{e(d.body)}</pre>')
            check = _check_html(folder / "loss" / f"{d.key}.md")
        else:
            target = f" #{d.target}" if d.target else ""
            new = (f'<p class="meta">{e(action_text(d.action))}{target}'
                   f'</p><p>{review_text("closing", reason=e(d.reason))}'
                   f'</p>')
            check = (f'<div class="check"><h4>{review_text("check")}</h4>'
                     f'<p>{review_text("checked_at", n=d.target)}</p>'
                     f'</div>' if d.target else "")
        chips = f'<span class="chip">{e(action_text(d.action))}</span>'
        if flag:
            chips += f'<span class="chip flag">{e(flag[:90])}</span>'
        cards.append(
            f'<section class="card" id="i{d.key}"><div class="head">'
            f'<span class="num">#{e(d.key)}</span>{chips}</div>'
            f'<div class="cols"><div class="col old">'
            f'<h3>{review_text("old")}</h3>{old}</div>'
            f'<div class="col new"><h3>{review_text("new")}</h3>{new}'
            f'</div></div>{check}</section>')
    flagged = sum(1 for r in rows.values() if r.flag)
    return (f'<h2 id="{e(batch)}">{review_text("batch", batch=e(batch))}'
            f'</h2><p class="lead">'
            f'{review_text("count", n=len(drafts), flagged=flagged)}'
            f'</p>{"".join(cards)}')


def review(batches: list[str], run_dir: Path = RUN,
           only: set[str] | None = None) -> Path:
    """Write review.html for the given batches, in order."""
    import html
    title = html.escape(REVIEW_TITLE or review_text("title"))
    page = (
        f'<title>{title}</title>'
        '<meta name="claude:viewport-fit-sides" content="cover">'
        '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?'
        'family=IBM+Plex+Mono:wght@400;500;600&family=IBM+Plex+Sans:'
        f'wght@400;600&display=swap"><style>{REVIEW_CSS}</style><main>'
        f'<header><h1>{review_text("h1")}</h1><p class="lead">'
        f'{review_text("intro")}</p></header>'
        + "".join(review_section(b, run_dir, only) for b in batches)
        + '</main>')
    out = run_dir / "review.html"
    out.write_text(page)
    return out


# --- CLI ------------------------------------------------------------


def extract(batch: str, wanted: list[int], run_dir: Path = RUN) -> None:
    """Write the originals of a batch; skip issues already decided."""
    issues = parse_backup()
    closed = [n for n in wanted if issues[n].state != "OPEN"]
    if closed:
        raise SystemExit(f"refused: closed in the backup: {closed}")
    state = final_state(run_dir)
    out = run_dir / "batches" / batch / "originals"
    out.mkdir(parents=True, exist_ok=True)
    for n in wanted:
        if str(n) in state:
            print(f"{n}: {where(*state[str(n)])}")
            continue
        (out / f"{n}.md").write_text(render_original(issues[n]))


def index(run_dir: Path = RUN) -> None:
    """Write index.md: every open issue with its run status."""
    state = final_state(run_dir)
    lines = ["| # | title | labels | status |", "|---|---|---|---|"]
    for n, issue in sorted(parse_backup().items()):
        if issue.state != "OPEN":
            continue
        hit = state.get(str(n))
        note = f"{where(*hit)} ({hit[1].action})" if hit else ""
        title = hit[1].title if hit else issue.title
        lines.append(f"| {n} | {escape(title)} | "
                     f"{', '.join(issue.labels)} | {note} |")
    (run_dir / "index.md").write_text("\n".join(lines) + "\n")


# --- pointers to issues the run closed or split ----------------------

ISSUE_REF = re.compile(r"(?<![\w&/#])#(\d{1,4})\b")


@dataclass
class RefHit:
    """One mention of a changed issue and what to do about it."""

    path: str
    line: int
    number: int
    text: str
    proposal: str


def refs_skipped(path: str) -> bool:
    """True for files whose mentions the run leaves as they are."""
    return path.startswith(REFS_SKIP)


def pointer_proposals(run_dir: Path = RUN) -> dict[int, str]:
    """What a mention of each closed or split issue should become."""
    state = final_state(run_dir)
    out = {}
    for key, (_, row) in state.items():
        if not key.isdigit():
            continue
        n = int(key)
        if row.action in ("merge-into", "duplicate-of"):
            out[n] = f"→ #{decided_draft(key, run_dir).target}"
        elif row.action == "to-ideas":
            out[n] = f"→ #{IDEAS} (Ideas)"
        elif row.action in ("close-done", "close-obsolete"):
            how = row.action.removeprefix("close-")
            out[n] = (f"closed as {how}: edit the text, a new number "
                      "would not carry its meaning")
        elif row.action == "split":
            parts = [r.applied.split("#")[1] for k, (_, r) in
                     sorted(state.items())
                     if k.startswith(f"{n}-s") and "#" in r.applied]
            out[n] = ("split, point to the part that carries the meant "
                      f"content: #{n}"
                      + "".join(f", #{x}" for x in parts))
    return out


def refs(run_dir: Path, root: Path, paths: list[str]) -> list[RefHit]:
    """Every mention of a changed issue in the given files."""
    proposals = pointer_proposals(run_dir)
    hits = []
    for path in paths:
        if refs_skipped(path):
            continue
        try:
            lines = (root / path).read_text().splitlines()
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        for i, text in enumerate(lines, 1):
            for m in ISSUE_REF.finditer(text):
                if int(m.group(1)) in proposals:
                    hits.append(RefHit(path, i, int(m.group(1)),
                                       text.strip(),
                                       proposals[int(m.group(1))]))
    return hits


def numbers_arg(text: str) -> set[int]:
    """Issue numbers from a command line list such as '8,#96'."""
    return {int(x.strip().lstrip("#")) for x in text.split(",")}


def main(argv: list[str]) -> int:
    """Dispatch the subcommands."""
    parser = argparse.ArgumentParser(prog="rw.py")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("index")
    sub.add_parser("todo")
    sub.add_parser("selftest")
    sub.add_parser("refs")
    sub.add_parser("sweep-input")
    sub.add_parser("sweep-status")
    sub.add_parser("atoms")
    sub.add_parser("atoms-compare")
    sub.add_parser("atoms-prompts")
    sub.add_parser("atoms-status").add_argument(
        "--pass", dest="which", type=int, choices=[1, 2], default=1)
    p = sub.add_parser("extract")
    p.add_argument("batch")
    p.add_argument("numbers", type=int, nargs="+")
    p = sub.add_parser("show")
    p.add_argument("number", type=int)
    for name in ("check", "drift", "lossinput", "table", "verify"):
        sub.add_parser(name).add_argument("batch")
    p = sub.add_parser("apply")
    p.add_argument("batch")
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("restore")
    p.add_argument("number", type=int)
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("comments")
    p.add_argument("mode", choices=["list", "delete"])
    sub.add_parser("backup")
    sub.add_parser("backup-verify")
    p = sub.add_parser("prompt")
    p.add_argument("kind", choices=["draft", "loss"])
    p.add_argument("batch")
    p = sub.add_parser("sweep-prompts")
    p.add_argument("--only", type=numbers_arg,
                   help="old issues of one rerun slice, e.g. 8,96")
    p.add_argument("--slice", default="rerun",
                   help="name of the rerun slice (with --only)")
    p = sub.add_parser("review")
    p.add_argument("batches", nargs="+")
    p.add_argument("--only", type=lambda x: set(x.split(",")),
                   help="draft keys, e.g. 4,7-s1")
    args = parser.parse_args(argv)
    configure()
    if args.cmd == "backup":
        path = take_backup(None, RUN)
        print(f"backup: {len(parse_backup(path))} issues in {path}")
    if args.cmd == "backup-verify":
        return verify_backup()
    if args.cmd == "prompt":
        print(write_prompt(args.kind, args.batch, RUN))
    if args.cmd == "sweep-prompts":
        made = sweep_prompts(RUN, args.only, args.slice)
        print(f"prompts: {len(made)} in {RUN / 'sweep' / 'prompts'}")
    if args.cmd == "review":
        print(review(args.batches, RUN, args.only))
    if args.cmd == "check":
        return check(args.batch)
    if args.cmd == "drift":
        found = 0
        for path in sorted((batch_dir(args.batch, RUN) / "originals")
                           .glob("*.md")):
            n = int(path.stem)
            reason = drift(backup()[n], fetch_live(n),
                           applied_draft(path.stem))
            if reason:
                print(f"{n}: {reason}")
                found += 1
        print("drift: none" if not found else f"drift: {found}")
        return 1 if found else 0
    if args.cmd == "lossinput":
        lossinput(args.batch)
    if args.cmd == "table":
        table(args.batch)
    if args.cmd == "apply":
        apply(args.batch, args.dry_run)
    if args.cmd == "verify":
        return verify(args.batch)
    if args.cmd == "restore":
        import shlex
        cmds = restore_commands(backup()[args.number],
                                fetch_live(args.number))
        for argv_, stdin in cmds:
            print(shlex.join(argv_) + (" <<< body" if stdin else ""))
            if not args.dry_run:
                run(argv_, stdin)
        if not args.dry_run:
            untick(str(args.number))
    if args.cmd == "sweep-input":
        sweep_input()
        print(f"sweep: {len(list((RUN / 'sweep' / 'input').glob('*.md')))}"
              f" old, {len(list((RUN / 'sweep' / 'input-new').glob('*.md')))}"
              " new")
    if args.cmd == "sweep-status":
        found = sweep_status()
        for name, items in found.items():
            print(f"{name}: {len(items)}" + (f" {items}" if items else ""))
        return 1 if any(found.values()) else 0
    if args.cmd == "atoms":
        atoms()
        print(f"atoms: {len(list((RUN / 'sweep' / 'atoms').glob('*.md')))}"
              " issues")
    if args.cmd == "atoms-prompts":
        atoms_prompts()
        made = list((RUN / "sweep" / "prompts-atoms").glob("*.md"))
        print(f"prompts: {len(made)}")
    if args.cmd == "atoms-compare":
        found = atoms_compare()
        print(*found, sep="\n")
        print(f"disputed: {len(found)}")
        return 1 if found else 0
    if args.cmd == "atoms-status":
        second = args.which == 2
        found = atoms_status(RUN, "verdicts-2" if second
                             else "verdicts")
        per: dict[str, int] = {}
        for item in found["unchecked"]:
            per[item.split(":")[0]] = per.get(item.split(":")[0], 0) + 1
        print(f"unchecked: {len(found['unchecked'])} units in "
              f"{len(per)} issues")
        for name in ("invalid", "missing"):
            print(f"{name}: {len(found[name])}")
            print(*found[name], sep="\n")
        return 1 if any(found.values()) else 0
    if args.cmd == "refs":
        import subprocess
        tracked = subprocess.run(
            ["git", "ls-files"], cwd=REPO, capture_output=True,
            text=True, check=True).stdout.splitlines()
        hits = refs(RUN, REPO, tracked)
        for h in hits:
            print(f"{h.path}:{h.line}: #{h.number} {h.proposal}\n"
                  f"    {h.text[:150]}")
        print(f"{len(hits)} mentions")
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "todo":
        left = todo()
        print(f"todo: {len(left)} open issues without a decided row"
              + (f": {left}" if left else ""))
    if args.cmd == "comments":
        state = status()
        keys = [int(k) for k in state if k.isdigit()]
        lives = {n: fetch_live(n) for n in keys}
        found = comments_to_delete(backup(), lives, state, sweep_clean())
        per = {}
        for n, _ in found:
            per[n] = per.get(n, 0) + 1
        for n, c in sorted(per.items()):
            print(f"#{n}: {c} comments")
        if args.mode == "delete":
            for _, cid in found:
                run(["gh", "api", "graphql", "-f",
                     f"query={DELETE_COMMENT}", "-f", f"id={cid}"])
        print(f"{len(found)}")
    if args.cmd == "index":
        index()
    elif args.cmd == "extract":
        extract(args.batch, args.numbers)
    elif args.cmd == "show":
        print(render_original(parse_backup()[args.number]), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
