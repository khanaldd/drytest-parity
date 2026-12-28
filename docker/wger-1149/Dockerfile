# The fresh wger database (SQLite) and its static files, made once when the image is built: the first start of the official
# image takes minutes, and every run starts on a reset server. The steps are those of the image's own entrypoint.sh.
# No account of the tests and no test data is in here.
FROM wger/server:2.4@sha256:fd2302524d6fd7c2ddd647d1aa90d6848b98fe1e712906d49feab5ec88f3aaa9 AS web
ENV SECRET_KEY=build DJANGO_DEBUG=False
RUN wger bootstrap --no-process-static && python3 manage.py migrate && python3 manage.py collectstatic --no-input
COPY --chown=wger:wger parity_settings.py /home/wger/src/settings/parity.py
COPY --chown=wger:wger parity_refused.py /home/wger/src/parity_refused.py

FROM nginx:1.27-alpine AS nginx
COPY --from=web /home/wger/static /wger/static
