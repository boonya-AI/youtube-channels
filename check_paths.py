"""诊断所有静态文件路径"""
import urllib.request
import urllib.error
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

BASE = "http://localhost:7860"

def check(url):
    try:
        r = urllib.request.urlopen(url, timeout=5)
        data = r.read()
        return r.status, len(data), data[:100].decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, 0, str(e.reason)
    except Exception as e:
        return "ERR", 0, str(e)

urls = [
    "/js/app.js",
    "/css/style.css",
    "/components/nav.html",
    "/components/pipeline.html",
    "/components/tabnav.html",
    "/components/dashboard.html",
    "/components/topics.html",
    "/static/js/app.js",      # 测试有没有 /static/ 前缀
    "/static/css/style.css",
]

for u in urls:
    status, length, preview = check(BASE + u)
    print(f"[{status}] {u} ({length} bytes) | {preview[:60]}")
