FROM public.ecr.aws/lambda/python:3.14
COPY --from=ghcr.io/astral-sh/uv:0.13.11 /uv /bin/uv

# requirements.txt is exported from uv.lock by `make build`
COPY requirements.txt ${LAMBDA_TASK_ROOT}/
RUN uv pip install --no-cache --target ${LAMBDA_TASK_ROOT} \
    -r ${LAMBDA_TASK_ROOT}/requirements.txt

COPY app.py util.py transcribe.py ${LAMBDA_TASK_ROOT}/
COPY fronds/ ${LAMBDA_TASK_ROOT}/fronds/

CMD ["app.handler"]
