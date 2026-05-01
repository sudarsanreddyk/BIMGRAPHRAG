// OPTIONAL: Materialize direct class-to-class edges derived from existing OWL restrictions.
// Purpose: make Neo4j Browser visualization look like “direct relationships” (figure-style).
// IMPORTANT:
// - This ADDS new relationships to the database (derived view). It does NOT change the OWL.
// - It is reversible using CLEANUP_DERIVED_EDGES_FROM_OBRNIT_RESTRICTIONS.cypher.
// - Relationship types are uppercase (PERFORMS/USES/HAS/...) to avoid colliding with existing RDF-imported relationship names.

// ------------------------------------------------------------
// 0) Preview what will be derived
// ------------------------------------------------------------
MATCH (c:Class)-[:subClassOf]->(res:Restriction)-[:onProperty]->(p:ObjectProperty)
MATCH (res)-[:someValuesFrom]->(range:Class)
WHERE c.uri CONTAINS 'https://www.obrnit.info/obrnitfiles/OBRNIT'
RETURN replace(c.uri,'https://www.obrnit.info/obrnitfiles/OBRNIT','') AS subject,
       replace(p.uri,'https://www.obrnit.info/obrnitfiles/OBRNIT','') AS property,
       CASE
         WHEN range.uri CONTAINS 'https://www.obrnit.info/obrnitfiles/OBRNIT' THEN replace(range.uri,'https://www.obrnit.info/obrnitfiles/OBRNIT','')
         ELSE range.uri
       END AS range
ORDER BY subject, property, range
LIMIT 200;

// ------------------------------------------------------------
// 1) Create derived edges (MERGE so it’s idempotent)
// ------------------------------------------------------------
MATCH (c:Class)-[:subClassOf]->(res:Restriction)-[:onProperty]->(p:ObjectProperty)
MATCH (res)-[:someValuesFrom]->(range:Class)
WHERE c.uri CONTAINS 'https://www.obrnit.info/obrnitfiles/OBRNIT'
WITH c, res, p, range,
     CASE p.uri
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITperforms' THEN 'PERFORMS'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITuses' THEN 'USES'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNIThas' THEN 'HAS'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITaffectedBy' THEN 'AFFECTED_BY'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITaffects' THEN 'AFFECTS'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITcaptures' THEN 'CAPTURES'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITcauses' THEN 'CAUSES'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITcontains' THEN 'CONTAINS'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITdefines' THEN 'DEFINES'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITdependsOn' THEN 'DEPENDS_ON'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITdetects' THEN 'DETECTS'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITevaluates' THEN 'EVALUATES'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNIThasAge' THEN 'HAS_AGE'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNIThasState' THEN 'HAS_STATE'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNIThasTarget' THEN 'HAS_TARGET'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNIThasTime' THEN 'HAS_TIME'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITincludes' THEN 'INCLUDES'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITincluds' THEN 'INCLUDS'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITinput' THEN 'INPUT'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITinteractWith' THEN 'INTERACT_WITH'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITis' THEN 'IS'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITmeasures' THEN 'MEASURES'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNIToperand' THEN 'OPERAND'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNIToperator' THEN 'OPERATOR'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNIToutput' THEN 'OUTPUT'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITrealizes' THEN 'REALIZES'
       WHEN 'https://www.obrnit.info/obrnitfiles/OBRNITsatisfies' THEN 'SATISFIES'
       ELSE 'RELATED_TO'
     END AS relType
FOREACH (_ IN CASE WHEN relType = 'PERFORMS' THEN [1] ELSE [] END |
  MERGE (c)-[r:PERFORMS]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'USES' THEN [1] ELSE [] END |
  MERGE (c)-[r:USES]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'HAS' THEN [1] ELSE [] END |
  MERGE (c)-[r:HAS]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'AFFECTED_BY' THEN [1] ELSE [] END |
  MERGE (c)-[r:AFFECTED_BY]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'AFFECTS' THEN [1] ELSE [] END |
  MERGE (c)-[r:AFFECTS]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'CAPTURES' THEN [1] ELSE [] END |
  MERGE (c)-[r:CAPTURES]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'CAUSES' THEN [1] ELSE [] END |
  MERGE (c)-[r:CAUSES]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'CONTAINS' THEN [1] ELSE [] END |
  MERGE (c)-[r:CONTAINS]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'DEFINES' THEN [1] ELSE [] END |
  MERGE (c)-[r:DEFINES]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'DEPENDS_ON' THEN [1] ELSE [] END |
  MERGE (c)-[r:DEPENDS_ON]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'DETECTS' THEN [1] ELSE [] END |
  MERGE (c)-[r:DETECTS]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'EVALUATES' THEN [1] ELSE [] END |
  MERGE (c)-[r:EVALUATES]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'HAS_AGE' THEN [1] ELSE [] END |
  MERGE (c)-[r:HAS_AGE]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'HAS_STATE' THEN [1] ELSE [] END |
  MERGE (c)-[r:HAS_STATE]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'HAS_TARGET' THEN [1] ELSE [] END |
  MERGE (c)-[r:HAS_TARGET]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'HAS_TIME' THEN [1] ELSE [] END |
  MERGE (c)-[r:HAS_TIME]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'INCLUDES' THEN [1] ELSE [] END |
  MERGE (c)-[r:INCLUDES]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'INCLUDS' THEN [1] ELSE [] END |
  MERGE (c)-[r:INCLUDS]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'INPUT' THEN [1] ELSE [] END |
  MERGE (c)-[r:INPUT]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'INTERACT_WITH' THEN [1] ELSE [] END |
  MERGE (c)-[r:INTERACT_WITH]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'IS' THEN [1] ELSE [] END |
  MERGE (c)-[r:IS]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'MEASURES' THEN [1] ELSE [] END |
  MERGE (c)-[r:MEASURES]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'OPERAND' THEN [1] ELSE [] END |
  MERGE (c)-[r:OPERAND]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'OPERATOR' THEN [1] ELSE [] END |
  MERGE (c)-[r:OPERATOR]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'OUTPUT' THEN [1] ELSE [] END |
  MERGE (c)-[r:OUTPUT]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'REALIZES' THEN [1] ELSE [] END |
  MERGE (c)-[r:REALIZES]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'SATISFIES' THEN [1] ELSE [] END |
  MERGE (c)-[r:SATISFIES]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
)
FOREACH (_ IN CASE WHEN relType = 'RELATED_TO' THEN [1] ELSE [] END |
  MERGE (c)-[r:RELATED_TO]->(range)
  SET r.derivedFrom = 'OBRNIT owl:Restriction',
      r.sourceRestriction = res.uri,
      r.sourceProperty = p.uri
);

// ------------------------------------------------------------
// 2) Visual check (now you should see direct edges)
// ------------------------------------------------------------
MATCH (robot:Class {uri:'https://www.obrnit.info/obrnitfiles/OBRNITRobot'})-[r]->(x:Class)
WHERE r.derivedFrom = 'OBRNIT owl:Restriction'
RETURN robot, r, x;
