import unittest

from PySide6.QtGui import QGuiApplication, QTextDocument

from app.response_format import render_markdown


class ResponseFormatTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QGuiApplication.instance() or QGuiApplication([])

    def test_formats_an_open_code_block_while_streaming(self):
        result = render_markdown("## Ejemplo\n\n```python\nif value:\n    return value")
        document = QTextDocument()
        document.setHtml(result)
        self.assertIn("<h2", result)
        self.assertIn("background-color:#101b20", result)
        self.assertIn("    return value", document.toPlainText())
        self.assertNotIn("```", document.toPlainText())

    def test_renders_tables_without_loading_model_supplied_images(self):
        result = render_markdown(
            "| Operación | Tiempo |\n|---|---|\n| Buscar | O(h) |"
            "\n\n![Diagrama](https://example.invalid/image.png)"
        )
        self.assertIn("<table", result)
        self.assertIn("Diagrama", result)
        self.assertNotIn("<img", result)
        self.assertNotIn("example.invalid", result)
