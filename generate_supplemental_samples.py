#!/usr/bin/env python3
"""
Generate supplemental BIM fine-tuning samples (JSONL) for Text-to-Cypher.
Fills gaps identified in gap analysis:
  1. Navigation / Path Planning  (~40 samples)
  2. HTN / Task Planning         (~35 samples)
  3. Constraint / Feasibility    (~25 samples)
  4. Evidence / Data Collection   (~20 samples)
  5. Lifecycle Phases             (~15 samples)
  6. Robot Type Reasoning UGV/UAV (~20 samples)

Appends to existing train_bim_500.jsonl producing train_bim_augmented.jsonl
"""

import json, os

# ---------------------------------------------------------------------------
# Reuse same schema text from original dataset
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

samples = []

def add(q, c):
    samples.append({"instruction": INSTRUCTION, "schema": SCHEMA_TEXT, "input": q, "output": c})

# ==========================================================================
# CAT A: NAVIGATION / PATH PLANNING  (~40 samples)
# ==========================================================================

# --- Navigation Network structure ---
add("What does a NavigationNetwork consist of?",
    "MATCH (nn:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITNavigationNetwork'})-[:HAS]->(part:Class) RETURN part.uri AS component")

add("Show the structure of a NavigationNetwork including nodes and links.",
    "MATCH (nn:Class)-[:HAS]->(part:Class) WHERE nn.uri CONTAINS 'OBRNITNavigationNetwork' RETURN nn.uri AS network, part.uri AS component")

add("What are the components of a navigation path?",
    "MATCH (p:Class)-[:HAS]->(comp:Class) WHERE p.uri CONTAINS 'OBRNITPath' AND NOT p.uri CONTAINS 'PathPlanning' AND NOT p.uri CONTAINS 'PathReplanning' RETURN comp.uri AS pathComponent")

add("What properties does a Path have in the navigation ontology?",
    "MATCH (p:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITPath'})-[:HAS]->(prop:Class) RETURN prop.uri AS property")

add("Show what PathPlanning consists of.",
    "MATCH (pp:Class)-[:HAS]->(part:Class) WHERE pp.uri CONTAINS 'OBRNITPathPlanning' AND NOT pp.uri CONTAINS 'Method' RETURN part.uri AS component")

add("What methods does PathPlanning use?",
    "MATCH (pp:Class)-[:HAS]->(m:Class) WHERE pp.uri CONTAINS 'OBRNITPathPlanning' RETURN m.uri AS method")

add("Does PathReplanning use PathPlanning?",
    "MATCH (pr:Class)-[:USES]->(pp:Class) WHERE pr.uri CONTAINS 'PathReplanning' AND pp.uri CONTAINS 'PathPlanning' RETURN pr.uri AS replanning, pp.uri AS planning")

add("What causes path replanning?",
    "MATCH (cause:Class)-[:CAUSES]->(pr:Class) WHERE pr.uri CONTAINS 'PathReplanning' RETURN cause.uri AS cause")

add("What is the relationship between ObstacleForRobot and PathReplanning?",
    "MATCH (obs:Class)-[r]->(pr:Class) WHERE obs.uri CONTAINS 'ObstacleForRobot' AND pr.uri CONTAINS 'PathReplanning' RETURN obs.uri AS obstacle, type(r) AS relationship, pr.uri AS replanning")

# --- Node types ---
add("What types of navigation nodes exist?",
    "MATCH (n:Class)-[:subClassOf]->(parent:Class) WHERE parent.uri CONTAINS 'OBRNITNode' AND NOT parent.uri CONTAINS 'NodeOn' AND NOT parent.uri CONTAINS 'NodeInside' RETURN n.uri AS nodeType")

add("What subtypes of Node are defined in the navigation ontology?",
    "MATCH (sub:Class)-[:subClassOf*1..2]->(n:Class) WHERE n.uri = 'https://www.obrnit.info/obrnitfiles/OBRNITNode' RETURN sub.uri AS subtype")

add("What are the subtypes of NodeOnPath?",
    "MATCH (sub:Class)-[:subClassOf]->(nop:Class) WHERE nop.uri CONTAINS 'OBRNITNodeOnPath' RETURN sub.uri AS subtype")

add("Show the Origin, Destination, and WayNode classes and how they relate to NodeOnPath.",
    "MATCH (sub:Class)-[:subClassOf]->(nop:Class) WHERE nop.uri CONTAINS 'OBRNITNodeOnPath' AND (sub.uri CONTAINS 'Origin' OR sub.uri CONTAINS 'Destination' OR sub.uri CONTAINS 'WayNode') RETURN sub.uri AS nodeType, nop.uri AS parent")

# --- Spaces generating navigation nodes ---
add("Which spaces generate navigation nodes?",
    "MATCH (sp:Space)-[:GENERATES_NODE]->(nc:Class) RETURN sp.name AS space, nc.uri AS nodeClass ORDER BY sp.name")

add("How many spaces have navigation nodes?",
    "MATCH (sp:Space)-[:GENERATES_NODE]->(nc:Class) RETURN count(DISTINCT sp) AS spacesWithNodes")

add("List all spaces that generate a NodeInsideSpace.",
    "MATCH (sp:Space)-[:GENERATES_NODE]->(nc:Class) WHERE nc.uri CONTAINS 'NodeInsideSpace' RETURN sp.name AS space ORDER BY sp.name")

add("Which spaces on storey Erdgeschoss generate navigation nodes?",
    "MATCH (st:Storey {label: 'Erdgeschoss'})-[:hasSpace]->(sp:Space)-[:GENERATES_NODE]->(nc:Class) RETURN sp.name AS space, nc.uri AS nodeClass")

add("Show navigation nodes generated by spaces on the 1. Obergeschoss.",
    "MATCH (st:Storey {label: '1. Obergeschoss'})-[:hasSpace]->(sp:Space)-[:GENERATES_NODE]->(nc:Class) RETURN sp.name AS space, nc.uri AS nodeType ORDER BY sp.name")

# --- Access points ---
add("Which spaces have access points?",
    "MATCH (sp:Space)-[:HAS_ACCESS_POINT]->(d:Door) RETURN sp.name AS space, d.name AS accessDoor")

add("Show the doors that serve as access points for spaces.",
    "MATCH (sp:Space)-[:HAS_ACCESS_POINT]->(d:Door) RETURN sp.name AS space, d.name AS door ORDER BY sp.name")

add("How many spaces have door access points?",
    "MATCH (sp:Space)-[:HAS_ACCESS_POINT]->(d:Door) RETURN count(DISTINCT sp) AS spacesWithAccessPoints")

# --- Elements affecting navigation ---
add("Which building element classes affect the NavigationTask?",
    "MATCH (cls:Class)-[:AFFECTS]->(nt:Class) WHERE nt.uri CONTAINS 'OBRNITNavigationTask' RETURN cls.uri AS elementClass")

add("Do doors affect navigation tasks?",
    "MATCH (door:Class)-[:AFFECTS]->(nt:Class) WHERE door.uri CONTAINS 'buildingelement#Door' AND nt.uri CONTAINS 'NavigationTask' RETURN door.uri AS door, nt.uri AS task")

