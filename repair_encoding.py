from pathlib import Path

src = Path("app.py.before-repair")
dst = Path("app.repaired.py")

text = src.read_text(encoding="utf-8-sig")
data = bytearray()

for ch in text:
    try:
        data.extend(ch.encode("cp1252"))
    except UnicodeEncodeError:
        if ord(ch) <= 255:
            data.append(ord(ch))
        else:
            raise

repaired = data.decode("utf-8")

dst.write_text(repaired, encoding="utf-8")

print("Recovery completed.")
print("Output:", dst)
print(repaired[repaired.find("def money"):repaired.find("def money") + 200])
