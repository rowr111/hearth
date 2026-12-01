<?php

declare(strict_types=1);

/*
 * Make the owner's link to the front door anew, and print it: every link the owner
 * had before stops, and every device it logged in is logged out. For the command
 * line on the front door's own machine only (see hearth front-door owner-link):
 *
 *     php owner_link.php ADDRESS [SETTINGS]
 *
 * ADDRESS is the front door's own, such as https://example.org, and SETTINGS its
 * config.php, by default the one beside its code, where deploying puts it.
 */

namespace FrontDoor;

if (PHP_SAPI !== 'cli') {
    exit(1);
}
$address = $argv[1] ?? '';
if (!is_string($address) || !preg_match('~^https?://[A-Za-z0-9.:\[\]-]+$~', $address)) {
    fwrite(STDERR, "Give the front door's own address, such as https://example.org.\n");
    exit(2);
}
$config = require $argv[2] ?? dirname(__DIR__) . '/config.php';
require __DIR__ . '/front_door.php';
echo $address, WELCOME_PATH, '?invite=', make_owner_link(open_store($config)), "\n";