add("Do windows affect navigation tasks?",
    "MATCH (win:Class)-[:AFFECTS]->(nt:Class) WHERE win.uri CONTAINS 'buildingelement#Window' AND nt.uri CONTAINS 'NavigationTask' RETURN win.uri AS window, nt.uri AS task")

add("Which stair instances affect the navigation task?",
    "MATCH (s:Stair)-[:AFFECTS]->(nt:Class) WHERE nt.uri CONTAINS 'NavigationTask' RETURN s.name AS stair")

add("List all stairs that affect the NavigationTask and their properties.",
    "MATCH (s:Stair)-[:AFFECTS]->(nt:Class) WHERE nt.uri CONTAINS 'NavigationTask' RETURN s.name AS stair, s.anzahlDerSteigungen AS risers, s.steigungshXFXhe AS riserHeight ORDER BY s.name")

add("What elements in the building can affect navigation?",
    "MATCH (el)-[:AFFECTS]->(nt:Class) WHERE nt.uri CONTAINS 'NavigationTask' RETURN DISTINCT labels(el) AS elementType, el.name AS name ORDER BY name")

add("Does the Zone class affect navigation?",
    "MATCH (z:Class)-[:AFFECTS]->(nt:Class) WHERE z.uri CONTAINS 'bot#Zone' AND nt.uri CONTAINS 'NavigationTask' RETURN z.uri AS zone, nt.uri AS task")

# --- Navigation sensors ---
add("What sensors are used for navigation?",
    "MATCH (s:Class)-[:USED_FOR]->(nt:Class) WHERE nt.uri CONTAINS 'OBRNITNavigationTask' RETURN s.uri AS sensor")

add("Which sensors can be used for the NavigationTask?",
    "MATCH (s:Class)-[:USED_FOR]->(nt:Class) WHERE nt.uri CONTAINS 'NavigationTask' RETURN s.uri AS sensorClass ORDER BY s.uri")

add("Is LiDAR used for navigation?",
    "MATCH (lidar:Class)-[:USED_FOR]->(nt:Class) WHERE lidar.uri CONTAINS 'OBRNITLiDAR' AND nt.uri CONTAINS 'NavigationTask' RETURN lidar.uri AS sensor, nt.uri AS task")

add("Is GPS used for the NavigationTask?",
    "MATCH (gps:Class)-[:USED_FOR]->(nt:Class) WHERE gps.uri CONTAINS 'OBRNITGPS' AND nt.uri CONTAINS 'NavigationTask' RETURN gps.uri AS sensor, nt.uri AS task")

add("Is a DepthCamera used for navigation?",
    "MATCH (dc:Class)-[:USED_FOR]->(nt:Class) WHERE dc.uri CONTAINS 'DepthCamera' AND nt.uri CONTAINS 'NavigationTask' RETURN dc.uri AS sensor, nt.uri AS task")

add("What sensors are classified as NavigationSensors?",
    "MATCH (s:Class)-[:IS]->(ns:Class) WHERE ns.uri CONTAINS 'OBRNITNavigationSensor' RETURN s.uri AS sensor")

add("Which sensor types are NavigationSensors?",
    "MATCH (s:Class)-[:IS]->(ns:Class) WHERE ns.uri CONTAINS 'NavigationSensor' RETURN s.uri AS sensorType, ns.uri AS category ORDER BY s.uri")

# --- Movement types ---
add("What are the types of robot movement?",
    "MATCH (m:Class)-[:subClassOf]->(mov:Class) WHERE mov.uri CONTAINS 'OBRNITMovement' RETURN m.uri AS movementType")

add("What does HorizentalMove use for navigation?",
    "MATCH (hm:Class)-[:USES]->(link:Class) WHERE hm.uri CONTAINS 'OBRNITHorizentalMove' RETURN link.uri AS usedLink")

add("What does VerticalMove use?",
    "MATCH (vm:Class)-[:USES]->(el:Class) WHERE vm.uri CONTAINS 'VerticalMove' RETURN el.uri AS usedElement")

add("Show what links HorizentalMove uses for robot navigation between spaces.",
    "MATCH (hm:Class)-[:USES]->(link:Class) WHERE hm.uri CONTAINS 'HorizentalMove' RETURN hm.uri AS movement, link.uri AS linkType ORDER BY link.uri")

add("What constraints does Movement have?",
    "MATCH (mov:Class)-[:HAS]->(c:Class) WHERE mov.uri CONTAINS 'OBRNITMovement' RETURN c.uri AS constraint")

add("Show the full navigation chain from NavigationTask to PathPlanning to Path.",
    "MATCH (nt:Class)-[:USES]->(pp:Class)-[:HAS]->(p:Class) WHERE nt.uri CONTAINS 'NavigationTask' AND pp.uri CONTAINS 'PathPlanning' AND p.uri CONTAINS 'OBRNITPath' AND NOT p.uri CONTAINS 'Method' RETURN nt.uri AS task, pp.uri AS planning, p.uri AS path")


# ==========================================================================
# CAT B: HTN / TASK PLANNING  (~35 samples)
# ==========================================================================

# --- Robot performs tasks ---
add("What tasks does the Robot perform?",
    "MATCH (r:Class)-[:PERFORMS]->(t:Class) WHERE r.uri CONTAINS 'OBRNITRobot' RETURN t.uri AS task")

add("Show all task types that the Robot class can perform.",
    "MATCH (r:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITRobot'})-[:PERFORMS]->(task:Class) RETURN task.uri AS taskClass ORDER BY task.uri")

add("Does the Robot perform InspectionTasks?",
    "MATCH (r:Class)-[:PERFORMS]->(it:Class) WHERE r.uri CONTAINS 'OBRNITRobot' AND it.uri CONTAINS 'InspectionTask' RETURN r.uri AS robot, it.uri AS task")

add("Does the Robot perform NavigationTasks?",
    "MATCH (r:Class)-[:PERFORMS]->(nt:Class) WHERE r.uri CONTAINS 'OBRNITRobot' AND nt.uri CONTAINS 'NavigationTask' RETURN r.uri AS robot, nt.uri AS task")

# --- InspectionTask decomposition ---
add("What does an InspectionTask consist of?",
    "MATCH (it:Class)-[:HAS]->(comp:Class) WHERE it.uri CONTAINS 'OBRNITInspectionTask' RETURN comp.uri AS component")

add("What does an InspectionTask use?",
    "MATCH (it:Class)-[:USES]->(used:Class) WHERE it.uri CONTAINS 'OBRNITInspectionTask' RETURN used.uri AS usedMethod")

add("Show the components of an InspectionTask including inspection methods.",
    "MATCH (it:Class)-[r]->(comp:Class) WHERE it.uri CONTAINS 'OBRNITInspectionTask' AND type(r) IN ['HAS', 'USES'] RETURN type(r) AS relation, comp.uri AS component")

add("What inspection methods are available?",
    "MATCH (m:Class)-[:subClassOf]->(im:Class) WHERE im.uri CONTAINS 'OBRNITInspectionMethod' RETURN m.uri AS method")

