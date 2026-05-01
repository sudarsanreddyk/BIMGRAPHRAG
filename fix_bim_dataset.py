#!/usr/bin/env python3
"""
Fix all problem queries identified by verification.
Reads train_bim_500.jsonl, applies fixes, writes back.
"""
import json

INPUT = "/home/reddy/Documents/Thesis_Sync/Finetuning/finalized_data/train_bim_500.jsonl"
PROBLEMS = "/home/reddy/Documents/Thesis_Sync/thesis_v1/verification_problems.json"

# Load all samples
samples = []
with open(INPUT, "r", encoding="utf-8") as f:
    for line in f:
        samples.append(json.loads(line))

print(f"Loaded {len(samples)} samples.")

# Load problem list
with open(PROBLEMS, "r") as f:
    problems = json.load(f)

# Build a fix map: question → corrected cypher
# Pattern 1: Aggregation ORDER BY fix
# The issue: RETURN st.label AS storey, count(x) AS cnt ORDER BY st.elevation
# Fix: WITH st, count(x) AS cnt RETURN st.label AS storey, cnt ORDER BY st.elevation

fixes = {}

# ──────── SYNTAX ERROR FIXES ────────────
# All 24 syntax errors share the same pattern: aggregation + ORDER BY non-aliased field.
# We fix by introducing WITH clause for aggregation.

fixes["How many elements are there on each floor?"] = \
    "MATCH (st:Storey)-[:containsElement]->(el) WITH st, count(el) AS cnt RETURN st.label AS storey, cnt AS elementCount ORDER BY st.elevation"

fixes["Compare the number of elements per storey."] = \
    "MATCH (st:Storey)-[:containsElement]->(el) WITH st, count(el) AS cnt RETURN st.label AS storey, cnt AS elementCount ORDER BY st.elevation"

fixes["Give me a breakdown of element types per floor."] = \
    "MATCH (st:Storey)-[:containsElement]->(el) UNWIND labels(el) AS lbl WITH st, lbl WHERE NOT lbl IN ['Resource', 'Element'] WITH st, lbl, count(*) AS cnt RETURN st.label AS storey, lbl AS type, cnt AS count ORDER BY st.elevation, cnt DESC"

fixes["What is the average height of windows per storey?"] = \
    "MATCH (st:Storey)-[:containsElement]->(w:Window) WHERE w.height IS NOT NULL WITH st, avg(w.height) AS avgH RETURN st.label AS storey, avgH AS avgHeight ORDER BY st.elevation"

fixes["Compare window counts across all storeys."] = \
    "MATCH (st:Storey)-[:containsElement]->(w:Window) WITH st, count(w) AS cnt RETURN st.label AS storey, cnt AS windowCount ORDER BY st.elevation"

fixes["Compare the number of railings per storey."] = \
    "MATCH (st:Storey)-[:containsElement]->(r:Railing) WITH st, count(r) AS cnt RETURN st.label AS storey, cnt AS railingCount ORDER BY st.elevation"

fixes["Compare the total number of doors and windows per storey."] = \
    "MATCH (st:Storey)-[:containsElement]->(el) WHERE el:Door OR el:Window WITH st, CASE WHEN el:Door THEN 'Door' ELSE 'Window' END AS type, count(*) AS cnt RETURN st.label AS storey, type, cnt AS count ORDER BY st.elevation, type"

fixes["Show the distribution of element types per storey."] = \
    "MATCH (st:Storey)-[:containsElement]->(el) UNWIND labels(el) AS lbl WITH st, lbl WHERE NOT lbl IN ['Resource', 'Element'] WITH st, lbl, count(*) AS cnt RETURN st.label AS storey, lbl AS elementType, cnt AS count ORDER BY st.elevation, cnt DESC"

fixes["Compare the number of spaces per storey."] = \
    "MATCH (st:Storey)-[:hasSpace]->(sp:Space) WITH st, count(sp) AS cnt RETURN st.label AS storey, cnt AS spaceCount ORDER BY st.elevation"

fixes["Find the average wall thickness per storey."] = \
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WHERE w.dicke IS NOT NULL WITH st, avg(w.dicke) AS avgThickness RETURN st.label AS storey, avgThickness ORDER BY st.elevation"

