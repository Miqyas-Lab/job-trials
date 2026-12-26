"""The rf-01 private re-score kit, run as on the lab's machine but with a throwaway key and public data standing in for
the sealed set: it opens everything in memory, checks score_v2 against the stored scores, and writes no Arabic text."""
import importlib.util
import io
import os
import re
import shutil
import tarfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pyrage = pytest.importorskip("pyrage")
PARTS = ["jais3-7b-prompted-public", "fanar-2-27b-prompted-public"]


def kit(tmp_path):
    for f in ("rf01_private_rescore.py", "score_v2.py", "score_v3.py"):
        shutil.copy(ROOT / "scripts" / f, tmp_path / f)
    spec = importlib.util.spec_from_file_location("kit", tmp_path / "rf01_private_rescore.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_kit_on_public_stand_ins(tmp_path, monkeypatch, capsys):
    from pyrage import encrypt, x25519
    ident = x25519.Identity.generate()
    rec = [ident.to_public()]
    stand_in = (ROOT / "corpus/frontdesk_riyadh.jsonl").read_bytes()
    (tmp_path / "set.age").write_bytes(encrypt(stand_in, rec))
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for p in PARTS:
            for f in ("meta.json", "runs.jsonl", "scored.csv"):
                t.add(ROOT / "results/jt02" / p / f, arcname=f"private/{p}/{f}")
    (tmp_path / "res.tar.gz.age").write_bytes(encrypt(buf.getvalue(), rec))
    m = kit(tmp_path)
    monkeypatch.setattr(m, "PRIVATE_SHA", __import__("hashlib").sha256(stand_in).hexdigest())
    monkeypatch.setattr(m.getpass, "getpass", lambda prompt="": str(ident))
    monkeypatch.chdir(ROOT)                                    # the stand-in parts' metadata point at repo paths
    m.main(["kit", str(tmp_path / "set.age"), str(tmp_path / "res.tar.gz.age")])
    out = capsys.readouterr().out
    z = zipfile.ZipFile(tmp_path / "rf01_private_v3_scores.zip")
    names = set(z.namelist())
    assert {f"{p}/{f}" for p in PARTS for f in ("meta.json", "scores_v2.csv", "scores_v3.csv")} | {"summary.txt"} == names
    arabic = re.compile("[؀-ۿ]")
    assert not any(arabic.search(z.read(n).decode("utf-8")) for n in names)
    assert "score_v2 equal to stored 432/432" in out and "parts 2 of 14 expected" in out
    # the same counts as the public re-score of these folders
    summ = __import__("json").loads((ROOT / "results/rf01/rescore/summary.json").read_text(encoding="utf-8"))
    for p in PARTS:
        e = next(x for x in summ["folders"] if x["folder"].endswith(p))
        v3 = sum(d["v3"]["correct"] for d in e["arms"].values())
        assert re.search(rf"{p}: 432 runs;.* v3 {v3}/378", out), p


def test_kit_refuses_a_changed_scorer(tmp_path):
    m = kit(tmp_path)
    with open(tmp_path / "score_v3.py", "a", encoding="utf-8") as f:
        f.write("\n# changed\n")
    with pytest.raises(SystemExit, match="not the registered file"):
        m.scorer("score_v3", m.V3_SHA)


def test_returned_zip_is_filed_and_reported(tmp_path, monkeypatch, capsys):
    """The lab machine's zip, filed and summarised by rf01_rescore.py (public stand-ins named as the private parts)."""
    import hashlib
    import json
    from pyrage import encrypt, x25519
    ident = x25519.Identity.generate()
    rec = [ident.to_public()]
    stand_in = (ROOT / "corpus/frontdesk_riyadh.jsonl").read_bytes()
    (tmp_path / "set.age").write_bytes(encrypt(stand_in, rec))
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for p in PARTS:
            for f in ("meta.json", "runs.jsonl", "scored.csv"):
                t.add(ROOT / "results/jt02" / p / f, arcname=f"private/{p.replace('-public', '-private')}/{f}")
    (tmp_path / "res.tar.gz.age").write_bytes(encrypt(buf.getvalue(), rec))
    m = kit(tmp_path)
    monkeypatch.setattr(m, "PRIVATE_SHA", hashlib.sha256(stand_in).hexdigest())
    monkeypatch.setattr(m.getpass, "getpass", lambda prompt="": str(ident))
    monkeypatch.chdir(ROOT)
    m.main(["kit", str(tmp_path / "set.age"), str(tmp_path / "res.tar.gz.age")])
    capsys.readouterr()
    spec = importlib.util.spec_from_file_location("rf01_rescore", ROOT / "scripts/rf01_rescore.py")
    R = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(R)
    monkeypatch.setattr(R, "PRIV", tmp_path / "private")
    assert R.file_private(tmp_path / "rf01_private_v3_scores.zip") == 2
    s1 = json.loads((ROOT / "findings/jt02-riyadh-stage1/results.json").read_text(encoding="utf-8"))
    pv = R.private_section(s1)
    assert len(pv["parts"]) == 2 and pv["published_v2_reproduced"]["checked"] == 6
    # the stand-ins are the picks' public parts: 15 hand-read flags (reps 0-2, as published), all kept; 1 safety-rep flag
    assert pv["picks_flags_confirmed_by_hand"] == 15 and pv["picks_flags_kept_by_v3"] == 15
    assert pv["picks_safety_rep_flags"] == 1 and pv["to_escalate"] == []
    with zipfile.ZipFile(tmp_path / "bad.zip", "w") as z:
        z.writestr("x-private/notes.txt", "x")
    with pytest.raises(SystemExit, match="unexpected file"):
        R.file_private(tmp_path / "bad.zip")


def test_a_missing_file_is_named(tmp_path, monkeypatch):
    """Found on the Mac on 26 Dec: with an encrypted file not in the folder, the kit printed only its help text."""
    m = kit(tmp_path)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "riyadh_private_test.jsonl.age").write_bytes(b"x")
    with pytest.raises(SystemExit) as e:
        m.main(["kit", "riyadh_private_test.jsonl.age", "jt02_private_results_R.tar.gz.age"])
    msg = str(e.value)
    assert "Not found" in msg and "jt02_private_results_R.tar.gz.age" in msg and "riyadh_private_test.jsonl.age" in msg
    assert msg.index("Not found") < msg.index("Files here now")