add("What are the subtypes of InspectionMethod?",
    "MATCH (sub:Class)-[:subClassOf]->(im:Class) WHERE im.uri CONTAINS 'InspectionMethod' RETURN sub.uri AS methodType ORDER BY sub.uri")

add("What does VisualInspection use?",
    "MATCH (vi:Class)-[:USES]->(s:Class) WHERE vi.uri CONTAINS 'VisualInspection' RETURN s.uri AS sensor")

add("What does Measurement/Detection consist of?",
    "MATCH (md:Class)-[:HAS]->(comp:Class) WHERE md.uri CONTAINS 'Measurement' AND md.uri CONTAINS 'Detection' RETURN comp.uri AS component")

add("What is RemoteSensingMethod a subclass of?",
    "MATCH (rsm:Class)-[:subClassOf]->(parent:Class) WHERE rsm.uri CONTAINS 'RemoteSensingMethod' RETURN rsm.uri AS method, parent.uri AS parent")

# --- Which elements can be inspection targets ---
add("Which building element classes can be targets of an InspectionTask?",
    "MATCH (cls:Class)-[:CAN_BE_TARGET_OF]->(it:Class) WHERE it.uri CONTAINS 'InspectionTask' RETURN cls.uri AS elementClass ORDER BY cls.uri")

add("Can beams be targets of inspection tasks?",
    "MATCH (beam:Class)-[:CAN_BE_TARGET_OF]->(it:Class) WHERE beam.uri CONTAINS 'Beam' AND it.uri CONTAINS 'InspectionTask' RETURN beam.uri AS beam, it.uri AS task")

add("Can ceilings be inspection targets?",
    "MATCH (ceil:Class)-[:CAN_BE_TARGET_OF]->(it:Class) WHERE ceil.uri CONTAINS 'Ceiling' AND it.uri CONTAINS 'InspectionTask' RETURN ceil.uri AS ceiling, it.uri AS task")

add("Can railings be targets of an inspection task?",
    "MATCH (rail:Class)-[:CAN_BE_TARGET_OF]->(it:Class) WHERE rail.uri CONTAINS 'Railing' AND it.uri CONTAINS 'InspectionTask' RETURN rail.uri AS railing, it.uri AS task")

add("Can HVAC systems be inspection targets?",
    "MATCH (hvac:Class)-[:CAN_BE_TARGET_OF]->(it:Class) WHERE hvac.uri CONTAINS 'HVACSystem' AND it.uri CONTAINS 'InspectionTask' RETURN hvac.uri AS hvac, it.uri AS task")

add("List all elements that can be targets of an inspection task.",
    "MATCH (cls:Class)-[:CAN_BE_TARGET_OF]->(it:Class) WHERE it.uri CONTAINS 'InspectionTask' RETURN cls.uri AS targetClass")

# --- Sensors for tasks ---
add("Which sensors are used for inspection tasks?",
    "MATCH (s:Class)-[:USED_FOR]->(it:Class) WHERE it.uri CONTAINS 'InspectionTask' RETURN s.uri AS sensor")

add("Is the ThermalCamera used for inspection?",
    "MATCH (tc:Class)-[:USED_FOR]->(it:Class) WHERE tc.uri CONTAINS 'ThermalCamera' AND it.uri CONTAINS 'InspectionTask' RETURN tc.uri AS sensor, it.uri AS task")

add("Which sensors are used for both inspection and navigation tasks?",
    "MATCH (s:Class)-[:USED_FOR]->(t:Class) WHERE t.uri CONTAINS 'InspectionTask' OR t.uri CONTAINS 'NavigationTask' RETURN s.uri AS sensor, t.uri AS task ORDER BY s.uri, t.uri")

add("Compare sensors used for inspection vs navigation tasks.",
    "MATCH (s:Class)-[:USED_FOR]->(t:Class) WHERE t.uri CONTAINS 'InspectionTask' OR t.uri CONTAINS 'NavigationTask' RETURN t.uri AS taskType, collect(s.uri) AS sensors")

# --- Sensor → detect → defect chains ---
add("What defects can the RGBCamera detect?",
    "MATCH (rgb:Class)-[:CAN_DETECT]->(def:Class) WHERE rgb.uri CONTAINS 'OBRNITRGBCamera' RETURN def.uri AS defect ORDER BY def.uri")

add("What defects can the ThermalCamera detect?",
    "MATCH (tc:Class)-[:CAN_DETECT]->(def:Class) WHERE tc.uri CONTAINS 'OBRNITThermalCamera' RETURN def.uri AS defect ORDER BY def.uri")

add("Which sensor can detect WallDefects?",
    "MATCH (s:Class)-[:CAN_DETECT]->(wd:Class) WHERE wd.uri CONTAINS 'WallDefect' RETURN s.uri AS sensor")

add("Which sensor can detect HVACSystemDefects?",
    "MATCH (s:Class)-[:CAN_DETECT]->(hd:Class) WHERE hd.uri CONTAINS 'HVACSystemDefect' RETURN s.uri AS sensor")

add("Which sensors can detect CeilingDefects?",
    "MATCH (s:Class)-[:CAN_DETECT]->(cd:Class) WHERE cd.uri CONTAINS 'CeilingDefect' RETURN s.uri AS sensor")

add("Show the full chain: Robot has sensors that can detect specific defect types.",
    "MATCH (r:OBRNITRobot)-[:HAS]->(sensor)-[:INSTANCE_OF]->(sc:Class)-[:CAN_DETECT]->(defect:Class) RETURN labels(sensor) AS sensorType, sc.uri AS sensorClass, defect.uri AS detectableDefect")

add("What defect types does each sensor class target?",
    "MATCH (s:Class)-[:CAN_DETECT]->(d:Class) RETURN s.uri AS sensor, collect(d.uri) AS defects ORDER BY s.uri")

# --- What defect types target which elements ---
add("What element-specific defect types does BuildingDefect target?",
    "MATCH (bd:Class)-[:HAS_TARGET]->(def:Class) WHERE bd.uri CONTAINS 'BuildingDefect' RETURN def.uri AS defectType ORDER BY def.uri")

add("Show all BuildingDefect subtargets.",
    "MATCH (bd:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITBuildingDefect'})-[:HAS_TARGET]->(t:Class) RETURN t.uri AS targetDefect")

# --- Processor and ComputerVision ---
add("What does the Processor perform?",
    "MATCH (p:Class)-[:PERFORMS]->(cv:Class) WHERE p.uri CONTAINS 'OBRNITProcessor' RETURN cv.uri AS performedTask")

add("What does ComputerVision use?",
    "MATCH (cv:Class)-[:USES]->(data:Class) WHERE cv.uri CONTAINS 'ComputerVision' RETURN data.uri AS usedData")

add("Show the chain from Processor to ComputerVision to CollectedData.",
    "MATCH (proc:Class)-[:PERFORMS]->(cv:Class)-[:USES]->(data:Class) WHERE proc.uri CONTAINS 'Processor' AND cv.uri CONTAINS 'ComputerVision' RETURN proc.uri AS processor, cv.uri AS vision, data.uri AS data")

