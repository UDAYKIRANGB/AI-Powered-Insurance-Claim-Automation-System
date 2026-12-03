"""Tesseract OCR + regex field extraction for FIR, bills, RC, repair estimates and discharge summaries."""
import logging
import os
import re
from dataclasses import dataclass, field

from apps.claims.models import PHOTO_DOC_TYPES

logger = logging.getLogger(__name__)
FLAGS = re.IGNORECASE


@dataclass
class OCRResult:
    doc_type: str
    raw_text: str = ''
    extracted: dict = field(default_factory=dict)
    confidence: float = 0.0
    warnings: list = field(default_factory=list)
    success: bool = True
    error: str = ''


# ── Tesseract runner (single pass: text and confidence from one image_to_data call) ──
def _prepare(img):
    from PIL import ImageEnhance, ImageFilter, ImageOps
    img = ImageOps.exif_transpose(img).convert('L')
    if img.width < 1000:
        img = img.resize((img.width * 2, img.height * 2))
    return ImageEnhance.Contrast(ImageOps.autocontrast(img)).enhance(1.5).filter(ImageFilter.SHARPEN)


def _ocr_image(img):
    import pytesseract
    data = pytesseract.image_to_data(_prepare(img), output_type=pytesseract.Output.DICT, lang='eng',
                                     config='--oem 3 --psm 6', timeout=60)
    lines, confs = {}, []
    for i, word in enumerate(data['text']):
        word = (word or '').strip()
        if not word:
            continue
        lines.setdefault((data['block_num'][i], data['par_num'][i], data['line_num'][i]), []).append(word)
        try:
            if float(data['conf'][i]) >= 0:
                confs.append(float(data['conf'][i]))
        except ValueError:
            pass
    return '\n'.join(' '.join(w) for _, w in sorted(lines.items())), (sum(confs) / len(confs) / 100 if confs else 0.0)


def run_tesseract(path):
    """Returns (text, confidence 0-1). ('', 0) if Tesseract is unavailable."""
    try:
        from PIL import Image
        if os.path.splitext(path)[1].lower() == '.pdf':
            import pdf2image
            pages = pdf2image.convert_from_path(path, dpi=250, first_page=1, last_page=5)
        else:
            pages = [Image.open(path)]
        results = [_ocr_image(p) for p in pages]
        return '\n'.join(t for t, _ in results), sum(c for _, c in results) / len(results)
    except Exception as exc:                                  # missing binary/library, corrupt file, timeout
        logger.warning('OCR failed for %s: %s', os.path.basename(path), exc)
        return '', 0.0


# ── Extraction helpers ────────────────────────────────────────────────────────────
def first(text, *patterns, group=1):
    for pattern in patterns:
        m = re.search(pattern, text, FLAGS | re.MULTILINE)
        if m and m.group(group).strip():
            return m.group(group).strip()
    return None


def amount(text, *labels):
    for label in labels:
        m = re.search(label + r'\s*[:\-]?\s*(?:Rs\.?|INR|\u20b9)?\s*([\d,]+(?:\.\d{1,2})?)', text, FLAGS)
        if m:
            return float(m.group(1).replace(',', ''))
    return None


DATE = r'(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4})'
REG = r'\b([A-Z]{2}\s?\d{2}\s?[A-Z]{1,3}\s?\d{4})\b'


