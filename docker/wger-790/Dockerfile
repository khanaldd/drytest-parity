# wger 2.3, the server version of the report. wger/server has no image of 2.3 (only the moving 2.3-dev, and 2.4 refuses app 1.8.1),
# so it is built from the source of the git tag 2.3, pinned by its commit, as in the crawl repository's proof. The steps are those of
# extras/docker/production/Dockerfile of that commit; the base image is the one the proof's build used, pinned by its digest.
# The fresh database (SQLite) and the static files are made here once, because every run starts on a reset server; those steps are
# the ones of the image's own entrypoint.sh. No account of the tests and no test data is in here.
FROM wger/base:2026-12-01@sha256:789d2001dd7a7d4533b3ac6e7e7299b39b9531b364ac9a954e5811529db99b5c AS builder
ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install --no-install-recommends -y build-essential python3-dev python3-wheel pkg-config libcairo2-dev \
       libjpeg8-dev libwebp-dev libpq-dev rustc yarnpkg sassc cargo git ca-certificates
RUN git init -q /home/wger/src && cd /home/wger/src \
    && git fetch -q --depth 1 https://github.com/wger-project/wger.git 43ea6f61539f67f4c8c096d89554af7567ffd656 \
    && git checkout -q FETCH_HEAD && rm -rf .git
WORKDIR /home/wger/src
RUN --mount=type=tmpfs,target=/root/.cargo \
    pip3 wheel --no-cache-dir --wheel-dir /wheels -r requirements_docker.txt \
    && pip3 install --break-system-packages --user --no-cache-dir /wheels/*
RUN ln -s /usr/bin/yarnpkg /usr/bin/yarn && ln -s /usr/bin/sassc /usr/bin/sass \
    && yarn install && yarn build:css:sass && rm -rf node_modules

FROM wger/base:2026-12-01@sha256:789d2001dd7a7d4533b3ac6e7e7299b39b9531b364ac9a954e5811529db99b5c AS web
ENV PATH="/home/wger/.local/bin:$PATH"
WORKDIR /home/wger/src
COPY --from=builder --chown=wger:wger /home/wger/src /home/wger/src
COPY --from=builder --chown=wger:wger /root/.local /home/wger/.local
RUN cp extras/docker/production/settings.py settings.py && chown wger:wger /home/wger/src settings.py
USER wger
ENV DJANGO_SETTINGS_MODULE=settings SECRET_KEY=build DJANGO_DEBUG=False
RUN pip3 install --break-system-packages --user -e . \
    && mkdir -p ~/media ~/static ~/beat ~/db \
    && wger bootstrap --no-process-static && python3 manage.py migrate && python3 manage.py collectstatic --no-input
# The compressed CSS and JS are made at the first visit; compose.yml shares this folder with nginx, and it must belong to wger.
RUN mkdir -p ~/static/CACHE

FROM nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10 AS nginx
COPY --from=web /home/wger/static /wger/static