# --- NavigationTask decomposition ---
add("What does a NavigationTask consist of?",
    "MATCH (nt:Class)-[r]->(comp:Class) WHERE nt.uri CONTAINS 'OBRNITNavigationTask' AND type(r) IN ['HAS', 'USES'] RETURN type(r) AS relation, comp.uri AS component")

# --- Multi-hop task-related queries ---
add("Show the full inspection chain: Robot performs task, task uses methods, methods use sensors.",
    "MATCH (r:Class)-[:PERFORMS]->(it:Class)-[:USES]->(m:Class)-[:USES]->(s:Class) WHERE r.uri CONTAINS 'OBRNITRobot' AND it.uri CONTAINS 'InspectionTask' RETURN it.uri AS task, m.uri AS method, s.uri AS sensor")

add("Show the inspection pipeline: sensor detects defect, defect is targeted by BuildingDefect.",
    "MATCH (s:Class)-[:CAN_DETECT]->(d:Class)<-[:HAS_TARGET]-(bd:Class) WHERE bd.uri CONTAINS 'BuildingDefect' RETURN s.uri AS sensor, d.uri AS defect, bd.uri AS category")


# ==========================================================================
# CAT C: CONSTRAINT / FEASIBILITY  (~25 samples)
# ==========================================================================

# --- Safety distance and buffer zone ---
add("What does SafetyDistance affect?",
    "MATCH (sd:Class)-[:AFFECTS]->(target:Class) WHERE sd.uri CONTAINS 'SafetyDistance' RETURN target.uri AS affected")

add("What is the relationship between SafetyDistance and BufferZone?",
    "MATCH (sd:Class)-[r]->(bz:Class) WHERE sd.uri CONTAINS 'SafetyDistance' AND bz.uri CONTAINS 'BufferZone' RETURN sd.uri AS safety, type(r) AS relation, bz.uri AS buffer")

add("Is SafetyDistance a type of Constraint?",
    "MATCH (sd:Class)-[:subClassOf]->(c:Class) WHERE sd.uri CONTAINS 'SafetyDistance' RETURN sd.uri AS safetyDistance, c.uri AS parentClass")

add("What does BufferZone affect?",
    "MATCH (bz:Class)-[:AFFECTS]->(target:Class) WHERE bz.uri CONTAINS 'BufferZone' RETURN target.uri AS affected")

add("Show the chain: RobotSize affects BufferZone affects Buffer-Width.",
    "MATCH (rs:Class)-[:AFFECTS]->(bz:Class)-[:AFFECTS]->(bw:Class) WHERE rs.uri CONTAINS 'RobotSize' AND bz.uri CONTAINS 'BufferZone' AND bw.uri CONTAINS 'Buffer-Width' RETURN rs.uri AS robotSize, bz.uri AS bufferZone, bw.uri AS bufferWidth")

add("What affects the BufferZone?",
    "MATCH (source:Class)-[:AFFECTS]->(bz:Class) WHERE bz.uri CONTAINS 'BufferZone' RETURN source.uri AS factor")

add("Does the robot size affect the buffer zone?",
    "MATCH (rs:Class)-[:AFFECTS]->(bz:Class) WHERE rs.uri CONTAINS 'RobotSize' AND bz.uri CONTAINS 'BufferZone' RETURN rs.uri AS robotSize, bz.uri AS bufferZone")

add("Does the Robot have a RobotSize property?",
    "MATCH (r:Class)-[:HAS]->(rs:Class) WHERE r.uri CONTAINS 'OBRNITRobot' AND rs.uri CONTAINS 'RobotSize' RETURN r.uri AS robot, rs.uri AS sizeClass")

# --- Obstacle and furniture ---
add("Can furniture be an obstacle for the robot?",
    "MATCH (f:Furniture)-[:CAN_BE]->(obs:Class) WHERE obs.uri CONTAINS 'ObstacleForRobot' RETURN DISTINCT f.name AS furniture, obs.uri AS obstacleClass")

add("How many furniture items can be obstacles for the robot?",
    "MATCH (f:Furniture)-[:CAN_BE]->(obs:Class) WHERE obs.uri CONTAINS 'ObstacleForRobot' RETURN count(DISTINCT f) AS furnitureObstacleCount")

add("List all furniture that can be obstacles for the robot.",
    "MATCH (f:Furniture)-[:CAN_BE]->(obs:Class) WHERE obs.uri CONTAINS 'ObstacleForRobot' RETURN f.name AS furniture ORDER BY f.name")

add("What objects can be obstacles for the robot?",
    "MATCH (el)-[:CAN_BE]->(obs:Class) WHERE obs.uri CONTAINS 'ObstacleForRobot' RETURN DISTINCT labels(el) AS elementType, el.name AS name")

add("Does an obstacle for the robot cause path replanning?",
    "MATCH (obs:Class)-[:CAUSES]->(pr:Class) WHERE obs.uri CONTAINS 'ObstacleForRobot' AND pr.uri CONTAINS 'PathReplanning' RETURN obs.uri AS obstacle, pr.uri AS replanning")

# --- Robot physical properties for feasibility ---
add("What is the robot's width?",
    "MATCH (r:OBRNITRobot) RETURN r.OBRNIThasWidth AS width")

add("What are the robot's physical dimensions?",
    "MATCH (r:OBRNITRobot) RETURN r.OBRNIThasWidth AS width, r.OBRNIThasLength AS length, r.OBRNIThasWeight AS weight")

add("Can the robot climb stairs?",
    "MATCH (r:OBRNITRobot) RETURN r.OBRNIThasMobilityStairClimbing AS stairClimbingAbility")

add("What is the robot's mobility speed?",
    "MATCH (r:OBRNITRobot) RETURN r.OBRNIThasMobilitySpeed AS speed")

add("Show all doors and their widths to evaluate robot passability.",
    "MATCH (d:Door) RETURN d.name AS door, d.width AS width ORDER BY d.width")

add("Which doors are wide enough for the robot (wider than 0.6 meters)?",
    "MATCH (d:Door) WHERE d.width > 0.6 RETURN d.name AS door, d.width AS width ORDER BY d.width")

add("Compare robot width with available door widths.",
    "MATCH (r:OBRNITRobot) WITH r.OBRNIThasWidth AS robotWidth MATCH (d:Door) RETURN robotWidth, d.name AS door, d.width AS doorWidth ORDER BY d.width")

# --- Sensor field of view ---
add("Does a Sensor have a FieldOfView?",
    "MATCH (s:Class)-[:HAS]->(fov:Class) WHERE s.uri CONTAINS 'OBRNITSensor' AND fov.uri CONTAINS 'FieldOfView' RETURN s.uri AS sensor, fov.uri AS fieldOfView")

add("What is the LiDAR's horizontal field of view?",
    "MATCH (l:OBRNITLiDAR) RETURN l.OBRNIThasHorizentalFoV AS horizontalFoV")

add("What is the LiDAR's vertical field of view?",
    "MATCH (l:OBRNITLiDAR) RETURN l.OBRNIThasVerticalFoV AS verticalFoV")

