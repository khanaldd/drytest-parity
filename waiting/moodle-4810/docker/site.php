<?php  // Makes the site ready for the app and the course with the empty database activity.
define('CLI_SCRIPT', true);
require(__DIR__ . '/config.php');
require_once($CFG->dirroot . '/course/lib.php');
require_once($CFG->dirroot . '/course/modlib.php');
require_once($CFG->dirroot . '/mod/data/lib.php');

\core\session\manager::set_user(get_admin());
set_config('enablewebservices', 1);
set_config('enablemobilewebservice', 1);
set_config('passwordpolicy', 0);
$plugins = array_filter(explode(',', $CFG->webserviceprotocols ?? ''));
set_config('webserviceprotocols', implode(',', array_unique([...$plugins, 'rest'])));
require_once($CFG->dirroot . '/webservice/lib.php');
$service = $DB->get_record('external_services', ['shortname' => MOODLE_OFFICIAL_MOBILE_SERVICE], '*', MUST_EXIST);
$DB->set_field('external_services', 'enabled', 1, ['id' => $service->id]);
$everyone = $DB->get_field('role', 'id', ['shortname' => 'user'], MUST_EXIST);  // what the setting for mobile web services does
foreach (['webservice/rest:use', 'moodle/webservice:createmobiletoken'] as $right) {
    assign_capability($right, CAP_ALLOW, $everyone, context_system::instance()->id, true);
}

$course = create_course((object) ['fullname' => 'Field trips', 'shortname' => 'trips', 'category' => 1, 'format' => 'topics', 'numsections' => 1, 'startdate' => time() - DAYSECS * 7]);
$module = $DB->get_record('modules', ['name' => 'data'], '*', MUST_EXIST);
$made = create_module((object) ['modulename' => 'data', 'module' => $module->id, 'course' => $course->id, 'section' => 0, 'visible' => 1, 'name' => 'Trip requests',
    'intro' => 'One entry for each trip.', 'introformat' => FORMAT_HTML, 'introeditor' => ['text' => 'One entry for each trip.', 'format' => FORMAT_HTML, 'itemid' => 0],
    'approval' => 0, 'comments' => 0, 'requiredentries' => 0, 'requiredentriestoview' => 0, 'maxentries' => 0, 'timeavailablefrom' => 0, 'timeavailableto' => 0,
    'timeviewfrom' => 0, 'timeviewto' => 0, 'assessed' => 0, 'scale' => 0, 'cmidnumber' => '']);
$data = $DB->get_record('data', ['id' => $made->instance], '*', MUST_EXIST);
foreach ([['text', 'Trip title', 1], ['text', 'Destination', 1], ['number', 'Number of students', 1], ['date', 'Start date', 0], ['date', 'End date', 0]] as [$type, $name, $required]) {
    $field = data_get_field_new($type, $data);
    $field->define_field((object) ['name' => $name, 'description' => '', 'required' => $required]);
    $field->insert_field();
}
foreach (['addtemplate', 'singletemplate', 'listtemplate', 'rsstemplate'] as $template) {
    data_generate_default_template($data, $template, 0, false, true);
}
echo "the course Field trips has the database Trip requests with ", $DB->count_records('data_fields', ['dataid' => $data->id]), " fields\n";
