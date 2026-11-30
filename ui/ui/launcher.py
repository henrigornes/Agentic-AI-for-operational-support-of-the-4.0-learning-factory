import ctypes
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

# --- CONFIGURATION ---
APP_FILE = "uiPoC1.py"
UI_PORT = 8501
API_PORT = 8000

EXPLICIT_PYTHON_PATH = r"C:\Users\henri\AppData\Local\Python\pythoncore-3.15-64\python.exe"


def get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def find_target_dir(start_dir: Path, target_file: str) -> Path:
    """Remonte l'arborescence pour trouver le dossier contenant target_file."""
    for base in [start_dir, *start_dir.parents]:
        if (base / target_file).exists():
            return base
        for sub in base.iterdir():
            if sub.is_dir() and (sub / target_file).exists():
                return sub
    raise FileNotFoundError(f"Impossible de trouver '{target_file}' depuis {start_dir}")


def find_real_python(base_dir: Path) -> Path | None:
    if EXPLICIT_PYTHON_PATH:
        p = Path(EXPLICIT_PYTHON_PATH)
        if p.exists() and p.name.lower() == "python.exe":
            return p

    if not getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        if exe.name.lower() == "python.exe":
            return exe

    for parent in [base_dir, *base_dir.parents]:
        for folder in ["venv", ".venv", "env"]:
            candidate = parent / folder / "Scripts" / "python.exe"
            if candidate.exists():
                return candidate

    which_py = shutil.which("python")
    if which_py:
        p = Path(which_py)
        if p.exists() and "WindowsApps" not in str(p):
            return p

    return None


def wait_for_service(url: str, timeout: int = 20) -> bool:
    start = time.time()
    while time.time() - start < timeout:
        try:
            with urllib.request.urlopen(url, timeout=1) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.4)
    return False


def find_browser() -> str | None:
    paths = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for p in paths:
        if os.path.exists(p):
            return p
    return None


def terminate_process(proc: subprocess.Popen | None) -> None:
    if not proc:
        return
    proc.terminate()
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()


def main():
    base_dir = get_base_dir()
    os.chdir(base_dir)

    orch_dir = find_target_dir(base_dir, "main.py")
    ui_dir = find_target_dir(base_dir, APP_FILE)

    python_exe = find_real_python(base_dir)
    if not python_exe or not python_exe.exists() or python_exe.name.lower() != "python.exe":
        ctypes.windll.user32.MessageBoxW(
            0,
            "Impossible de trouver un interpréteur python.exe valide.\nRenseignez EXPLICIT_PYTHON_PATH dans launcher.py.",
            "Erreur de lancement",
            0x10,
        )
        sys.exit(1)

    creation_flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    api_server = None
    ui_server = None

    try:
        # 1. Démarrage de l'Orchestrateur FastAPI (avec auto-reload)
        api_cmd = [
            str(python_exe),
            "-m",
            "uvicorn",
            "main:app",
            f"--port={API_PORT}",
            "--reload",
        ]
        api_server = subprocess.Popen(
            api_cmd,
            cwd=str(orch_dir),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creation_flags,
        )
        wait_for_service(f"http://127.0.0.1:{API_PORT}/docs", timeout=15)

        # 2. Démarrage de l'UI Streamlit (avec auto-reload)
        ui_url = f"http://localhost:{UI_PORT}"
        ui_cmd = [
            str(python_exe),
            "-m",
            "streamlit",
            "run",
            APP_FILE,
            f"--server.port={UI_PORT}",
            "--server.headless=true",
            "--server.runOnSave=true",
            "--browser.gatherUsageStats=false",
        ]
        ui_server = subprocess.Popen(
            ui_cmd,
            cwd=str(ui_dir),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creation_flags,
        )

        if not wait_for_service(ui_url, timeout=20):
            raise RuntimeError("Délai dépassé : Streamlit n'a pas répondu.")

        # 3. Ouverture de la fenêtre applicative dédiée
        browser = find_browser()
        if browser:
            profile_dir = ui_dir / ".app_profile"
            subprocess.run([
                browser,
                f"--app={ui_url}",
                f"--user-data-dir={profile_dir}",
                "--window-size=1280,850",
            ])
        else:
            webbrowser.open(ui_url)
            ui_server.wait()

    finally:
        terminate_process(ui_server)
        terminate_process(api_server)


if __name__ == "__main__":
    main()