add("Show all LiDAR measurement properties.",
    "MATCH (l:OBRNITLiDAR) RETURN l.OBRNIThasMesurementAcuracy AS accuracy, l.OBRNIThasMesurementRange AS range, l.OBRNIThasHorizentalFoV AS hFoV, l.OBRNIThasVerticalFoV AS vFoV")

add("What constraints does movement have?",
    "MATCH (mov:Class)-[:HAS]->(c:Class) WHERE mov.uri CONTAINS 'OBRNITMovement' AND c.uri CONTAINS 'Constrait' RETURN mov.uri AS movement, c.uri AS constraint")


# ==========================================================================
# CAT D: EVIDENCE / DATA COLLECTION  (~20 samples)
# ==========================================================================

# --- Sensor captures data ---
add("What does the ImageSensor capture?",
    "MATCH (is:Class)-[:CAPTURES]->(data:Class) WHERE is.uri CONTAINS 'ImageSensor' RETURN data.uri AS capturedData")

add("What does LiDAR capture?",
    "MATCH (lidar:Class)-[:CAPTURES]->(data:Class) WHERE lidar.uri CONTAINS 'OBRNITLiDAR' RETURN data.uri AS capturedData")

add("Show all sensors and what data types they capture.",
    "MATCH (s:Class)-[:CAPTURES]->(data:Class) RETURN s.uri AS sensor, data.uri AS dataType")

add("What does the ThermalCamera measure?",
    "MATCH (tc:Class)-[:MEASURES]->(m:Class) WHERE tc.uri CONTAINS 'ThermalCamera' RETURN m.uri AS measurement")

# --- CollectedData hierarchy ---
add("What are the subtypes of CollectedData?",
    "MATCH (sub:Class)-[:subClassOf]->(cd:Class) WHERE cd.uri CONTAINS 'OBRNITCollectedData' RETURN sub.uri AS dataType")

add("Is Image a subtype of CollectedData?",
    "MATCH (img:Class)-[:subClassOf]->(cd:Class) WHERE img.uri CONTAINS 'OBRNITImage' AND cd.uri CONTAINS 'CollectedData' RETURN img.uri AS image, cd.uri AS parent")

add("Is PointCloud a subtype of CollectedData?",
    "MATCH (pc:Class)-[:subClassOf]->(cd:Class) WHERE pc.uri CONTAINS 'OBRNITPointCloud' AND cd.uri CONTAINS 'CollectedData' RETURN pc.uri AS pointCloud, cd.uri AS parent")

add("What kind of collected data does the inspection method produce?",
    "MATCH (im:Class)-[:HAS]->(cd:Class) WHERE im.uri CONTAINS 'InspectionMethod' AND cd.uri CONTAINS 'CollectedData' RETURN im.uri AS method, cd.uri AS data")

# --- Evidence classes ---
add("What evidence is associated with Damage?",
    "MATCH (dmg:Class)-[:HAS]->(ev:Class) WHERE dmg.uri CONTAINS 'dot#Damage' AND ev.uri CONTAINS 'Evidence' RETURN ev.uri AS evidence")

add("What evidence is associated with Defects?",
    "MATCH (def:Class)-[:HAS]->(ev:Class) WHERE def.uri CONTAINS 'dot#Defect' AND ev.uri CONTAINS 'Evidence' RETURN ev.uri AS evidence")

add("What is Documentation related to in terms of evidence?",
    "MATCH (doc:Class)-[r]->(ev:Class) WHERE doc.uri CONTAINS 'Documentation' AND ev.uri CONTAINS 'Evidence' RETURN doc.uri AS documentation, type(r) AS relation, ev.uri AS evidence")

add("Show the full evidence chain: Damage has evidence, Defect has evidence.",
    "MATCH (d:Class)-[:HAS]->(ev:Class) WHERE (d.uri CONTAINS 'dot#Damage' OR d.uri CONTAINS 'dot#Defect') AND ev.uri CONTAINS 'Evidence' RETURN d.uri AS source, ev.uri AS evidence")

# --- Data capture to processing chain ---
add("Show the chain from sensor capture to computer vision processing.",
    "MATCH (s:Class)-[:CAPTURES]->(data:Class)<-[:USES]-(cv:Class) WHERE cv.uri CONTAINS 'ComputerVision' RETURN s.uri AS sensor, data.uri AS data, cv.uri AS processing")

add("Show how the robot's sensors capture data for computer vision.",
    "MATCH (r:OBRNITRobot)-[:HAS]->(sensor)-[:INSTANCE_OF]->(sc:Class)-[:CAPTURES]->(data:Class) RETURN labels(sensor) AS sensorType, data.uri AS capturedData")

add("What data types does the Processor's ComputerVision use?",
    "MATCH (proc:Class)-[:PERFORMS]->(cv:Class)-[:USES]->(data:Class) WHERE proc.uri CONTAINS 'Processor' AND cv.uri CONTAINS 'ComputerVision' RETURN data.uri AS dataType")

add("Show the full data pipeline: sensor captures data, computer vision uses data, processor performs computer vision.",
    "MATCH (proc:Class)-[:PERFORMS]->(cv:Class)-[:USES]->(data:Class)<-[:CAPTURES]-(sensor:Class) WHERE proc.uri CONTAINS 'Processor' RETURN sensor.uri AS sensor, data.uri AS data, cv.uri AS processing, proc.uri AS processor")

# --- Inspection sensor types ---
add("What sensor types are classified as InspectionSensors?",
    "MATCH (s:Class)-[:IS]->(is:Class) WHERE is.uri CONTAINS 'OBRNITInspectionSensor' RETURN s.uri AS sensor")

add("What is the difference between InspectionSensor and NavigationSensor types?",
    "MATCH (s:Class)-[:IS]->(cat:Class) WHERE cat.uri CONTAINS 'InspectionSensor' OR cat.uri CONTAINS 'NavigationSensor' RETURN cat.uri AS category, collect(s.uri) AS sensors")

add("Which robot sensors can capture images?",
    "MATCH (r:OBRNITRobot)-[:HAS]->(sensor) WHERE sensor:OBRNITRGBCamera OR sensor:OBRNITThermalCamera RETURN labels(sensor) AS sensorType, sensor.OBRNIThasModel AS model")


# ==========================================================================
# CAT E: LIFECYCLE PHASES  (~15 samples)
# ==========================================================================

add("What lifecycle phases exist?",
    "MATCH (phase:Class)-[:subClassOf]->(lp:Class) WHERE lp.uri CONTAINS 'LifecyclePhase' RETURN phase.uri AS phase")

add("What are the subtypes of LifecyclePhase?",
    "MATCH (sub:Class)-[:subClassOf]->(lp:Class) WHERE lp.uri CONTAINS 'OBRNITLifecyclePhase' RETURN sub.uri AS lifecyclePhase ORDER BY sub.uri")

add("Show all lifecycle phases: design, construction, and operation.",
    "MATCH (phase:Class)-[:subClassOf]->(lp:Class) WHERE lp.uri CONTAINS 'LifecyclePhase' RETURN phase.uri AS phase ORDER BY phase.uri")

