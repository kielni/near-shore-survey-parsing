#!/usr/bin/env bash
# Create or update the /survey-parser/ settings, from local.env and
# service-account.json, and set the image cleanup rule. Safe to run again.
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

echo "Setting lifecycle policy to keep only 3 container images"
aws ecr put-lifecycle-policy --repository-name "$ECR_REPO" \
    --lifecycle-policy-text file://aws/ecr-lifecycle.json > /dev/null
