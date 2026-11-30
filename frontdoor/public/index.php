<?php

declare(strict_types=1);

// The one file in the web folder. Everything else (the code, its settings and what
// it keeps) is in a folder of its own beside the web folder, where no request can
// reach it. Only PHP's own test server may be pointed at other settings, for the
// tests.
$configFile = PHP_SAPI === 'cli-server' && getenv('HEARTH_FRONT_DOOR_CONFIG')
    ? getenv('HEARTH_FRONT_DOOR_CONFIG')
    : dirname(__DIR__) . '/frontdoor/config.php';
$config = require $configFile;
require $config['src'] . '/front_door.php';
\FrontDoor\serve($config);
