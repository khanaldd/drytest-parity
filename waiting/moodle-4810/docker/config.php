<?php  // The site is reached at two addresses: 127.0.0.1 from this computer and 10.0.2.2 from the emulator.
unset($CFG);
global $CFG;
$CFG = new stdClass();
$CFG->dbtype = 'sqlite3';
$CFG->dblibrary = 'pdo';
$CFG->dbhost = '';
$CFG->dbname = '/var/www/moodledata/sqlite/moodle.sqlite';
$CFG->dbuser = '';
$CFG->dbpass = '';
$CFG->prefix = 'mdl_';
$CFG->dboptions = ['dbpersist' => 0, 'dbport' => '', 'dbsocket' => '', 'file' => $CFG->dbname];
$CFG->wwwroot = 'http://' . ($_SERVER['HTTP_HOST'] ?? '127.0.0.1:14380');
if (isset($_SERVER['HTTP_HOST'])) {  // Moodle compares the port it was asked on with the one it listens on, which Docker maps
    $_SERVER['SERVER_PORT'] = parse_url($CFG->wwwroot, PHP_URL_PORT) ?: 80;
}
$CFG->dataroot = '/var/www/moodledata/';
$CFG->admin = 'admin';
$CFG->directorypermissions = 02777;
$CFG->noemailever = true;
require_once(__DIR__ . '/lib/setup.php');
