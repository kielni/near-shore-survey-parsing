#!/usr/bin/env bash
# Create or update the /survey-parser/ parameters, from local.env and
# service-account.json, and the AWS resources in template.yaml.
# Run after `make push`.
set -euo pipefail

cd "$(dirname "$0")"
source local.env
export AWS_DEFAULT_REGION="$AWS_REGION"

# CloudFormation can't create SecureString parameters, so they are set here.
put_parameter() {
    aws ssm put-parameter --overwrite --name "/survey-parser/$1" \
        --type "$2" --value "$3" > /dev/null
}

put_parameter OPENAI_API_KEY SecureString "$OPENAI_API_KEY"
put_parameter SLACK_WEBHOOK_URL SecureString "$SLACK_WEBHOOK_URL"
put_parameter GOOGLE_SERVICE_ACCOUNT SecureString file://service-account.json
put_parameter S3_BUCKET String "$S3_BUCKET"
put_parameter FRONDS_SCAN_FOLDER_ID String "$FRONDS_SCAN_FOLDER_ID"
put_parameter FRONDS_SPREADSHEET_ID String "$FRONDS_SPREADSHEET_ID"
put_parameter FRONDS_RESULTS_SHEET String "$FRONDS_RESULTS_SHEET"

account_id=$(aws sts get-caller-identity --query Account --output text)

aws cloudformation deploy --stack-name "$FUNCTION_NAME" \
    --template-file template.yaml \
    --capabilities CAPABILITY_IAM \
    --parameter-overrides \
        FunctionName="$FUNCTION_NAME" \
        ImageUri="$account_id.dkr.ecr.$AWS_REGION.amazonaws.com/$ECR_REPO:$FUNCTION_NAME" \
        BucketName="$S3_BUCKET"
