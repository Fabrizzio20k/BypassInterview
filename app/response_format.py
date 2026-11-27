from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor, QTextDocument, QTextFormat


def render_markdown(markdown):
    if not markdown:
        return ""

    document = QTextDocument()
    font = QFont("Segoe UI")
    font.setPixelSize(16)
    document.setDefaultFont(font)
    features = QTextDocument.MarkdownFeature
    document.setMarkdown(markdown, features.MarkdownDialectGitHub | features.MarkdownNoHTML)
    images = []
    styled_fragments = []
    block = document.begin()
    while block.isValid():
        block_format = block.blockFormat()
        is_code = block_format.nonBreakableLines()
        if is_code:
            block_format.setNonBreakableLines(False)
            block_format.setBackground(QColor("#101b20"))
            block_format.setTopMargin(0)
            block_format.setBottomMargin(0)
            block_format.setTextIndent(8)
            QTextCursor(block).setBlockFormat(block_format)

        fragments = block.begin()
        while not fragments.atEnd():
            fragment = fragments.fragment()
            char_format = fragment.charFormat()
            if char_format.isImageFormat():
                alt = char_format.stringProperty(QTextFormat.Property.ImageAltText)
                images.append((fragment.position(), fragment.length(), alt or "[Imagen]"))
            elif char_format.isAnchor():
                char_format.setForeground(QColor("#9ee8cd"))
                styled_fragments.append((fragment.position(), fragment.length(), char_format))
            elif is_code:
                char_format.setFontFamilies(["Consolas", "Courier New"])
                char_format.setProperty(QTextFormat.Property.FontPixelSize, 14)
                styled_fragments.append((fragment.position(), fragment.length(), char_format))
            fragments += 1
        block = block.next()

    cursor = QTextCursor(document)
    for position, length, char_format in styled_fragments:
        cursor.setPosition(position)
        cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
        cursor.setCharFormat(char_format)
    for position, length, alt in reversed(images):
        cursor.setPosition(position)
        cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(alt, QTextCharFormat())

    return document.toHtml()
