PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS vehicles (
    vehicle_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    plate_number  TEXT NOT NULL UNIQUE,
    make          TEXT NOT NULL,
    model         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS inspections (
    inspection_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id       INTEGER NOT NULL,
    inspection_type  TEXT NOT NULL CHECK (inspection_type IN ('checkout', 'return')),
    inspected_at     TEXT NOT NULL DEFAULT (datetime('now')),
    previous_inspection_id INTEGER,
    FOREIGN KEY (vehicle_id) REFERENCES vehicles(vehicle_id),
    FOREIGN KEY (previous_inspection_id) REFERENCES inspections(inspection_id)
);

CREATE TABLE IF NOT EXISTS zones (
    zone_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    zone_name  TEXT NOT NULL UNIQUE CHECK (zone_name IN ('front', 'left', 'right', 'rear', 'upper'))
);

CREATE TABLE IF NOT EXISTS body_panels (
    panel_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    zone_id     INTEGER NOT NULL,
    panel_name  TEXT NOT NULL,
    part_value  REAL NOT NULL CHECK (part_value >= 0),
    FOREIGN KEY (zone_id) REFERENCES zones(zone_id),
    UNIQUE (zone_id, panel_name)
);

CREATE TABLE IF NOT EXISTS defects (
    defect_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    inspection_id      INTEGER NOT NULL,
    panel_id           INTEGER NOT NULL,
    defect_type        TEXT NOT NULL CHECK (defect_type IN ('scratch', 'dent', 'crack', 'glass shatter', 'lamp broken', 'tire flat')),
    bbox_x             REAL NOT NULL,
    bbox_y             REAL NOT NULL,
    bbox_w             REAL NOT NULL,
    bbox_h             REAL NOT NULL,
    surface_area       REAL NOT NULL CHECK (surface_area >= 0),
    mask_path          TEXT,
    keyframe_path      TEXT,
    confidence         REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    status             TEXT CHECK (status IN ('pre-existing', 'new', 'dirt')),
    matched_defect_id  INTEGER,
    FOREIGN KEY (inspection_id)     REFERENCES inspections(inspection_id),
    FOREIGN KEY (panel_id)          REFERENCES body_panels(panel_id),
    FOREIGN KEY (matched_defect_id) REFERENCES defects(defect_id)
);
