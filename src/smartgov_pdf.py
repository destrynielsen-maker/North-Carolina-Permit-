"""Download official public reports and extract words in PDF document order."""

import json
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

NAMESPACE = '{http://www.w3.org/1999/xhtml}'
SCRIPT = Path(__file__).with_name('smartgov_report.cjs')


def report_pages(xml):
    try:
        return [[(float(word.get('xMin')), word.text or '') for word in page]
                for page in ET.fromstring(xml).iter(NAMESPACE + 'page')]
    except (ET.ParseError, TypeError, ValueError) as exc:
        raise RuntimeError('Report contains unreadable PDF table coordinates') from exc


def download_report(source, *args):
    try:
        pdf = subprocess.run(['node', str(SCRIPT), source, *args], capture_output=True, timeout=60, check=True).stdout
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


def permit_details(source, candidates):
    if not candidates:
        return {'details': [], 'errors': 0}
    try:
        result = subprocess.run(['node', str(SCRIPT), f'{source}_details'], input=json.dumps(candidates).encode(),
                                capture_output=True, timeout=115, check=True)
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise RuntimeError(f'{source.title()} numbered permit details unavailable ({type(exc).__name__})') from exc
