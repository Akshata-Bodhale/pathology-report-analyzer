"""
pdf_utils.py
-------------------------------------------------------------------------
Everything related to turning an uploaded PDF file into plain text lives
here, kept separate from analysis.py (which then reads that text and
looks for markers). Splitting these two concerns means we could later
swap in a different PDF library (say, PyMuPDF) without touching a single
line of the marker-parsing logic.

WHY pdfplumber (viva talking point):
    pdfplumber is built specifically for extracting text (and tables)
    from PDFs while preserving reasonable reading order, which matters
    for lab reports where values often sit in table-like layouts. It's
    pure-Python and easy to install compared to alternatives that need
    system-level dependencies.
-------------------------------------------------------------------------
"""

import pdfplumber


class PDFExtractionError(Exception):
    """
    Raised when we cannot get any usable text out of the uploaded file
    (e.g. it's not really a PDF, it's corrupted, or it's a scanned image
    with no selectable text at all). The UI layer catches this and shows
    a friendly message instead of crashing.
    """
    pass


def extract_text_from_pdf(uploaded_file) -> str:
    """
    Read every page of the given PDF and return all the text joined
    together into one big string.

    Args:
        uploaded_file: a file-like object, typically what Streamlit's
            st.file_uploader() gives us (it behaves like an open file).

    Returns:
        The full extracted text of the PDF, with a blank line inserted
        between pages so multi-page reports don't run words from the
        bottom of one page into the top of the next.

    Raises:
        PDFExtractionError: if the file can't be opened as a PDF, or if
            no text at all could be extracted from any page (this
            usually means the PDF is a scanned image rather than a
            "real"/selectable-text PDF, which is outside the scope of
            this project -- we're not doing OCR).
    """
    try:
        # pdfplumber.open() accepts a file path or a file-like object,
        # which is exactly what Streamlit's uploader gives us.
        with pdfplumber.open(uploaded_file) as pdf:
            page_texts = []
            for page in pdf.pages:
                # extract_text() can return None for a blank/image-only
                # page, so we guard against that before appending.
                text = page.extract_text()
                if text:
                    page_texts.append(text)
    except Exception as exc:
        # pdfplumber/pdfminer can raise several different low-level
        # exception types for a corrupted or non-PDF file; we catch
        # broadly here and re-raise as our own clear error type.
        raise PDFExtractionError(
            "This file could not be read as a PDF. Please make sure you "
            "uploaded a valid, non-password-protected PDF."
        ) from exc

    full_text = "\n\n".join(page_texts).strip()

    if not full_text:
        raise PDFExtractionError(
            "No readable text was found in this PDF. If this is a scanned "
            "image of a report (rather than a digitally generated PDF), "
            "this app can't process it, since it doesn't perform OCR."
        )

    return full_text
