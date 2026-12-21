import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path

from adt.tools.to_markdown import convert_docx_to_md, convert_xlsx_to_md, extract_pdf_fallback

class TestExtractPdfFallback(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.temp_dir_path = Path(self.temp_dir.name)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_file_read_error(self) -> None:
        # File doesn't exist
        missing_file = self.temp_dir_path / "missing.pdf"
        result = extract_pdf_fallback(missing_file)
        self.assertEqual(len(result), 1)
        self.assertTrue(result[0].startswith("[Error reading PDF:"))

    def test_valid_zlib_streams(self) -> None:
        # Create a valid zlib stream containing text
        text_content = b"(Hello World) Tj"
        compressed = zlib.compress(text_content)
        pdf_content = b"stream\n" + compressed + b"\nendstream"

        pdf_file = self.temp_dir_path / "valid.pdf"
        pdf_file.write_bytes(pdf_content)

        result = extract_pdf_fallback(pdf_file)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0], "Hello World")

    def test_valid_zlib_streams_max_pages(self) -> None:
        # Create multiple streams to test max_pages.
        # The function groups chunks into pages.

        pdf_content = b""
        for i in range(5):
            text_content = f"(Page {i}) Tj".encode("latin1")
            compressed = zlib.compress(text_content)
            pdf_content += b"stream\n" + compressed + b"\nendstream\n"

        pdf_file = self.temp_dir_path / "max_pages.pdf"
        pdf_file.write_bytes(pdf_content)

        result = extract_pdf_fallback(pdf_file, max_pages=2)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0], "Page 0")
        self.assertEqual(result[1], "Page 1")

    def test_raw_string_fallback(self) -> None:
        # No streams, just raw text strings
        pdf_content = b"(Some readable text) \x00 (More text)"
        pdf_file = self.temp_dir_path / "raw.pdf"
        pdf_file.write_bytes(pdf_content)

        result = extract_pdf_fallback(pdf_file)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0], "Some readable text More text")

    def test_no_readable_text(self) -> None:
        # Neither streams nor strings
        pdf_content = b"random binary data without any text patterns"
        pdf_file = self.temp_dir_path / "noreadable.pdf"
        pdf_file.write_bytes(pdf_content)

        result = extract_pdf_fallback(pdf_file)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0], "[PDF contains scanned images or encrypted text without readable fonts. Consider installing 'pypdf': pip install pypdf]")


class TestOfficeDocConversions(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.temp_dir_path = Path(self.temp_dir.name)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_xlsx_multirow_and_richtext_shared_strings(self) -> None:
        xlsx_path = self.temp_dir_path / "sample.xlsx"
        shared_strings = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<si><t>Name</t></si>'
            '<si><r><t>Rich </t></r><r><t>Value</t></r></si>'
            '</sst>'
        )
        sheet1 = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData>'
            '<row r="1"><c r="A1" t="s"><v>0</v></c></row>'
            '<row r="2"><c r="A2" t="s"><v>1</v></c></row>'
            '</sheetData>'
            '</worksheet>'
        )
        with zipfile.ZipFile(xlsx_path, "w") as zf:
            zf.writestr("xl/sharedStrings.xml", shared_strings)
            zf.writestr("xl/worksheets/sheet1.xml", sheet1)
        md = convert_xlsx_to_md(xlsx_path)
        self.assertIn("| Name |", md)
        self.assertIn("| Rich Value |", md)

    def test_docx_table_emitted_once(self) -> None:
        docx_path = self.temp_dir_path / "sample.docx"
        doc_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body>'
            '<w:p><w:r><w:t>Intro</w:t></w:r></w:p>'
            '<w:tbl>'
            '<w:tr><w:tc><w:p><w:r><w:t>CellUnique</w:t></w:r></w:p></w:tc></w:tr>'
            '</w:tbl>'
            '</w:body>'
            '</w:document>'
        )
        with zipfile.ZipFile(docx_path, "w") as zf:
            zf.writestr("word/document.xml", doc_xml)
        md = convert_docx_to_md(docx_path)
        self.assertIn("Intro", md)
        self.assertEqual(md.count("CellUnique"), 1)

    def test_xlsx_inlinestr_and_sparse_columns(self) -> None:
        xlsx_path = self.temp_dir_path / "sparse.xlsx"
        sheet1 = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData>'
            '<row r="1"><c r="A1" t="inlineStr"><is><t>ColA</t></is></c><c r="C1" t="inlineStr"><is><t>ColC</t></is></c></row>'
            '</sheetData>'
            '</worksheet>'
        )
        with zipfile.ZipFile(xlsx_path, "w") as zf:
            zf.writestr("xl/worksheets/sheet1.xml", sheet1)
        md = convert_xlsx_to_md(xlsx_path)
        self.assertIn("| ColA |  | ColC |", md)


if __name__ == "__main__":
    unittest.main()
