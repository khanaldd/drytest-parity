<?php
/* Test server only: lists the posts and pages for the tool's probes, GET /wp-json/parity/v1/content (header X-Parity-Key).
   Read only. It also notes, when an entry is first published, the address (slug) it got, and counts the later updates, so that
   the probes can tell whether an update changed the address. WordPress itself keeps no old addresses of pages. */
add_action('transition_post_status', function ($new, $old, $post) {
    if ($new === 'publish' && in_array($post->post_type, ['post', 'page'], true)) {
        add_post_meta($post->ID, 'parity_first_slug', $post->post_name, true);
    }
}, 10, 3);
add_action('post_updated', function ($id, $after, $before) {
    if ($before->post_status === 'publish' && $after->post_status === 'publish' && in_array($after->post_type, ['post', 'page'], true)) {
        update_post_meta($id, 'parity_updates', (int) get_post_meta($id, 'parity_updates', true) + 1);
    }
}, 10, 3);
add_action('rest_api_init', function () {
    register_rest_route('parity/v1', '/content', [
        'methods' => 'GET',
        'permission_callback' => function ($request) {
            return hash_equals((string) get_option('parity_probe_key', wp_generate_password(40)), (string) $request->get_header('X-Parity-Key'));
        },
        'callback' => function () {
            $found = get_posts(['post_type' => ['post', 'page'], 'post_status' => ['publish', 'draft', 'pending', 'private', 'future'],
                                'numberposts' => 200, 'orderby' => 'ID', 'order' => 'ASC']);
            return array_map(function ($post) {
                return ['id' => $post->ID, 'type' => $post->post_type, 'title' => $post->post_title, 'status' => $post->post_status,
                        'slug' => $post->post_name, 'first_slug' => (string) get_post_meta($post->ID, 'parity_first_slug', true),
                        'updates' => (int) get_post_meta($post->ID, 'parity_updates', true)];
            }, $found);
        },
    ]);
});
