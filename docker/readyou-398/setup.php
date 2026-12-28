<?php
/* Run once in the FreshRSS container by recipe.py: subscribes the account 'tester' to the feed Harbour News and files each article
 * under the day it came out. FreshRSS numbers an article by the moment it fetched it, and its "older than" goes by that number; a
 * server that has read this feed every day holds them this way. Prints the number of articles. */
chdir('/var/www/FreshRSS/cli');
require('/var/www/FreshRSS/cli/_cli.php');
cliInitUser('tester');
$feeds = FreshRSS_Factory::createFeedDao();
if (count($feeds->listFeeds()) === 0) {
	FreshRSS_feed_Controller::addFeed('http://desk:8000/feed.xml', 'Harbour News');
}
$db = new PDO('sqlite:/var/www/FreshRSS/data/users/tester/db.sqlite');
$db->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
$db->exec('UPDATE entry SET id = date * 1000000 + (id % 1000000) WHERE id / 1000000 - date > 60');
echo "\n", $db->query('SELECT COUNT(*) FROM entry')->fetchColumn(), "\n";
