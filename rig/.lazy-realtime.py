# -*- coding: utf-8 -*-
"""Keep the websocket stack out of the entry chunk: 98 references to pusher in a marketing page's bundle.

`vicus-perf-52`'s remaining failure is the entry file: 350 KB against 256 KB. Measured on the built chunk,
the biggest identifiable passenger is `pusher-js` + `laravel-echo`, pulled at boot by
`resources/js/src/libs/websockets.ts` - which `libs/index.ts` imports on every page. `$echo` is used in
exactly two places, both in the panel (`views/panel/components/Chat/ChatLog.vue`,
`views/panel/works/Process.vue`), so a landing visitor downloads a realtime client to read a price list.

The module keeps everything it knew (which driver, which key, why a missing key must not retry silently) and
loses the two static imports. `$echo` is installed from boot as a forwarding proxy: before the socket
arrives it is the existing silent stub, and after `installRealtime()` resolves the same object forwards to
the live Echo - so a component that captured `this.$echo` early does not end up holding a dead stub. The
install is called from the panel/admin route guard, next to the form-input plugins and the icon set.
"""
import io

PATH = "/opt/data/cloud/mega/Domains/vicus/resources/js/src/libs/websockets.ts"
MAIN = "/opt/data/cloud/mega/Domains/vicus/resources/js/src/main.js"

