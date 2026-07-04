"""Idempotent ingestion for real AWS enumeration output (MERGE only)."""

from __future__ import annotations

from typing import Any, Dict, Iterable, Tuple

from neo4j import Driver


def _merge_account(tx, account: Dict[str, Any]) -> None:
    tx.run(
        """
        MERGE (a:Account {accountId: $accountId})
        SET a.name = $name, a.env = $env
        """,
        **account,
    )


def _merge_roles_batch(tx, roles: List[Dict[str, Any]], account_id: str) -> None:
    tx.run(
        """
        UNWIND $roles as role
        MERGE (r:IAMRole {arn: role.arn})
        SET r.roleName = role.roleName,
            r.isPrivileged = role.isPrivileged,
            r.policyRefs = role.policyRefs,
            r.trustDoc = role.trustDoc
        WITH r
        MATCH (a:Account {accountId: $accountId})
        MERGE (r)-[:IN_ACCOUNT]->(a)
        """,
        roles=roles,
        accountId=account_id,
    )


def _merge_users_batch(tx, users: List[Dict[str, Any]], account_id: str) -> None:
    tx.run(
        """
        UNWIND $users as user
        MERGE (u:IAMUser {arn: user.arn})
        SET u.userName = user.userName, u.isPrivileged = user.isPrivileged, u.mfaEnabled = user.mfaEnabled
        WITH u
        MATCH (a:Account {accountId: $accountId})
        MERGE (u)-[:IN_ACCOUNT]->(a)
        """,
        users=users,
        accountId=account_id,
    )


def _merge_policies_batch(tx, policies: List[Dict[str, Any]], account_id: str) -> None:
    tx.run(
        """
        UNWIND $policies as policy
        MERGE (p:IAMPolicy {arn: policy.arn})
        SET p.policyName = policy.policyName, p.document = policy.document
        WITH p
        MATCH (a:Account {accountId: $accountId})
        MERGE (p)-[:IN_ACCOUNT]->(a)
        """,
        policies=policies,
        accountId=account_id,
    )


def _merge_instances_batch(tx, instances: List[Dict[str, Any]], account_id: str) -> None:
    tx.run(
        """
        UNWIND $instances as instance
        MERGE (e:EC2Instance {instanceId: instance.instanceId})
        SET e.name = instance.name, e.publicIp = instance.publicIp, e.criticality = instance.criticality, e.ssmEnabled = instance.ssmEnabled
        WITH e
        MATCH (a:Account {accountId: $accountId})
        MERGE (e)-[:IN_ACCOUNT]->(a)
        """,
        instances=instances,
        accountId=account_id,
    )


def _merge_security_groups_batch(tx, security_groups: List[Dict[str, Any]], account_id: str) -> None:
    tx.run(
        """
        UNWIND $security_groups as sg
        MERGE (s:SecurityGroup {groupId: sg.groupId})
        SET s.groupName = sg.groupName, s.description = sg.description, s.vpcId = sg.vpcId
        WITH s
        MATCH (a:Account {accountId: $accountId})
        MERGE (s)-[:IN_ACCOUNT]->(a)
        """,
        security_groups=security_groups,
        accountId=account_id,
    )