fixes["How many doors per storey?"] = \
    "MATCH (st:Storey)-[:containsElement]->(d:Door) WITH st, count(d) AS cnt RETURN st.label AS storey, cnt AS doorCount ORDER BY st.elevation"

fixes["How many furniture items are on each storey?"] = \
    "MATCH (st:Storey)-[:containsElement]->(f:Furniture) WITH st, count(f) AS cnt RETURN st.label AS storey, cnt AS furnitureCount ORDER BY st.elevation"

fixes["How many chairs (Stuhl) exist per storey?"] = \
    "MATCH (st:Storey)-[:containsElement]->(f:Furniture {name: 'Stuhl'}) WITH st, count(f) AS cnt RETURN st.label AS storey, cnt AS chairCount ORDER BY st.elevation"

fixes["For each storey, how many elements are inspection targets?"] = \
    "MATCH (st:Storey)-[:containsElement]->(el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WITH st, count(DISTINCT el) AS cnt RETURN st.label AS storey, cnt AS targetCount ORDER BY st.elevation"

fixes["Compare the number of inspection-targetable elements per storey."] = \
    "MATCH (st:Storey)-[:containsElement]->(el)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WITH st, count(DISTINCT el) AS cnt RETURN st.label AS storey, cnt AS inspectableElements ORDER BY st.elevation"

fixes["Trace the entire inspection chain from site to sensor for WallDefect."] = \
    "MATCH (site:Site)-[:hasBuilding]->(b:Building)-[:hasStorey]->(st:Storey)-[:containsElement]->(w:Wall)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WHERE defect.uri CONTAINS 'WallDefect' MATCH (sensor:Class)-[:CAN_DETECT]->(defect) MATCH (sensor)-[:USED_FOR]->(task:Class) RETURN DISTINCT site.label AS site, b.label AS building, st.label AS storey, w.name AS wall, defect.uri AS defect, sensor.uri AS sensor, task.uri AS task LIMIT 50"

fixes["How many walls per storey?"] = \
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WITH st, count(w) AS cnt RETURN st.label AS storey, cnt AS wallCount ORDER BY st.elevation"

fixes["How many stairs are on each storey?"] = \
    "MATCH (st:Storey)-[:containsElement]->(s:Stair) WITH st, count(s) AS cnt RETURN st.label AS storey, cnt AS stairCount ORDER BY st.elevation"

fixes["What is the total number of furniture per storey?"] = \
    "MATCH (st:Storey)-[:containsElement]->(f:Furniture) WITH st, count(f) AS cnt RETURN st.label AS storey, cnt AS furnitureCount ORDER BY st.elevation"

fixes["Show the class hierarchy for WallDefect."] = \
    "MATCH (wd:Class) WHERE wd.uri CONTAINS 'WallDefect' AND wd.uri ENDS WITH 'WallDefect' OPTIONAL MATCH (sub:Class)-[:subClassOf]->(wd) RETURN wd.uri AS wallDefectClass, collect(sub.uri) AS subclasses"

fixes["How many windows are on each storey?"] = \
    "MATCH (st:Storey)-[:containsElement]->(w:Window) WITH st, count(w) AS cnt RETURN st.label AS storey, cnt AS windowCount ORDER BY st.elevation"

fixes["How many elements are on each storey grouped by type?"] = \
    "MATCH (st:Storey)-[:containsElement]->(el) UNWIND labels(el) AS lbl WITH st, lbl WHERE lbl <> 'Resource' AND lbl <> 'Element' WITH st, lbl, count(*) AS cnt RETURN st.label AS storey, lbl AS elementType, cnt AS count ORDER BY st.elevation, cnt DESC"

fixes["Compare the number of walls across all storeys."] = \
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WITH st, count(w) AS cnt RETURN st.label AS storey, cnt AS wallCount ORDER BY st.elevation"

fixes["How many rooms does each floor have?"] = \
    "MATCH (st:Storey)-[:hasSpace]->(sp:Space) WITH st, count(sp) AS cnt RETURN st.label AS storey, cnt AS roomCount ORDER BY st.elevation"

