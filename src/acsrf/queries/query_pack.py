"""Predefined Cypher queries for the canonical SG-based graph model."""

QUERY_PACK = {
    "internet_to_security_group": {
        "description": "Internet-exposed security groups",
        "cypher": (
            "MATCH p=(:Internet)-[:CAN_REACH]->(:SecurityGroup) "
            "RETURN p LIMIT 100"
        ),
    },
    "internet_to_instance_via_sg": {
        "description": "Public path from Internet to EC2 via Security Group",
        "cypher": (
            "MATCH p=(:Internet)-[:CAN_REACH]->(:SecurityGroup)-[:ATTACHED_TO]->(:EC2Instance) "
            "RETURN p LIMIT 100"
        ),
    },
    "internet_to_instance_sensitive_ports": {
        "description": "Public exposure on SSH/RDP-like ports",
        "cypher": (
            "MATCH p=(:Internet)-[r:CAN_REACH]->(:SecurityGroup)-[:ATTACHED_TO]->(:EC2Instance) "
            "WHERE (r.fromPort <= 22 AND r.toPort >= 22) OR (r.fromPort <= 3389 AND r.toPort >= 3389) "
            "RETURN p LIMIT 100"
        ),
    },
    "role_to_policy": {
        "description": "IAM roles and their attached policies",
        "cypher": (
            "MATCH p=(r:IAMRole)-[:HAS_POLICY]->(:IAMPolicy) "
            "RETURN p LIMIT 100"
        ),
    },
    "privileged_role_to_policy": {
        "description": "Privileged roles and their policies",
        "cypher": (
            "MATCH p=(r:IAMRole {isPrivileged:true})-[:HAS_POLICY]->(:IAMPolicy) "
            "RETURN p LIMIT 100"
        ),
    },
    "user_to_policy": {
        "description": "IAM users and their directly-attached policies",
        "cypher": (
            "MATCH p=(u:IAMUser)-[:HAS_POLICY]->(:IAMPolicy) "
            "RETURN p LIMIT 100"
        ),
    },
    "privileged_user_to_policy": {
        "description": "Privileged users and their directly-attached policies",
        "cypher": (
            "MATCH p=(u:IAMUser {isPrivileged:true})-[:HAS_POLICY]->(:IAMPolicy) "
            "RETURN p LIMIT 100"
        ),
    },
    "shortest_path_inet_to_admin": {
        "description": "Shortest path from Internet to any privileged IAM role",
        "cypher": (
            "MATCH p=shortestPath("
            "  (:Internet)-[:CAN_REACH|ATTACHED_TO|ASSUMES_ROLE*..4]->"
            "  (:IAMRole {isPrivileged:true})"
            ") "
            "RETURN p LIMIT 50"
        ),
    },
    "all_user_to_admin_paths": {
        "description": "All shortest escalation paths from Users to Admin roles",
        "cypher": (
            "MATCH p=allShortestPaths("
            "  (:IAMUser)-[:HAS_POLICY|CAN_ASSUME*..4]->"
            "  (:IAMRole {isPrivileged:true})"
            ") "
            "RETURN p LIMIT 50"
        ),
    },
    "blast_radius_exposed_ec2": {
        "description": "Resources reachable from internet-exposed EC2 instances",
        "cypher": (
            "MATCH (:Internet)-[:CAN_REACH]->(:SecurityGroup)-[:ATTACHED_TO]->"
            "  (ec2:EC2Instance) "
            "WITH ec2 LIMIT 10 "
            "OPTIONAL MATCH path = (ec2)-[:ASSUMES_ROLE|HAS_POLICY*..3]->(target) "
            "WHERE target:IAMRole OR target:IAMPolicy "
            "RETURN ec2.instanceId AS source_ec2, ec2.name AS ec2_name, "
            "  labels(target)[0] AS target_type, "
            "  coalesce(target.roleName, target.policyName, target.arn) AS target_name "
            "LIMIT 50"
        ),
    },
    "public_s3_buckets": {
        "description": "Publicly accessible S3 buckets",
        "cypher": (
            "MATCH p=(:Internet)-[r:CAN_ACCESS_BUCKET]->(:S3Bucket) "
            "RETURN p, r.permissions as permissions LIMIT 100"
        ),
    },
}
