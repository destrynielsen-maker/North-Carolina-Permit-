"""Download official public reports and extract words in PDF document order."""

from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

NAMESPACE = '{http://www.w3.org/1999/xhtml}'


def report_pages(xml):
    try:
        return [[(float(word.get('xMin')), word.text or '') for word in page]
                for page in ET.fromstring(xml).iter(NAMESPACE + 'page')]
    except (ET.ParseError, TypeError, ValueError) as exc:
        raise RuntimeError('Report contains unreadable PDF table coordinates') from exc


def download_report(source, *args):
    script = Path(__file__).with_name('smartgov_report.cjs')
    try:
        pdf = subprocess.run(['node', str(script), source, *args], capture_output=True, timeout=60, check=True).stdout
    except (subprocess.SubprocessError, OSError) as exc:
        stderr = getattr(exc, 'stderr', None)
        detail = stderr.decode(errors='replace').splitlines()[0][:120] if stderr else type(exc).__name__
        raise RuntimeError(f'Public SmartGov report download failed ({detail})') from exc
    if not pdf.startswith(b'%PDF-'):
        raise RuntimeError('Public SmartGov report download returned no PDF')
    try:
        return subprocess.run(['pdftotext', '-raw', '-bbox', '-', '-'], input=pdf,
                              capture_output=True, timeout=12, check=True).stdout
    except FileNotFoundError as exc:
        raise RuntimeError('PDF conversion tool pdftotext is unavailable') from exc
    except (subprocess.SubprocessError, OSError) as exc:
        raise RuntimeError(f'SmartGov PDF conversion failed ({type(exc).__name__})') from exc
