# AWS setup

The survey parser runs as a Lambda function. One IAM user sets it up and deploys it; that user can only touch this parser's resources.  

| File | Purpose |
|---|---|
| `../template.yaml` | describes the bucket, the function, its roles and the daily schedule |
| `../samconfig.toml` | the options for `sam build` and `sam deploy` |
| `setup_infra.sh` | saves the settings to Parameter Store and sets the image cleanup rule |
| `user-policy.json` | what the IAM user may do |
| `boundary-policy.json` | the most that the function's and schedule's roles may ever do |
| `ecr-lifecycle.json` | keeps the 3 newest images and deletes older ones |
| `write_policies.py` | fills in the two policy files with the names in `local.env` |
| `Dockerfile` | builds the function's image |

Run every command from `survey_parser/`.

## Set up

### 1. Prerequisites

- The AWS CLI, version 2.32.0 or later, the [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html), Docker and `uv`.
- A Google service account and its JSON key ([setup guide](../README.md)). The service account can view the Drive folder with the scans and edit the results spreadsheet.
- A Google Sheet shared with the service account email. The spreadsheet must have two worksheets: a results worksheet (`FRONDS_RESULTS_SHEET`) with columns matching `COLUMNS` in `fronds/rows.py`, and a `parsed` worksheet with a header row (id, name, parsed date, parsed rows).

### 2. Add your settings

1. Run `cp local.env.example local.env` and fill in every value.
2. Save the Google key as `service-account.json`.

Git ignores both files.

### 3. Create AWS permission policies

```bash
uv run aws/write_policies.py
```

This writes `aws/policies/<FUNCTION_NAME>-user.json` and `aws/policies/<FUNCTION_NAME>-boundary.json`, with your names filled in. Each file name is the name to give its policy in step 4. Git ignores them.

### 4. Create the AWS IAM user (root user, once)

