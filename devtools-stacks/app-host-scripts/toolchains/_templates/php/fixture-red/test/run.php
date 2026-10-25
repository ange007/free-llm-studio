<?php
// The red fixture's tests: one fails on purpose, and its name is what pack.toml [fixture] red_fails says.

require __DIR__ . '/../src/Add.php';

use Rig\Fixture\Add;

$tests = [
    'fixture red: adds wrongly' => fn () => Add::of(2, 2) === 5,
    'fixture red: adds rightly' => fn () => Add::of(2, 3) === 5,
];
$failed = 0;
foreach ($tests as $name => $test) {
    $ok = $test();
    $failed += $ok ? 0 : 1;
    echo ($ok ? 'ok - ' : 'not ok - ') . $name . PHP_EOL;
}
echo count($tests) - $failed . ' passed, ' . $failed . ' failed' . PHP_EOL;
exit($failed ? 1 : 0);
