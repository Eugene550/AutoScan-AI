from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def utc_now():
    return datetime.now(timezone.utc)


class Vehicle(db.Model):
    __tablename__ = "vehicles"

    id = db.Column(db.Integer, primary_key=True)
    plate_number = db.Column(db.String(32), unique=True, nullable=False, index=True)
    car_model = db.Column(db.String(100), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utc_now, nullable=False)

    inspections = db.relationship(
        "Inspection",
        back_populates="vehicle",
        cascade="all, delete-orphan",
        order_by="Inspection.created_at.desc()"
    )

    def to_dict(self):
        return {
            "id": self.id,
            "plate_number": self.plate_number,
            "car_model": self.car_model,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Inspection(db.Model):
    __tablename__ = "inspections"

    # Matches the uuid4().hex string generated in app.py
    id = db.Column(db.String(32), primary_key=True)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicles.id"), nullable=False, index=True)
    inspection_type = db.Column(db.String(20), nullable=False)  # "checkout" or "return"
    overall_severity = db.Column(db.Float, default=0.0, nullable=False)
    overall_status = db.Column(db.String(32), default="Pass", nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utc_now, nullable=False)

    vehicle = db.relationship("Vehicle", back_populates="inspections")
    zones = db.relationship(
        "ZoneAssessment",
        back_populates="inspection",
        cascade="all, delete-orphan"
    )

    def to_dict(self):
        return {
            "inspection_id": self.id,
            "plate_number": self.vehicle.plate_number if self.vehicle else None,
            "car_model": self.vehicle.car_model if self.vehicle else None,
            "inspection_type": self.inspection_type,
            "overall_severity": round(self.overall_severity, 2),
            "overall_status": self.overall_status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "zones": [z.to_dict() for z in self.zones],
        }


class ZoneAssessment(db.Model):
    __tablename__ = "zone_assessments"

    id = db.Column(db.Integer, primary_key=True)
    inspection_id = db.Column(
        db.String(32),
        db.ForeignKey("inspections.id"),
        nullable=False,
        index=True
    )
    zone_name = db.Column(db.String(20), nullable=False)  # front, left, right, rear, upper
    accepted_frames = db.Column(db.Integer, default=0, nullable=False)
    rejected_frames = db.Column(db.Integer, default=0, nullable=False)
    annotated_image_path = db.Column(db.String(255), nullable=True)

    inspection = db.relationship("Inspection", back_populates="zones")
    defects = db.relationship(
        "DetectedDefect",
        back_populates="zone_assessment",
        cascade="all, delete-orphan"
    )

    def to_dict(self):
        return {
            "zone": self.zone_name,
            "accepted": self.accepted_frames,
            "rejected": self.rejected_frames,
            "annotated_image_path": self.annotated_image_path,
            "defects": [d.to_dict() for d in self.defects],
        }


class DetectedDefect(db.Model):
    __tablename__ = "detected_defects"

    id = db.Column(db.Integer, primary_key=True)
    zone_assessment_id = db.Column(
        db.Integer,
        db.ForeignKey("zone_assessments.id"),
        nullable=False,
        index=True
    )
    damage_type = db.Column(db.String(50), nullable=False)
    severity_score = db.Column(db.Float, nullable=False)       # 0.00 - 1.00
    severity_tier = db.Column(db.String(20), nullable=False)   # Minor, Moderate, Severe, Critical
    area_percentage = db.Column(db.Float, nullable=False)      # e.g., 1.03 for 1.03%
    internal_confidence = db.Column(db.Float, nullable=False)  # Kept internal; hidden from UI
    is_new_damage = db.Column(db.Boolean, default=False, nullable=False)

    zone_assessment = db.relationship("ZoneAssessment", back_populates="defects")

    def to_dict(self):
        return {
            "damage_type": self.damage_type,
            "severity_score": round(self.severity_score, 2),
            "severity_tier": self.severity_tier,
            "area_percentage": round(self.area_percentage, 2),
            "is_new_damage": self.is_new_damage,
        }