Sign in to the [AWS console](https://console.aws.amazon.com/) as the root user, the email address that owns the account. In IAM:

1. **Create two policies** with the JSON editor ([how](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_create-console.html)). Paste each file as it is:
   - `<FUNCTION_NAME>-user` from `aws/policies/<FUNCTION_NAME>-user.json`: what the IAM user may do.
   - `<FUNCTION_NAME>-boundary` from `aws/policies/<FUNCTION_NAME>-boundary.json`: the limit on the function's roles. Setup applies it; don't attach it to the user.
2. **Create the IAM user** ([how](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_users_create.html)). Give the user console access with a password. Don't create access keys.
3. **Give the user its permissions** ([how](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_users_change-permissions.html#users_change_permissions-add-directly-console)): attach `<FUNCTION_NAME>-user` from step 1, and `SignInLocalDevelopmentAccess`, a policy AWS provides that lets `aws login` work. Don't attach `<FUNCTION_NAME>-boundary`: `make deploy` uses it in step 7.
4. **Assign an MFA device** to the user, such as an authenticator app on the person's phone ([how](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_credentials_mfa_enable_virtual.html)).

### 5. Sign in as the IAM user

```bash
aws login
```

ign in as the IAM user in the browser. The sign-in lasts up to 12 hours. See [Login for AWS local development](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sign-in.html).

### 6. Create the ECR repository

Create the repository once:

```bash
source local.env
aws ecr create-repository --repository-name "$ECR_REPO"
```

### 7. Deploy

1. `aws/setup_infra.sh` saves the settings to Parameter Store and sets the repository to keep only the 3 newest images.
2. `make deploy` builds the image, uploads it to ECR and shows the changes it will make. Answer `y` to create the bucket, the function, its roles and the schedule. From then on, the parser runs every day at 6 pm Pacific.

### 8. Try it

1. `make invoke` starts a run.
2. `make logs` shows its progress. The run ends with a summary in Slack.

## Updates

| To change | Run |
|---|---|
| code, the prompt, dependencies or `template.yaml` | `make deploy` |
| a setting in `local.env`, the Google key or `aws/ecr-lifecycle.json` | `aws/setup_infra.sh` |

## Permissions

`aws/user-policy.json` lets the IAM user do only the following, and only on this parser's resources. `<function>` stands for `FUNCTION_NAME`.

| Service | Actions | Resource | Needed for |
|---|---|---|---|
| Sign-in | AWS managed policy `SignInLocalDevelopmentAccess` | — | `aws login` |
| CloudFormation | `CreateChangeSet`, `DescribeChangeSet`, `ExecuteChangeSet`, `DescribeStacks`, `DescribeStackEvents`, `GetTemplateSummary`, `DeleteStack` | stack `<function>` | set up, delete |
| CloudFormation | `CreateChangeSet` | the `Serverless-2016-10-31` transform | reading `template.yaml` |
| IAM, only with the boundary | `CreateRole`, `PutRolePolicy`, `DeleteRolePolicy`, `AttachRolePolicy`, `DetachRolePolicy` | roles named `<function>-*` | the function and schedule roles |
| IAM | `DeleteRole`, `GetRole`, `GetRolePolicy`, `TagRole` | roles named `<function>-*` | the function and schedule roles |
| IAM | `PassRole`, only to Lambda and EventBridge Scheduler | roles named `<function>-*` | giving the roles to the function and schedule |
| Lambda | `CreateFunction`, `GetFunction`, `GetFunctionConfiguration`, `UpdateFunctionCode`, `UpdateFunctionConfiguration`, `DeleteFunction`, `TagResource`, `ListTags`, `InvokeFunction`, `PutFunctionEventInvokeConfig`, `UpdateFunctionEventInvokeConfig`, `GetFunctionEventInvokeConfig`, `DeleteFunctionEventInvokeConfig` | function `<function>` and its versions, such as `<function>:$LATEST` | set up, `make deploy`, `make invoke`, delete |
| EventBridge Scheduler | `CreateSchedule`, `GetSchedule`, `UpdateSchedule`, `DeleteSchedule` | schedule `<function>` | the daily schedule |
| S3 | `CreateBucket`, `DeleteBucket`, `PutBucketTagging`, `GetBucket*`, `ListBucket` | bucket `S3_BUCKET` | set up, delete |
| S3 | `GetObject` | files in `S3_BUCKET` | reading saved OCR responses |
| S3 | `PutObject` | files in `S3_BUCKET` | saving the OCR responses when you run the parser locally |
| S3 | `DeleteObject` | files in `S3_BUCKET` | emptying the bucket before deleting it |
| Systems Manager | `PutParameter`, `GetParameter*`, `DeleteParameters` | settings under `/survey-parser/` | the seven settings |
| ECR | `GetAuthorizationToken` | any (ECR allows no narrower resource) | `make deploy` |
| ECR | `CreateRepository`, `DeleteRepository`, `BatchCheckLayerAvailability`, `InitiateLayerUpload`, `UploadLayerPart`, `CompleteLayerUpload`, `PutImage`, `BatchGetImage`, `GetDownloadUrlForLayer`, `GetRepositoryPolicy`, `SetRepositoryPolicy`, `PutLifecyclePolicy`, `BatchDeleteImage` | repository `ECR_REPO` | creating the repository, `make deploy`, Lambda's first access to the image, deleting old images, delete |
| CloudWatch Logs | `FilterLogEvents`, `DeleteLogGroup` | log group `/aws/lambda/<function>` | `make logs`, delete |

The function and the schedule each run with their own set of permissions, called a role. A fixed limit, `aws/boundary-policy.json`, caps every role, and the user can't change it:

| Service | Actions | Resource | Used by |
|---|---|---|---|
| CloudWatch Logs | `CreateLogGroup`, `CreateLogStream`, `PutLogEvents` | log group `/aws/lambda/<function>` | the function |
| Systems Manager | `GetParameter` | settings under `/survey-parser/` | the function |
| S3 | `PutObject` | files in `S3_BUCKET` | the function |
| Lambda | `InvokeFunction` | function `<function>` | the schedule |

See [Permissions boundaries for IAM entities](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_boundaries.html).

## Delete everything

Sign in with `aws login`, run `source local.env`, then run these in order:

1. **Empty the bucket.** CloudFormation can't delete a bucket that still holds files.

   ```bash
   aws s3 rm "s3://$S3_BUCKET" --recursive
   ```

2. **Delete the stack:** the function, its roles, the schedule and the bucket.

   ```bash
   aws cloudformation delete-stack --stack-name "$FUNCTION_NAME"
   aws cloudformation wait stack-delete-complete --stack-name "$FUNCTION_NAME"
   ```

3. **Delete the seven settings.** `setup_infra.sh` created them, so the stack doesn't delete them.

   ```bash
   aws ssm delete-parameters --names \
       /survey-parser/OPENAI_API_KEY /survey-parser/SLACK_WEBHOOK_URL \
       /survey-parser/GOOGLE_SERVICE_ACCOUNT /survey-parser/S3_BUCKET \
       /survey-parser/FRONDS_SCAN_FOLDER_ID /survey-parser/FRONDS_SPREADSHEET_ID \
       /survey-parser/FRONDS_RESULTS_SHEET
   ```

4. **Delete the log group.** Lambda created it on the first run, outside the stack.

   ```bash
   aws logs delete-log-group --log-group-name "/aws/lambda/$FUNCTION_NAME"
   ```

5. **Delete the ECR repository** and its images.

   ```bash
   aws ecr delete-repository --repository-name "$ECR_REPO" --force
   ```

6. **Delete the local files** `local.env`, `service-account.json` and `aws/policies/`.
7. **Delete the IAM user and both policies.** Sign in to the console as the root user, delete the IAM user, then delete the policies `<FUNCTION_NAME>-user` and `<FUNCTION_NAME>-boundary`.
