<?php
// semgrep --test fixture for devtools-stacks/app-host-scripts/rig-semgrep-rules.yaml (PHP rules)

function handlers($request, $code, $data, $id, $q)
{
    // ruleid: rig-php-eval
    eval($code);

    // ruleid: rig-php-unserialize
    $a = unserialize($_POST['cart']);
    // ruleid: rig-php-unserialize
    $b = unserialize($data);
    // ok: rig-php-unserialize
    $c = unserialize($data, ['allowed_classes' => false]);
    // ok: rig-php-unserialize
    $d = unserialize("a:0:{}");

    // ruleid: rig-php-shell-with-variable
    exec("convert " . $request->input('file'));
    // ruleid: rig-php-shell-with-variable
    $out = shell_exec($code);
    // ok: rig-php-shell-with-variable
    exec("php artisan cache:clear");

    // ruleid: rig-php-raw-sql-built-from-strings
    DB::select("select * from users where id = " . $id);
    // ruleid: rig-php-raw-sql-built-from-strings
    $q->whereRaw("name = '$data'");
    // ruleid: rig-php-raw-sql-built-from-strings
    $q->orderByRaw($request->input('sort') . ' desc');
    // ok: rig-php-raw-sql-built-from-strings
    DB::select("select * from users where id = ?", [$id]);
    // ok: rig-php-raw-sql-built-from-strings
    $q->whereRaw("name = ?", [$data]);
    // ok: rig-php-raw-sql-built-from-strings
    $q->where('name', $data . 'x');
}