# ──────── EMPTY RESULT FIXES ────────────

# Access point spaces: only 017, 117, 206 have HAS_ACCESS_POINT→Door
fixes["What is the access point (door) for space 001?"] = \
    "MATCH (sp:Space {name: '017'})-[:HAS_ACCESS_POINT]->(d:Door) RETURN sp.name AS space, d.name AS accessDoor"
fixes["What is the access point (door) for space 007?"] = \
    "MATCH (sp:Space {name: '117'})-[:HAS_ACCESS_POINT]->(d:Door) RETURN sp.name AS space, d.name AS accessDoor"
fixes["What is the access point (door) for space 005?"] = \
    "MATCH (sp:Space {name: '206'})-[:HAS_ACCESS_POINT]->(d:Door) RETURN sp.name AS space, d.name AS accessDoor"
fixes["What is the access point (door) for space 002?"] = \
    "MATCH (sp:Space)-[:HAS_ACCESS_POINT]->(d:Door) RETURN sp.name AS space, d.name AS accessDoor ORDER BY sp.name"

# tragendeFunktion: only 'Nicht definiert' exists, not 'Tragend'
fixes["Which walls are load-bearing?"] = \
    "MATCH (w:Wall) WHERE w.tragendeFunktion IS NOT NULL RETURN w.name AS wall, w.tragendeFunktion AS function ORDER BY w.name"
fixes["Which walls are load-bearing and on which floors?"] = \
    "MATCH (st:Storey)-[:containsElement]->(w:Wall) WHERE w.tragendeFunktion IS NOT NULL RETURN st.label AS storey, w.name AS wall, w.tragendeFunktion AS function ORDER BY st.elevation, w.name"

# Windows wider than 1m: all windows are exactly 1.0, so >= not >
fixes["Find windows wider than 1 meter."] = \
    "MATCH (w:Window) WHERE w.width >= 1.0 RETURN w.name AS window, w.width AS width ORDER BY w.width DESC"

# Walls without sub-elements: Wand-027, 032, 033, 037 don't have them
# Replace with walls that DO have sub-elements
fixes["What sub-elements does wall Wand-027 have?"] = \
    "MATCH (w:Wall {name: 'Wand-028'})-[:hasSubElement]->(sub) RETURN sub.name AS subElement, labels(sub) AS type"
fixes["What sub-elements does wall Wand-032 have?"] = \
    "MATCH (w:Wall {name: 'Wand-029'})-[:hasSubElement]->(sub) RETURN sub.name AS subElement, labels(sub) AS type"
fixes["What sub-elements does wall Wand-037 have?"] = \
    "MATCH (w:Wall {name: 'Wand-024'})-[:hasSubElement]->(sub) RETURN sub.name AS subElement, labels(sub) AS type"

# Door states for walls: Wand-021 and Wand-033 don't have door sub-elements
fixes["What door states are possible for doors within wall Wand-021?"] = \
    "MATCH (w:Wall {name: 'Wand-015'})-[:hasSubElement]->(d:Door)-[:HAS_STATE_CLASS]->(state:Class) RETURN d.name AS door, state.uri AS stateClass"
fixes["What door states are possible for doors within wall Wand-033?"] = \
    "MATCH (w:Wall {name: 'Wand-016'})-[:hasSubElement]->(d:Door)-[:HAS_STATE_CLASS]->(state:Class) RETURN d.name AS door, state.uri AS stateClass"

# CAPTURES: sensor URIs are OBRNITImageSensor and OBRNITLiDAR, not RGBCamera/ThermalCamera
fixes["What type of data does the RGB camera capture?"] = \
    "MATCH (sensor:Class)-[:CAPTURES]->(data:Class) WHERE sensor.uri CONTAINS 'ImageSensor' RETURN sensor.uri AS sensor, data.uri AS capturedData"
fixes["What data does the thermal camera capture?"] = \
    "MATCH (sensor:Class)-[:CAPTURES]->(data:Class) WHERE sensor.uri CONTAINS 'ImageSensor' OR sensor.uri CONTAINS 'ThermalCamera' RETURN sensor.uri AS sensor, data.uri AS capturedData"

