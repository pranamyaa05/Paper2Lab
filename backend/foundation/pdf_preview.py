"""Bounded, disposable PDFium subprocess. Input PDF bytes; output PNG bytes."""
import sys
import pypdfium2 as pdfium


def main():
    data = sys.stdin.buffer.read(8 * 1024 * 1024 + 1)
    if len(data) > 8 * 1024 * 1024:
        return 2
    try:
        with pdfium.PdfDocument(data) as document:
            if not 1 <= len(document) <= 20:
                return 2
            with document[0] as page:
                width, height = page.get_size()
                if min(width, height) <= 0 or max(width, height) > 20000:
                    return 2
                with page.render(scale=min(2, 1536 / max(width, height))) as bitmap:
                    image = bitmap.to_pil().convert('RGB')
                    # Page count is a short textual header, then a canonical PNG.
                    sys.stdout.buffer.write(f'{len(document)}\n'.encode())
                    image.save(sys.stdout.buffer, format='PNG')
        return 0
    except (pdfium.PdfiumError, ValueError, OSError):
        return 2


if __name__ == '__main__':
    sys.exit(main())
