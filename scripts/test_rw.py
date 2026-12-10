"""Tests for rw.py, the issue rewrite tool.

They run on fixtures/: an invented repo acme/notes with fourteen
issues and its rewrite.json. No test touches GitHub; every gh call
goes through a fake runner.
"""

import json
import re
from pathlib import Path

import pytest

import rw

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(autouse=True)
def fixture_config():
    """Every test starts on the fixture repo's settings."""
    rw.configure(FIXTURES / "rewrite.json")


def config_file(tmp_path, **changes):
    """A rewrite.json in tmp_path: the fixture's, with changes."""
    cfg = json.loads((FIXTURES / "rewrite.json").read_text())
    cfg["repo_root"] = str(FIXTURES)
    cfg.update(changes)
    path = tmp_path / "rewrite.json"
    path.write_text(json.dumps(cfg))
    return path


DRAFT = """Issue: 6
Action: rewrite
Target: –
Title: Keep undo across a switch to another app
Labels: enhancement, question
Parent: 8
Blocked-by: –
Blocking: #4
Relates-to: 10, 11
Milestone: Stage 2
Reason: still open, comments settle the target behaviour
Evidence: app/editor/undo.ts:88 clears the stack on pause
Flag: verify: how undo feels after a long pause
---
## Now
Undo forgets every change once the app goes to the background.

## Effect
Users lose work they cannot get back.

## Done when
- Undo must survive a switch to another app
"""


def write_table(run_dir, batch, rows):
    """Write a table.md for batch with the given rows."""
    path = run_dir / "batches" / batch / "table.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    rw.save_table(path, rows)
    return path


def ticked(key, action="rewrite"):
    """A row that apply has already written to GitHub."""
    return rw.Row("✓", key, action, "t", "e", "", "batch")


# --- backup ---------------------------------------------------------


def test_parse_backup_counts():
    issues = rw.parse_backup()
    assert len(issues) == 14
    assert sum(i.state == "OPEN" for i in issues.values()) == 12
    assert sum(len(i.comments) for i in issues.values()) == 7
    assert issues[8].sub_issues == [9] and issues[9].parent == 8
    assert issues[10].blocked_by == [9] and issues[9].blocking == [10]
    assert issues[10].relates_to == [11] and issues[11].relates_to == [10]
    assert issues[12].state == "CLOSED" and issues[1].state == "CLOSED"


def test_parse_backup_without_backup_names_the_command(tmp_path):
    with pytest.raises(SystemExit, match="backup"):
        rw.parse_backup(tmp_path / "issues-backup.md")


def test_parse_backup_reads_body_and_labels():
    issue = rw.parse_backup()[3]
    assert issue.title.startswith("Suche findet keine Notizen")
    assert issue.labels == ["bug"]
    assert issue.body.startswith("## Problem")
    assert "### Comments" not in issue.body
    assert rw.parse_backup()[7].labels == ["enhancement", "question"]
    assert rw.parse_backup()[9].labels == []


def test_render_original_includes_comments_in_order():
    issue = rw.parse_backup()[6]
    text = rw.render_original(issue)
    positions = [text.index(c.body[:40]) for c in issue.comments]
    assert positions == sorted(positions) and len(positions) == 3
    assert issue.title in text and "tech-debt" in text


# --- drafts ---------------------------------------------------------


def test_parse_draft_reads_all_headers():
    d = rw.parse_draft(DRAFT, "6")
    assert (d.key, d.issue, d.action, d.target) == ("6", 6, "rewrite", None)
    assert d.title == "Keep undo across a switch to another app"
    assert d.labels == ["enhancement", "question"]
    assert (d.parent, d.blocked_by, d.blocking) == (8, [], [4])
    assert d.relates_to == [10, 11]
    assert d.milestone == "Stage 2"
    assert d.flag == "verify: how undo feels after a long pause"
    assert d.body.startswith("## Now\n")
    assert d.body.rstrip().endswith("switch to another app")


def test_parse_draft_new_issue_and_empty_flag():
    text = (DRAFT.replace("Issue: 6", "Issue: new")
            .replace("Action: rewrite", "Action: new")
            .replace("Target: –", "Target: 6")
            .replace("Flag: verify: how undo feels after a long pause",
                     "Flag: –")
            .replace("Milestone: Stage 2", "Milestone: –"))
    d = rw.parse_draft(text, "6-s1")
    assert (d.issue, d.action, d.target) == (None, "new", 6)
    assert d.flag == "" and d.milestone is None


def test_parse_draft_rejects_unknown_action():
    with pytest.raises(ValueError, match="Action"):
        rw.parse_draft(DRAFT.replace("Action: rewrite", "Action: drop"), "6")


def test_parse_draft_rejects_missing_header():
    text = DRAFT.replace("Milestone: Stage 2\n", "")
    with pytest.raises(ValueError, match="Milestone"):
        rw.parse_draft(text, "6")


def test_parse_draft_rejects_unknown_milestone():
    text = DRAFT.replace("Milestone: Stage 2", "Milestone: Stage 3")
    with pytest.raises(ValueError, match="Milestone"):
        rw.parse_draft(text, "6")


# --- tables and status ----------------------------------------------


def test_table_roundtrip(tmp_path):
    rows = [
        rw.Row("", "3", "rewrite", "Find notes", "a.py:1 | b.py:2",
               "verify", ""),
        rw.Row("✓ #21", "6-s1", "new", "Pin the toolbar", "", "", "yes"),
    ]
    path = write_table(tmp_path, "pilot", rows)
    assert rw.load_table(path) == rows


def test_status_later_batch_wins(tmp_path):
    write_table(tmp_path, "pilot", [ticked("4")])
    write_table(tmp_path, "B1", [ticked("4", "merge-into"),
                                 rw.Row("", "13", "rewrite", "t", "", "",
                                        "")])
    state = rw.status(tmp_path)
    assert state["4"][0] == "B1"
    assert state["4"][1].action == "merge-into"
    assert "13" not in state


def test_applied_draft_loads_that_batch(tmp_path):
    write_table(tmp_path, "pilot", [ticked("6")])
    drafts = tmp_path / "batches" / "pilot" / "drafts"
    drafts.mkdir()
    (drafts / "6.md").write_text(DRAFT)
    assert rw.applied_draft("6", tmp_path).title.startswith("Keep undo")
    assert rw.applied_draft("3", tmp_path) is None


def test_extract_skips_applied_issue(tmp_path, capsys):
    write_table(tmp_path, "pilot", [ticked("5")])
    rw.extract("B1", [5, 13], tmp_path)
    originals = tmp_path / "batches" / "B1" / "originals"
    assert sorted(p.name for p in originals.iterdir()) == ["13.md"]
    assert "5: applied in pilot" in capsys.readouterr().out


def test_extract_refuses_closed_issue(tmp_path):
    with pytest.raises(SystemExit, match="closed"):
        rw.extract("B1", [13, 1], tmp_path)
    assert not (tmp_path / "batches" / "B1" / "originals").exists()


def test_index_lists_open_issues_with_status(tmp_path):
    write_table(tmp_path, "pilot", [ticked("3")])
    rw.index(tmp_path)
    text = (tmp_path / "index.md").read_text()
    assert "| 6 |" in text
    assert "| 1 |" not in text and "| 12 |" not in text
    line_3 = next(x for x in text.splitlines() if x.startswith("| 3 |"))
    assert "applied in pilot (rewrite)" in line_3


# --- format check ---------------------------------------------------

CLEAN = """Issue: 3
Action: rewrite
Target: –
Title: Find notes by words with umlauts
Labels: bug
Parent: –
Blocked-by: –
Blocking: –
Relates-to: –
Milestone: –
Reason: r
Evidence: e
Flag: –
---
## Now
A search for a word with an umlaut finds no notes.

## Effect
Users think their notes are lost and write them again, and the
search loses their trust for a long time.

## Done when
- Every note that contains the searched word is found
"""


def clean(**changes):
    """The clean draft with some fields replaced."""
    import dataclasses
    return dataclasses.replace(rw.parse_draft(CLEAN, "3"), **changes)


def with_body_line(text):
    """The clean draft with one more line under Now."""
    body = rw.parse_draft(CLEAN, "3").body.replace(
        "## Effect", f"{text}\n\n## Effect")
    return clean(body=body)


def rules(errors):
    """The rule names of a check result."""
    return {e.split(":")[0] for e in errors}


def test_check_format_passes_clean_draft():
    assert rw.check_format(clean()) == []


@pytest.mark.parametrize("snippet,rule", [
    ("see sync.py", "path"), ("in app/services", "path"),
    ("calls /export twice", "path"), ("set in .env.example", "path"),
    ("the README.md says", "path"),
    ("MAX_NOTES is 20", "identifier"),
    ("store.add_note creates", "identifier"),
    ("the NoteCard shows", "identifier"),
    ("noteId is unchecked", "identifier"),
    ("export() fails", "identifier"),
    ("`x`", "backtick"), ("like #5", "issue-ref"),
    ("since 2025-01-02", "date"),
    ("see the plan", "pointer"), ("per the decision log", "pointer"),
    ("as the spec says", "pointer"),
    ("die Box ist leer", "german"), ("Fehler und Absturz", "german"),
    ("das Angebot kommt", "german"),
])
def test_check_format_rejects(snippet, rule):
    assert rule in rules(rw.check_format(with_body_line(snippet)))


def test_check_format_allows_product_terms():
    draft = with_body_line(
        "A/B quality, e-mail, 24/7, GitHub, PWA, Node.js, "
        "iOS and macOS; owner and reader, e.g. a colleague; a worker "
        "may die.")
    assert rw.check_format(draft) == []


def test_check_format_rejects_missing_and_extra_heading():
    body = rw.parse_draft(CLEAN, "3").body
    missing = clean(body=body.replace("## Effect\n", ""))
    extra = clean(body=body + "\n## Solution\nDo x.\n")
    swapped = clean(body=body.replace("## Now", "## Tmp")
                    .replace("## Effect", "## Now")
                    .replace("## Tmp", "## Effect"))
    for draft in (missing, extra, swapped):
        assert "headings" in rules(rw.check_format(draft))


def test_check_format_does_not_cap_the_length():
    # 200 words is a guideline, not a limit (owner decided)
    assert "length" not in rules(rw.check_format(
        with_body_line("word " * 400)))


def test_check_format_title_rules():
    for title in ("x" * 73, "Find notes.", "Find\nnotes"):
        assert "title" in rules(rw.check_format(clean(title=title)))
    assert rw.check_format(clean(title="x" * 72)) == []


def test_check_format_requires_core_label():
    errors = rw.check_format(clean(labels=["documentation"]))
    assert "label" in rules(errors)
    assert rw.check_format(clean(labels=["documentation", "tech-debt"])) == []


def test_close_row_skips_body_rules():
    draft = clean(action="close-done", body="", title="Alter Titel.")
    assert rw.check_format(draft) == []


def test_to_ideas_checks_only_language():
    ideas = clean(action="to-ideas", body="A voice note, see sync.py\n")
    assert rw.check_format(ideas) == []
    german = clean(action="to-ideas", body="Eine Sprachnotiz für unterwegs\n")
    assert rules(rw.check_format(german)) == {"german"}


def test_selftest_says_not_run_when_pytest_is_absent(tmp_path, capsys):
    code = rw.selftest(tmp_path, have_pytest=False)
    out = capsys.readouterr().out
    assert code == 2
    assert out.startswith("suite: not run")
    assert "pip install pytest" in out


def test_selftest_reports_the_runners_verdict(tmp_path, capsys):
    calls = []

    def runner(run_dir):
        calls.append(run_dir)
        return 1, "3 failed, 220 passed"

    assert rw.selftest(tmp_path, runner=runner,
                       have_pytest=True) == 1
    out = capsys.readouterr().out
    assert "3 failed, 220 passed" in out
    assert "suite: not run" not in out
    assert calls == [tmp_path]


def test_check_warns_when_the_draft_prompt_misses_a_heading(tmp_path,
                                                             capsys):
    drafts = tmp_path / "batches" / "pilot" / "drafts"
    drafts.mkdir(parents=True)
    (drafts / "3.md").write_text(CLEAN)
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "draft.md").write_text("## Now\n## Effect\n")
    assert rw.check("pilot", tmp_path) == 0
    out = capsys.readouterr().out
    assert "format drift" in out and "## Done when" in out


