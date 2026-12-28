# Run by the openHAB image before it starts the server (it reads this file into its own shell: no exit here).
cp -r /seed/items /seed/sitemaps /seed/services /openhab/conf/
chown -R openhab:openhab /openhab/conf
