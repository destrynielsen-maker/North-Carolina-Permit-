"""Read positioned PDF words with Poppler's bounding box output."""

import subprocess
import xml.etree.ElementTree as ET


def pdf_words(pdf):
    if not pdf.startswith(b'%PDF-'):
        raise RuntimeError('The source did not return a PDF')
    try:
        xml = subprocess.run(['pdftotext', '-bbox-layout', '-', '-'], input=pdf, capture_output=True,
                             timeout=12, check=True).stdout
        return ET.fromstring(xml).findall('.//{*}page')
    except (OSError, subprocess.SubprocessError, ET.ParseError) as exc:
        raise RuntimeError('The PDF could not be converted to text') from exc


def page_lines(page):
    words = sorted((float(word.attrib['yMin']), float(word.attrib['xMin']), word.text or '')
                   for word in page.findall('.//{*}word'))
    lines = []
    for y, x, word in words:
        if not lines or y - lines[-1][0] > 2:
            lines.append((y, []))
        lines[-1][1].append((x, word))
    return [(y, sorted(items)) for y, items in lines]
