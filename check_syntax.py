import sys

try:
    with open("web/api.py", encoding="utf-8") as f:
        source = f.read()
    compile(source, "web/api.py", "exec")
    print("SYNTAX OK")
except SyntaxError as e:
    print(f"SyntaxError at line {e.lineno}:")
    print(f"  {e.text}")
    print(f"  {' ' * (e.offset or 0)}^")
    print(f"  {e.msg}")
except Exception as e:
    print(f"Other error: {e}")
