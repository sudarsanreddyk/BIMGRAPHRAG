#!/usr/bin/env python3
"""
Generate 500 BIM fine-tuning samples (JSONL) for Text-to-Cypher.
Covers: spatial hierarchy, element properties, inspection/defect semantics,
vertical search (deep single-branch), horizontal search (peer comparison),
aggregation, filtering, and cross-ontology (IFC/LBD ↔ OBRNIT) patterns.

Every generated Cypher query is then verified against the live Neo4j KG.
"""

import json, os, sys, random, itertools

# ---------------------------------------------------------------------------
# Schema text (matches kg_schema.json, trimmed for prompt size)
# ---------------------------------------------------------------------------
SCHEMA_TEXT = r"""Node properties:
Wall {name: STRING, globalId: STRING, height: FLOAT, width: FLOAT, length: FLOAT, dicke: FLOAT, hXFXhe: FLOAT, grossVolume: FLOAT, netVolume: FLOAT, grossSideArea: FLOAT, netSideArea: FLOAT, grossFootprintArea: FLOAT, netFootprintArea: FLOAT, flXEXche: FLOAT, tragendeFunktion: STRING, typ: STRING, ebene: STRING, ursprungsgeschoss: STRING, strukturTyp: STRING, uri: STRING}
Door {name: STRING, globalId: STRING, height: FLOAT, width: FLOAT, depth: FLOAT, area: FLOAT, overallHeight: FLOAT, overallWidth: FLOAT, hXFXhe: FLOAT, breite: FLOAT, typ: STRING, grundtyp: STRING, ebene: STRING, ursprungsgeschoss: STRING, raumname: STRING, raumnummer: STRING, vonRaum: STRING, zuRaum: STRING, uri: STRING}
Window {name: STRING, globalId: STRING, height: FLOAT, width: FLOAT, depth: FLOAT, area: FLOAT, overallHeight: FLOAT, overallWidth: FLOAT, hXFXhe: FLOAT, breite: FLOAT, brXFCXstungshXFXhe: FLOAT, typ: STRING, grundtyp: STRING, ebene: STRING, ursprungsgeschoss: STRING, raumname: STRING, raumnummer: STRING, konstruktionsmaterial: STRING, uri: STRING}
Space {name: STRING, globalId: STRING, height: FLOAT, grossFloorArea: FLOAT, grossVolume: FLOAT, grossPerimeter: FLOAT, netFloorArea: FLOAT, netVolume: FLOAT, netPerimeter: FLOAT, raumname: STRING, raumnummer: STRING, raumkategorie: STRING, typ: STRING, uri: STRING}
Storey {label: STRING, elevation: FLOAT, height: FLOAT, grossFloorArea: FLOAT, grossHeight: FLOAT, netHeight: FLOAT, globalId: STRING, uri: STRING}
Building {label: STRING, globalId: STRING, grossFloorArea: FLOAT, uri: STRING}
Site {label: STRING, globalId: STRING, grossArea: FLOAT, refElevation: FLOAT, uri: STRING}
Slab {name: STRING, globalId: STRING, dicke: FLOAT, flXEXche: FLOAT, grossArea: FLOAT, grossVolume: FLOAT, netArea: FLOAT, netVolume: FLOAT, typ: STRING, ebene: STRING, ursprungsgeschoss: STRING, uri: STRING}
Slab-FLOOR {name: STRING, globalId: STRING, dicke: FLOAT, flXEXche: FLOAT, grossArea: FLOAT, grossVolume: FLOAT, typ: STRING, uri: STRING}
Slab-ROOF {name: STRING, globalId: STRING, dicke: FLOAT, flXEXche: FLOAT, grossArea: FLOAT, grossVolume: FLOAT, neigung: FLOAT, typ: STRING, uri: STRING}
Column {name: STRING, globalId: STRING, hXFXhe: FLOAT, length: FLOAT, grossVolume: FLOAT, netVolume: FLOAT, grossSurfaceArea: FLOAT, uri: STRING}
Stair {name: STRING, globalId: STRING, anzahlDerAuftritte: FLOAT, anzahlDerSteigungen: FLOAT, steigungshXFXhe: FLOAT, uri: STRING}
Railing {name: STRING, globalId: STRING, hXFXhe: FLOAT, uri: STRING}
Furniture {name: STRING, globalId: STRING, hXFXhe: FLOAT, flXEXche: FLOAT, volumen: FLOAT, typ: STRING, uri: STRING}
Interface {uri: STRING}
Geometry {asWKT: STRING, uri: STRING}
Element {name: STRING, globalId: STRING, uri: STRING}
Class {uri: STRING, label: STRING, comment: STRING}
OntologyClass {uri: STRING, label: STRING, comment: STRING}
BEOClass {uri: STRING, label: STRING, comment: STRING}
BOTClass {uri: STRING}
OBRNITRobot {OBRNIThasWeight: STRING, OBRNIThasWidth: STRING, OBRNIThasLength: STRING, OBRNIThasHeight: STRING, OBRNIThasMobilitySpeed: STRING, OBRNIThasMobilitySlopes: STRING, OBRNIThasMobilityStairClimbing: STRING, OBRNIThasDegreesOfFreedom: STRING, uri: STRING}
OBRNITRGBCamera {OBRNIThasModel: STRING, OBRNIThasManufacturer: STRING, OBRNIThasPixelResolution: STRING, OBRNIThasWeight: STRING, uri: STRING}
OBRNITThermalCamera {OBRNIThasModel: STRING, OBRNIThasManufacturer: STRING, OBRNIThasPixelResolution: STRING, OBRNIThasPrice: STRING, OBRNIThasSceneRange: STRING, OBRNIThasWeight: STRING, uri: STRING}
OBRNITLiDAR {OBRNIThasModel: STRING, OBRNIThasManufacturer: STRING, OBRNIThasMesurementAcuracy: STRING, OBRNIThasMesurementRange: STRING, OBRNIThasHorizentalFoV: STRING, OBRNIThasVerticalFoV: STRING, OBRNIThasWeight: STRING, uri: STRING}
OBRNITProcessor {OBRNIThasModel: STRING, OBRNIThasWeight: STRING, uri: STRING}
OBRNITRoom {uri: STRING}

Relationship properties:
INSTANCE_OF {derivedFrom: STRING}
IS_POTENTIAL_INSPECTION_TARGET {derivedFrom: STRING}
HAS_STATE_CLASS {derivedFrom: STRING}
SUBJECT_TO_MISMATCH_CHECK {derivedFrom: STRING}
CAN_DETECT {derivedFrom: STRING}
USED_FOR {derivedFrom: STRING}
CAN_BE_TARGET_OF {derivedFrom: STRING}
CAN_BE {derivedFrom: STRING}
GENERATES_NODE {derivedFrom: STRING}
HAS_ACCESS_POINT {derivedFrom: STRING}
AFFECTS {derivedFrom: STRING, sourceProperty: STRING}
HAS {derivedFrom: STRING, sourceProperty: STRING, createdBy: STRING}
PERFORMS {derivedFrom: STRING, sourceProperty: STRING}
USES {derivedFrom: STRING, sourceProperty: STRING}
IS {derivedFrom: STRING, sourceProperty: STRING}
CAPTURES {derivedFrom: STRING, sourceProperty: STRING}
CAUSES {derivedFrom: STRING, sourceProperty: STRING}
HAS_STATE {derivedFrom: STRING, sourceProperty: STRING}
HAS_TARGET {derivedFrom: STRING, sourceProperty: STRING}
MEASURES {derivedFrom: STRING, sourceProperty: STRING}
HAS_CAUSE {derivedFrom: STRING}
HAS_TIME {derivedFrom: STRING, sourceProperty: STRING}
INCLUDES {derivedFrom: STRING, sourceProperty: STRING}
CAN_USE {derivedFrom: STRING}
CAN_USE_AS_ACCESS_POINT {derivedFrom: STRING}
CAN_BELONG_TO {derivedFrom: STRING}
ARCHIVED_RESTRICTION_LINK {archivedAt: STRING, originalRelType: STRING}

The relationships:
(:Site)-[:hasBuilding]->(:Building)
(:Building)-[:hasStorey]->(:Storey)
(:Storey)-[:hasSpace]->(:Space)
(:Storey)-[:containsElement]->(:Element)
(:Storey)-[:containsElement]->(:Wall)
(:Storey)-[:containsElement]->(:Door)
(:Storey)-[:containsElement]->(:Window)
(:Storey)-[:containsElement]->(:Furniture)
(:Storey)-[:containsElement]->(:Slab)
(:Storey)-[:containsElement]->(:Slab-FLOOR)
(:Storey)-[:containsElement]->(:Slab-ROOF)
(:Storey)-[:containsElement]->(:Stair)
(:Storey)-[:containsElement]->(:Railing)
(:Storey)-[:containsElement]->(:Column)
(:Space)-[:containsInBoundingBox]->(:Element)
(:Element)-[:containsInBoundingBox]->(:Element)
(:Element)-[:containsInBoundingBox]->(:Space)
(:Element)-[:hasSubElement]->(:Element)
(:Element)-[:hasSubElement]->(:Door)
(:Element)-[:hasGeometry]->(:Geometry)
(:Interface)-[:interfaceOf]->(:Element)
(:Interface)-[:interfaceOf]->(:Space)
(:Wall)-[:INSTANCE_OF]->(:BEOClass)
(:Door)-[:INSTANCE_OF]->(:BEOClass)
(:Window)-[:INSTANCE_OF]->(:BEOClass)
(:Element)-[:INSTANCE_OF]->(:BEOClass)
(:Space)-[:INSTANCE_OF]->(:BOTClass)
(:Storey)-[:INSTANCE_OF]->(:BOTClass)
(:OBRNITRobot)-[:INSTANCE_OF]->(:Class)
(:OBRNITRobot)-[:HAS]->(:OBRNITRGBCamera)
(:OBRNITRobot)-[:HAS]->(:OBRNITThermalCamera)
(:OBRNITRobot)-[:HAS]->(:OBRNITLiDAR)
(:OBRNITRobot)-[:HAS]->(:OBRNITProcessor)
(:Class)-[:subClassOf]->(:Class)
(:Class)-[:PERFORMS]->(:Class)
(:Class)-[:HAS]->(:Class)
(:Class)-[:USES]->(:Class)
(:Class)-[:IS]->(:Class)
(:Class)-[:AFFECTS]->(:Class)
(:Class)-[:CAPTURES]->(:Class)
(:Class)-[:CAUSES]->(:Class)
(:Class)-[:HAS_STATE]->(:Class)
(:Class)-[:HAS_TARGET]->(:Class)
(:Class)-[:HAS_TIME]->(:Class)
(:Class)-[:INCLUDES]->(:Class)
(:Class)-[:MEASURES]->(:Class)
(:Class)-[:CAN_BE_TARGET_OF]->(:Class)
(:Class)-[:CAN_DETECT]->(:Class)
(:Class)-[:USED_FOR]->(:Class)
(:Class)-[:HAS_CAUSE]->(:Class)
(:Class)-[:CAN_USE]->(:Class)
(:Class)-[:CAN_USE_AS_ACCESS_POINT]->(:Class)
(:Class)-[:CAN_BELONG_TO]->(:Class)
(:Class)-[:GENERATES_NODE]->(:Class)
(:Element)-[:IS_POTENTIAL_INSPECTION_TARGET]->(:Class)
(:Door)-[:IS_POTENTIAL_INSPECTION_TARGET]->(:Class)
(:Element)-[:HAS_STATE_CLASS]->(:Class)
(:Door)-[:HAS_STATE_CLASS]->(:Class)
(:Element)-[:CAN_BE]->(:Class)
(:Element)-[:SUBJECT_TO_MISMATCH_CHECK]->(:Class)
(:Door)-[:SUBJECT_TO_MISMATCH_CHECK]->(:Class)
(:Element)-[:AFFECTS]->(:Class)
(:Space)-[:GENERATES_NODE]->(:Class)
(:Space)-[:HAS_ACCESS_POINT]->(:Door)"""

INSTRUCTION = "Generate a Cypher query based on the given graph schema and natural language question."

# ===========================================================================
# ── SAMPLE GENERATION ──
# We group by CATEGORY so every part of the KG is exercised.
# ===========================================================================

WALL_NAMES = ['Wand-001','Wand-002','Wand-003','Wand-004','Wand-005','Wand-006',
              'Wand-007','Wand-008','Wand-010','Wand-014','Wand-015','Wand-016',
              'Wand-017','Wand-018','Wand-019','Wand-020','Wand-021','Wand-022',
              'Wand-023','Wand-024','Wand-025','Wand-026','Wand-027','Wand-028',
              'Wand-029','Wand-030','Wand-031','Wand-032','Wand-033','Wand-034',
              'Wand-035','Wand-036','Wand-037']
WINDOW_NAMES = ['Fenster-002','Fenster-004','Fenster-005']
STAIR_NAMES = ['Treppe-EG','Treppe-KG','Treppe-1-OG','Treppe-2-OG']
SLAB_NAMES = ['Decke-001','Decke-002','Dach-001']
SPACE_NAMES = ['003','002','001','009','008','007','006','005','004','014',
               '013','012','011','010','017','016','015','115','104','102',
               '117','116','112','106','105','215','214','202','212','203',
               '206','209','207','314','321','309','317','320','303','312',
               '318','402','401','403']
RAILING_NAMES = ['Gelaender-1-1','Gelaender-1-2','Gelaender-1-3',
                 'Gelaender-2-1','Gelaender-2-2','Gelaender-2-3',
                 'Gelaender-3-1','Gelaender-3-2','Gelaender-3-3',
                 'Gelaender-4-1','Gelaender-4-2','Gelaender-4-3']
STOREY_LABELS = ['Keller','Erdgeschoss','1. Obergeschoss','2. Obergeschoss','Dachgeschoss']
FURNITURE_NAMES = ['Schreibtisch','Stuhl']
DEFECT_CLASSES = ['WallDefect','DoorDefect','WindowDefect','ColumnDefect',
                  'CeilingDefect','FloorDefect','RoofDefect','BeamDefect',
                  'GlassDefect','DoorFrameDefect','DoorPanelDefect',
                  'WindowFrameDefect','HVACSystemDefect','EvennessDefect',
                  'FlatnessDefect']
SENSOR_CLASSES = ['RGBCamera','ThermalCamera','LiDAR']
TASK_CLASSES = ['InspectionTask','NavigationTask']
DOOR_STATES = ['OpenDoor','ClosedDoor','BrokenDoor','LockedDoor','UnlockedDoor']
WALL_DEFECT_SUBTYPES = ['BrokenWall','FallenWall','MissingWall','UnexpectedWall','Cracked','Bulging']
DOOR_DEFECT_SUBTYPES = ['BrokenDoor','MissingDoor','UnexpectedDoor','Mis-alignedDoor','NarrowDoor','DefectiveGasket']
WINDOW_DEFECT_SUBTYPES = ['BrokenWindow','MissingWindow','UnexpectedWindow','Mis-alignedWindow','NarrowWindow']
OBRNIT_CONCEPTS = ['Robot','Movement','HorizentalMove','VerticalMove','Sensor',
                   'InspectionSensor','NavigationSensor','Path','PathPlanning',
                   'Node','NodeInsideSpace','NodeOnPath','WayNode','Link',
                   'LinkOnPath','PointOfInterest','InspectionMethod',
                   'VisualInspection','SafetyDistance','FieldOfView',
                   'ObstacleForRobot','BufferZone','Corridor','Room',
                   'DamagedBuildingElement','BuildingDefect','Stain',
                   'WaterStain','RustStain','ChemicalStain','Efflorescence',
                   'DustStain','BiologicalGrowthStain','Discoloration',
                   'Leakage','WaterPonding','ImproperInsulation',
                   'ExcessiveGap','LoosePart','LiftedPart','PeeledPart',
                   'BurnedPart','MissingPart','BrokenPart','TemporaryStructure',
                   'LifecyclePhase','DuringDesign','DuringConstruction','DuringOperation',
                   'CollectedData','Image','PointCloud','Temperature']

