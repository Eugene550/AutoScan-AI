import os
from datetime import datetime, timezone, timedelta
from xml.sax.saxutils import escape

try:
    from zoneinfo import ZoneInfo
    MY_TZ = ZoneInfo("Asia/Kuala_Lumpur")
except Exception:
    MY_TZ = timezone(timedelta(hours=8))

from reportlab.lib.pagesizes import A4
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle
)
from reportlab.lib.styles import (
    getSampleStyleSheet,
    ParagraphStyle
)
from reportlab.lib import colors

from .fuzzy_engine import AutoScanFuzzyEngine


def format_timestamp(timestamp):
    try:
        if isinstance(timestamp, datetime):
            dt = timestamp
        else:
            dt = datetime.fromisoformat(
                str(timestamp).replace("Z", "+00:00")
            )

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)

        dt = dt.astimezone(MY_TZ)
        return dt.strftime("%d %B %Y, %I:%M %p MYT")

    except (ValueError, TypeError):
        return str(timestamp)


def generate_inspection_pdf(
    inspection_data: dict,
    output_filepath: str
):
    fuzzy_engine = AutoScanFuzzyEngine()

    # Ensure output directory exists
    out_dir = os.path.dirname(output_filepath)

    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    # Document configuration
    doc = SimpleDocTemplate(
        output_filepath,
        pagesize=A4,
        rightMargin=30,
        leftMargin=30,
        topMargin=40,
        bottomMargin=30
    )

    styles = getSampleStyleSheet()
    elements = []

    # AutoScan AI theme colours
    navy = colors.HexColor("#0F172A")
    amber = colors.HexColor("#F59E0B")
    light_gray = colors.HexColor("#F1F5F9")
    muted = colors.HexColor("#64748B")
    border = colors.HexColor("#CBD5E1")
    green = colors.HexColor("#166534")
    light_green = colors.HexColor("#DCFCE7")

    # Custom styles
    title_style = ParagraphStyle(
        name="CertificateTitle",
        parent=styles["Heading1"],
        alignment=1,
        fontSize=18,
        leading=23,
        textColor=navy,
        spaceAfter=8
    )

    subtitle_style = ParagraphStyle(
        name="CertificateSubtitle",
        parent=styles["Normal"],
        alignment=1,
        fontSize=10,
        leading=14,
        textColor=muted
    )

    section_style = ParagraphStyle(
        name="SectionHeading",
        parent=styles["Heading2"],
        fontSize=13,
        leading=17,
        textColor=navy,
        spaceAfter=10
    )

    cell_style = ParagraphStyle(
        name="TableCell",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
        alignment=1
    )

    header_style = ParagraphStyle(
        name="TableHeader",
        parent=cell_style,
        fontName="Helvetica-Bold",
        textColor=colors.white
    )

    metadata_style = ParagraphStyle(
        name="MetadataStyle",
        parent=styles["Normal"],
        fontSize=10,
        leading=15,
        textColor=navy
    )

    no_damage_style = ParagraphStyle(
        name="NoDamageStyle",
        parent=cell_style,
        fontSize=10,
        leading=15,
        textColor=green,
        fontName="Helvetica-Bold"
    )

    total_style = ParagraphStyle(
        name="TotalStyle",
        parent=styles["Heading2"],
        fontSize=15,
        leading=20,
        textColor=navy,
        alignment=1
    )

    disclaimer_style = ParagraphStyle(
        name="DisclaimerStyle",
        parent=styles["Normal"],
        fontSize=9,
        leading=14,
        textColor=muted
    )

    def cell(value):
        return Paragraph(
            escape(str(value)),
            cell_style
        )

    # ==========================================
    # 1. CERTIFICATE HEADER
    # ==========================================

    elements.append(
        Paragraph(
            '<b>AUTOSCAN <font color="#F59E0B">'
            'AI</font></b>',
            title_style
        )
    )

    elements.append(
        Paragraph(
            "<b>VEHICLE INSPECTION CERTIFICATE</b>",
            title_style
        )
    )

    elements.append(
        Paragraph(
            "Automated YOLO-Fuzzy Damage Assessment "
            "&amp; Cost Estimation",
            subtitle_style
        )
    )

    elements.append(Spacer(1, 15))

    header_line = Table(
        [[""]],
        colWidths=[525],
        rowHeights=[4]
    )

    header_line.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), amber)
    ]))

    elements.append(header_line)
    elements.append(Spacer(1, 20))

    # ==========================================
    # 2. VEHICLE INFORMATION
    # ==========================================

    timestamp = inspection_data.get(
        "inspection_timestamp",
        datetime.now(MY_TZ).isoformat()
    )

    formatted_timestamp = format_timestamp(timestamp)

    vehicle_id = escape(str(
        inspection_data.get("vehicle_id", "N/A")
    ))

    vehicle_model = escape(str(
        inspection_data.get("vehicle_model", "N/A")
    ))

    customer_name = escape(str(
        inspection_data.get("customer_name", "N/A")
    ))

    meta_data = [
        [
            Paragraph(
                f"<b>Vehicle Plate No:</b> {vehicle_id}",
                metadata_style
            ),
            Paragraph(
                f"<b>Inspection Time:</b><br/>"
                f"{escape(formatted_timestamp)}",
                metadata_style
            )
        ],
        [
            Paragraph(
                f"<b>Car Model:</b> {vehicle_model}",
                metadata_style
            ),
            Paragraph(
                f"<b>Customer:</b> {customer_name}",
                metadata_style
            )
        ]
    ]

    meta_table = Table(
        meta_data,
        colWidths=[262.5, 262.5]
    )

    meta_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), light_gray),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("BOX", (0, 0), (-1, -1), 0.5, border)
    ]))

    elements.append(meta_table)
    elements.append(Spacer(1, 25))

    # ==========================================
    # 3. DAMAGE AND FUZZY COST VALUATION
    # ==========================================

    elements.append(
        Paragraph(
            "Newly Incurred or Worsened Damage "
            "&amp; Fuzzy Cost Valuation",
            section_style
        )
    )

    headers = [
        "Car Zone",
        "Body Panel",
        "Defect",
        "Area (cm²)",
        "Part Value (RM)",
        "Severity",
        "Est. Cost Range"
    ]

    table_data = [
        [
            Paragraph(header, header_style)
            for header in headers
        ]
    ]

    total_min_rm = 0.0
    total_max_rm = 0.0

    new_defects = inspection_data.get(
        "new_defects", []
    )

    if not new_defects:

        table_data.append([
            Paragraph(
                "No new or worsened exterior damage "
                "was flagged for this inspection.",
                no_damage_style
            ),
            "", "", "", "", "", ""
        ])

    else:

        for item in new_defects:

            # Existing fuzzy engine calculation
            eval_res = fuzzy_engine.evaluate_damage(
                defect_type_str=item["defect_type"],
                surface_area_cm2=item.get(
                    "surface_area",
                    item.get("surface_area_cm2")
                ),
                part_value_rm=item.get(
                    "part_value",
                    item.get("part_replacement_value_rm")
                )
            )

            total_min_rm += eval_res[
                "estimated_cost_min_rm"
            ]

            total_max_rm += eval_res[
                "estimated_cost_max_rm"
            ]

            panel_display = item.get(
                "panel_name",
                item.get("panel", "N/A")
            ).replace("_", " ").title()

            zone_display = item.get(
                "zone_name",
                item.get("zone", "N/A")
            ).capitalize()

            table_data.append([
                cell(zone_display),
                cell(panel_display),
                cell(eval_res["defect_type"]),
                cell(
                    f"{eval_res['surface_area_cm2']:.1f}"
                ),
                cell(
                    f"{eval_res['part_value_rm']:.0f}"
                ),
                cell(eval_res["severity_level"]),
                cell(eval_res["cost_range_str"])
            ])

    # Damage table
    damage_table = Table(
        table_data,
        colWidths=[55, 90, 60, 60, 65, 65, 100],
        repeatRows=1
    )

    table_commands = [
        ("BACKGROUND", (0, 0), (-1, 0), navy),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("GRID", (0, 0), (-1, -1), 0.5, border)
    ]

    if not new_defects:

        # Merge all seven columns for no-damage message
        table_commands.extend([
            ("SPAN", (0, 1), (-1, 1)),
            ("BACKGROUND", (0, 1), (-1, 1), light_green),
            ("TOPPADDING", (0, 1), (-1, 1), 15),
            ("BOTTOMPADDING", (0, 1), (-1, 1), 15)
        ])

    else:

        table_commands.append(
            (
                "ROWBACKGROUNDS",
                (0, 1),
                (-1, -1),
                [colors.white, light_gray]
            )
        )

    damage_table.setStyle(
        TableStyle(table_commands)
    )

    elements.append(damage_table)
    elements.append(Spacer(1, 25))

    # ==========================================
    # 4. TOTAL ESTIMATED REPAIR COST
    # ==========================================

    if total_min_rm == 0 and total_max_rm == 0:

        total_str = "RM 0.00"

    else:

        total_str = (
            f"RM {total_min_rm:,.0f} "
            f"- RM {total_max_rm:,.0f}"
        )

    summary_data = [
        [
            Paragraph(
                "<b>TOTAL ESTIMATED REPAIR COST</b>",
                total_style
            )
        ],
        [
            Paragraph(
                f"<b>{total_str}</b>",
                total_style
            )
        ]
    ]

    summary_table = Table(
        summary_data,
        colWidths=[525]
    )

    summary_table.setStyle(TableStyle([
        (
            "BACKGROUND",
            (0, 0),
            (-1, -1),
            colors.HexColor("#FEF3C7")
        ),
        ("BOX", (0, 0), (-1, -1), 1, amber),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10)
    ]))

    elements.append(summary_table)
    elements.append(Spacer(1, 25))

    # ==========================================
    # 5. DISCLAIMER
    # ==========================================

    elements.append(
        Paragraph(
            "<b>Important Notice</b>",
            section_style
        )
    )

    elements.append(
        Paragraph(
            "This certificate is generated by AutoScan AI "
            "using AI-assisted vehicle damage detection and "
            "Mamdani fuzzy logic cost estimation. Reference "
            "part values and damage surface areas are automatically "
            "estimated from AI zone analysis. The estimated "
            "repair costs are indicative only and do not "
            "constitute a final repair quotation. Actual "
            "repair costs may vary depending on vehicle "
            "condition, replacement parts, labour charges "
            "and professional workshop assessment.",
            disclaimer_style
        )
    )

    elements.append(Spacer(1, 25))

    # ==========================================
    # 6. FOOTER
    # ==========================================

    elements.append(
        Paragraph(
            "AutoScan AI | Workshop II | Group 5",
            subtitle_style
        )
    )

    elements.append(
        Paragraph(
            "Intelligent Vehicle Damage Inspection System",
            subtitle_style
        )
    )

    # Generate PDF
    doc.build(elements)

    return output_filepath


# ==========================================
# STANDALONE PDF GENERATION TEST
# ==========================================

if __name__ == "__main__":

    sample_payload = {
        "vehicle_id": "MCB 8821",
        "vehicle_model": "Perodua Ativa 1.0 AV",
        "customer_name": "Mohamad Syukri",
        "inspection_timestamp": "2026-11-18T10:15:00+08:00",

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

    output_pdf = os.path.join(
        "shared_outputs",
        "sample_inspection_report.pdf"
    )

    saved_path = generate_inspection_pdf(
        sample_payload,
        output_pdf
    )

    print(
        f"Sample PDF successfully generated at: "
        f"{os.path.abspath(saved_path)}"
    )