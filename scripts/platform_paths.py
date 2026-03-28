import os
import platform
from pathlib import Path

SYSTEM = platform.system().lower()
IS_WINDOWS = SYSTEM.startswith('win')
IS_MACOS = SYSTEM == 'darwin'
IS_LINUX = SYSTEM == 'linux'

if IS_WINDOWS:
    HOME = Path(os.environ.get('USERPROFILE', str(Path.home())))
else:
    HOME = Path.home()

TEMP_DIR = Path(os.environ.get('TEMP') or os.environ.get('TMP') or '/tmp' if not IS_WINDOWS else str(HOME / 'AppData' / 'Local' / 'Temp'))
