/*
Materialize a convenience edge for traversal.

In the OBRNIT TTL, bot:Space is defined with OWL restrictions that reference OBRNIT
classes like Node/Room/Corridor. Depending on how the OWL import is configured,
those restrictions may not be present as direct (class-to-class) relationships.

This script creates:
  (bot:Space)-[:HAS]->(OBRNITNode)

This enables paths like:
  (IFC Space instance)-[:INSTANCE_OF]->(bot:Space)-[:HAS]->(OBRNITNode)
*/

MATCH (botSpace:Resource {uri: 'https://w3id.org/bot#Space'})
MATCH (node:Resource {uri: 'https://www.obrnit.info/obrnitfiles/OBRNITNode'})
MERGE (botSpace)-[r:HAS]->(node)
ON CREATE SET
  r.derivedFrom = 'OBRNITTTL bot:Space restriction (materialized)',
  r.sourceProperty = 'https://www.obrnit.info/obrnitfiles/OBRNIThas',
  r.createdBy = 'MATERIALIZE_BOTSPACE_HAS_OBRNIT_NODE.cypher'
RETURN botSpace.uri AS fromUri, node.uri AS toUri, type(r) AS relType;