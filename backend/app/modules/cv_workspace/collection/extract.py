import io
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from defusedxml import ElementTree
from pypdf import PdfReader
from app.modules.admin.company_documents.extract import DocumentError, MAX_TEXT, WORD_NS, validate_docx
from app.modules.cv_workspace.collection.temporary import scratch_directory

MAX_PIXELS = 12_000_000
MAX_OCR_IMAGES = 50


def report(stage, current, total):
    print(json.dumps({"stage": stage, "current": current, "total": total}), flush=True)


def ocr(image):
    if image.width * image.height > MAX_PIXELS:
        raise DocumentError("CV image exceeds the 12-megapixel OCR limit")
    with TemporaryDirectory(prefix="cv-ocr-", dir=scratch_directory()) as temporary:
        path = Path(temporary) / "image.png"
        image.convert("RGB").save(path)
        path.chmod(0o600)
        try:
            result = subprocess.run([os.environ.get("CV_TESSERACT_COMMAND", "tesseract"), str(path), "stdout", "-l",
                                     os.environ.get("CV_OCR_LANGUAGES", "eng+ben"), "--psm", "3"],
                                    capture_output=True, timeout=20, check=False,
                                    env={**os.environ, "OMP_THREAD_LIMIT": "1"})
        except FileNotFoundError:
            raise DocumentError("OCR is unavailable; install Tesseract and the configured language data on the worker") from None
        except subprocess.TimeoutExpired:
            raise DocumentError("OCR timed out; simplify the scanned CV and upload again") from None
        if result.returncode != 0:
            raise DocumentError("OCR could not read this image; check worker language data or use a clearer CV")
        if len(result.stdout) > 4 * MAX_TEXT:
            raise DocumentError("OCR output exceeds processing limits")
        return result.stdout.decode("utf8", errors="replace")


def extract_cv(path, file_type):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    sections, total, images = [], 0, 0

    def add(location, text, method):
        nonlocal total
        text = "\n".join(" ".join(line.replace("\x00", " ").split()) for line in text.splitlines()).strip()
        total += len(text)
        if total > MAX_TEXT:
            raise DocumentError("CV text exceeds processing limits")
        if text:
            sections.append({"location": location, "text": text, "method": method})

    if file_type == "pdf":
        import pypdfium2 as pdfium
        reader = PdfReader(path, strict=True)
        if reader.is_encrypted:
            raise DocumentError("Encrypted PDFs are unsupported")
        if len(reader.pages) > 200:
            raise DocumentError("CV exceeds the 200-page limit")
        with pdfium.PdfDocument(str(path)) as rendered:
            for index, native in enumerate(reader.pages):
                report("reading", index + 1, len(reader.pages))
                text = native.extract_text() or ""
                add(f"Page {index + 1}", text, "text")
                page = rendered[index]
                try:
                    has_images = any(page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE]))
                    if not has_images:
                        continue
                    images += 1
                    if images > MAX_OCR_IMAGES:
                        raise DocumentError("CV exceeds the 50-image OCR limit")
                    width, height = page.get_size()
                    if width <= 0 or height <= 0 or width * height * 9 > MAX_PIXELS:
                        raise DocumentError("CV page exceeds OCR rendering limits")
                    report("ocr", index + 1, len(reader.pages))
                    bitmap = page.render(scale=3)
                    try:
                        with bitmap.to_pil() as image:
                            recognized = ocr(image)
                    finally:
                        bitmap.close()
                    native_text = " ".join(text.split()).casefold()
                    extra = "\n".join(line for line in recognized.splitlines() if line.strip() and " ".join(line.split()).casefold() not in native_text)
                    add(f"Page {index + 1} OCR", extra, "ocr")
                finally:
                    page.close()
    elif file_type == "docx":
        document = validate_docx(path)
        with ZipFile(path) as archive:
            names = [name for name in archive.namelist() if name == "word/document.xml" or (name.startswith(("word/header", "word/footer")) and name.endswith(".xml"))]
            for name in names:
                node = document if name == "word/document.xml" else ElementTree.fromstring(archive.read(name))
                for index, paragraph in enumerate(node.iter(WORD_NS + "p"), 1):
                    add(f"{Path(name).stem} paragraph {index}", "".join(n.text or "" for n in paragraph.iter(WORD_NS + "t")), "text")
            media = [name for name in archive.namelist() if name.startswith("word/media/") and not name.endswith("/")]
            if len(media) > MAX_OCR_IMAGES:
                raise DocumentError("CV exceeds the 50-image OCR limit")
            report("reading", 1, 1)
            for index, name in enumerate(media, 1):
                report("ocr", index, len(media))
                try:
                    with Image.open(io.BytesIO(archive.read(name))) as image:
                        add(f"Image {index}", ocr(image), "ocr")
                except DocumentError:
                    raise
                except Exception:
                    raise DocumentError("CV contains an unsupported or oversized image; use PNG or JPEG images") from None
    else:
        raise DocumentError("Unsupported CV type")
    if not sections:
        raise DocumentError("No readable CV text found; upload a clearer PDF or DOCX")
    return sections


def main():
    try:
        if sys.platform != "win32":
            import resource
            resource.setrlimit(resource.RLIMIT_AS, (1024 * 1024 * 1024, 1024 * 1024 * 1024))
            resource.setrlimit(resource.RLIMIT_CPU, (120, 120))
        print(json.dumps({"sections": extract_cv(Path(sys.argv[1]), sys.argv[2])}), flush=True)
    except DocumentError as exc:
        print(json.dumps({"error": str(exc)}), flush=True)
    except Exception:
        print(json.dumps({"error": "CV is unreadable or exceeds processing limits"}), flush=True)


if __name__ == "__main__":
    main()
