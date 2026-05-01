// Archive ALL remaining Class -> Restriction links (any namespace)
// Goal: no Restriction nodes appear when expanding any Class in Neo4j Browser.
// Preserves Restriction nodes by linking them to (:OBRNITArchive) with enough metadata to restore.

MERGE (a:OBRNITArchive {name:'OBRNIT Restrictions Archive'})
SET a.updatedAt = datetime();

// Preview: what will be archived
MATCH (c:Class)-[rel]->(r:Restriction)
RETURN type(rel) AS relType, count(*) AS cnt
ORDER BY cnt DESC;

// Archive
MATCH (c:Class)-[rel]->(r:Restriction)
WITH c, r, rel
MATCH (a:OBRNITArchive {name:'OBRNIT Restrictions Archive'})
MERGE (a)-[ar:ARCHIVED_RESTRICTION_LINK {originalFromClassUri: c.uri, originalRelType: type(rel), restrictionUri: r.uri}]->(r)
SET ar.archivedAt = datetime()
DELETE rel;

// Post-check
MATCH (c:Class)-[rel]->(r:Restriction)
RETURN count(rel) AS remainingClassToRestrictionLinks;
