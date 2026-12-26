"""Document parsing: PDF / DOCX / MD / TXT -> list of Sections (text + title + page)."""
import re
from dataclasses import dataclass
from pathlib import Path

HEADING_RE = re.compile(r"^(#{1,6}\s+.+|\d+(\.\d+)*\.?\s+[A-Z][^.!?]{2,80})$")


@dataclass
class Section:
    title: str
    text: str
    page: int | None = None


def _split_by_headings(text: str, page: int | None = None, default_title: str = "Introduction") -> list[Section]:
    sections, title, buf = [], default_title, []
    for line in text.splitlines():
        s = line.strip()
        if s and HEADING_RE.match(s):
            if "".join(buf).strip():
                sections.append(Section(title, "\n".join(buf).strip(), page))
            title, buf = s.lstrip("# ").strip(), []
        else:
            buf.append(line)
    if "".join(buf).strip():
        sections.append(Section(title, "\n".join(buf).strip(), page))
    return sections


def parse_text(path: Path) -> list[Section]:
    return _split_by_headings(path.read_text(encoding="utf-8", errors="ignore"))


def parse_pdf(path: Path) -> list[Section]:
    from pypdf import PdfReader

    out, last_title = [], "Introduction"
    for i, page in enumerate(PdfReader(str(path)).pages, start=1):
        secs = _split_by_headings(page.extract_text() or "", page=i, default_title=last_title)
        if secs:
            last_title = secs[-1].title
        out.extend(secs)
    return out


def parse_docx(path: Path) -> list[Section]:
    import docx

    d = docx.Document(str(path))
    sections, title, buf = [], "Introduction", []
    for p in d.paragraphs:
        if p.style is not None and p.style.name.lower().startswith("heading") and p.text.strip():
            if buf:
                sections.append(Section(title, "\n".join(buf)))
            title, buf = p.text.strip(), []
        elif p.text.strip():
            buf.append(p.text.strip())
    for t in d.tables:  # requirement tables are common in BRDs
        for row in t.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                buf.append(" | ".join(cells))
    if buf:
        sections.append(Section(title, "\n".join(buf)))
    return sections


PARSERS = {".pdf": parse_pdf, ".docx": parse_docx, ".md": parse_text, ".txt": parse_text}


def parse_document(path: str | Path) -> list[Section]:
    path = Path(path)
    ext = path.suffix.lower()
    if ext not in PARSERS:
        raise ValueError(f"Unsupported file type {ext}. Supported: {', '.join(PARSERS)}")
    return PARSERS[ext](path)
