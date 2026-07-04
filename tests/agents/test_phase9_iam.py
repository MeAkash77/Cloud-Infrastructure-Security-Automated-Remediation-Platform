"""Phase 9 Deterministic IAM Engine — Verification Test Suite.

Tests all 11 evaluation stages of the upgraded rule_engine.py.
No LLM or Neo4j required — pure deterministic logic.
"""
from acsrf.agents.iam_privesc.rule_engine import evaluate_deterministic_escalation

PASS = 0
FAIL = 0

def check(name: str, result: dict, expected_verdict: str, expected_vector: str = ""):
    global PASS, FAIL
    v = result["verdict"]
    vec = result.get("vector", "")
    ok = v == expected_verdict and (not expected_vector or vec == expected_vector)
    status = "✅ PASS" if ok else "❌ FAIL"
    if not ok:
        FAIL += 1
    else:
        PASS += 1
    print(f"  {status} | {name}")
    if not ok:
        print(f"         Expected: {expected_verdict}/{expected_vector}")
        print(f"         Got:      {v}/{vec}")
        print(f"         Reason:   {result.get('reason', '')}")


print("=" * 60)
print("  Phase 9 IAM Engine Test Suite")
print("=" * 60)

# ── 1. No policy docs → DEFINITE_NO ─────────────────────────────
r = evaluate_deterministic_escalation("Can user escalate?", [], "", "arn:aws:iam::123:role/Admin")
check("No policy docs", r, "DEFINITE_NO", "none")

# ── 2. Explicit Deny blocks escalation ──────────────────────────
deny_policy = {"Statement": [
    {"Effect": "Deny", "Action": "sts:AssumeRole", "Resource": "*"}
]}
r = evaluate_deterministic_escalation("Can user assume admin?", [deny_policy], "", "arn:aws:iam::123:role/Admin")
check("Explicit Deny on AssumeRole", r, "DEFINITE_NO", "explicit_deny")

# ── 3. Admin wildcard → DEFINITE_YES ────────────────────────────
admin_policy = {"Statement": [
    {"Effect": "Allow", "Action": "*", "Resource": "*"}
]}
r = evaluate_deterministic_escalation("Is this admin?", [admin_policy], "", "arn:aws:iam::123:role/Admin")
check("Admin wildcard", r, "DEFINITE_YES", "admin_wildcard")

# ── 4. Admin wildcard WITH Condition → UNCERTAIN ────────────────
admin_cond = {"Statement": [
    {"Effect": "Allow", "Action": "*", "Resource": "*",
     "Condition": {"Bool": {"aws:MultiFactorAuthPresent": "true"}}}
]}
r = evaluate_deterministic_escalation("Is this admin?", [admin_cond], "", "arn:aws:iam::123:role/Admin")
check("Admin wildcard with MFA Condition", r, "UNCERTAIN", "admin_wildcard")

# ── 5. AssumeRole + trust allows → DEFINITE_YES ────────────────
assume_policy = {"Statement": [
    {"Effect": "Allow", "Action": "sts:AssumeRole", "Resource": "arn:aws:iam::123:role/Admin"}
]}
trust = {"Statement": [
    {"Effect": "Allow", "Action": "sts:AssumeRole", "Principal": {"AWS": "*"}}
]}
r = evaluate_deterministic_escalation("Can user assume role?", [assume_policy], trust, "arn:aws:iam::123:role/Admin")
check("AssumeRole + open trust", r, "DEFINITE_YES", "assume_role")

# ── 6. AssumeRole but no trust doc → DEFINITE_NO ───────────────
r = evaluate_deterministic_escalation("Can user assume role?", [assume_policy], "", "arn:aws:iam::123:role/Admin")
check("AssumeRole but missing trust", r, "DEFINITE_NO", "assume_role")

# ── 7. Policy mutation → DEFINITE_YES ──────────────────────────
attach_policy = {"Statement": [
    {"Effect": "Allow", "Action": "iam:AttachUserPolicy", "Resource": "*"}
]}
r = evaluate_deterministic_escalation("Can user attach policies?", [attach_policy], "", "arn:aws:iam::123:user/target")
check("AttachUserPolicy", r, "DEFINITE_YES", "policy_mutation")

# ── 8. UpdateAssumeRolePolicy → DEFINITE_YES ───────────────────
update_trust = {"Statement": [
    {"Effect": "Allow", "Action": "iam:UpdateAssumeRolePolicy", "Resource": "arn:aws:iam::123:role/Admin"}
]}
r = evaluate_deterministic_escalation("Can user change trust?", [update_trust], "", "arn:aws:iam::123:role/Admin")
check("UpdateAssumeRolePolicy", r, "DEFINITE_YES", "update_assume_role_policy")

