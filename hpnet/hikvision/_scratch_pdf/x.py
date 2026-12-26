import sys
sys.path.insert(0, r"D:\_scratch_pdf\lib")
from pypdf import PdfReader
r = PdfReader(r"D:\Hikvision\doc\Hik-Partner Pro Network SDK (Windows)_Developer Guide_V1.3.0_20230413.PDF")
out = []
for i, p in enumerate(r.pages):
    out.append(f"\n=====PAGE {i+1}=====\n" + (p.extract_text() or ""))
open(r"D:\_scratch_pdf\guide.txt", "w", encoding="utf-8").write("".join(out))
print(len(r.pages), "pages;", sum(map(len,out)), "chars")
