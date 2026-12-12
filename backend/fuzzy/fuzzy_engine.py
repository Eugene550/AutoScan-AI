import numpy as np
import skfuzzy as fuzz
from skfuzzy import control as ctrl


class AutoScanFuzzyEngine:
    def __init__(self):
        # 1. Define Universes of Discourse (Crisp Ranges)
        self.area = ctrl.Antecedent(np.arange(0, 501, 1), 'surface_area_cm2')
        self.defect = ctrl.Antecedent(np.arange(0, 11, 1), 'defect_type_score')
        self.part_val = ctrl.Antecedent(np.arange(100, 3050, 50), 'part_value_rm')

        # Output: Percentage of the part replacement cost required for repair (0% to 100%)
        self.cost_factor = ctrl.Consequent(np.arange(0, 101, 1), 'repair_cost_factor')

        # 2. Define Fuzzy Membership Functions
        # Surface Area (cm2)
        self.area['small'] = fuzz.trapmf(self.area.universe, [0, 0, 25, 100])
        self.area['medium'] = fuzz.trimf(self.area.universe, [60, 180, 300])
        self.area['large'] = fuzz.trapmf(self.area.universe, [220, 350, 500, 500])

        # Defect Type Severity across all 6 CarDD classes:
        # scratch=2.5, dent=5.0, tire flat=6.0, crack=7.5, lamp broken=8.5, glass shatter=9.5
        self.defect['cosmetic_scratch'] = fuzz.trimf(self.defect.universe, [0, 2.5, 4.5])
        self.defect['panel_dent_or_tire'] = fuzz.trimf(self.defect.universe, [3.5, 5.5, 7.0])
        self.defect['structural_crack'] = fuzz.trimf(self.defect.universe, [6.0, 7.5, 8.8])
        self.defect['critical_breakage'] = fuzz.trapmf(self.defect.universe, [8.0, 9.0, 10.0, 10.0])

        # Car Part Replacement Value (RM)
        self.part_val['economy'] = fuzz.trapmf(self.part_val.universe, [100, 100, 500, 1000])
        self.part_val['standard'] = fuzz.trimf(self.part_val.universe, [700, 1500, 2300])
        self.part_val['premium'] = fuzz.trapmf(self.part_val.universe, [1800, 2500, 3000, 3000])

        # Output: Repair Cost Factor (% of part replacement value)
        self.cost_factor['very_low'] = fuzz.trimf(self.cost_factor.universe, [0, 10, 25])
        self.cost_factor['low'] = fuzz.trimf(self.cost_factor.universe, [15, 30, 45])
        self.cost_factor['moderate'] = fuzz.trimf(self.cost_factor.universe, [35, 50, 65])
        self.cost_factor['high'] = fuzz.trimf(self.cost_factor.universe, [55, 75, 90])
        self.cost_factor['total_replace'] = fuzz.trapmf(self.cost_factor.universe, [80, 92, 100, 100])

        # 3. Define the Mamdani IF-THEN Rule Base (Rules R1 to R12)
        rules = [
            # Scratch rules (scale with surface area)
            ctrl.Rule(self.defect['cosmetic_scratch'] & self.area['small'], self.cost_factor['very_low']),
            ctrl.Rule(self.defect['cosmetic_scratch'] & self.area['medium'], self.cost_factor['low']),
            ctrl.Rule(self.defect['cosmetic_scratch'] & self.area['large'], self.cost_factor['moderate']),

            # Dent & Tire Flat rules (scale with area and part value)
            ctrl.Rule(self.defect['panel_dent_or_tire'] & self.area['small'], self.cost_factor['low']),
            ctrl.Rule(self.defect['panel_dent_or_tire'] & self.area['medium'] & (self.part_val['economy'] | self.part_val['standard']), self.cost_factor['moderate']),
            ctrl.Rule(self.defect['panel_dent_or_tire'] & self.area['medium'] & self.part_val['premium'], self.cost_factor['high']),
            ctrl.Rule(self.defect['panel_dent_or_tire'] & self.area['large'], self.cost_factor['high']),

            # Crack rules (often require part replacement at medium/large size)
            ctrl.Rule(self.defect['structural_crack'] & self.area['small'], self.cost_factor['moderate']),
            ctrl.Rule(self.defect['structural_crack'] & self.area['medium'], self.cost_factor['high']),
            ctrl.Rule(self.defect['structural_crack'] & self.area['large'], self.cost_factor['total_replace']),

            # Lamp Broken & Glass Shatter rules (safety-critical -> near-full/full part replacement)
            ctrl.Rule(self.defect['critical_breakage'] & self.area['small'], self.cost_factor['high']),
            ctrl.Rule(self.defect['critical_breakage'] & (self.area['medium'] | self.area['large']), self.cost_factor['total_replace']),
        ]

        # 4. Build Control System
        self.cost_ctrl = ctrl.ControlSystem(rules)
        self.simulator = ctrl.ControlSystemSimulation(self.cost_ctrl)

        # Exact 6 class names matching schema.sql and CarDD data.yaml
        self.defect_type_map = {
            "scratch": 2.5,
            "dent": 5.0,
            "tire flat": 6.0,
            "crack": 7.5,
            "lamp broken": 8.5,
            "glass shatter": 9.5,
        }

    def evaluate_damage(self, defect_type_str: str, surface_area_cm2: float, part_value_rm: float) -> dict:
        key = defect_type_str.strip().lower()
        if key not in self.defect_type_map:
            raise ValueError(f"Unsupported defect_type '{defect_type_str}'. Expected one of: {list(self.defect_type_map.keys())}")

        clamped_area = float(np.clip(surface_area_cm2, 0.1, 500.0))
        clamped_part_val = float(np.clip(part_value_rm, 100.0, 3000.0))
        defect_score = self.defect_type_map[key]

        # Feed crisp inputs into Fuzzy Simulator
        self.simulator.input['surface_area_cm2'] = clamped_area
        self.simulator.input['defect_type_score'] = defect_score
        self.simulator.input['part_value_rm'] = clamped_part_val

        # Defuzzify (Centroid method)
        self.simulator.compute()
        factor_pct = float(self.simulator.output['repair_cost_factor'])

        # Determine human-readable Severity Label
        if factor_pct < 30:
            severity_label = "Minor"
        elif factor_pct < 65:
            severity_label = "Moderate"
        else:
            severity_label = "Severe"

        # Calculate Base Repair Cost and create a +/- 12% range (minimum RM 50)
        base_cost_rm = (factor_pct / 100.0) * clamped_part_val
        min_cost_rm = max(50.0, round(base_cost_rm * 0.88, -1))
        max_cost_rm = max(80.0, round(base_cost_rm * 1.12, -1))

        return {
            "defect_type": key.title(),
            "surface_area_cm2": round(clamped_area, 2),
            "part_value_rm": round(clamped_part_val, 2),
            "fuzzy_severity_factor_pct": round(factor_pct, 2),
            "severity_level": severity_label,
            "estimated_cost_min_rm": min_cost_rm,
            "estimated_cost_max_rm": max_cost_rm,
            "cost_range_str": f"RM {min_cost_rm:.0f} - {max_cost_rm:.0f}"
        }


if __name__ == "__main__":
    engine = AutoScanFuzzyEngine()
    for cls, area, val in [
        ("scratch", 45.0, 450.0),
        ("dent", 150.0, 850.0),
        ("tire flat", 80.0, 350.0),
        ("crack", 60.0, 450.0),
        ("lamp broken", 90.0, 550.0),
        ("glass shatter", 250.0, 650.0),
    ]:
        res = engine.evaluate_damage(cls, area, val)
        print(f"{res['defect_type']:15s} -> {res['severity_level']:8s} | {res['cost_range_str']}")