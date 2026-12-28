# The installed Moodle site (SQLite): the installation takes minutes, and every run starts on a reset server. No account of the tests is in here;
# the administrator of the installation gets a password nobody knows. site.php makes the course and the activity.
FROM erseco/alpine-moodle:v4.5.17@sha256:e6ba9e6436cbc8f4049546825b6ce06f7a7b614253ce93c5d4b193b27a007863
USER root
RUN rm -f /docker-entrypoint-init.d/010-sync-moodle-code.sh /docker-entrypoint-init.d/015-copy-plugins.sh \
      /docker-entrypoint-init.d/02-configure-moodle.sh /docker-entrypoint-init.d/03-apply-blueprint.sh && rm -rf /etc/service/cron
COPY --chown=nobody:nobody config.php parity.php site.php account.php /var/www/html/
USER nobody
RUN mkdir -p /var/www/moodledata/sqlite \
 && php -d max_input_vars=10000 /var/www/html/admin/cli/install_database.php --lang=en --adminuser=admin \
      --adminpass="$(head -c 24 /dev/urandom | base64)" --adminemail=admin@example.test --fullname="Parity School" --shortname=parity --agree-license \
 && php -d max_input_vars=10000 /var/www/html/site.php
