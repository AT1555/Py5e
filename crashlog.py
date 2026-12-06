import sys, os, tempfile, traceback
from datetime import datetime
from pathlib import Path

LOG_NAME = 'py5e_crash.log'
MAX_SIZE = 256 * 1024   # bytes; one-generation rotation

def logpath() -> Path:
    # %TEMP% is always writable, even when CWD is read-only.
    return Path(tempfile.gettempdir()) / LOG_NAME

def write_crash(context: str, version: str | None, exc: BaseException | None = None) -> Path:
    """Append one timestamped section; return the log path. Never raises.

    A crashlog is the one logging surface of the app (owner constraint): it is
    only ever written when something goes wrong, and it must never crash the
    app itself, so all filesystem errors inside are swallowed.
    """
    try:
        path = logpath()
        try:
            if path.exists() and path.stat().st_size > MAX_SIZE: os.replace(str(path), str(path) + '.old')  # one-generation rotation
        except OSError: pass
        header = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        if version is not None: header += f'   Py5e {version}'
        header += f'   Python {sys.version.split()[0]}   frozen={getattr(sys, "frozen", False)}'
        lines = ['=' * 80, header, f'context: {context}']
        if exc is not None:
            lines.append(f'{type(exc).__name__}: {exc}')
            lines.append(''.join(traceback.format_exception(exc)))
        else: lines.append('(no exception)')
        with open(path, 'a', encoding='utf-8', errors='replace') as f: f.write('\n'.join(lines) + '\n')
        return path
    except Exception:
        # never crash the app over the crashlog; still report the intended location
        return logpath()

def install_excepthook(version: str) -> None:
    """Route uncaught exceptions to the crashlog.

    When a QApplication exists, a dialog shows the full log path (the file is
    meant to be sent back for diagnosis). The default sys.__excepthook__ is
    still invoked so standard behavior (traceback to stderr) is preserved.
    """
    def hook(typ, value, tb):
        try:
            path = write_crash('uncaught exception', version, value)
            from PySide6.QtWidgets import QApplication, QMessageBox
            if QApplication.instance() is not None: QMessageBox.critical(None, 'Py5e', f'An unexpected error occurred. Details were written to: {path}')
        except Exception: pass
        sys.__excepthook__(typ, value, tb)
    sys.excepthook = hook
