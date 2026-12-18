"""`./em.sh devrel` — il rilascio di sviluppo in un comando (18 dic 2026).

Sul modello di EMStudio (`do_devrel`). Qui si prova SOLO ciò che non scrive:
l'aiuto, il cartello, i rifiuti prima di scrivere e i primi due cancelli, in un
clone di un origin nudo in /tmp, così niente tocca questo checkout, la rete o
origin. I cancelli che chiedono la rete (PyPI, i tag di
origin) e quelli che lanciano la suite (pytest dentro pytest) si provano a mano
con `./em.sh devrel --dry-run`: il referto ne riporta l'uscita.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
EM = ROOT / "em.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None or shutil.which("bash") is None,
    reason="servono git e bash")


def run(*args, cwd=ROOT):
    # il Python di QUESTA prova (sul Mac il .venv, sulla CI quello di sistema)
    env = {**os.environ, "STRATIFIELD_PY": sys.executable, "GIT_TERMINAL_PROMPT": "0"}
    done = subprocess.run(["bash", str(pathlib.Path(cwd) / "em.sh"), *args], cwd=cwd,
                          capture_output=True, text=True, env=env, timeout=120)
    return done.returncode, done.stdout + done.stderr


def version_of(root) -> str:
    return re.search(r'^version = "([^"]+)"',
                     (pathlib.Path(root) / "pyproject.toml").read_text(encoding="utf-8"),
                     re.M).group(1)


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


@pytest.fixture
def clone(tmp_path):
    """Un origin NUDO in /tmp con il commit di questo checkout come `main`, e
    un clone di quello: main = origin/main, niente rete, e questo checkout non
    è toccato (si legge soltanto: `git push` VERSO /tmp). Funziona anche sulla
    CI, dove il checkout è superficiale e la testa può essere staccata."""
    if not (ROOT / ".git").exists():
        pytest.skip("non è un checkout git")
    origin = tmp_path / "origin.git"
    git("init", "-q", "--bare", str(origin))
    git("-C", str(origin), "config", "receive.shallowUpdate", "true")
    git("-C", str(ROOT), "push", "-q", str(origin), "HEAD:refs/heads/main")
    where = tmp_path / "clone"
    git("clone", "-q", "--branch", "main", str(origin), str(where))
    # lo stato COMMITTATO di em.sh può essere più vecchio di quello che si prova
    shutil.copy2(EM, where / "em.sh")
    git("-C", str(where), "update-index", "--assume-unchanged", "em.sh")
    git("-C", str(where), "config", "user.email", "prova@example.org")
    git("-C", str(where), "config", "user.name", "prova")
    return where


def tags(root):
    return subprocess.run(["git", "-C", str(root), "tag", "--list"], capture_output=True,
                          text=True, check=True).stdout


def test_the_long_help_names_the_six_gates_in_their_order():
    rc, out = run("help", "devrel")
    assert rc == 0
    order = ["working tree is clean", "main = origin/main", "on PyPI",
             "pytest is green", "0 wrong phrases", "tag does not exist"]
    at = [out.index(x) for x in order]
    assert at == sorted(at), out
    assert "--dry-run" in out and "--yes" in out and "never force" in out


def test_the_overview_lists_devrel():
    rc, out = run("help")
    assert rc == 0 and "devrel [<version>]" in out


def test_a_dirty_tracked_file_stops_at_gate_1_and_nothing_is_written(clone):
    before, tagged = version_of(clone), tags(clone)
    (clone / "README.md").write_text("cambiato\n", encoding="utf-8")
    rc, out = run("devrel", "--dry-run", cwd=clone)
    assert rc != 0
    assert "gate 1/6" in out and "README.md" in out
    assert "gate 2/6" not in out, "si ferma al PRIMO cancello che non passa"
    assert version_of(clone) == before and tags(clone) == tagged


def test_the_banner_says_the_next_dev_and_its_tag(clone):
    current = version_of(clone)
    n = int(re.search(r"dev(\d+)$", current).group(1))
    (clone / "README.md").write_text("cambiato\n", encoding="utf-8")
    rc, out = run("devrel", "--dry-run", cwd=clone)
    nxt = re.sub(r"dev\d+$", f"dev{n + 1}", current)
    assert f"{current} → {nxt}" in out
    semver = re.sub(r"\.dev(\d+)$", r"-dev.\1", nxt)
    assert f"v{semver}" in out                      # la regola di immagine.yml
    assert "s3dgraphy pin >=" in out
    assert "dry run" in out


def test_main_ahead_of_origin_stops_at_gate_2(clone):
    (clone / "nuovo.txt").write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(clone), "add", "nuovo.txt"], check=True)
    subprocess.run(["git", "-C", str(clone), "commit", "-q", "-m", "avanti"], check=True)
    head = subprocess.run(["git", "-C", str(clone), "rev-parse", "HEAD"], capture_output=True,
                          text=True, check=True).stdout
    rc, out = run("devrel", "--dry-run", cwd=clone)
    assert rc != 0
    assert "gate 1/6" in out and "gate 2/6" in out and "1 ahead" in out
    assert "gate 3/6" not in out
    after = subprocess.run(["git", "-C", str(clone), "rev-parse", "HEAD"], capture_output=True,
                           text=True, check=True).stdout
    assert after == head, "un dry run non committa"


def test_another_branch_stops_at_gate_2(clone):
    subprocess.run(["git", "-C", str(clone), "switch", "-q", "-c", "altro"], check=True)
    rc, out = run("devrel", "--dry-run", cwd=clone)
    assert rc != 0 and "gate 2/6" in out and "'altro'" in out


@pytest.mark.parametrize("version,said", [
    ("1.6.0.x", "not a PEP 440 version"),
    ("0.0.1", "is not after"),
])
def test_a_version_that_is_not_next_is_refused_before_any_gate(clone, version, said):
    rc, out = run("devrel", version, "--dry-run", cwd=clone)
    assert rc != 0 and said in out and "gate 1/6" not in out


def test_an_unknown_option_is_refused():
    rc, out = run("devrel", "--force")
    assert rc != 0 and "unknown option" in out


def test_the_two_version_files_must_agree(clone):
    main = clone / "app" / "main.py"
    main.write_text(re.sub(r'^__version__ = "[^"]+"', '__version__ = "9.9.9"',
                           main.read_text(encoding="utf-8"), flags=re.M), encoding="utf-8")
    rc, out = run("devrel", "--dry-run", cwd=clone)
    assert rc != 0 and "must agree" in out


def test_the_frasario_gate_has_an_exit_code():
    """Il cancello 5 legge l'esito, non il testo: `--cancello` esce 1 se una
    frase è sbagliata, e la riga che stampa dice quante."""
    done = subprocess.run([sys.executable,
                           str(ROOT / "scripts" / "misura_frasario.py"), "--cancello"],
                          cwd=ROOT, capture_output=True, text=True, timeout=300)
    last = done.stdout.strip().splitlines()[-1]
    assert last.startswith("sbagliate: ")
    assert done.returncode == (0 if last.startswith("sbagliate: 0 ") else 1)
