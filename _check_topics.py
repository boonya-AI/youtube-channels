import sys, io
if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

sys.path.insert(0, ".")
from pipeline.db import get_db
topics = get_db().list_topics("science-life")
for t in topics[:10]:
    print(f"{t['id']:>3} | {t.get('status','?'):12} | {t['topic'][:50]}")