def test_check_is_quiet_when_the_draft_prompt_agrees(tmp_path, capsys):
    drafts = tmp_path / "batches" / "pilot" / "drafts"
    drafts.mkdir(parents=True)
    (drafts / "3.md").write_text(CLEAN)
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "draft.md").write_text("## Now\n## Effect\n## Done when\n")
    assert rw.check("pilot", tmp_path) == 0
    assert "format drift" not in capsys.readouterr().out


def test_check_cli_reports_failures(tmp_path, capsys):
    drafts = tmp_path / "batches" / "pilot" / "drafts"
    drafts.mkdir(parents=True)
    (drafts / "3.md").write_text(CLEAN)
    assert rw.check("pilot", tmp_path) == 0
    assert "check: all pass" in capsys.readouterr().out
    (drafts / "14.md").write_text(CLEAN.replace("Labels: bug", "Labels: –")
                                  .replace("Issue: 3", "Issue: 14"))
    (drafts / "6.md").write_text(CLEAN.replace("Action: rewrite",
                                               "Action: drop"))
    assert rw.check("pilot", tmp_path) == 1
    out = capsys.readouterr().out
    assert "14: label" in out and "6: " in out and "Action" in out


# --- live side ------------------------------------------------------

from types import SimpleNamespace  # noqa: E402

IDEAS = 20


def live_from_backup(n, **changes):
    """A Live issue that matches the backup exactly."""
    import dataclasses
    i = rw.parse_backup()[n]
    live = rw.Live(
        node_id=f"NODE{n}", number=n, title=i.title, body=i.body + "\r\n",
        state=i.state, labels=list(i.labels),
        comments=[rw.LiveComment(f"C{n}-{k}", c.author, c.created, c.body)
                  for k, c in enumerate(i.comments)],
        parent=i.parent, sub_issues=list(i.sub_issues),
        blocked_by=list(i.blocked_by), blocking=list(i.blocking),
        relates_to=list(i.relates_to), milestone=None, state_reason=None,
        duplicate_of=None)
    return dataclasses.replace(live, **changes)


def draft(key="3", **changes):
    """A clean draft for key with some fields replaced."""
    import dataclasses
    d = rw.parse_draft(CLEAN, "3")
    number = int(key) if key.isdigit() else None
    return dataclasses.replace(d, key=key, issue=number, **changes)


def argvs(commands):
    """Only the argv lists of commands."""
    return [argv for argv, _ in commands]


def flat(commands):
    """All argv words and stdin texts of commands, as one string."""
    return " ".join(" ".join(a) + " " + (s or "") for a, s in commands)


@pytest.fixture
def fake_gh(monkeypatch):
    """gh replaced: records calls, fakes creates, lives from backup."""
    calls, lives = [], {}

    def run(argv, stdin=None):
        calls.append((argv, stdin))
        if argv[:3] == ["gh", "issue", "create"]:
            return "https://github.com/acme/notes/issues/21\n"
        return ""

    monkeypatch.setattr(rw, "run", run)
    monkeypatch.setattr(rw, "fetch_live",
                        lambda n: lives.get(n) or live_from_backup(n))
    monkeypatch.setattr(rw, "node_id", lambda n: f"NODE{n}")
    return SimpleNamespace(calls=calls, lives=lives)


def make_batch(run_dir, batch, drafts_and_ok):
    """A batch on disk: draft files plus a table with the given ok."""
    folder = run_dir / "batches" / batch / "drafts"
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    for d, ok in drafts_and_ok:
        (folder / f"{d.key}.md").write_text(rw.render_draft(d))
        row = rw.build_rows([d], {})[0]
        row.ok = ok
        rows.append(row)
    rw.save_table(run_dir / "batches" / batch / "table.md", rows)


def test_render_draft_roundtrip():
    d = draft(relates_to=[10], milestone="Stage 1", flag="verify: x")
    assert rw.parse_draft(rw.render_draft(d), "3") == d


def test_drift_none_for_untouched_issue():
    issue = rw.parse_backup()[6]
    assert rw.drift(issue, live_from_backup(6), None) is None


def test_drift_detects_edited_body():
    issue = rw.parse_backup()[3]
    live = live_from_backup(3, body="edited by someone")
    assert "body" in rw.drift(issue, live, None)


def test_drift_detects_new_comment():
    issue = rw.parse_backup()[3]
    extra = rw.LiveComment("X", "bob", "2025-03-02T10:00:00Z", "hi")
    live = live_from_backup(3, comments=[extra])
    assert "comments" in rw.drift(issue, live, None)


def test_drift_expects_applied_draft_for_ticked_issue():
    issue = rw.parse_backup()[3]
    applied = draft()
    live = live_from_backup(3, title=applied.title, body=applied.body)
    assert rw.drift(issue, live, applied) is None
    assert "body" in rw.drift(issue, live_from_backup(3), applied)


def test_build_rows_flags():
    drafts = [
        draft("3", flag="verify: model behaviour"),
        draft("14", milestone="Stage 2"),
        draft("5", action="merge-into", target=4, body=""),
        draft("13"),
    ]
    rows = rw.build_rows(drafts, {"3": (2, 1), "13": (0, 0)})
    flag = {r.key: r.flag for r in rows}
    assert "verify: model behaviour" in flag["3"]
    assert "loss: 2" in flag["3"] and "added: 1" in flag["3"]
    assert "stage 2" in flag["14"]
    assert "merge-into" in flag["5"]
    assert flag["13"] == ""
    assert all(r.applied == "" and r.ok == "" for r in rows)


def test_approved_rules():
    row = rw.Row("", "3", "rewrite", "t", "", "", "batch")
    assert rw.approved(row)
    row.flag = "loss: 1"
    assert not rw.approved(row)
    row.ok = "yes"
    assert rw.approved(row)
    for ok in ("", "no"):
        row.ok = ok
        assert not rw.approved(row)
    assert not rw.approved(rw.Row("", "3", "close-done", "t", "", "",
                                  "batch"))


def test_commands_rewrite_sets_exact_labels():
    live = live_from_backup(6)        # documentation, tech-debt
    cmds = rw.commands_for(draft("6", labels=["tech-debt", "bug"]), live,
                           rw.node_id, IDEAS)
    edit = argvs(cmds)[0]
    assert edit[:4] == ["gh", "issue", "edit", "6"]
    assert edit[edit.index("-R") + 1] == "acme/notes"
    assert edit[edit.index("--title") + 1] == draft().title
    assert edit[edit.index("--body-file") + 1] == "-"
    assert cmds[0][1] == draft().body
    assert edit[edit.index("--add-label") + 1] == "bug"
    assert edit[edit.index("--remove-label") + 1] == "documentation"


def test_commands_rewrite_adds_only_missing_relations():
    live = live_from_backup(3, relates_to=[10], parent=8)
    d = draft(relates_to=[10, 11], parent=8, blocked_by=[13])
    text = flat(rw.commands_for(d, live, lambda n: f"NODE{n}", IDEAS))
    assert "NODE11" in text and "NODE10" not in text
    assert "--parent" not in text
    assert "--add-blocked-by 13" in text
    assert "addRelatesTo" in text


def test_commands_rewrite_sets_milestone():
    cmds = rw.commands_for(draft(milestone="Stage 2"), live_from_backup(3),
                           rw.node_id, IDEAS)
    edit = argvs(cmds)[0]
    assert edit[edit.index("--milestone") + 1] == "Stage 2 — public launch"


def test_commands_close_done_and_obsolete():
    for action in ("close-done", "close-obsolete"):
        d = draft(action=action, reason="the search works now", body="")
        cmds = argvs(rw.commands_for(d, live_from_backup(3), rw.node_id,
                                     IDEAS))
        assert cmds[0][:4] == ["gh", "issue", "comment", "3"]
        assert cmds[0][cmds[0].index("--body") + 1] == \
            "Closed: the search works now"
        assert cmds[1][:4] == ["gh", "issue", "close", "3"]
        assert cmds[1][cmds[1].index("--reason") + 1] == "completed"
        assert "not planned" not in flat([(c, None) for c in cmds])


def test_commands_to_ideas_absorbs():
    d = draft("7", action="to-ideas", body="A voice note.\n")
    cmds = rw.commands_for(d, live_from_backup(7), rw.node_id, IDEAS)
    (to_ideas, idea_text), (on_issue, _), (close, _) = cmds
    assert to_ideas[:4] == ["gh", "issue", "comment", "20"]
    assert idea_text.startswith("From #7: A voice note.")
    assert "Absorbed into the Ideas list (#20)." in on_issue
    assert close[close.index("--duplicate-of") + 1] == "20"
    assert "not planned" not in flat(cmds)


def test_commands_duplicate_and_merge_use_duplicate_of():
    for action in ("duplicate-of", "merge-into"):
        d = draft("5", action=action, target=4, body="", reason="same")
        cmds = argvs(rw.commands_for(d, live_from_backup(5), rw.node_id,
                                     IDEAS))
        assert cmds[0][:4] == ["gh", "issue", "comment", "5"]
        assert cmds[-1][:4] == ["gh", "issue", "close", "5"]
        assert cmds[-1][cmds[-1].index("--duplicate-of") + 1] == "4"


def test_commands_new_adds_project_and_relates_to_target():
    d = draft("6-s1", action="new", target=6, labels=["enhancement"])
    (create, body), = rw.commands_for(d, None, rw.node_id, IDEAS)
    assert create[:3] == ["gh", "issue", "create"]
    assert create[create.index("--project") + 1] == "Acme Notes"
    assert create[create.index("--label") + 1] == "enhancement"
    assert body == d.body
    rel = flat(rw.relation_commands(21, d, None, lambda n: f"NODE{n}"))
    assert "NODE21" in rel and "NODE6" in rel


def test_commands_refuse_issue_closed_in_backup():
    with pytest.raises(ValueError, match="closed"):
        rw.commands_for(draft("1"), live_from_backup(1), rw.node_id, IDEAS)


def test_apply_order(tmp_path, fake_gh):
    rewrite_4 = draft("4", relates_to=[])
    make_batch(tmp_path, "pilot", [
        (draft("5", action="merge-into", target=4, body="",
               reason="same"), "yes"),
        (draft("6-s1", action="new", target=6), "yes"),
        (draft("6", action="split"), "yes"),
        (rewrite_4, "batch"),
    ])
    rw.apply("pilot", False, tmp_path, IDEAS)
    order = [a[3] if a[2] != "create" else "create"
             for a, _ in fake_gh.calls if a[0] == "gh" and a[1] == "issue"]
    assert order.index("4") < order.index("create")
    assert order.index("6") < order.index("create")
    assert order.index("create") < order.index("5")
    rows = {r.key: r for r in rw.load_table(
        tmp_path / "batches" / "pilot" / "table.md")}
    assert rows["6-s1"].applied == "✓ #21"
    assert all(r.applied.startswith("✓") for r in rows.values())


def test_apply_skips_ticked_rows(tmp_path, fake_gh):
    make_batch(tmp_path, "pilot", [(draft("3"), "batch")])
    table = tmp_path / "batches" / "pilot" / "table.md"
    rows = rw.load_table(table)
    rows[0].applied = "✓"
    rw.save_table(table, rows)
    rw.apply("pilot", False, tmp_path, IDEAS)
    assert fake_gh.calls == []


def test_apply_requires_row_ok_for_flagged_rows(tmp_path, fake_gh, capsys):
    make_batch(tmp_path, "pilot", [
        (draft("3", flag="verify: x"), "batch"),
        (draft("13", action="close-done", body="", reason="r"), "batch"),
    ])
    rw.apply("pilot", False, tmp_path, IDEAS)
    assert fake_gh.calls == []
    assert "3: not approved" in capsys.readouterr().out


def test_apply_refuses_draft_failing_format(tmp_path, fake_gh, capsys):
    bad = draft(body=draft().body.replace("## Effect", "see sync.py\n\n"
                                          "## Effect"))
    make_batch(tmp_path, "pilot", [(bad, "yes")])
    rw.apply("pilot", False, tmp_path, IDEAS)
    assert fake_gh.calls == []
    assert "3: format: path" in capsys.readouterr().out


def test_apply_skips_drifted_issue(tmp_path, fake_gh, capsys):
    fake_gh.lives[3] = live_from_backup(3, body="edited on GitHub")
    make_batch(tmp_path, "pilot", [(draft("3"), "batch")])
    rw.apply("pilot", False, tmp_path, IDEAS)
    assert fake_gh.calls == []
    assert "3: drift" in capsys.readouterr().out
    row, = rw.load_table(tmp_path / "batches" / "pilot" / "table.md")
    assert row.applied == ""


