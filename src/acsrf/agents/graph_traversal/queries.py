"""Parameterized Cypher traversal queries for deterministic graph scanning.

All queries use:
- Typed relationships (never generic [*..N])
- Hard LIMIT clauses to prevent result explosion
- Patterns safe for Neo4j Community Edition (no GDS required)
"""

from __future__ import annotations

TRAVERSAL_QUERIES = [
    # ── 1. Internet → EC2 reachability ───────────────────────────
    {
        "id": "inet_to_ec2",
        "name": "Internet to EC2 Reachability",
        "category": "internet_exposure",
        "severity": "CRITICAL",
        "description": (
            "Find shortest paths from the public Internet to EC2 instances "
            "via exposed Security Groups."
        ),
        "cypher": (
            "MATCH p = shortestPath("
            "  (src:Internet)-[:CAN_REACH|ATTACHED_TO*..3]->(dst:EC2Instance)"
            ") "
            "RETURN p LIMIT 50"
        ),
    },
    # ── 2. Internet → Privileged Role ────────────────────────────
    {
        "id": "inet_to_priv_role",
        "name": "Internet to Privileged Role",
        "category": "internet_exposure",
        "severity": "CRITICAL",
        "description": (
            "Find shortest paths from the public Internet through EC2 "
            "instances that can assume privileged IAM roles."
        ),
        "cypher": (
            "MATCH p = shortestPath("
            "  (src:Internet)-[:CAN_REACH|ATTACHED_TO|ASSUMES_ROLE*..4]->"
            "  (dst:IAMRole {isPrivileged: true})"
            ") "
            "RETURN p LIMIT 50"
        ),
    },
    # ── 3. User → Admin Role escalation paths ────────────────────
    {
        "id": "user_to_admin",
        "name": "User to Admin Role Paths",
        "category": "privilege_escalation",
        "severity": "HIGH",
        "description": (
            "Find all shortest paths from IAM Users to privileged IAM "
            "Roles via policy attachments and role assumptions."
        ),
        "cypher": (
            "MATCH p = allShortestPaths("
            "  (src:IAMUser)-[:HAS_POLICY|CAN_ASSUME*..4]->"
            "  (dst:IAMRole {isPrivileged: true})"
            ") "
            "RETURN p LIMIT 50"
        ),
    },
    # ── 4. Orphaned policies (policies attached to nothing) ──────
    {
        "id": "orphaned_policies",
        "name": "Orphaned IAM Policies",
        "category": "misconfiguration",
        "severity": "HIGH",
        "description": (
            "Find IAM policies that are not attached to any user or role. "
            "These may indicate stale/forgotten admin policies."
        ),
        "cypher": (
            "MATCH (p:IAMPolicy) "
            "WHERE NOT (:IAMUser)-[:HAS_POLICY]->(p) "
            "  AND NOT (:IAMRole)-[:HAS_POLICY]->(p) "
            "RETURN p.arn AS arn, p.policyName AS name, p.document AS doc "
            "LIMIT 20"
        ),
    },
    # ── 5. EC2 → Privileged Role assumption ──────────────────────
    {
        "id": "ec2_to_priv_role",
        "name": "EC2 to Privileged Role",
        "category": "lateral_movement",
        "severity": "HIGH",
        "description": (
            "Find EC2 instances that can reach privileged IAM Roles "
            "through role assumption chains."
        ),
        "cypher": (
            "MATCH p = shortestPath("
            "  (src:EC2Instance)-[:ASSUMES_ROLE|HAS_POLICY*..3]->"
            "  (dst:IAMRole {isPrivileged: true})"
            ") "
            "RETURN p LIMIT 50"
        ),
    },
    # ── 6. Cross-entity shared admin policies ────────────────────
    {
        "id": "shared_admin_policies",
        "name": "Shared High-Privilege Policies",
        "category": "misconfiguration",
        "severity": "HIGH",
        "description": (
            "Find IAM policies shared across multiple entities. "
            "A single permissive policy attached to many principals "
            "creates a wide blast radius."
        ),
        "cypher": (
            "MATCH (e)-[:HAS_POLICY]->(p:IAMPolicy) "
            "WITH p, collect(e) AS entities, count(e) AS attachCount "
            "WHERE attachCount > 1 "
            "RETURN p.arn AS policy_arn, p.policyName AS name, "
            "       attachCount, "
            "       [e IN entities | coalesce(e.roleName, e.userName, e.arn)] AS attached_to "
            "ORDER BY attachCount DESC "
            "LIMIT 20"
        ),
    },
    # ── 7. MFA-disabled users with policy attachments ────────────
    {
        "id": "mfa_disabled_privileged",
        "name": "MFA-Disabled Users with Policies",
        "category": "misconfiguration",
        "severity": "HIGH",
        "description": (
            "Find IAM Users that have MFA disabled but still have "
            "attached policies — these are easy compromise targets."
        ),
        "cypher": (
            "MATCH (u:IAMUser {mfaEnabled: false})-[:HAS_POLICY]->(p:IAMPolicy) "
            "RETURN u.arn AS user_arn, u.userName AS user, "
            "       collect(p.policyName) AS policies "
            "LIMIT 20"
        ),
    },
    # ── 8. Blast radius from internet-exposed EC2 ────────────────
    {
        "id": "blast_radius_exposed_ec2",
        "name": "Blast Radius from Exposed EC2",
        "category": "lateral_movement",
        "severity": "CRITICAL",
        "description": (
            "Starting from internet-exposed EC2 instances, find all "
            "reachable resources through role assumptions and policies."
        ),
        "cypher": (
            "MATCH (:Internet)-[:CAN_REACH]->(:SecurityGroup)-[:ATTACHED_TO]->"
            "      (ec2:EC2Instance) "
            "WITH ec2 LIMIT 10 "
            "OPTIONAL MATCH path = (ec2)-[:ASSUMES_ROLE|HAS_POLICY*..3]->(target) "
            "WHERE target:IAMRole OR target:IAMPolicy "
            "RETURN ec2.instanceId AS source_ec2, ec2.name AS ec2_name, "
            "       labels(target)[0] AS target_type, "
            "       coalesce(target.roleName, target.policyName, target.arn) AS target_name "
            "LIMIT 50"
        ),
    },
    # ── 9. Publicly accessible S3 buckets ──────────────────────
    {
        "id": "public_s3_buckets",
        "name": "Publicly Accessible S3 Buckets",
        "category": "internet_exposure",
        "severity": "CRITICAL",
        "description": (
            "Find S3 buckets that are publicly accessible from the Internet."
        ),
        "cypher": (
            "MATCH p = (src:Internet)-[r:CAN_ACCESS_BUCKET]->(dst:S3Bucket) "
            "RETURN p, r.permissions as permissions LIMIT 50"
        ),
    },
]
