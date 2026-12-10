"""Ponto de entrada do Supervisório Industrial (python -m interface.main)."""
from pathlib import Path
import subprocess
import sys


_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def _garantir_venv() -> None:
    """Se executado fora da venv do projeto e faltar dependência, relança na venv."""
    venv_py = _ROOT / "venv" / "Scripts" / "python.exe"
    if not venv_py.exists():
        return
    try:
        if Path(sys.executable).resolve() == venv_py.resolve():
            return
    except OSError:
        pass
    try:
        import kivymd  # noqa: F401
        import matplotlib  # noqa: F401
        import pymodbus  # noqa: F401
        import sqlalchemy  # noqa: F401
        return
    except ImportError:
        pass
    res = subprocess.run(
        [str(venv_py), str(Path(__file__).resolve()), *sys.argv[1:]])
    sys.exit(res.returncode)


if __name__ == "__main__":
    _garantir_venv()
    from interface.supervisorio import SupervisorioApp

    SupervisorioApp().run()