add("What is a ChangeOrder related to in terms of lifecycle?",
    "MATCH (co:Class)-[:HAS_TIME]->(phase:Class) WHERE co.uri CONTAINS 'ChangeOrder' RETURN co.uri AS changeOrder, phase.uri AS lifecyclePhase")

add("During which lifecycle phases can a ChangeOrder occur?",
    "MATCH (co:Class)-[:HAS_TIME]->(phase:Class) WHERE co.uri CONTAINS 'ChangeOrder' RETURN phase.uri AS phase ORDER BY phase.uri")

add("Is ChangeOrder a subclass of CommunicationProblem?",
    "MATCH (co:Class)-[:subClassOf]->(cp:Class) WHERE co.uri CONTAINS 'ChangeOrder' AND cp.uri CONTAINS 'CommunicationProblem' RETURN co.uri AS changeOrder, cp.uri AS parent")

add("What does a BIMModel contain?",
    "MATCH (bim:Class)-[:HAS]->(comp:Class) WHERE bim.uri CONTAINS 'OBRNITBIMModel' RETURN comp.uri AS component ORDER BY comp.uri")

add("Does the BIMModel include BIMProducts?",
    "MATCH (bim:Class)-[:INCLUDES]->(bp:Class) WHERE bim.uri CONTAINS 'BIMModel' AND bp.uri CONTAINS 'BIMProduct' RETURN bim.uri AS model, bp.uri AS product")

add("What does the BIMModel have?",
    "MATCH (bim:Class)-[r]->(comp:Class) WHERE bim.uri CONTAINS 'OBRNITBIMModel' AND type(r) IN ['HAS', 'INCLUDES'] RETURN type(r) AS relation, comp.uri AS component ORDER BY comp.uri")

add("Does the BIMModel reference spaces?",
    "MATCH (bim:Class)-[:HAS]->(sp:Class) WHERE bim.uri CONTAINS 'BIMModel' AND sp.uri CONTAINS 'bot#Space' RETURN bim.uri AS model, sp.uri AS space")

add("Does the BIMModel reference building elements?",
    "MATCH (bim:Class)-[:HAS]->(be:Class) WHERE bim.uri CONTAINS 'BIMModel' AND be.uri CONTAINS 'BuildingElement' RETURN bim.uri AS model, be.uri AS element")

add("What is BIMProduct a subclass of?",
    "MATCH (bp:Class)-[:subClassOf]->(parent:Class) WHERE bp.uri CONTAINS 'OBRNITBIMProduct' RETURN bp.uri AS product, parent.uri AS parentClass")

add("Does the BIMModel contain temporary structures?",
    "MATCH (bim:Class)-[:HAS]->(ts:Class) WHERE bim.uri CONTAINS 'BIMModel' AND ts.uri CONTAINS 'TemporaryStructure' RETURN bim.uri AS model, ts.uri AS temporaryStructure")

add("Does the BIMModel contain furniture?",
    "MATCH (bim:Class)-[:HAS]->(f:Class) WHERE bim.uri CONTAINS 'BIMModel' AND f.uri CONTAINS 'OBRNITFurniture' RETURN bim.uri AS model, f.uri AS furniture")

add("Does the BIMModel contain distribution elements?",
    "MATCH (bim:Class)-[:HAS]->(de:Class) WHERE bim.uri CONTAINS 'BIMModel' AND de.uri CONTAINS 'DistributionElement' RETURN bim.uri AS model, de.uri AS distributionElement")


# ==========================================================================
# CAT F: ROBOT TYPE REASONING UGV/UAV  (~20 samples)
# ==========================================================================

add("What robot types exist?",
    "MATCH (rt:Class)-[:subClassOf]->(parent:Class) WHERE parent.uri CONTAINS 'OBRNITRobotType' RETURN rt.uri AS robotType")

add("What are the subtypes of RobotType?",
    "MATCH (sub:Class)-[:subClassOf]->(rt:Class) WHERE rt.uri CONTAINS 'RobotType' RETURN sub.uri AS type ORDER BY sub.uri")

add("Can a UGV use stairs?",
    "MATCH (ugv:Class)-[:CAN_USE]->(stair:Class) WHERE ugv.uri CONTAINS 'OBRNIT' AND ugv.uri CONTAINS 'UGV' AND stair.uri CONTAINS 'Stair' RETURN ugv.uri AS ugv, stair.uri AS element")

add("Can a UAV use windows as access points?",
    "MATCH (uav:Class)-[:CAN_USE_AS_ACCESS_POINT]->(win:Class) WHERE uav.uri CONTAINS 'UAV' AND win.uri CONTAINS 'Window' RETURN uav.uri AS uav, win.uri AS accessPoint")

add("What can a UGV use?",
    "MATCH (ugv:Class)-[:CAN_USE]->(el:Class) WHERE ugv.uri CONTAINS 'UGV' RETURN el.uri AS usableElement")

add("What can a UAV use as an access point?",
    "MATCH (uav:Class)-[:CAN_USE_AS_ACCESS_POINT]->(el:Class) WHERE uav.uri CONTAINS 'UAV' RETURN el.uri AS accessPoint")

add("Compare UGV and UAV capabilities.",
    "MATCH (rt:Class)-[r]->(el:Class) WHERE (rt.uri CONTAINS 'UGV' OR rt.uri CONTAINS 'UAV') AND type(r) IN ['CAN_USE', 'CAN_USE_AS_ACCESS_POINT'] RETURN rt.uri AS robotType, type(r) AS capability, el.uri AS element")

add("What movement types does a Robot have?",
    "MATCH (r:Class)-[:HAS]->(mov:Class) WHERE r.uri CONTAINS 'OBRNITRobot' AND mov.uri CONTAINS 'Movement' RETURN mov.uri AS movement")

add("What types of movement exist for robots?",
    "MATCH (m:Class)-[:subClassOf]->(mov:Class) WHERE mov.uri CONTAINS 'OBRNITMovement' RETURN m.uri AS movementType ORDER BY m.uri")

add("Can the robot climb stairs based on its properties?",
    "MATCH (r:OBRNITRobot) RETURN r.OBRNIThasMobilityStairClimbing AS stairClimbing, r.OBRNIThasMobilitySlopes AS slopes")

add("What does VerticalMove use for floor transitions?",
    "MATCH (vm:Class)-[:USES]->(el:Class) WHERE vm.uri CONTAINS 'VerticalMove' RETURN vm.uri AS movement, el.uri AS element")

add("What links does HorizentalMove use?",
    "MATCH (hm:Class)-[:USES]->(link:Class) WHERE hm.uri CONTAINS 'HorizentalMove' RETURN hm.uri AS movement, link.uri AS linkType ORDER BY link.uri")

add("Show the link types that are subtypes of Link in the navigation graph.",
    "MATCH (sub:Class)-[:subClassOf]->(link:Class) WHERE link.uri CONTAINS 'OBRNITLink' AND NOT link.uri CONTAINS 'LinkOn' RETURN sub.uri AS linkSubtype")

