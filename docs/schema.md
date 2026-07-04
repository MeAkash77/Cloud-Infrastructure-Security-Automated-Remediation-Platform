# Graph Schema

## Node Labels
- Account: `accountId` (pk), `name`, `env`
- IAMUser: `arn` (pk), `userName`, `mfaEnabled`, `isPrivileged`
- IAMRole: `arn` (pk), `roleName`, `isPrivileged`, `policyRefs` (list)
- IAMPolicy: `arn` (pk), `policyName`, `document` (JSON string)
- EC2Instance: `instanceId` (pk), `name`, `publicIp`, `criticality`, `ssmEnabled`
- SecurityGroup: `groupId` (pk), `groupName`, `description`, `vpcId`
- S3Bucket: `arn` (pk), `bucketName`, `region`, `encryptionEnabled`, `versioningEnabled`, `isPublic`, `publicRead`, `publicWrite`, `blockPublicAccessJson`, `blockPublicAcls`, `ignorePublicAcls`, `blockPublicPolicy`, `restrictPublicBuckets`
- IAMPrincipal: `arn` (pk)
- Internet: `cidr` (pk)  — typically `0.0.0.0/0`

## Relationships (all via MERGE)
- (IAMUser)-[:IN_ACCOUNT]->(Account)
- (IAMRole)-[:IN_ACCOUNT]->(Account)
- (IAMPolicy)-[:IN_ACCOUNT]->(Account)
- (EC2Instance)-[:IN_ACCOUNT]->(Account)
- (SecurityGroup)-[:IN_ACCOUNT]->(Account)
- (S3Bucket)-[:IN_ACCOUNT]->(Account)
- (IAMUser)-[:CAN_ASSUME {condition}]->(IAMRole)
- (IAMUser)-[:HAS_POLICY]->(IAMPolicy)
- (IAMRole)-[:HAS_POLICY]->(IAMPolicy)
- (SecurityGroup)-[:ATTACHED_TO]->(EC2Instance)
- (Internet)-[:CAN_REACH {fromPort, toPort, proto}]->(SecurityGroup)
- (Internet)-[:CAN_ACCESS_BUCKET {permissions: list}]->(S3Bucket)
- (IAMPrincipal)-[:CAN_ACCESS_BUCKET {actions: list}]->(S3Bucket)
- (Internet)-[:CAN_READ_BUCKET]->(S3Bucket)
- (Internet)-[:CAN_WRITE_BUCKET]->(S3Bucket)
- (Internet)-[:CAN_ADMIN_BUCKET]->(S3Bucket)
- (IAMPrincipal)-[:CAN_READ_BUCKET]->(S3Bucket)
- (IAMPrincipal)-[:CAN_WRITE_BUCKET]->(S3Bucket)
- (IAMPrincipal)-[:CAN_ADMIN_BUCKET]->(S3Bucket)

## Constraints
- `CONSTRAINT account_id IF NOT EXISTS FOR (n:Account) REQUIRE n.accountId IS UNIQUE`
- `CONSTRAINT iamuser_arn IF NOT EXISTS FOR (n:IAMUser) REQUIRE n.arn IS UNIQUE`
- `CONSTRAINT iamrole_arn IF NOT EXISTS FOR (n:IAMRole) REQUIRE n.arn IS UNIQUE`
- `CONSTRAINT iampolicy_arn IF NOT EXISTS FOR (n:IAMPolicy) REQUIRE n.arn IS UNIQUE`
- `CONSTRAINT ec2_instance_id IF NOT EXISTS FOR (n:EC2Instance) REQUIRE n.instanceId IS UNIQUE`
- `CONSTRAINT sg_group_id IF NOT EXISTS FOR (n:SecurityGroup) REQUIRE n.groupId IS UNIQUE`
- `CONSTRAINT s3_bucket_arn IF NOT EXISTS FOR (n:S3Bucket) REQUIRE n.arn IS UNIQUE`
- `CONSTRAINT iamprincipal_arn IF NOT EXISTS FOR (n:IAMPrincipal) REQUIRE n.arn IS UNIQUE`
- `CONSTRAINT internet_cidr IF NOT EXISTS FOR (n:Internet) REQUIRE n.cidr IS UNIQUE`

## Notes
- Keep node keys stable for MERGE idempotency.
- `IAMPolicy.document` is stored as a JSON string when available.
- Use only MERGE (never CREATE) in ingestion to avoid duplicates on reruns.
