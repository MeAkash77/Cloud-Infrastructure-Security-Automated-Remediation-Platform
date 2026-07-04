import pytest
from acsrf.agents.s3_access_analyzer import (
    _is_public_acl,
    _analyze_bucket_policy,
    analyze_s3_access,
    ALL_USERS_URI,
    AUTHENTICATED_USERS_URI
)

def test_is_public_acl_no_grants():
    assert _is_public_acl({}) == (False, False)
    assert _is_public_acl({"Grants": []}) == (False, False)

def test_is_public_acl_public_read():
    acl = {
        "Grants": [
            {
                "Grantee": {"Type": "Group", "URI": ALL_USERS_URI},
                "Permission": "READ"
            }
        ]
    }
    assert _is_public_acl(acl) == (True, False)

def test_is_public_acl_public_write():
    acl = {
        "Grants": [
            {
                "Grantee": {"Type": "Group", "URI": AUTHENTICATED_USERS_URI},
                "Permission": "WRITE"
            }
        ]
    }
    assert _is_public_acl(acl) == (False, True)

def test_is_public_acl_full_control():
    acl = {
        "Grants": [
            {
                "Grantee": {"Type": "Group", "URI": ALL_USERS_URI},
                "Permission": "FULL_CONTROL"
            }
        ]
    }
    assert _is_public_acl(acl) == (True, True)

def test_analyze_bucket_policy_empty():
    res = _analyze_bucket_policy("", "test-bucket")
    assert res["public_read"] is False
    assert res["public_write"] is False

def test_analyze_bucket_policy_public_read():
    policy = {
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": "*",
                "Action": "s3:GetObject"
            }
        ]
    }
    import json
    res = _analyze_bucket_policy(json.dumps(policy), "test-bucket")
    assert res["public_read"] is True
    assert res["public_write"] is False

def test_analyze_bucket_policy_public_write_deny_read():
    policy = {
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"AWS": "*"},
                "Action": ["s3:PutObject", "s3:GetObject"]
            },
            {
                "Effect": "Deny",
                "Principal": "*",
                "Action": "s3:GetObject*"
            }
        ]
    }
    import json
    res = _analyze_bucket_policy(json.dumps(policy), "test-bucket")
    assert res["public_read"] is False
    assert res["public_write"] is True

def test_analyze_s3_access():
    buckets = [
        {
            "bucketName": "bucket-error",
            "error": "Access Denied"
        },
        {
            "bucketName": "bucket-public-acl",
            "acl": {
                "Grants": [
                    {
                        "Grantee": {"Type": "Group", "URI": ALL_USERS_URI},
                        "Permission": "READ"
                    }
                ]
            },
            "policy": ""
        },
        {
            "bucketName": "bucket-public-policy",
            "acl": {},
            "policy": '{"Statement": [{"Effect": "Allow", "Principal": "*", "Action": "s3:PutObject"}]}'
        }
    ]

    res = analyze_s3_access(buckets)
    assert buckets[0]["isPublic"] is False
    assert buckets[1]["isPublic"] is True
    assert buckets[1]["publicRead"] is True
    assert buckets[1]["publicWrite"] is False
    assert buckets[2]["isPublic"] is True
    assert buckets[2]["publicRead"] is False
    assert buckets[2]["publicWrite"] is True

    assert len(res["bucket_public_edges"]) == 2
    assert "READ" in res["bucket_public_edges"][0]["permissions"]
    assert "WRITE" in res["bucket_public_edges"][1]["permissions"]
