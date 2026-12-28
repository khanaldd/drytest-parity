#!/bin/bash
# From 4.6.1 on qBittorrent has no fixed first account: it prints a random password. Until the recipe has made the test's account,
# this project's own private network may ask without one; the recipe turns that off in the same call that sets the account.
conf=/config/qBittorrent/qBittorrent.conf
if [ -f "$conf" ] && ! grep -q "AuthSubnetWhitelist" "$conf" && [ ! -e /config/parity-first-start ]; then
  sed -i '/^\[Preferences\]/a WebUI\\AuthSubnetWhitelistEnabled=true\nWebUI\\AuthSubnetWhitelist=172.16.0.0/12, 192.168.0.0/16, 10.0.0.0/8' "$conf"
  touch /config/parity-first-start
fi
