import pytest
import json
from unittest.mock import MagicMock, patch
from acsrf.agents.enum_agent import (
    _extract_account_id_from_arn,
    _is_likely_privileged,
    _normalize,
    run_real_enum_and_save
)

def test_extract_account_id_from_arn():
    assert _extract_account_id_from_arn("arn:aws:iam::123456789012:role/admin") == "123456789012"
    assert _extract_account_id_from_arn(None) is None
    assert _extract_account_id_from_arn("invalid-arn") is None

def test_is_likely_privileged():
    assert _is_likely_privileged("admin-role", []) is True
    assert _is_likely_privileged("dev-role", ["AdministratorAccess"]) is True
    assert _is_likely_privileged("power-user", []) is True
    assert _is_likely_privileged("dev-role", ["ReadOnlyAccess"]) is False

def test_normalize():
    iam_details = {
        "UserDetailList": [
            {
                "Arn": "arn:aws:iam::123:user/test-user",
                "UserName": "test-user",
                "AttachedManagedPolicies": [{"PolicyArn": "arn:aws:iam::aws:policy/ReadOnlyAccess", "PolicyName": "ReadOnlyAccess"}]
            }
        ],
        "RoleDetailList": [
            {
                "Arn": "arn:aws:iam::123:role/admin-role",
                "RoleName": "admin-role",
                "AttachedManagedPolicies": []
            }
        ],
        "Policies": [
            {
                "Arn": "arn:aws:iam::123:policy/custom-policy",
                "PolicyName": "custom-policy",
                "PolicyVersionList": [{"IsDefaultVersion": True, "Document": {"Statement": []}}]
            }
        ]
    }

    instances = [
        {
            "InstanceId": "i-123",
            "Tags": [{"Key": "Name", "Value": "test-instance"}],
            "SecurityGroups": [{"GroupId": "sg-123"}]
        }
    ]

    sgs = [
        {
            "GroupId": "sg-123",
            "IpPermissions": [
                {
                    "FromPort": 22,
                    "ToPort": 22,
                    "IpProtocol": "tcp",
                    "IpRanges": [{"CidrIp": "0.0.0.0/0"}]
                }
            ]
        }
    ]

    s3_buckets = [
        {
            "bucketName": "test-bucket",
            "arn": "arn:aws:s3:::test-bucket",
            "isPublic": True,
            "publicRead": True,
            "publicWrite": False,
            "error": None
        }
    ]

    normalized = _normalize(iam_details, instances, sgs, s3_buckets)
    
    assert normalized["account"]["accountId"] == "123"
    assert len(normalized["users"]) == 1
    assert len(normalized["roles"]) == 1
    assert len(normalized["policies"]) == 2  # custom-policy + ReadOnlyAccess (added dynamically)
    assert len(normalized["instances"]) == 1
    assert len(normalized["security_groups"]) == 1
    assert len(normalized["internet_edges"]) == 1
    assert normalized["internet_edges"][0]["fromPort"] == 22

@patch("acsrf.agents.enum_agent.boto3.Session")
@patch("acsrf.agents.enum_agent._paginate_iam_auth_details")
def test_run_real_enum_and_save_no_creds(mock_paginate, mock_session):
    import botocore.exceptions
    mock_paginate.side_effect = botocore.exceptions.NoCredentialsError()

    with pytest.raises(Exception, match="AWS Credentials not found"):
        run_real_enum_and_save("tmp_artifacts")
