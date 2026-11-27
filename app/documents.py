from pypdf import PdfReader


def read_pdf(path, limit=24000):
    if path.stat().st_size > 12 * 1024 * 1024:
        raise ValueError("El PDF debe ocupar como máximo 12 MB.")

    parts = []
    remaining = limit
    truncated = False
    with path.open("rb") as file:
        reader = PdfReader(file)
        if reader.is_encrypted:
            raise ValueError("El PDF está protegido con contraseña.")
        for index, page in enumerate(reader.pages):
            if index >= 100:
                truncated = True
                break
            text = page.extract_text().strip()
            if not text:
                continue
            if len(text) > remaining:
                parts.append(text[:remaining])
                truncated = True
                break
            parts.append(text)
            remaining -= len(text)

    text = "\n\n".join(parts)
    if not text.strip():
        raise ValueError("No encontré texto seleccionable en el PDF. Puedes pegarlo en Notas.")
    return text, truncated