def _merge_s3_buckets_batch(tx, buckets: List[Dict[str, Any]], account_id: str) -> None:
    import json as _json

    # Neo4j properties cannot store nested maps. Flatten publicAccessBlock
    # into individual boolean properties and serialize the full dict as JSON.
    sanitized = []
    for b in buckets:
        entry = dict(b)
        pab = entry.pop("publicAccessBlock", None) or {}
        entry["blockPublicAccessJson"] = _json.dumps(pab) if pab else "{}"
        entry["blockPublicAcls"] = pab.get("BlockPublicAcls", False)
        entry["ignorePublicAcls"] = pab.get("IgnorePublicAcls", False)
        entry["blockPublicPolicy"] = pab.get("BlockPublicPolicy", False)
        entry["restrictPublicBuckets"] = pab.get("RestrictPublicBuckets", False)
        # Drop any other nested dicts/lists that Neo4j can't store as properties
        for key in list(entry.keys()):
            if isinstance(entry[key], (dict, list)):
                entry[key] = _json.dumps(entry[key])
        sanitized.append(entry)

    tx.run(
        """
        UNWIND $buckets as bucket
        MERGE (b:S3Bucket {arn: bucket.arn})
        SET b.bucketName = bucket.bucketName,
            b.region = bucket.region,
            b.encryptionEnabled = bucket.encryptionEnabled,
            b.versioningEnabled = bucket.versioningEnabled,
            b.isPublic = bucket.isPublic,
            b.publicRead = bucket.publicRead,
            b.publicWrite = bucket.publicWrite,
            b.blockPublicAccessJson = bucket.blockPublicAccessJson,
            b.blockPublicAcls = bucket.blockPublicAcls,
            b.ignorePublicAcls = bucket.ignorePublicAcls,
            b.blockPublicPolicy = bucket.blockPublicPolicy,
            b.restrictPublicBuckets = bucket.restrictPublicBuckets
        WITH b
        MATCH (a:Account {accountId: $accountId})
        MERGE (b)-[:IN_ACCOUNT]->(a)
        """,
        buckets=sanitized,
        accountId=account_id,
    )
def _merge_internet(tx, cidr: str) -> None:
    tx.run(
        """
        MERGE (i:Internet {cidr: $cidr})
        """,
        cidr=cidr,
    )


def _merge_role_policy_edges_batch(tx, edges: List[Tuple[str, str]]) -> None:
    tx.run(
        """
        UNWIND $edges as edge
        MATCH (r:IAMRole {arn: edge[0]})
        MATCH (p:IAMPolicy {arn: edge[1]})
        MERGE (r)-[:HAS_POLICY]->(p)
        """,
        edges=edges,
    )


def _merge_user_policy_edges_batch(tx, edges: List[Tuple[str, str]]) -> None:
    tx.run(
        """
        UNWIND $edges as edge
        MATCH (u:IAMUser {arn: edge[0]})
        MATCH (p:IAMPolicy {arn: edge[1]})
        MERGE (u)-[:HAS_POLICY]->(p)
        """,
        edges=edges,
    )


def _merge_instance_sg_edges_batch(tx, edges: List[Tuple[str, str]]) -> None:
    tx.run(
        """
        UNWIND $edges as edge
        MATCH (e:EC2Instance {instanceId: edge[0]})
        MATCH (sg:SecurityGroup {groupId: edge[1]})
        MERGE (sg)-[:ATTACHED_TO]->(e)
        """,
        edges=edges,
    )


def _merge_internet_sg_edges_batch(tx, edges: List[Dict[str, Any]]) -> None:
    tx.run(
        """
        UNWIND $edges as edge
        MERGE (i:Internet {cidr: edge.cidr})
        WITH i, edge
        MATCH (sg:SecurityGroup {groupId: edge.groupId})
        MERGE (i)-[r:CAN_REACH]->(sg)
        SET r.fromPort = edge.fromPort, r.toPort = edge.toPort, r.proto = edge.proto
        """,
        edges=edges,
    )


def _merge_s3_public_edges_batch(tx, edges: List[Dict[str, Any]]) -> None:
    tx.run(
        """
        UNWIND $edges as edge
        MERGE (i:Internet {cidr: '0.0.0.0/0'})
        WITH i, edge
        MATCH (b:S3Bucket {bucketName: edge.bucketName})
        MERGE (i)-[r:CAN_ACCESS_BUCKET]->(b)
        SET r.permissions = edge.permissions
        WITH i, b, edge
        FOREACH (p IN [x IN edge.permissions WHERE x = 'READ'] | MERGE (i)-[:CAN_READ_BUCKET]->(b))
        FOREACH (p IN [x IN edge.permissions WHERE x = 'WRITE'] | MERGE (i)-[:CAN_WRITE_BUCKET]->(b))
        FOREACH (p IN [x IN edge.permissions WHERE x = 'FULL_CONTROL'] | MERGE (i)-[:CAN_ADMIN_BUCKET]->(b))
        """,
        edges=edges,
    )


