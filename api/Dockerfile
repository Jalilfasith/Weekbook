FROM python:3.13-slim AS builder
COPY requirements.txt /build/requirements.txt
# The builder's pip installs wheels into a virtual environment without pip.
RUN python -m venv --without-pip /opt/venv \
    && python -m pip --python /opt/venv install --no-cache-dir --only-binary=:all: \
       gunicorn==23.0.0 -r /build/requirements.txt \
    && python -m pip --python /opt/venv check

FROM python:3.13-slim AS runtime
# Patch the OS and remove the installer and its bundled bootstrap wheel.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip uninstall -y pip \
    && rm -rf /usr/local/lib/python3.13/ensurepip \
    && mkdir -p /data && chown 10001:10001 /data
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"
WORKDIR /app
COPY app.py excel_import.py ./
USER 10001:10001
RUN python -c "import app, gunicorn, importlib.util as u; assert not any(u.find_spec(p) for p in ('pip','msgpack','setuptools','urllib3'))" \
    && gunicorn --version
EXPOSE 8000
CMD ["sh", "-ec", "python -c 'import app; app.initialize()' && exec gunicorn --bind 0.0.0.0:8000 --access-logfile - app:application"]
