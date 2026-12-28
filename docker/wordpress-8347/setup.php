<?php
/* Run once in the WordPress container by recipe.py: installs WordPress with the account 'tester' and one published post.
   The last line is the key the probes read the content list with. */
define('WP_INSTALLING', true);
$_SERVER['HTTP_HOST'] = '127.0.0.1:12820';
$_SERVER['SERVER_PROTOCOL'] = 'HTTP/1.1';
$_SERVER['REQUEST_METHOD'] = 'GET';
$plugins = '/var/www/html/wp-content/mu-plugins';
if (!is_dir($plugins)) { mkdir($plugins); }
copy('/parity/probe.php', $plugins . '/parity-probe.php');
require '/var/www/html/wp-load.php';
require_once ABSPATH . 'wp-admin/includes/upgrade.php';
if (!is_blog_installed()) {
    wp_install('Harbour Notes', 'tester', 'tester@example.com', true, '', getenv('SITE_PASSWORD'));
    // WordPress's own samples (a post, a page, a draft of a privacy policy) would only be in the way of the probes.
    foreach (get_posts(['post_type' => ['post', 'page'], 'post_status' => 'any', 'numberposts' => 20]) as $sample) { wp_delete_post($sample->ID, true); }
    update_option('permalink_structure', '/%postname%/');
    wp_insert_post(['post_title' => 'Boat Repair Diary', 'post_content' => "<!-- wp:paragraph -->\n<p>The hull is dry.</p>\n<!-- /wp:paragraph -->", 'post_status' => 'publish', 'post_author' => 1]);
    update_option('parity_probe_key', wp_generate_password(40, false));
}
echo "\n" . get_option('parity_probe_key') . "\n";