MODULE = '''import Vue from 'vue';

import api from '@/api';

// Whether broadcasting is configured at all. The key is decisive: without it no subscription
// succeeds, yet the client still hits the socket and floods the console with
// ERR_CONNECTION_REFUSED retries. Measured on this environment: eight errors per panel load,
// drowning out real ones.
//
// Silent retries are the worst of three options: they both make noise and hide that features
// riding on broadcasts (collaborative work-element editing, chat, typing) are effectively dead.
// So in an environment without broadcasts Echo is not created at all, and the UI has something
// to show the user.
const isReverb = import.meta.env.VITE_BROADCAST_DRIVER !== 'pusher';
const appKey = isReverb
    ? import.meta.env.VITE_REVERB_APP_KEY
    : import.meta.env.VITE_PUSHER_APP_KEY;

export const realtimeEnabled: boolean = Boolean(appKey);

type EchoLike = { enabled: boolean } & Record<string, unknown>;

/**
 * Stand-in for Echo when broadcasts are off - or not loaded yet.
 *
 * Returns itself on every chained call (`private().listen()`, `channel().listen()`, `leave()`)
 * so the call site does not have to check whether the socket exists — otherwise every component
 * grows an `if (this.$echo)` and a forgotten `if` breaks the page instead of just skipping live
 * updates.
 */
function silentEcho(): EchoLike {
    // Answers any call with itself, so a chain of any length (`private().listen()`,
    // `join().here().joining()`, `notification()`) simply does nothing. Enumerating methods
    // would be a second copy of Echo's API: the first version listed what the code called,
    // forgot `.notification()`, and the page crashed instead of merely losing live updates.
    const stub: EchoLike = { enabled: false };
    const proxy = new Proxy(stub, {
        get(target, prop) {
            if (prop in target) {
                return (target as Record<string | symbol, unknown>)[prop];
            }
            // `then` must stay absent: otherwise the object looks like a Promise and any
            // `await` on it hangs forever.
            if (prop === 'then' || typeof prop === 'symbol') {
                return undefined;
            }
            return () => proxy;
        },
    });

    return proxy;
}

const stub: EchoLike = silentEcho();
let live: EchoLike | null = null;

/**
 * What `$echo` is, from the first render to the last.
 *
 * The socket itself is loaded on entry to the panel (`installRealtime()`), because `laravel-echo` and
 * `pusher-js` are ~180 KB that a public page has no use for - measured 2026-09-07, when the entry chunk
 * carried 98 references to pusher and the landing page downloaded all of it. This proxy is what makes that
 * split invisible to the call sites: it forwards to the live socket once there is one, and to the silent
 * stub until then, so `this.$echo` captured in `created()` never becomes stale.
 */
const forwarding: EchoLike = new Proxy({ enabled: false } as EchoLike, {
    get(_target, prop) {
        if (prop === 'then' || typeof prop === 'symbol') {
            return undefined;
        }
        if (prop === 'enabled') {
            return Boolean(live);
        }

        const current = (live ?? stub) as Record<string | symbol, unknown>;
        const value = current[prop];

        return typeof value === 'function' ? (value as (...args: unknown[]) => unknown).bind(current) : value;
    },
});

let installing: Promise<void> | null = null;

/** Load and connect the realtime client. Safe to call more than once; the second call awaits the first. */
export function installRealtime(): Promise<void> {
    if (installing) {
        return installing;
    }

    if (!realtimeEnabled) {
        // One info-level message instead of eight errors: the fact stays visible, the console readable.
        console.info('Live updates disabled: broadcasts are not configured (VITE_REVERB_APP_KEY is empty).');
        installing = Promise.resolve();

        return installing;
    }

    installing = Promise.all([import('laravel-echo'), import('pusher-js')]).then(([echoModule, pusherModule]) => {
        const Echo = echoModule.default;
        const Pusher = pusherModule.default;

        let options: Record<string, unknown> = {};
        if (import.meta.env.VITE_BROADCAST_DRIVER === 'pusher') {
            options = {
                forceTLS: true,
            };
        }
        else {
            // Reverb (self-hosted, Pusher-protocol-compatible — replaces the old
            // beyondcode/laravel-websockets local dev server this branch used to
            // target). Host/port/scheme come from VITE_REVERB_* (see .env).
            const scheme = import.meta.env.VITE_REVERB_SCHEME || 'http';
            const port = Number(import.meta.env.VITE_REVERB_PORT) || (scheme === 'https' ? 443 : 80);

            options = {
                wsHost: import.meta.env.VITE_REVERB_HOST || window.location.hostname,
                wsPort: port,
                wssPort: port,
                disableStats: true,
                forceTLS: scheme === 'https',
                enabledTransports: ['ws', 'wss'],
            };
        }

        // Echo looks for `window.Pusher`. It used to be a bare CommonJS `require('pusher-js')`, which
        // vite-plugin-require-transform does not rewrite (it only handles static asset requires), so
        // `require` leaked into the ESM bundle and threw "require is not defined" at boot.
        window.Pusher = Pusher;

        // Reverb uses its own app key (REVERB_APP_KEY), distinct from a hosted
        // Pusher app's key — using the Pusher one here would silently fail every
        // channel auth/subscribe against a self-hosted Reverb server.
        const echo = new Echo({
            broadcaster: 'pusher',
            key: appKey,
            cluster: import.meta.env.VITE_PUSHER_APP_CLUSTER,
            ...options,

            // A static `auth.headers.Authorization` (the previous approach) reads
            // api.getAuthData() ONCE at module-import time — after a token refresh
            // (or on first load before the persisted session finishes hydrating),
            // every subsequent private-channel subscription for the rest of the page
            // session would authorize with a stale/undefined token, silently
            // breaking realtime (chat, collaborative field edits) with no visible
            // error. Use api.http (the shared axios instance) instead: its own
            // request interceptor already reads the CURRENT token fresh on every
            // call (see ApiClient.js getRequestHeaders()), so each channel-auth
            // request is correctly authorized regardless of when it fires.
            authorizer: (channel: { name: string }) => ({
                authorize: (socketId: string, callback: (error: boolean, data: unknown) => void) => {
                    api.http
                        .post('/broadcasting/auth', {
                            socket_id: socketId,
                            channel_name: channel.name,
                        })
                        .then((response: { data: unknown }) => callback(false, response.data))
                        .catch((error: unknown) => callback(true, error));
                },
            }),
        } as unknown as ConstructorParameters<typeof Echo>[0]);

        live = echo as unknown as EchoLike;
    });

    return installing;
}

// Injected as a Vue plugin instead of a direct `Vue.prototype` assignment so
// the transition to Vue 3 (where `Vue.prototype` is gone) becomes a one-liner
// (`app.config.globalProperties.$foo = bar` inside the same install hook).
Vue.use({
    install(Instance) {
        Instance.prototype.$echo = forwarding;
        Instance.prototype.$realtimeEnabled = realtimeEnabled;
    },
});

export default forwarding;
'''

io.open(PATH + ".bak-lazyrealtime", "w", encoding="utf-8").write(io.open(PATH, encoding="utf-8").read())
io.open(PATH, "w", encoding="utf-8", newline="\n").write(MODULE)
print("  websockets.ts: the socket is loaded on demand, `$echo` forwards to it")

main = io.open(MAIN, encoding="utf-8").read()
OLD = "            import('@base/vendor-components/codemirror');"
NEW = ("            import('@base/vendor-components/codemirror');\n"
       "\n"
       "            // The realtime client (laravel-echo + pusher-js, ~180 KB). `$echo` answers from boot\n"
       "            // through a forwarding proxy, so components need no guard; this is where the socket\n"
       "            // itself is actually opened, and only for the two panel views that listen.\n"
       "            import('@/libs/websockets').then(({ installRealtime }) => installRealtime());")

if "installRealtime" in main:
    print("  main.js already installs it")
elif OLD not in main:
    raise SystemExit("  [!!] main.js guard is not what this patch expects")
else:
    io.open(MAIN, "w", encoding="utf-8", newline="\n").write(main.replace(OLD, NEW, 1))
    print("  main.js: the socket opens with the panel")