samples = []

def add(q, c):
    samples.append({"instruction": INSTRUCTION, "schema": SCHEMA_TEXT, "input": q, "output": c})

# ==========================================================================
# CAT 1: BASIC NODE RETRIEVAL (30 samples)
# ==========================================================================
add("List all walls in the building.",
    "MATCH (w:Wall) RETURN w.name AS wall ORDER BY w.name")
add("Show me all doors.",
    "MATCH (d:Door) RETURN d.name AS door ORDER BY d.name")
add("List all windows in the building.",
    "MATCH (w:Window) RETURN w.name AS window ORDER BY w.name")
add("What spaces exist in the building?",
    "MATCH (sp:Space) RETURN sp.name AS space ORDER BY sp.name")
add("Show all storeys with their elevations.",
    "MATCH (st:Storey) RETURN st.label AS storey, st.elevation AS elevation ORDER BY st.elevation")
add("How many walls are there in the building?",
    "MATCH (w:Wall) RETURN count(DISTINCT w.name) AS wallCount")
add("How many doors are there in total?",
    "MATCH (d:Door) RETURN count(d) AS doorCount")
add("How many windows exist in this building?",
    "MATCH (w:Window) RETURN count(w) AS windowCount")
add("How many storeys does the building have?",
    "MATCH (st:Storey) RETURN count(st) AS storeyCount")
add("List all furniture in the building.",
    "MATCH (f:Furniture) RETURN DISTINCT f.name AS furniture")
add("What types of furniture exist?",
    "MATCH (f:Furniture) RETURN DISTINCT f.name AS furnitureType, count(f) AS count ORDER BY count DESC")
add("Show all stairs.",
    "MATCH (s:Stair) RETURN s.name AS stair ORDER BY s.name")
add("List all columns.",
    "MATCH (c:Column) RETURN c.name AS column")
add("Show all railings.",
    "MATCH (r:Railing) RETURN r.name AS railing ORDER BY r.name")
add("How many slabs are there?",
    "MATCH (s:Slab) RETURN count(s) AS slabCount")
add("List all floor slabs.",
    "MATCH (s:`Slab-FLOOR`) RETURN s.name AS floorSlab ORDER BY s.name")
add("List all roof slabs.",
    "MATCH (s:`Slab-ROOF`) RETURN s.name AS roofSlab ORDER BY s.name")
add("What is the building name?",
    "MATCH (b:Building) RETURN b.label AS buildingName")
add("What is the site name?",
    "MATCH (s:Site) RETURN s.label AS siteName")
add("How many spaces are there in total?",
    "MATCH (sp:Space) RETURN count(sp) AS spaceCount")
add("Show all elements on the ground floor.",
    "MATCH (st:Storey)-[:containsElement]->(el) WHERE st.label = ['Erdgeschoss'] RETURN el.name AS element, labels(el) AS type")
add("What is the global ID of Wand-015?",
    "MATCH (w:Wall {name: 'Wand-015'}) RETURN w.globalId AS globalId")
add("Show the URI of door Tuer-016.",
    "MATCH (d:Door {name: 'Tuer-016'}) RETURN d.uri AS uri")
add("What are the properties of Fenster-004?",
    "MATCH (w:Window {name: 'Fenster-004'}) RETURN w")
add("Show me the robot individual and its properties.",
    "MATCH (r:OBRNITRobot) RETURN r")
add("What is the weight of the robot?",
    "MATCH (r:OBRNITRobot) RETURN r.OBRNIThasWeight AS weight")
add("What is the mobility speed of the robot?",
    "MATCH (r:OBRNITRobot) RETURN r.OBRNIThasMobilitySpeed AS speed")
add("Show the RGB camera details.",
    "MATCH (c:OBRNITRGBCamera) RETURN c.OBRNIThasModel AS model, c.OBRNIThasManufacturer AS manufacturer, c.OBRNIThasPixelResolution AS resolution, c.OBRNIThasWeight AS weight")
add("What thermal cameras are available?",
    "MATCH (c:OBRNITThermalCamera) RETURN c.OBRNIThasModel AS model, c.OBRNIThasManufacturer AS manufacturer, c.OBRNIThasPixelResolution AS resolution, c.OBRNIThasPrice AS price")
add("Show LiDAR sensor specifications.",
    "MATCH (l:OBRNITLiDAR) RETURN l.OBRNIThasModel AS model, l.OBRNIThasMesurementAcuracy AS accuracy, l.OBRNIThasMesurementRange AS range, l.OBRNIThasHorizentalFoV AS hFov, l.OBRNIThasVerticalFoV AS vFov")

# ==========================================================================
# CAT 2: SPATIAL HIERARCHY – VERTICAL SEARCH (50 samples)
# ==========================================================================
add("Show me the full building hierarchy from site to storeys.",
    "MATCH (site:Site)-[:hasBuilding]->(b:Building)-[:hasStorey]->(st:Storey) RETURN site.label AS site, b.label AS building, st.label AS storey, st.elevation AS elevation ORDER BY st.elevation")

for i, slab in enumerate(STOREY_LABELS):
    add(f"What spaces are in the storey '{slab}'?",
        f"MATCH (st:Storey)-[:hasSpace]->(sp:Space) WHERE st.label = ['{slab}'] RETURN sp.name AS space ORDER BY sp.name")

for wall in random.sample(WALL_NAMES, 8):
    add(f"Which storeys contain the wall {wall}?",
        f"MATCH (st:Storey)-[:containsElement]->(w:Wall {{name: '{wall}'}}) RETURN st.label AS storey, st.elevation AS elevation ORDER BY st.elevation")

add("Which storey is Treppe-1-OG located on?",
    "MATCH (st:Storey)-[:containsElement]->(s:Stair {name: 'Treppe-1-OG'}) RETURN st.label AS storey")

for win in WINDOW_NAMES:
    add(f"Which storey contains the window {win}?",
        f"MATCH (st:Storey)-[:containsElement]->(w:Window {{name: '{win}'}}) RETURN st.label AS storey, st.elevation AS elevation ORDER BY st.elevation")

add("List all elements in the basement (Keller).",
    "MATCH (st:Storey)-[:containsElement]->(el) WHERE st.label = ['Keller'] RETURN el.name AS element, labels(el) AS type ORDER BY el.name")

add("Show elements in the 2nd floor (2. Obergeschoss).",
    "MATCH (st:Storey)-[:containsElement]->(el) WHERE st.label = ['2. Obergeschoss'] RETURN el.name AS element, labels(el) AS type ORDER BY el.name")

