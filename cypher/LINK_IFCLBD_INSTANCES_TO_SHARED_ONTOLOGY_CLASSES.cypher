// Bridge IFC/LBD instance nodes to shared ontology class nodes via :INSTANCE_OF
//
// Source: extracted from archive/OBRNIT_CYPHER_QUERIES.md (section 0.2/0.3)
//
// Notes:
// - This is NOT “pure OBRNIT-only”: it links IFC/LBD instances to BEO/BOT classes.
// - It assumes your instance nodes have labels like :Door/:Wall/:Window/:Storey/:Space.
//   If your dataset uses different labels, adjust those MATCH patterns.

// Optional (recommended): indexes
CREATE INDEX class_uri IF NOT EXISTS FOR (c:Class) ON (c.uri);
CREATE INDEX resource_uri IF NOT EXISTS FOR (r:Resource) ON (r.uri);

// Doors -> BEO Door
MATCH (doorClass:Class {uri:'https://pi.pauwel.be/voc/buildingelement#Door'})
MATCH (n:Door)
MERGE (n)-[:INSTANCE_OF]->(doorClass);

// Walls -> BEO Wall
MATCH (wallClass:Class {uri:'https://pi.pauwel.be/voc/buildingelement#Wall'})
MATCH (n:Wall)
MERGE (n)-[:INSTANCE_OF]->(wallClass);

// Windows -> BEO Window
MATCH (windowClass:Class {uri:'https://pi.pauwel.be/voc/buildingelement#Window'})
MATCH (n:Window)
MERGE (n)-[:INSTANCE_OF]->(windowClass);

// Storeys -> BOT Storey
MATCH (storeyClass:Class {uri:'https://w3id.org/bot#Storey'})
MATCH (n:Storey)
MERGE (n)-[:INSTANCE_OF]->(storeyClass);

// Spaces -> BOT Space
MATCH (spaceClass:Class {uri:'https://w3id.org/bot#Space'})
MATCH (n:Space)
MERGE (n)-[:INSTANCE_OF]->(spaceClass);

// Tag ontology class nodes (safe; helps Browser exploration)
MATCH (c:Class)
WHERE c.uri STARTS WITH 'https://www.obrnit.info/obrnitfiles/'
SET c:OBRNITClass, c:OntologyClass;

MATCH (c:Class)
WHERE c.uri STARTS WITH 'https://pi.pauwel.be/voc/buildingelement#'
SET c:BEOClass, c:OntologyClass;

MATCH (c:Class)
WHERE c.uri STARTS WITH 'https://w3id.org/bot#'
SET c:BOTClass, c:OntologyClass;

MATCH (c:Class)
WHERE c.uri STARTS WITH 'https://standards.buildingsmart.org/IFC/'
SET c:IFCOWLClass, c:OntologyClass;