def test_apply_holds_rows_whose_target_is_not_applied(tmp_path, fake_gh,
                                                      capsys):
    fake_gh.lives[4] = live_from_backup(4, body="edited on GitHub")
    make_batch(tmp_path, "pilot", [
        (draft("4"), "batch"),
        (draft("5", action="merge-into", target=4, body="",
               reason="same"), "yes"),
    ])
    rw.apply("pilot", False, tmp_path, IDEAS)
    assert fake_gh.calls == []
    assert "5: held, target #4 not applied" in capsys.readouterr().out


def test_apply_dry_run_writes_nothing(tmp_path, fake_gh, capsys):
    make_batch(tmp_path, "pilot", [(draft("3"), "batch")])
    rw.apply("pilot", True, tmp_path, IDEAS)
    assert fake_gh.calls == []
    assert "gh issue edit 3" in capsys.readouterr().out
    row, = rw.load_table(tmp_path / "batches" / "pilot" / "table.md")
    assert row.applied == ""


def test_apply_stops_at_first_failing_command(tmp_path, fake_gh,
                                              monkeypatch):
    def fail(argv, stdin=None):
        raise rw.GhError("boom")
    monkeypatch.setattr(rw, "run", fail)
    make_batch(tmp_path, "pilot", [(draft("3"), "batch"),
                                   (draft("13"), "batch")])
    with pytest.raises(rw.GhError):
        rw.apply("pilot", False, tmp_path, IDEAS)
    rows = rw.load_table(tmp_path / "batches" / "pilot" / "table.md")
    assert [r.applied for r in rows] == ["", ""]


def test_restore_commands_use_backup_text():
    issue = rw.parse_backup()[6]
    live = live_from_backup(6, title="New", labels=["bug"],
                            state="CLOSED")
    cmds = rw.restore_commands(issue, live)
    text = flat(cmds)
    edit, body = cmds[0]
    assert edit[edit.index("--title") + 1] == issue.title
    assert body == issue.body
    assert "--remove-label bug" in text
    assert "--add-label documentation,tech-debt" in text
    assert ["gh", "issue", "reopen", "6", "-R", rw.REPO_SLUG] in argvs(cmds)


def test_mismatches_detects_title_and_label():
    d = draft()
    live = live_from_backup(3, title=d.title, body=d.body)
    assert rw.mismatches(d, live) == []
    wrong = live_from_backup(3, title="Other", body=d.body,
                             labels=["tech-debt"])
    found = " ".join(rw.mismatches(d, wrong))
    assert "title" in found and "labels" in found


def test_mismatches_flags_parent_the_draft_dropped():
    d = draft()
    live = live_from_backup(3, title=d.title, body=d.body, parent=8)
    d.parent = None
    found = " ".join(rw.mismatches(d, live))
    assert "parent 8, expected none" in found
    live.parent = None
    assert rw.mismatches(d, live) == []


def test_mismatches_for_closing_rows():
    d = draft("7", action="to-ideas", body="A voice note.\n")
    assert rw.mismatches(d, live_from_backup(7, state="CLOSED",
                                             duplicate_of=20)) == []
    assert rw.mismatches(d, live_from_backup(7)) != []


def test_comments_to_delete_only_backup_comments():
    issues = rw.parse_backup()
    newer = rw.LiveComment("NEW", "bob", "2025-03-02T10:00:00Z", "x")
    lives = {
        6: live_from_backup(6),
        10: live_from_backup(10),
        13: live_from_backup(13, state="CLOSED"),
    }
    lives[6].comments.append(newer)
    state = {"6": ("pilot", rw.Row("✓", "6", "rewrite", "", "", "",
                                   "batch")),
             "10": ("B3", rw.Row("✓", "10", "rewrite", "", "", "",
                                 "batch")),
             "13": ("pilot", rw.Row("✓", "13", "rewrite", "", "", "",
                                    "batch"))}
    found = rw.comments_to_delete(issues, lives, state, {6, 13})
    assert {n for n, _ in found} == {6}
    assert len(found) == 3 and ("NEW" not in {c for _, c in found})


def test_lossinput_merge_target_carries_both_originals(tmp_path):
    make_batch(tmp_path, "B1", [
        (draft("4"), "batch"),
        (draft("5", action="merge-into", target=4, body="",
               reason="same"), "yes"),
    ])
    rw.lossinput("B1", tmp_path)
    folder = tmp_path / "batches" / "B1" / "loss-input"
    assert sorted(p.name for p in folder.iterdir()) == ["4.md"]
    text = (folder / "4.md").read_text()
    assert "# #4 " in text and "# #5 " in text
    assert draft().title in text and "Evidence" not in text


def test_lossinput_split_shows_all_parts(tmp_path):
    make_batch(tmp_path, "pilot", [
        (draft("6", action="split"), "yes"),
        (draft("6-s1", action="new", target=6,
               title="Pin the toolbar above the keyboard"), "yes"),
    ])
    rw.lossinput("pilot", tmp_path)
    folder = tmp_path / "batches" / "pilot" / "loss-input"
    assert sorted(p.name for p in folder.iterdir()) == ["6.md"]
    assert "Pin the toolbar above the keyboard" in (
        folder / "6.md").read_text()


def test_table_cli_keeps_applied_and_ok(tmp_path):
    make_batch(tmp_path, "pilot", [(draft("3"), "batch"),
                                   (draft("13"), "")])
    table = tmp_path / "batches" / "pilot" / "table.md"
    rows = rw.load_table(table)
    rows[0].applied = "✓"
    rw.save_table(table, rows)
    loss = tmp_path / "batches" / "pilot" / "loss"
    loss.mkdir()
    (loss / "13.md").write_text("LOSS: 2\nADDED: none\n- x\n- y\n")
    rw.table("pilot", tmp_path)
    by_key = {r.key: r for r in rw.load_table(table)}
    assert by_key["3"].applied == "✓" and by_key["3"].ok == "batch"
    assert "loss: 2" in by_key["13"].flag
    assert by_key["3"].flag == "loss: ?"


def test_verify_adds_reverse_relates_to(tmp_path, fake_gh, capsys):
    d = draft(relates_to=[10])
    make_batch(tmp_path, "pilot", [(d, "batch")])
    table = tmp_path / "batches" / "pilot" / "table.md"
    rows = rw.load_table(table)
    rows[0].applied = "✓"
    rw.save_table(table, rows)
    fake_gh.lives[3] = live_from_backup(3, title=d.title, body=d.body,
                                        relates_to=[10])
    fake_gh.lives[10] = live_from_backup(10, relates_to=[])
    assert rw.verify("pilot", tmp_path) == 0
    out = capsys.readouterr().out
    assert "3: reverse relates-to added on #10" in out
    assert "verify: 0 mismatches" in out
    assert any("addRelatesTo" in " ".join(a) for a, _ in fake_gh.calls)


# --- fixes from the fresh review ------------------------------------


def tick(run_dir, batch, key, mark="✓"):
    """Mark one row of a batch table as applied."""
    path = run_dir / "batches" / batch / "table.md"
    rows = rw.load_table(path)
    for r in rows:
        if r.key == key:
            r.applied = mark
    rw.save_table(path, rows)


# C1: a comment is known by author, date and text
def test_drift_detects_edited_comment():
    import dataclasses
    issue = rw.parse_backup()[6]
    live = live_from_backup(6)
    live.comments[2] = dataclasses.replace(live.comments[2],
                                          body="new decision")
    assert "comment" in rw.drift(issue, live, None)


def test_comments_to_delete_skips_edited_comment():
    import dataclasses
    live = live_from_backup(6)
    live.comments[2] = dataclasses.replace(live.comments[2], body="new")
    state = {"6": ("pilot", rw.Row("✓", "6", "rewrite", "", "", "",
                                   "batch"))}
    found = rw.comments_to_delete(rw.parse_backup(), {6: live}, state,
                                  {6})
    assert len(found) == 2 and "C6-2" not in {c for _, c in found}


# C2: only an exact LOSS/ADDED line counts
@pytest.mark.parametrize("text", [
    "**LOSS:** 2\nADDED: none\n", " LOSS: 2\nADDED: none\n",
    "Loss: 2\nADDED: none\n", "ADDED: none\n", "LOSS: none\n",
    "LOSS: two\nADDED: none\n",
])
def test_read_loss_rejects_malformed(tmp_path, text):
    path = tmp_path / "3.md"
    path.write_text(text)
    assert rw.read_loss(path)[0] == -1


def test_read_loss_reads_exact_lines(tmp_path):
    path = tmp_path / "3.md"
    path.write_text("LOSS: 2\nADDED: none\n- missing: x\n")
    assert rw.read_loss(path) == (2, 0)


def test_sweep_clean_needs_exact_none(tmp_path):
    folder = tmp_path / "sweep" / "loss"
    folder.mkdir(parents=True)
    (folder / "3.md").write_text("LOSS: none\nADDED: none\n")
    (folder / "4.md").write_text("**LOSS:** 2\nADDED: none\n")
    (folder / "6.md").write_text("LOSS: 1\nADDED: none\n")
    assert rw.sweep_clean(tmp_path) == {3}


def test_sweep_clean_accepts_losses_that_were_decided(tmp_path):
    folder = tmp_path / "sweep" / "loss"
    folder.mkdir(parents=True)
    (folder / "6.md").write_text("LOSS: 1\nADDED: none\n")
    (folder / "7.md").write_text("LOSS: 2\nADDED: none\n")
    (folder / "8.md").write_text("**LOSS:** 1\nADDED: none\n")
    (tmp_path / "sweep" / "loss-decided.md").write_text(
        "# The owner decided the reported losses of these issues\n"
        "6 — withdrawn by the fix batch\n8 — unreadable report\n")
    # 7 is not listed; 8 is listed but its report reads as unchecked
    assert rw.sweep_clean(tmp_path) == {6}


def test_refs_lists_mentions_of_changed_issues(tmp_path):
    run, root = tmp_path / "run", tmp_path / "repo"
    make_batch(run, "B1", [
        (draft("5", action="merge-into", target=4, body="",
               reason="same"), "yes"),
        (draft("7", action="to-ideas", body="A voice note."), "yes"),
        (draft("13", action="close-obsolete", body="", reason="gone"),
         "yes"),
        (draft("14", action="close-done", body="", reason="done"), "yes"),
        (draft("6", action="split"), "yes"),
        (draft("6-s1", action="new", target=6), "yes"),
        (draft("3"), "yes")])
    table = run / "batches" / "B1" / "table.md"
    rows = rw.load_table(table)
    next(r for r in rows if r.key == "6-s1").applied = "✓ #23"
    rw.save_table(table, rows)
    root.mkdir()
    (root / "README.md").write_text(
        "Intro\nsee #5 and #7.\nOld: #13, #14, #3, #999 and #1450\n"
        "split: #6\n")
    hits = rw.refs(run, root, ["README.md"])
    got = {h.number: (h.path, h.line, h.proposal) for h in hits}
    assert sorted(got) == [5, 6, 7, 13, 14]
    assert got[5] == ("README.md", 2, "→ #4")
    assert got[7][2] == "→ #20 (Ideas)"
    assert "obsolete" in got[13][2] and "edit the text" in got[13][2]
    assert "done" in got[14][2] and "edit the text" in got[14][2]
    assert "#23" in got[6][2] and got[6][1] == 4


def test_refs_skips_files_the_run_does_not_fix():
    for path in ("docs/decisions.md", "docs/history/2025.md",
                 "backup.md"):
        assert rw.refs_skipped(path)
    assert not rw.refs_skipped("docs/architecture.md")


def test_refs_skips_the_run_folder_inside_the_repo(tmp_path):
    rw.configure(config_file(tmp_path, repo_root=str(rw.RUN.parent),
                             backup="history/backup.md"))
    run = rw.RUN.name
    assert rw.refs_skipped(f"{run}/rw.py")
    assert rw.refs_skipped("history/backup.md")
    assert not rw.refs_skipped(f"{run}x/rw.py")


# C3: file key and Issue header must agree
def test_parse_draft_rejects_key_issue_mismatch():
    with pytest.raises(ValueError, match="key"):
        rw.parse_draft(DRAFT, "4")


