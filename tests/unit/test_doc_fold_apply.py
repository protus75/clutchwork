"""Owner decisions and isolated proposals with synthetic document inputs."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for doc fold and apply: unified-diff application, refusal placement, fold reply checks, isolated proposals, accept and reject with stale-hash refusal, stale derive rebuilds, and the `clutch doc fold/apply/derive --stale` CLI wiring.
# relates: [clutch/__main__.py, clutch/docs_agent/derive.py, clutch/docs_agent/docset.py, clutch/docs_agent/fold.py, clutch/driver.py]
# owner: engine
# verified: 613d0511
# hash: c438ed9fddd7639146c78f5bb29f85e5172a4ad7fb0fed30efdb14289531001f

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from clutch import __main__ as cli
from clutch.docs_agent import derive, docset, fold
from clutch.driver import Driver
from tests.unit.test_doc_derive import SOURCE, audit, case, draft
from tests.unit.test_doc_review_runner import driver_for

HEADER = "--- plan.md\n+++ plan.md\n"
PATCH = HEADER + "@@ -2 +2 @@\n-Keep this\n+New scope\n"
REPLY = json.dumps(dict(patch=PATCH, meaning_changes=["Scope"], summary="Changed"))
CUT = json.dumps(dict(refusals=["No export"], summary="Limit scope"))


def test_apply_unified_diff_clean_and_error_cases():
    multi = PATCH + "@@ -6 +6 @@\n-~~~\n+~~~~\n\\ No newline at end of file\n"
    # A replacement-only parser drops unchanged lines, later hunks or the EOF marker.
    assert [fold.apply_unified_diff(SOURCE, p) for p in (" ", PATCH, multi)] == [SOURCE, SOURCE.replace("Keep this", "New scope"), SOURCE.replace("Keep this", "New scope")[:-4] + "~~~~"]
    # Ignoring a context mismatch, malformed header, wrong offset or partial hunk loses edits silently.
    for patch in (HEADER + "@@ -2 +2 @@\n wrong\n", PATCH.replace("---", "--"), PATCH.replace("+2", "+9"), PATCH.replace("-2 ", "-2,2 ")):
        with pytest.raises(fold.DocFoldError):
            fold.apply_unified_diff(SOURCE, patch)


def test_ensure_refusals_in_markdown_appends_existing_or_creates_section():
    text = "~~~\n## Refusals\n~~~\n"
    existing = text + "## Explicit Refusals\n- A\n### Other\n"
    # A raw heading search finds fenced text, an EOF append crosses the next section, and exact matching duplicates bullets.
    assert [fold.ensure_refusals_in_markdown(t, ["a", "B", " b "]) for t in (text, existing + "## End\n")] == [text + "\n## Refusals\n\n- a\n- B\n", existing + "- B\n## End\n"]


def test_check_fold_reply_validates_patch_classification_and_not_applied():
    def codes(**kw):
        return [f.code for f in fold.check_fold_reply(fold.FoldReply(summary="Check", **kw), canonical_text=SOURCE)]

    # Syntax alone misses unclassified or unexplained changes. Requiring meaning unconditionally blocks style and scope.
    assert [codes(patch="bad"), codes(patch=PATCH), codes(), codes(patch=PATCH, style_changes=["shorter"]), codes(refusals=["No ads"]), codes(not_applied=[dict(item="A", reason="duplicate")])] == [
        ["doc_patch"],
        ["doc_change_classification"],
        ["doc_not_applied"],
        [],
        [],
        [],
    ]


@pytest.fixture
def book(case, tmp_path):
    blocks = "\n".join(f"<<clutch-data:begin {k}>>\n{{{{{k}}}}}\n<<clutch-data:end {k}>>" for k in ("mode", "inputs_manifest", "retry_findings"))
    (tmp_path / "doc/fold.md").write_text(
        f'---\nllm_surface: doc_fold\ntier: high\neffort: high\nversion: "1.0"\n---\n## Role\nRead\n## Task\nApply\n## Inputs\n{blocks}\n## Output format\nReply\n## On-failure\nRetry'
    )
    case(draft(slug="start"), audit())
    report = tmp_path / "reviews/scope.md"
    report.write_text("Refuse export")
    return SimpleNamespace(plan=tmp_path / "plan.md", derived=tmp_path / "spec.md", manifest=tmp_path / "docset.yaml", report=report)


def propose(book, *script, derived=False):
    root = book.plan.parent
    driver = driver_for(root, script)
    kwargs = dict(clock=driver.clock, specs_dir=root)
    coro = fold.fold_derived(driver, book.derived, base_text="prior\n", **kwargs) if derived else fold.apply_review_report(driver, book.report, **kwargs)
    return asyncio.run(coro), driver.llm.requests


def test_fold_derived_proposes_without_editing_canonical_and_refuses_non_diverged(book, tmp_path):
    # Accepting current files would dispatch a valid proposal here.
    with pytest.raises(fold.DocFoldError, match="diverged"):
        propose(book, REPLY, derived=True)
    before = book.manifest.read_bytes()
    book.derived.write_text("edited\n")
    record, calls = propose(book, json.dumps(dict(summary="bad", patch="bad")), REPLY, derived=True)
    # Bypassing review loses retry feedback. Staging the whole directory leaks the unrelated scope report.
    assert (len(calls), "doc_patch" in calls[-1].rendered, [(i.rel_path, i.content) for i in calls[-1].isolated_inputs]) == (
        2,
        True,
        [("plan.md", SOURCE.encode()), ("spec.md", b"edited\n"), ("derived.diff", b"--- spec.md\n+++ spec.md\n@@ -1 +1 @@\n-prior\n+edited\n")],
    )
    # Publishing immediately or omitting the proposal breaks owner review.
    assert (book.plan.read_bytes(), book.manifest.read_bytes(), json.loads((tmp_path / record.proposal_path).read_bytes()), "+New scope" in (tmp_path / record.patch_path).read_text()) == (
        SOURCE.encode(),
        before,
        record.model_dump(),
        True,
    )

    # Tracking a diverged file must not let reviews/ content reach the model or produce artifacts.
    manifest = docset.load_docset(book.manifest)
    manifest.derived[0].path = "reviews/scope.md"
    docset.write_docset(book.manifest, manifest)
    driver = driver_for(tmp_path, [REPLY])
    existing = set(book.report.parent.iterdir())
    with pytest.raises(fold.DocFoldError, match="reviews/"):
        asyncio.run(fold.fold_derived(driver, book.report, clock=driver.clock, specs_dir=tmp_path))
    assert (driver.llm.requests, set(book.report.parent.iterdir())) == ([], existing)


def test_apply_review_report_places_refusals_and_keeps_canonical_untouched(book, tmp_path):
    before = book.manifest.read_bytes()
    record, _ = propose(book, CUT)
    # Saving the raw empty patch drops the cut. Applying it directly changes the source.
    assert (book.plan.read_bytes(), book.manifest.read_bytes(), fold.apply_unified_diff(SOURCE, (tmp_path / record.patch_path).read_text())) == (
        SOURCE.encode(),
        before,
        SOURCE + "\n## Refusals\n\n- No export\n",
    )
    # Checking only the resolved name misses a conduct file linked to an ordinary report.
    conduct = tmp_path / "AGENTS.md"
    conduct.symlink_to(book.report)
    book.report = conduct
    with pytest.raises(fold.DocFoldError, match="conduct"):
        propose(book, CUT)
    # Checking only the supplied name misses an ordinary alias for a conduct file.
    conduct.unlink()
    conduct.write_text("private")
    alias = tmp_path / "report.md"
    alias.symlink_to(book.report)
    book.report = alias
    with pytest.raises(fold.DocFoldError, match="conduct"):
        propose(book, CUT)


def test_accept_and_reject_proposal_flow_and_stale_hash_refusal(book, tmp_path, monkeypatch):
    record, _ = propose(book, REPLY)
    path, patch = tmp_path / record.proposal_path, tmp_path / record.patch_path
    before = book.manifest.read_bytes()
    book.plan.write_text(SOURCE + "owner\n")
    # The patch still applies cleanly, so context validation alone cannot catch this.
    with pytest.raises(fold.DocFoldError, match="changed"):
        fold.accept_proposal(path)
    fold.reject_proposal(path)
    # Reject must clean both files without rolling back the owner's intervening change.
    assert (path.exists(), patch.exists(), book.plan.read_bytes(), book.manifest.read_bytes()) == (False, False, SOURCE.encode() + b"owner\n", before)
    book.plan.write_text(SOURCE)
    propose(book, REPLY)
    patch.write_text(PATCH.replace("New scope", "Edited in place"))
    fold.accept_proposal(path)
    # Reading only an explicit --patch would ignore edits to the saved patch.
    assert book.plan.read_text() == SOURCE.replace("Keep this", "Edited in place")
    book.plan.write_text(SOURCE)
    propose(book, REPLY)
    edited = tmp_path / "owner.patch"
    edited.write_text(PATCH.replace("New scope", "Owner"))
    writes = []
    atomic = fold.atomic_write

    def record_write(target, text):
        writes.append(target)
        atomic(target, text)

    monkeypatch.setattr(fold, "atomic_write", record_write)
    result = fold.accept_proposal(path, patch_path=edited)
    expected = SOURCE.replace("Keep this", "Owner")
    # Direct writes, applying the generated copy, stale provenance or deleting the external patch change this observation.
    assert (writes, book.plan.read_text(), docset.load_docset(book.manifest).canonical.sections, result.stale_derived, path.exists(), patch.exists(), edited.exists()) == (
        [book.plan],
        expected,
        docset.hash_markdown_sections(expected),
        ["spec.md"],
        False,
        False,
        True,
    )


def test_derive_stale_documents_rebuilds_stale_and_refuses_stale_diverged(book, case, tmp_path):
    case(draft(), audit(), out_path="keep.md")
    case(draft(slug="start"), audit(), out_path="another.md")
    manifest = docset.load_docset(book.manifest)
    manifest.derived[0].renders = [docset.DerivedRender(format="html", path="old.html")]
    docset.write_docset(book.manifest, manifest)
    driver = driver_for(tmp_path, [draft(slug="start"), audit(), draft(slug="start"), audit()])

    def run(**kw):
        return asyncio.run(derive.derive_stale_documents(driver, tmp_path, specs_dir=tmp_path, doc_specs_dir=tmp_path / "doc", clock=driver.clock, **kw))

    current = run()
    book.plan.write_text(SOURCE.replace("Keep", "Update"))
    (tmp_path / "another.md").write_text("edited")
    # A per-file preflight would already have derived spec.md before seeing another.md.
    with pytest.raises(derive.DocDeriveError, match="discard-edits"):
        run()
    assert (current.skipped_current, len(driver.llm.requests)) == (["spec.md", "keep.md", "another.md"], 0)
    rebuilt = run(discard_edits=True)
    # Sorting, rebuilding every file, dropping renders or leaving old hashes changes these lists.
    assert (
        [r.derived_path for r in rebuilt.rebuilt],
        rebuilt.skipped_current,
        docset.load_docset(book.manifest).derived[0].renders,
        [d["state"] for d in docset.docset_status(book.manifest)["derived"]],
    ) == (["spec.md", "another.md"], ["keep.md"], manifest.derived[0].renders, ["current"] * 3)


def test_cli_doc_fold_apply_and_derive_stale(book, tmp_path, monkeypatch, capsys):
    def run(args):
        rc = cli.main(["doc", *args.split()], cwd=tmp_path, env={})
        return rc, capsys.readouterr().out.strip()

    for flags in ("--stale --type spec", "--stale --audience user", "--stale --out x", "--type spec", "--audience user"):
        # Missing cross-option validation would reach the config loader.
        with monkeypatch.context() as m:
            m.setattr(cli, "load_config", lambda *a, **kw: pytest.fail("loaded config"))
            assert run("derive . " + flags)[0] == 2
    driver = driver_for(tmp_path, [REPLY, CUT])
    book.derived.write_text("edited")
    (tmp_path / "prior.md").write_text("old\n")
    with monkeypatch.context() as m:
        m.setattr(cli, "load_config", lambda *a, **kw: SimpleNamespace(state_dir=tmp_path))
        m.setattr(cli, "build_control", lambda checkout: SimpleNamespace(providers=SimpleNamespace(close=AsyncMock())))
        m.setattr(cli, "_preflighted_llm", AsyncMock())
        m.setattr(Driver, "from_config", lambda *a, **kw: driver)
        m.setattr(fold, "DEFAULT_DOC_SPECS_DIR", tmp_path / "doc")
        m.setattr(cli.Git, "rev_parse", AsyncMock(return_value="head"))
        stale = AsyncMock(return_value=derive.StaleDeriveResult(docset_dir="set", manifest_path="file", skipped_current=["keep.md"]))
        m.setattr(derive, "derive_stale_documents", stale)
        a, first = run("fold spec.md --base prior.md --json")
        b, second = run("apply reviews/scope.md --docset . --json")
        c, batch = run("derive . --stale --discard-edits --json")
        # Misrouting, losing the base file or failing to forward discard changes the requests or response.
        assert (
            a,
            b,
            c,
            json.loads(first)["kind"],
            json.loads(second)["kind"],
            b"-old" in driver.llm.requests[0].isolated_inputs[-1].content,
            json.loads(batch)["skipped_current"],
            stale.await_args.kwargs["discard_edits"],
        ) == (0, 0, 0, "fold", "apply", True, ["keep.md"], True)
    path = json.loads(first)["proposal_path"]
    (tmp_path / "edited.patch").write_text(PATCH.replace("New scope", "Chosen"))
    # Loading config for either decision fails here. Ignoring --patch applies the cut instead.
    rejected = run(f"apply {path} --reject")
    rc, accepted = run(f"apply {json.loads(second)['proposal_path']} --accept --patch edited.patch --json")
    assert (rejected, rc, json.loads(accepted)["stale_derived"], book.plan.read_text()) == ((0, f"doc apply: rejected {path}"), 0, ["spec.md"], SOURCE.replace("Keep this", "Chosen"))


@pytest.mark.parametrize(
    ("hunk", "message"),
    [
        ("@@ missing offsets @@\n", "hunk header"),
        ("@@ -1,0 +1,0 @@\n", "empty hunks"),
        ("@@ -1 +1 @@\n+# New\n # Start\n", "line counts"),
        ("@@ -2 +2 @@\n-Keep this\n+Joined\n\\ No newline at end of file\n", "final line"),
    ],
)
def test_malformed_hunks_cannot_silently_change_the_document(hunk, message):
    # A permissive parser could skip a malformed hunk, exceed its counts or join two lines.
    with pytest.raises(fold.DocFoldError, match=message):
        fold.apply_unified_diff(SOURCE, HEADER + hunk)


def test_refusals_at_unterminated_eof():
    text = "## Refusals list\r\n* No ads"
    # An unconditional append changes an existing refusal or joins a new bullet to it.
    assert fold.ensure_refusals_in_markdown(text, ["no ADS"]) == text
    assert fold.ensure_refusals_in_markdown(text, ["No export"]) == text + "\r\n- No export\r\n"


NO_HEADINGS = HEADER + "@@ -1,3 +1 @@\n-# Start\n Keep this\n-# End\n"


def test_model_and_owner_patches_must_retain_sections(book, tmp_path):
    # Checking headings only on the original accepts a classified deletion of every heading.
    reply = fold.FoldReply(patch=NO_HEADINGS, style_changes=["Flatten"], summary="Remove headings")
    assert [f.code for f in fold.check_fold_reply(reply, canonical_text=SOURCE)] == ["doc_sections"]
    record, _ = propose(book, REPLY)
    (tmp_path / record.patch_path).write_text(NO_HEADINGS)
    # Checking only the model reply would let the edited patch erase all section anchors.
    with pytest.raises(fold.DocFoldError, match="ATX heading"):
        fold.accept_proposal(tmp_path / record.proposal_path)


def test_proposal_regeneration_protects_owner_files(book, tmp_path):
    record, _ = propose(book, REPLY)
    path = tmp_path / record.proposal_path
    # Blind regeneration overwrites a pending decision or an orphaned owner patch.
    with pytest.raises(fold.DocFoldError, match="existing proposal"):
        propose(book, CUT)
    path.unlink()
    with pytest.raises(fold.DocFoldError, match="existing patch"):
        propose(book, CUT)


def test_proposal_cannot_redirect_cleanup_or_publication(book, tmp_path):
    record, _ = propose(book, REPLY)
    path = tmp_path / record.proposal_path
    # Trusting the JSON path would let rejection remove the original report.
    path.write_text(record.model_copy(update={"patch_path": "reviews/scope.md"}).model_dump_json())
    with pytest.raises(fold.DocFoldError, match="matching patch"):
        fold.reject_proposal(path)
    path.write_text(record.model_dump_json())
    manifest = docset.load_docset(book.manifest)
    manifest.canonical.path = "replacement.md"
    docset.write_docset(book.manifest, manifest)
    # The old canonical still matches the hash but no longer owns the sections.
    with pytest.raises(fold.DocFoldError, match="manifest's canonical"):
        fold.accept_proposal(path)


def test_report_proposal_refuses_symlinked_reviews(book, tmp_path):
    reviews = book.report.parent
    reviews.rename(tmp_path / "elsewhere")
    reviews.symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    # Valid input and a writable destination expose a missing output path check.
    with pytest.raises(fold.DocFoldError, match="symbolic links"):
        propose(book, REPLY)


def test_report_read_and_retry_errors_are_actionable(book):
    # Propagating an OS error or using the last failed reply bypasses the CLI refusal path.
    invalid = json.dumps(dict(patch="bad", summary="Invalid"))
    with pytest.raises(fold.DocFoldError, match="gate_failed"):
        propose(book, invalid, invalid, invalid)
    book.report.unlink()
    with pytest.raises(fold.DocFoldError, match="UTF-8 inputs"):
        propose(book, REPLY)
