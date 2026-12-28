<?php  // Makes the student's account, once: account.php <user name>, with the password of the container's environment.
define('CLI_SCRIPT', true);
require(__DIR__ . '/config.php');
require_once($CFG->dirroot . '/user/lib.php');
require_once($CFG->libdir . '/enrollib.php');

$name = $argv[1];
$user = user_create_user((object) ['username' => $name, 'firstname' => 'Tess', 'lastname' => 'Ter', 'email' => "$name@example.test", 'confirmed' => 1, 'mnethostid' => $CFG->mnet_localhost_id,
    'auth' => 'manual', 'password' => getenv('TESTER_PASSWORD'), 'timezone' => '99', 'lang' => 'en'], true, false);
$course = $DB->get_record('course', ['shortname' => 'trips'], '*', MUST_EXIST);
enrol_try_internal_enrol($course->id, $user, $DB->get_field('role', 'id', ['shortname' => 'student'], MUST_EXIST));
$key = bin2hex(random_bytes(16));
set_config('parity_key', $key);
echo "PARITY_KEY=$key\n";