def test_parse_draft_split_part_rules():
    part = (DRAFT.replace("Issue: 6", "Issue: new")
            .replace("Action: rewrite", "Action: new")
            .replace("Target: –", "Target: 6"))
    assert rw.parse_draft(part, "6-s1").target == 6
    with pytest.raises(ValueError, match="key"):
        rw.parse_draft(part, "4-s1")
    with pytest.raises(ValueError, match="key"):
        rw.parse_draft(DRAFT, "6-s1")


# I1: the table must match the drafts
def test_apply_refuses_action_mismatch(tmp_path, fake_gh, capsys):
    make_batch(tmp_path, "B4", [(draft("3"), "batch")])
    folder = tmp_path / "batches" / "B4" / "drafts"
    (folder / "3.md").write_text(rw.render_draft(draft(
        "3", action="merge-into", target=13, body="", reason="same")))
    rw.apply("B4", False, tmp_path, IDEAS)
    assert fake_gh.calls == []
    assert "3: action changed" in capsys.readouterr().out


def test_apply_refuses_when_drafts_and_table_differ(tmp_path, fake_gh):
    make_batch(tmp_path, "B4", [(draft("3"), "batch")])
    folder = tmp_path / "batches" / "B4" / "drafts"
    (folder / "3-s1.md").write_text(rw.render_draft(draft(
        "3-s1", action="new", target=3)))
    with pytest.raises(SystemExit, match="3-s1"):
        rw.apply("B4", False, tmp_path, IDEAS)
    assert fake_gh.calls == []


def test_table_cli_drops_ok_when_action_changed(tmp_path):
    make_batch(tmp_path, "B4", [(draft("3"), "yes")])
    folder = tmp_path / "batches" / "B4" / "drafts"
    (folder / "3.md").write_text(rw.render_draft(draft(
        "3", action="close-done", body="", reason="done")))
    rw.table("B4", tmp_path)
    row, = rw.load_table(tmp_path / "batches" / "B4" / "table.md")
    assert row.action == "close-done" and row.ok == ""


# I2: a merge waits for its target in the same batch
def test_apply_holds_merge_whose_target_is_not_in_batch(tmp_path, fake_gh,
                                                        capsys):
    make_batch(tmp_path, "pilot", [(draft("13"), "batch")])
    tick(tmp_path, "pilot", "13")
    make_batch(tmp_path, "B4", [
        (draft("3", action="merge-into", target=13, body="",
               reason="same"), "yes")])
    rw.apply("B4", False, tmp_path, IDEAS)
    assert fake_gh.calls == []
    assert "3: held, target #13" in capsys.readouterr().out


# a held row is released when a LATER batch has written its target
def test_apply_releases_held_merge_when_later_batch_wrote_target(
        tmp_path, fake_gh, capsys):
    make_batch(tmp_path, "pilot", [
        (draft("13"), "batch"),
        (draft("5", action="merge-into", target=13, body="",
               reason="same"), "yes")])
    make_batch(tmp_path, "B1", [(draft("13", title="Newer"), "yes")])
    tick(tmp_path, "B1", "13")
    rw.apply("pilot", False, tmp_path, IDEAS)
    out = capsys.readouterr().out
    assert "5: held" not in out
    assert any("--duplicate-of" in " ".join(c[0]) for c in fake_gh.calls)


# a new split part only relates to its target, so an earlier batch's
# write of the target is enough
def test_apply_creates_split_part_when_earlier_batch_wrote_target(
        tmp_path, fake_gh, capsys):
    make_batch(tmp_path, "pilot", [(draft("4"), "batch")])
    tick(tmp_path, "pilot", "4")
    make_batch(tmp_path, "fix", [
        (draft("4-s1", action="new", target=4), "yes")])
    rw.apply("fix", False, tmp_path, IDEAS)
    assert "4-s1: held" not in capsys.readouterr().out
    assert any(c[0][:3] == ["gh", "issue", "create"]
               for c in fake_gh.calls)


def test_todo_lists_open_issues_without_ticked_row(tmp_path):
    make_batch(tmp_path, "pilot", [(draft("3"), "batch")])
    tick(tmp_path, "pilot", "3")
    left = rw.todo(tmp_path)
    assert 3 not in left and 6 in left and 1 not in left
    assert len(left) == 11


# I3: a created issue is never created twice
def test_apply_new_resumes_after_relation_failure(tmp_path, fake_gh,
                                                  monkeypatch):
    make_batch(tmp_path, "pilot", [
        (draft("6", action="split"), "yes"),
        (draft("6-s1", action="new", target=6), "yes")])
    original = rw.run

    def fail_on_relate(argv, stdin=None):
        if argv[:3] == ["gh", "api", "graphql"]:
            raise rw.GhError("relation failed")
        return original(argv, stdin)

    monkeypatch.setattr(rw, "run", fail_on_relate)
    with pytest.raises(rw.GhError):
        rw.apply("pilot", False, tmp_path, IDEAS)
    rows = {r.key: r for r in rw.load_table(
        tmp_path / "batches" / "pilot" / "table.md")}
    assert rows["6-s1"].applied == "created #21"
    monkeypatch.setattr(rw, "run", original)
    fake_gh.lives[21] = live_from_backup(3, number=21, relates_to=[])
    rw.apply("pilot", False, tmp_path, IDEAS)
    creates = [a for a, _ in fake_gh.calls if a[:3] == ["gh", "issue",
                                                        "create"]]
    assert len(creates) == 1
    rows = {r.key: r for r in rw.load_table(
        tmp_path / "batches" / "pilot" / "table.md")}
    assert rows["6-s1"].applied == "✓ #21"


# I4: a row that failed halfway resumes
def test_apply_resumes_rewrite_after_relation_failure(tmp_path, fake_gh):
    d = draft(blocked_by=[13])
    fake_gh.lives[3] = live_from_backup(3, title=d.title, body=d.body)
    make_batch(tmp_path, "pilot", [(d, "batch")])
    rw.apply("pilot", False, tmp_path, IDEAS)
    assert any("--add-blocked-by" in a for a, _ in fake_gh.calls)
    row, = rw.load_table(tmp_path / "batches" / "pilot" / "table.md")
    assert row.applied == "✓"


def test_apply_resumes_close_after_comment_posted(tmp_path, fake_gh):
    d = draft("13", action="close-done", body="", reason="limit shown")
    live = live_from_backup(13)
    live.comments.append(rw.LiveComment("N", "bob",
                                        "2025-03-02T10:00:00Z",
                                        "Closed: limit shown"))
    fake_gh.lives[13] = live
    make_batch(tmp_path, "pilot", [(d, "yes")])
    rw.apply("pilot", False, tmp_path, IDEAS)
    calls = [a for a, _ in fake_gh.calls]
    assert not any(a[2] == "comment" for a in calls)
    assert any(a[2] == "close" for a in calls)


def test_apply_to_ideas_does_not_repost(tmp_path, fake_gh):
    d = draft("7", action="to-ideas", body="A voice note.\n",
              reason="idea only")
    ideas = live_from_backup(3, number=20)
    ideas.comments.append(rw.LiveComment("I", "bob",
                                         "2025-03-02T10:00:00Z",
                                         "From #7: A voice note."))
    fake_gh.lives[20] = ideas
    make_batch(tmp_path, "B4", [(d, "yes")])
    rw.apply("B4", False, tmp_path, IDEAS)
    on_ideas = [a for a, _ in fake_gh.calls if a[:4] == [
        "gh", "issue", "comment", "20"]]
    assert on_ideas == []


def test_apply_ticks_row_already_live(tmp_path, fake_gh):
    d = draft()
    fake_gh.lives[3] = live_from_backup(3, title=d.title, body=d.body)
    make_batch(tmp_path, "pilot", [(d, "batch")])
    rw.apply("pilot", False, tmp_path, IDEAS)
    assert fake_gh.calls == []
    row, = rw.load_table(tmp_path / "batches" / "pilot" / "table.md")
    assert row.applied == "✓"


# I5: drift sees labels, milestone and parent
def test_drift_detects_label_added_by_hand():
    issue = rw.parse_backup()[3]
    live = live_from_backup(3, labels=["bug", "stage-1"])
    assert "labels" in rw.drift(issue, live, None)


def test_drift_detects_milestone_and_parent():
    issue = rw.parse_backup()[3]
    assert "milestone" in rw.drift(issue, live_from_backup(
        3, milestone="Stage 1 — beta"), None)
    assert "parent" in rw.drift(issue, live_from_backup(3, parent=9), None)


def test_drift_accepts_labels_of_applied_draft():
    issue = rw.parse_backup()[6]
    d = draft("6", labels=["tech-debt"], milestone="Stage 1")
    live = live_from_backup(6, title=d.title, body=d.body,
                            labels=["tech-debt"],
                            milestone="Stage 1 — beta")
    assert rw.drift(issue, live, d) is None


# I6, I7: titles and more code shapes
@pytest.mark.parametrize("title,rule", [
    ("Split MAX_NOTES into two", "identifier"),
    ("Fix store.export() 500", "identifier"),
    ("Fix the crash from #12", "issue-ref"),
    ("Keep sync.py small", "path"),
])
def test_check_format_title_runs_body_rules(title, rule):
    assert rule in rules(rw.check_format(clean(title=title)))


@pytest.mark.parametrize("snippet", [
    "_merge_op drops it", "Note.status is wrong",
    "threading.Lock is held", "SyncError is raised", "HTTPException 500",
    "sorted(None) fails", "run with --no-cache", "e2e.sh fails",
    "SQLModel columns",
])
def test_check_format_rejects_more_code_shapes(snippet):
    assert rules(rw.check_format(with_body_line(snippet))) & {
        "identifier", "path"}


def test_check_format_allows_more_product_names():
    draft_ = with_body_line(
        "iPhone, SQLite, OAuth, PostgreSQL, the app/PWA, "
        "the reader(s), URLs, APIs, LLMs; the chip shows 'läuft' and "
        "“Notiz hinzufügen”.")
    assert rw.check_format(draft_) == []


# I8: relations never touch issues closed in the backup
def test_commands_refuse_relation_to_closed_issue():
    for change in ({"relates_to": [12]}, {"blocked_by": [1]},
                   {"parent": 1}):
        with pytest.raises(ValueError, match="closed"):
            rw.commands_for(draft(**change), live_from_backup(3),
                            rw.node_id, IDEAS)


def test_check_format_flags_relation_to_closed_issue():
    assert "relation" in rules(rw.check_format(clean(relates_to=[12])))


# M1: the dry run shows what it would close; verify counts open rows
def test_apply_dry_run_shows_held_rows(tmp_path, fake_gh, capsys):
    make_batch(tmp_path, "B1", [
        (draft("4"), "batch"),
        (draft("5", action="merge-into", target=4, body="",
               reason="same"), "yes")])
    rw.apply("B1", True, tmp_path, IDEAS)
    out = capsys.readouterr().out
    assert "gh issue close 5" in out and "held" not in out


def test_verify_reports_unticked_rows(tmp_path, fake_gh, capsys):
    make_batch(tmp_path, "B1", [(draft("3"), "batch"),
                                (draft("13"), "batch")])
    tick(tmp_path, "B1", "3")
    fake_gh.lives[3] = live_from_backup(3, title=draft().title,
                                        body=draft().body)
    assert rw.verify("B1", tmp_path) == 1
    assert "verify: 0 mismatches, 1 rows not applied" in \
        capsys.readouterr().out


# M2: strict relation cells, public close reasons checked
def test_parse_draft_rejects_text_in_relation_cell():
    text = DRAFT.replace("Relates-to: 10, 11",
                         "Relates-to: 10 (see comment 3)")
    with pytest.raises(ValueError, match="Relates-to"):
        rw.parse_draft(text, "6")


def test_check_format_close_rows_check_reason_not_title():
    ok = clean(action="close-done", body="", title="Alter Titel",
               reason="the search finds umlauts now")
    assert rw.check_format(ok) == []
    for reason in ("", "Die Suche geht jetzt", "see sync.py"):
        bad = clean(action="close-done", body="", reason=reason)
        assert rw.check_format(bad) != []


# M3: what was applied is kept; restore unticks
def test_applied_draft_reads_snapshot_not_edited_file(tmp_path, fake_gh):
    d = draft()
    make_batch(tmp_path, "pilot", [(d, "batch")])
    rw.apply("pilot", False, tmp_path, IDEAS)
    folder = tmp_path / "batches" / "pilot" / "drafts"
    (folder / "3.md").write_text(rw.render_draft(draft(title="Edited")))
    assert rw.applied_draft("3", tmp_path).title == d.title


