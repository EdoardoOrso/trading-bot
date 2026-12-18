"""Scritture sicure su disco e backup automatico della cartella della simulazione.

  - atomic_write_text: scrive su un file temporaneo e poi lo rinomina (os.replace è
    atomico sullo stesso filesystem). Se il processo muore a metà, resta il file vecchio
    intero invece di uno state.json troncato e illeggibile.
  - backup_dir: archivia una cartella in backups/<nome>-AAAAMMGG-HHMMSS-ffffff.tar.gz e
    tiene solo gli ultimi `keep` archivi.

Ripristino:  tar -xzf backups/paper-....tar.gz   (ricrea paper/ nella cartella corrente)
"""
from __future__ import annotations

import os
import tarfile
from datetime import datetime
from pathlib import Path


def atomic_write_text(path: str | Path, text: str) -> None:
    p = Path(path)
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)


def backup_dir(src: str | Path, dest: str | Path = "backups", keep: int = 30,
               now: datetime | None = None) -> Path | None:
    """Archivia `src` in `dest`. Ritorna il percorso dell'archivio, o None se non c'è niente."""
    src, dest = Path(src), Path(dest)
    if keep < 1:
        raise ValueError("keep deve essere almeno 1")
    if not src.is_dir() or not any(src.iterdir()):
        return None
    dest.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S-%f")
    out = dest / f"{src.name}-{stamp}.tar.gz"
    tmp = out.with_name(out.name + ".tmp")
    with tarfile.open(tmp, "w:gz") as tar:
        tar.add(src, arcname=src.name)
    os.replace(tmp, out)
    old = sorted(dest.glob(f"{src.name}-*.tar.gz"))[:-keep]
    for f in old:
        f.unlink()
    return out
