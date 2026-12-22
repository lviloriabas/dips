import shutil
import subprocess

import pytest

from dips_audit import actualizar


@pytest.mark.skipif(not shutil.which("git"), reason="Requiere Git")
@pytest.mark.parametrize("caso", ["descarga", "manual", "preparado"])
def test_actualiza_solo_si_la_descarga_esta_guardada(tmp_path, monkeypatch, capsys, caso):
    monkeypatch.setattr(actualizar, "RAIZ", tmp_path)

    def git(*args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Prueba", "-c", "user.email=test@example.org",
             "-c", "commit.gpgsign=false", *args], cwd=tmp_path, text=True).strip()

    git("init", "-q", "-b", "main")
    archivo = tmp_path / "DIPs References.xlsx"
    for version in ("anterior", "nueva"):
        archivo.write_bytes(version.encode())
        git("add", archivo.name)
        git("commit", "-qm", version)
    remoto = git("rev-parse", "HEAD")
    git("switch", "-qc", "instalada", "HEAD~1")
    copia = tmp_path / "data" / "referencias_sharepoint_123456789abc.xlsx"
    copia.parent.mkdir()
    copia.write_bytes(b"descarga")
    if caso == "preparado":
        archivo.write_bytes(b"edicion")
        git("add", archivo.name)
    archivo.write_bytes(b"manual" if caso == "manual" else b"descarga")

    assert actualizar._actualizar(remoto) == (caso == "descarga")
    assert copia.read_bytes() == b"descarga"
    if caso == "descarga":
        assert archivo.read_bytes() == b"nueva"
        assert git("rev-parse", "HEAD") == remoto
    else:
        assert archivo.read_bytes() == (b"manual" if caso == "manual" else b"descarga")
        assert archivo.name in capsys.readouterr().out
        if caso == "preparado":
            assert git("show", ":" + archivo.name) == "edicion"
