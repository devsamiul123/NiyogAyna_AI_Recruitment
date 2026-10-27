import json
import sys
from pathlib import Path
from zipfile import ZipFile
from defusedxml import ElementTree
from pypdf import PdfReader

MAX_TEXT = 1_000_000
MAX_EXPANDED_BYTES = 30 * 1024 * 1024
WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class DocumentError(ValueError):
    pass


def validate_docx(path):
    with ZipFile(path) as archive:
        entries = archive.infolist()
        names = [entry.filename for entry in entries]
        if len(entries) > 1000 or len(names) != len(set(names)) or sum(entry.file_size for entry in entries) > MAX_EXPANDED_BYTES:
            raise DocumentError("DOCX archive exceeds processing limits")
        if not {"[Content_Types].xml", "word/document.xml"}.issubset(names):
            raise DocumentError("Invalid DOCX document")
        for entry in entries:
            if entry.flag_bits & 1 or entry.compress_type not in {0, 8}:
                raise DocumentError("Unsupported DOCX archive")
            if entry.file_size > MAX_EXPANDED_BYTES or entry.file_size / max(entry.compress_size, 1) > 200:
                raise DocumentError("DOCX archive exceeds processing limits")
            lower = entry.filename.lower()
            if "vbaproject" in lower or lower.startswith(("word/embeddings/", "word/activex/")):
                raise DocumentError("Embedded or active DOCX content is unsupported")
        with archive.open("word/document.xml") as source:
            xml = source.read(MAX_EXPANDED_BYTES + 1)
        if len(xml) > MAX_EXPANDED_BYTES:
            raise DocumentError("DOCX document exceeds processing limits")
        return ElementTree.fromstring(xml)


def extract_sections(path, file_type):
    sections = []
    total = 0
    if file_type == "pdf":
        reader = PdfReader(path, strict=True)
        if reader.is_encrypted:
            raise DocumentError("Encrypted PDFs are unsupported")
        if len(reader.pages) > 200:
            raise DocumentError("PDF exceeds the 200-page limit")
        source = ((f"Page {i}", page.extract_text() or "") for i, page in enumerate(reader.pages, 1))
    else:
        document = validate_docx(path)
        source = ((f"Paragraph {i}", "".join(node.text or "" for node in paragraph.iter(WORD_NS + "t")))
                  for i, paragraph in enumerate(document.iter(WORD_NS + "p"), 1))
    for location, text in source:
        text = " ".join(text.replace("\x00", " ").split())
        total += len(text)
        if total > MAX_TEXT:
            raise DocumentError("Document text exceeds processing limits")
        if text:
            sections.append({"location": location, "text": text})
    if not sections:
        raise DocumentError("No readable text found; scanned PDFs require OCR")
    return sections


def main():
    try:
        if sys.platform != "win32":
            import resource
            resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
            resource.setrlimit(resource.RLIMIT_CPU, (25, 25))
        sections = extract_sections(Path(sys.argv[1]), sys.argv[2])
        print(json.dumps({"sections": sections}))
    except DocumentError as exc:
        print(json.dumps({"error": str(exc)}))
    except Exception:
        print(json.dumps({"error": "Document is unreadable or exceeds processing limits"}))


if __name__ == "__main__":
    main()
