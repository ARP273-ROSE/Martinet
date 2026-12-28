"""Recherche de mise à jour en échec : « impossible de vérifier » si l'utilisateur l'a demandée, silence sinon ;
jamais « à jour »."""
import os
import sys
import time
import urllib.error
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
import updater  # noqa: E402

pytest.importorskip("PyQt6.QtWidgets")
from PyQt6 import QtCore, QtGui, QtWidgets  # noqa: E402


@pytest.fixture(scope="module")
def appli():
    yield QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def boites(appli, monkeypatch):
    """Les boîtes affichées (texte, détail) ; « ouvrir la page » est cliqué."""
    vues, pages = [], []

    def executer(boite):
        vues.append((boite.text(), boite.detailedText()))
        return 0

    monkeypatch.setattr(QtWidgets.QMessageBox, "exec", executer)
    monkeypatch.setattr(QtWidgets.QMessageBox, "clickedButton", lambda boite: next(
        b for b in boite.buttons() if boite.buttonRole(b) == QtWidgets.QMessageBox.ButtonRole.AcceptRole))
    monkeypatch.setattr(QtWidgets.QMessageBox, "information", lambda *a, **k: vues.append((str(a[2]), "information")))
    monkeypatch.setattr(QtGui.QDesktopServices, "openUrl", lambda url: pages.append(url.toString()))
    return vues, pages


@pytest.fixture
def github_en_panne(monkeypatch):
    def panne(url):
        raise urllib.error.URLError("certificate has expired")

    monkeypatch.setattr(updater, "_open", panne)
    monkeypatch.setattr(updater, "is_packaged", lambda: True)


def _hote():
    """Les vraies méthodes de mise à jour, sur une fenêtre vide (sans construire toute l'application)."""
    from martinet.fenetre import FenetrePrincipale

    class Hote(QtWidgets.QMainWindow):
        _maj_signal = QtCore.pyqtSignal(object, bool)
        _check_update = FenetrePrincipale._check_update
        _update_result = FenetrePrincipale._update_result
        _maj_non_verifiee = FenetrePrincipale._maj_non_verifiee

    hote = Hote()
    return hote


def _chercher(hote, manuel):
    hote._check_update(manual=manuel)


def _attendre(fini, delai=10.0):
    fin = time.monotonic() + delai
    while not fini() and time.monotonic() < fin:
        QtWidgets.QApplication.processEvents()
        time.sleep(0.01)


def test_recherche_manuelle_en_echec(boites, github_en_panne):
    vues, pages = boites
    hote = _hote()
    _chercher(hote, True)
    _attendre(lambda: vues)
    assert len(vues) == 1 and "expired" in vues[0][1]
    assert vues[0][0].startswith(("Impossible de vérifier", "Could not check"))
    assert pages == [f"https://github.com/{updater.REPO}/releases/latest"]


def test_recherche_automatique_en_echec_silencieuse(boites, github_en_panne):
    vues, pages = boites
    hote = _hote()
    _chercher(hote, False)
    _attendre(lambda: False, 0.5)
    assert updater.DERNIERE_ERREUR and not vues and not pages


@pytest.mark.parametrize("erreur, code, marque", [("certificate has expired", 4, "MARTINET:NON_VERIFIE certificate has expired"),
                                                   ("", 3, "MARTINET:RIEN"), (None, 3, "MARTINET:RIEN")])
def test_updater_d_une_autre_application(tmp_path, erreur, code, marque):
    """Le script lancé dans l'application distingue « rien » de « non vérifié » ; un updater ancien n'a pas l'attribut."""
    import subprocess
    from martinet.windows_applis import SCRIPT_MAJ
    ligne = "" if erreur is None else f"DERNIERE_ERREUR = {erreur!r}\n"
    (tmp_path / "updater.py").write_text(ligne + "def check(version):\n    return None\n", encoding="utf-8")
    (tmp_path / "VERSION").write_text("1.0.0", encoding="utf-8")
    r = subprocess.run([sys.executable, "-I", "-c", SCRIPT_MAJ, "VERSION"], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == code and marque in r.stdout


def test_message_updater_non_verifie(monkeypatch):
    from martinet import windows_applis
    from martinet.linux_applis import Appli
    monkeypatch.setattr(windows_applis.demo, "actif", lambda: False)
    monkeypatch.setattr(windows_applis, "en_marche", lambda dossier: False)
    monkeypatch.setattr(windows_applis, "_secours", lambda depot: None)
    monkeypatch.setattr(windows_applis.systeme, "executer_flux",
                        lambda *a, **k: (4, "x\nMARTINET:NON_VERIFIE certificate has expired\n"))
    ok, detail = windows_applis.mettre_a_jour(Appli("X", "x", "X", "a/b", "/nulle/part", "1.0.0"))
    assert not ok and detail.endswith("certificate has expired")