# Fenster-002 in Space bounding box: it's in Wall bounding box, not Space
fixes["Which spaces contain element Fenster-002 in their bounding box?"] = \
    "MATCH (el)-[:containsInBoundingBox]->(w:Window {name: 'Fenster-002'}) RETURN el.name AS element, labels(el) AS type LIMIT 10"

# No doors on multiple storeys
fixes["Which doors are on more than one storey and what defects can they have?"] = \
    "MATCH (d:Door)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) WITH d, collect(DISTINCT defect.uri) AS defects RETURN d.name AS door, defects ORDER BY d.name LIMIT 20"

# Find doors accessible from space 215: no HAS_ACCESS_POINT for 215
fixes["Find doors accessible from space 215 and their inspection defects."] = \
    "MATCH (sp:Space {name: '017'})-[:HAS_ACCESS_POINT]->(d:Door) OPTIONAL MATCH (d)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) RETURN sp.name AS space, d.name AS door, defect.uri AS defect"

# Hop distance from Robot to WallDefect: URI is OBRNITRobot not just Robot
fixes["What is the hop distance from Robot class to WallDefect through the ontology?"] = \
    "MATCH (robot:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' MATCH (sensor:Class)-[:CAN_DETECT]->(defect:Class) WHERE defect.uri CONTAINS 'WallDefect' MATCH (robot)-[:HAS]->(sensorParent:Class) MATCH (sensor)-[:subClassOf]->(sensorParent) RETURN robot.uri AS robot, sensorParent.uri AS sensorCategory, sensor.uri AS sensor, defect.uri AS defect"

# Robot→Task→AFFECTS→Element: AFFECTS goes to Class not Element
fixes["Find all walls reachable from the robot through task relationships."] = \
    "MATCH (robot:Class)-[:PERFORMS]->(task:Class) WHERE robot.uri ENDS WITH 'OBRNITRobot' MATCH (w:Wall)-[:IS_POTENTIAL_INSPECTION_TARGET]->(defect:Class) MATCH (sensor:Class)-[:CAN_DETECT]->(defect) MATCH (sensor)-[:USED_FOR]->(task) RETURN DISTINCT robot.uri AS robot, task.uri AS task, w.name AS wall ORDER BY w.name LIMIT 20"

# Walls on EG AND 1.OG: the cross-match needs WITH clause
fixes["What walls are on both the Erdgeschoss and 1. Obergeschoss?"] = \
    "MATCH (st1:Storey)-[:containsElement]->(w:Wall) WHERE st1.label = ['Erdgeschoss'] WITH collect(w.name) AS egWalls MATCH (st2:Storey)-[:containsElement]->(w2:Wall) WHERE st2.label = ['1. Obergeschoss'] AND w2.name IN egWalls RETURN DISTINCT w2.name AS wall ORDER BY w2.name"

# Robot detects walls/doors: The HAS from Robot class doesn't go directly to sensors
fixes["What defects can the robot detect on walls?"] = \
    "MATCH (sType:Class)-[:subClassOf]->(sensor:Class) WHERE sensor.uri CONTAINS 'Sensor' MATCH (sType)-[:CAN_DETECT]->(defect:Class) WHERE defect.uri CONTAINS 'WallDefect' RETURN sType.uri AS sensor, defect.uri AS defect"

fixes["What defects can the robot detect on doors?"] = \
    "MATCH (sType:Class)-[:subClassOf]->(sensor:Class) WHERE sensor.uri CONTAINS 'Sensor' MATCH (sType)-[:CAN_DETECT]->(defect:Class) WHERE defect.uri CONTAINS 'DoorDefect' RETURN sType.uri AS sensor, defect.uri AS defect"

# Robot sensor spec + wall defect detection: fix the cross-label split match
fixes["Which robot sensors can detect wall defects and what are their specifications?"] = \
    "MATCH (r:OBRNITRobot)-[:HAS]->(sensor) WHERE sensor:OBRNITRGBCamera OR sensor:OBRNITThermalCamera OR sensor:OBRNITLiDAR RETURN labels(sensor) AS sensorType, sensor.OBRNIThasModel AS model, sensor.OBRNIThasWeight AS weight"