def test_untick_clears_row_and_snapshot(tmp_path, fake_gh):
    make_batch(tmp_path, "pilot", [(draft(), "batch")])
    rw.apply("pilot", False, tmp_path, IDEAS)
    rw.untick("3", tmp_path)
    assert "3" not in rw.status(tmp_path)
    assert rw.applied_draft("3", tmp_path) is None


# --- local-first: decided rows count before anything is written -----


def test_final_state_counts_approved_rows(tmp_path):
    make_batch(tmp_path, "pilot", [(draft("4"), "batch"),
                                   (draft("3"), ""),
                                   (draft("6", action="split"), "yes")])
    make_batch(tmp_path, "B1", [(draft("4"), "yes")])
    state = rw.final_state(tmp_path)
    assert state["4"][0] == "B1" and state["6"][0] == "pilot"
    assert "3" not in state


def test_extract_skips_issue_decided_earlier(tmp_path, capsys):
    make_batch(tmp_path, "pilot", [(draft("5", action="merge-into",
                                         target=4, body="",
                                         reason="same"), "yes")])
    rw.extract("B1", [5, 13], tmp_path)
    originals = tmp_path / "batches" / "B1" / "originals"
    assert sorted(p.name for p in originals.iterdir()) == ["13.md"]
    assert "5: decided in pilot" in capsys.readouterr().out


def test_todo_counts_locally_decided(tmp_path):
    make_batch(tmp_path, "pilot", [(draft("3"), "batch")])
    assert 3 not in rw.todo(tmp_path)


def test_index_marks_decided_rows(tmp_path):
    make_batch(tmp_path, "pilot", [(draft("3"), "batch")])
    rw.index(tmp_path)
    line = next(x for x in (tmp_path / "index.md").read_text()
                .splitlines() if x.startswith("| 3 |"))
    assert "decided in pilot (rewrite)" in line


def test_apply_skips_row_superseded_by_later_batch(tmp_path, fake_gh,
                                                   capsys):
    make_batch(tmp_path, "pilot", [(draft("4"), "batch")])
    make_batch(tmp_path, "B1", [(draft("4", title="Newer"), "yes")])
    rw.apply("pilot", False, tmp_path, IDEAS)
    assert fake_gh.calls == []
    assert "4: superseded by B1" in capsys.readouterr().out


def test_lossinput_merge_sources_from_decided_rows(tmp_path):
    make_batch(tmp_path, "pilot", [
        (draft("4"), "batch"),
        (draft("5", action="merge-into", target=4, body="",
               reason="same"), "yes")])
    make_batch(tmp_path, "B1", [(draft("4", title="Newer"), "")])
    rw.lossinput("B1", tmp_path)
    text = (tmp_path / "batches" / "B1" / "loss-input" / "4.md").read_text()
    assert "# #5 " in text and "# #4 " in text


def test_lossinput_split_parts_from_decided_rows(tmp_path):
    make_batch(tmp_path, "pilot", [
        (draft("6", action="split"), "yes"),
        (draft("6-s1", action="new", target=6,
               title="Pin the toolbar above the keyboard"), "yes")])
    make_batch(tmp_path, "fix", [(draft("6", action="split",
                                        title="Newer"), "")])
    rw.lossinput("fix", tmp_path)
    text = (tmp_path / "batches" / "fix" / "loss-input"
            / "6.md").read_text()
    assert "Newer" in text and "Pin the toolbar above the keyboard" in text


# --- own-issue check ------------------------------------------------


def test_table_flags_split_and_unchecked_split(tmp_path):
    make_batch(tmp_path, "B4", [(draft("3"), ""), (draft("13"), ""),
                                (draft("14"), "")])
    loss = tmp_path / "batches" / "B4" / "loss"
    loss.mkdir()
    (loss / "3.md").write_text("LOSS: none\nADDED: none\nSPLIT: 2\n")
    (loss / "13.md").write_text("LOSS: none\nADDED: none\n")
    (loss / "14.md").write_text("LOSS: none\nADDED: none\nSPLIT: none\n")
    rw.table("B4", tmp_path)
    flag = {r.key: r.flag for r in rw.load_table(
        tmp_path / "batches" / "B4" / "table.md")}
    assert flag["3"] == "split: 2"
    assert flag["13"] == "split: ?"
    assert flag["14"] == ""


# --- final sweep ----------------------------------------------------


def sweep_run(tmp_path):
    """A small decided run: split, merge, close, plain rewrite."""
    make_batch(tmp_path, "pilot", [
        (draft("3"), "batch"),
        (draft("6", action="split"), "yes"),
        (draft("6-s1", action="new", target=6,
               title="Pin the toolbar above the keyboard"), "yes"),
    ])
    make_batch(tmp_path, "B1", [
        (draft("4"), "yes"),
        (draft("5", action="merge-into", target=4, body="",
               reason="same"), "yes"),
        (draft("13", action="close-done", body="",
               reason="done in code"), "yes"),
    ])
    (tmp_path / "batches" / "pilot" / "manual-ideas-6.md").write_text(
        "From #6: try a floating toolbar by hand.")


def test_sweep_carriers(tmp_path):
    sweep_run(tmp_path)
    carriers = rw.sweep_carriers(tmp_path)
    assert carriers[3] == ["3"]
    assert carriers[6] == ["6", "6-s1"]
    assert carriers[4] == ["4"]
    assert carriers[5] == ["4"]
    assert carriers[13] == []
    assert 14 not in carriers


def test_sweep_input_puts_original_next_to_its_carriers(tmp_path):
    sweep_run(tmp_path)
    rw.sweep_input(tmp_path, require_all=False)
    folder = tmp_path / "sweep" / "input"
    assert sorted(p.name for p in folder.iterdir()) == [
        "3.md", "4.md", "5.md", "6.md"]
    text = (folder / "6.md").read_text()
    assert "# #6 " in text and "Pin the toolbar above the keyboard" in text
    merged = (folder / "5.md").read_text()
    assert "# #5 " in merged and "# #4 " not in merged
    assert draft().title in merged
    closed = (tmp_path / "sweep" / "closed.md").read_text()
    assert "#13" in closed and "done in code" in closed


def test_sweep_input_new_has_one_file_per_new_text(tmp_path):
    sweep_run(tmp_path)
    rw.sweep_input(tmp_path, require_all=False)
    folder = tmp_path / "sweep" / "input-new"
    assert sorted(p.name for p in folder.iterdir()) == [
        "3.md", "4.md", "6-s1.md", "6.md"]
    part = (folder / "6-s1.md").read_text()
    assert "Target: 6" in part
    assert "Title: Pin the toolbar above the keyboard" in part
    assert "## Done when" in part


def test_sweep_corpora_hold_all_old_and_all_new_text(tmp_path):
    import re
    sweep_run(tmp_path)
    rw.sweep_input(tmp_path, require_all=False)
    old = (tmp_path / "sweep" / "corpus-old.md").read_text()
    assert len(re.findall(r"^# #\d+ ", old, re.M)) == len(rw.backup())
    new = (tmp_path / "sweep" / "corpus-new.md").read_text()
    assert "# 6-s1 · new → #6" in new
    assert "Pin the toolbar above the keyboard" in new
    assert "# 13 · close-done" in new and "done in code" in new
    assert "# 5 · merge-into → #4" in new
    assert "floating toolbar by hand" in new


def test_sweep_input_refuses_undecided_issues(tmp_path):
    sweep_run(tmp_path)
    with pytest.raises(SystemExit, match="without a decided row"):
        rw.sweep_input(tmp_path)


def test_sweep_status_lists_unchecked_and_findings(tmp_path):
    sweep_run(tmp_path)
    rw.sweep_input(tmp_path, require_all=False)
    loss = tmp_path / "sweep" / "loss"
    loss.mkdir()
    (loss / "3.md").write_text("LOSS: none\nADDED: none\n")
    (loss / "6.md").write_text("LOSS: 2\nADDED: none\n")
    new = tmp_path / "sweep" / "loss-new"
    new.mkdir()
    (new / "4.md").write_text("LOSS: none\nADDED: 1\n")
    found = rw.sweep_status(tmp_path)
    assert found["old: loss"] == [6]
    assert found["old: unchecked"] == [4, 5]
    assert found["new: added"] == ["4"]
    assert found["new: unchecked"] == ["3", "6", "6-s1"]


# --- complete test: every statement of the backup ------------------


def test_split_units_one_per_bullet_line_and_sentence():
    text = ("## Problem\n"
            "First sentence. Second one! Third?\n"
            "- bullet one. Then more\n"
            "- bullet two\n"
            "\n"
            "1. numbered\n"
            "| a | b |\n")
    assert rw.split_units(text) == [
        ("Problem", "First sentence."), ("Problem", "Second one!"),
        ("Problem", "Third?"), ("Problem", "bullet one."),
        ("Problem", "Then more"), ("Problem", "bullet two"),
        ("Problem", "numbered"), ("Problem", "| a | b |")]


def test_split_units_keeps_abbreviations_and_versions_whole():
    text = "Use z.B. a timer. Needs v1.2 e.g. here. Done."
    assert [t for _, t in rw.split_units(text)] == [
        "Use z.B. a timer.", "Needs v1.2 e.g. here.", "Done."]


def test_atoms_of_numbers_title_body_and_comments():
    issue = rw.backup()[6]
    atoms = rw.atoms_of(issue)
    ids = [a[0] for a in atoms]
    assert ids[0] == "T" and atoms[0][2] == issue.title
    assert "B1" in ids and "C1.1" in ids
    assert f"C{len(issue.comments)}.1" in ids
    assert len(ids) == len(set(ids))


def test_atoms_writes_one_file_per_open_issue(tmp_path):
    rw.atoms(tmp_path)
    folder = tmp_path / "sweep" / "atoms"
    opened = sorted(n for n, i in rw.backup().items()
                    if i.state == "OPEN")
    assert sorted(int(p.stem) for p in folder.glob("*.md")) == opened
    text = (folder / "6.md").read_text()
    assert "T | " in text and "B1 | " in text and "C1.1 | " in text


def test_split_units_treats_a_label_line_as_context():
    text = "**Steps to reproduce:**\n1. Open it\nProblem:\nIt breaks."
    assert rw.split_units(text) == [
        ("Steps to reproduce", "Open it"), ("Problem", "It breaks.")]


QUOTE = "A search for a word with an umlaut finds no notes."


def write_verdicts(run_dir, overrides=None, folder="verdicts"):
    """'excluded history' for every unit of every decided issue, except
    the lines given as {(issue, unit): line}."""
    overrides = overrides or {}
    out = run_dir / "sweep" / folder
    out.mkdir(parents=True, exist_ok=True)
    for n in rw.sweep_carriers(run_dir):
        lines = [overrides.get((n, uid), f"{uid} | excluded history")
                 for uid, _, _ in rw.atoms_of(rw.backup()[n])]
        (out / f"{n}.md").write_text("\n".join(lines) + "\n")


def status_with(tmp_path, overrides):
    """atoms_status of the sweep run with the given verdict lines."""
    sweep_run(tmp_path)
    write_verdicts(tmp_path, overrides)
    return rw.atoms_status(tmp_path)


def test_atoms_status_everything_unchecked_without_verdicts(tmp_path):
    sweep_run(tmp_path)
    found = rw.atoms_status(tmp_path)
    assert "3:T" in found["unchecked"] and "13:T" in found["unchecked"]
    assert found["invalid"] == [] and found["missing"] == []


def test_atoms_status_clean_when_every_unit_has_a_valid_verdict(tmp_path):
    found = status_with(tmp_path, {})
    assert found == {"unchecked": [], "invalid": [], "missing": []}


def test_atoms_status_a_unit_with_two_verdicts_is_invalid(tmp_path):
    sweep_run(tmp_path)
    write_verdicts(tmp_path)
    path = tmp_path / "sweep" / "verdicts" / "3.md"
    path.write_text(path.read_text() + "T | missing\n")
    found = rw.atoms_status(tmp_path)
    assert any(s.startswith("3:T") and "twice" in s
               for s in found["invalid"])


def test_atoms_status_an_unknown_unit_or_line_is_invalid(tmp_path):
    sweep_run(tmp_path)
    write_verdicts(tmp_path)
    path = tmp_path / "sweep" / "verdicts" / "3.md"
    path.write_text(path.read_text()
                    + "B999 | missing\nnonsense without a bar\n")
    found = rw.atoms_status(tmp_path)
    assert any(s.startswith("3:B999") and "no such unit" in s
               for s in found["invalid"])
    assert any("malformed" in s for s in found["invalid"])


