# wger 2.4.0-alpha2 at the commit of 2025-11-10 that the crawl repository's proof was made with: the report's server is a 2.4.0a2, the
# image wger/server:2.4 refuses app 1.9.1, and there is no image that fits. The steps are those of the proof's Dockerfile, which are
# extras/docker/production/Dockerfile of that commit with an editable install. The base image is pinned by its digest.
# The fresh database (SQLite) and the static files are made here once, because every run starts on a reset server; those steps are
# the ones of the image's own entrypoint.sh. No account of the tests and no test data is in here.
FROM wger/base:2026-12-01@sha256:789d2001dd7a7d4533b3ac6e7e7299b39b9531b364ac9a954e5811529db99b5c AS builder
ARG DEBIAN_FRONTEND=noninteractive
RUN wget -qO- https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get update \
    && apt-get install --no-install-recommends -y build-essential python3-dev python3-wheel pkg-config libcairo2-dev \
       libjpeg8-dev libwebp-dev libpq-dev rustc sassc cargo unzip git ca-certificates nodejs \
    && rm -rf /var/lib/apt/lists/* && ln -s /usr/bin/sassc /usr/bin/sass
RUN git init -q /root/src && cd /root/src \
    && git fetch -q --depth 1 https://github.com/wger-project/wger.git f5f145037a02d1bb765355b072496d7d82eada02 \
    && git checkout -q FETCH_HEAD && rm -rf .git && mkdir -p wger/core/static
WORKDIR /root/src
RUN --mount=type=tmpfs,target=/root/.cargo pip3 wheel --no-cache-dir --wheel-dir /wheels --group docker .
# node_modules stays: the website's static files are collected from it, the interactive part (react-components) among them.
RUN npm ci --production \
    && npm run build:css:sass \
    && PACKAGE_NAME="@wger-project/react-components" \
    && PACKAGE_VERSION=$(node -p "require('./package.json').devDependencies['$PACKAGE_NAME']") \
    && TARBALL=$(npm pack ${PACKAGE_NAME}@${PACKAGE_VERSION}) \
    && mkdir -p node_modules/${PACKAGE_NAME} \
    && tar -xzf ${TARBALL} -C node_modules/${PACKAGE_NAME} --strip-components=1 \
    && rm ${TARBALL}

FROM wger/base:2026-12-01@sha256:789d2001dd7a7d4533b3ac6e7e7299b39b9531b364ac9a954e5811529db99b5c AS web
ENV PATH="/home/wger/.local/bin:$PATH"
WORKDIR /home/wger/src
COPY --from=builder --chown=wger:wger /root/src /home/wger/src
RUN cp extras/docker/production/settings.py settings.py && chown wger:wger /home/wger/src settings.py
USER wger
ENV DJANGO_SETTINGS_MODULE=settings SECRET_KEY=build DJANGO_DEBUG=False
RUN --mount=type=bind,from=builder,source=/wheels,target=/wheels \
    pip3 install --break-system-packages --no-cache-dir --user /wheels/* \
    && pip3 install --break-system-packages --user -e . \
    && mkdir -p ~/media ~/static ~/beat ~/db && cd wger && django-admin compilemessages
RUN wger bootstrap --no-process-static && python3 manage.py migrate && python3 manage.py collectstatic --no-input
# The compressed CSS and JS are made at the first visit; compose.yml shares this folder with nginx, and it must belong to wger.
RUN mkdir -p ~/static/CACHE

FROM nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10 AS nginx
COPY --from=web /home/wger/static /wger/static
