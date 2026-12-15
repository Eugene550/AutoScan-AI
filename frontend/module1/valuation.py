import sys
import math
import sqlite3
from pathlib import Path
from contextlib import closing

# Project paths
PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DB = PROJECT_ROOT / "backend" / "database" / "autoscan.db"

# Allow imports from the team backend
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.fuzzy.fuzzy_engine import AutoScanFuzzyEngine
from backend.fuzzy.pdf_generator import generate_inspection_pdf


VALID_ZONES = ("front", "left", "right", "rear", "upper")

VALID_DEFECTS = (
    "scratch",
    "dent",
    "crack",
    "lamp broken",
    "tire flat",
    "glass shatter",
)


# Retrieve body panels and replacement prices
def get_body_panels(zone_name=None):

    if not BACKEND_DB.is_file():
        raise FileNotFoundError("Backend database was not found.")

    if zone_name is not None:
        zone_name = zone_name.strip().lower()

        if zone_name not in VALID_ZONES:
            raise ValueError("Invalid vehicle zone.")

    # Open the backend database in read-only mode
    db_uri = BACKEND_DB.as_uri() + "?mode=ro"

    with closing(sqlite3.connect(db_uri, uri=True)) as conn:

        conn.row_factory = sqlite3.Row

        query = """
            SELECT
                bp.panel_id,
                z.zone_name,
                bp.panel_name,
                bp.part_value
            FROM body_panels bp
            JOIN zones z ON bp.zone_id = z.zone_id
        """

        if zone_name is not None:
            rows = conn.execute(
                query + " WHERE z.zone_name = ? ORDER BY bp.panel_name",
                (zone_name,)
            ).fetchall()

        else:
            rows = conn.execute(
                query + " ORDER BY z.zone_name, bp.panel_name"
            ).fetchall()

        return [dict(row) for row in rows]


# Retrieve a specific body panel
def get_panel_details(panel_id, zone_name):

    panels = get_body_panels(zone_name)

    for panel in panels:
        if panel["panel_id"] == panel_id:
            return panel

    raise ValueError("Selected body panel does not belong to this zone.")


# Calculate repair cost for one confirmed defect
def calculate_repair_cost(
    zone_name,
    defect_type,
    panel_id,
    surface_area_cm2
):

    zone_name = zone_name.strip().lower()
    defect_type = defect_type.strip().lower()

    if zone_name not in VALID_ZONES:
        raise ValueError("Invalid vehicle zone.")

    if defect_type not in VALID_DEFECTS:
        raise ValueError("Unsupported damage type.")

    surface_area_cm2 = float(surface_area_cm2)

    if (
        not math.isfinite(surface_area_cm2)
        or surface_area_cm2 < 0.1
        or surface_area_cm2 > 500
    ):
        raise ValueError(
            "Damage area must be between 0.1 and 500 cm2."
        )

    panel = get_panel_details(panel_id, zone_name)

    part_value = float(panel["part_value"])

    if not math.isfinite(part_value) or not 100 <= part_value <= 3000:
        raise ValueError("Part value is outside the fuzzy engine range.")

    engine = AutoScanFuzzyEngine()

    result = engine.evaluate_damage(
        defect_type,
        surface_area_cm2,
        part_value
    )

    result.update({
        "zone_name": zone_name,
        "panel_id": panel["panel_id"],
        "panel_name": panel["panel_name"],
        "surface_area_cm2": surface_area_cm2,
        "part_value_rm": part_value,
        "measurement_source": "manual_confirmation"
    })

    return result


# Calculate the total repair cost
def calculate_total_repair_cost(confirmed_defects):

    results = []
    total_min = 0
    total_max = 0

    for defect in confirmed_defects:

        result = calculate_repair_cost(
            zone_name=defect["zone_name"],
            defect_type=defect["defect_type"],
            panel_id=defect["panel_id"],
            surface_area_cm2=defect["surface_area_cm2"]
        )

        results.append(result)

        total_min += result["estimated_cost_min_rm"]
        total_max += result["estimated_cost_max_rm"]

    return {
        "defects": results,
        "defect_count": len(results),
        "total_min_rm": total_min,
        "total_max_rm": total_max,
        "total_cost_range": f"RM {total_min:,.0f} - RM {total_max:,.0f}"
    }


# Generate inspection certificate using confirmed valuation inputs
def create_inspection_certificate(
    plate_number,
    vehicle_model,
    inspection_timestamp,
    confirmed_defects,
    output_filepath
):

    valuation = calculate_total_repair_cost(confirmed_defects)

    pdf_defects = []

    for defect in valuation["defects"]:

        pdf_defects.append({
            "zone_name": defect["zone_name"],
            "panel_name": defect["panel_name"],
            "defect_type": defect["defect_type"].lower(),
            "surface_area": defect["surface_area_cm2"],
            "part_value": defect["part_value_rm"]
        })

    inspection_data = {
        "vehicle_id": plate_number,
        "vehicle_model": vehicle_model,
        "inspection_timestamp": inspection_timestamp,
        "customer_name": "N/A",
        "new_defects": pdf_defects
    }

    return generate_inspection_pdf(
        inspection_data,
        str(output_filepath)
    )


# Standalone integration test
if __name__ == "__main__":

    print("=" * 50)
    print("AUTOSCAN AI - MODULE 4 INTEGRATION TEST")
    print("=" * 50)

    panels = get_body_panels("front")

    print("\nAvailable Front Zone Body Panels:")

    for panel in panels:
        print(
            f'{panel["panel_id"]} | '
            f'{panel["panel_name"]} | '
            f'RM {panel["part_value"]:.2f}'
        )

    bumper = next(
        panel for panel in panels
        if panel["panel_name"] == "front_bumper"
    )

    test_defects = [
        {
            "zone_name": "front",
            "defect_type": "dent",
            "panel_id": bumper["panel_id"],
            "surface_area_cm2": 42.8
        }
    ]

    result = calculate_total_repair_cost(test_defects)

    print("\nSample Repair Cost Estimation:")

    for defect in result["defects"]:
        print("Damage:", defect["defect_type"])
        print("Body Panel:", defect["panel_name"])
        print("Damage Area:", defect["surface_area_cm2"], "cm2")
        print("Part Value: RM", defect["part_value_rm"])
        print("Fuzzy Severity:", defect["severity_level"])
        print("Repair Cost:", defect["cost_range_str"])

    print("\nTotal Estimated Cost:", result["total_cost_range"])

    print("\n[SUCCESS] Module 4 integration test completed.")
