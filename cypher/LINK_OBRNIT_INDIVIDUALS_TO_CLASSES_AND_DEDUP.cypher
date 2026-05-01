// Mandatory step: link OBRNIT individuals to their classes, and remove redundant individual edges
//
// Goal:
// - Make traversal/visualization easier: individual -> INSTANCE_OF -> class -> (derived) PERFORMS/USES/HAS/RELATED_TO -> other classes
// - If an individual has an edge that is already present at the class level (same rel type to the same target CLASS), delete the individual edge.
//
// Safety notes:
// - This ADDS new :INSTANCE_OF links for OBRNIT individuals.
// - De-dup ONLY deletes individual edges when a matching class-level derived edge exists.
// - It does NOT touch the OWL import structures (:subClassOf/:onProperty/:someValuesFrom) and does NOT delete IFC/LBD data.
//
// Requirements / assumptions:
// - n10s imported named individuals with label :OBRNITIndividual and also a type label like :OBRNITRobot, :OBRNITLiDAR, etc.
// - OBRNIT classes are nodes with label :Class and uri like https://www.obrnit.info/obrnitfiles/OBRNITRobot
// - Class-level direct edges were previously derived and tagged with r.derivedFrom = 'OBRNIT owl:Restriction'

// ------------------------------------------------------------
// 0) Preview: which OBRNIT individuals exist
// ------------------------------------------------------------
MATCH (i:NamedIndividual)
WHERE i.uri STARTS WITH 'https://www.obrnit.info/obrnitfiles/OBRNIT'
RETURN count(i) AS obrnit_named_individuals;

// ------------------------------------------------------------
// 1) Create INSTANCE_OF links for OBRNIT individuals -> OBRNIT classes (based on type labels)
// ------------------------------------------------------------
// n10s does not always tag individuals with :OBRNITIndividual, so we derive it.
MATCH (i:NamedIndividual)
WHERE i.uri STARTS WITH 'https://www.obrnit.info/obrnitfiles/OBRNIT'
SET i:OBRNITIndividual
WITH i,
     [l IN labels(i)
      WHERE l STARTS WITH 'OBRNIT'
        AND NOT l IN ['OBRNITIndividual','OBRNITClass','OntologyClass','Class','Resource','NamedIndividual']
     ] AS typeLabels
UNWIND typeLabels AS typeLabel
WITH i, typeLabel,
     'https://www.obrnit.info/obrnitfiles/OBRNIT' + substring(typeLabel, 6) AS classUri
MATCH (c:Class {uri: classUri})
MERGE (i)-[io:INSTANCE_OF]->(c)
SET io.derivedFrom = 'OBRNIT label->Class mapping'
RETURN count(io) AS instanceOfLinksCreatedOrMatched;

// ------------------------------------------------------------
// 2) Preview: candidate redundant individual edges
//    Definition of redundant here:
//    - individual i has relationship r to t
//    - i INSTANCE_OF some class ic
//    - t is a Class, OR t is an individual that INSTANCE_OF some class tc
//    - ic has a derived class-level relationship of the SAME TYPE (case-insensitive) to tc
// ------------------------------------------------------------
MATCH (i:NamedIndividual)-[r]->(t)
WHERE i.uri STARTS WITH 'https://www.obrnit.info/obrnitfiles/OBRNIT'
  AND type(r) IN ['PERFORMS','USES','HAS','RELATED_TO','performs','uses','has','related_to']
MATCH (i)-[:INSTANCE_OF]->(ic:Class)
OPTIONAL MATCH (t)-[:INSTANCE_OF]->(tc:Class)
WITH i, r, ic, t, coalesce(tc, CASE WHEN t:Class THEN t ELSE null END) AS targetClass
WHERE targetClass IS NOT NULL
WITH i, r, ic, targetClass, toUpper(type(r)) AS relType
MATCH (ic)-[cr]->(targetClass)
WHERE type(cr) = relType AND cr.derivedFrom = 'OBRNIT owl:Restriction'
RETURN count(r) AS redundantIndividualEdges;

// ------------------------------------------------------------
// 3) Delete redundant individual edges
// ------------------------------------------------------------
MATCH (i:NamedIndividual)-[r]->(t)
WHERE i.uri STARTS WITH 'https://www.obrnit.info/obrnitfiles/OBRNIT'
  AND type(r) IN ['PERFORMS','USES','HAS','RELATED_TO','performs','uses','has','related_to']
MATCH (i)-[:INSTANCE_OF]->(ic:Class)
OPTIONAL MATCH (t)-[:INSTANCE_OF]->(tc:Class)
WITH r, ic, t, coalesce(tc, CASE WHEN t:Class THEN t ELSE null END) AS targetClass
WHERE targetClass IS NOT NULL
WITH r, ic, targetClass, toUpper(type(r)) AS relType
MATCH (ic)-[cr]->(targetClass)
WHERE type(cr) = relType AND cr.derivedFrom = 'OBRNIT owl:Restriction'
DELETE r;

// Post-check
MATCH (i:OBRNITIndividual)-[:INSTANCE_OF]->(c:Class)
WHERE i.uri STARTS WITH 'https://www.obrnit.info/obrnitfiles/OBRNIT'
RETURN count(*) AS obrnitIndividualInstanceOfLinks;

// Visual check: robot individual -> robot class -> task classes
MATCH (robotInd:NamedIndividual {uri:'https://www.obrnit.info/obrnitfiles/OBRNITRobot-FLIRPackBot'})-[io:INSTANCE_OF]->(robotClass:Class {uri:'https://www.obrnit.info/obrnitfiles/OBRNITRobot'})
OPTIONAL MATCH (robotClass)-[p:PERFORMS]->(task:Class)
WHERE p.derivedFrom = 'OBRNIT owl:Restriction'
RETURN robotInd, io, robotClass, p, task;
