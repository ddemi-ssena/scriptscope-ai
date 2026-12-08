import io

import pytest
from pypdf import PdfWriter

from src.web.uploads import MAX_UPLOAD_BYTES, UploadError, safe_stem, upload_text


def text_pdf(*lines: str) -> bytes:
    """A one-page PDF with a text layer, built by hand with a correct xref table."""
    content = "BT /F1 12 Tf 72 720 Td 14 TL " + " ".join(f"({line}) Tj T*" for line in lines) + " ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def blank_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_utf8_text():
    assert upload_text("draft.TXT", "INT. CAF\u00c9 - DAY\n".encode("utf-8")) == "INT. CAF\u00c9 - DAY\n"


def test_non_utf8_text_is_refused():
    with pytest.raises(UploadError, match="not UTF-8"):
        upload_text("draft.txt", "INT. CAF\u00c9 - DAY".encode("latin-1"))


def test_pdf_text_layer():
    text = upload_text("draft.pdf", text_pdf("INT. KITCHEN - NIGHT", "Anna cooks."))
    assert "INT. KITCHEN - NIGHT" in text and "Anna cooks." in text


def test_pdf_without_text_is_refused():
    with pytest.raises(UploadError, match="scanned PDFs are not supported"):
        upload_text("scan.pdf", blank_pdf())


def test_corrupt_pdf_is_refused():
    with pytest.raises(UploadError, match="could not be read"):
        upload_text("broken.pdf", b"%PDF-1.4 not really")


def test_wrong_extension_and_size_limit():
    with pytest.raises(UploadError, match=r"\.txt or \.pdf"):
        upload_text("draft.docx", b"x")
    with pytest.raises(UploadError, match="larger than 5 MB"):
        upload_text("draft.txt", b"x" * (MAX_UPLOAD_BYTES + 1))


@pytest.mark.parametrize("name, stem", [
    ("My Draft!.txt", "My Draft_"),
    ("../../etc/passwd.txt", "passwd"),
    ("C:\\Users\\x\\film.pdf", "film"),
    ("  .txt", "script"),
    ("!!!.txt", "___"),
    ("\u00e7\u00f6z\u00fcm.txt", "__z_m"),
    ("a" * 200 + ".txt", "a" * 80),
])
def test_safe_stem(name, stem):
    assert safe_stem(name) == stem
