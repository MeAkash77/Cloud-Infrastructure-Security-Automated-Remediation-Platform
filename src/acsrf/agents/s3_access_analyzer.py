"""S3 access analyzer to determine public access and policy-based access to S3 buckets."""

from __future__ import annotations

import fnmatch
import json
from typing import Any, Dict, List, Tuple

ALL_USERS_URI = "http://acs.amazonaws.com/groups/global/AllUsers"
AUTHENTICATED_USERS_URI = "http://acs.amazonaws.com/groups/global/AuthenticatedUsers"

READ_ACTION_SAMPLES = ["s3:GetObject", "s3:GetObjectVersion", "s3:ListBucket"]
WRITE_ACTION_SAMPLES = ["s3:PutObject", "s3:DeleteObject", "s3:DeleteObjectVersion"]

def _is_public_acl(acl: Dict[str, Any]) -> Tuple[bool, bool]:
    public_read = False
    public_write = False
    if not acl or not acl.get("Grants"):
        return False, False

    for grant in acl["Grants"]:
        grantee = grant.get("Grantee", {})
        if grantee.get("Type") == "Group" and grantee.get("URI") in [ALL_USERS_URI, AUTHENTICATED_USERS_URI]:
            permission = grant.get("Permission")
            if permission in ["READ", "FULL_CONTROL"]:
                public_read = True
            if permission in ["WRITE", "FULL_CONTROL"]:
                public_write = True
    return public_read, public_write

def _get_actions_from_statement(statement: Dict[str, Any]) -> List[str]:
    action = statement.get("Action")
    if not action:
        return []
    if isinstance(action, str):
        return [action]
    return action

def _is_action_allowed(action: str, allow_patterns: List[str], deny_patterns: List[str]) -> bool:
    action_l = action.lower()
    allowed = any(fnmatch.fnmatch(action_l, pattern.lower()) for pattern in allow_patterns)
    if not allowed:
        return False
    denied = any(fnmatch.fnmatch(action_l, pattern.lower()) for pattern in deny_patterns)
    return not denied

def _analyze_bucket_policy(policy_str: str, bucket_name: str) -> Dict[str, Any]:
    allowed_public_actions: List[str] = []
    denied_public_actions: List[str] = []
    policy_bucket_edges = []

    if not policy_str:
        return {"public_read": False, "public_write": False, "policy_bucket_edges": []}

    try:
        policy = json.loads(policy_str)
    except json.JSONDecodeError:
        return {"public_read": False, "public_write": False, "policy_bucket_edges": []}

    for stmt in policy.get("Statement", []):
        principal = stmt.get("Principal")
        is_public = principal == "*" or (isinstance(principal, dict) and principal.get("AWS") == "*")

        actions = _get_actions_from_statement(stmt)

        if is_public:
            if stmt.get("Effect") == "Allow":
                allowed_public_actions.extend(actions)
            elif stmt.get("Effect") == "Deny":
                denied_public_actions.extend(actions)
        
        if stmt.get("Effect") == "Allow":
            if isinstance(principal, dict) and principal.get("AWS"):
                aws_principal = principal["AWS"]
                if isinstance(aws_principal, str):
                    aws_principal = [aws_principal]
                
                for p in aws_principal:
                    policy_bucket_edges.append((p, bucket_name, actions))

    # Deny must override allow, including wildcard combinations such as
    # allow=s3:Get* with deny=s3:GetObject and allow=s3:* with deny=s3:Delete*.
    public_read = any(
        _is_action_allowed(action, allowed_public_actions, denied_public_actions)
        for action in READ_ACTION_SAMPLES
    )
    public_write = any(
        _is_action_allowed(action, allowed_public_actions, denied_public_actions)
        for action in WRITE_ACTION_SAMPLES
    )

    return {
        "public_read": public_read,
        "public_write": public_write,
        "policy_bucket_edges": policy_bucket_edges,
    }

def analyze_s3_access(s3_buckets_raw: List[Dict[str, Any]]) -> Dict[str, List[Any]]:
    """Analyzes S3 buckets to identify public access and policy-based access."""
    
    bucket_public_edges = []
    policy_bucket_edges = []

    for bucket in s3_buckets_raw:
        if bucket.get("error"):
            bucket["isPublic"] = False
            bucket["publicRead"] = False
            bucket["publicWrite"] = False
            continue

        bucket_name = bucket.get("bucketName")
        acl_public_read, acl_public_write = _is_public_acl(bucket.get("acl"))

        policy_analysis = _analyze_bucket_policy(bucket.get("policy"), bucket_name)
        policy_public_read = policy_analysis["public_read"]
        policy_public_write = policy_analysis["public_write"]

        permissions = []
        if acl_public_read or policy_public_read:
            permissions.append("READ")
        if acl_public_write or policy_public_write:
            permissions.append("WRITE")

        bucket["publicRead"] = "READ" in permissions
        bucket["publicWrite"] = "WRITE" in permissions
        bucket["isPublic"] = len(permissions) > 0

        if permissions:
            bucket_public_edges.append({
                "bucketName": bucket_name,
                "permissions": permissions,
            })
        
        policy_bucket_edges.extend(policy_analysis["policy_bucket_edges"])

    return {
        "bucket_public_edges": bucket_public_edges,
        "policy_bucket_edges": policy_bucket_edges,
    }