add("Is DoorCorridor a subtype of Link?",
    "MATCH (dc:Class)-[:subClassOf]->(link:Class) WHERE dc.uri CONTAINS 'DoorCorridor' AND link.uri CONTAINS 'OBRNITLink' RETURN dc.uri AS doorCorridor, link.uri AS parent")

add("Is WindowCorridor a subtype of Link?",
    "MATCH (wc:Class)-[:subClassOf]->(link:Class) WHERE wc.uri CONTAINS 'WindowCorridor' AND link.uri CONTAINS 'OBRNITLink' RETURN wc.uri AS windowCorridor, link.uri AS parent")

add("Is Corridor a subtype of Space?",
    "MATCH (cor:Class)-[:subClassOf]->(sp:Class) WHERE cor.uri CONTAINS 'OBRNITCorridor' AND sp.uri CONTAINS 'bot#Space' RETURN cor.uri AS corridor, sp.uri AS parent")

add("Can a Space belong to a Zone?",
    "MATCH (sp:Class)-[:CAN_BELONG_TO]->(z:Class) WHERE sp.uri CONTAINS 'bot#Space' AND z.uri CONTAINS 'bot#Zone' RETURN sp.uri AS space, z.uri AS zone")

# --- Multi-hop robot reasoning ---
add("Show how UGV accesses different floors using stairs.",
    "MATCH (ugv:Class)-[:CAN_USE]->(stair:Class)<-[:USES]-(vm:Class) WHERE ugv.uri CONTAINS 'UGV' AND vm.uri CONTAINS 'VerticalMove' RETURN ugv.uri AS robotType, stair.uri AS accessElement, vm.uri AS moveType")

add("Show how UAV accesses spaces through windows.",
    "MATCH (uav:Class)-[:CAN_USE_AS_ACCESS_POINT]->(win:Class) WHERE uav.uri CONTAINS 'UAV' RETURN uav.uri AS robotType, win.uri AS accessElement")

add("Which stairs in the building can a UGV use for vertical movement?",
    "MATCH (ugv:Class)-[:CAN_USE]->(stairClass:Class) WHERE ugv.uri CONTAINS 'UGV' AND stairClass.uri CONTAINS 'Stair' WITH stairClass MATCH (s:Stair) RETURN s.name AS stair, s.anzahlDerSteigungen AS risers ORDER BY s.name")


# ==========================================================================
# CAT G: MISMATCH / QUALITY CHECKS  (~15 samples)
# ==========================================================================

add("What is the AsDesigned/AsBuilt mismatch class?",
    "MATCH (m:Class) WHERE m.uri CONTAINS 'Mismatch' RETURN m.uri AS mismatchClass")

add("What causes the BIM mismatch?",
    "MATCH (m:Class)-[:HAS_CAUSE]->(cause:Class) WHERE m.uri CONTAINS 'Mismatch' RETURN cause.uri AS cause ORDER BY cause.uri")

add("What are the subtypes of the BIM-reality mismatch?",
    "MATCH (sub:Class)-[:subClassOf]->(m:Class) WHERE m.uri CONTAINS 'Mismatch' RETURN sub.uri AS mismatchSubtype ORDER BY sub.uri")

add("What are MissingObjects, UnexpectedObjects, and NonConformityIssues?",
    "MATCH (sub:Class)-[:subClassOf]->(m:Class) WHERE m.uri CONTAINS 'Mismatch' RETURN sub.uri AS issueType, m.uri AS parent")

add("Does the BIMModel reference the mismatch class?",
    "MATCH (bim:Class)-[:HAS]->(m:Class) WHERE bim.uri CONTAINS 'BIMModel' AND m.uri CONTAINS 'Mismatch' RETURN bim.uri AS model, m.uri AS mismatch")

add("Which building elements are subject to mismatch checks?",
    "MATCH (el:Class)-[:SUBJECT_TO_MISMATCH_CHECK]->(m:Class) WHERE m.uri CONTAINS 'Mismatch' RETURN el.uri AS element ORDER BY el.uri LIMIT 20")

add("Which element instances have SUBJECT_TO_MISMATCH_CHECK relationships?",
    "MATCH (el)-[:SUBJECT_TO_MISMATCH_CHECK]->(m:Class) WHERE m.uri CONTAINS 'Mismatch' RETURN DISTINCT labels(el) AS elementType, count(el) AS count ORDER BY count DESC")

add("Are walls subject to mismatch checks?",
    "MATCH (w:Class)-[:SUBJECT_TO_MISMATCH_CHECK]->(m:Class) WHERE w.uri CONTAINS 'Wall-SHEAR' AND m.uri CONTAINS 'Mismatch' RETURN w.uri AS wall, m.uri AS mismatch")

add("Are beams subject to mismatch checks?",
    "MATCH (b:Class)-[:SUBJECT_TO_MISMATCH_CHECK]->(m:Class) WHERE b.uri CONTAINS 'Beam-BEAM' AND m.uri CONTAINS 'Mismatch' RETURN b.uri AS beam, m.uri AS mismatch")

add("Are slabs subject to mismatch checks?",
    "MATCH (s:Class)-[:SUBJECT_TO_MISMATCH_CHECK]->(m:Class) WHERE s.uri CONTAINS 'Slab-FLOOR' AND m.uri CONTAINS 'Mismatch' RETURN s.uri AS slab, m.uri AS mismatch")

add("Show all windows that are subject to mismatch checks.",
    "MATCH (w:Window)-[:SUBJECT_TO_MISMATCH_CHECK]->(m:Class) RETURN w.name AS window, m.uri AS mismatchClass ORDER BY w.name")

add("Which walls are potential inspection targets?",
    "MATCH (w:Wall)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defClass:Class) RETURN DISTINCT w.name AS wall ORDER BY w.name")

add("What defect classes are walls flagged for inspection?",
    "MATCH (w:Wall)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defClass:Class) RETURN DISTINCT defClass.uri AS defectClass")

add("Which doors are potential inspection targets?",
    "MATCH (d:Door)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defClass:Class) RETURN DISTINCT d.name AS door, defClass.uri AS defectClass")

add("Which element types have potential inspection targets?",
    "MATCH (el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defClass:Class) RETURN DISTINCT labels(el) AS elementType, defClass.uri AS defectClass ORDER BY defClass.uri")


# ==========================================================================
# CAT H: CROSS-DOMAIN MULTI-HOP  (~15 samples - deep chains)
# ==========================================================================

add("For space 003, show the navigation node it generates and the storey it belongs to.",
    "MATCH (st:Storey)-[:hasSpace]->(sp:Space {name: '003'})-[:GENERATES_NODE]->(nc:Class) RETURN st.label AS storey, sp.name AS space, nc.uri AS nodeClass")

add("For space 017, show its access points and the storey it is on.",
    "MATCH (st:Storey)-[:hasSpace]->(sp:Space {name: '017'})-[:HAS_ACCESS_POINT]->(d:Door) RETURN st.label AS storey, sp.name AS space, d.name AS accessDoor")

