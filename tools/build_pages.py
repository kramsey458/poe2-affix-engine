"""Build a static GitHub Pages bundle (_site/) that runs the full Affix Workbench in-browser via Pyodide."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / 'desktop'
TOOLS = ROOT / 'tools'
DATA = ROOT / 'data'


def build_site(out_dir: Path) -> None:
    db = ROOT / 'ice-shot.sqlite'
    index_html = ROOT / 'Affix-index.html'
    if not db.exists() or not index_html.exists():
        subprocess.run([sys.executable, str(TOOLS / 'build.py')], cwd=ROOT, check=True)

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Copy all desktop assets (HTML, CSS, JS, fonts, SVG)
    for item in DESKTOP.iterdir():
        dest = out_dir / item.name
        if item.is_dir():
            shutil.copytree(item, dest)
        else:
            shutil.copy2(item, dest)

    # Copy standalone offline catalogue and static Pyodide worker
    shutil.copy2(index_html, out_dir / 'Affix-index.html')
    shutil.copy2(TOOLS / 'pages_worker.js', out_dir / 'worker.js')

    # Inject static-mode flag ONLY in the built Pages index.html (local desktop/index.html stays untouched)
    page_index = out_dir / 'index.html'
    html = page_index.read_text(encoding='utf-8')
    marker = '<script type="module" src="app.js"></script>'
    if marker not in html:
        raise RuntimeError('Expected app.js script tag in desktop/index.html')
    static_tag = '<script>window.__WORKBENCH_STATIC__ = true;</script>\n' + marker
    page_index.write_text(html.replace(marker, static_tag, 1), encoding='utf-8')

    # Create compressed bundle.zip containing SQLite DB, Python engine modules, and runtime data files
    bundle = out_dir / 'bundle.zip'
    with zipfile.ZipFile(bundle, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        zf.write(db, 'ice-shot.sqlite')
        for py in sorted(TOOLS.glob('*.py')):
            if py.name.startswith('test_') or py.name == 'build_pages.py':
                continue
            zf.write(py, f'tools/{py.name}')
        for path in sorted(DATA.rglob('*')):
            if not path.is_file():
                continue
            rel = path.relative_to(ROOT).as_posix()
            # Exclude any large local raw caches if present
            if rel.startswith('data/coe/') or rel.endswith('.raw'):
                continue
            zf.write(path, rel)

    # Prevent Jekyll from stripping files or mangling paths
    (out_dir / '.nojekyll').write_text('', encoding='utf-8')
    size_mb = bundle.stat().st_size / (1024 * 1024)
    print(f'Built GitHub Pages site in {out_dir} (bundle.zip: {size_mb:.2f} MB)')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT / '_site')
    args = parser.parse_args()
    build_site(args.out.resolve())


if __name__ == '__main__':
    main()