def _merge_policy_bucket_edges_batch(tx, edges: List[Tuple[str, str, List[str]]]) -> None:
    tx.run(
        """
        UNWIND $edges as edge
        MERGE (p:IAMPrincipal {arn: edge[0]})
        WITH p, edge
        MATCH (b:S3Bucket {bucketName: edge[1]})
        MERGE (p)-[r:CAN_ACCESS_BUCKET {actions: edge[2]}]->(b)
        WITH p, b, edge
        // Deterministic action mapping for specialized edges
        FOREACH (a IN [x IN edge[2] WHERE x IN ['s3:GetObject', 's3:ListBucket', 's3:GetObjectVersion'] OR x CONTAINS 'Get' OR x CONTAINS 'List'] | MERGE (p)-[:CAN_READ_BUCKET]->(b))
        FOREACH (a IN [x IN edge[2] WHERE x IN ['s3:PutObject', 's3:DeleteObject'] OR x CONTAINS 'Put' OR x CONTAINS 'Delete' OR x CONTAINS 'Create'] | MERGE (p)-[:CAN_WRITE_BUCKET]->(b))
        FOREACH (a IN [x IN edge[2] WHERE x = '*' OR x = 's3:*'] | MERGE (p)-[:CAN_ADMIN_BUCKET]->(b))
        """,
        edges=edges,
    )


def _dedupe_pairs(items: Iterable[Tuple[str, str]]) -> set[Tuple[str, str]]:
    return {(a, b) for a, b in items if a and b}


def ingest_real_enum(driver: Driver, enum_data: Dict[str, Any]) -> None:
    account = enum_data["account"]
    account_id = account["accountId"]
    users = enum_data.get("users", [])
    roles = enum_data.get("roles", [])
    policies = enum_data.get("policies", [])
    instances = enum_data.get("instances", [])
    security_groups = enum_data.get("security_groups", [])
    buckets = enum_data.get("buckets", [])
    role_policy_edges = list(_dedupe_pairs(enum_data.get("role_policy_edges", [])))
    user_policy_edges = list(_dedupe_pairs(enum_data.get("user_policy_edges", [])))
    instance_sg_edges = list(_dedupe_pairs(enum_data.get("instance_sg_edges", [])))
    internet_edges = enum_data.get("internet_edges", [])
    bucket_public_edges = enum_data.get("bucket_public_edges", [])
    policy_bucket_edges = enum_data.get("policy_bucket_edges", [])

    with driver.session() as session:
        session.execute_write(_merge_account, account)

        if roles:
            session.execute_write(_merge_roles_batch, roles, account_id)
        if users:
            session.execute_write(_merge_users_batch, users, account_id)
        if policies:
            session.execute_write(_merge_policies_batch, policies, account_id)
        if instances:
            session.execute_write(_merge_instances_batch, instances, account_id)
        if security_groups:
            session.execute_write(_merge_security_groups_batch, security_groups, account_id)
        if buckets:
            session.execute_write(_merge_s3_buckets_batch, buckets, account_id)
        
        if bucket_public_edges:
            session.execute_write(_merge_s3_public_edges_batch, bucket_public_edges)

        if policy_bucket_edges:
            session.execute_write(_merge_policy_bucket_edges_batch, policy_bucket_edges)

        if role_policy_edges:
            session.execute_write(_merge_role_policy_edges_batch, role_policy_edges)
        if user_policy_edges:
            session.execute_write(_merge_user_policy_edges_batch, user_policy_edges)
        if instance_sg_edges:
            session.execute_write(_merge_instance_sg_edges_batch, instance_sg_edges)

        if internet_edges:
            # Ensure Internet node exists for SG edges
            cidrs = {edge['cidr'] for edge in internet_edges if edge.get('cidr')}
            for cidr in cidrs:
                session.execute_write(_merge_internet, cidr)
            session.execute_write(_merge_internet_sg_edges_batch, internet_edges)