def test_atoms_status_carried_needs_a_carrier_and_a_literal_quote(
        tmp_path):
    ok = {(3, "T"): f'T | carried 3 | "{QUOTE}"'}
    assert status_with(tmp_path, ok)["invalid"] == []
    bad = {
        (3, "T"): 'T | carried 3 | "this text is nowhere in the draft"',
        (3, "B1"): f'B1 | carried 4 | "{QUOTE}"',
        (3, "B2"): f'B2 | carried 999 | "{QUOTE}"',
        (3, "B3"): 'B3 | carried 3 | "A search"',
    }
    reasons = {s.split(": ", 1)[0]: s for s in
               status_with(tmp_path / "again", bad)["invalid"]}
    assert "not found" in reasons["3:T"]
    assert "not a carrier" in reasons["3:B1"]
    assert "no such text" in reasons["3:B2"]
    assert "too short" in reasons["3:B3"]


def test_atoms_status_quote_match_ignores_case_and_spacing(tmp_path):
    loose = {(3, "T"): 'T | carried 3 | "a  SEARCH for a word with an '
             'umlaut finds no notes"'}
    assert status_with(tmp_path, loose)["invalid"] == []


def test_atoms_status_moved_needs_a_key_outside_the_carriers(tmp_path):
    ok = {(3, "T"): f'T | moved 4 | "{QUOTE}"'}
    assert status_with(tmp_path, ok)["invalid"] == []
    bad = {(3, "T"): f'T | moved 3 | "{QUOTE}"'}
    found = status_with(tmp_path / "again", bad)["invalid"]
    assert any("use carried" in s for s in found)


def test_atoms_status_closed_needs_a_closing_row_and_its_reason(
        tmp_path):
    ok = {(13, "T"): 'T | closed 13 | "done in code"'}
    assert status_with(tmp_path, ok)["invalid"] == []
    bad = {(3, "T"): f'T | closed 4 | "{QUOTE}"'}
    found = status_with(tmp_path / "again", bad)["invalid"]
    assert any("not a closing row" in s for s in found)


def test_atoms_status_ideas_comment_is_a_quotable_place(tmp_path):
    ok = {(3, "T"): 'T | moved ideas-6 | "floating toolbar by hand"'}
    assert status_with(tmp_path, ok)["invalid"] == []


def test_atoms_status_excluded_class_must_be_on_the_list(tmp_path):
    bad = {(3, "T"): "T | excluded because I said so",
           (3, "B1"): "B1 | excluded replaced by a later statement"}
    found = status_with(tmp_path, bad)["invalid"]
    assert len(found) == 1 and found[0].startswith("3:T")
    assert "unknown class" in found[0]


def test_atoms_status_missing_is_listed_with_its_note(tmp_path):
    found = status_with(tmp_path, {(3, "B1"): "B1 | missing | the limit"})
    assert found["missing"] == ["3:B1"]
    assert found["invalid"] == [] and found["unchecked"] == []


def second_pass(tmp_path, first, second):
    """A decided run with two complete passes; every unit reads
    'excluded history' except the lines given per pass."""
    sweep_run(tmp_path)
    write_verdicts(tmp_path, first)
    write_verdicts(tmp_path, second, folder="verdicts-2")


def test_atoms_compare_lists_units_where_the_passes_differ(tmp_path):
    second_pass(tmp_path, {(3, "B1"): "B1 | excluded pointer"},
                {(3, "B1"): "B1 | excluded pointer",
                 (3, "B2"): "B2 | missing"})
    assert rw.atoms_compare(tmp_path) == [
        "3:B2: first pass excluded history, second pass missing"]


def test_atoms_compare_agreeing_exclusions_may_name_other_classes(
        tmp_path):
    second_pass(tmp_path, {(3, "B1"): "B1 | excluded pointer"},
                {(3, "B1"): "B1 | excluded history"})
    assert rw.atoms_compare(tmp_path) == []


def test_atoms_compare_a_carried_quote_both_passes_find_agrees(
        tmp_path):
    one = {(3, "T"): f'T | carried 3 | "{QUOTE}"'}
    two = {(3, "T"): 'T | carried 3 | "for a word with an umlaut finds"'}
    second_pass(tmp_path, one, two)
    assert rw.atoms_compare(tmp_path) == []


def test_atoms_compare_carried_in_two_places_is_disputed(tmp_path):
    one = {(3, "T"): f'T | carried 3 | "{QUOTE}"'}
    far = "Every note that contains the searched word is found"
    second_pass(tmp_path, one, {(3, "T"): f'T | carried 3 | "{far}"'})
    assert rw.atoms_compare(tmp_path) == [
        "3:T: both kept, but at different places "
        "(first pass 3, second pass 3)"]
    other = {(3, "T"): f'T | moved 4 | "{QUOTE}"'}
    second_pass(tmp_path / "again", one, other)
    assert rw.atoms_compare(tmp_path / "again") == [
        "3:T: both kept, but in different texts "
        "(first pass 3, second pass 4)"]


def test_atoms_compare_leaves_a_unit_without_second_verdict_to_status(
        tmp_path):
    sweep_run(tmp_path)
    write_verdicts(tmp_path)
    assert rw.atoms_compare(tmp_path) == []
    assert rw.atoms_status(tmp_path, "verdicts-2")["unchecked"] != []


def test_split_units_joins_hard_wrapped_lines():
    text = ("A fact is lost when\nthe run rejects it. Next one.\n"
            "The\nrest follows.\n- item without end\n- item two\n")
    assert [t for _, t in rw.split_units(text)] == [
        "A fact is lost when the run rejects it.", "Next one.",
        "The rest follows.", "item without end", "item two"]


def test_split_units_does_not_split_after_an_initial():
    text = "Use it (z. B. a timer) now. Plan B. Next"
    assert [t for _, t in rw.split_units(text)] == [
        "Use it (z. B. a timer) now.", "Plan B. Next"]


def test_atoms_prompts_cover_every_issue_once_per_pass(tmp_path):
    import re
    sweep_run(tmp_path)
    rw.atoms_prompts(tmp_path, per_slice=15)
    folder = tmp_path / "sweep" / "prompts-atoms"
    for which, out in ((1, "verdicts"), (2, "verdicts-2")):
        files = sorted(folder.glob(f"pass{which}-S*.md"))
        assert len(files) > 1
        listed = []
        for f in files:
            text = f.read_text()
            assert f"{tmp_path}/sweep/{out}/" in text
            for placeholder in rw.PLACEHOLDERS:
                assert f"<{placeholder}>" not in text
            listed += re.findall(r"^- #(\d+) ", text, re.M)
        assert sorted(map(int, listed)) == sorted(
            rw.sweep_carriers(tmp_path))


def test_atoms_prompts_name_the_carriers_of_each_issue(tmp_path):
    sweep_run(tmp_path)
    rw.atoms_prompts(tmp_path, per_slice=10_000)
    text = (tmp_path / "sweep" / "prompts-atoms" / "pass1-S01.md"
            ).read_text()
    assert "- #6 " in text and "carried by: 6, 6-s1" in text
    assert "- #5 " in text and "merged into #4, carried by: 4" in text
    assert "- #13 " in text and "closed (close-done), no carrier" in text
    assert str(FIXTURES / "briefing.md") in text


def test_atoms_stale_lists_files_that_differ_from_the_backup(tmp_path):
    rw.atoms(tmp_path)
    assert rw.atoms_stale(tmp_path) == []
    (tmp_path / "sweep" / "atoms" / "6.md").write_text("old split\n")
    assert rw.atoms_stale(tmp_path) == [6]


def test_atoms_status_and_prompts_refuse_stale_atoms(tmp_path):
    sweep_run(tmp_path)
    rw.atoms(tmp_path)
    (tmp_path / "sweep" / "atoms" / "3.md").write_text("old split\n")
    with pytest.raises(SystemExit, match="stale atoms.*3"):
        rw.atoms_status(tmp_path)
    with pytest.raises(SystemExit, match="stale atoms.*3"):
        rw.atoms_prompts(tmp_path)


def test_atoms_prompts_only_the_given_issues_and_passes(tmp_path):
    import re
    sweep_run(tmp_path)
    rw.atoms_prompts(tmp_path, per_slice=10_000, only={3, 13},
                     passes=(1,))
    folder = tmp_path / "sweep" / "prompts-atoms"
    assert [p.name for p in folder.glob("*.md")] == ["pass1-S01.md"]
    text = (folder / "pass1-S01.md").read_text()
    assert re.findall(r"^- #(\d+) ", text, re.M) == ["3", "13"]


# --- config ---------------------------------------------------------


def test_configure_reads_the_fixture_settings():
    assert rw.REPO == FIXTURES and rw.BACKUP == FIXTURES / "backup.md"
    assert rw.REPO_SLUG == "acme/notes" and rw.IDEAS == 20
    assert rw.PROJECT == "Acme Notes"
    assert rw.MILESTONES["Stage 1"] == "Stage 1 — beta"


def test_config_defaults_are_the_default_format(tmp_path):
    path = tmp_path / "rewrite.json"
    path.write_text(json.dumps({"repo": "acme/notes",
                                "repo_root": str(FIXTURES),
                                "backup": "backup.md"}))
    rw.configure(path)
    assert rw.HEADINGS == ["## Now", "## Effect", "## Done when"]
    assert rw.MAX_TITLE == 72 and not rw.NO_GERMAN
    assert rw.CORE_LABELS == {"bug", "enhancement", "tech-debt"}
    assert rw.MILESTONES == {} and rw.IDEAS is None
    assert rw.PROJECT is None and rw.REVIEW_LANG == "en"
    assert "GitHub" in rw.ALLOWED_NAMES
    assert [r for r, _ in rw.TOKEN_RULES].count("path") == 3
    assert rw.CODE_SECTIONS == [] and rw.DECISION_SECTION == "## Done when"


@pytest.mark.parametrize("key", ["repo", "backup"])
def test_config_names_a_missing_key(tmp_path, key):
    cfg = {"repo": "acme/notes", "backup": "backup.md"}
    del cfg[key]
    path = tmp_path / "rewrite.json"
    path.write_text(json.dumps(cfg))
    with pytest.raises(SystemExit, match=f"missing key {key}"):
        rw.load_config(path)


def test_config_rejects_unknown_keys(tmp_path):
    with pytest.raises(SystemExit, match="unknown key 'ideas'"):
        rw.load_config(config_file(tmp_path, ideas=5))
    with pytest.raises(SystemExit, match="unknown key format.max_titel"):
        rw.load_config(config_file(tmp_path, format={"max_titel": 60}))
    with pytest.raises(SystemExit, match="token_rules: unknown"):
        rw.load_config(config_file(tmp_path, format={
            "token_rules": ["path", "emoji"]}))


def test_config_rejects_a_bad_repo_and_a_missing_file(tmp_path):
    with pytest.raises(SystemExit, match="owner/name"):
        rw.load_config(config_file(tmp_path, repo="notes"))
    with pytest.raises(SystemExit, match="not found"):
        rw.load_config(tmp_path / "nothing.json")


def test_config_format_drives_the_check(tmp_path):
    rw.configure(config_file(tmp_path, format={
        "max_title": 40, "token_rules": ["backtick"], "path_dirs": [],
        "no_german": False, "headings": ["## Now", "## Effect",
                                         "## Done when"]}))
    assert "title" in rules(rw.check_format(clean(title="x" * 41)))
    for snippet in ("see sync.py", "MAX_NOTES is 20", "like #5",
                    "die Box ist leer"):
        assert rw.check_format(with_body_line(snippet)) == []
    assert rules(rw.check_format(with_body_line("`x`"))) == {"backtick"}


def test_config_path_dirs_name_the_repo_folders(tmp_path):
    rw.configure(config_file(tmp_path, format={"path_dirs": ["src"]}))
    assert "path" in rules(rw.check_format(with_body_line("in src/sync")))
    assert rw.check_format(with_body_line("in app/services")) == []


def test_config_headings_and_core_labels(tmp_path):
    rw.configure(config_file(tmp_path, core_labels=["chore"], format={
        "headings": ["## Problem", "## Goal"],
        "decision_section": "## Goal"}))
    body = "## Problem\nSearch misses notes.\n\n## Goal\nIt finds them.\n"
    assert rw.check_format(clean(body=body, labels=["chore"])) == []
    assert "label" in rules(rw.check_format(clean(body=body)))


