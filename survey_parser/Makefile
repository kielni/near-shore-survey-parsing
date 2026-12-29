# Settings for the AWS targets come from local.env (see local.env.example).
-include local.env

export AWS_DEFAULT_REGION = $(AWS_REGION)

.PHONY: lint test build deploy invoke logs

lint:
	uv run ruff check --fix .
	uv run ruff format .
	uv run mypy .

test:
	uv run pytest

build:
	uv export --frozen --no-dev --no-emit-project -o requirements.txt > /dev/null
	sam build

# Create or update the stack with the current code and template.yaml.
deploy: build
	sam deploy --stack-name $(FUNCTION_NAME) \
		--image-repository $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO) \
		--parameter-overrides FunctionName=$(FUNCTION_NAME) BucketName=$(S3_BUCKET)

# Start a run now. It continues in the background; follow it with make logs.
invoke:
	aws lambda invoke --function-name $(FUNCTION_NAME) \
		--invocation-type Event /dev/null

logs:
	aws logs tail /aws/lambda/$(FUNCTION_NAME) --since 1h --follow
