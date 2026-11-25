# The python312 pack's image: the official python 3.12 slim image, pinned by digest. Nothing is added: a project's packages go into its
# own virtualenv (.venv, the deps suite) from the pip cache volume, never into the image.
FROM python:3.12-slim@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1
RUN python -V
