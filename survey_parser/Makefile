# Settings for the AWS targets come from local.env (see local.env.example).
-include local.env

export AWS_DEFAULT_REGION = $(AWS_REGION)

ACCOUNT_ID = $(shell aws sts get-caller-identity --query Account --output text)
REGISTRY = $(ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com
# Tagged by function name, so other images in the repository are untouched.
IMAGE = $(REGISTRY)/$(ECR_REPO):$(FUNCTION_NAME)

.PHONY: lint test build push deploy invoke logs

lint:
	uv run ruff check --fix .
	uv run ruff format .
	uv run mypy .

test:
	uv run pytest

build:
	uv export --frozen --no-dev --no-emit-project -o requirements.txt > /dev/null
	docker buildx build --platform linux/amd64 --provenance=false --load \
		-f aws/Dockerfile -t $(FUNCTION_NAME) .

push: build
	aws ecr get-login-password | docker login --username AWS --password-stdin $(REGISTRY)
	docker tag $(FUNCTION_NAME) $(IMAGE)
	docker push $(IMAGE)

# Update the Lambda function with the current code.
deploy: push
	aws lambda update-function-code --function-name $(FUNCTION_NAME) \
		--image-uri $(IMAGE) > /dev/null
	aws lambda wait function-updated-v2 --function-name $(FUNCTION_NAME)

# Start a run now. It continues in the background; follow it with make logs.
invoke:
	aws lambda invoke --function-name $(FUNCTION_NAME) \
		--invocation-type Event /dev/null

logs:
	aws logs tail /aws/lambda/$(FUNCTION_NAME) --since 1h --follow
