# The python310 pack's image: the official python 3.10 slim image, pinned by digest. Nothing is added: a project's packages go into its
# own virtualenv (.venv, the deps suite) from the pip cache volume, never into the image.
FROM python:3.10-slim@sha256:6ff506466f8b1e981719b468cc0023b8ef000b983cdec0eafe119d01f379e31d
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1
RUN python -V
