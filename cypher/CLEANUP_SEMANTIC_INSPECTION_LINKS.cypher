// Remove all relationships created by MATERIALIZE_SEMANTIC_INSPECTION_LINKS.cypher
// Safe: only deletes edges tagged with derivedFrom = 'semantic_inspection_layer'

// Preview
MATCH ()-[r]->()
WHERE r.derivedFrom = 'semantic_inspection_layer'
RETURN type(r) AS relType, count(*) AS cnt
ORDER BY cnt DESC;

// Delete
MATCH ()-[r]->()
WHERE r.derivedFrom = 'semantic_inspection_layer'
DELETE r;

// Post-check
MATCH ()-[r]->()
WHERE r.derivedFrom = 'semantic_inspection_layer'
RETURN count(r) AS remaining;
