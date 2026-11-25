# The python313 pack's image: the official python 3.13 slim image, pinned by digest. Nothing is added: a project's packages go into its
# own virtualenv (.venv, the deps suite) from the pip cache volume, never into the image.
FROM python:3.13-slim@sha256:7249d5587b78209a006dc4a3b5340678f84ea729239193aa559962cd8c1fce50
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1
RUN python -V
