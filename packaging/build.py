"""Build the two local entry points from a positive file list, never a data path."""
import os
from pathlib import Path
import shutil
import sys
import hashlib

BASE=Path(__file__).resolve().parents[1]
LIST={
    "":["LICENSE","NOTICE.md"],
    "dieshi_core":["__init__.py","basis.py","engine.py","extensions.py","ledger.py","ordinary.py","schema.py"],
    "dieshi_plugins":["__init__.py","address.py","heartwave.py","official.py","receipts.py"],
    "dieshi_host":["__init__.py","book.py","book.js","book.html","book.css","demo.py","review.py","reader.py",
                   "desk.py","desk.js","desk.css","desk.html","paper.svg","official.py"]
}
ENTRY="""import sys
if sys.argv[1:2]==['demo']:
    from dieshi_host.desk import main
elif sys.argv[1:2]==['personal']:
    from dieshi_host.book import main
elif sys.argv[1:2]==['personal-readonly']:
    from dieshi_host.reader import main
else:
    raise SystemExit(2)
sys.argv.pop(1)
raise SystemExit(main())
"""


def build(where):
    root=Path(where).resolve()
    root.mkdir(mode=0o700,parents=True,exist_ok=False)
    app=root/"程序"
    for folder,names in LIST.items():
        dest=app/folder
        dest.mkdir(mode=0o700,exist_ok=True)
        for f in names:
            src=BASE/folder/f
            assert src.is_file() and not src.is_symlink()
            shutil.copyfile(src,dest/f)
    (app/"__main__.py").write_text(ENTRY)
    launcher=(BASE/"packaging/launcher.zsh").read_text()
    for label,kind in [("01-打开纸上试用室","demo"),("02-打开本人书页","personal")]:
        f=root/(label+".command")
        f.write_text(launcher.replace("@KIND@",kind))
        f.chmod(0o700)
    for f in sorted(root.rglob("*")):
        if f.is_file():print(hashlib.sha256(f.read_bytes()).hexdigest(),"",str(f.relative_to(root)))


if __name__=="__main__":
    os.umask(0o077)
    build(sys.argv[1])
