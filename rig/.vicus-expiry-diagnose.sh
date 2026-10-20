#!/bin/bash
# Eliminate the three candidates for "tariff:expiry-check finds nothing" with one query each.
#
# The room spent its 300-iteration budget reading controllers and produced nothing, so this asks the
# application directly, in the same testing environment the suite uses (APP_ENV=testing, the test database,
# the same overrides sk-run applies).
set -u
cd /opt/stacks/vicus || exit 1

SNIPPET='
$grace = \Foundation\Settings\GlobalSettings::get("billing.tariff_expiry.grace_days", "MISSING");
echo "grace_days from GlobalSettings: "; var_export($grace); echo PHP_EOL;
echo "config billing.tariff_expiry.grace_days: "; var_export(config("billing.tariff_expiry.grace_days")); echo PHP_EOL;

$columns = \Illuminate\Support\Facades\Schema::getColumnListing("tariff_orders");
echo "cancelled_at column present: ", (in_array("cancelled_at", $columns) ? "yes" : "NO"), PHP_EOL;
echo "last_active_day_at present: ", (in_array("last_active_day_at", $columns) ? "yes" : "NO"), PHP_EOL;

$start = \App\Models\Tariff::where("identifier", "start")->first();
echo "tariff `start`: ", ($start ? ("id=" . $start->id . " price=" . $start->price . " active=" . (int) $start->is_active) : "MISSING"), PHP_EOL;
$free = \App\Models\Tariff::where("price", 0)->where("is_active", true)->first();
echo "a free active tariff: ", ($free ? ("id=" . $free->id . " identifier=" . $free->identifier) : "MISSING"), PHP_EOL;

// And the query the command runs, on a row planted exactly as the failing test plants it.
$user = \App\Models\User::factory()->create();
$order = \App\Models\TariffOrder::create([
    "user_id" => $user->id,
    "tariff_id" => $start ? $start->id : null,
    "price" => 19,
    "status" => "active",
    "last_active_day_at" => \Carbon\Carbon::today()->subDays(5),
    "created_at" => now()->subDays(35),
]);
echo "planted order #", $order->id, " cancelled_at="; var_export($order->cancelled_at); echo PHP_EOL;

$graceDays = (int) \Foundation\Settings\GlobalSettings::get("billing.tariff_expiry.grace_days", 0);
$cutoff = \Carbon\Carbon::today()->subDays($graceDays);
echo "cutoff used by the command: ", $cutoff->toDateString(), " (grace ", $graceDays, ")", PHP_EOL;
$found = \App\Models\TariffOrder::with("tariff")
    ->where("status", "active")
    ->whereNull("cancelled_at")
    ->whereNotNull("last_active_day_at")
    ->where("last_active_day_at", "<", $cutoff->toDateString())
    ->whereHas("tariff", fn ($q) => $q->where("price", ">", 0))
    ->count();
echo "the command would find: ", $found, PHP_EOL;

// Which clause drops it, if it drops it.
foreach ([
    "status=active"          => fn ($q) => $q->where("status", "active"),
    "cancelled_at is null"   => fn ($q) => $q->whereNull("cancelled_at"),
    "last_active_day not null" => fn ($q) => $q->whereNotNull("last_active_day_at"),
    "before cutoff"          => fn ($q) => $q->where("last_active_day_at", "<", $cutoff->toDateString()),
    "tariff price > 0"       => fn ($q) => $q->whereHas("tariff", fn ($t) => $t->where("price", ">", 0)),
] as $label => $clause) {
    $q = \App\Models\TariffOrder::where("id", $order->id);
    $clause($q);
    echo sprintf("  %-26s keeps it: %s", $label, $q->exists() ? "yes" : "NO"), PHP_EOL;
}
'

docker compose -f /opt/stacks/vicus/docker-compose.yml run --rm \
    -e APP_ENV=testing -e BACKUP_NOTIFICATION_EMAIL=tests@example.com \
    -e DB_USERNAME=vicus -e DB_PASSWORD=vicus -e DB_DATABASE=vicus_test \
    app php artisan tinker --execute="$SNIPPET" 2>&1 | tail -30
