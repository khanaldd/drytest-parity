#!/bin/sh
# Run once in the cli container by recipe.py: WordPress and WooCommerce 9.6.0, an empty shop. The last line is the application password
# the probes read the shop with.
set -e
cd /var/www/html
until [ -f wp-config.php ]; do sleep 1; done
{
  wp core is-installed || wp core install --url=http://127.0.0.1:14220 --title="Corner Shop" --admin_user=tester \
    --admin_password="$SHOP_PASSWORD" --admin_email=tester@example.com --skip-email
  wp rewrite structure '/%postname%/' --hard
  if ! wp plugin is-active woocommerce; then
    curl -fsSL -o /tmp/woocommerce.zip https://downloads.wordpress.org/plugin/woocommerce.9.6.0.zip
    echo "df58cd7b86e72c3f2f10827545dc37fda43807f0f6a32eafdd661b571a43d6aa  /tmp/woocommerce.zip" | sha256sum -c -
    wp plugin install /tmp/woocommerce.zip --activate
  fi
  wp option update woocommerce_store_address "1 Main St"
  wp option update woocommerce_store_city "Cincinnati"
  wp option update woocommerce_default_country "US:OH"
  wp option update woocommerce_store_postcode "45202"
  wp option update woocommerce_currency USD
  wp option update woocommerce_enable_coupons yes
  # The report's shop: one tax rate of 2 % for every address, and prices entered with tax.
  wp option update woocommerce_calc_taxes yes
  wp option update woocommerce_prices_include_tax yes
  wp option update woocommerce_tax_based_on base
  wp wc tax create --user=tester --rate=2 --name=Tax --shipping=true
  # No set-up guide, "coming soon" page, usage tracking or offers of other products: none of it belongs to the report.
  wp option update woocommerce_onboarding_profile '{"skipped":true,"completed":true}' --format=json
  wp option update woocommerce_task_list_hidden_lists '["setup","extended"]' --format=json
  wp option update woocommerce_coming_soon no
  wp option update woocommerce_allow_tracking no
  wp option update woocommerce_show_marketplace_suggestions no
  wp transient delete _wc_activation_redirect || true
  wp action-scheduler run --force || true
} >&2
wp user application-password create tester probes --porcelain