def extract_fir(t):
    f = {'fir_number': first(t, r'FIR\s*(?:No\.?|Number|#)?\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-/]{3,})', r'Case\s*(?:No\.?|Number)\s*[:\-]?\s*([A-Z0-9\-/]+)'),
         'police_station': first(t, r'(?:Police\s+Station|P\.?S\.?)\s*[:\-]?\s*([A-Za-z ]+?)(?:\n|,|\.)'),
         'incident_date': first(t, r'Date(?:d)?(?:\s+of\s+(?:Occurrence|Incident))?\s*[:\-]?\s*' + DATE),
         'incident_time': first(t, r'(?:Time|At)\s*[:\-]?\s*(\d{1,2}:\d{2}\s*(?:AM|PM|hrs?)?)'),
         'complainant_name': first(t, r'(?:Complainant|Informant)\s*[:\-]?\s*([A-Za-z .]+?)(?:\n|,|S/o|D/o|Age)'),
         'location': first(t, r'(?:Place of Occurrence|Location)\s*[:\-]?\s*([A-Za-z0-9 ,.]+?)(?:\n|Date|Time)'),
         'sections': first(t, r'(?:U/S|Under Section|Sec\.?)\s*([\d ,/A-Za-z]+?)(?:IPC|BNS|CrPC|\n)')}
    f = {k: v for k, v in f.items() if v}
    return f, [m for k, m in (('fir_number', 'FIR number not found'), ('incident_date', 'Incident date not found')) if k not in f]


def extract_bill(t):
    items = [{'description': m.group(1).strip(), 'amount': float(m.group(2).replace(',', ''))}
             for m in re.finditer(r'^([A-Za-z][A-Za-z \-/&()]{3,}?)\s+(?:Rs\.?|\u20b9)?\s*([\d,]+(?:\.\d{2})?)\s*$', t, re.MULTILINE)
             if not re.search(r'total|gst|tax|payable|amount', m.group(1), FLAGS)]
    f = {'hospital_name': first(t, r'^([A-Z][A-Za-z ]+(?:Hospital|Clinic|Medical|Health|Care|Centre|Center)s?)'),
         'bill_number': first(t, r'(?:Bill|Invoice|Receipt)\s*(?:No\.?|Number|#)\s*[:\-]?\s*([A-Z0-9\-/]+)'),
         'patient_name': first(t, r'Patient\s*Name\s*[:\-]?\s*(?:Mr\.?|Mrs\.?|Ms\.?)?\s*([A-Za-z .]+?)(?:\n|Age|DOB|Gender|UHID)'),
         'patient_id': first(t, r'(?:UHID|Patient\s*ID|MRN)\s*[:\-]?\s*([A-Z0-9\-]+)'),
         'admission_date': first(t, r'(?:Admission|Admitted|DOA)\s*(?:Date)?\s*[:\-]?\s*' + DATE),
         'discharge_date': first(t, r'(?:Discharge|Discharged|DOD)\s*(?:Date)?\s*[:\-]?\s*' + DATE),
         'diagnosis': first(t, r'Diagnosis\s*[:\-]?\s*([A-Za-z0-9 ,.\-()]+?)(?:\n|Procedure|Treatment)'),
         'total_amount': amount(t, r'Grand Total', r'Total Amount', r'Total'), 'gst_amount': amount(t, r'GST', r'Tax'),
         'net_payable': amount(t, r'Net Payable', r'Amount Payable', r'Net Amount'), 'line_items': items[:20] or None}
    f = {k: v for k, v in f.items() if v}
    return f, [m for k, m in (('total_amount', 'Total bill amount not detected'), ('patient_name', 'Patient name not found')) if k not in f]