add("Show all spaces on Erdgeschoss with their navigation nodes and access points.",
    "MATCH (st:Storey {label: 'Erdgeschoss'})-[:hasSpace]->(sp:Space) OPTIONAL MATCH (sp)-[:GENERATES_NODE]->(nc:Class) OPTIONAL MATCH (sp)-[:HAS_ACCESS_POINT]->(d:Door) RETURN sp.name AS space, nc.uri AS nodeClass, d.name AS accessDoor ORDER BY sp.name")

add("Which elements on the ground floor can be obstacles for the robot?",
    "MATCH (st:Storey {label: 'Erdgeschoss'})-[:containsElement]->(f:Furniture)-[:CAN_BE]->(obs:Class) WHERE obs.uri CONTAINS 'ObstacleForRobot' RETURN f.name AS furniture, obs.uri AS obstacleClass")

add("Show the full chain: Building has storey, storey has space, space generates navigation node.",
    "MATCH (b:Building)-[:hasStorey]->(st:Storey)-[:hasSpace]->(sp:Space)-[:GENERATES_NODE]->(nc:Class) RETURN b.label AS building, st.label AS storey, sp.name AS space, nc.uri AS nodeType LIMIT 20")

add("Show the full inspection context for wall Wand-019: its storey, defect targets, and mismatch checks.",
    "MATCH (st:Storey)-[:containsElement]->(w:Wall {name: 'Wand-019'}) OPTIONAL MATCH (w)-[:IS_POTENTIAL_INSPECTION_TARGET]->(def:Class) OPTIONAL MATCH (w)-[:SUBJECT_TO_MISMATCH_CHECK]->(mis:Class) RETURN st.label AS storey, w.name AS wall, def.uri AS defectTarget, mis.uri AS mismatchCheck")

add("Show all stairs, the storey they are on, and whether they affect the navigation task.",
    "MATCH (st:Storey)-[:containsElement]->(s:Stair) OPTIONAL MATCH (s)-[:AFFECTS]->(nt:Class) WHERE nt.uri CONTAINS 'NavigationTask' RETURN st.label AS storey, s.name AS stair, nt.uri AS affectsNavigation ORDER BY st.label")

add("For the robot, show its sensors, what each sensor can detect, and what tasks they support.",
    "MATCH (r:OBRNITRobot)-[:HAS]->(sensor)-[:INSTANCE_OF]->(sc:Class) OPTIONAL MATCH (sc)-[:CAN_DETECT]->(def:Class) OPTIONAL MATCH (sc)-[:USED_FOR]->(task:Class) RETURN labels(sensor) AS sensorType, sc.uri AS sensorClass, collect(DISTINCT def.uri) AS detectable, collect(DISTINCT task.uri) AS usedForTasks")

add("Show the robot's full navigation capabilities: movement types, link types used, and stair accessibility.",
    "MATCH (r:Class)-[:HAS]->(mov:Class)<-[:subClassOf]-(mt:Class) WHERE r.uri CONTAINS 'OBRNITRobot' AND mov.uri CONTAINS 'Movement' OPTIONAL MATCH (mt)-[:USES]->(link:Class) RETURN mt.uri AS moveType, collect(link.uri) AS usesLinks")

add("For a wall on storey Erdgeschoss, show its dimensions, inspection targets, and the closest space.",
    "MATCH (st:Storey {label: 'Erdgeschoss'})-[:containsElement]->(w:Wall) OPTIONAL MATCH (w)-[:IS_POTENTIAL_INSPECTION_TARGET]->(def:Class) OPTIONAL MATCH (sp:Space)-[:containsInBoundingBox]->(w) RETURN w.name AS wall, w.height AS height, w.width AS width, def.uri AS inspectionTarget, sp.name AS nearestSpace LIMIT 10")

add("Show the complete sensor-to-defect-to-evidence chain: sensor detects defect, defect has evidence.",
    "MATCH (s:Class)-[:CAN_DETECT]->(def:Class) OPTIONAL MATCH (parent:Class)-[:HAS_TARGET]->(def) RETURN s.uri AS sensor, def.uri AS defect, parent.uri AS parentCategory ORDER BY s.uri, def.uri")

add("What elements on the 1. Obergeschoss are potential inspection targets?",
    "MATCH (st:Storey {label: '1. Obergeschoss'})-[:containsElement]->(el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(def:Class) RETURN el.name AS element, labels(el) AS type, def.uri AS defectTarget ORDER BY el.name")

add("Show the navigation context for storey Keller: spaces, nodes, access points, and stairs.",
    "MATCH (st:Storey {label: 'Keller'})-[:hasSpace]->(sp:Space) OPTIONAL MATCH (sp)-[:GENERATES_NODE]->(nc:Class) OPTIONAL MATCH (sp)-[:HAS_ACCESS_POINT]->(d:Door) WITH st, sp, nc, d OPTIONAL MATCH (st)-[:containsElement]->(s:Stair) RETURN sp.name AS space, nc.uri AS nodeClass, d.name AS accessDoor, s.name AS stair ORDER BY sp.name")

add("Show the complete robot inspection pipeline for a given wall including sensor selection.",
    "MATCH (w:Wall {name: 'Wand-028'})-[:IS_POTENTIAL_INSPECTION_TARGET]->(defClass:Class)<-[:CAN_DETECT]-(sensorClass:Class) RETURN w.name AS wall, defClass.uri AS defectType, sensorClass.uri AS suitableSensor")

add("Show all building elements that are both potential inspection targets and subject to mismatch checks.",
    "MATCH (el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(def:Class) MATCH (el)-[:SUBJECT_TO_MISMATCH_CHECK]->(mis:Class) RETURN DISTINCT el.name AS element, labels(el) AS type, def.uri AS inspectionTarget, mis.uri AS mismatchCheck LIMIT 10")


# ==========================================================================
# WRITE OUTPUT
# ==========================================================================
EXISTING = "/home/reddy/Documents/Thesis_Sync/Finetuning/finalized_data/train_bim_500.jsonl"
OUTPUT = "/home/reddy/Documents/Thesis_Sync/Finetuning/finalized_data/train_bim_augmented.jsonl"

# Read existing samples
existing_samples = []
with open(EXISTING, "r", encoding="utf-8") as f:
    for line in f:
        existing_samples.append(json.loads(line))

print(f"Existing samples: {len(existing_samples)}")
print(f"New supplemental samples: {len(samples)}")

# Combine
all_samples = existing_samples + samples
print(f"Total combined: {len(all_samples)}")

# Write combined
with open(OUTPUT, "w", encoding="utf-8") as f:
    for s in all_samples:
        f.write(json.dumps(s, ensure_ascii=False) + "\n")

print(f"Written to {OUTPUT}")

# Also write just the new samples for separate verification
NEW_ONLY = "/home/reddy/Documents/Thesis_Sync/Finetuning/finalized_data/train_bim_supplemental.jsonl"
with open(NEW_ONLY, "w", encoding="utf-8") as f:
    for s in samples:
        f.write(json.dumps(s, ensure_ascii=False) + "\n")

print(f"New samples only written to {NEW_ONLY}")
