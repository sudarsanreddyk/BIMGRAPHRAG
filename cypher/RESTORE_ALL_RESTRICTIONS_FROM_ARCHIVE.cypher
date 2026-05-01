// Restore Class -> Restriction links archived by ARCHIVE_ALL_RESTRICTIONS.cypher

MATCH (a:OBRNITArchive {name:'OBRNIT Restrictions Archive'})-[ar:ARCHIVED_RESTRICTION_LINK]->(r:Restriction)
WITH a, ar, r
MATCH (c:Class {uri: ar.originalFromClassUri})
WITH a, ar, r, c, ar.originalRelType AS relType
FOREACH (_ IN CASE WHEN relType = 'subClassOf' THEN [1] ELSE [] END |
  MERGE (c)-[:subClassOf]->(r)
)
FOREACH (_ IN CASE WHEN relType = 'equivalentClass' THEN [1] ELSE [] END |
  MERGE (c)-[:equivalentClass]->(r)
)
FOREACH (_ IN CASE WHEN relType = 'disjointWith' THEN [1] ELSE [] END |
  MERGE (c)-[:disjointWith]->(r)
)
FOREACH (_ IN CASE WHEN relType IS NOT NULL AND NOT relType IN ['subClassOf','equivalentClass','disjointWith'] THEN [1] ELSE [] END |
  // Fallback: if you discover another relType, add a FOREACH block for it.
  MERGE (c)-[:subClassOf]->(r)
)
DELETE ar;

MATCH (a:OBRNITArchive {name:'OBRNIT Restrictions Archive'})-[ar:ARCHIVED_RESTRICTION_LINK]->(:Restriction)
RETURN count(ar) AS remainingArchivedRestrictionLinks;
