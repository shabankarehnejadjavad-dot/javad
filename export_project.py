from pathlib import Path

files = [
    "app.py",
    "db.py",
    "config.py",
    "bale_api.py",
    "keyboards.py",
    "run.bat",
]

root = Path(__file__).resolve().parent
output = root / "PROJECT_SOURCE_ALL.txt"

with output.open("w", encoding="utf-8-sig") as out:
    for name in files:
        path = root / name
        if path.is_file():
            content = path.read_text(encoding="utf-8-sig")
            out.write(f"\n\n========== {name} ==========\n\n")
            out.write(content)
            print(f"OK: {name} ({len(content)} characters)")
        else:
            print(f"MISSING: {name}")

print(f"\nOUTPUT: {output}")
print(f"SIZE: {output.stat().st_size} bytes")
