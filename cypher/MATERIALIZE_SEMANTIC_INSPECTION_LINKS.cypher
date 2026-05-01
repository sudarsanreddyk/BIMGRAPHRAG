// ============================================================================
// MATERIALIZE_SEMANTIC_INSPECTION_LINKS.cypher
//
// Purpose: Create the semantic "inspection layer" that connects BIM element
//          instances (walls, doors, windows, etc.) to OBRNIT inspection/
//          navigation/sensor concepts at the CLASS level, then bulk-link
//          all instances so every element is reachable via semantic traversal.
//
// Based on the OBRNIT ontology analysis (paper + TTL) and corrected against
// the actual class URIs in OBRNITTTL.ttl.
//
// Strategy: Class-Level Links, NOT Instance-Level.
//   - Step 1: class ↔ class links (define semantic rules)
//   - Step 2: bulk instance → defect-class links (covers all elements)
//   - Step 3: sensor → defect-type links
//   - Step 4: space/storey/building hierarchy convenience edges
//   - Step 5: verification queries
//
// All new relationships carry `derivedFrom = 'semantic_inspection_layer'`
// so they can be cleanly removed if needed.
//
// IMPORTANT: Run AFTER:
//   - DERIVE_DIRECT_EDGES_FROM_OBRNIT_RESTRICTIONS.cypher
//   - LINK_OBRNIT_INDIVIDUALS_TO_CLASSES_AND_DEDUP.cypher
//   - MATERIALIZE_BOTSPACE_HAS_OBRNIT_NODE.cypher
//   - LINK_IFCLBD_INSTANCES_TO_SHARED_ONTOLOGY_CLASSES.cypher  (--bridge-ifclbd)
// ============================================================================


// ────────────────────────────────────────────────────────────────────────────
// STEP 1 — Class-Level Links (run once; idempotent via MERGE)
// ────────────────────────────────────────────────────────────────────────────

