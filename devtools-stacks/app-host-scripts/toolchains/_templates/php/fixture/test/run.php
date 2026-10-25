<?php
// The fixture's tests, with no framework (nothing to install, no network): one line per test, `ok` or `not ok`, exit 1 when any failed.
// It also says which extensions the image loaded, so a missing one is a red run, not a surprise in a project.

require __DIR__ . '/../src/Add.php';

use Rig\Fixture\Add;

$tests = [
    'fixture green: adds two numbers' => fn () => Add::of(2, 3) === 5,
    'fixture green: has the extensions' => fn () => !array_diff(['pdo_pgsql', 'zip', 'gd', 'intl', 'bcmath'], get_loaded_extensions()),
];
$failed = 0;
foreach ($tests as $name => $test) {
    $ok = $test();
    $failed += $ok ? 0 : 1;
    echo ($ok ? 'ok - ' : 'not ok - ') . $name . PHP_EOL;
}
echo count($tests) - $failed . ' passed, ' . $failed . ' failed' . PHP_EOL;
exit($failed ? 1 : 0);
