"""Build the standalone HTML demo from production frontend + isolated mock data."""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
web = ROOT / "web"
docs = ROOT / "docs"
html = (web / "index.html").read_text(encoding="utf-8")
css = (web / "style.css").read_text(encoding="utf-8")
js = (web / "app.js").read_text(encoding="utf-8")
mock = (ROOT / "tools" / "preview-mock.js").read_text(encoding="utf-8")
html = html.replace("<title>Q-Clean</title>", "<title>Q-Clean — interactive design preview (sample data)</title>")
html = html.replace("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; object-src 'none'; base-uri 'none'; form-action 'none'")
html = html.replace('<link rel="stylesheet" href="style.css">', "<style>\n"+css+"\n</style>").replace('<script src="app.js" defer></script>', "")
js = js.replace('data.admin?"Administrator":"Standard user"', '"DESIGN PREVIEW · SAMPLE DATA"')
js = js.replace('Eligible reviewed files will be permanently deleted. Close applications and save your work before proceeding.', 'Design preview only: the cleanup is simulated. No files are accessed or deleted.')
js = js.replace('Warning: selected Recycle Bin items will also be permanently removed.', 'Sample Recycle Bin operation only.')
js = js.replace('Permanently clean', 'Simulate cleanup')
js = js.replace('Open Settings → System → Storage manually.', 'Windows settings are not available in the preview.')
js = js.replace('if(!isBusy()){call("close").catch(e=>toast(e.message));return;}', 'if(!isBusy()){toast("Close this browser tab to exit the preview.");return;}')
html = html.replace('</body>', '<script>\n'+mock+'\n</script>\n<script>\n'+js+'\n</script>\n</body>')
docs.mkdir(exist_ok=True)
(docs / "design-preview.html").write_text(html, encoding="utf-8")
print("Generated", docs / "design-preview.html")
