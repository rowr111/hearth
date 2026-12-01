<?php

declare(strict_types=1);

// The one file in the web folder. Everything else (the code, its settings and what
// it keeps) is in a folder of its own beside the web folder, where no request can
// reach it. Only PHP's own test server may be pointed at other settings, for the
// tests.
//
// Nothing that goes wrong is ever shown to whoever asked, as it could show where the
// code is kept: it is logged, in the front door's data folder once its settings are
// read (in the host's own log before then), and the answer says only that it failed.
// The log is kept small, whatever goes wrong (see errors.php).
ini_set('display_errors', '0');
ini_set('log_errors', '1');
error_reporting(E_ALL);
// Where the front door's own folder is: beside this one, unless deploy says where it
// put it (it writes this line for it).
$frontDoor = __DIR__ . '/../frontdoor';
$configFile = PHP_SAPI === 'cli-server' && getenv('HEARTH_FRONT_DOOR_CONFIG')
    ? getenv('HEARTH_FRONT_DOOR_CONFIG')
    : $frontDoor . '/config.php';
$config = require $configFile;
require_once $config['src'] . '/errors.php';
\FrontDoor\keep_errors($config['data']);
require $config['src'] . '/front_door.php';
\FrontDoor\serve($config);