def test_no_ideas_issue_rejects_to_ideas(tmp_path, capsys):
    rw.configure(config_file(tmp_path, ideas_issue=None))
    text = rw.render_draft(draft("7", action="to-ideas", body="Voice.\n"))
    with pytest.raises(ValueError, match="Ideas issue"):
        rw.parse_draft(text, "7")
    drafts = tmp_path / "batches" / "B1" / "drafts"
    drafts.mkdir(parents=True)
    (drafts / "7.md").write_text(text)
    assert rw.check("B1", tmp_path) == 1
    assert "7: Action to-ideas needs an Ideas issue" in \
        capsys.readouterr().out


def test_no_milestones_rejects_a_milestone(tmp_path):
    rw.configure(config_file(tmp_path, milestones={}))
    with pytest.raises(ValueError, match="Milestone 'Stage 2' unknown"):
        rw.parse_draft(DRAFT, "6")
    text = DRAFT.replace("Milestone: Stage 2", "Milestone: –")
    assert rw.parse_draft(text, "6").milestone is None


def test_no_project_creates_without_project(tmp_path):
    rw.configure(config_file(tmp_path, project=None))
    d = draft("6-s1", action="new", target=6, labels=["enhancement"])
    (create, _), = rw.commands_for(d, None, rw.node_id, IDEAS)
    assert "--project" not in create


# --- fetching from GitHub -------------------------------------------


def test_fetch_live_asks_for_the_configured_repo(monkeypatch):
    calls = []
    issue = {
        "id": "I_6", "number": 6, "title": "t", "body": "b",
        "state": "OPEN", "stateReason": None,
        "labels": {"nodes": [{"name": "bug"}]}, "milestone": None,
        "duplicateOf": None, "parent": {"number": 8},
        "subIssues": {"nodes": []}, "blockedBy": {"nodes": []},
        "blocking": {"nodes": [{"number": 4}]},
        "relatesTo": {"nodes": []},
        "comments": {"nodes": [{"id": "C1", "createdAt": "x", "body": "c",
                                "author": None}]},
    }

    def run(argv, stdin=None):
        calls.append(argv)
        return json.dumps({"data": {"repository": {"issue": issue}}})

    monkeypatch.setattr(rw, "run", run)
    live = rw.fetch_live(6)
    assert "owner=acme" in calls[0] and "name=notes" in calls[0]
    assert "n=6" in calls[0]
    assert (live.parent, live.blocking, live.labels) == (8, [4], ["bug"])
    assert live.comments[0].author == rw.GHOST


def node_of(block_issue, block):
    """A GraphQL issue node with the content of one backup block."""
    closed = re.search(r"Closed: (\S+)", rw.meta(block, "Created"))
    state = rw.meta(block, "State")
    reason = re.search(r"\((\w+)\)", state)

    def conn(values):
        return {"nodes": [{"number": n} for n in values]}

    i = block_issue
    return {
        "number": i.number, "title": i.title, "body": i.body,
        "state": i.state, "stateReason": reason and reason.group(1),
        "url": rw.meta(block, "URL"),
        "createdAt": rw.meta(block, "Created").split(" ")[0],
        "closedAt": closed and closed.group(1),
        "author": {"login": rw.meta(block, "Author")},
        "labels": {"nodes": [{"name": x} for x in i.labels]},
        "parent": {"number": i.parent} if i.parent else None,
        "subIssues": conn(i.sub_issues), "blockedBy": conn(i.blocked_by),
        "blocking": conn(i.blocking), "relatesTo": conn(i.relates_to),
        "comments": {
            "pageInfo": {"hasNextPage": False, "endCursor": None},
            "nodes": [{"createdAt": c.created, "body": c.body,
                       "author": {"login": c.author}}
                      for c in i.comments]},
    }



def fixture_nodes():
    """Every issue of the fixture backup as a GraphQL node."""
    text = (FIXTURES / "backup.md").read_text()
    blocks = re.split(r"\n---\n\n(?=## #\d+ )", text)[1:]
    return [node_of(rw.parse_issue(b), b) for b in blocks]


def fake_issue_pages(monkeypatch, nodes, page_size=10, extra=None):
    """gh replaced by a GitHub that serves nodes in pages.

    extra: comment nodes the first page of issue 2 lacks; they come
    from a second comments query.
    """
    calls = []

    def run(argv, stdin=None):
        calls.append(argv)
        query = next(a for a in argv if a.startswith("query="))
        cursor = next((a[7:] for a in argv if a.startswith("cursor=")),
                      None)
        if "issue(number: $n)" in query:
            assert cursor == "c2"
            return json.dumps({"data": {"repository": {"issue": {
                "comments": {"pageInfo": {"hasNextPage": False,
                                          "endCursor": None},
                             "nodes": extra}}}}})
        start = int(cursor or 0)
        page = json.loads(json.dumps(nodes[start:start + page_size]))
        for node in page:
            if extra and node["number"] == 2:
                node["comments"]["pageInfo"] = {"hasNextPage": True,
                                                "endCursor": "c2"}
        more = start + page_size < len(nodes)
        return json.dumps({"data": {"repository": {"issues": {
            "pageInfo": {"hasNextPage": more,
                         "endCursor": str(start + page_size)},
            "nodes": page}}}})

    monkeypatch.setattr(rw, "run", run)
    return calls


def test_render_backup_reproduces_the_backup_format():
    text = (FIXTURES / "backup.md").read_text()
    assert rw.render_backup("acme/notes", "2025-03-01",
                            fixture_nodes()) == text


def test_backup_writes_every_issue_and_the_checksum(tmp_path,
                                                    monkeypatch, capsys):
    import hashlib
    nodes = fixture_nodes()
    extra = nodes[1]["comments"]["nodes"][1:]
    nodes[1]["comments"]["nodes"] = nodes[1]["comments"]["nodes"][:1]
    nodes[2]["body"] = nodes[2]["body"].replace("\n", "\r\n")
    nodes[3]["comments"]["nodes"][0]["author"] = None
    calls = fake_issue_pages(monkeypatch, nodes[::-1], extra=extra)
    path = rw.take_backup(tmp_path / "docs" / "backup.md", tmp_path)
    assert len([c for c in calls if "cursor=10" in c]) == 1
    text = path.read_text()
    assert text.startswith("# Issue backup acme/notes — ")
    assert b"\r" not in path.read_bytes() and "Issues: 14\n" in text
    issues = rw.parse_backup(path)
    expected = rw.parse_backup(FIXTURES / "backup.md")
    assert sorted(issues) == sorted(expected)
    assert [c.body for c in issues[2].comments] == [
        c.body for c in expected[2].comments]
    assert issues[4].comments[0].author == rw.GHOST
    expected[4].comments[0].author = rw.GHOST
    assert issues == expected
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert (tmp_path / "backup.sha256").read_text() == \
        f"{digest}  docs/backup.md\n"


def test_backup_never_overwrites_a_backup(tmp_path, monkeypatch):
    calls = fake_issue_pages(monkeypatch, fixture_nodes())
    path = tmp_path / "backup.md"
    path.write_text("ground truth")
    with pytest.raises(SystemExit, match="never overwritten"):
        rw.take_backup(path, tmp_path)
    assert path.read_text() == "ground truth" and calls == []


def test_backup_verify_passes_on_an_unchanged_repo(monkeypatch, capsys):
    fake_issue_pages(monkeypatch, fixture_nodes())
    assert rw.verify_backup() == 0
    assert "backup-verify: 14 issues, 0 differences" in \
        capsys.readouterr().out


def test_backup_verify_reports_every_difference(monkeypatch, capsys):
    nodes = fixture_nodes()
    nodes[1]["body"] += "\n\nedited"
    nodes[5]["comments"]["nodes"].pop()
    nodes[6]["labels"]["nodes"] = []
    nodes[0]["state"] = "OPEN"
    nodes[9]["relatesTo"]["nodes"] = []
    nodes[2]["body"] = nodes[2]["body"].replace("\n", "\r\n") + "  "
    new = json.loads(json.dumps(nodes[-1]))
    new.update(number=15, title="Later issue")
    del nodes[12]
    fake_issue_pages(monkeypatch, nodes + [new])
    assert rw.verify_backup() == 1
    out = capsys.readouterr().out
    assert "#2: body differs" in out
    assert "#6: comments differ (3 in the backup, 2 live)" in out
    assert "#7: labels" in out and "#1: state CLOSED, live OPEN" in out
    assert "#10: relates_to [11], live []" in out
    assert "#13: not on GitHub" in out and "#15: not in the backup" in out
    assert "#3:" not in out
    assert "7 differences" in out


# --- prompts --------------------------------------------------------


def test_prompt_fills_the_draft_template(tmp_path):
    (tmp_path / "batches" / "B1" / "originals").mkdir(parents=True)
    path = rw.write_prompt("draft", "B1", tmp_path)
    assert path == tmp_path / "batches" / "B1" / "draft-prompt.md"
    text = path.read_text()
    for placeholder in rw.PLACEHOLDERS:
        assert f"<{placeholder}>" not in text
    assert f"{tmp_path}/batches/B1/drafts/" in text
    assert "-R acme/notes" in text and str(FIXTURES / "briefing.md") in text
    assert "rw.py check B1" in text and "`Stage 1` (Stage 1 — beta)" in text
    assert "at most 72 characters" in text and "`to-ideas`" in text
    assert text.startswith("**HARD RULES — READ FIRST.**")
    assert "**HARD RULES — AGAIN.**" in text


def test_prompt_fills_the_loss_template(tmp_path):
    (tmp_path / "batches" / "B1" / "loss-input").mkdir(parents=True)
    text = rw.write_prompt("loss", "B1", tmp_path).read_text()
    assert f"{tmp_path}/batches/B1/loss-input/" in text
    assert f"{tmp_path}/batches/B1/loss/<key>.md" in text
    assert "<in>" not in text and "<out>" not in text


def test_prompt_needs_its_input_and_a_briefing(tmp_path):
    with pytest.raises(SystemExit, match="run extract B1 first"):
        rw.write_prompt("draft", "B1", tmp_path)
    with pytest.raises(SystemExit, match="run lossinput B1 first"):
        rw.write_prompt("loss", "B1", tmp_path)
    (tmp_path / "batches" / "B1" / "originals").mkdir(parents=True)
    rw.configure(config_file(tmp_path, briefing=None))
    with pytest.raises(SystemExit, match="briefing is not set"):
        rw.write_prompt("draft", "B1", tmp_path)
    rw.configure(config_file(tmp_path, briefing="nothing.md"))
    with pytest.raises(SystemExit, match="does not exist"):
        rw.write_prompt("draft", "B1", tmp_path)


def test_prompt_without_ideas_issue_or_milestones(tmp_path):
    rw.configure(config_file(tmp_path, ideas_issue=None, milestones={}))
    (tmp_path / "batches" / "B1" / "originals").mkdir(parents=True)
    text = rw.write_prompt("draft", "B1", tmp_path).read_text()
    assert "none, always `Milestone: –`" in text
    assert "no Ideas issue, so `to-ideas` is refused" in text


def test_fill_refuses_a_placeholder_left_open():
    with pytest.raises(SystemExit, match="<slice>"):
        rw.fill("slice <slice>, issue <N>", {"b": "B1"}, "x.md")
    assert rw.fill("<b> <N>", {"b": "B1"}, "x.md") == "B1 <N>"


def test_templates_hold_no_absolute_paths():
    for path in rw.PROMPTS.glob("*.md"):
        assert not re.search(r"(?<![\w<])/(?:Users|home)/",
                             path.read_text()), path.name


def test_sweep_prompts_one_slice_per_original_batch(tmp_path):
    sweep_run(tmp_path)
    (tmp_path / "batches" / "B1" / "originals").mkdir()
    (tmp_path / "batches" / "B1" / "originals" / "3.md").write_text("x")
    rw.sweep_input(tmp_path, require_all=False)
    assert rw.sweep_slices(tmp_path) == {
        "pilot": ([6], ["6", "6-s1"]),
        "B1": ([3, 4, 5], ["3", "4"]),
    }
    made = rw.sweep_prompts(tmp_path)
    assert sorted(p.name for p in made) == ["B1.md", "pilot.md"]
    text = (tmp_path / "sweep" / "prompts" / "B1.md").read_text()
    assert "Your slice: **B1**." in text
    assert "Old issues: 3, 4, 5\nNew keys: 3, 4\n" in text
    assert f"`{tmp_path}/sweep/`" in text
    for placeholder in rw.PLACEHOLDERS:
        assert f"<{placeholder}>" not in text


