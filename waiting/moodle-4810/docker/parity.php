<?php  // Test server only: shows the tool's probes the entries of the database activity. It reads, and changes nothing.
define('NO_MOODLE_COOKIES', true);
require(__DIR__ . '/config.php');
header('Content-Type: application/json');
$key = get_config('core', 'parity_key');
if (!$key || !hash_equals($key, substr($_SERVER['HTTP_AUTHORIZATION'] ?? '', 7))) {
    http_response_code(403);
    die(json_encode(['error' => 'no']));
}
$found = [];
foreach ($DB->get_records('data_records', null, 'id') as $record) {
    $entry = ['trip_title' => '', 'destination' => '', 'number_of_students' => '', 'start_date' => '', 'end_date' => ''];
    foreach ($DB->get_records('data_content', ['recordid' => $record->id]) as $content) {
        $field = $DB->get_record('data_fields', ['id' => $content->fieldid], '*', MUST_EXIST);
        $value = (string) $content->content;
        $entry[strtolower(str_replace(' ', '_', $field->name))] = $field->type === 'date' && $value !== '' ? gmdate('Y-m-d', (int) $value) : $value;
    }
    $entry['start_day'] = (int) substr($entry['start_date'], 8);
    $entry['end_day'] = (int) substr($entry['end_date'], 8);
    $found[] = $entry;
}
echo json_encode($found);
