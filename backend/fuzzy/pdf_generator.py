import os
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from .fuzzy_engine import AutoScanFuzzyEngine

def generate_inspection_pdf(inspection_data: dict, output_filepath: str):
    fuzzy_engine = AutoScanFuzzyEngine()
    
    # Ensure directory exists
    out_dir = os.path.dirname(output_filepath)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    
    doc = SimpleDocTemplate(output_filepath, pagesize=A4, rightMargin=30, leftMargin=30, topMargin=40, bottomMargin=30)
    styles = getSampleStyleSheet()
    elements = []

    # Title
    title_style = ParagraphStyle(name="TitleStyle", parent=styles['Heading1'], alignment=1, fontSize=16, spaceAfter=10)
    elements.append(Paragraph("<b>AUTOSCAN AI - VEHICLE INSPECTION CERTIFICATE</b>", title_style))
    elements.append(Paragraph("<i>Automated YOLO-Fuzzy Damage Assessment & Cost Estimation</i>", styles['Normal']))
    elements.append(Spacer(1, 20))

    # 1. Metadata Section
    timestamp = inspection_data.get("inspection_timestamp", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    meta_data = [
        [f"Vehicle Plate No: {inspection_data.get('vehicle_id', 'N/A')}", f"Inspection Time: {timestamp}"],
        [f"Car Model: {inspection_data.get('vehicle_model', 'N/A')}", f"Customer: {inspection_data.get('customer_name', 'N/A')}"]
    ]
    meta_table = Table(meta_data, colWidths=[260, 260])
    meta_table.setStyle(TableStyle([
        ('FONTNAME', (0,0), (-1,-1), 'Helvetica'),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8)
    ]))
    elements.append(meta_table)
    elements.append(Spacer(1, 20))

    # 2. Defect Table
    elements.append(Paragraph("<b>Newly Incurred Damage & Fuzzy Cost Valuation</b>", styles['Heading2']))
    elements.append(Spacer(1, 10))

    table_data = [["Car Zone", "Body Panel", "Defect", "Area (cm2)", "Part Val", "Severity", "Est. Cost Range"]]
    total_min_rm = 0.0
    total_max_rm = 0.0

    new_defects = inspection_data.get("new_defects", [])
    if not new_defects:
        table_data.append(["No newly incurred exterior damage detected.", "", "", "", "", "", ""])
    else:
        for item in new_defects:
            eval_res = fuzzy_engine.evaluate_damage(
                defect_type_str=item["defect_type"],
                surface_area_cm2=item.get("surface_area", item.get("surface_area_cm2")),
                part_value_rm=item.get("part_value", item.get("part_replacement_value_rm"))
            )
            total_min_rm += eval_res["estimated_cost_min_rm"]
            total_max_rm += eval_res["estimated_cost_max_rm"]

            panel_display = item.get("panel_name", item.get("panel", "N/A")).replace("_", " ").title()
            zone_display = item.get("zone_name", item.get("zone", "N/A")).capitalize()

            table_data.append([
                zone_display,
                panel_display,
                eval_res["defect_type"],
                f"{eval_res['surface_area_cm2']}",
                f"RM {eval_res['part_value_rm']:.0f}",
                eval_res["severity_level"],
                eval_res["cost_range_str"]
            ])

    t = Table(table_data, colWidths=[65, 75, 55, 60, 55, 65, 100])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#DCE6F2")),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.black),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 10),
        ('BACKGROUND', (0, 1), (-1, -1), colors.white),
        ('GRID', (0, 0), (-1, -1), 1, colors.black)
    ]))
    elements.append(t)
    elements.append(Spacer(1, 20))

    # 3. Total Summary
    total_str = f"TOTAL ESTIMATED REPAIR COST RANGE: RM {total_min_rm:.0f} - RM {total_max_rm:.0f}"
    elements.append(Paragraph(f"<b>{total_str}</b>", styles['Heading3']))
    
    # Generate PDF
    doc.build(elements)
    return output_filepath

if __name__ == "__main__":
    # Dummy payload simulating YOLO + DB Integration
    sample_payload = {
        "vehicle_id": "MCB 8821",
        "vehicle_model": "Perodua Ativa 1.0 AV",
        "customer_name": "Mohamad Syukri",
        "inspection_timestamp": "2026-11-18 10:15:00",
        "new_defects": [
            {
                "zone": "Front",
                "panel": "Front Bumper",
                "part_replacement_value_rm": 450.00,
                "defect_type": "scratch",
                "surface_area_cm2": 45.0
            },
            {
                "zone": "Left Side",
                "panel": "Front Left Door",
                "part_replacement_value_rm": 850.00,
                "defect_type": "dent",
                "surface_area_cm2": 180.0
            },
            {
                "zone": "Rear",
                "panel": "Tail Light",
                "part_replacement_value_rm": 320.00,
                "defect_type": "crack",
                "surface_area_cm2": 32.0
            }
        ]
    }

    output_pdf = os.path.join("shared_outputs", "sample_inspection_report.pdf")
    saved_path = generate_inspection_pdf(sample_payload, output_pdf)
    print(f"Sample PDF successfully generated at: {os.path.abspath(saved_path)}")
