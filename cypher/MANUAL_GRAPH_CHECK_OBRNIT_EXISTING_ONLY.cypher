// Neo4j Browser manual checks: ONLY connections that already exist from importing OBRNIT.owl
// Focus: TBox (classes + restrictions) and the small ABox (named individuals) that exists in OBRNIT.
// No runtime/event layer. No creation. Read-only queries.

// ------------------------------------------------------------
// A) Sanity: counts (OBRNIT-only)
// ------------------------------------------------------------
MATCH (n) WHERE n.uri CONTAINS 'obrnitfiles' RETURN count(n) AS obrnit_nodes;
MATCH ()-[r]->() WHERE r.uri IS NOT NULL AND r.uri CONTAINS 'obrnitfiles' RETURN count(r) AS obrnit_rels_with_uri;
MATCH ()-[r]->() WHERE type(r) <> 'INSTANCE_OF' AND startNode(r).uri CONTAINS 'obrnitfiles' AND endNode(r).uri CONTAINS 'obrnitfiles'
RETURN count(r) AS obrnit_rels_between_obrnit_nodes;

// ------------------------------------------------------------
// B) TBox view (class-level): Robot restrictions = “capabilities” in the ontology
// This is the closest thing to “Robot performs InspectionTask / NavigationTask” that exists in the OWL.
// ------------------------------------------------------------
// DEFAULT FIGURE VIEW (graph output): use derived direct edges (no Restriction nodes returned).
// Requires you to have run DERIVE_DIRECT_EDGES_FROM_OBRNIT_RESTRICTIONS.cypher.
MATCH (robot:Class {uri:'https://www.obrnit.info/obrnitfiles/OBRNITRobot'})-[r:PERFORMS|USES|HAS|RELATED_TO]->(x:Class)
WHERE r.derivedFrom = 'OBRNIT owl:Restriction'
RETURN robot, r, x
ORDER BY type(r), x.uri;

// Simplified “figure-style” view (read-only): hide the Restriction node.
// This DOES NOT create a direct relationship in the database; it just reports the implied pattern.
MATCH (robot:Class {uri:'https://www.obrnit.info/obrnitfiles/OBRNITRobot'})-[:subClassOf]->(res:Restriction)-[:onProperty]->(p:ObjectProperty)
MATCH (res)-[:someValuesFrom]->(range:Class)
RETURN robot.uri AS subjectClass,
	   replace(p.uri, 'https://www.obrnit.info/obrnitfiles/OBRNIT', '') AS propertyLocal,
	   p.uri AS propertyUri,
	   replace(range.uri, 'https://www.obrnit.info/obrnitfiles/OBRNIT', '') AS rangeLocal,
	   range.uri AS rangeUri
ORDER BY propertyLocal, rangeLocal;

// ------------------------------------------------------------
// B-ARCHIVE/DEBUG) Ontology-detail view (Restriction nodes)
// If you ran ARCHIVE_OBRNIT_RESTRICTIONS.cypher, these will return nothing from classes (by design).
// ------------------------------------------------------------
// MATCH (robot:Class {uri:'https://www.obrnit.info/obrnitfiles/OBRNITRobot'})-[sc:subClassOf]->(res:Restriction)
// MATCH (res)-[op:onProperty]->(p:ObjectProperty)
// MATCH (res)-[svf:someValuesFrom]->(range:Class)
// RETURN robot, sc, res, op, p, svf, range
// ORDER BY p.uri, range.uri;

// Robot → uses → Path via restrictions
MATCH (robot:Class {uri:'https://www.obrnit.info/obrnitfiles/OBRNITRobot'})-[:subClassOf]->(res:Restriction)-[:onProperty]->(uses:ObjectProperty {uri:'https://www.obrnit.info/obrnitfiles/OBRNITuses'})
MATCH (res)-[:someValuesFrom]->(path:Class {uri:'https://www.obrnit.info/obrnitfiles/OBRNITPath'})
RETURN robot, res, uses, path;

// OPTIONAL (NOT recommended if you want “only what exists in OBRNIT”):
// Materialize derived direct class-to-class edges for visualization.
// This adds NEW relationships to the database (derived from restrictions).
//
// MATCH (robot:Class {uri:'https://www.obrnit.info/obrnitfiles/OBRNITRobot'})-[:subClassOf]->(res:Restriction)-[:onProperty]->(p:ObjectProperty)
// MATCH (res)-[:someValuesFrom]->(range:Class)
// WITH robot, p, range,
//      CASE p.uri
//        WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITperforms' THEN 'PERFORMS'
//        WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITuses' THEN 'USES'
//        WHEN 'https://www.obrnit.info/obrnitfiles/OBRNIThas' THEN 'HAS'
//        ELSE 'RELATED_TO'
//      END AS relType
// CALL {
//   WITH robot, range, relType
//   // dynamic relationship type requires APOC; without APOC we must choose fixed types.
//   RETURN 0 AS noop
// }
// RETURN robot, range, relType;

// ------------------------------------------------------------
// C) ABox view (instance-level): named individuals that exist in the OWL
// ------------------------------------------------------------
// List the named individuals present in the ontology (usually a small set)
MATCH (i:NamedIndividual)
WHERE i.uri CONTAINS 'obrnitfiles'
RETURN i.uri AS uri, labels(i) AS labels
ORDER BY uri
LIMIT 200;

// Robot individual and its explicit outgoing object-property edges (in this dataset, it's mostly :uses sensors)
MATCH (r:NamedIndividual {uri:'https://www.obrnit.info/obrnitfiles/OBRNITRobot-FLIRPackBot'})-[rel]->(x)
WHERE type(rel) <> 'INSTANCE_OF'
RETURN r, rel, x;

// Show the robot individual together with the sensors it uses, and each sensor’s class label(s)
MATCH (r:NamedIndividual {uri:'https://www.obrnit.info/obrnitfiles/OBRNITRobot-FLIRPackBot'})-[:uses]->(s:NamedIndividual)
RETURN r, s, labels(s) AS sensorLabels;

// Example: inspect data properties of the robot (specs)
MATCH (r:NamedIndividual {uri:'https://www.obrnit.info/obrnitfiles/OBRNITRobot-FLIRPackBot'})
RETURN r.uri AS uri, properties(r) AS props, labels(r) AS labels;

// ------------------------------------------------------------
// D) “Figure-style” combined view (still only existing edges)
//    Shows: Robot class restrictions + Robot individual uses sensors.
// ------------------------------------------------------------
MATCH (robotClass:Class {uri:'https://www.obrnit.info/obrnitfiles/OBRNITRobot'})-[:subClassOf]->(res:Restriction)
OPTIONAL MATCH (res)-[:onProperty]->(p:ObjectProperty)
OPTIONAL MATCH (res)-[:someValuesFrom]->(range:Class)
WITH robotClass, res, p, range
MATCH (robotInd:NamedIndividual {uri:'https://www.obrnit.info/obrnitfiles/OBRNITRobot-FLIRPackBot'})-[u:uses]->(sensor:NamedIndividual)
RETURN robotClass, res, p, range, robotInd, u, sensor;

// ------------------------------------------------------------
// E) Optional: If you want to also see IFC/LBD ↔ OBRNIT bridges (NOT from OBRNIT itself)
//    Keep this commented out if you want pure-OBRNIT-only.
// ------------------------------------------------------------
// MATCH (i)
// WHERE i.uri CONTAINS 'obrnitfiles'
// MATCH (ifc)-[r:INSTANCE_OF]->(i)
// RETURN ifc, r, i
// LIMIT 200;