add("What walls are on the Erdgeschoss?",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WHERE st.label = ['Erdgeschoss'] RETURN w.name AS wall ORDER BY w.name")

add("Which doors are on the 1st floor?",
    "MATCH (st:Storey)-[:containsElement]->(d:Door) WHERE st.label = ['1. Obergeschoss'] RETURN d.name AS door ORDER BY d.name")

add("How many windows are on each storey?",
    "MATCH (st:Storey)-[:containsElement]->(w:Window) RETURN st.label AS storey, count(w) AS windowCount ORDER BY st.elevation")

add("How many walls per storey?",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) RETURN st.label AS storey, count(w) AS wallCount ORDER BY st.elevation")

add("How many doors per storey?",
    "MATCH (st:Storey)-[:containsElement]->(d:Door) RETURN st.label AS storey, count(d) AS doorCount ORDER BY st.elevation")

add("How many furniture items are on each storey?",
    "MATCH (st:Storey)-[:containsElement]->(f:Furniture) RETURN st.label AS storey, count(f) AS furnitureCount ORDER BY st.elevation")

add("Which storey has the most windows?",
    "MATCH (st:Storey)-[:containsElement]->(w:Window) WITH st, count(w) AS cnt RETURN st.label AS storey, cnt AS windowCount ORDER BY cnt DESC LIMIT 1")

add("Which storey has the fewest doors?",
    "MATCH (st:Storey)-[:containsElement]->(d:Door) WITH st, count(d) AS cnt RETURN st.label AS storey, cnt AS doorCount ORDER BY cnt ASC LIMIT 1")

add("From the site, drill down to spaces on the ground floor.",
    "MATCH (site:Site)-[:hasBuilding]->(b:Building)-[:hasStorey]->(st:Storey)-[:hasSpace]->(sp:Space) WHERE st.label = ['Erdgeschoss'] RETURN site.label AS site, b.label AS building, st.label AS storey, sp.name AS space ORDER BY sp.name")

# Deep vertical: site → building → storey → space → element
for sp in random.sample(SPACE_NAMES[:15], 5):
    add(f"What building elements are contained in space {sp}?",
        f"MATCH (sp:Space {{name: '{sp}'}})<-[:hasSpace]-(st:Storey)-[:containsElement]->(el) RETURN el.name AS element, labels(el) AS type LIMIT 50")

add("Trace the full path from site to a specific wall Wand-015.",
    "MATCH (site:Site)-[:hasBuilding]->(b:Building)-[:hasStorey]->(st:Storey)-[:containsElement]->(w:Wall {name: 'Wand-015'}) RETURN site.label AS site, b.label AS building, st.label AS storey, w.name AS wall")

add("Show the building, storey, and space for Fenster-004.",
    "MATCH (b:Building)-[:hasStorey]->(st:Storey)-[:containsElement]->(w:Window {name: 'Fenster-004'}) RETURN b.label AS building, st.label AS storey, w.name AS window, st.elevation AS elevation")

add("How many elements are on each storey grouped by type?",
    "MATCH (st:Storey)-[:containsElement]->(el) UNWIND labels(el) AS lbl WITH st, lbl WHERE lbl <> 'Resource' AND lbl <> 'Element' RETURN st.label AS storey, lbl AS elementType, count(*) AS count ORDER BY st.elevation, count DESC")

# ==========================================================================
# CAT 3: SPATIAL CONTAINMENT & hasSubElement (30 samples)
# ==========================================================================
for wall in random.sample(WALL_NAMES, 6):
    add(f"What sub-elements does wall {wall} have?",
        f"MATCH (w:Wall {{name: '{wall}'}})-[:hasSubElement]->(sub) RETURN sub.name AS subElement, labels(sub) AS type")

add("Which walls contain doors as sub-elements?",
    "MATCH (w:Wall)-[:hasSubElement]->(d:Door) RETURN DISTINCT w.name AS wall, collect(d.name) AS doors ORDER BY w.name")

add("Find all doors that are sub-elements of walls.",
    "MATCH (w:Wall)-[:hasSubElement]->(d:Door) RETURN w.name AS parentWall, d.name AS door ORDER BY w.name, d.name")

add("How many sub-elements does each wall have?",
    "MATCH (w:Wall)-[:hasSubElement]->(sub) RETURN w.name AS wall, count(sub) AS subElementCount ORDER BY subElementCount DESC")

add("Which wall has the most sub-elements?",
    "MATCH (w:Wall)-[:hasSubElement]->(sub) WITH w, count(sub) AS cnt RETURN w.name AS wall, cnt AS subElementCount ORDER BY cnt DESC LIMIT 1")

add("What elements are in the bounding box of Wand-015?",
    "MATCH (w:Wall {name: 'Wand-015'})-[:containsInBoundingBox]->(el) RETURN el.name AS element, labels(el) AS type LIMIT 30")

add("What elements overlap spatially with space 318?",
    "MATCH (sp:Space {name: '318'})-[:containsInBoundingBox]->(el) RETURN el.name AS element, labels(el) AS type LIMIT 30")

add("Which spaces contain element Fenster-002 in their bounding box?",
    "MATCH (sp:Space)-[:containsInBoundingBox]->(w:Window {name: 'Fenster-002'}) RETURN sp.name AS space")

add("How many interfaces does Wand-015 have?",
    "MATCH (i:Interface)-[:interfaceOf]->(w:Wall {name: 'Wand-015'}) RETURN count(i) AS interfaceCount")

add("Which elements share interfaces with space 215?",
    "MATCH (i:Interface)-[:interfaceOf]->(sp:Space {name: '215'}) MATCH (i)-[:interfaceOf]->(el) WHERE el <> sp RETURN el.name AS element, labels(el) AS type LIMIT 20")

add("Find walls that are contained in the bounding box of Decke-002.",
    "MATCH (s:Slab {name: 'Decke-002'})-[:containsInBoundingBox]->(w:Wall) RETURN w.name AS wall")

add("What doors are within the bounding box of Treppe-2-OG?",
    "MATCH (s:Stair {name: 'Treppe-2-OG'})-[:containsInBoundingBox]->(d:Door) RETURN d.name AS door")

for sp in random.sample(SPACE_NAMES[:10], 4):
    add(f"What is the access point (door) for space {sp}?",
        f"MATCH (sp:Space {{name: '{sp}'}})-[:HAS_ACCESS_POINT]->(d:Door) RETURN sp.name AS space, d.name AS accessDoor")

add("Which spaces have door access points?",
    "MATCH (sp:Space)-[:HAS_ACCESS_POINT]->(d:Door) RETURN sp.name AS space, d.name AS door ORDER BY sp.name")

add("Find all geometry data for wall Wand-005.",
    "MATCH (w:Wall {name: 'Wand-005'})-[:hasGeometry]->(g:Geometry) RETURN g.asWKT AS geometry")

add("Show geometry data for Fenster-004.",
    "MATCH (w:Window {name: 'Fenster-004'})-[:hasGeometry]->(g:Geometry) RETURN g.asWKT AS geometry")

# ==========================================================================
# CAT 4: ELEMENT PROPERTIES – FILTERING & COMPARISON (45 samples)
# ==========================================================================
add("Find all walls thicker than 0.2 meters.",
    "MATCH (w:Wall) WHERE w.dicke > 0.2 RETURN w.name AS wall, w.dicke AS thickness ORDER BY w.dicke DESC")

add("Which walls are load-bearing?",
    "MATCH (w:Wall) WHERE w.tragendeFunktion = 'Tragend' RETURN w.name AS wall, w.tragendeFunktion AS function")

add("List walls with their height and width.",
    "MATCH (w:Wall) WHERE w.height IS NOT NULL RETURN w.name AS wall, w.height AS height, w.width AS width ORDER BY w.name")

add("What is the gross volume of each wall?",
    "MATCH (w:Wall) WHERE w.grossVolume IS NOT NULL RETURN w.name AS wall, w.grossVolume AS grossVolume ORDER BY w.grossVolume DESC")

add("Which wall has the largest gross side area?",
    "MATCH (w:Wall) WHERE w.grossSideArea IS NOT NULL RETURN w.name AS wall, w.grossSideArea AS area ORDER BY area DESC LIMIT 1")

add("Compare heights of all windows.",
    "MATCH (w:Window) WHERE w.height IS NOT NULL RETURN w.name AS window, w.height AS height, w.width AS width ORDER BY w.height DESC")

add("Find windows wider than 1 meter.",
    "MATCH (w:Window) WHERE w.width > 1.0 RETURN w.name AS window, w.width AS width ORDER BY w.width DESC")

add("What is the area of each window?",
    "MATCH (w:Window) WHERE w.area IS NOT NULL RETURN w.name AS window, w.area AS area ORDER BY w.area DESC")

add("Which doors are taller than 2 meters?",
    "MATCH (d:Door) WHERE d.overallHeight > 2.0 RETURN d.name AS door, d.overallHeight AS height ORDER BY d.overallHeight DESC")

add("Find the widest door.",
    "MATCH (d:Door) WHERE d.overallWidth IS NOT NULL RETURN d.name AS door, d.overallWidth AS width ORDER BY d.overallWidth DESC LIMIT 1")

add("What is the height of wall Wand-015?",
    "MATCH (w:Wall {name: 'Wand-015'}) RETURN w.height AS height, w.hXFXhe AS hXFXhe")

add("Show the thickness of all walls on the Erdgeschoss.",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WHERE st.label = ['Erdgeschoss'] AND w.dicke IS NOT NULL RETURN w.name AS wall, w.dicke AS thickness ORDER BY w.dicke DESC")

add("What construction material is Fenster-004 made of?",
    "MATCH (w:Window {name: 'Fenster-004'}) RETURN w.konstruktionsmaterial AS material")

add("Show all windows and the room they are in.",
    "MATCH (w:Window) WHERE w.raumname IS NOT NULL RETURN w.name AS window, w.raumname AS roomName, w.raumnummer AS roomNumber ORDER BY w.raumnummer")

add("Which doors connect which rooms?",
    "MATCH (d:Door) WHERE d.vonRaum IS NOT NULL RETURN d.name AS door, d.vonRaum AS fromRoom, d.zuRaum AS toRoom ORDER BY d.name")

add("What rooms does each door connect (from/to)?",
    "MATCH (d:Door) WHERE d.vonRaumNummer IS NOT NULL RETURN d.name AS door, d.vonRaum AS fromRoom, d.vonRaumNummer AS fromRoomNo, d.zuRaum AS toRoom, d.zuRaumNummer AS toRoomNo")

add("Find all elements on the basement level.",
    "MATCH (st:Storey)-[:containsElement]->(el) WHERE st.label = ['Keller'] RETURN el.name AS element, labels(el) AS type ORDER BY el.name")

add("Show wall Wand-015 with its net and gross volume.",
    "MATCH (w:Wall {name: 'Wand-015'}) RETURN w.name AS wall, w.grossVolume AS grossVolume, w.netVolume AS netVolume")

add("List all rooms on the 2nd floor.",
    "MATCH (st:Storey)-[:hasSpace]->(sp:Space) WHERE st.label = ['2. Obergeschoss'] RETURN sp.name AS room, sp.raumname AS roomName ORDER BY sp.name")

add("Show spaces with their floor area.",
    "MATCH (sp:Space) WHERE sp.grossFloorArea IS NOT NULL RETURN sp.name AS space, sp.raumname AS roomName, sp.grossFloorArea AS floorArea ORDER BY sp.grossFloorArea DESC")

add("Find the largest space by gross volume.",
    "MATCH (sp:Space) WHERE sp.grossVolume IS NOT NULL RETURN sp.name AS space, sp.raumname AS roomName, sp.grossVolume AS volume ORDER BY volume DESC LIMIT 1")

add("What is the elevation of each storey?",
    "MATCH (st:Storey) RETURN st.label AS storey, st.elevation AS elevation ORDER BY st.elevation")

add("Show the gross floor area per storey.",
    "MATCH (st:Storey) WHERE st.grossFloorArea IS NOT NULL RETURN st.label AS storey, st.grossFloorArea AS floorArea ORDER BY st.elevation")

add("How many stairs are on each storey?",
    "MATCH (st:Storey)-[:containsElement]->(s:Stair) RETURN st.label AS storey, count(s) AS stairCount ORDER BY st.elevation")

add("What is the riser height of Treppe-1-OG?",
    "MATCH (s:Stair {name: 'Treppe-1-OG'}) RETURN s.steigungshXFXhe AS riserHeight, s.anzahlDerSteigungen AS numberOfRisers")

add("How many risers does each stair have?",
    "MATCH (s:Stair) RETURN s.name AS stair, s.anzahlDerSteigungen AS numberOfRisers, s.anzahlDerAuftritte AS numberOfTreads ORDER BY s.name")

add("What is the gross area of the site?",
    "MATCH (s:Site) RETURN s.grossArea AS siteArea")

add("What is the gross floor area of the building?",
    "MATCH (b:Building) RETURN b.grossFloorArea AS grossFloorArea")

add("Which windows are in room number 216?",
    "MATCH (w:Window) WHERE w.raumnummer = '216' RETURN w.name AS window, w.raumname AS roomName")

add("Find all doors in room 'Buero Mueller IV'.",
    "MATCH (d:Door) WHERE d.vonRaum = 'Buero Mueller IV' OR d.zuRaum = 'Buero Mueller IV' RETURN d.name AS door, d.vonRaum AS fromRoom, d.zuRaum AS toRoom")

add("What is the total number of furniture per storey?",
    "MATCH (st:Storey)-[:containsElement]->(f:Furniture) RETURN st.label AS storey, count(f) AS furnitureCount ORDER BY st.elevation")

add("How many desks (Schreibtisch) are in the building?",
    "MATCH (f:Furniture {name: 'Schreibtisch'}) RETURN count(f) AS deskCount")

add("How many chairs (Stuhl) exist per storey?",
    "MATCH (st:Storey)-[:containsElement]->(f:Furniture {name: 'Stuhl'}) RETURN st.label AS storey, count(f) AS chairCount ORDER BY st.elevation")

add("What is the total gross volume of all walls?",
    "MATCH (w:Wall) WHERE w.grossVolume IS NOT NULL RETURN sum(w.grossVolume) AS totalGrossVolume")

add("Find the thickest wall.",
    "MATCH (w:Wall) WHERE w.dicke IS NOT NULL RETURN w.name AS wall, w.dicke AS thickness ORDER BY w.dicke DESC LIMIT 1")

add("Compare the surface area of all slabs.",
    "MATCH (s:Slab) WHERE s.flXEXche IS NOT NULL RETURN s.name AS slab, s.flXEXche AS area ORDER BY s.flXEXche DESC")

add("Which slab has the largest gross area?",
    "MATCH (s:Slab) WHERE s.grossArea IS NOT NULL RETURN s.name AS slab, s.grossArea AS area ORDER BY area DESC LIMIT 1")

add("Show the thickness of each slab.",
    "MATCH (s:Slab) WHERE s.dicke IS NOT NULL RETURN s.name AS slab, s.dicke AS thickness ORDER BY s.dicke DESC")

add("What is the slope/inclination of roof slabs?",
    "MATCH (s:`Slab-ROOF`) WHERE s.neigung IS NOT NULL RETURN s.name AS roofSlab, s.neigung AS inclination ORDER BY s.neigung DESC")

add("Find walls with more than 2 windows.",
    "MATCH (w:Wall) WHERE w.anzahlDerFenster > 2 RETURN w.name AS wall, w.anzahlDerFenster AS windowCount ORDER BY w.anzahlDerFenster DESC")

add("Which walls have the most doors?",
    "MATCH (w:Wall) WHERE w.anzahlDerTXFCXren IS NOT NULL RETURN w.name AS wall, w.anzahlDerTXFCXren AS doorCount ORDER BY w.anzahlDerTXFCXren DESC LIMIT 5")

add("Show all windows on the 1st floor and their sill height.",
    "MATCH (st:Storey)-[:containsElement]->(w:Window) WHERE st.label = ['1. Obergeschoss'] AND w.brXFCXstungshXFXhe IS NOT NULL RETURN w.name AS window, w.brXFCXstungshXFXhe AS sillHeight ORDER BY w.brXFCXstungshXFXhe")

add("Find windows with a sill height below 0.9 meters.",
    "MATCH (w:Window) WHERE w.brXFCXstungshXFXhe < 0.9 RETURN w.name AS window, w.brXFCXstungshXFXhe AS sillHeight ORDER BY w.brXFCXstungshXFXhe")

add("What is the wall structure type for Wand-015?",
    "MATCH (w:Wall {name: 'Wand-015'}) RETURN w.strukturTyp AS structureType")

# ==========================================================================
# CAT 5: HORIZONTAL SEARCH – peer comparison across same level (35 samples)
# ==========================================================================
add("Compare the number of walls across all storeys.",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) RETURN st.label AS storey, count(w) AS wallCount ORDER BY st.elevation")

add("Compare the number of elements per storey.",
    "MATCH (st:Storey)-[:containsElement]->(el) RETURN st.label AS storey, count(el) AS elementCount ORDER BY st.elevation")

add("Which storey has the most furniture?",
    "MATCH (st:Storey)-[:containsElement]->(f:Furniture) WITH st, count(f) AS cnt RETURN st.label AS storey, cnt AS furnitureCount ORDER BY cnt DESC LIMIT 1")

add("Compare window counts across all storeys.",
    "MATCH (st:Storey)-[:containsElement]->(w:Window) RETURN st.label AS storey, count(w) AS windowCount ORDER BY st.elevation")

add("List all walls and their storey, sorted by volume.",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WHERE w.grossVolume IS NOT NULL RETURN st.label AS storey, w.name AS wall, w.grossVolume AS volume ORDER BY w.grossVolume DESC")

add("Compare the height of all storeys.",
    "MATCH (st:Storey) WHERE st.height IS NOT NULL RETURN st.label AS storey, st.elevation AS elevation, st.height AS height ORDER BY st.elevation")

add("Show all walls across storeys and their thickness.",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WHERE w.dicke IS NOT NULL RETURN st.label AS storey, w.name AS wall, w.dicke AS thickness ORDER BY st.elevation, w.dicke DESC")

add("Find storeys that have stairs.",
    "MATCH (st:Storey)-[:containsElement]->(s:Stair) RETURN st.label AS storey, s.name AS stair ORDER BY st.elevation")

add("Which storeys have columns?",
    "MATCH (st:Storey)-[:containsElement]->(c:Column) RETURN st.label AS storey, c.name AS column")

add("Compare the number of spaces per storey.",
    "MATCH (st:Storey)-[:hasSpace]->(sp:Space) RETURN st.label AS storey, count(sp) AS spaceCount ORDER BY st.elevation")

add("Show the distribution of element types per storey.",
    "MATCH (st:Storey)-[:containsElement]->(el) UNWIND labels(el) AS lbl WITH st, lbl WHERE NOT lbl IN ['Resource', 'Element'] RETURN st.label AS storey, lbl AS type, count(*) AS count ORDER BY st.elevation, count DESC")

add("Which walls appear on multiple storeys?",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WITH w.name AS wall, collect(DISTINCT st.label) AS storeys, count(DISTINCT st) AS cnt WHERE cnt > 1 RETURN wall, storeys, cnt ORDER BY cnt DESC")

add("List common walls that span across all storeys.",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WITH w.name AS wall, count(DISTINCT st) AS storeyCount WHERE storeyCount >= 4 RETURN wall, storeyCount ORDER BY wall")

add("Find doors that appear on multiple storeys.",
    "MATCH (st:Storey)-[:containsElement]->(d:Door) WITH d.name AS door, collect(DISTINCT st.label) AS storeys, count(DISTINCT st) AS cnt WHERE cnt > 1 RETURN door, storeys, cnt ORDER BY cnt DESC")

add("Compare the number of railings per storey.",
    "MATCH (st:Storey)-[:containsElement]->(r:Railing) RETURN st.label AS storey, count(r) AS railingCount ORDER BY st.elevation")

add("Which storey has the highest total gross wall volume?",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WHERE w.grossVolume IS NOT NULL WITH st, sum(w.grossVolume) AS totalVol RETURN st.label AS storey, totalVol ORDER BY totalVol DESC LIMIT 1")

add("Compare spaces by their gross floor area across storeys.",
    "MATCH (st:Storey)-[:hasSpace]->(sp:Space) WHERE sp.grossFloorArea IS NOT NULL RETURN st.label AS storey, sp.name AS space, sp.grossFloorArea AS floorArea ORDER BY st.elevation, sp.grossFloorArea DESC")

add("Which storey has the largest total space area?",
    "MATCH (st:Storey)-[:hasSpace]->(sp:Space) WHERE sp.grossFloorArea IS NOT NULL WITH st, sum(sp.grossFloorArea) AS totalArea RETURN st.label AS storey, totalArea ORDER BY totalArea DESC LIMIT 1")

add("Find the average wall thickness per storey.",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WHERE w.dicke IS NOT NULL RETURN st.label AS storey, avg(w.dicke) AS avgThickness ORDER BY st.elevation")

add("Compare the total number of doors and windows per storey.",
    "MATCH (st:Storey)-[:containsElement]->(el) WHERE el:Door OR el:Window WITH st, CASE WHEN el:Door THEN 'Door' ELSE 'Window' END AS type RETURN st.label AS storey, type, count(*) AS count ORDER BY st.elevation, type")

# More horizontal: comparing elements at the same storey level
for s in random.sample(STOREY_LABELS, 3):
    add(f"List all element types and their counts on the '{s}' storey.",
        f"MATCH (st:Storey)-[:containsElement]->(el) WHERE st.label = ['{s}'] UNWIND labels(el) AS lbl WITH lbl WHERE NOT lbl IN ['Resource', 'Element'] RETURN lbl AS type, count(*) AS count ORDER BY count DESC")

add("What is the average height of windows per storey?",
    "MATCH (st:Storey)-[:containsElement]->(w:Window) WHERE w.height IS NOT NULL RETURN st.label AS storey, avg(w.height) AS avgHeight ORDER BY st.elevation")

add("Find storeys with more than 20 windows.",
    "MATCH (st:Storey)-[:containsElement]->(w:Window) WITH st, count(w) AS cnt WHERE cnt > 20 RETURN st.label AS storey, cnt AS windowCount ORDER BY cnt DESC")

add("Find storeys with more than 50 furniture items.",
    "MATCH (st:Storey)-[:containsElement]->(f:Furniture) WITH st, count(f) AS cnt WHERE cnt > 50 RETURN st.label AS storey, cnt AS furnitureCount ORDER BY cnt DESC")

add("Which storey has the most stairs?",
    "MATCH (st:Storey)-[:containsElement]->(s:Stair) WITH st, count(s) AS cnt RETURN st.label AS storey, cnt AS stairCount ORDER BY cnt DESC LIMIT 1")

add("Show all walls ordered by their length.",
    "MATCH (w:Wall) WHERE w.length IS NOT NULL RETURN w.name AS wall, w.length AS length ORDER BY w.length DESC")

add("Compare the gross volume of walls named Wand-015 and Wand-005.",
    "MATCH (w:Wall) WHERE w.name IN ['Wand-015', 'Wand-005'] AND w.grossVolume IS NOT NULL RETURN w.name AS wall, w.grossVolume AS grossVolume ORDER BY w.grossVolume DESC")

add("Show the perimeter of each space.",
    "MATCH (sp:Space) WHERE sp.grossPerimeter IS NOT NULL RETURN sp.name AS space, sp.raumname AS roomName, sp.grossPerimeter AS perimeter ORDER BY sp.grossPerimeter DESC")

add("Find all spaces on the Erdgeschoss with their room name.",
    "MATCH (st:Storey)-[:hasSpace]->(sp:Space) WHERE st.label = ['Erdgeschoss'] RETURN sp.name AS spaceNumber, sp.raumname AS roomName, sp.grossFloorArea AS area ORDER BY sp.name")

add("Compare slab areas between floor slabs and roof slabs.",
    "MATCH (s:Slab) WHERE s.grossArea IS NOT NULL RETURN s.name AS slab, labels(s) AS type, s.grossArea AS area ORDER BY s.grossArea DESC")

add("Which space has the most walls adjacent?",
    "MATCH (sp:Space)-[:containsInBoundingBox]->(w:Wall) WITH sp, count(DISTINCT w.name) AS cnt RETURN sp.name AS space, cnt AS wallCount ORDER BY cnt DESC LIMIT 5")

add("Which spaces have the largest gross volume?",
    "MATCH (sp:Space) WHERE sp.grossVolume IS NOT NULL RETURN sp.name AS space, sp.raumname AS roomName, sp.grossVolume AS volume ORDER BY volume DESC LIMIT 10")

# ==========================================================================
# CAT 6: INSTANCE_OF – class mapping (25 samples)
# ==========================================================================
add("What BEO class do walls belong to?",
    "MATCH (w:Wall)-[:INSTANCE_OF]->(cls:BEOClass) RETURN DISTINCT w.name AS wall, cls.uri AS classUri LIMIT 10")

add("Which building element class is Wand-015 an instance of?",
    "MATCH (w:Wall {name: 'Wand-015'})-[:INSTANCE_OF]->(cls) RETURN cls.uri AS classUri, labels(cls) AS classLabels")

add("What OBRNIT class is the robot an instance of?",
    "MATCH (r:OBRNITRobot)-[:INSTANCE_OF]->(cls:Class) RETURN cls.uri AS classUri")

add("Show all INSTANCE_OF relationships from doors to BEO classes.",
    "MATCH (d:Door)-[:INSTANCE_OF]->(cls:BEOClass) RETURN DISTINCT d.name AS door, cls.uri AS classUri LIMIT 20")

add("Which doors are instances of the beo:Door class?",
    "MATCH (d:Door)-[:INSTANCE_OF]->(cls:BEOClass) WHERE cls.uri CONTAINS 'Door' RETURN d.name AS door ORDER BY d.name")

add("Find all elements that are instances of a BEO class.",
    "MATCH (el)-[:INSTANCE_OF]->(cls:BEOClass) RETURN DISTINCT labels(el) AS elementType, cls.uri AS beoClass, count(el) AS count ORDER BY count DESC")

add("What class is the RGB camera an instance of?",
    "MATCH (c:OBRNITRGBCamera)-[:INSTANCE_OF]->(cls:Class) RETURN cls.uri AS classUri")

add("What class is the LiDAR sensor an instance of?",
    "MATCH (l:OBRNITLiDAR)-[:INSTANCE_OF]->(cls:Class) RETURN l.OBRNIThasModel AS model, cls.uri AS classUri")

add("What class is the thermal camera an instance of?",
    "MATCH (t:OBRNITThermalCamera)-[:INSTANCE_OF]->(cls:Class) RETURN cls.uri AS classUri")

add("How many instances of each BEO class exist?",
    "MATCH (el)-[:INSTANCE_OF]->(cls:BEOClass) RETURN cls.uri AS beoClass, count(el) AS instanceCount ORDER BY instanceCount DESC")

add("Which windows are instances of the beo:Window class?",
    "MATCH (w:Window)-[:INSTANCE_OF]->(cls:BEOClass) WHERE cls.uri CONTAINS 'Window' RETURN w.name AS window ORDER BY w.name")

add("Show all furniture that are instances of OBRNIT classes.",
    "MATCH (f:Furniture)-[:CAN_BE]->(cls:Class) RETURN DISTINCT f.name AS furniture, cls.uri AS classUri LIMIT 20")

add("What are the subclasses of BuildingDefect?",
    "MATCH (sub:Class)-[:subClassOf]->(parent:Class) WHERE parent.uri CONTAINS 'BuildingDefect' RETURN sub.uri AS subclass ORDER BY sub.uri")

add("Show the class hierarchy for WallDefect.",
    "MATCH (wd:Class)-[:subClassOf*1..3]->(parent:Class) WHERE wd.uri CONTAINS 'WallDefect' AND wd.uri ENDS WITH 'WallDefect' RETURN wd.uri AS class, [p IN nodes(parent) | p.uri] AS hierarchy")

add("What are subclasses of DoorDefect?",
    "MATCH (sub:Class)-[:subClassOf]->(parent:Class) WHERE parent.uri CONTAINS 'DoorDefect' AND parent.uri ENDS WITH 'DoorDefect' RETURN sub.uri AS subclass ORDER BY sub.uri")

add("What OBRNIT class does the robot belong to?",
    "MATCH (r:OBRNITRobot)-[:INSTANCE_OF]->(cls:Class) RETURN cls.uri AS robotClass")

add("List all subclasses of Sensor.",
    "MATCH (sub:Class)-[:subClassOf]->(sensor:Class) WHERE sensor.uri CONTAINS 'Sensor' AND sensor.uri ENDS WITH 'Sensor' RETURN sub.uri AS sensorSubclass")

add("What movement types does the robot class have?",
    "MATCH (robot:Class)-[:HAS]->(movement:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' AND movement.uri CONTAINS 'Movement' OPTIONAL MATCH (mt:Class)-[:subClassOf]->(movement) RETURN movement.uri AS movementClass, collect(mt.uri) AS subtypes")

add("Show subcategories of the Stain defect class.",
    "MATCH (sub:Class)-[:subClassOf]->(stain:Class) WHERE stain.uri CONTAINS 'Stain' AND stain.uri ENDS WITH 'Stain' RETURN sub.uri AS stainType ORDER BY sub.uri")

add("What lifecycle phases are defined in OBRNIT?",
    "MATCH (phase:Class)-[:subClassOf]->(parent:Class) WHERE parent.uri CONTAINS 'LifecyclePhase' RETURN phase.uri AS lifecyclePhase")

add("What are the subclasses of Movement in OBRNIT?",
    "MATCH (sub:Class)-[:subClassOf]->(m:Class) WHERE m.uri CONTAINS 'Movement' AND m.uri ENDS WITH 'Movement' RETURN sub.uri AS movementType")

add("What path-related classes exist in OBRNIT?",
    "MATCH (c:Class) WHERE c.uri CONTAINS 'Path' RETURN c.uri AS pathClass ORDER BY c.uri")

add("What node types exist in the navigation network?",
    "MATCH (c:Class) WHERE c.uri CONTAINS 'Node' AND c.uri CONTAINS 'OBRNIT' RETURN c.uri AS nodeClass ORDER BY c.uri")

add("Show the class hierarchy for Robot.",
    "MATCH (robot:Class)-[:subClassOf]->(parent:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' RETURN robot.uri AS robot, parent.uri AS parentClass")

add("What does the Robot class have (HAS relationships)?",
    "MATCH (robot:Class)-[:HAS]->(equip:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' RETURN equip.uri AS equipment ORDER BY equip.uri")

# ==========================================================================
# CAT 7: INSPECTION / DEFECT SEMANTICS (80 samples)
# ==========================================================================
# IS_POTENTIAL_INSPECTION_TARGET
for wall in random.sample(WALL_NAMES, 6):
    add(f"What defects can wall {wall} be inspected for?",
        f"MATCH (w:Wall {{name: '{wall}'}})-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) RETURN w.name AS wall, defect.uri AS defectClass")

add("Which doors are potential inspection targets?",
    "MATCH (d:Door)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) RETURN DISTINCT d.name AS door, defect.uri AS defectClass ORDER BY d.name LIMIT 30")

add("What are all the element types that are potential inspection targets?",
    "MATCH (el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) RETURN DISTINCT labels(el) AS elementType, defect.uri AS defectClass, count(el) AS count ORDER BY count DESC")

add("How many elements are potential inspection targets for WallDefect?",
    "MATCH (el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WHERE defect.uri CONTAINS 'WallDefect' RETURN count(el) AS count")

add("How many elements are potential inspection targets for DoorDefect?",
    "MATCH (el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WHERE defect.uri CONTAINS 'DoorDefect' AND defect.uri ENDS WITH 'DoorDefect' RETURN count(el) AS count")

add("Find all elements that are potential inspection targets for WindowDefect.",
    "MATCH (el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WHERE defect.uri CONTAINS 'WindowDefect' RETURN el.name AS element, labels(el) AS type ORDER BY el.name")

# HAS_STATE_CLASS
for wall in random.sample(WALL_NAMES, 3):
    add(f"What door states are possible for doors within wall {wall}?",
        f"MATCH (w:Wall {{name: '{wall}'}})-[:hasSubElement]->(d:Door)-[:HAS_STATE_CLASS]->(state:Class) RETURN d.name AS door, state.uri AS stateClass")

add("What states can doors be in?",
    "MATCH (d:Door)-[:HAS_STATE_CLASS]->(state:Class) RETURN DISTINCT state.uri AS doorState ORDER BY state.uri")

add("Show all doors and their possible states.",
    "MATCH (d:Door)-[:HAS_STATE_CLASS]->(state:Class) RETURN d.name AS door, collect(DISTINCT state.uri) AS states ORDER BY d.name LIMIT 20")

add("How many doors have each possible state?",
    "MATCH (d:Door)-[:HAS_STATE_CLASS]->(state:Class) WITH state.uri AS stateUri, count(d) AS cnt RETURN stateUri AS state, cnt AS doorCount ORDER BY cnt DESC")

# SUBJECT_TO_MISMATCH_CHECK
for wall in random.sample(WALL_NAMES, 4):
    add(f"Is wall {wall} subject to BIM mismatch checks?",
        f"MATCH (w:Wall {{name: '{wall}'}})-[:SUBJECT_TO_MISMATCH_CHECK]->(m) RETURN w.name AS wall, m.uri AS mismatchType")

add("Which elements are subject to mismatch checks?",
    "MATCH (el)-[:SUBJECT_TO_MISMATCH_CHECK]->(m) RETURN DISTINCT labels(el) AS elementType, count(el) AS count ORDER BY count DESC")

add("How many elements have mismatch checks?",
    "MATCH (el)-[:SUBJECT_TO_MISMATCH_CHECK]->(m) RETURN count(el) AS count")

add("Which doors are subject to BIM mismatch checks?",
    "MATCH (d:Door)-[:SUBJECT_TO_MISMATCH_CHECK]->(m) RETURN d.name AS door ORDER BY d.name LIMIT 20")

# CAN_DETECT
add("What defects can the RGB camera detect?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WHERE sensor.uri CONTAINS 'RGBCamera' AND sensor.uri ENDS WITH 'RGBCamera' RETURN defect.uri AS defectClass ORDER BY defect.uri")

add("What defects can the thermal camera detect?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WHERE sensor.uri CONTAINS 'ThermalCamera' AND sensor.uri ENDS WITH 'ThermalCamera' RETURN defect.uri AS defectClass ORDER BY defect.uri")

add("What defects can LiDAR detect?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WHERE sensor.uri CONTAINS 'LiDAR' AND sensor.uri ENDS WITH 'LiDAR' RETURN defect.uri AS defectClass ORDER BY defect.uri")

add("Which sensors can detect WallDefect?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WHERE defect.uri CONTAINS 'WallDefect' AND defect.uri ENDS WITH 'WallDefect' RETURN sensor.uri AS sensor ORDER BY sensor.uri")

add("Which sensors can detect DoorDefect?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WHERE defect.uri CONTAINS 'DoorDefect' AND defect.uri ENDS WITH 'DoorDefect' RETURN sensor.uri AS sensor ORDER BY sensor.uri")

add("Which sensors can detect FloorDefect?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WHERE defect.uri CONTAINS 'FloorDefect' AND defect.uri ENDS WITH 'FloorDefect' RETURN sensor.uri AS sensor")

add("Can any sensor detect EvennessDefect?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WHERE defect.uri CONTAINS 'EvennessDefect' RETURN sensor.uri AS sensor")

add("Compare all sensors and the defects they can detect.",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) RETURN sensor.uri AS sensor, collect(defect.uri) AS detectableDefects ORDER BY sensor.uri")

add("How many defect types can each sensor detect?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) RETURN sensor.uri AS sensor, count(defect) AS defectCount ORDER BY defectCount DESC")

# USED_FOR
add("Which sensors are used for inspection tasks?",
    "MATCH (sensor:Class)-[:USED_FOR]->(task:Class) WHERE task.uri CONTAINS 'InspectionTask' RETURN sensor.uri AS sensor ORDER BY sensor.uri")

add("Which sensors are used for navigation tasks?",
    "MATCH (sensor:Class)-[:USED_FOR]->(task:Class) WHERE task.uri CONTAINS 'NavigationTask' RETURN sensor.uri AS sensor ORDER BY sensor.uri")

add("What tasks can each sensor be used for?",
    "MATCH (sensor:Class)-[:USED_FOR]->(task:Class) RETURN sensor.uri AS sensor, collect(task.uri) AS tasks ORDER BY sensor.uri")

# PERFORMS
add("What tasks does the Robot class perform?",
    "MATCH (robot:Class)-[:PERFORMS]->(task:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' RETURN task.uri AS task ORDER BY task.uri")

add("Does the robot perform inspection tasks?",
    "MATCH (robot:Class)-[:PERFORMS]->(task:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' AND task.uri CONTAINS 'InspectionTask' RETURN task.uri AS task")

add("Does the robot perform navigation tasks?",
    "MATCH (robot:Class)-[:PERFORMS]->(task:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' AND task.uri CONTAINS 'NavigationTask' RETURN task.uri AS task")

# CAN_BE_TARGET_OF
add("Which building element classes can be targets of inspection tasks?",
    "MATCH (cls)-[:CAN_BE_TARGET_OF]->(task:Class) WHERE task.uri CONTAINS 'InspectionTask' RETURN cls.uri AS elementClass ORDER BY cls.uri")

add("Can beams be targets of inspection?",
    "MATCH (cls:Class)-[:CAN_BE_TARGET_OF]->(task:Class) WHERE cls.uri CONTAINS 'Beam' AND task.uri CONTAINS 'InspectionTask' RETURN cls.uri AS elementClass, task.uri AS taskClass")

add("Can railings be targets of inspection tasks?",
    "MATCH (cls:Class)-[:CAN_BE_TARGET_OF]->(task:Class) WHERE cls.uri CONTAINS 'Railing' AND task.uri CONTAINS 'InspectionTask' RETURN cls.uri AS elementClass, task.uri AS taskClass")

# CAN_BE (Furniture → Obstacle)
add("Which furniture can be obstacles for the robot?",
    "MATCH (f:Furniture)-[:CAN_BE]->(cls:Class) WHERE cls.uri CONTAINS 'Obstacle' RETURN DISTINCT f.name AS furniture, cls.uri AS obstacleClass")

add("How many furniture items are classified as obstacles?",
    "MATCH (f:Furniture)-[:CAN_BE]->(cls:Class) WHERE cls.uri CONTAINS 'Obstacle' RETURN count(f) AS count")

# GENERATES_NODE
add("Which spaces generate navigation nodes?",
    "MATCH (sp:Space)-[:GENERATES_NODE]->(node:Class) RETURN sp.name AS space, node.uri AS nodeClass ORDER BY sp.name LIMIT 20")

add("What type of nodes do spaces generate?",
    "MATCH (sp:Space)-[:GENERATES_NODE]->(node:Class) RETURN DISTINCT node.uri AS nodeClass, count(sp) AS spaceCount")

# InspectionTask details
add("What methods does the InspectionTask use?",
    "MATCH (task:Class)-[:USES]->(method) WHERE task.uri ENDS WITH 'InspectionTask' RETURN method.uri AS method")

add("What attributes does InspectionTask have?",
    "MATCH (task:Class)-[:HAS]->(attr) WHERE task.uri ENDS WITH 'InspectionTask' RETURN attr.uri AS attribute")

add("What does NavigationTask use?",
    "MATCH (task:Class)-[:USES]->(method) WHERE task.uri ENDS WITH 'NavigationTask' RETURN method.uri AS method")

add("What does NavigationTask have?",
    "MATCH (task:Class)-[:HAS]->(attr) WHERE task.uri ENDS WITH 'NavigationTask' RETURN attr.uri AS attribute")

# Complex inspection chains
add("What defects can the robot detect on walls?",
    "MATCH (robot:Class)-[:HAS]->(sensorCls:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' MATCH (sType:Class)-[:subClassOf]->(sensorCls) MATCH (sType)-[:CAN_DETECT]->(defect:Class) WHERE defect.uri CONTAINS 'WallDefect' RETURN sType.uri AS sensor, defect.uri AS defect")

add("What defects can the robot detect on doors?",
    "MATCH (robot:Class)-[:HAS]->(sensorCls:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' MATCH (sType:Class)-[:subClassOf]->(sensorCls) MATCH (sType)-[:CAN_DETECT]->(defect:Class) WHERE defect.uri CONTAINS 'DoorDefect' AND defect.uri ENDS WITH 'DoorDefect' RETURN sType.uri AS sensor, defect.uri AS defect")

add("Which robot sensors can detect wall defects and what are their specifications?",
    "MATCH (robot:OBRNITRobot)-[:HAS]->(sensor) WHERE sensor:OBRNITRGBCamera OR sensor:OBRNITThermalCamera OR sensor:OBRNITLiDAR MATCH (sType:Class)-[:CAN_DETECT]->(defect:Class) WHERE defect.uri CONTAINS 'WallDefect' AND sType.uri CONTAINS split(labels(sensor)[1], 'OBRNIT')[-1] RETURN labels(sensor) AS sensorType, sensor.OBRNIThasModel AS model, defect.uri AS defect")

# Cross-ontology patterns
add("For wall Wand-015, show the full inspection context: defects, sensors that detect them, and tasks.",
    "MATCH (w:Wall {name: 'Wand-015'})-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) OPTIONAL MATCH (sensor:Class)-[:CAN_DETECT]->(defect) OPTIONAL MATCH (sensor)-[:USED_FOR]->(task:Class) RETURN w.name AS wall, defect.uri AS defect, sensor.uri AS sensor, task.uri AS task")

for wall in random.sample(WALL_NAMES, 5):
    add(f"What is the complete inspection profile for wall {wall}?",
        f"MATCH (w:Wall {{name: '{wall}'}})-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) MATCH (sensor:Class)-[:CAN_DETECT]->(defect) RETURN w.name AS wall, defect.uri AS defect, sensor.uri AS sensor ORDER BY sensor.uri")

add("Which walls have sub-elements that are also potential inspection targets?",
    "MATCH (w:Wall)-[:hasSubElement]->(sub)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) RETURN DISTINCT w.name AS wall, sub.name AS subElement, defect.uri AS defect ORDER BY w.name LIMIT 30")

add("For each door, what are the possible defects and states?",
    "MATCH (d:Door)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) MATCH (d)-[:HAS_STATE_CLASS]->(state:Class) RETURN d.name AS door, collect(DISTINCT defect.uri) AS defects, collect(DISTINCT state.uri) AS states ORDER BY d.name LIMIT 20")

add("Find all elements on 1. Obergeschoss that are inspection targets.",
    "MATCH (st:Storey)-[:containsElement]->(el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WHERE st.label = ['1. Obergeschoss'] RETURN el.name AS element, labels(el) AS type, defect.uri AS defect ORDER BY el.name LIMIT 50")

add("Show the navigation network classes and their relationships.",
    "MATCH (c:Class)-[r]->(t:Class) WHERE c.uri CONTAINS 'Navigation' OR t.uri CONTAINS 'Navigation' RETURN c.uri AS source, type(r) AS relationship, t.uri AS target")

# ==========================================================================
# CAT 8: ROBOT CAPABILITY QUERIES (30 samples)
# ==========================================================================
add("What sensors does the robot have?",
    "MATCH (robot:Class)-[:HAS]->(sensor:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' AND sensor.uri CONTAINS 'Sensor' RETURN sensor.uri AS sensorClass")

add("What equipment does the robot have?",
    "MATCH (robot:Class)-[:HAS]->(equip:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' RETURN equip.uri AS equipment ORDER BY equip.uri")

add("What are the robot's sensor types and their detection capabilities?",
    "MATCH (robot:Class)-[:HAS]->(sensorCls:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' OPTIONAL MATCH (sType:Class)-[:subClassOf]->(sensorCls) OPTIONAL MATCH (sType)-[:CAN_DETECT]->(defect:Class) RETURN sensorCls.uri AS sensorCategory, sType.uri AS sensorType, collect(DISTINCT defect.uri) AS detects")

add("Can the robot climb stairs?",
    "MATCH (r:OBRNITRobot) RETURN r.OBRNIThasMobilityStairClimbing AS stairClimbing")

add("What is the robot's maximum speed?",
    "MATCH (r:OBRNITRobot) RETURN r.OBRNIThasMobilitySpeed AS maxSpeed")

add("Can the robot handle slopes? What is the maximum slope?",
    "MATCH (r:OBRNITRobot) RETURN r.OBRNIThasMobilitySlopes AS maxSlope")

add("What is the robot's agility specification?",
    "MATCH (r:OBRNITRobot) RETURN r.OBRNIThasMobilityAgility AS agility")

add("What is the width of the robot?",
    "MATCH (r:OBRNITRobot) RETURN r.OBRNIThasWidth AS width")

add("What is the length of the robot?",
    "MATCH (r:OBRNITRobot) RETURN r.OBRNIThasLength AS length")

add("How many degrees of freedom does the robot have?",
    "MATCH (r:OBRNITRobot) RETURN r.OBRNIThasDegreesOfFreedom AS degreesOfFreedom")

add("What is the LiDAR measurement accuracy?",
    "MATCH (l:OBRNITLiDAR) RETURN l.OBRNIThasModel AS model, l.OBRNIThasMesurementAcuracy AS accuracy")

add("What is the measurement range of the LiDAR?",
    "MATCH (l:OBRNITLiDAR) RETURN l.OBRNIThasModel AS model, l.OBRNIThasMesurementRange AS range")

add("What is the field of view of the LiDAR?",
    "MATCH (l:OBRNITLiDAR) RETURN l.OBRNIThasModel AS model, l.OBRNIThasHorizentalFoV AS horizontalFoV, l.OBRNIThasVerticalFoV AS verticalFoV")

add("Compare all LiDAR sensors by accuracy.",
    "MATCH (l:OBRNITLiDAR) RETURN l.OBRNIThasModel AS model, l.OBRNIThasMesurementAcuracy AS accuracy, l.OBRNIThasMesurementRange AS range ORDER BY l.OBRNIThasModel")

add("What is the pixel resolution of the RGB camera?",
    "MATCH (c:OBRNITRGBCamera) RETURN c.OBRNIThasPixelResolution AS resolution")

add("What is the scene range of the thermal camera?",
    "MATCH (c:OBRNITThermalCamera) RETURN c.OBRNIThasSceneRange AS sceneRange")

add("What is the operating temperature of the thermal camera?",
    "MATCH (c:OBRNITThermalCamera) RETURN c.OBRNIThasOperatingTemprature AS operatingTemp")

add("What is the operating humidity of the thermal camera?",
    "MATCH (c:OBRNITThermalCamera) RETURN c.OBRNIThasOperatingHumidity AS humidity")

add("Compare the weight of all robot sensors.",
    "MATCH (r:OBRNITRobot)-[:HAS]->(sensor) WHERE sensor:OBRNITRGBCamera OR sensor:OBRNITThermalCamera OR sensor:OBRNITLiDAR RETURN labels(sensor) AS sensorType, sensor.OBRNIThasModel AS model, sensor.OBRNIThasWeight AS weight")

add("What is the price of the thermal camera?",
    "MATCH (c:OBRNITThermalCamera) RETURN c.OBRNIThasPrice AS price")

add("What is the manufacturer of each sensor?",
    "MATCH (sensor) WHERE sensor:OBRNITRGBCamera OR sensor:OBRNITThermalCamera OR sensor:OBRNITLiDAR RETURN labels(sensor) AS type, sensor.OBRNIThasManufacturer AS manufacturer, sensor.OBRNIThasModel AS model")

add("What processor does the robot have?",
    "MATCH (p:OBRNITProcessor) RETURN p.OBRNIThasModel AS model, p.OBRNIThasWeight AS weight")

add("Show complete robot specifications (all properties).",
    "MATCH (r:OBRNITRobot) RETURN r.OBRNIThasWeight AS weight, r.OBRNIThasWidth AS width, r.OBRNIThasLength AS length, r.OBRNIThasHeight AS height, r.OBRNIThasMobilitySpeed AS speed, r.OBRNIThasMobilitySlopes AS slopes, r.OBRNIThasMobilityStairClimbing AS stairClimbing, r.OBRNIThasMobilityAgility AS agility, r.OBRNIThasDegreesOfFreedom AS dof")

add("What is the robot's manipulator lift capacity?",
    "MATCH (r:OBRNITRobot) RETURN r.OBRNIThasManipulatorLift AS liftCapacity")

add("Show all sensors attached to the robot individual with their models.",
    "MATCH (r:OBRNITRobot)-[:HAS]->(sensor) RETURN labels(sensor) AS sensorType, sensor.OBRNIThasModel AS model, sensor.OBRNIThasWeight AS weight")

add("Which robot sensors can detect ceiling defects?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WHERE defect.uri CONTAINS 'CeilingDefect' RETURN sensor.uri AS sensorClass")

add("Which robot sensor is the lightest?",
    "MATCH (r:OBRNITRobot)-[:HAS]->(sensor) WHERE sensor:OBRNITRGBCamera OR sensor:OBRNITThermalCamera OR sensor:OBRNITLiDAR RETURN labels(sensor) AS type, sensor.OBRNIThasModel AS model, sensor.OBRNIThasWeight AS weight ORDER BY sensor.OBRNIThasWeight LIMIT 1")

add("Can the robot inspect HVAC systems?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WHERE defect.uri CONTAINS 'HVACSystemDefect' RETURN sensor.uri AS sensor, defect.uri AS defect")

add("What building defects can the robot's sensors collectively detect?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) RETURN DISTINCT defect.uri AS defect ORDER BY defect.uri")

add("For the robot to inspect a wall, what sensors and methods are needed?",
    "MATCH (robot:Class)-[:PERFORMS]->(task:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' AND task.uri CONTAINS 'InspectionTask' MATCH (task)-[:USES]->(method) MATCH (sensor:Class)-[:USED_FOR]->(task) RETURN task.uri AS task, method.uri AS method, collect(DISTINCT sensor.uri) AS sensors")

# ==========================================================================
# CAT 9: CROSS-ONTOLOGY TRAVERSAL (60 samples)
# ==========================================================================
# Element → INSTANCE_OF → BEOClass → subClassOf → ... → OBRNIT
add("Trace from wall Wand-015 to its BEO class and then to OBRNIT defects.",
    "MATCH (w:Wall {name: 'Wand-015'})-[:INSTANCE_OF]->(cls:BEOClass) OPTIONAL MATCH (cls)-[:subClassOf]->(parent) RETURN w.name AS wall, cls.uri AS beoClass, parent.uri AS parentClass")

add("Show the link chain from a door to OBRNIT defect classes.",
    "MATCH (d:Door)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class)-[:subClassOf]->(parent:Class) RETURN DISTINCT d.name AS door, defect.uri AS defect, parent.uri AS parentDefect ORDER BY d.name LIMIT 20")

add("For each storey, how many elements are inspection targets?",
    "MATCH (st:Storey)-[:containsElement]->(el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) RETURN st.label AS storey, count(DISTINCT el) AS targetCount ORDER BY st.elevation")

add("Show the complete path from building to defect for any wall.",
    "MATCH (b:Building)-[:hasStorey]->(st:Storey)-[:containsElement]->(w:Wall)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) RETURN b.label AS building, st.label AS storey, w.name AS wall, defect.uri AS defect ORDER BY st.elevation, w.name LIMIT 30")

add("For each wall on the Erdgeschoss, what inspection defects apply?",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WHERE st.label = ['Erdgeschoss'] RETURN w.name AS wall, defect.uri AS defect ORDER BY w.name")

add("What sensors detect defects relevant to the first floor elements?",
    "MATCH (st:Storey)-[:containsElement]->(el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WHERE st.label = ['1. Obergeschoss'] MATCH (sensor:Class)-[:CAN_DETECT]->(defect) RETURN DISTINCT el.name AS element, defect.uri AS defect, sensor.uri AS sensor ORDER BY el.name LIMIT 50")

add("For space 318, what elements are inside and what defects apply?",
    "MATCH (sp:Space {name: '318'})<-[:hasSpace]-(st:Storey)-[:containsElement]->(el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) RETURN el.name AS element, defect.uri AS defect LIMIT 30")

add("Which elements on the 2nd floor have the most inspection-relevant defects?",
    "MATCH (st:Storey)-[:containsElement]->(el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WHERE st.label = ['2. Obergeschoss'] WITH el, count(DISTINCT defect) AS defectCount RETURN el.name AS element, labels(el) AS type, defectCount ORDER BY defectCount DESC LIMIT 10")

# Vertical deep dive: site → building → storey → element → defect → sensor → task
add("Trace the entire inspection chain from site to sensor for WallDefect.",
    "MATCH (site:Site)-[:hasBuilding]->(b:Building)-[:hasStorey]->(st:Storey)-[:containsElement]->(w:Wall)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WHERE defect.uri CONTAINS 'WallDefect' MATCH (sensor:Class)-[:CAN_DETECT]->(defect) MATCH (sensor)-[:USED_FOR]->(task:Class) RETURN DISTINCT site.label AS site, b.label AS building, st.label AS storey, w.name AS wall, defect.uri AS defect, sensor.uri AS sensor, task.uri AS task ORDER BY st.elevation, w.name LIMIT 50")

add("What is the full inspection workflow for door defects?",
    "MATCH (d:Door)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WHERE defect.uri CONTAINS 'DoorDefect' MATCH (sensor:Class)-[:CAN_DETECT]->(defect) MATCH (robot:Class)-[:PERFORMS]->(task:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' AND task.uri CONTAINS 'InspectionTask' RETURN DISTINCT d.name AS door, defect.uri AS defect, sensor.uri AS sensor, task.uri AS task ORDER BY d.name LIMIT 30")

# Horizontal: compare defect coverage across storeys
add("Compare the number of inspection-targetable elements per storey.",
    "MATCH (st:Storey)-[:containsElement]->(el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) RETURN st.label AS storey, count(DISTINCT el) AS inspectableElements ORDER BY st.elevation")

add("Which storey has the most elements subject to mismatch checks?",
    "MATCH (st:Storey)-[:containsElement]->(el)-[:SUBJECT_TO_MISMATCH_CHECK]->(m) WITH st, count(DISTINCT el) AS cnt RETURN st.label AS storey, cnt AS mismatchCount ORDER BY cnt DESC LIMIT 1")

add("For all walls, show their defect categories and which sensors can detect them.",
    "MATCH (w:Wall)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) MATCH (sensor:Class)-[:CAN_DETECT]->(defect) RETURN DISTINCT w.name AS wall, defect.uri AS defect, sensor.uri AS sensor ORDER BY w.name, sensor.uri LIMIT 50")

# Robot inspection on specific elements
for wall in random.sample(WALL_NAMES, 5):
    add(f"Plan an inspection of wall {wall}: what sensors are needed and what defects to check?",
        f"MATCH (w:Wall {{name: '{wall}'}})-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) MATCH (sensor:Class)-[:CAN_DETECT]->(defect) RETURN w.name AS wall, defect.uri AS defect, sensor.uri AS sensor ORDER BY sensor.uri")

add("What doors on the Erdgeschoss can the robot inspect?",
    "MATCH (st:Storey)-[:containsElement]->(d:Door)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WHERE st.label = ['Erdgeschoss'] RETURN DISTINCT d.name AS door, defect.uri AS defect ORDER BY d.name")

add("Show all OBRNIT relationships involving the InspectionTask class.",
    "MATCH (n)-[r]-(task:Class) WHERE task.uri CONTAINS 'InspectionTask' AND task.uri ENDS WITH 'InspectionTask' RETURN n.uri AS node, type(r) AS rel, task.uri AS task ORDER BY type(r)")

add("Show all OBRNIT relationships involving the NavigationTask class.",
    "MATCH (n)-[r]-(task:Class) WHERE task.uri CONTAINS 'NavigationTask' AND task.uri ENDS WITH 'NavigationTask' RETURN n.uri AS node, type(r) AS rel, task.uri AS task ORDER BY type(r)")

# Robot + wall inspection context (like the query we built yesterday)
add("Collect all context triples for inspecting Wand-015 with the robot.",
    """MATCH (w:Wall {name: 'Wand-015'})-[r:INSTANCE_OF]->(cls)
RETURN w AS source, type(r) AS rel, cls AS target, 'WALL_IDENTITY' AS category
UNION ALL
MATCH (w:Wall {name: 'Wand-015'})-[r:IS_POTENTIAL_INSPECTION_TARGET]->(defect)
RETURN w AS source, type(r) AS rel, defect AS target, 'WALL_DEFECTS' AS category
UNION ALL
MATCH (w:Wall {name: 'Wand-015'})-[r:SUBJECT_TO_MISMATCH_CHECK]->(mismatch)
RETURN w AS source, type(r) AS rel, mismatch AS target, 'MISMATCH_CHECK' AS category
UNION ALL
MATCH (robot:Class)-[r:PERFORMS]->(task:Class)
WHERE robot.uri ENDS WITH 'OBRNITRobot'
RETURN robot AS source, type(r) AS rel, task AS target, 'ROBOT_TASKS' AS category
UNION ALL
MATCH (robot:Class)-[r:HAS]->(equip:Class)
WHERE robot.uri ENDS WITH 'OBRNITRobot'
RETURN robot AS source, type(r) AS rel, equip AS target, 'ROBOT_EQUIPMENT' AS category
UNION ALL
MATCH (sensor:Class)-[r:CAN_DETECT]->(defect)
RETURN sensor AS source, type(r) AS rel, defect AS target, 'SENSOR_DETECTS' AS category
UNION ALL
MATCH (w:Wall {name: 'Wand-015'})-[r:hasSubElement]->(sub)
RETURN w AS source, type(r) AS rel, sub AS target, 'SUB_ELEMENTS' AS category""")

add("What is the full context subgraph for inspecting all walls on the 2nd floor?",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WHERE st.label = ['2. Obergeschoss'] MATCH (sensor:Class)-[:CAN_DETECT]->(defect) RETURN w.name AS wall, defect.uri AS defect, sensor.uri AS sensor ORDER BY w.name, sensor.uri")

add("Which elements have both state classes and inspection targets?",
    "MATCH (el)-[:HAS_STATE_CLASS]->(state:Class) MATCH (el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) RETURN el.name AS element, labels(el) AS type, collect(DISTINCT state.uri) AS states, collect(DISTINCT defect.uri) AS defects ORDER BY el.name LIMIT 20")

add("Find doors accessible from space 215 and their inspection defects.",
    "MATCH (sp:Space {name: '215'})-[:HAS_ACCESS_POINT]->(d:Door) OPTIONAL MATCH (d)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) RETURN sp.name AS space, d.name AS door, defect.uri AS defect")

add("What elements in the Keller need inspection and with which sensors?",
    "MATCH (st:Storey)-[:containsElement]->(el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WHERE st.label = ['Keller'] MATCH (sensor:Class)-[:CAN_DETECT]->(defect) RETURN el.name AS element, labels(el) AS type, defect.uri AS defect, sensor.uri AS sensor ORDER BY el.name LIMIT 50")

add("Which building elements are affected by navigation tasks?",
    "MATCH (task:Class)-[:AFFECTS]->(el) WHERE task.uri CONTAINS 'NavigationTask' RETURN el.name AS element, labels(el) AS type, el.uri AS uri")

add("What paths and movement types does the robot use?",
    "MATCH (robot:Class)-[:USES]->(path:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' OPTIONAL MATCH (robot)-[:HAS]->(movement:Class) WHERE movement.uri CONTAINS 'Movement' OPTIONAL MATCH (mt:Class)-[:subClassOf]->(movement) RETURN path.uri AS path, movement.uri AS movement, collect(DISTINCT mt.uri) AS movementTypes")

add("Which defect classes have causes defined in OBRNIT?",
    "MATCH (defect:Class)-[:HAS_CAUSE]->(cause:Class) RETURN defect.uri AS defect, cause.uri AS cause ORDER BY defect.uri")

add("What OBRNIT classes are related to evidence?",
    "MATCH (c:Class) WHERE c.uri CONTAINS 'Evidence' RETURN c.uri AS evidenceClass ORDER BY c.uri")

add("Show all relationships between Robot and its sub-classes.",
    "MATCH (sub:Class)-[:subClassOf]->(robot:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' RETURN sub.uri AS subclass, robot.uri AS parentClass")

add("What damage patterns exist in OBRNIT?",
    "MATCH (c:Class) WHERE c.uri CONTAINS 'Defect' OR c.uri CONTAINS 'Damage' OR c.uri CONTAINS 'Broken' OR c.uri CONTAINS 'Missing' RETURN DISTINCT c.uri AS damageClass ORDER BY c.uri")

add("Which OBRNIT classes are related to building elements?",
    "MATCH (c:Class) WHERE c.uri CONTAINS 'OBRNIT' AND (c.uri CONTAINS 'Wall' OR c.uri CONTAINS 'Door' OR c.uri CONTAINS 'Window' OR c.uri CONTAINS 'Ceiling' OR c.uri CONTAINS 'Floor' OR c.uri CONTAINS 'Roof' OR c.uri CONTAINS 'Column' OR c.uri CONTAINS 'Beam') RETURN c.uri AS class ORDER BY c.uri")

add("What unexpected objects can be found during inspection?",
    "MATCH (c:Class) WHERE c.uri CONTAINS 'Unexpected' RETURN c.uri AS unexpectedClass ORDER BY c.uri")

add("What are all defect-related classes in OBRNIT?",
    "MATCH (c:Class) WHERE c.uri CONTAINS 'Defect' RETURN c.uri AS defectClass ORDER BY c.uri")

add("Show class relationships for the BIM mismatch concept.",
    "MATCH (m)-[r]-(other) WHERE m.uri CONTAINS 'Mismatch' RETURN m.uri AS mismatch, type(r) AS rel, other.uri AS related ORDER BY type(r)")

add("How many elements per element type are subject to mismatch checks?",
    "MATCH (el)-[:SUBJECT_TO_MISMATCH_CHECK]->(m) UNWIND labels(el) AS lbl WITH lbl WHERE NOT lbl IN ['Resource', 'Element'] RETURN lbl AS elementType, count(*) AS count ORDER BY count DESC")

add("Find all navigation-related OBRNIT concepts and their connections.",
    "MATCH (c:Class)-[r]->(t:Class) WHERE c.uri CONTAINS 'Navigation' RETURN c.uri AS source, type(r) AS rel, t.uri AS target ORDER BY c.uri")

add("What are the OBRNIT classes for robot movement?",
    "MATCH (c:Class) WHERE c.uri CONTAINS 'Move' OR c.uri CONTAINS 'Movement' RETURN c.uri AS movementClass ORDER BY c.uri")

add("Show the full hierarchy from BuildingDefect down to specific defect types.",
    "MATCH (defect:Class)-[:subClassOf*1..2]->(parent:Class) WHERE parent.uri CONTAINS 'BuildingDefect' AND parent.uri ENDS WITH 'BuildingDefect' RETURN defect.uri AS defect, parent.uri AS parent ORDER BY defect.uri")

add("What obstacles might the robot encounter in the building?",
    "MATCH (f:Furniture)-[:CAN_BE]->(obs:Class) WHERE obs.uri CONTAINS 'Obstacle' MATCH (st:Storey)-[:containsElement]->(f) RETURN st.label AS storey, f.name AS furniture, obs.uri AS obstacleClass ORDER BY st.elevation, f.name LIMIT 30")

add("Show all AFFECTS relationships in the graph.",
    "MATCH (source)-[r:AFFECTS]->(target) RETURN source.uri AS source, target.uri AS target, r.derivedFrom AS derivedFrom ORDER BY source.uri LIMIT 30")

add("What are the IS relationships between OBRNIT classes?",
    "MATCH (a:Class)-[r:IS]->(b:Class) RETURN a.uri AS source, b.uri AS target ORDER BY a.uri LIMIT 30")

# ==========================================================================
# CAT 10: AGGREGATION & STATISTICS (30 samples)
# ==========================================================================
add("What is the total count of each element type?",
    "MATCH (el) WHERE el:Wall OR el:Door OR el:Window OR el:Slab OR el:Stair OR el:Column OR el:Railing OR el:Furniture UNWIND labels(el) AS lbl WITH lbl WHERE NOT lbl IN ['Resource', 'Element'] RETURN lbl AS type, count(*) AS count ORDER BY count DESC")

add("What is the average gross volume of walls?",
    "MATCH (w:Wall) WHERE w.grossVolume IS NOT NULL RETURN avg(w.grossVolume) AS avgGrossVolume")

add("What is the average height of windows?",
    "MATCH (w:Window) WHERE w.height IS NOT NULL RETURN avg(w.height) AS avgHeight")

add("What is the total area of all windows?",
    "MATCH (w:Window) WHERE w.area IS NOT NULL RETURN sum(w.area) AS totalWindowArea")

add("What is the minimum and maximum wall thickness?",
    "MATCH (w:Wall) WHERE w.dicke IS NOT NULL RETURN min(w.dicke) AS minThickness, max(w.dicke) AS maxThickness")

add("What is the average window width?",
    "MATCH (w:Window) WHERE w.width IS NOT NULL RETURN avg(w.width) AS avgWidth")

add("What is the total gross wall area per storey?",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WHERE w.grossSideArea IS NOT NULL WITH st, sum(w.grossSideArea) AS totalArea RETURN st.label AS storey, totalArea ORDER BY st.elevation")

add("What is the average space size (gross floor area) per storey?",
    "MATCH (st:Storey)-[:hasSpace]->(sp:Space) WHERE sp.grossFloorArea IS NOT NULL WITH st, avg(sp.grossFloorArea) AS avgArea RETURN st.label AS storey, avgArea ORDER BY st.elevation")

add("What percentage of elements are inspection targets?",
    "MATCH (el) WHERE el:Wall OR el:Door OR el:Window OR el:Furniture WITH count(el) AS total MATCH (el2)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WITH total, count(DISTINCT el2) AS inspectable RETURN inspectable, total, toFloat(inspectable) / total * 100 AS percentage")

add("How many relationships of each type exist?",
    "MATCH ()-[r]->() RETURN type(r) AS relType, count(*) AS count ORDER BY count DESC")

add("How many nodes of each label exist?",
    "MATCH (n) UNWIND labels(n) AS lbl RETURN lbl AS label, count(*) AS count ORDER BY count DESC")

add("What is the total number of interfaces in the building?",
    "MATCH (i:Interface) RETURN count(i) AS interfaceCount")

add("What is the average number of sub-elements per wall?",
    "MATCH (w:Wall)-[:hasSubElement]->(sub) WITH w, count(sub) AS cnt RETURN avg(cnt) AS avgSubElements")

add("What is the average number of doors per storey?",
    "MATCH (st:Storey)-[:containsElement]->(d:Door) WITH st, count(d) AS cnt RETURN avg(cnt) AS avgDoorsPerStorey")

add("How many OBRNIT classes are there?",
    "MATCH (c:Class) WHERE c.uri CONTAINS 'OBRNIT' RETURN count(c) AS OBRNITClassCount")

add("How many BEO classes exist?",
    "MATCH (c:BEOClass) RETURN count(c) AS beoClassCount")

add("What is the total number of CAN_DETECT relationships?",
    "MATCH ()-[r:CAN_DETECT]->() RETURN count(r) AS canDetectCount")

add("How many IS_POTENTIAL_INSPECTION_TARGET relationships exist?",
    "MATCH ()-[r:IS_POTENTIAL_INSPECTION_TARGET]->() RETURN count(r) AS count")

add("How many SUBJECT_TO_MISMATCH_CHECK relationships exist?",
    "MATCH ()-[r:SUBJECT_TO_MISMATCH_CHECK]->() RETURN count(r) AS count")

add("How many HAS_STATE_CLASS relationships exist?",
    "MATCH ()-[r:HAS_STATE_CLASS]->() RETURN count(r) AS count")

add("How many geometry nodes are in the graph?",
    "MATCH (g:Geometry) RETURN count(g) AS geometryCount")

add("How many elements have geometry data?",
    "MATCH (el)-[:hasGeometry]->(g:Geometry) RETURN count(DISTINCT el) AS elementsWithGeometry")

add("What is the total number of nodes in the knowledge graph?",
    "MATCH (n) RETURN count(n) AS totalNodes")

add("What is the total number of relationships?",
    "MATCH ()-[r]->() RETURN count(r) AS totalRelationships")

add("How many derived semantic inspection layer relationships are there?",
    "MATCH ()-[r]->() WHERE r.derivedFrom = 'semantic_inspection_layer' RETURN count(r) AS semanticLayerCount")

add("How many INSTANCE_OF relationships exist?",
    "MATCH ()-[r:INSTANCE_OF]->() RETURN count(r) AS count")

add("What is the average number of windows per storey?",
    "MATCH (st:Storey)-[:containsElement]->(w:Window) WITH st, count(w) AS cnt RETURN avg(cnt) AS avgWindowsPerStorey")

add("How many restriction nodes are archived?",
    "MATCH (a:OBRNITArchive)-[:ARCHIVED_RESTRICTION_LINK]->(r:Restriction) RETURN count(r) AS archivedRestrictions")

add("Show the count of each relationship type with 'derivedFrom' = 'semantic_inspection_layer'.",
    "MATCH ()-[r]->() WHERE r.derivedFrom = 'semantic_inspection_layer' RETURN type(r) AS relType, count(*) AS count ORDER BY count DESC")

add("What is the min and max elevation of storeys?",
    "MATCH (st:Storey) RETURN min(st.elevation) AS minElevation, max(st.elevation) AS maxElevation")

# ==========================================================================
# CAT 11: COMPLEX MULTI-HOP & PATTERN QUERIES (40 samples)
# ==========================================================================
add("Find all walls and their neighboring walls (shared bounding box).",
    "MATCH (w1:Wall)-[:containsInBoundingBox]->(w2:Wall) WHERE w1.name < w2.name RETURN w1.name AS wall1, w2.name AS wall2 LIMIT 30")

add("Which elements are connected through interfaces to space 318?",
    "MATCH (i:Interface)-[:interfaceOf]->(sp:Space {name: '318'}) MATCH (i)-[:interfaceOf]->(el) WHERE el <> sp RETURN DISTINCT el.name AS element, labels(el) AS type LIMIT 20")

add("Find all walls that contain doors as sub-elements and those doors' possible states.",
    "MATCH (w:Wall)-[:hasSubElement]->(d:Door)-[:HAS_STATE_CLASS]->(state:Class) RETURN w.name AS wall, d.name AS door, state.uri AS state ORDER BY w.name, d.name LIMIT 30")

add("Which walls on the 1st floor contain windows as sub-elements?",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall)-[:hasSubElement]->(win:Window) WHERE st.label = ['1. Obergeschoss'] RETURN st.label AS storey, w.name AS wall, win.name AS window ORDER BY w.name")

add("Trace a path from any space to a connected door and its possible defects.",
    "MATCH (sp:Space)-[:HAS_ACCESS_POINT]->(d:Door)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) RETURN sp.name AS space, d.name AS door, defect.uri AS defect ORDER BY sp.name LIMIT 20")

add("Find walls that are in the bounding box of stairs.",
    "MATCH (s:Stair)-[:containsInBoundingBox]->(w:Wall) RETURN s.name AS stair, w.name AS wall ORDER BY s.name")

add("Which spaces are in the bounding box of Treppe-1-OG?",
    "MATCH (s:Stair {name: 'Treppe-1-OG'})-[:containsInBoundingBox]->(sp:Space) RETURN sp.name AS space")

add("For every wall in the Keller, list its sub-elements and their defect categories.",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall)-[:hasSubElement]->(sub) WHERE st.label = ['Keller'] OPTIONAL MATCH (sub)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) RETURN w.name AS wall, sub.name AS subElement, labels(sub) AS type, defect.uri AS defect ORDER BY w.name, sub.name")

add("What walls are on both the Erdgeschoss and 1. Obergeschoss?",
    "MATCH (st1:Storey)-[:containsElement]->(w:Wall)<-[:containsElement]-(st2:Storey) WHERE st1.label = ['Erdgeschoss'] AND st2.label = ['1. Obergeschoss'] RETURN DISTINCT w.name AS wall ORDER BY w.name")

add("Find elements where the robot's LiDAR can detect defects.",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WHERE sensor.uri CONTAINS 'LiDAR' AND sensor.uri ENDS WITH 'LiDAR' MATCH (el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect) RETURN el.name AS element, labels(el) AS type, defect.uri AS defect ORDER BY el.name LIMIT 30")

add("Find elements where the thermal camera can detect defects.",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WHERE sensor.uri CONTAINS 'ThermalCamera' AND sensor.uri ENDS WITH 'ThermalCamera' MATCH (el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect) RETURN el.name AS element, labels(el) AS type, defect.uri AS defect ORDER BY el.name LIMIT 30")

add("Find all walls reachable from the robot through task relationships.",
    "MATCH (robot:Class)-[:PERFORMS]->(task:Class)-[:AFFECTS]->(el) WHERE robot.uri ENDS WITH 'OBRNITRobot' AND el:Stair OR el:Element RETURN robot.uri AS robot, task.uri AS task, el.name AS element ORDER BY el.name LIMIT 20")

add("What is the hop distance from Robot class to WallDefect through the ontology?",
    "MATCH p = (robot:Class)-[:PERFORMS|HAS|USES|subClassOf*1..5]->(target:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' AND target.uri CONTAINS 'WallDefect' RETURN length(p) AS hops, [n IN nodes(p) | n.uri] AS path LIMIT 5")

add("Find all pairs of elements connected by containsInBoundingBox within the same storey.",
    "MATCH (st:Storey)-[:containsElement]->(e1)-[:containsInBoundingBox]->(e2)<-[:containsElement]-(st) WHERE e1 <> e2 AND e1.name IS NOT NULL AND e2.name IS NOT NULL RETURN st.label AS storey, e1.name AS element1, e2.name AS element2 LIMIT 30")

add("Find walls that share a bounding box with doors.",
    "MATCH (w:Wall)-[:containsInBoundingBox]->(d:Door) RETURN w.name AS wall, d.name AS door ORDER BY w.name LIMIT 20")

add("For each stair, list adjacent walls and the defects they can be checked for.",
    "MATCH (s:Stair)-[:containsInBoundingBox]->(w:Wall)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) RETURN s.name AS stair, w.name AS wall, defect.uri AS defect ORDER BY s.name")

add("Which walls have both window and door sub-elements?",
    "MATCH (w:Wall)-[:hasSubElement]->(d:Door) MATCH (w)-[:hasSubElement]->(win:Window) RETURN DISTINCT w.name AS wall, collect(DISTINCT d.name) AS doors, collect(DISTINCT win.name) AS windows")

add("Find the shortest cross-ontology path from Robot to any wall instance.",
    "MATCH (robot:Class)-[:PERFORMS]->(task:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' MATCH (w:Wall)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) MATCH (sensor:Class)-[:CAN_DETECT]->(defect) MATCH (sensor)-[:USED_FOR]->(task) RETURN DISTINCT robot.uri AS robot, task.uri AS task, sensor.uri AS sensor, defect.uri AS defect, w.name AS wall ORDER BY w.name LIMIT 20")

add("Find all elements that have no inspection targets.",
    "MATCH (el) WHERE (el:Wall OR el:Door OR el:Window) AND NOT (el)-[:IS_POTENTIAL_INSPECTION_TARGET]->() RETURN el.name AS element, labels(el) AS type")

add("Find elements with both mismatch checks and inspection targets.",
    "MATCH (el)-[:SUBJECT_TO_MISMATCH_CHECK]->(m) MATCH (el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) RETURN el.name AS element, labels(el) AS type, m.uri AS mismatch, defect.uri AS defect ORDER BY el.name LIMIT 30")

add("Which spaces are on the 1st floor and contain elements that overlap with Wand-015?",
    "MATCH (st:Storey)-[:hasSpace]->(sp:Space) WHERE st.label = ['1. Obergeschoss'] MATCH (sp)-[:containsInBoundingBox]->(el) MATCH (w:Wall {name: 'Wand-015'})-[:containsInBoundingBox]->(el) RETURN sp.name AS space, el.name AS sharedElement LIMIT 20")

add("List all doors that are sub-elements of walls on the 2nd floor and their states.",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall)-[:hasSubElement]->(d:Door) WHERE st.label = ['2. Obergeschoss'] OPTIONAL MATCH (d)-[:HAS_STATE_CLASS]->(state:Class) RETURN w.name AS wall, d.name AS door, collect(DISTINCT state.uri) AS states ORDER BY w.name, d.name")

add("Find all elements on Erdgeschoss that are obstacles for the robot.",
    "MATCH (st:Storey)-[:containsElement]->(f:Furniture)-[:CAN_BE]->(obs:Class) WHERE st.label = ['Erdgeschoss'] AND obs.uri CONTAINS 'Obstacle' RETURN f.name AS furniture, obs.uri AS obstacleClass LIMIT 30")

add("What are the doors connecting two specific spaces?",
    "MATCH (sp1:Space)-[:HAS_ACCESS_POINT]->(d:Door)<-[:HAS_ACCESS_POINT]-(sp2:Space) WHERE sp1 <> sp2 RETURN sp1.name AS space1, d.name AS door, sp2.name AS space2 ORDER BY sp1.name LIMIT 20")

add("Show all class-to-class derived edges from the semantic inspection layer.",
    "MATCH (a:Class)-[r]->(b:Class) WHERE r.derivedFrom = 'semantic_inspection_layer' RETURN a.uri AS source, type(r) AS rel, b.uri AS target ORDER BY type(r), a.uri LIMIT 50")

add("Which OBRNIT classes use PathPlanning?",
    "MATCH (c:Class)-[:USES]->(pp:Class) WHERE pp.uri CONTAINS 'PathPlanning' RETURN c.uri AS class, pp.uri AS pathPlanning")

add("What does the NavigationTask use?",
    "MATCH (nt:Class)-[:USES]->(used:Class) WHERE nt.uri CONTAINS 'NavigationTask' AND nt.uri ENDS WITH 'NavigationTask' RETURN nt.uri AS navTask, used.uri AS uses ORDER BY used.uri")

add("Which doors are on more than one storey and what defects can they have?",
    "MATCH (st:Storey)-[:containsElement]->(d:Door) WITH d, count(DISTINCT st) AS cnt WHERE cnt > 1 OPTIONAL MATCH (d)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) RETURN d.name AS door, cnt AS storeyCount, collect(DISTINCT defect.uri) AS defects ORDER BY d.name")

add("Which walls span all four main storeys?",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WITH w.name AS wall, count(DISTINCT st) AS cnt WHERE cnt >= 4 RETURN wall, cnt AS storeyCount ORDER BY wall")

add("What elements have both geometry data and inspection targets?",
    "MATCH (el)-[:hasGeometry]->(g:Geometry) MATCH (el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WHERE el.name IS NOT NULL RETURN DISTINCT el.name AS element, labels(el) AS type, defect.uri AS defect ORDER BY el.name LIMIT 30")

add("For each space on the Erdgeschoss, show its doors and navigation node type.",
    "MATCH (st:Storey)-[:hasSpace]->(sp:Space) WHERE st.label = ['Erdgeschoss'] OPTIONAL MATCH (sp)-[:HAS_ACCESS_POINT]->(d:Door) OPTIONAL MATCH (sp)-[:GENERATES_NODE]->(node:Class) RETURN sp.name AS space, collect(DISTINCT d.name) AS doors, collect(DISTINCT node.uri) AS nodeTypes ORDER BY sp.name")

# ==========================================================================
# CAT 12: NATURAL LANGUAGE VARIANTS (rewritten questions) (75 samples)
# ==========================================================================
add("Can you show me every wall in this building?",
    "MATCH (w:Wall) RETURN w.name AS wall ORDER BY w.name")

add("I need a list of all the doors on each floor.",
    "MATCH (st:Storey)-[:containsElement]->(d:Door) RETURN st.label AS storey, d.name AS door ORDER BY st.elevation, d.name")

add("What's the tallest window in this building?",
    "MATCH (w:Window) WHERE w.height IS NOT NULL RETURN w.name AS window, w.height AS height ORDER BY w.height DESC LIMIT 1")

add("Tell me about the sensors on the inspection robot.",
    "MATCH (r:OBRNITRobot)-[:HAS]->(sensor) WHERE sensor:OBRNITRGBCamera OR sensor:OBRNITThermalCamera OR sensor:OBRNITLiDAR RETURN labels(sensor) AS sensorType, sensor.OBRNIThasModel AS model, sensor.OBRNIThasWeight AS weight")

add("How thick are the walls on the ground floor?",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WHERE st.label = ['Erdgeschoss'] AND w.dicke IS NOT NULL RETURN w.name AS wall, w.dicke AS thickness ORDER BY w.dicke DESC")

add("Which floor has the most rooms?",
    "MATCH (st:Storey)-[:hasSpace]->(sp:Space) WITH st, count(sp) AS cnt RETURN st.label AS storey, cnt AS spaceCount ORDER BY cnt DESC LIMIT 1")

add("Show me all the building elements that can be inspected.",
    "MATCH (el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) RETURN DISTINCT el.name AS element, labels(el) AS type, defect.uri AS defect ORDER BY el.name LIMIT 50")

add("What kind of defects should I check for on wall Wand-015?",
    "MATCH (w:Wall {name: 'Wand-015'})-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) RETURN defect.uri AS defectClass")

add("Can the robot's camera detect cracks in walls?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WHERE sensor.uri CONTAINS 'RGBCamera' AND defect.uri CONTAINS 'WallDefect' RETURN sensor.uri AS sensor, defect.uri AS defect")

add("What rooms are on the second floor?",
    "MATCH (st:Storey)-[:hasSpace]->(sp:Space) WHERE st.label = ['2. Obergeschoss'] RETURN sp.name AS room, sp.raumname AS roomName ORDER BY sp.name")

add("How many chairs are in the whole building?",
    "MATCH (f:Furniture {name: 'Stuhl'}) RETURN count(f) AS chairCount")

add("What connects the spaces to the walls?",
    "MATCH (sp:Space)-[:containsInBoundingBox]->(w:Wall) RETURN sp.name AS space, w.name AS wall ORDER BY sp.name LIMIT 30")

add("Give me a breakdown of element types per floor.",
    "MATCH (st:Storey)-[:containsElement]->(el) UNWIND labels(el) AS lbl WITH st, lbl WHERE NOT lbl IN ['Resource', 'Element'] RETURN st.label AS storey, lbl AS type, count(*) AS count ORDER BY st.elevation, count DESC")

add("Which parts of the building need a thermal camera inspection?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WHERE sensor.uri CONTAINS 'ThermalCamera' MATCH (el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect) RETURN DISTINCT el.name AS element, labels(el) AS type, defect.uri AS defect ORDER BY el.name LIMIT 30")

add("Is there a basement in this building?",
    "MATCH (st:Storey) WHERE st.label = ['Keller'] RETURN st.label AS storey, st.elevation AS elevation")

add("How high is the building overall?",
    "MATCH (st:Storey) RETURN max(st.elevation) - min(st.elevation) AS buildingHeight")

add("Where is wall Wand-015 located?",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall {name: 'Wand-015'}) RETURN st.label AS storey, st.elevation AS elevation ORDER BY st.elevation")

add("What doors are embedded in wall Wand-015?",
    "MATCH (w:Wall {name: 'Wand-015'})-[:hasSubElement]->(d:Door) RETURN d.name AS door")

add("Can the robot navigate stairs?",
    "MATCH (r:OBRNITRobot) RETURN r.OBRNIThasMobilityStairClimbing AS stairClimbingCapability")

add("Show me walls that span the entire building height.",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WITH w.name AS wall, count(DISTINCT st) AS cnt WHERE cnt >= 4 RETURN wall, cnt AS storeySpan ORDER BY wall")

add("What defects could be found in a window?",
    "MATCH (el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WHERE el:Window RETURN DISTINCT defect.uri AS defect ORDER BY defect.uri")

add("Which sensor has the best accuracy?",
    "MATCH (l:OBRNITLiDAR) RETURN l.OBRNIThasModel AS model, l.OBRNIThasMesurementAcuracy AS accuracy ORDER BY l.OBRNIThasMesurementAcuracy")

add("How many rooms does each floor have?",
    "MATCH (st:Storey)-[:hasSpace]->(sp:Space) RETURN st.label AS storey, count(sp) AS roomCount ORDER BY st.elevation")

add("What is on the rooftop level?",
    "MATCH (st:Storey)-[:containsElement]->(el) WHERE st.label = ['Dachgeschoss'] UNWIND labels(el) AS lbl WITH lbl WHERE NOT lbl IN ['Resource', 'Element'] RETURN lbl AS type, count(*) AS count ORDER BY count DESC")

add("Show everything about the Keller (basement).",
    "MATCH (st:Storey)-[:containsElement]->(el) WHERE st.label = ['Keller'] RETURN el.name AS element, labels(el) AS type ORDER BY el.name")

add("How fast can the robot move?",
    "MATCH (r:OBRNITRobot) RETURN r.OBRNIThasMobilitySpeed AS speed, r.OBRNIThasMobilityAgility AS agility")

add("What walls are adjacent to space 321?",
    "MATCH (sp:Space {name: '321'})-[:containsInBoundingBox]->(w:Wall) RETURN w.name AS wall ORDER BY w.name")

add("Show me how the building is organized from top to bottom.",
    "MATCH (st:Storey) RETURN st.label AS storey, st.elevation AS elevation ORDER BY st.elevation DESC")

add("What inspection equipment does the robot carry?",
    "MATCH (r:OBRNITRobot)-[:HAS]->(sensor) RETURN labels(sensor) AS equipment, sensor.OBRNIThasModel AS model ORDER BY labels(sensor)")

add("Are there any HVAC system defects the robot can detect?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WHERE defect.uri CONTAINS 'HVACSystemDefect' RETURN sensor.uri AS sensor, defect.uri AS defect")

add("How many elements are there on each floor?",
    "MATCH (st:Storey)-[:containsElement]->(el) RETURN st.label AS storey, count(el) AS elementCount ORDER BY st.elevation")

add("Which sensor detects the most types of defects?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WITH sensor, count(defect) AS cnt RETURN sensor.uri AS sensor, cnt AS defectCount ORDER BY cnt DESC LIMIT 1")

add("List all the different types of defects the robot can find in this building.",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) RETURN DISTINCT defect.uri AS defect ORDER BY defect.uri")

add("What is the thickest wall and where is it?",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WHERE w.dicke IS NOT NULL RETURN w.name AS wall, w.dicke AS thickness, st.label AS storey ORDER BY w.dicke DESC LIMIT 1")

add("Show all the stairs and which floors they connect.",
    "MATCH (st:Storey)-[:containsElement]->(s:Stair) RETURN s.name AS stair, st.label AS storey ORDER BY s.name, st.elevation")

add("I want to know what a wall inspection looks like for Wand-005.",
    "MATCH (w:Wall {name: 'Wand-005'})-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) MATCH (sensor:Class)-[:CAN_DETECT]->(defect) RETURN w.name AS wall, defect.uri AS defect, sensor.uri AS sensor ORDER BY sensor.uri")

add("Find all walls with their sub-elements on each storey.",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall)-[:hasSubElement]->(sub) RETURN st.label AS storey, w.name AS wall, sub.name AS subElement, labels(sub) AS type ORDER BY st.elevation, w.name LIMIT 50")

add("What elements overlap with space 215?",
    "MATCH (sp:Space {name: '215'})-[:containsInBoundingBox]->(el) RETURN el.name AS element, labels(el) AS type LIMIT 20")

add("I need to check all windows on the 2nd floor. What do I look for?",
    "MATCH (st:Storey)-[:containsElement]->(w:Window)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WHERE st.label = ['2. Obergeschoss'] RETURN w.name AS window, defect.uri AS defect ORDER BY w.name")

add("What is the material of windows in this building?",
    "MATCH (w:Window) WHERE w.konstruktionsmaterial IS NOT NULL RETURN DISTINCT w.name AS window, w.konstruktionsmaterial AS material ORDER BY w.name")

add("Which walls have the most interfaces?",
    "MATCH (i:Interface)-[:interfaceOf]->(w:Wall) WITH w, count(i) AS cnt RETURN w.name AS wall, cnt AS interfaceCount ORDER BY cnt DESC LIMIT 5")

add("Which floor has the most desks?",
    "MATCH (st:Storey)-[:containsElement]->(f:Furniture {name: 'Schreibtisch'}) WITH st, count(f) AS cnt RETURN st.label AS storey, cnt AS deskCount ORDER BY cnt DESC LIMIT 1")

add("Are there columns on any floor?",
    "MATCH (st:Storey)-[:containsElement]->(c:Column) RETURN st.label AS storey, c.name AS column")

add("How many elements generate navigation nodes?",
    "MATCH (el)-[:GENERATES_NODE]->(node:Class) RETURN count(DISTINCT el) AS count")

add("Find large spaces with floor area greater than 50.",
    "MATCH (sp:Space) WHERE sp.grossFloorArea > 50 RETURN sp.name AS space, sp.raumname AS roomName, sp.grossFloorArea AS area ORDER BY sp.grossFloorArea DESC")

add("What spaces generate NodeInsideSpace?",
    "MATCH (sp:Space)-[:GENERATES_NODE]->(node:Class) WHERE node.uri CONTAINS 'NodeInsideSpace' RETURN sp.name AS space ORDER BY sp.name")

add("How wide is the widest door?",
    "MATCH (d:Door) WHERE d.overallWidth IS NOT NULL RETURN d.name AS door, d.overallWidth AS width ORDER BY d.overallWidth DESC LIMIT 1")

add("What's the sill height for all windows on the ground floor?",
    "MATCH (st:Storey)-[:containsElement]->(w:Window) WHERE st.label = ['Erdgeschoss'] AND w.brXFCXstungshXFXhe IS NOT NULL RETURN w.name AS window, w.brXFCXstungshXFXhe AS sillHeight ORDER BY w.brXFCXstungshXFXhe")

add("Show me the complete path from the building to any door defect.",
    "MATCH (b:Building)-[:hasStorey]->(st:Storey)-[:containsElement]->(d:Door)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WHERE defect.uri CONTAINS 'DoorDefect' RETURN b.label AS building, st.label AS storey, d.name AS door, defect.uri AS defect ORDER BY st.elevation, d.name LIMIT 30")

add("What is the total volume of all spaces in the building?",
    "MATCH (sp:Space) WHERE sp.grossVolume IS NOT NULL RETURN sum(sp.grossVolume) AS totalSpaceVolume")

add("Which spaces have the tallest ceiling?",
    "MATCH (sp:Space) WHERE sp.height IS NOT NULL RETURN sp.name AS space, sp.raumname AS roomName, sp.height AS height ORDER BY sp.height DESC LIMIT 5")

add("How many unique defect classes can the robot detect across all sensors?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) RETURN count(DISTINCT defect) AS uniqueDefectCount")

add("Can the LiDAR measure with millimeter accuracy?",
    "MATCH (l:OBRNITLiDAR) RETURN l.OBRNIThasModel AS model, l.OBRNIThasMesurementAcuracy AS accuracy")

add("Which storey has the most diverse element types?",
    "MATCH (st:Storey)-[:containsElement]->(el) UNWIND labels(el) AS lbl WITH st, lbl WHERE NOT lbl IN ['Resource', 'Element'] WITH st, count(DISTINCT lbl) AS diversity RETURN st.label AS storey, diversity ORDER BY diversity DESC LIMIT 1")

add("What's the average area of windows?",
    "MATCH (w:Window) WHERE w.area IS NOT NULL RETURN avg(w.area) AS avgArea")

add("Find all walls that don't have sub-elements.",
    "MATCH (w:Wall) WHERE NOT (w)-[:hasSubElement]->() RETURN w.name AS wall ORDER BY w.name")

add("How many walls don't have sub-elements?",
    "MATCH (w:Wall) WHERE NOT (w)-[:hasSubElement]->() RETURN count(w) AS count")

add("Show all rooms with more than 3 windows.",
    "MATCH (st:Storey)-[:hasSpace]->(sp:Space)-[:containsInBoundingBox]->(w:Window) WITH sp, count(w) AS cnt WHERE cnt > 3 RETURN sp.name AS space, sp.raumname AS roomName, cnt AS windowCount ORDER BY cnt DESC")

add("What inspection information is available for the Dachgeschoss?",
    "MATCH (st:Storey)-[:containsElement]->(el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WHERE st.label = ['Dachgeschoss'] RETURN el.name AS element, labels(el) AS type, defect.uri AS defect ORDER BY el.name LIMIT 30")

add("Which defects are unique to only one sensor?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WITH defect, count(DISTINCT sensor) AS sensorCount WHERE sensorCount = 1 MATCH (s:Class)-[:CAN_DETECT]->(defect) RETURN defect.uri AS defect, s.uri AS onlySensor")

add("What glass defects can be detected and by which sensor?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WHERE defect.uri CONTAINS 'GlassDefect' RETURN sensor.uri AS sensor, defect.uri AS defect")

add("Find all relations from/to the BIM mismatch class.",
    "MATCH (n)-[r]-(m) WHERE m.uri CONTAINS 'Mismatch' AND NOT n:Restriction RETURN n.uri AS node, type(r) AS rel, m.uri AS mismatch LIMIT 30")

add("Show all walls that share a storey with stair Treppe-EG.",
    "MATCH (st:Storey)-[:containsElement]->(s:Stair {name: 'Treppe-EG'}) MATCH (st)-[:containsElement]->(w:Wall) RETURN st.label AS storey, w.name AS wall ORDER BY w.name")

add("What building elements have geometry data?",
    "MATCH (el)-[:hasGeometry]->(g:Geometry) WHERE el.name IS NOT NULL RETURN el.name AS element, labels(el) AS type ORDER BY el.name LIMIT 30")

add("Show the door-pair count for each wall (how many doors does each wall embed).",
    "MATCH (w:Wall)-[:hasSubElement]->(d:Door) WITH w.name AS wall, count(d) AS doorCount RETURN wall, doorCount ORDER BY doorCount DESC")

add("Which walls are load-bearing and on which floors?",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WHERE w.tragendeFunktion = 'Tragend' RETURN st.label AS storey, w.name AS wall ORDER BY st.elevation, w.name")

add("Find all wall names that appear on exactly one storey.",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WITH w.name AS wall, count(DISTINCT st) AS cnt WHERE cnt = 1 RETURN wall ORDER BY wall")

add("Which sensor can detect the most different defect types?",
    "MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WITH sensor, count(DISTINCT defect) AS cnt RETURN sensor.uri AS sensor, cnt AS detectableDefectCount ORDER BY cnt DESC LIMIT 1")

# ==========================================================================
# CAT 13: ADDITIONAL SAMPLES TO REACH 500 (41 samples)
# ==========================================================================
add("What are the names of all elements with the label Railing?",
    "MATCH (r:Railing) RETURN r.name AS railing ORDER BY r.name")

add("Show all containsElement relationships from Erdgeschoss storey.",
    "MATCH (st:Storey)-[r:containsElement]->(el) WHERE st.label = ['Erdgeschoss'] RETURN type(r) AS rel, el.name AS element, labels(el) AS type ORDER BY el.name")

add("Which walls are contained in bounding boxes of spaces on the 1st floor?",
    "MATCH (st:Storey)-[:hasSpace]->(sp:Space)-[:containsInBoundingBox]->(w:Wall) WHERE st.label = ['1. Obergeschoss'] RETURN sp.name AS space, w.name AS wall ORDER BY sp.name, w.name LIMIT 30")

add("How many containsInBoundingBox relationships exist?",
    "MATCH ()-[r:containsInBoundingBox]->() RETURN count(r) AS count")

add("Show all relationship types going out from Wall nodes.",
    "MATCH (w:Wall)-[r]->() RETURN DISTINCT type(r) AS relType ORDER BY relType")

add("Show all relationship types going out from Door nodes.",
    "MATCH (d:Door)-[r]->() RETURN DISTINCT type(r) AS relType ORDER BY relType")

add("Show all relationship types going out from Space nodes.",
    "MATCH (sp:Space)-[r]->() RETURN DISTINCT type(r) AS relType ORDER BY relType")

add("Which walls have geometry data available?",
    "MATCH (w:Wall)-[:hasGeometry]->(g:Geometry) RETURN w.name AS wall ORDER BY w.name")

add("Which doors have geometry data?",
    "MATCH (d:Door)-[:hasGeometry]->(g:Geometry) RETURN d.name AS door ORDER BY d.name LIMIT 20")

add("Show all walls and count their interfaces.",
    "MATCH (i:Interface)-[:interfaceOf]->(w:Wall) WITH w, count(i) AS cnt RETURN w.name AS wall, cnt AS interfaceCount ORDER BY cnt DESC")

add("What storey is at elevation 0?",
    "MATCH (st:Storey) WHERE st.elevation = 0.0 RETURN st.label AS storey")

add("What storey is at elevation 3?",
    "MATCH (st:Storey) WHERE st.elevation = 3.0 RETURN st.label AS storey")

add("What storey is at elevation 6?",
    "MATCH (st:Storey) WHERE st.elevation = 6.0 RETURN st.label AS storey")

add("What storey is at elevation 9?",
    "MATCH (st:Storey) WHERE st.elevation = 9.0 RETURN st.label AS storey")

add("Find all spaces accessible through doors from space 001.",
    "MATCH (sp1:Space {name: '001'})-[:HAS_ACCESS_POINT]->(d:Door)<-[:HAS_ACCESS_POINT]-(sp2:Space) WHERE sp1 <> sp2 RETURN sp1.name AS fromSpace, d.name AS door, sp2.name AS toSpace")

add("How many spaces have door access points?",
    "MATCH (sp:Space)-[:HAS_ACCESS_POINT]->(d:Door) RETURN count(DISTINCT sp) AS spacesWithDoors")

add("What is the net volume of wall Wand-003?",
    "MATCH (w:Wall {name: 'Wand-003'}) RETURN w.netVolume AS netVolume")

add("What is the gross side area of wall Wand-027?",
    "MATCH (w:Wall {name: 'Wand-027'}) RETURN w.grossSideArea AS grossSideArea")

add("Show the depth of all windows.",
    "MATCH (w:Window) WHERE w.depth IS NOT NULL RETURN w.name AS window, w.depth AS depth ORDER BY w.depth DESC")

add("Which columns are on which floor?",
    "MATCH (st:Storey)-[:containsElement]->(c:Column) RETURN st.label AS storey, c.name AS column, c.hXFXhe AS height ORDER BY st.elevation")

add("What is the height of each column?",
    "MATCH (c:Column) RETURN c.name AS column, c.hXFXhe AS height, c.length AS length ORDER BY c.name")

add("Show all railing heights.",
    "MATCH (r:Railing) WHERE r.hXFXhe IS NOT NULL RETURN r.name AS railing, r.hXFXhe AS height ORDER BY r.name")

add("Which railings are on the 1st floor?",
    "MATCH (st:Storey)-[:containsElement]->(r:Railing) WHERE st.label = ['1. Obergeschoss'] RETURN r.name AS railing ORDER BY r.name")

add("Show all OBRNIT class URIs that contain 'Inspection'.",
    "MATCH (c:Class) WHERE c.uri CONTAINS 'Inspection' RETURN c.uri AS class ORDER BY c.uri")

add("What space category types exist?",
    "MATCH (sp:Space) WHERE sp.raumkategorie IS NOT NULL RETURN DISTINCT sp.raumkategorie AS category, count(sp) AS count ORDER BY count DESC")

add("Find all pairs of interfacing elements (connected by shared Interface).",
    "MATCH (i:Interface)-[:interfaceOf]->(a) MATCH (i)-[:interfaceOf]->(b) WHERE id(a) < id(b) AND a.name IS NOT NULL AND b.name IS NOT NULL RETURN a.name AS element1, b.name AS element2 LIMIT 30")

add("Which robot sensors have the widest field of view?",
    "MATCH (l:OBRNITLiDAR) RETURN l.OBRNIThasModel AS model, l.OBRNIThasHorizentalFoV AS hFoV, l.OBRNIThasVerticalFoV AS vFoV")

add("How many CAN_BE relationships exist?",
    "MATCH ()-[r:CAN_BE]->() RETURN count(r) AS count")

add("How many GENERATES_NODE relationships exist?",
    "MATCH ()-[r:GENERATES_NODE]->() RETURN count(r) AS count")

add("Show all HAS_ACCESS_POINT relationships.",
    "MATCH (sp:Space)-[r:HAS_ACCESS_POINT]->(d:Door) RETURN sp.name AS space, d.name AS door ORDER BY sp.name")

add("What are all storey heights?",
    "MATCH (st:Storey) WHERE st.height IS NOT NULL RETURN st.label AS storey, st.height AS height ORDER BY st.elevation")

add("Which elements have an AFFECTS relationship?",
    "MATCH (src)-[r:AFFECTS]->(tgt) RETURN DISTINCT src.uri AS source, tgt.uri AS target, r.derivedFrom AS derivedFrom ORDER BY source LIMIT 20")

add("What evidence types exist in OBRNIT?",
    "MATCH (c:Class) WHERE c.uri CONTAINS 'Evidence' RETURN c.uri AS evidenceClass ORDER BY c.uri")

add("What collected data types does OBRNIT define?",
    "MATCH (c:Class) WHERE c.uri CONTAINS 'CollectedData' OR c.uri CONTAINS 'Image' OR c.uri CONTAINS 'PointCloud' OR c.uri CONTAINS 'Temperature' RETURN c.uri AS dataClass ORDER BY c.uri")

add("Which OBRNIT classes are related to FieldOfView?",
    "MATCH (c:Class) WHERE c.uri CONTAINS 'FieldOfView' RETURN c.uri AS fovClass ORDER BY c.uri")

add("What safety distance classes exist in OBRNIT?",
    "MATCH (c:Class) WHERE c.uri CONTAINS 'SafetyDistance' RETURN c.uri AS class ORDER BY c.uri")

add("Show all elements that generate navigation nodes on Erdgeschoss.",
    "MATCH (st:Storey)-[:hasSpace]->(sp:Space)-[:GENERATES_NODE]->(node:Class) WHERE st.label = ['Erdgeschoss'] RETURN sp.name AS space, node.uri AS nodeClass ORDER BY sp.name")

add("What type of data does the RGB camera capture?",
    "MATCH (sensor:Class)-[:CAPTURES]->(data:Class) WHERE sensor.uri CONTAINS 'RGBCamera' RETURN data.uri AS capturedData")

add("What data does the LiDAR capture?",
    "MATCH (sensor:Class)-[:CAPTURES]->(data:Class) WHERE sensor.uri CONTAINS 'LiDAR' RETURN data.uri AS capturedData")

add("What data does the thermal camera capture?",
    "MATCH (sensor:Class)-[:CAPTURES]->(data:Class) WHERE sensor.uri CONTAINS 'ThermalCamera' RETURN data.uri AS capturedData")

add("Are there any temporary structures defined in the OBRNIT ontology?",
    "MATCH (c:Class) WHERE c.uri CONTAINS 'TemporaryStructure' RETURN c.uri AS class ORDER BY c.uri")

# print count
print(f"Generated {len(samples)} samples.")

# ===========================================================================
# WRITE THE JSONL
# ===========================================================================
OUTPUT = "/home/reddy/Documents/Thesis_Sync/Finetuning/finalized_data/train_bim_500.jsonl"
random.shuffle(samples)
with open(OUTPUT, 'w', encoding='utf-8') as f:
    for s in samples:
        f.write(json.dumps(s, ensure_ascii=False) + "\n")

print(f"Written to {OUTPUT}")
