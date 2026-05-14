"""检查 Web 服务页面加载情况"""
import urllib.request
import urllib.error
import json
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

BASE = "http://localhost:7860"

def check(url, label):
    try:
        r = urllib.request.urlopen(url, timeout=5)
        data = r.read()
        try:
            text = data.decode("utf-8")
        except:
            text = data.decode("latin-1")
        print(f"[OK] {label} => {r.status}, len={len(text)}")
        return text
    except urllib.error.HTTPError as e:
        print(f"[HTTP {e.code}] {label} => {e.reason}")
    except urllib.error.URLError as e:
        print(f"[ERR] {label} => {e.reason}")
    return None

# 1. 首页 HTML
html = check(BASE + "/", "首页 /")
if html:
    # 检查关键内容
    checks = {
        "有 <html>": "<html" in html.lower(),
        "引用 app.js": "app.js" in html,
        "引用 style.css": "style.css" in html,
        "有 loadComponent": "loadComponent" in html,
    }
    for k, v in checks.items():
        print(f"  {'✓' if v else '✗'} {k}")
    print()
    print("--- HTML 前 1000 字 ---")
    print(html[:1000])
    print("---")

# 2. 静态 JS
js = check(BASE + "/static/js/app.js", "app.js")
if js:
    # 检查 JS 有没有明显错误标志
    bad = [r"\U0", r"\u0", "undefined is not"]
    for b in bad:
        if b in js:
            print(f"  ✗ app.js 含有问题字符串: {repr(b)}")

# 3. 组件 HTML
check(BASE + "/static/components/nav.html", "nav.html")
check(BASE + "/static/components/pipeline.html", "pipeline.html")

# 4. API 
api = check(BASE + "/api/channels", "API /api/channels")
if api:
    print("  API 返回:", api[:200])
