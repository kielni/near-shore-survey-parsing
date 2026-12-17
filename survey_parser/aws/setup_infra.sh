#!/usr/bin/env bash
# Create or update the /survey-parser/ settings, from local.env and
# service-account.json, and the AWS resources in template.yaml.
# Run after `make push`; safe to run again.
set -euo pipefail

cd "$(dirname "$0")/.."
source local.env
export AWS_DEFAULT_REGION="$AWS_REGION"

# CloudFormation can't create SecureString parameters, and fails on a
# parameter that already exists, so this script sets all of them.
put_parameter() {
    aws ssm put-parameter --overwrite --name "/survey-parser/$1" \
        --type "$2" --value "$3" > /dev/null
}

echo "Creating parameters"
put_parameter OPENAI_API_KEY SecureString "$OPENAI_API_KEY"
put_parameter SLACK_WEBHOOK_URL SecureString "$SLACK_WEBHOOK_URL"
put_parameter GOOGLE_SERVICE_ACCOUNT SecureString file://service-account.json
put_parameter S3_BUCKET String "$S3_BUCKET"
put_parameter FRONDS_SCAN_FOLDER_ID String "$FRONDS_SCAN_FOLDER_ID"
put_parameter FRONDS_SPREADSHEET_ID String "$FRONDS_SPREADSHEET_ID"
put_parameter FRONDS_RESULTS_SHEET String "$FRONDS_RESULTS_SHEET"

# Delete images that a newer push replaced, a day after the push. The
# repository isn't in the stack, so its policy is set here.
aws ecr put-lifecycle-policy --repository-name "$ECR_REPO" \
    --lifecycle-policy-text file://aws/ecr-lifecycle.json > /dev/null

echo "Creating stack"

aws cloudformation deploy --stack-name "$FUNCTION_NAME" \
    --template-file aws/template.yaml \
    --capabilities CAPABILITY_IAM \
    --no-fail-on-empty-changeset \
    --parameter-overrides \
        FunctionName="$FUNCTION_NAME" \
        ImageUri="$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/$ECR_REPO:$FUNCTION_NAME" \
        BucketName="$S3_BUCKET"
