# Neo4j Graph Schema

Visual representation of the Neo4j graph database schema used by ACSRF. All ingestion uses `MERGE` (never `CREATE`) for idempotent, re-runnable data pipelines.

```mermaid
graph LR
    INET["🌐 Internet <br> (cidr: 0.0.0.0/0)"]
    ACCT["🏢 Account <br> (accountId, name, env)"]
    USER["👤 IAMUser <br> (arn, userName, <br> mfaEnabled, isPrivileged)"]
    ROLE["🎭 IAMRole <br> (arn, roleName, <br> isPrivileged, policyRefs)"]
    POLICY["📜 IAMPolicy <br> (arn, policyName)"]
    EC2["💻 EC2Instance <br> (instanceId, name, <br> publicIp, criticality)"]
    SG["🛡️ SecurityGroup <br> (groupId, groupName, <br> vpcId)"]
    S3["🪣 S3Bucket <br> (arn, bucketName, region, <br> encryptionEnabled, versioningEnabled, isPublic)"]
    IAMPrincipal["👤 IAMPrincipal <br> (arn)"]

    USER -->|IN_ACCOUNT| ACCT
    ROLE -->|IN_ACCOUNT| ACCT
    POLICY -->|IN_ACCOUNT| ACCT
    EC2 -->|IN_ACCOUNT| ACCT
    SG -->|IN_ACCOUNT| ACCT
    S3 -->|IN_ACCOUNT| ACCT

    USER -->|"CAN_ASSUME <br> {condition}"| ROLE
    ROLE -->|HAS_POLICY| POLICY
    USER -->|HAS_POLICY| POLICY
    SG -->|ATTACHED_TO| EC2
    INET -->|"CAN_REACH <br> {fromPort, toPort, proto}"| SG
    INET -->|"CAN_ACCESS_BUCKET <br> {permissions}"| S3
    INET -->|CAN_READ/WRITE/ADMIN_BUCKET| S3
    IAMPrincipal -->|"CAN_ACCESS_BUCKET <br> {actions}"| S3
    IAMPrincipal -->|CAN_READ/WRITE/ADMIN_BUCKET| S3
```

## Uniqueness Constraints

Every node type has a uniqueness constraint on its primary key to support safe `MERGE` operations:

| Node Label | Primary Key |
|------------|-------------|
| `Account` | `accountId` |
| `IAMUser` | `arn` |
| `IAMRole` | `arn` |
| `IAMPolicy` | `arn` |
| `EC2Instance` | `instanceId` |
| `SecurityGroup` | `groupId` |
| `S3Bucket` | `arn` |
| `IAMPrincipal` | `arn` |
| `Internet` | `cidr` |

## Design Principles

- **MERGE-only ingestion**: All writes use `MERGE` to guarantee idempotency across re-runs
- **Stable primary keys**: Node keys (ARNs, IDs) are immutable identifiers from AWS
- **Policy documents are persisted**: `IAMPolicy.document` is stored as JSON string when retrievable from IAM
