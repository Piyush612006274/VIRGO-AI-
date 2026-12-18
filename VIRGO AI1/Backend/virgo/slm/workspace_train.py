"""Run training without importing a second ML runtime into the Qt process."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep


def train(directory, *, pause=None, cancel=None, progress=print):
    """Use the project's CUDA interpreter when installed. All files stay local."""
    backend = Path(__file__).resolve().parents[2]
    cuda = backend.parents[1] / "_test_tmp" / "virgo_cuda" / "Scripts" / "python.exe"
    if getattr(sys, "frozen", False) and not cuda.is_file():
        from virgo.slm.train_native import train as in_process
        return in_process(directory, pause=pause, cancel=cancel, progress=progress)
    python = str(cuda) if cuda.is_file() else sys.executable
    if cancel and cancel.is_set():
        raise InterruptedError("Training cancelled.")
    with TemporaryDirectory(prefix="virgo-training-") as temp:
        control = Path(temp)
        log = control / "progress.txt"
        progress("Preparing local training.")
        with log.open("wb") as out:
            process = subprocess.Popen(
                [python, "-u", "-m", "virgo.slm.workspace_train", str(Path(directory).resolve()), temp],
                cwd=backend, stdout=out, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                env={**os.environ, "PYTHONUTF8": "1"},
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            try:
                with log.open(encoding="utf8", errors="replace") as messages:
                    while process.poll() is None:
                        if cancel and cancel.is_set():
                            (control / "cancel").touch(exist_ok=True)
                        elif pause and pause.is_set():
                            (control / "pause").touch(exist_ok=True)
                        else:
                            (control / "pause").unlink(missing_ok=True)
                        for line in messages:
                            if line.startswith(("Random start:", "Epoch ", "After mixed", "Checking ", "Repair ")):
                                progress(line.rstrip())
                        sleep(0.25)
            finally:
                if process.poll() is None:
                    (control / "cancel").touch()
                    process.wait()
        if process.returncode == 2:
            raise InterruptedError("Training cancelled. No model was changed.")
        if process.returncode == 3:
            raise RuntimeError("Another Virgo training or rollback is in progress.")
        if process.returncode or not (control / "result.json").is_file():
            raise RuntimeError("Training stopped. Check available memory and the Python installation.")
        return json.loads((control / "result.json").read_text(encoding="utf8"))


class _Flag:
    def __init__(self, path):
        self.path = path

    def is_set(self):
        return self.path.exists()


if __name__ == "__main__":
    from virgo.slm.train_native import train as train_native
    folder = Path(sys.argv[2])
    try:
        result = train_native(Path(sys.argv[1]), pause=_Flag(folder / "pause"),
                              cancel=_Flag(folder / "cancel"))
    except InterruptedError:
        raise SystemExit(2)
    except RuntimeError as error:
        if "already training" in str(error):
            raise SystemExit(3)
        raise
    (folder / "result.json").write_text(json.dumps(result), encoding="utf8")
