import hashlib
import json
import subprocess

import pytest

from orchestration.render_git_pytest_evidence import (
    EvidenceError,
    verify_git,
    verify_pytest_json,
)


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "test@example.invalid")
    git(tmp_path, "config", "user.name", "Test")
    (tmp_path / "a.txt").write_text("a")
    git(tmp_path, "add", "a.txt")
    git(tmp_path, "commit", "-qm", "initial")
    return tmp_path


def test_git_clean_head(repo):
    assert verify_git(repo, git(repo, "rev-parse", "HEAD"))["verified"]


def test_git_dirty_denied(repo):
    (repo / "a.txt").write_text("changed")
    with pytest.raises(EvidenceError):
        verify_git(repo, git(repo, "rev-parse", "HEAD"))


def test_git_invalid_hash(repo):
    with pytest.raises(EvidenceError):
        verify_git(repo, "HEAD")


def test_git_not_head_denied(repo):
    old = git(repo, "rev-parse", "HEAD")
    (repo / "b.txt").write_text("b")
    git(repo, "add", "b.txt")
    git(repo, "commit", "-qm", "next")
    with pytest.raises(EvidenceError):
        verify_git(repo, old)


def report(tmp_path, summary=None):
    path = tmp_path / "pytest.json"
    path.write_text(
        json.dumps(
            {
                "commit": "abc",
                "summary": summary or {"passed": 10, "failed": 0, "error": 0},
            }
        )
    )
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def test_pytest_valid(tmp_path):
    p, h = report(tmp_path)
    assert verify_pytest_json(p, h, "abc")["verified"]


def test_pytest_tampered(tmp_path):
    p, h = report(tmp_path)
    p.write_text("{}")
    with pytest.raises(EvidenceError):
        verify_pytest_json(p, h, "abc")


def test_pytest_failure_denied(tmp_path):
    p, h = report(tmp_path, {"passed": 9, "failed": 1})
    with pytest.raises(EvidenceError):
        verify_pytest_json(p, h, "abc")


def test_pytest_commit_mismatch(tmp_path):
    p, h = report(tmp_path)
    with pytest.raises(EvidenceError):
        verify_pytest_json(p, h, "different")
