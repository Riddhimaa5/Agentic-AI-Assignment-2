"""Step 1 of RAG: turn PDFs into citable chunks.

Chunking strategy: ONE CHUNK PER CLAUSE ("1.1", "2.3", ...).
Policy documents are already organised in numbered clauses, so a clause is the
natural unit of meaning. Fixed-size token windows would cut rules in half and
make precise citations ("clause 2.3, page 2") impossible.

Every chunk keeps: document file name, title, reference number, issue date,
page, section heading and clause number. That metadata is what makes
grounded citations - and later, conflict detection by date - possible.

Usage:
    python -m src.rag.ingest                 # reads ./docs, writes ./data/index/chunks.json
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[2]
DOCS_DIR = ROOT / "docs"
INDEX_PATH = ROOT / "data" / "index" / "chunks.json"

SECTION_RE = re.compile(r"^SECTION\s+(\d+)\.\s+(.+)$")
CLAUSE_RE = re.compile(r"^(\d+\.\d+)\s+(.+)$")
FOOTER_RE = re.compile(r"^Page\s+\d+$")
ISSUED_RE = re.compile(r"Issued:\s*(\d{1,2}\s+\w+\s+\d{4})")
REF_RE = re.compile(r"Ref:\s*([A-Za-z0-9/_\-]+)")


@dataclass
class Chunk:
    id: str             # "Library_Rules_2024.pdf::2.2"
    doc: str            # file name
    doc_title: str
    ref: str            # e.g. "REG/ATT/2022"
    issued: str         # e.g. "01 Aug 2022"  (used later to decide which rule is newer)
    page_start: int
    page_end: int
    section_no: str
    section_title: str
    clause: str         # "1.1"
    text: str

    @property
    def page_label(self) -> str:
        if self.page_start == self.page_end:
            return f"p.{self.page_start}"
        return f"pp.{self.page_start}-{self.page_end}"

    @property
    def citation(self) -> str:
        return f"[{self.doc}, {self.page_label}, §{self.clause}]"

    @property
    def context_text(self) -> str:
        """Text that gets indexed: clause text plus its document/section context."""
        return f"{self.doc_title}. {self.section_title}. {self.text}"


def parse_pdf(path: Path) -> list[Chunk]:
    reader = PdfReader(str(path))
    pages = [(i + 1, (p.extract_text() or "")) for i, p in enumerate(reader.pages)]

    first_page_text = pages[0][1]
    lines0 = [l.strip() for l in first_page_text.splitlines() if l.strip()]
    doc_title = lines0[0]
    ref_m, issued_m = REF_RE.search(first_page_text), ISSUED_RE.search(first_page_text)
    ref = ref_m.group(1) if ref_m else "unknown"
    issued = issued_m.group(1) if issued_m else "unknown"

    chunks: list[Chunk] = []
    section_no = section_title = ""
    cur: dict | None = None  # clause currently being assembled

    def flush():
        nonlocal cur
        if cur:
            chunks.append(Chunk(
                id=f"{path.name}::{cur['clause']}", doc=path.name, doc_title=doc_title,
                ref=ref, issued=issued, page_start=cur["page_start"],
                page_end=cur["page_end"], section_no=section_no,
                section_title=section_title, clause=cur["clause"],
                text=" ".join(cur["parts"]).strip()))
            cur = None

    for page_no, text in pages:
        for raw in text.splitlines():
            line = raw.strip()
            if not line or FOOTER_RE.match(line):
                continue
            if (m := SECTION_RE.match(line)):
                flush()
                section_no, section_title = m.group(1), m.group(2).title()
            elif (m := CLAUSE_RE.match(line)) and section_no:
                flush()
                cur = {"clause": m.group(1), "parts": [m.group(2)],
                       "page_start": page_no, "page_end": page_no}
            elif cur is not None:
                # wrapped continuation line of the current clause
                cur["parts"].append(line)
                cur["page_end"] = page_no
            # else: title / meta lines before the first SECTION -> ignored
    flush()
    return chunks


def build_index(docs_dir: Path = DOCS_DIR, out_path: Path = INDEX_PATH) -> list[Chunk]:
    chunks: list[Chunk] = []
    for pdf in sorted(docs_dir.glob("*.pdf")):
        chunks.extend(parse_pdf(pdf))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps([asdict(c) for c in chunks], indent=2, ensure_ascii=False),
                        encoding="utf-8")
    return chunks


def load_chunks(path: Path = INDEX_PATH) -> list[Chunk]:
    return [Chunk(**d) for d in json.loads(path.read_text(encoding="utf-8"))]


if __name__ == "__main__":
    built = build_index()
    docs = sorted({c.doc for c in built})
    print(f"Indexed {len(built)} clauses from {len(docs)} documents -> {INDEX_PATH}")
    for d in docs:
        n = sum(c.doc == d for c in built)
        print(f"  {d:36s} {n:2d} clauses")
