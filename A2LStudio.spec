# Run from the project root: python -m PyInstaller --noconfirm A2LStudio.spec
from pathlib import Path
import sys

root = Path(SPECPATH)
conda_bin = Path(sys.base_prefix) / 'Library' / 'bin'
tk_dlls = [(str(conda_bin / name), '.') for name in ('tcl86t.dll', 'tk86t.dll')
           if (conda_bin / name).is_file()]
a = Analysis([str(root / 'studio.py')], pathex=[str(root / 'vendor')],
             binaries=tk_dlls, datas=[(str(root/'a2ltool.exe'), '.'),
                                      (str(root/'licenses'), 'licenses')])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name='A2LStudio', console=False, upx=False)