def extract_rc(t):
    reg = first(t, REG, r'Reg(?:istration)?\s*(?:No\.?|Number)\s*[:\-]?\s*([A-Z0-9 ]+)')
    year = first(t, r'(?:Year of Mfg\.?|Manufacturing Year|Mfg\.? Year)\s*[:\-]?\s*(\d{4})')
    cc = first(t, r'(?:Cubic\s*Capacity|Engine\s*Capacity|CC)\s*[:\-]?\s*(\d{2,5})')
    f = {'registration_number': reg.replace(' ', '').upper() if reg else None,
         'owner_name': first(t, r'(?:Registered Owner|Owner(?: Name)?)\s*[:\-]?\s*([A-Za-z .]+?)(?:\n|S/o|D/o|Address)'),
         'make': first(t, r'(?:Maker|Make|Manufacturer)\s*[:\-]?\s*([A-Za-z ]+?)(?:\n|Model)'),
         'model': first(t, r'Model\s*[:\-]?\s*([A-Za-z0-9 \-]+?)(?:\n|Year|CC|Fuel|Colou?r)'),
         'year': int(year) if year else None,
         'engine_number': first(t, r'Engine\s*(?:No\.?|Number)\s*[:\-]?\s*([A-Z0-9]+)'),
         'chassis_number': first(t, r'(?:Chassis\s*(?:No\.?|Number)|VIN)\s*[:\-]?\s*([A-Z0-9]+)'),
         'engine_cc': int(cc) if cc else None, 'fuel_type': first(t, r'Fuel(?:\s*Type)?\s*[:\-]?\s*(Petrol|Diesel|Electric|CNG|LPG|Hybrid)'),
         'color': first(t, r'Colou?r\s*[:\-]?\s*([A-Za-z ]+?)(?:\n|Fuel|Engine|Chassis)'),
         'valid_upto': first(t, r'(?:Valid\s*(?:Upto|Till|Until)|Expiry)\s*[:\-]?\s*' + DATE)}
    f = {k: v for k, v in f.items() if v}
    return f, [m for k, m in (('registration_number', 'Registration number not detected'), ('chassis_number', 'Chassis number not found')) if k not in f]


def extract_estimate(t):
    parts = [{'part_name': m.group(1).strip(), 'total': float(m.group(2).replace(',', ''))}
             for m in re.finditer(r'^([A-Za-z][A-Za-z \-/]{3,}?)\s+(?:Rs\.?|\u20b9)\s*([\d,]+(?:\.\d{2})?)\s*$', t, re.MULTILINE | FLAGS)
             if not re.search(r'total|labou?r|gst|tax', m.group(1), FLAGS)]
    f = {'garage_name': first(t, r'^([A-Z][A-Za-z &]+(?:Motors|Garage|Workshop|Auto|Service\s*Centre|Works))'),
         'estimate_number': first(t, r'(?:Estimate|Job Card|Quotation)\s*(?:No\.?|#)\s*[:\-]?\s*([A-Z0-9\-/]+)'),
         'vehicle_reg': (first(t, REG) or '').replace(' ', '').upper() or None,
         'estimate_date': first(t, r'Date(?:d)?\s*[:\-]?\s*' + DATE), 'parts': parts[:30] or None,
         'labour_charges': amount(t, r'Labou?r(?:\s*Charges?)?'), 'gst_amount': amount(t, r'GST'),
         'total_amount': amount(t, r'Grand\s*Total', r'Total\s*Amount', r'Net\s*Total', r'Total')}
    f = {k: v for k, v in f.items() if v}
    return f, ([] if 'total_amount' in f else ['Total repair cost not detected'])


def extract_discharge(t):
    age = first(t, r'Age\s*[:\-]?\s*(\d{1,3})')
    gender = first(t, r'(?:Gender|Sex)\s*[:\-]?\s*(Male|Female|M|F)\b')
    f = {'hospital_name': first(t, r'^([A-Z][A-Za-z ]+(?:Hospital|Medical|Health|Centre|Center|Clinic)s?)'),
         'patient_name': first(t, r'Patient\s*Name\s*[:\-]?\s*(?:Mr\.?|Mrs\.?|Ms\.?)?\s*([A-Za-z .]+?)(?:\n|Age|DOB|Gender|UHID|IP)'),
         'age': int(age) if age else None, 'gender': ('Male' if gender.upper() in ('M', 'MALE') else 'Female') if gender else None,
         'uhid': first(t, r'(?:UHID|IP\s*No\.?|MRN)\s*[:\-]?\s*([A-Z0-9\-]+)'),
         'admission_date': first(t, r'(?:Date of Admission|Admission Date|DOA)\s*[:\-]?\s*' + DATE),
         'discharge_date': first(t, r'(?:Date of Discharge|Discharge Date|DOD)\s*[:\-]?\s*' + DATE),
         'diagnosis': first(t, r'(?:Final Diagnosis|Diagnosis)\s*[:\-]?\s*([A-Za-z0-9 ,.\-()/]+?)(?:\n\n|Procedure|Surgery|Treatment|Advice)'),
         'procedures': first(t, r'(?:Procedure|Surgery|Operation)(?:\s*Performed)?\s*[:\-]?\s*([A-Za-z0-9 ,.\-()/]+?)(?:\n\n|Findings|Post|Follow)'),
         'doctor_name': first(t, r'(?:Treating\s*(?:Doctor|Surgeon)|Consultant)\s*[:\-]?\s*(?:Dr\.?)?\s*([A-Za-z .]+?)(?:\n|MBBS|MD|MS)')}
    f = {k: v for k, v in f.items() if v}
    return f, [m for k, m in (('diagnosis', 'Diagnosis not clearly detected'),) if k not in f]


