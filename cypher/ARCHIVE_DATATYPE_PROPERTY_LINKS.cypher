// Archive DatatypeProperty <-> Class links that clutter visualization.
// Goal: When expanding a Class, you won't see datatype properties like domain/range.
// This does NOT delete datatype properties; it only disconnects them from classes.
// Restorable via RESTORE_DATATYPE_PROPERTY_LINKS.cypher.

MERGE (a:OBRNITArchive {name:'OBRNIT Restrictions Archive'})
SET a.updatedAt = datetime();

// Preview: datatype-property links touching classes
MATCH (dp:DatatypeProperty)-[r]->(c:Class)
RETURN type(r) AS relType, count(*) AS cnt
ORDER BY cnt DESC;

// Archive domain/range links (the ones that show up on class expansion)
MATCH (dp:DatatypeProperty)-[r]->(c:Class)
WHERE type(r) IN ['domain','range']
WITH dp, c, r
MATCH (a:OBRNITArchive {name:'OBRNIT Restrictions Archive'})
MERGE (a)-[ar:ARCHIVED_DATATYPE_PROPERTY_LINK {propertyUri: dp.uri, originalToClassUri: c.uri, originalRelType: type(r)}]->(dp)
SET ar.archivedAt = datetime()
DELETE r;

// Post-check
MATCH (dp:DatatypeProperty)-[r]->(c:Class)
WHERE type(r) IN ['domain','range']
RETURN count(r) AS remainingDomainRangeLinks;
