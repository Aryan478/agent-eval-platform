# Deploy to AWS

This puts a **read-only demo** of the app (Overview, Tasks, Compare) on the public internet.
The Run screen is switched off on the server because it executes submitted code.

```
git push  ->  GitHub Actions  ->  Docker image  ->  Amazon ECR  ->  EC2 server (port 80)
                  (OIDC, no AWS keys stored in GitHub)
```

## Cost

New AWS accounts get $100 in credits plus up to $100 more for completing activities, and the
Free plan ends after 6 months or when credits run out. After that the account closes, so use
this as a demo, not permanent hosting. A t3.micro is eligible for the Free plan. A public IPv4
address is billed by the hour, which the credits cover.
Set a budget alert on day one (step 1). Stop the instance when you are not demoing.

## 0. Put your real results in the image

The server shows whatever is in `data/demo.db`. It contains only task results, no keys.

```bash
cp results.db data/demo.db
strings data/demo.db | grep -c "gsk_"        # must print 0
git add -f data/demo.db && git commit -m "Add results snapshot for the demo" && git push
```

## 1. Create the account and a budget alert

1. Create an AWS account and choose the Free plan.
2. Billing and Cost Management, then Budgets, then Create budget. Use a monthly cost budget of
   a small amount (for example $5) with an email alert at 80%.
3. Choose one region and use it everywhere below (for example `ap-south-1`, Mumbai).

## 2. Create the image repository (ECR)

Console, then ECR, then Create repository. Name: `agenteval`. Private. Note the repository name.

## 3. Let GitHub sign in to AWS (OIDC)

1. IAM, then Identity providers, then Add provider. Type OpenID Connect.
   Provider URL `https://token.actions.githubusercontent.com`, audience `sts.amazonaws.com`.
2. IAM, then Roles, then Create role, then Custom trust policy. Replace `ACCOUNT_ID`:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": { "Federated": "arn:aws:iam::ACCOUNT_ID:oidc-provider/token.actions.githubusercontent.com" },
    "Action": "sts:AssumeRoleWithWebIdentity",
    "Condition": {
      "StringEquals": { "token.actions.githubusercontent.com:aud": "sts.amazonaws.com" },
      "StringLike": { "token.actions.githubusercontent.com:sub": "repo:Aryan478/agent-eval-platform:ref:refs/heads/main" }
    }
  }]
}
```

3. Name the role `agenteval-github-deploy`. After creating it, add this inline permissions
   policy (replace `REGION`, `ACCOUNT_ID` and `INSTANCE_ID` once you have the instance, step 4):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    { "Effect": "Allow", "Action": "ecr:GetAuthorizationToken", "Resource": "*" },
    { "Effect": "Allow",
      "Action": ["ecr:BatchCheckLayerAvailability", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart",
                 "ecr:CompleteLayerUpload", "ecr:PutImage", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"],
      "Resource": "arn:aws:ecr:REGION:ACCOUNT_ID:repository/agenteval" },
    { "Effect": "Allow", "Action": "ssm:SendCommand",
      "Resource": ["arn:aws:ec2:REGION:ACCOUNT_ID:instance/INSTANCE_ID",
                   "arn:aws:ssm:REGION::document/AWS-RunShellScript"] },
    { "Effect": "Allow", "Action": ["ssm:GetCommandInvocation", "ssm:ListCommandInvocations"], "Resource": "*" }
  ]
}
```

Copy the role ARN. You need it in step 5.

## 4. Launch the server (EC2)

1. IAM, then Roles, then Create role for EC2 named `agenteval-ec2`. Attach the managed policies
   `AmazonSSMManagedInstanceCore` and `AmazonEC2ContainerRegistryReadOnly`.
2. EC2, then Launch instance:
   - Image: Amazon Linux 2023. Type: `t3.micro`.
   - Key pair: proceed without one (you connect through SSM, not SSH).
   - Network: auto-assign public IP on. Security group: allow inbound **HTTP, port 80, anywhere**.
     Do not open SSH.
   - Advanced details: IAM instance profile `agenteval-ec2`. In User data paste:

```bash
#!/bin/bash
dnf install -y docker
systemctl enable --now docker
```

3. Note the **Instance ID** and the **Public IPv4 address**.
4. Go back to step 3 and put the instance ID in the role policy.

## 5. Tell GitHub where to deploy

GitHub repository, then Settings, then Secrets and variables, then Actions, then the **Variables** tab.
Add these (variables, not secrets, because none of them is sensitive):

| Name | Value |
|---|---|
| `AWS_REGION` | your region, for example `ap-south-1` |
| `AWS_ROLE_ARN` | the role ARN from step 3 |
| `ECR_REPO` | `agenteval` |
| `EC2_INSTANCE_ID` | the instance ID |
| `APP_URL` | `http://PUBLIC_IP` (optional, enables the smoke test) |
| `AWS_DEPLOY` | `true` (set this last) |

## 6. Deploy

Actions, then **deploy-aws**, then Run workflow. Or push any commit to `main`.
When it is green, open `http://PUBLIC_IP` in a browser.

## Later

- **Refresh the data:** repeat step 0 and push. The workflow redeploys.
- **HTTPS and a domain:** put CloudFront or a load balancer in front, with a certificate from ACM.
- **Stop paying:** stop the instance in the EC2 console (storage is still billed), or terminate it.
- **Never** run the server on a public address with Run enabled. The server refuses to start that way
  unless you set `--token` or `AGENTEVAL_TOKEN`.