EXTRACTORS = {'police_report': extract_fir, 'bills': extract_bill, 'rc_copy': extract_rc, 'repair_estimate': extract_estimate,
              'discharge_summary': extract_discharge}


def process_document(path, doc_type):
    if doc_type in PHOTO_DOC_TYPES:
        return OCRResult(doc_type, confidence=1.0, warnings=['Photos are analysed by AI Vision, not OCR.'])
    text, confidence = run_tesseract(path)
    if not text.strip():
        return OCRResult(doc_type, success=False, error='No text extracted (low quality image or Tesseract not installed).')
    extractor = EXTRACTORS.get(doc_type)
    if not extractor:
        return OCRResult(doc_type, raw_text=text, confidence=confidence)
    fields, warnings = extractor(text)
    return OCRResult(doc_type, raw_text=text, extracted=fields, confidence=confidence, warnings=warnings)


# ── Persisting results onto documents / claims ────────────────────────────────────
def apply_autofill(claim, doc_type, f):
    """Fill only EMPTY claim fields from OCR data. Never overwrite what the claimant entered."""
    wanted = {'police_report': {'police_report_number': 'fir_number'},
              'bills': {'patient_name': 'patient_name', 'hospital_name': 'hospital_name', 'diagnosis': 'diagnosis'},
              'discharge_summary': {'patient_name': 'patient_name', 'hospital_name': 'hospital_name', 'diagnosis': 'diagnosis'}}
    changed = []
    for model_field, key in wanted.get(doc_type, {}).items():
        if f.get(key) and not getattr(claim, model_field):
            setattr(claim, model_field, f[key])
            changed.append(model_field)
    if changed:
        claim.save(update_fields=changed + ['updated_at'])
    return changed


def process_document_record(doc):
    """OCR one stored ClaimDocument once; store the result and auto-fill empty claim fields."""
    if doc.doc_type in PHOTO_DOC_TYPES or doc.is_ai_analyzed:
        return None
    from apps.claims.files import local_path
    with local_path(doc.file) as path:
        result = process_document(path, doc.doc_type)
    doc.ai_analysis = {'success': result.success, 'confidence': round(result.confidence * 100, 1),
                       'extracted': result.extracted, 'warnings': result.warnings, 'error': result.error}
    doc.is_ai_analyzed = True
    doc.save(update_fields=['ai_analysis', 'is_ai_analyzed'])
    filled = apply_autofill(doc.claim, doc.doc_type, result.extracted) if result.success else []
    return {'document': str(doc.pk), 'success': result.success, 'auto_filled': filled}


def process_claim_documents(claim_id):
    from apps.claims.models import ClaimDocument
    docs = ClaimDocument.objects.select_related('claim').filter(claim_id=claim_id, is_ai_analyzed=False).exclude(doc_type__in=PHOTO_DOC_TYPES)
    return [r for r in (process_document_record(d) for d in docs) if r]