// 1a) BEO Wall class → can be target of InspectionTask
MATCH (wallClass:Class {uri: 'https://pi.pauwel.be/voc/buildingelement#Wall'})
MATCH (inspTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITInspectionTask'})
MERGE (wallClass)-[r:CAN_BE_TARGET_OF]->(inspTask)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1b) BEO Door class → affects NavigationTask (access point / door-state check)
MATCH (doorClass:Class {uri: 'https://pi.pauwel.be/voc/buildingelement#Door'})
MATCH (navTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITNavigationTask'})
MERGE (doorClass)-[r:AFFECTS]->(navTask)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1c) BEO Window class → affects NavigationTask (UAV access point)
MATCH (windowClass:Class {uri: 'https://pi.pauwel.be/voc/buildingelement#Window'})
MATCH (navTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITNavigationTask'})
MERGE (windowClass)-[r:AFFECTS]->(navTask)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1d) Stair class → affects NavigationTask (vertical movement link)
MATCH (stairClass:Class {uri: 'https://pi.pauwel.be/voc/buildingelement#Stair'})
MATCH (navTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITNavigationTask'})
MERGE (stairClass)-[r:AFFECTS]->(navTask)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1e) BEO Railing class → can be target of InspectionTask
MATCH (railClass:Class {uri: 'https://pi.pauwel.be/voc/buildingelement#Railing'})
MATCH (inspTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITInspectionTask'})
MERGE (railClass)-[r:CAN_BE_TARGET_OF]->(inspTask)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1f) BEO Railing-HANDRAIL class → can be target of InspectionTask
MATCH (railHR:Class {uri: 'https://pi.pauwel.be/voc/buildingelement#Railing-HANDRAIL'})
MATCH (inspTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITInspectionTask'})
MERGE (railHR)-[r:CAN_BE_TARGET_OF]->(inspTask)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1g) BEO Beam class → can be target of InspectionTask (future-proof for IFC models with beams)
MATCH (beamClass:Class {uri: 'https://pi.pauwel.be/voc/buildingelement#Beam'})
MATCH (inspTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITInspectionTask'})
MERGE (beamClass)-[r:CAN_BE_TARGET_OF]->(inspTask)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1h) BEO Covering-CEILING class → can be target of InspectionTask (future-proof)
MATCH (ceilClass:Class {uri: 'https://pi.pauwel.be/voc/buildingelement#Covering-CEILING'})
MATCH (inspTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITInspectionTask'})
MERGE (ceilClass)-[r:CAN_BE_TARGET_OF]->(inspTask)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1i) OBRNIT HVACSystem class → can be target of InspectionTask (future-proof for HVAC-rich IFC models)
MATCH (hvacClass:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITHVACSystem'})
MATCH (inspTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITInspectionTask'})
MERGE (hvacClass)-[r:CAN_BE_TARGET_OF]->(inspTask)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1j) REMOVED — Room IS bot:Space is redundant with existing rdfs:subClassOf edge
//     Room already has: Room -[:subClassOf]-> bot:Space

// 1k) All BEO element classes → BIM Mismatch check concept
//     Note: actual OBRNIT URI has typo "Surrond" but CONTAINS matching still works
MATCH (elemClass:BEOClass)
MATCH (mismatch:Class)
WHERE mismatch.uri CONTAINS 'AsDesigned'
  AND mismatch.uri CONTAINS 'AsBuilt'
MERGE (elemClass)-[r:SUBJECT_TO_MISMATCH_CHECK]->(mismatch)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1l) InspectionTask → has PointOfInterest (ontology-level)
MATCH (inspTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITInspectionTask'})
MATCH (poi:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITPointOfInterest'})
MERGE (inspTask)-[r:HAS]->(poi)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1m) REMOVED — BuildingDefect IS PointOfInterest is redundant with existing rdfs:subClassOf edge
//     BuildingDefect already has: BuildingDefect -[:subClassOf]-> PointOfInterest

// ── Navigation backbone (Gap B — §3.2.3) ──────────────────────────────────

// 1n) NavigationTask HAS NavigationNetwork (ontology restriction)
MATCH (navTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITNavigationTask'})
MATCH (navNet:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITNavigationNetwork'})
MERGE (navTask)-[r:HAS]->(navNet)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1o) NavigationNetwork HAS Link and Node (navigation graph structure)
MATCH (navNet:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITNavigationNetwork'})
MATCH (link:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITLink'})
MERGE (navNet)-[r:HAS]->(link)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

MATCH (navNet:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITNavigationNetwork'})
MATCH (node:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITNode'})
MERGE (navNet)-[r:HAS]->(node)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1p) NavigationTask USES PathPlanning → HAS Path (path-level chain)
MATCH (navTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITNavigationTask'})
MATCH (pp:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITPathPlanning'})
MERGE (navTask)-[r:USES]->(pp)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

MATCH (pp:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITPathPlanning'})
MATCH (path:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITPath'})
MERGE (pp)-[r:HAS]->(path)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1q) Path HAS LinkOnPath and NodeOnPath (path structure)
MATCH (path:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITPath'})
MATCH (linkOnPath:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITLinkOnPath'})
MERGE (path)-[r:HAS]->(linkOnPath)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

MATCH (path:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITPath'})
MATCH (nodeOnPath:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITNodeOnPath'})
MERGE (path)-[r:HAS]->(nodeOnPath)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// ── Zone concept (Gap C — Table 4, BOT reuse) ─────────────────────────────

// 1r) bot:Space CAN_BELONG_TO bot:Zone
MATCH (spaceClass:Class {uri: 'https://w3id.org/bot#Space'})
MATCH (zoneClass:Class {uri: 'https://w3id.org/bot#Zone'})
MERGE (spaceClass)-[r:CAN_BELONG_TO]->(zoneClass)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1s) bot:Zone AFFECTS NavigationTask (restricted-access zones)
MATCH (zoneClass:Class {uri: 'https://w3id.org/bot#Zone'})
MATCH (navTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITNavigationTask'})
MERGE (zoneClass)-[r:AFFECTS]->(navTask)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// ── Inspection method (Gap F — §3.2.4 / Table 5) ──────────────────────────

// 1t) InspectionTask HAS InspectionMethod (ontology restriction)
MATCH (inspTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITInspectionTask'})
MATCH (method:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITInspectionMethod'})
MERGE (inspTask)-[r:HAS]->(method)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1u) Subtypes: VisualInspection + Measurement/Detection
MATCH (inspTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITInspectionTask'})
MATCH (vis:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITVisualInspection'})
MERGE (inspTask)-[r:USES]->(vis)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// Measurement/Detection: URI has "/" in local name → CONTAINS matching
MATCH (inspTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITInspectionTask'})
MATCH (md:Class)
WHERE md.uri CONTAINS 'Measurement' AND md.uri CONTAINS 'Detection'
  AND md.uri CONTAINS 'obrnit'
  AND NOT md.uri CONTAINS 'Device'
  AND NOT md.uri CONTAINS 'Method'
MERGE (inspTask)-[r:USES]->(md)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// ── DOT integration (Gap G — §3.2.4) ──────────────────────────────────────
//    DOT namespace: https://w3id.org/dot#  (NOT dotwebstack.org)

// 1v) BuildingDefect IS dot:Damage (class-level DOT bridge)
MATCH (bd:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITBuildingDefect'})
MATCH (dotDamage:Class)
WHERE dotDamage.uri CONTAINS 'dot' AND dotDamage.uri ENDS WITH 'Damage'
MERGE (bd)-[r:IS]->(dotDamage)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1w) BuildingDefect HAS dot:DamagePattern
MATCH (bd:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITBuildingDefect'})
MATCH (pattern:Class)
WHERE pattern.uri CONTAINS 'dot' AND pattern.uri ENDS WITH 'DamagePattern'
MERGE (bd)-[r:HAS]->(pattern)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// ── Mismatch causes (Gap H — Table 4) ─────────────────────────────────────

// 1x) Mismatch HAS_CAUSE Reason subclasses
//     The Mismatch class itself has no :has Reason restriction, but its
//     subclasses (UnexpectedObjects, MissingObjects) do — we bridge at top.
MATCH (mismatch:Class)
WHERE mismatch.uri CONTAINS 'AsDesigned' AND mismatch.uri CONTAINS 'AsBuilt'
MATCH (cause:Class)
WHERE cause.uri IN [
  'https://www.obrnit.info/obrnitfiles/OBRNITCommunicationProblem',
  'https://www.obrnit.info/obrnitfiles/OBRNITDocumentationProblem',
  'https://www.obrnit.info/obrnitfiles/OBRNITHumanError'
]
MERGE (mismatch)-[r:HAS_CAUSE]->(cause)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// ── UAV vs UGV type constraints (Gap I — §3.2.1) ──────────────────────────
//    UAV/UGV are subClassOf RobotType (not Robot directly)
//    URI: OBRNIT + UAV = OBRNITUAV  (user proposal had typo OBRNIUAV)

// 1y) UAV CAN_USE_AS_ACCESS_POINT Window class (UAVs enter through windows)
MATCH (uav:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITUAV'})
MATCH (windowClass:Class {uri: 'https://pi.pauwel.be/voc/buildingelement#Window'})
MERGE (uav)-[r:CAN_USE_AS_ACCESS_POINT]->(windowClass)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1z) UGV CAN_USE Stair class (with step-height constraint)
MATCH (ugv:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITUGV'})
MATCH (stairClass:Class {uri: 'https://pi.pauwel.be/voc/buildingelement#Stair'})
MERGE (ugv)-[r:CAN_USE]->(stairClass)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// ── External-subject OWL restrictions (BEO/BOT/DOT → OBRNIT) ──────────────
//    The DERIVE script only processes restrictions where the SUBJECT is an
//    OBRNIT class. These restrictions have BEO/BOT/DOT subjects and thus
//    need explicit semantic layer links.

// 1aa) beo:Door IS AccessPoint (doors are navigation access points)
MATCH (doorClass:Class {uri: 'https://pi.pauwel.be/voc/buildingelement#Door'})
MATCH (ap:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITAccessPoint'})
MERGE (doorClass)-[r:IS]->(ap)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1ab) beo:Window IS AccessPoint (windows are UAV access points)
MATCH (windowClass:Class {uri: 'https://pi.pauwel.be/voc/buildingelement#Window'})
MATCH (ap:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITAccessPoint'})
MERGE (windowClass)-[r:IS]->(ap)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1ac) beo:Door HAS_STATE ClosedDoor / OpenDoor (class-level door states)
MATCH (doorClass:Class {uri: 'https://pi.pauwel.be/voc/buildingelement#Door'})
MATCH (state:Class)
WHERE state.uri IN [
  'https://www.obrnit.info/obrnitfiles/OBRNITClosedDoor',
  'https://www.obrnit.info/obrnitfiles/OBRNITOpenDoor'
]
MERGE (doorClass)-[r:HAS_STATE]->(state)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1ad) beo:Window HAS_STATE BrokenWindow (class-level)
MATCH (windowClass:Class {uri: 'https://pi.pauwel.be/voc/buildingelement#Window'})
MATCH (broken:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITBrokenWindow'})
MERGE (windowClass)-[r:HAS_STATE]->(broken)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1ae) beo:Stair IS Link (stairs are navigation links for vertical movement)
MATCH (stairClass:Class {uri: 'https://pi.pauwel.be/voc/buildingelement#Stair'})
MATCH (link:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITLink'})
MERGE (stairClass)-[r:IS]->(link)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1af) beo:BuildingElement IS MissingObjects + UnexpectedObjects
//      (building elements can be classified as mismatch types)
MATCH (beClass:Class {uri: 'https://pi.pauwel.be/voc/buildingelement#BuildingElement'})
MATCH (target:Class)
WHERE target.uri IN [
  'https://www.obrnit.info/obrnitfiles/OBRNITMissingObjects',
  'https://www.obrnit.info/obrnitfiles/OBRNITUnexpectedObjects'
]
MERGE (beClass)-[r:IS]->(target)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1ag) bot:Space HAS Corridor + Room (space sub-type concepts)
MATCH (spaceClass:Class {uri: 'https://w3id.org/bot#Space'})
MATCH (subType:Class)
WHERE subType.uri IN [
  'https://www.obrnit.info/obrnitfiles/OBRNITCorridor',
  'https://www.obrnit.info/obrnitfiles/OBRNITRoom'
]
MERGE (spaceClass)-[r:HAS]->(subType)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1ah) bot:Zone HAS bot:Space + bot:Storey (zone contains spaces/storeys)
MATCH (zoneClass:Class {uri: 'https://w3id.org/bot#Zone'})
MATCH (contained:Class)
WHERE contained.uri IN [
  'https://w3id.org/bot#Space',
  'https://w3id.org/bot#Storey'
]
MERGE (zoneClass)-[r:HAS]->(contained)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// ── DOT causal/evidence chain (external DOT subjects) ─────────────────────

// 1ai) dot:Defect CAUSES dot:Damage (core DOT causal link)
MATCH (defect:Class {uri: 'https://w3id.org/dot#Defect'})
MATCH (damage:Class {uri: 'https://w3id.org/dot#Damage'})
MERGE (defect)-[r:CAUSES]->(damage)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1aj) dot:Damage HAS Damage-relatedEvidence (DOT evidence chain)
MATCH (damage:Class {uri: 'https://w3id.org/dot#Damage'})
MATCH (evidence:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITDamage-relatedEvidence'})
MERGE (damage)-[r:HAS]->(evidence)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1ak) dot:Defect HAS Defect-relatedEvidence (DOT evidence chain)
MATCH (defect:Class {uri: 'https://w3id.org/dot#Defect'})
MATCH (evidence:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITDefect-relatedEvidence'})
MERGE (defect)-[r:HAS]->(evidence)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1al) dot:Documentation IS Defect-relatedEvidence
MATCH (doc:Class {uri: 'https://w3id.org/dot#Documentation'})
MATCH (evidence:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITDefect-relatedEvidence'})
MERGE (doc)-[r:IS]->(evidence)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 1am) dot:DamageElement IS beo:BuildingElement + DistributionElement
//      (damaged elements are building elements)
MATCH (de:Class {uri: 'https://w3id.org/dot#DamageElement'})
MATCH (target:Class)
WHERE target.uri IN [
  'https://pi.pauwel.be/voc/buildingelement#BuildingElement',
  'https://www.obrnit.info/obrnitfiles/OBRNITDistributionElement'
]
MERGE (de)-[r:IS]->(target)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// ── Cross-domain bridge: Building → BIMModel ──────────────────────────────

// 1an) Building instance → INSTANCE_OF → BIMModel class
//      BIMModel is the OBRNIT concept that wraps BIM data; the actual LBD
//      Building node is the concrete instance.
MATCH (building:Building)
MATCH (bimModel:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITBIMModel'})
MERGE (building)-[r:INSTANCE_OF]->(bimModel)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';


// ────────────────────────────────────────────────────────────────────────────
// STEP 2 — Bulk Instance → Defect-Class Links (covers all elements)
//
// Creates IS_POTENTIAL_INSPECTION_TARGET from every BIM instance to the
// appropriate OBRNIT defect class. This is the key bridge that lets
// traversal flow from any wall/door/window to the inspection taxonomy.
// ────────────────────────────────────────────────────────────────────────────

// 2a) All Walls → WallDefect class
MATCH (wall:Wall)
MATCH (wallDefect:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITWallDefect'})
MERGE (wall)-[r:IS_POTENTIAL_INSPECTION_TARGET]->(wallDefect)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2b) All Doors → DoorDefect class
MATCH (door:Door)
MATCH (doorDefect:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITDoorDefect'})
MERGE (door)-[r:IS_POTENTIAL_INSPECTION_TARGET]->(doorDefect)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2c) All Windows → WindowDefect class
MATCH (window:Window)
MATCH (windowDefect:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITWindowDefect'})
MERGE (window)-[r:IS_POTENTIAL_INSPECTION_TARGET]->(windowDefect)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2d) All Columns → ColumnDefect class
MATCH (col:Column)
MATCH (colDefect:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITColumnDefect'})
MERGE (col)-[r:IS_POTENTIAL_INSPECTION_TARGET]->(colDefect)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2e) All Slabs (floor) → FloorDefect class
MATCH (slab:`Slab-FLOOR`)
MATCH (floorDefect:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITFloorDefect'})
MERGE (slab)-[r:IS_POTENTIAL_INSPECTION_TARGET]->(floorDefect)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2f) All Slabs (roof) → RoofDefect class
MATCH (roof:`Slab-ROOF`)
MATCH (roofDefect:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITRoofDefect'})
MERGE (roof)-[r:IS_POTENTIAL_INSPECTION_TARGET]->(roofDefect)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2g) Generic Slabs (no subtype) → FloorDefect as default
MATCH (slab:Slab)
WHERE NOT slab:`Slab-FLOOR` AND NOT slab:`Slab-ROOF`
MATCH (floorDefect:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITFloorDefect'})
MERGE (slab)-[r:IS_POTENTIAL_INSPECTION_TARGET]->(floorDefect)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2h) All Doors → have door-state relevance for navigation (OpenDoor/ClosedDoor)
MATCH (door:Door)
MATCH (doorState:Class)
WHERE doorState.uri IN [
  'https://www.obrnit.info/obrnitfiles/OBRNITOpenDoor',
  'https://www.obrnit.info/obrnitfiles/OBRNITClosedDoor',
  'https://www.obrnit.info/obrnitfiles/OBRNITBrokenDoor'
]
MERGE (door)-[r:HAS_STATE_CLASS]->(doorState)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2i) Doors as access points for their containing spaces
MATCH (space:Space)-[:containsInBoundingBox]->(door:Door)
MERGE (space)-[r:HAS_ACCESS_POINT]->(door)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2j) Windows as access points (e.g., UAV access)
MATCH (space:Space)-[:containsInBoundingBox]->(window:Window)
MERGE (space)-[r:HAS_ACCESS_POINT]->(window)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2k) (Merged into 2t — all element types covered there)

// 2l) Stairs affect navigation (vertical links)
MATCH (stair:Stair)
MATCH (navTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITNavigationTask'})
MERGE (stair)-[r:AFFECTS]->(navTask)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2m) Furniture = potential obstacle for robot
MATCH (furn:Furniture)
MATCH (obstacle:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITObstacleForRobot'})
MERGE (furn)-[r:CAN_BE]->(obstacle)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2n) All Elements → BIM Mismatch check (instance level)
MATCH (elem:Element)
MATCH (mismatch:Class)
WHERE mismatch.uri CONTAINS 'AsDesigned'
  AND mismatch.uri CONTAINS 'AsBuilt'
MERGE (elem)-[r:SUBJECT_TO_MISMATCH_CHECK]->(mismatch)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2o) All Railings → WallDefect class (closest structural match; no RailingDefect in OBRNIT)
MATCH (rail:Railing)
MATCH (wallDefect:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITWallDefect'})
MERGE (rail)-[r:IS_POTENTIAL_INSPECTION_TARGET]->(wallDefect)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2p) All Railing-HANDRAIL → WallDefect class
MATCH (rail:`Railing-HANDRAIL`)
MATCH (wallDefect:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITWallDefect'})
MERGE (rail)-[r:IS_POTENTIAL_INSPECTION_TARGET]->(wallDefect)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2q) All Beams → BeamDefect class (future-proof: current IFC model has no beams)
MATCH (beam:Beam)
MATCH (beamDefect:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITBeamDefect'})
MERGE (beam)-[r:IS_POTENTIAL_INSPECTION_TARGET]->(beamDefect)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2r) All Covering-CEILING → CeilingDefect class (future-proof)
MATCH (ceil:`Covering-CEILING`)
MATCH (ceilDefect:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITCeilingDefect'})
MERGE (ceil)-[r:IS_POTENTIAL_INSPECTION_TARGET]->(ceilDefect)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2s) HVAC elements by name → HVACSystemDefect (future-proof: name-based matching)
//     Matches Element nodes whose name contains hvac, duct, pipe, etc.
MATCH (elem:Element)
WHERE toLower(elem.name) =~ '.*(hvac|duct|pipe|ventilat|air.?handl).*'
MATCH (hvacDefect:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITHVACSystemDefect'})
MERGE (elem)-[r:IS_POTENTIAL_INSPECTION_TARGET]->(hvacDefect)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2t) REMOVED — CONTAINS_ELEMENT was an exact duplicate of existing containsInBoundingBox edges
//     Use the original :containsInBoundingBox relationship for space→element queries

// 2x) All Windows → BrokenWindow state class (instance-level, complements 1ad)
MATCH (window:Window)
MATCH (brokenW:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITBrokenWindow'})
MERGE (window)-[r:HAS_STATE_CLASS]->(brokenW)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// ── Temporary structures (Gap D — Table 4 / Case Study) ───────────────────

// 2u) Scaffolding/falsework elements → ObstacleForRobot (name-based matching)
//     IFC stores these as IfcBuildingElementProxy; current model has none
//     but future models may.  Also matches German names.
MATCH (proxy:Element)
WHERE toLower(proxy.name) =~ '.*(scaffold|falsework|gerüst|baugerüst).*'
   OR toLower(coalesce(proxy.tag, '')) CONTAINS 'scaffold'
MATCH (obstacle:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITObstacleForRobot'})
MERGE (proxy)-[r:CAN_BE]->(obstacle)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 2v) Scaffolding → also UnexpectedObjects mismatch type
//     Note: TTL class is plural "UnexpectedObjects" (not singular)
MATCH (proxy:Element)
WHERE toLower(proxy.name) =~ '.*(scaffold|falsework|gerüst).*'
MATCH (unexpObj:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITUnexpectedObjects'})
MERGE (proxy)-[r:CAN_BE]->(unexpObj)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// ── IfcCovering ceiling catch-all (Gap E — Table 7) ───────────────────────

// 2w) Elements with ceiling-related names → CeilingDefect
//     Catches IfcCovering and other ceiling elements by name pattern
MATCH (cov:Element)
WHERE toLower(cov.name) =~ '.*(ceiling|deckenverkl|compound.?ceiling|abgehängte.?decke).*'
MATCH (ceilDefect:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITCeilingDefect'})
MERGE (cov)-[r:IS_POTENTIAL_INSPECTION_TARGET]->(ceilDefect)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';


// ────────────────────────────────────────────────────────────────────────────
// STEP 3 — Sensor → Defect-Type Bulk Links
//
// Which sensor CAN_DETECT which building-defect category.
// These are class-level links (sensor class → defect class).
// ────────────────────────────────────────────────────────────────────────────

// 3a) RGB Camera → visual defects (walls, columns, floors, doors, windows, roofs, ceilings, glass)
MATCH (cam:Class)
WHERE cam.uri IN [
  'https://www.obrnit.info/obrnitfiles/OBRNITRGBCamera'
]
MATCH (defect:Class)
WHERE defect.uri IN [
  'https://www.obrnit.info/obrnitfiles/OBRNITWallDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITColumnDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITFloorDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITRoofDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITCeilingDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITDoorDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITDoorFrameDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITDoorPanelDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITWindowDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITWindowFrameDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITGlassDefect'
]
MERGE (cam)-[r:CAN_DETECT]->(defect)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 3b) Thermal Camera → thermal anomaly defects (walls, roofs, slabs, HVAC)
MATCH (thermal:Class)
WHERE thermal.uri IN [
  'https://www.obrnit.info/obrnitfiles/OBRNITThermalCamera'
]
MATCH (defect:Class)
WHERE defect.uri IN [
  'https://www.obrnit.info/obrnitfiles/OBRNITWallDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITRoofDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITFloorDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITCeilingDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITHVACSystemDefect'
]
MERGE (thermal)-[r:CAN_DETECT]->(defect)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 3c) LiDAR → geometry/deviation detection (all structural defects + navigation)
MATCH (lidar:Class)
WHERE lidar.uri IN [
  'https://www.obrnit.info/obrnitfiles/OBRNITLiDAR'
]
MATCH (defect:Class)
WHERE defect.uri IN [
  'https://www.obrnit.info/obrnitfiles/OBRNITWallDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITColumnDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITBeamDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITFloorDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITFlatnessDefect',
  'https://www.obrnit.info/obrnitfiles/OBRNITEvennessDefect'
]
MERGE (lidar)-[r:CAN_DETECT]->(defect)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 3d) Sensors USED_FOR InspectionTask (class-level)
MATCH (sensor:Class)
WHERE sensor.uri IN [
  'https://www.obrnit.info/obrnitfiles/OBRNITRGBCamera',
  'https://www.obrnit.info/obrnitfiles/OBRNITThermalCamera',
  'https://www.obrnit.info/obrnitfiles/OBRNITLiDAR'
]
MATCH (inspTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITInspectionTask'})
MERGE (sensor)-[r:USED_FOR]->(inspTask)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 3e) LiDAR + NavigationSensor USED_FOR NavigationTask (class-level)
MATCH (sensor:Class)
WHERE sensor.uri IN [
  'https://www.obrnit.info/obrnitfiles/OBRNITLiDAR',
  'https://www.obrnit.info/obrnitfiles/OBRNITNavigationSensor'
]
MATCH (navTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITNavigationTask'})
MERGE (sensor)-[r:USED_FOR]->(navTask)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 3f) DepthCamera + GPS USED_FOR NavigationTask (Gap A — §3.2.3)
//     Both have ':is NavigationSensor' restriction in TTL
MATCH (sensor:Class)
WHERE sensor.uri IN [
  'https://www.obrnit.info/obrnitfiles/OBRNITDepthCamera',
  'https://www.obrnit.info/obrnitfiles/OBRNITGPS'
]
MATCH (navTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITNavigationTask'})
MERGE (sensor)-[r:USED_FOR]->(navTask)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 3g) Processor links (class-level)
MATCH (robot:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITRobot'})
MATCH (proc:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITProcessor'})
MERGE (robot)-[r:HAS]->(proc)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';


// ────────────────────────────────────────────────────────────────────────────
// STEP 4 — Space/Storey/Building Hierarchy Convenience Edges
// ────────────────────────────────────────────────────────────────────────────

// 4a) REMOVED — HAS_SPACE was a duplicate of existing containsInBoundingBox storey→space edges
//     Use the original :containsInBoundingBox relationship for storey→space queries

// 4b) REMOVED — HAS_STOREY was a duplicate of existing :hasStorey edges
//     Use the original :hasStorey relationship for building→storey queries

// 4c) Spaces generate navigation nodes (class-level bridge)
MATCH (botSpace:Class {uri: 'https://w3id.org/bot#Space'})
MATCH (nodeClass:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITNode'})
MERGE (botSpace)-[r:GENERATES_NODE]->(nodeClass)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 4d) Space instances → GENERATES_NODE → NodeInsideSpace class (instance-to-class bridge)
//     Every actual Space is reachable to the navigation node ontology.
MATCH (space:Space)
MATCH (nodeInside:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITNodeInsideSpace'})
MERGE (space)-[r:GENERATES_NODE]->(nodeInside)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 4e) Robot individual → HAS → sensor individuals (instance-level bridging)
//     OBRNIT TTL only has class-level OWL restrictions (Robot :has Sensor).
//     The individual Robot-FLIRPackBot has no explicit :uses/:has triples to
//     sensor individuals, so we create them here for traversal completeness.
MATCH (robot:OBRNITRobot)
WHERE robot.uri CONTAINS 'Robot-'
MATCH (sensor)
WHERE (sensor:OBRNITRGBCamera OR sensor:OBRNITThermalCamera 
       OR sensor:OBRNITLiDAR OR sensor:OBRNITProcessor)
  AND NOT sensor:Class
MERGE (robot)-[r:HAS]->(sensor)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';

// 4f) Room individuals → IS_A → bot:Space (instance-to-class bridge)
//     OBRNITRoom is subClassOf bot:Space in ontology; bridge the individual too
MATCH (room:OBRNITRoom)
WHERE NOT room:Class
MATCH (spaceClass:Class {uri: 'https://w3id.org/bot#Space'})
MERGE (room)-[r:IS]->(spaceClass)
ON CREATE SET r.derivedFrom = 'semantic_inspection_layer';


// ────────────────────────────────────────────────────────────────────────────
// STEP 5 — Verification Queries
// ────────────────────────────────────────────────────────────────────────────

// 5a) Check element → defect coverage
MATCH (elem)
WHERE elem:Wall OR elem:Door OR elem:Window OR elem:Column
      OR elem:Slab OR elem:`Slab-FLOOR` OR elem:`Slab-ROOF`
      OR elem:Railing OR elem:`Railing-HANDRAIL`
      OR elem:Beam OR elem:`Covering-CEILING`
OPTIONAL MATCH (elem)-[it:IS_POTENTIAL_INSPECTION_TARGET]->(defect)
OPTIONAL MATCH (elem)-[mc:SUBJECT_TO_MISMATCH_CHECK]->(mismatch)
WITH labels(elem) AS elementLabels,
     count(DISTINCT elem) AS totalElements,
     count(DISTINCT defect) AS linkedToDefect,
     count(DISTINCT mismatch) AS linkedToMismatch
RETURN elementLabels, totalElements, linkedToDefect, linkedToMismatch
ORDER BY totalElements DESC;

// 5b) Check sensor → defect coverage
MATCH (sensor:Class)-[r:CAN_DETECT]->(defect:Class)
WHERE r.derivedFrom = 'semantic_inspection_layer'
RETURN replace(sensor.uri, 'https://www.obrnit.info/obrnitfiles/OBRNIT', '') AS sensor,
       replace(defect.uri, 'https://www.obrnit.info/obrnitfiles/OBRNIT', '') AS defectType
ORDER BY sensor, defectType;

// 5c) Check robot → sensor instance connections
MATCH (robot:OBRNITRobot)-[r:HAS]->(sensor)
WHERE r.derivedFrom = 'semantic_inspection_layer'
RETURN robot.uri AS robot,
       labels(sensor) AS sensorLabels,
       sensor.uri AS sensorUri;

// 5d) Check space → navigation node instance connections
MATCH (space:Space)-[r:GENERATES_NODE]->(nodeClass)
WHERE r.derivedFrom = 'semantic_inspection_layer'
RETURN count(DISTINCT space) AS spacesLinked,
       nodeClass.uri AS targetNodeClass;

// 5e) Count all semantic inspection links
MATCH ()-[r]->()
WHERE r.derivedFrom = 'semantic_inspection_layer'
RETURN type(r) AS relType, count(*) AS cnt
ORDER BY cnt DESC;

// 5f) Check navigation backbone chain
MATCH path = (navTask:Class)-[:HAS|USES*1..4]->(target:Class)
WHERE navTask.uri = 'https://www.obrnit.info/obrnitfiles/OBRNITNavigationTask'
  AND any(r IN relationships(path) WHERE r.derivedFrom = 'semantic_inspection_layer')
RETURN [n IN nodes(path) |
  replace(replace(n.uri, 'https://www.obrnit.info/obrnitfiles/OBRNIT', ''),
          'https://w3id.org/', '')] AS chain;

// 5g) Check inspection method chain
MATCH (inspTask:Class {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITInspectionTask'})-[r:HAS|USES]->(method)
WHERE r.derivedFrom = 'semantic_inspection_layer'
RETURN replace(method.uri, 'https://www.obrnit.info/obrnitfiles/OBRNIT', '') AS methodOrType;

// 5h) Check mismatch → cause links
MATCH (mismatch:Class)-[r:HAS_CAUSE]->(cause:Class)
WHERE r.derivedFrom = 'semantic_inspection_layer'
RETURN replace(cause.uri, 'https://www.obrnit.info/obrnitfiles/OBRNIT', '') AS cause;

// 5i) Check external-subject restrictions (BEO/BOT/DOT → OBRNIT links)
MATCH (ext:Class)-[r]->(target:Class)
WHERE r.derivedFrom = 'semantic_inspection_layer'
  AND NOT ext.uri CONTAINS 'obrnit'
RETURN replace(ext.uri, 'https://pi.pauwel.be/voc/buildingelement#', 'beo:') AS source,
       type(r) AS relType,
       CASE
         WHEN target.uri CONTAINS 'obrnit' THEN replace(target.uri, 'https://www.obrnit.info/obrnitfiles/OBRNIT', '')
         ELSE target.uri
       END AS target
ORDER BY source, relType;

// 5j) Check DOT chain completeness
MATCH path = (bd:Class)-[:IS|HAS|CAUSES*1..3]->(dotTarget:Class)
WHERE bd.uri = 'https://www.obrnit.info/obrnitfiles/OBRNITBuildingDefect'
  AND (dotTarget.uri CONTAINS 'dot' OR dotTarget.uri CONTAINS 'Evidence')
RETURN [n IN nodes(path) |
  CASE
    WHEN n.uri CONTAINS 'obrnit' THEN replace(n.uri, 'https://www.obrnit.info/obrnitfiles/OBRNIT', '')
    ELSE n.uri
  END] AS chain;

// 5k) Check Building → BIMModel bridge
MATCH (b:Building)-[r:INSTANCE_OF]->(bim:Class)
WHERE r.derivedFrom = 'semantic_inspection_layer'
RETURN count(b) AS buildingsLinked, bim.uri AS bimModelClass;
