// Remove ONLY the derived class-to-class edges created by DERIVE_DIRECT_EDGES_FROM_OBRNIT_RESTRICTIONS.cypher
// Safe: does not touch imported RDF relationships like :subClassOf / :onProperty / :someValuesFrom

// Preview
MATCH (:Class)-[r]->(:Class)
WHERE r.derivedFrom = 'OBRNIT owl:Restriction'
RETURN type(r) AS relType, count(*) AS cnt
ORDER BY cnt DESC;

// Delete
MATCH (:Class)-[r]->(:Class)
WHERE r.derivedFrom = 'OBRNIT owl:Restriction'
DELETE r;

// Post-check
MATCH (:Class)-[r]->(:Class)
WHERE r.derivedFrom = 'OBRNIT owl:Restriction'
RETURN count(r) AS remaining;