# ── 9. CreateAccessKey (Phase 9 NEW) → DEFINITE_YES ─────────────
cred_policy = {"Statement": [
    {"Effect": "Allow", "Action": "iam:CreateAccessKey", "Resource": "arn:aws:iam::123:user/AdminUser"}
]}
r = evaluate_deterministic_escalation("Can user create keys?", [cred_policy], "", "arn:aws:iam::123:user/AdminUser")
check("CreateAccessKey (credential mutation)", r, "DEFINITE_YES", "credential_mutation")

# ── 10. AddUserToGroup (Phase 9 NEW) → DEFINITE_YES ─────────────
group_policy = {"Statement": [
    {"Effect": "Allow", "Action": "iam:AddUserToGroup", "Resource": "*"}
]}
r = evaluate_deterministic_escalation("Can user join admin group?", [group_policy], "", "arn:aws:iam::123:group/Admins")
check("AddUserToGroup (group escalation)", r, "DEFINITE_YES", "group_escalation")

# ── 11. Permission boundary removal (Phase 9 NEW) → DEFINITE_YES ─
boundary_policy = {"Statement": [
    {"Effect": "Allow", "Action": "iam:DeleteRolePermissionsBoundary", "Resource": "*"}
]}
r = evaluate_deterministic_escalation("Can user remove boundary?", [boundary_policy], "", "arn:aws:iam::123:role/Target")
check("DeleteRolePermissionsBoundary", r, "DEFINITE_YES", "permission_boundary_removal")

# ── 12. Lambda code injection (Phase 9 NEW) → DEFINITE_YES ──────
lambda_policy = {"Statement": [
    {"Effect": "Allow", "Action": "lambda:UpdateFunctionCode", "Resource": "*"}
]}
r = evaluate_deterministic_escalation("Can user inject lambda?", [lambda_policy], "", "arn:aws:lambda:us-east-1:123:function:AdminFunc")
check("Lambda code injection", r, "DEFINITE_YES", "lambda_code_injection")

# ── 13. PassRole + CloudFormation (Phase 9 EXPANDED) → DEFINITE_YES
passrole_cfn = {"Statement": [
    {"Effect": "Allow", "Action": "iam:PassRole", "Resource": "*"},
    {"Effect": "Allow", "Action": "cloudformation:CreateStack", "Resource": "*"},
]}
r = evaluate_deterministic_escalation("Can user pass role to CFN?", [passrole_cfn], "", "arn:aws:iam::123:role/Admin")
check("PassRole + CloudFormation", r, "DEFINITE_YES", "pass_role_service_path")

# ── 14. PassRole alone (no service) → UNCERTAIN ─────────────────
passrole_only = {"Statement": [
    {"Effect": "Allow", "Action": "iam:PassRole", "Resource": "*"}
]}
r = evaluate_deterministic_escalation("Can user pass role?", [passrole_only], "", "arn:aws:iam::123:role/Admin")
check("PassRole alone (no service)", r, "UNCERTAIN", "pass_role_service_path")

# ── 15. PassRole + service WITH Condition → UNCERTAIN ────────────
passrole_cond = {"Statement": [
    {"Effect": "Allow", "Action": "iam:PassRole", "Resource": "*",
     "Condition": {"StringLike": {"iam:PassedToService": "ec2.amazonaws.com"}}},
    {"Effect": "Allow", "Action": "ec2:RunInstances", "Resource": "*"},
]}
r = evaluate_deterministic_escalation("Can user pass role?", [passrole_cond], "", "arn:aws:iam::123:role/Admin")
check("PassRole + EC2 with Condition", r, "UNCERTAIN", "pass_role_service_path")

# ── 16. No matching vector → UNCERTAIN ──────────────────────────
benign_policy = {"Statement": [
    {"Effect": "Allow", "Action": "s3:GetObject", "Resource": "arn:aws:s3:::my-bucket/*"}
]}
r = evaluate_deterministic_escalation("Can user escalate?", [benign_policy], "", "arn:aws:iam::123:role/Admin")
check("Benign S3 policy (no match)", r, "UNCERTAIN", "none")

# ── 17. CreateLoginProfile with Condition → UNCERTAIN ────────────
cred_cond = {"Statement": [
    {"Effect": "Allow", "Action": "iam:CreateLoginProfile", "Resource": "*",
     "Condition": {"StringEquals": {"aws:RequestedRegion": "us-east-1"}}}
]}
r = evaluate_deterministic_escalation("Can user create login?", [cred_cond], "", "arn:aws:iam::123:user/Admin")
check("CreateLoginProfile with Condition", r, "UNCERTAIN", "credential_mutation")

print(f"\n{'=' * 60}")
print(f"  Results: {PASS} passed, {FAIL} failed out of {PASS + FAIL}")
print(f"{'=' * 60}")