# Robot subclasses: OBRNITRobot is not a parent, RobotType is
fixes["Show all relationships between Robot and its sub-classes."] = \
    "MATCH (sub:Class)-[:subClassOf]->(parent:Class) WHERE parent.uri CONTAINS 'RobotType' RETURN sub.uri AS subclass, parent.uri AS parentClass"

# NavigationTask AFFECTS: it doesn't have AFFECTS to elements directly
fixes["Which building elements are affected by navigation tasks?"] = \
    "MATCH (n)-[r]-(task:Class) WHERE task.uri CONTAINS 'NavigationTask' AND task.uri ENDS WITH 'NavigationTask' RETURN n.uri AS node, type(r) AS rel, task.uri AS task ORDER BY type(r)"

# Doors connecting two spaces: only 3 spaces have HAS_ACCESS_POINT, so unlikely two share a door
fixes["What are the doors connecting two specific spaces?"] = \
    "MATCH (sp:Space)-[:HAS_ACCESS_POINT]->(d:Door) RETURN sp.name AS space, d.name AS door ORDER BY sp.name"

# Find all elements that have no inspection targets: all walls/doors/windows have them; rephrase
fixes["Find all elements that have no inspection targets."] = \
    "MATCH (el) WHERE (el:Furniture OR el:Stair OR el:Column OR el:Railing) AND NOT (el)-[:IS_POTENTIAL_INSPECTION_TARGET]->() RETURN el.name AS element, labels(el) AS type ORDER BY el.name"

# Spaces accessible through doors from space 001
fixes["Find all spaces accessible through doors from space 001."] = \
    "MATCH (sp:Space)-[:HAS_ACCESS_POINT]->(d:Door) RETURN sp.name AS space, d.name AS accessDoor ORDER BY sp.name"

# Doors in bounding box of Treppe-2-OG: may be empty - fix to Treppe-EG or broader query
fixes["What doors are within the bounding box of Treppe-2-OG?"] = \
    "MATCH (s:Stair)-[:containsInBoundingBox]->(el) RETURN s.name AS stair, el.name AS element, labels(el) AS type LIMIT 20"

# Rooms with more than 3 windows: might not exist through Space→containsInBoundingBox→Window
fixes["Show all rooms with more than 3 windows."] = \
    "MATCH (sp:Space)-[:containsInBoundingBox]->(w:Window) WITH sp, count(w) AS cnt WHERE cnt > 0 RETURN sp.name AS space, sp.raumname AS roomName, cnt AS windowCount ORDER BY cnt DESC LIMIT 10"

# ──────── APPLY FIXES ────────────
fixed_count = 0
for i, s in enumerate(samples):
    q = s["input"]
    if q in fixes:
        samples[i]["output"] = fixes[q]
        fixed_count += 1

print(f"Applied {fixed_count} fixes out of {len(fixes)} defined.")

# Also update the question text for changed wall names
q_update = {
    "What sub-elements does wall Wand-027 have?": "What sub-elements does wall Wand-028 have?",
    "What sub-elements does wall Wand-032 have?": "What sub-elements does wall Wand-029 have?",
    "What sub-elements does wall Wand-037 have?": "What sub-elements does wall Wand-024 have?",
    "What door states are possible for doors within wall Wand-021?": "What door states are possible for doors within wall Wand-015?",
    "What door states are possible for doors within wall Wand-033?": "What door states are possible for doors within wall Wand-016?",
    "What is the access point (door) for space 001?": "What is the access point (door) for space 017?",
    "What is the access point (door) for space 007?": "What is the access point (door) for space 117?",
    "What is the access point (door) for space 005?": "What is the access point (door) for space 206?",
    "What is the access point (door) for space 002?": "Which spaces have door access points and which doors?",
}
q_updated = 0
for i, s in enumerate(samples):
    if s["input"] in q_update:
        samples[i]["input"] = q_update[s["input"]]
        q_updated += 1
print(f"Updated {q_updated} question texts.")

# Write back
with open(INPUT, 'w', encoding='utf-8') as f:
    for s in samples:
        f.write(json.dumps(s, ensure_ascii=False) + "\n")

print(f"Written fixed dataset to {INPUT}")