def test_sweep_prompts_rerun_slice(tmp_path):
    sweep_run(tmp_path)
    rw.sweep_input(tmp_path, require_all=False)
    rw.sweep_prompts(tmp_path)
    made = rw.sweep_prompts(tmp_path, only={6}, name="fix")
    assert [p.name for p in made] == ["fix.md"]
    text = made[0].read_text()
    assert "Old issues: 6\nNew keys: 6, 6-s1\n" in text
    assert (tmp_path / "sweep" / "prompts" / "pilot.md").exists()
    with pytest.raises(SystemExit, match="no sweep input"):
        rw.sweep_prompts(tmp_path, only={14})


def test_sweep_prompts_need_the_sweep_input(tmp_path):
    with pytest.raises(SystemExit, match="run sweep-input first"):
        rw.sweep_prompts(tmp_path)


# --- review page ----------------------------------------------------


def review_run(tmp_path):
    """A batch with a flagged merge target, a merge and a close row."""
    make_batch(tmp_path, "B1", [
        (draft("3"), "batch"),
        (draft("4", flag="verify: export size"), "yes"),
        (draft("5", action="merge-into", target=4, body="",
               reason="same as the export bug"), "yes"),
        (draft("13", action="close-done", body="", reason="limit shown"),
         "yes"),
    ])
    loss = tmp_path / "batches" / "B1" / "loss"
    loss.mkdir()
    (loss / "4.md").write_text(
        "LOSS: 1\nADDED: none\n- missing: \"large images\" — dropped\n"
        "- trace: \"Every note\" ← \"Expected\"\n")


def test_review_shows_original_next_to_new_flagged_first(tmp_path):
    review_run(tmp_path)
    page = rw.review(["B1"], tmp_path).read_text()
    assert "<title>Issue rewrite comparison</title>" in page
    assert "Original and new version" in page
    assert page.index('id="i4"') < page.index('id="i3"')
    assert "# #5 " not in page and "#5 Images are missing" in page
    assert "Dropped:" in page and "Sources of the “Done when” lines (1)" \
        in page
    assert "not checked" in page
    assert "Closing comment: “Closed: limit shown”" in page
    assert "4 drafts, 3 flagged (shown first)." in page
    assert '<span class="chip">close: done</span>' in page


def test_review_cli_writes_the_page_in_german(tmp_path, monkeypatch,
                                              capsys):
    review_run(tmp_path)
    cfg = config_file(tmp_path, review={"lang": "de",
                                        "title": "Umbau acme/notes"})
    monkeypatch.setattr(rw, "CONFIG", cfg)
    monkeypatch.setattr(rw, "RUN", tmp_path)
    assert rw.main(["review", "B1", "--only", "3,13"]) == 0
    out = capsys.readouterr().out
    assert out.strip() == str(tmp_path / "review.html")
    page = (tmp_path / "review.html").read_text()
    assert "<title>Umbau acme/notes</title>" in page
    assert "Original und neue Fassung" in page and "Prüfung" in page
    assert "nicht geprüft" in page and "schließen: erledigt" in page
    assert "worauf jede „Fertig wenn“-Zeile im Original beruht" in page
    assert 'id="i3"' in page and 'id="i4"' not in page
    assert "Kommentar beim Schließen: „Closed: limit shown“" in page


# --- other formats: code sections, fences, decision section --------

FORMATTED = {"headings": ["## Problem", "## Proposal",
                          "## Acceptance criteria"],
             "code_sections": ["## Proposal"],
             "decision_section": "## Acceptance criteria",
             "path_dirs": ["app"],
             "no_german": True}
PROPOSAL = """## Problem
A search for a word with an umlaut finds no notes.

## Proposal
Normalise the query in store.search() under app/search, as `MAX_NOTES`
does:

```python
# keep umlauts
query = normalize("NFC", query)
```

## Acceptance criteria
- Every note that contains the searched word is found
"""


def proposal(tmp_path, body=PROPOSAL):
    """The clean draft with body, on a format with a code section."""
    rw.configure(config_file(tmp_path, format=FORMATTED))
    return clean(body=body)


def test_code_section_may_name_files_and_code(tmp_path):
    assert rw.check_format(proposal(tmp_path)) == []


@pytest.mark.parametrize("snippet,rule", [
    ("like #5", "issue-ref"), ("since 2025-01-02", "date"),
    ("see the plan", "pointer"), ("die Box ist leer", "german"),
])
def test_code_section_keeps_the_other_rules(tmp_path, snippet, rule):
    body = PROPOSAL.replace("does:", f"does, {snippet}:")
    errors = rw.check_format(proposal(tmp_path, body))
    assert rules(errors) == {rule}
    if rule != "german":
        assert errors[0].endswith(" in ## Proposal")


def test_other_sections_and_the_title_stay_strict(tmp_path):
    body = PROPOSAL.replace("finds no notes.", "finds no notes in sync.py.")
    assert rw.check_format(proposal(tmp_path, body)) == [
        "path: ['sync.py'] in ## Problem",
        "identifier: ['sync.py'] in ## Problem"]
    body = PROPOSAL.replace("is found", "is found by `search`")
    assert rw.check_format(proposal(tmp_path, body)) == [
        "backtick: ['`'] in ## Acceptance criteria"]
    body = "Seen in sync.py\n\n" + PROPOSAL
    assert rw.check_format(proposal(tmp_path, body)) == [
        "path: ['sync.py'] before the first heading",
        "identifier: ['sync.py'] before the first heading"]
    d = proposal(tmp_path)
    d.title = "Fix store.search() for umlauts"
    assert rules(rw.check_format(d)) == {"identifier"}


def test_default_format_reports_token_errors_for_the_whole_body():
    errors = rw.check_format(with_body_line("see sync.py in app/x"))
    assert errors == ["path: ['sync.py']", "path: ['app/']",
                      "identifier: ['sync.py']"]


def test_config_code_sections_must_be_headings(tmp_path):
    with pytest.raises(SystemExit, match="code_sections: '## Proposal' "
                                         "is not one of format.headings"):
        rw.load_config(config_file(tmp_path, format={
            "code_sections": ["## Proposal"]}))


def test_config_decision_section_must_be_a_heading(tmp_path):
    with pytest.raises(SystemExit, match="decision_section: '## Goal' "
                                         "is not one of format.headings"):
        rw.load_config(config_file(tmp_path, format={
            "decision_section": "## Goal"}))


@pytest.mark.parametrize("block", [
    "```\n# a comment\n```", "~~~\n# a comment\n~~~",
    "```python\n# a comment\n```", "````\n```\n# a comment\n````",
    "```\n~~~\n# a comment\n```", "```\n```text\n# a comment\n```",
])
def test_hash_line_in_a_fence_is_not_a_heading(block):
    assert "headings" not in rules(rw.check_format(with_body_line(block)))


def test_tilde_fence_in_the_default_format_passes():
    assert rw.check_format(with_body_line("~~~\n# a comment\n~~~")) == []


def test_an_unclosed_fence_hides_the_headings_after_it():
    errors = rw.check_format(with_body_line("~~~\n# a comment"))
    assert errors == [f"headings: ['## Now'] instead of {rw.HEADINGS}"]


def test_split_sections_keeps_fenced_hash_lines_in_their_section():
    body = "intro\n## Now\nx\n```\n## not\n```\n## Effect\ny"
    assert rw.split_sections(body) == [
        ("", "intro"), ("## Now", "## Now\nx\n```\n## not\n```"),
        ("## Effect", "## Effect\ny")]


def test_prompts_name_the_decision_section(tmp_path):
    (tmp_path / "batches" / "B1" / "loss-input").mkdir(parents=True)
    loss = rw.write_prompt("loss", "B1", tmp_path).read_text()
    assert "For each line under `## Done when`" in loss
    rw.configure(config_file(tmp_path, format=FORMATTED))
    loss = rw.write_prompt("loss", "B1", tmp_path).read_text()
    sweep_run(tmp_path)
    rw.sweep_input(tmp_path, require_all=False)
    sweep, = rw.sweep_prompts(tmp_path, only={3}, name="fix")
    for text in (loss, sweep.read_text()):
        assert "line under `## Acceptance criteria`" in text
        assert "Done when" not in text and "Done-when" not in text


def test_review_names_the_decision_section(tmp_path):
    review_run(tmp_path)
    rw.configure(config_file(tmp_path, format=FORMATTED))
    page = rw.review(["B1"], tmp_path).read_text()
    assert "Sources of the “Acceptance criteria” lines (1)" in page
    assert "what each “Acceptance criteria” line rests on" in page
    rw.configure(config_file(tmp_path, format=FORMATTED,
                             review={"lang": "de"}))
    page = rw.review(["B1"], tmp_path).read_text()
    assert "Quellen der „Acceptance criteria“-Zeilen (1)" in page
    assert "worauf jede „Acceptance criteria“-Zeile" in page
    # the drafts' bodies still hold "## Done when"; the page text not
    assert "“Done when”" not in page and "Fertig wenn" not in page


# --- scaffold -------------------------------------------------------


@pytest.fixture
def init_run():
    """init_run.py; skipped in a run folder, which has no scaffold."""
    return pytest.importorskip("init_run")


def test_init_run_scaffolds_a_run_folder(tmp_path, init_run, capsys):
    repo = tmp_path / "repo"
    for folder in (".git", "src", "docs"):
        (repo / folder).mkdir(parents=True)
    run = repo / "tools" / "rewrite"
    assert init_run.main([str(run), "--repo", "acme/notes", "--project",
                          "Acme Notes", "--ideas", "20", "--lang", "de",
                          "--milestone", "Stage 1=Stage 1 — beta",
                          "--backup", "docs/backup.md"]) == 0
    for name in ("rw.py", "test_rw.py", "fixtures/backup.md",
                 "fixtures/rewrite.json", "prompts/draft.md",
                 "prompts/loss.md", "prompts/sweep.md", "prompts/atoms.md"):
        assert (run / name).exists(), name
    assert (run / "batches").is_dir() and (run / "sweep").is_dir()
    cfg = rw.load_config(run / "rewrite.json")
    assert cfg["repo"] == "acme/notes" and cfg["repo_root"] == "../.."
    assert cfg["backup"] == "docs/backup.md"
    assert cfg["briefing"] == "tools/rewrite/briefing.md"
    assert (cfg["project"], cfg["ideas_issue"]) == ("Acme Notes", 20)
    assert cfg["milestones"] == {"Stage 1": "Stage 1 — beta"}
    assert cfg["review"]["lang"] == "de"
    assert cfg["format"]["path_dirs"] == ["docs", "src", "tools"]
    assert cfg["format"]["headings"] == rw.DEFAULTS["format"]["headings"]
    out = capsys.readouterr().out
    assert "briefing" in out and "backup-verify" in out
    with pytest.raises(SystemExit, match="rewrite.json exists"):
        init_run.main([str(run), "--repo", "acme/notes"])


def test_init_run_defaults(tmp_path, init_run):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    init_run.main([str(repo / "run"), "--repo", "acme/notes"])
    cfg = rw.load_config(repo / "run" / "rewrite.json")
    assert cfg["repo_root"] == ".." and cfg["project"] is None
    assert cfg["ideas_issue"] is None and cfg["milestones"] == {}
    assert cfg["backup"].startswith("docs/issues-backup-")
    assert cfg["review"]["lang"] == "en"


def test_init_run_refuses_outside_a_repo_and_a_bad_repo(tmp_path,
                                                        init_run):
    with pytest.raises(SystemExit, match="no git repository"):
        init_run.main([str(tmp_path / "run"), "--repo", "acme/notes"])
    with pytest.raises(SystemExit):
        init_run.main([str(tmp_path / "run"), "--repo", "notes"])
    assert not (tmp_path / "run").exists()


def test_init_run_copy_runs_its_own_tests(tmp_path, init_run):
    import subprocess
    import sys
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    run = tmp_path / "repo" / "run"
    init_run.main([str(run), "--repo", "acme/notes"])
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x",
                           "-p", "no:cacheprovider", str(run)],
                          cwd=run, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout[-2000:]
    assert "skipped" in done.stdout
