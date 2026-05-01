// Restore datatype-property domain/range links archived by ARCHIVE_DATATYPE_PROPERTY_LINKS.cypher

MATCH (a:OBRNITArchive {name:'OBRNIT Restrictions Archive'})-[ar:ARCHIVED_DATATYPE_PROPERTY_LINK]->(dp:DatatypeProperty)
WITH a, ar, dp
MATCH (c:Class {uri: ar.originalToClassUri})
WITH ar, dp, c, ar.originalRelType AS relType
FOREACH (_ IN CASE WHEN relType = 'domain' THEN [1] ELSE [] END |
  MERGE (dp)-[:domain]->(c)
)
FOREACH (_ IN CASE WHEN relType = 'range' THEN [1] ELSE [] END |
  MERGE (dp)-[:range]->(c)
)
DELETE ar;

MATCH (a:OBRNITArchive {name:'OBRNIT Restrictions Archive'})-[ar:ARCHIVED_DATATYPE_PROPERTY_LINK]->(:DatatypeProperty)
RETURN count(ar) AS remainingArchivedDatatypePropertyLinks;
