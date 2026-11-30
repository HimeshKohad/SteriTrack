"""Render a printable final eDHR using only its saved document snapshot."""
from io import BytesIO
from datetime import UTC, datetime
import json
from pathlib import Path
from xml.sax.saxutils import escape

import reportlab
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle


def render_final_pdf(report: dict) -> bytes:
    if report.get('report_metadata', {}).get('state') != 'FINAL':
        raise ValueError('A saved final eDHR is required')
    font_dir = Path(reportlab.__file__).parent / 'fonts'
    # Vera is distributed with ReportLab, so rendering needs no network or OS fonts.
    if 'SteriVera' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('SteriVera', str(font_dir / 'Vera.ttf')))
        pdfmetrics.registerFont(TTFont('SteriVeraBold', str(font_dir / 'VeraBd.ttf')))
        pdfmetrics.registerFontFamily('SteriVera', normal='SteriVera', bold='SteriVeraBold', italic='SteriVera', boldItalic='SteriVeraBold')
    ink, muted, blue = colors.HexColor('#17263b'), colors.HexColor('#5e6b7d'), colors.HexColor('#3269c7')
    styles = {
        'body': ParagraphStyle('body', fontName='SteriVera', fontSize=8.5, leading=13, textColor=ink, spaceAfter=6, alignment=TA_LEFT),
        'small': ParagraphStyle('small', fontName='SteriVera', fontSize=7, leading=10.5, textColor=muted, spaceAfter=4),
        'title': ParagraphStyle('title', fontName='SteriVeraBold', fontSize=22, leading=29, textColor=ink, spaceAfter=10),
        'section': ParagraphStyle('section', fontName='SteriVeraBold', fontSize=11, leading=16, textColor=blue, spaceBefore=16, spaceAfter=8, keepWithNext=True),
        'label': ParagraphStyle('label', fontName='SteriVeraBold', fontSize=8, leading=12, textColor=ink, keepWithNext=True),
        'eventtime': ParagraphStyle('eventtime', fontName='SteriVera', fontSize=7, leading=10.5, textColor=muted, spaceAfter=4, keepWithNext=True),
    }
    def paragraph(value, style='body'):
        return Paragraph(escape(str(value if value is not None else 'Not specified')).replace('\n', '<br/>'), styles[style])

    def timestamp(value):
        if not value:
            return 'Not specified'
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC).strftime('%d %b %Y %H:%M:%S UTC')

    output = BytesIO()
    document = SimpleDocTemplate(output, pagesize=A4, leftMargin=42, rightMargin=42, topMargin=60, bottomMargin=48,
                                 title=report['report_metadata']['report_number'], author='SteriTrack', allowSplitting=True)
    width = A4[0] - 84
    story = [paragraph('FINAL / FICTIONAL PORTFOLIO RECORD', 'small'), paragraph('Electronic Device History Record', 'title'),
             paragraph(report['report_metadata']['report_number']),
             paragraph('This is a fictional demonstration. It is not validated or intended for manufacturing use.', 'small')]

    def section(number, title):
        story.append(paragraph(f'{number:02}. {title}', 'section'))

    def table(rows):
        if not rows:
            story.append(paragraph('No records recorded.', 'small'))
            return
        data = [[paragraph(label, 'label'), paragraph(value)] for label, value in rows]
        grid = LongTable(data, colWidths=[124, width-124], hAlign='LEFT')
        grid.setStyle(TableStyle([
            ('VALIGN', (0,0), (-1,-1), 'TOP'), ('BACKGROUND', (0,0), (0,-1), colors.HexColor('#f3f6fb')),
            ('LINEBELOW', (0,0), (-1,-1), .4, colors.HexColor('#e1e6ee')),
            ('LEFTPADDING', (0,0), (-1,-1), 9), ('RIGHTPADDING', (0,0), (-1,-1), 9),
            ('TOPPADDING', (0,0), (-1,-1), 7), ('BOTTOMPADDING', (0,0), (-1,-1), 5),
        ]))
        story.append(grid)

    metadata = report['report_metadata']
    section(1, 'Process order and document identity')
    table([('Process order', report['order_number']), ('Lifecycle / quality', f"{report['status']} / {report['review_status']}"),
           ('Saved timestamp', timestamp(metadata['generated_at'])), ('Saved by', metadata['created_by']), ('Document version', metadata['version']),
           ('Completed timestamp', timestamp(report.get('completed_at'))), ('Released timestamp', timestamp(report.get('released_at'))),
           ('Current room at capture', report['room_code'])])
    if metadata.get('source') == 'saved_after_release':
        story.append(paragraph('Captured after release from the records available at the saved timestamp.', 'small'))
    story.append(paragraph('Timestamps are displayed in UTC. All cycle parameters are fictional.', 'small'))

    section(2, 'Associated production orders')
    table([(order['order_number'], f"Status: {order['status']} | Planned: {order['planned_quantity']} | Actual: {order['actual_quantity']}")
           for order in report['production_orders']])
    section(3, 'License plates, lots and material genealogy')
    lp_names = {lp['id']: lp['lp_number'] for lp in report['lps']}
    for lp in report['lps']:
        table([('License plate', lp['lp_number']), ('Material / lot', f"{lp['material_code']} / {lp['batch']}"),
               ('Quantity / status', f"{lp['quantity']} {lp['unit']} / {lp['status']}"), ('Expiry', lp.get('expiry_date'))])
        story.append(Spacer(1, 8))
    for transformation in report['transformations']:
        story.append(paragraph(f"{lp_names.get(transformation['lp_id'], transformation['lp_id'])}: {transformation['from_material']} -> {transformation['to_material']}. Same lot {transformation['batch']}; quantity {transformation['quantity']} preserved."))

    section(4, 'Room movement history')
    table([(f"{row['from']} -> {row['to']}", f"{row['actor']} | {timestamp(row['at'])}") for row in report['movement_history']])
    section(5, 'Simulated sterilization attempts')
    for cycle in report['cycle_attempts']:
        table([(f"Attempt {cycle['attempt']}", cycle['outcome']), ('Resource / actor', f"{cycle.get('resource_code', 'STERILIZER-01')} / {cycle.get('actor', 'Not recorded')}"),
               ('Recorded timestamp', timestamp(cycle['occurred_at'])), ('Fictional parameters', cycle['parameters'])])
        if cycle.get('disposition'):
            disposition = cycle['disposition']
            story.append(paragraph(f"QA disposition: {disposition['comments']} | {disposition.get('actor', 'QA Supervisor')} | {timestamp(disposition.get('at'))}"))
        story.append(Spacer(1, 8))

    section(6, 'Versioned operator checklist and correction history')
    for form in report['form_history']:
        story.append(paragraph(f"{form['version_name']} v{form['version_number']} / response revision {form['revision']}", 'label'))
        story.append(paragraph(f"Submitted by {form['submitted_by']} | {timestamp(form['submitted_at'])}", 'eventtime'))
        labels = {field['key']: field['label'] for field in form.get('definition', {}).get('fields', [])}
        table([(labels.get(response['field_key'], response['field_key'].replace('_', ' ').title()), response['value']) for response in form['responses']])
        story.append(Spacer(1, 8))
    section(7, 'Sequential approvals')
    for approval in report['approvals']:
        story.append(paragraph(f"Revision {approval['revision']} | {approval['stage'].replace('_', ' ')} | {approval['decision']}", 'label'))
        story.append(paragraph(f"{approval['actor']} | {timestamp(approval['decided_at'])}", 'eventtime'))
        story.append(paragraph(approval['comments']))
    section(8, 'Audit history')
    for event in report['audit']:
        story.append(paragraph(event['action'].replace('_', ' '), 'label'))
        story.append(paragraph(f"{event['actor']} | {timestamp(event['at'])}", 'eventtime'))
        details = json.loads(event['details'])
        story.append(paragraph(json.dumps(details, ensure_ascii=False, sort_keys=True), 'small'))
        story.append(Spacer(1, 5))
    section(9, 'Source integrity')
    story.append(paragraph('This PDF is rendered from the saved final JSON snapshot. The checksum below identifies the JSON source, not the PDF bytes. It is not an electronic signature.'))
    story.append(paragraph(report['document_integrity']['sha256'], 'small'))

    def decorate(canvas, doc):
        canvas.saveState()
        canvas.setFont('SteriVeraBold', 9)
        canvas.setFillColor(ink)
        canvas.drawString(42, A4[1]-33, 'SteriTrack')
        canvas.setFont('SteriVera', 7)
        canvas.setFillColor(muted)
        canvas.drawRightString(A4[0]-42, A4[1]-33, 'FINAL eDHR / FICTIONAL DEMO')
        canvas.setStrokeColor(colors.HexColor('#dce3ed'))
        canvas.line(42, A4[1]-42, A4[0]-42, A4[1]-42)
        canvas.line(42, 37, A4[0]-42, 37)
        canvas.drawString(42, 24, 'Portfolio demonstration only - not for manufacturing use')
        canvas.drawRightString(A4[0]-42, 24, f'Page {doc.page}')
        canvas.restoreState()

    def stable_canvas(*args, **kwargs):
        # SimpleDocTemplate passes invariant=None; explicitly override it here.
        kwargs['invariant'] = 1
        canvas = Canvas(*args, **kwargs)
        captured = datetime.fromisoformat(metadata['generated_at']).astimezone(UTC)
        date_value = captured.strftime("D:%Y%m%d%H%M%S+00'00'")
        canvas.setDateFormatter(lambda *parts: date_value)
        return canvas

    document.build(story, onFirstPage=decorate, onLaterPages=decorate, canvasmaker=stable_canvas)
    return output.getvalue()
