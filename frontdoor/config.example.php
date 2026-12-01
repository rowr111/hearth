<?php

// The front door's settings. Deploying puts this file in the front door's own folder
// on the host, beside its code and outside the web folder, and the first time makes
// config.php from it there, which is the one to fill in. Never commit a real
// config.php.
return [
    // Where the front door's code is.
    'src' => __DIR__ . '/src',
    // Where it keeps what it is sent and what comes in.
    'data' => __DIR__ . '/data',
    // The secret hearth signs what it sends with (see from_hearth.php). Until it is
    // filled in, the front door takes nothing from anyone.
    'secret' => '',
];
