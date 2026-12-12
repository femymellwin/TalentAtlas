"""Executed in an isolated worker subprocess, never in an HTTP request."""
import sys
from pathlib import Path

def parse(path):
    ext = path.suffix.lower()
    if ext == ".txt":
        return path.read_text(encoding="utf-8-sig")[:100000]
    if ext == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(str(path), strict=False)
        if reader.is_encrypted:
            raise ValueError("Encrypted PDFs need a decrypted copy.")
        if len(reader.pages) > 200:
            raise ValueError("PDF exceeds the 200-page parsing limit.")
        parts, size = [], 0
        for page in reader.pages:
            text = page.extract_text() or ""
            parts.append(text)
            size += len(text)
            if size >= 100000:
                break
        return "\n".join(parts)[:100000]
    if ext == ".docx":
        from docx import Document
        document = Document(str(path))
        parts = [p.text for p in document.paragraphs]
        parts.extend(" | ".join(c.text for c in r.cells) for t in document.tables for r in t.rows)
        return "\n".join(parts)[:100000]
    raise ValueError("Legacy DOC requires conversion to DOCX/PDF before text extraction.")

if __name__ == "__main__":
    try:
        import resource
        if sys.platform.startswith("linux"):
            resource.setrlimit(resource.RLIMIT_AS, (768 * 1024 * 1024, 768 * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_CPU, (45, 50))
        resource.setrlimit(resource.RLIMIT_FSIZE, (2 * 1024 * 1024, 2 * 1024 * 1024))
    except ImportError:
        pass
    try:
        sys.stdout.write(parse(Path(sys.argv[1])))
    except Exception:
        sys.stderr.write("Parser rejected or could not extract this document.\n")
        sys.exit(2)
